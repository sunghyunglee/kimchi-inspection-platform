"""
검사 업무 로직 (View · 관리 명령 · 라인 시뮬레이터가 여기 함수를 부름)
검사 시작 · 종료, 카메라 사진 받기, 요청 생성(PL-01), AI 호출 · 원천 저장(PL-02), 정제 · 판정(PL-03),
검사 이력 조회, 재검수, 판정 정정, 실시간 현황 · 오늘 KPI
"""

import hashlib
import logging
import math
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from apps.ai_gateway.models import AIModel, RawInferenceLog
from apps.ai_gateway.services import call_predict
from apps.alerts.models import Alert, AlertStatus, AlertType
from apps.common.logs import log_event
from apps.common.realtime import broadcast
from apps.devices.models import Device, DeviceRole
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import (
    Avg,
    Case,
    CharField,
    Count,
    Exists,
    F,
    FloatField,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
    Value,
    When,
)
from django.db.models.fields.json import KT
from django.db.models.functions import Cast, Coalesce, ExtractHour
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.exceptions import APIException

from .models import (
    Decision,
    DecisionCorrection,
    DetectionResult,
    FinalSource,
    InferenceEvent,
    InspectionJob,
    InspectionSession,
    JobStatus,
    ManualReview,
    SessionStatus,
)

logger = logging.getLogger(__name__)


# ---------- 예외 ----------


class SessionAlreadyRunning(Exception):
    """
    이미 가동 중인 세션이 있음 (CK-06). 화면에 기존 세션을 돌려주기 위해 세션을 담음
    """

    def __init__(self, session):
        super().__init__("이미 가동 중인 검사가 있습니다.")
        self.session = session


class NoRunningSession(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "가동 중인 검사가 없습니다."
    default_code = "no_running_session"


class AlreadyReviewed(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "이미 재검수한 결과입니다."
    default_code = "already_reviewed"


class CorrectionRejected(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "정정할 수 없는 검사입니다."
    default_code = "correction_rejected"


class FrameTooLarge(APIException):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_detail = "사진이 너무 큽니다."
    default_code = "frame_too_large"


class NotJpegFrame(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "JPEG 사진이 아닙니다."
    default_code = "not_jpeg"


# ---------- 검사 시작 · 종료 (U-01 · U-02) ----------


def get_running_session():
    """가동 중인 세션 (없으면 None). 가동 중 세션은 동시에 1건뿐 (CK-06)"""
    return (
        InspectionSession.objects.select_related("started_by")
        .filter(status=SessionStatus.RUNNING)
        .first()
    )


def start_session(user, interval_sec=None):
    """
    U-01 검사 시작: RUNNING 세션 INSERT, 커밋 후 session.changed
    검사 간격은 지금 설정값(INSPECTION_INTERVAL_SEC)을 세션에 저장
    → .env를 바꾸고 다시 켜면 다음 [검사 시작]부터 적용, 가동 중인 세션은 시작할 때 값 그대로
    interval_sec: 부하 시험(simulator load_test)만 1초로 줌. 화면의 [검사 시작]은 주지 않음
    """
    running = get_running_session()
    if running:
        raise SessionAlreadyRunning(running)
    try:
        with transaction.atomic():
            session = InspectionSession.objects.create(
                started_by=user,
                interval_sec=interval_sec or settings.INSPECTION_INTERVAL_SEC,
            )
            transaction.on_commit(lambda: broadcast_session_changed(session))
    except IntegrityError:
        # [검사 시작] 연타로 두 요청이 동시에 들어와 CK-06에 걸린 경우 (TC-05)
        raise SessionAlreadyRunning(get_running_session())
    return session


def stop_session(user, end_note=""):
    """
    U-02 검사 종료·종료 보고: 상태·종료자·종료 시각·특이사항을 한 번에 저장 (BR-24)
    커밋 후 session.changed
    """
    with transaction.atomic():
        session = (
            InspectionSession.objects.select_for_update()
            .filter(status=SessionStatus.RUNNING)
            .first()
        )
        if session is None:
            raise NoRunningSession()
        session.status = SessionStatus.STOPPED
        session.ended_by = user
        session.ended_at = timezone.now()
        session.end_note = end_note
        session.save(
            update_fields=["status", "ended_by", "ended_at", "end_note", "updated_at"]
        )
        transaction.on_commit(lambda: broadcast_session_changed(session))
    return session


# ---------- 카메라 사진 받기 (검사 카메라 프로그램 → 카메라 API) ----------


@dataclass
class CaptureRequest:
    """
    촬영 요청: 찍을 회차 시각 · 검사 간격(초)
    """

    round_at: datetime
    interval_sec: int


@dataclass
class CameraFrame:
    """
    받은 사진: 저장 경로(MEDIA_ROOT 기준, 요청 행 frame_ref와 같은 모양) · 크기 · sha256
    카메라 프로그램은 자기가 보낸 파일의 sha256과 비교해 전송이 깨지지 않았는지 봄
    """

    frame_ref: str
    bytes: int
    sha256: str


def frame_path_at(at):
    """
    검사 카메라 사진 자리: FRAME_DIR/YYYY/MM/DD/HHMMSS.jpg (한국 시간)
    find_latest_frame이 이 이름의 시각을 촬영 시각으로 읽음. 카메라 API와 라인 시뮬레이터가 같이 씀
    """
    local = timezone.localtime(at)
    return settings.FRAME_DIR / local.strftime("%Y/%m/%d") / f"{local:%H%M%S}.jpg"


def capture_request(now=None):
    """
    카메라 프로그램이 1초마다 묻는 "지금 찍을까" (GET /api/v1/camera/capture-request/)
    가동 중 세션 + 사용 중 검사 카메라가 있고, 이번 회차에 요청도 사진도 아직 없으면 그 회차를 돌려줌 (아니면 None)
    [검사 시작] 직후 첫 회차를 바로 찍고, 그 뒤에는 회차(검사 간격)마다 1장
    받은 사진으로 요청을 만드는 것은 지금처럼 검사 접수(create_inspection_job, Beat)
    """
    now = now or timezone.now()
    session = get_running_session()
    if session is None:
        return None
    if not Device.objects.filter(
        device_role=DeviceRole.INSPECTION, is_active=True
    ).exists():
        return None
    round_at = round_start(session, now)
    if next_round_start(session) > round_at:
        # 이번 회차 요청이 이미 있음
        return None
    if find_latest_frame(since=round_at, now=now):
        # 이번 회차 사진을 이미 받음 (검사 접수가 곧 요청을 만듦)
        return None
    return CaptureRequest(round_at=round_at, interval_sec=session.interval_sec)


def save_camera_frame(upload, now=None):
    """
    카메라 사진 1장 저장 (POST /api/v1/camera/frames/)
    가동 중인 검사가 있을 때만, CAMERA_MAX_BYTES 이하 JPEG만 받음 (아니면 409 · 413 · 400, 거절 로그 1줄)
    이름은 Django가 받은 시각(한국 시간)으로 정함. 보낸 파일 이름 · 카메라 PC 시계는 쓰지 않음
    .part로 다 쓴 뒤 .jpg로 바꿈 → 검사 접수가 반쯤 쓴 사진을 고르지 않음 (시뮬레이터와 같은 약속)
    """
    now = now or timezone.now()
    try:
        if get_running_session() is None:
            raise NoRunningSession()
        if upload.size > settings.CAMERA_MAX_BYTES:
            raise FrameTooLarge(
                f"사진이 너무 큽니다 ({upload.size:,}바이트, "
                f"{settings.CAMERA_MAX_BYTES:,}바이트 이하만 받음)."
            )
        check_jpeg(upload)
    except APIException as error:
        log_event(
            logger,
            "frame.rejected",
            logging.WARNING,
            status=error.status_code,
            bytes=upload.size,
            error=str(error.detail),
        )
        raise

    path = frame_path_at(now)
    path.parent.mkdir(parents=True, exist_ok=True)
    # 같은 초에 두 장이 와도 쓰는 중인 파일이 겹치지 않게 .part 이름은 따로 (나중 것이 남음)
    part = path.with_name(f"{path.stem}.{uuid.uuid4().hex[:8]}.part")
    digest = hashlib.sha256()
    try:
        with part.open("wb") as out:
            for chunk in upload.chunks():
                digest.update(chunk)
                out.write(chunk)
        part.replace(path)
    finally:
        # 쓰다가 실패하면 반쯤 쓴 파일을 남기지 않음 (다 썼으면 이미 .jpg로 바뀌어 없음)
        part.unlink(missing_ok=True)
    frame = CameraFrame(
        frame_ref=path.relative_to(settings.MEDIA_ROOT).as_posix(),
        bytes=upload.size,
        sha256=digest.hexdigest(),
    )
    log_event(
        logger,
        "frame.saved",
        frame_ref=frame.frame_ref,
        bytes=frame.bytes,
        sha256=frame.sha256,
    )
    return frame


def check_jpeg(upload):
    """
    내용이 JPEG인지 Pillow로 확인 (파일 이름 · Content-Type은 믿지 않음). 머리만 읽고 사진을 풀지는 않음
    전송이 중간에 깨졌는지는 카메라 프로그램이 응답의 sha256으로 확인
    """
    try:
        with Image.open(upload) as image:
            image_format = image.format
    except (OSError, Image.DecompressionBombError):
        raise NotJpegFrame() from None
    finally:
        upload.seek(0)
    if image_format != "JPEG":
        raise NotJpegFrame()


# ---------- PL-01 요청 생성 ----------


@dataclass
class JobCreateResult:
    """
    PL-01 결과. 요청을 만들지 않았으면 job은 None이고 skip_reason에 이유
    고른 사진 경로·촬영 시각은 요청 행(job.frame_ref, job.captured_at)에 저장됨
    """

    job: InspectionJob | None = None
    skip_reason: str = ""


def round_start(session, at):
    """
    BR-16 회차 칸: at이 속한 회차의 시작 시각
    회차 = 세션 시작 분(초 버림) + 검사 간격의 배수. 검사 간격 60초면 분 단위 내림과 같음
    at에서 남는 만큼 빼서 at의 시간대 표기를 그대로 둠 → request_key(회차 시각 글자)가 10-4 전과 같음
    화면의 못 찍은 회차 계산(static/js/inspection.js missedRounds)도 같은 기준
    """
    base = session.started_at.replace(second=0, microsecond=0)
    step = timedelta(seconds=session.interval_sec)
    return at - (at - base) % step


def next_round_start(session):
    """
    사진을 고르는 기준 시각 = 이 세션 마지막 요청 회차 + 검사 간격 (첫 요청이면 세션 시작 회차)
    카메라 수신 시각(last_seen_at)과 비교하지 않음: 실행이 사진 저장보다 먼저 돌아도
    회차가 빠지지 않고, 늦게 저장된 사진은 다음 실행에서 잡힘
    """
    last = (
        InspectionJob.objects.filter(session=session)
        .order_by("-scheduled_at")
        .values_list("scheduled_at", flat=True)
        .first()
    )
    if last is None:
        return round_start(session, session.started_at)
    return last + timedelta(seconds=session.interval_sec)


def find_latest_frame(since, now):
    """
    오늘 폴더(frames/YYYY/MM/DD/HHMMSS.jpg)에서 since부터 now까지 찍힌 가장 최근 사진 1장
    파일 이름의 시각 = 촬영 시각(한국 시간). 밀린 사진은 버리고 최신 1장만 씀
    """
    today = timezone.localtime(now).strftime("%Y/%m/%d")
    latest = None
    for path in (settings.FRAME_DIR / today).glob("*.jpg"):
        try:
            naive = datetime.strptime(f"{today}/{path.stem}", "%Y/%m/%d/%H%M%S")
        except ValueError:
            continue
        captured_at = timezone.make_aware(naive)
        if captured_at < since or captured_at > now:
            continue
        if latest is None or captured_at > latest[1]:
            latest = (path, captured_at)
    return latest


def make_request_key(session_id, scheduled_at):
    """
    BR-16: 같은 세션·같은 회차면 늘 같은 값 → 두 번째 생성은 UNIQUE로 거절
    """
    return uuid.uuid5(uuid.NAMESPACE_OID, f"{session_id}:{scheduled_at.isoformat()}")


def create_inspection_job(now=None):
    """
    PL-01 요청 생성: 가동 중 세션 + 사용 중 검사 카메라 + 새 회차 사진이 있을 때만
    카메라 최종 수신 시각 갱신, 검사 공백 경보 해소, 요청 INSERT를 한 트랜잭션으로
    last_seen_at은 수신 시각(화면·경보용)으로만 쓰고 사진 고르는 기준으로는 쓰지 않음
    고른 사진 경로·촬영 시각은 요청 행에 저장 → PL-02는 요청 id만으로 다시 실행 가능
    """
    now = now or timezone.now()
    session = get_running_session()
    if session is None:
        return JobCreateResult(skip_reason="가동 중인 검사가 없습니다.")
    camera = Device.objects.filter(
        device_role=DeviceRole.INSPECTION, is_active=True
    ).first()
    if camera is None:
        # Beat가 몇 초마다 부르므로 여기서는 로그를 남기지 않음 (경고는 경보 점검이 1분에 1번)
        return JobCreateResult(skip_reason="사용 중인 검사 카메라가 없습니다.")
    frame = find_latest_frame(since=next_round_start(session), now=now)
    if frame is None:
        # BR-15: 라인 정지·검사 공백 구간은 요청도 실패도 만들지 않음
        return JobCreateResult(skip_reason="새 사진이 없습니다.")

    path, captured_at = frame
    scheduled_at = round_start(session, captured_at)
    try:
        with transaction.atomic():
            camera.last_seen_at = now
            camera.save(update_fields=["last_seen_at", "updated_at"])
            # 수동 해소(U-04)와 동시에 와도 한쪽만 해소하게 경보 행을 잠금
            gap = (
                Alert.objects.select_for_update()
                .filter(
                    device=camera,
                    alert_type=AlertType.INSPECTION_GAP,
                    status=AlertStatus.OPEN,
                )
                .first()
            )
            if gap:
                # BR-07: 사진 1장이 다시 들어오면 검사 공백 경보 자동 해소
                # 공백 끝 = 그 사진 촬영 시각, 해소 시각 = 처리한 시각
                # 경보가 열리기 전에 찍힌 사진이면 공백 시작으로 (CK-14, U-04와 같은 규칙)
                gap.status = AlertStatus.RESOLVED
                gap.gap_ended_at = max(captured_at, gap.gap_started_at)
                gap.resolved_at = now
                gap.save(
                    update_fields=[
                        "status",
                        "gap_ended_at",
                        "resolved_at",
                        "updated_at",
                    ]
                )
            job = InspectionJob.objects.create(
                session=session,
                device=camera,
                request_key=make_request_key(session.id, scheduled_at),
                scheduled_at=scheduled_at,
                frame_ref=path.relative_to(settings.MEDIA_ROOT).as_posix(),
                captured_at=captured_at,
            )
            transaction.on_commit(lambda: broadcast_device_status(camera))
            if gap:
                transaction.on_commit(lambda: broadcast_alert_resolved(gap))
    except IntegrityError:
        # 같은 회차를 이미 만듦 (TC-05), 카메라 갱신도 함께 취소됨
        log_event(
            logger,
            "job.duplicate",
            logging.WARNING,
            session_id=session.id,
            scheduled_at=scheduled_at,
            error="같은 회차 요청이 이미 있습니다 (TC-05)",
        )
        return JobCreateResult(skip_reason="같은 회차 요청이 이미 있습니다.")

    log_event(
        logger,
        "job.created",
        job_id=job.id,
        request_key=job.request_key,
        scheduled_at=job.scheduled_at,
        frame_ref=job.frame_ref,
    )
    if gap:
        # 이 사진으로 검사 공백 경보가 자동 해소됨 (어느 요청이 닫았는지 request_key로)
        log_event(
            logger,
            "alert.resolved",
            alert_id=gap.id,
            alert_type=gap.alert_type,
            device_code=camera.device_code,
            request_key=job.request_key,
            gap_ended_at=gap.gap_ended_at,
        )
    return JobCreateResult(job=job)


# ---------- PL-02 AI 호출 · 원천 저장 ----------


def run_inference(job_id):
    """
    PL-02 AI 호출 · 원천 저장 (트랜잭션 밖에서 호출)
    요청 id만 받고 사진 경로·촬영 시각·카메라는 요청 행에서 읽음
    시도마다 원천 1줄을 바로 커밋하고, 4번 모두 실패하면 요청을 FAILED로 닫음
    HTTP 200을 받으면 그 원천으로 정제(PL-03)까지 하고 검사 결과를 돌려줌
    """
    now = timezone.now()
    # 같은 작업이 두 번 전달돼도 한 번만 실행 (조건부 UPDATE)
    started = InspectionJob.objects.filter(id=job_id, status=JobStatus.PENDING).update(
        status=JobStatus.RUNNING, started_at=now, updated_at=now
    )
    if not started:
        return None
    job = InspectionJob.objects.select_related("device").get(id=job_id)
    # 대기 = 요청 생성부터 실행 시작까지 (동기 실행이면 거의 0, 비동기면 큐에서 기다린 시간)
    log_event(
        logger,
        "job.started",
        job_id=job.id,
        request_key=job.request_key,
        wait_ms=ms_between(job.created_at, now),
    )

    frame_path = settings.MEDIA_ROOT / job.frame_ref
    if not frame_path.is_file():
        fail_job(job, "frame not found")
        return None

    form_fields = {
        "request_key": str(job.request_key),
        "device_code": job.device.device_code,
        "frame_ref": job.frame_ref,
        "captured_at": job.captured_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    errors = []
    max_attempts = settings.AI_MAX_RETRY + 1
    for attempt_no in range(1, max_attempts + 1):
        requested_at = timezone.now()
        result = call_predict(frame_path, form_fields)
        received_at = timezone.now()
        # AI 서버 호출 1번 = 1줄: 시도 번호, HTTP 상태 또는 오류, 보내고 받기까지 걸린 시간
        log_event(
            logger,
            "ai.call",
            logging.INFO if result.http_status == 200 else logging.WARNING,
            job_id=job.id,
            request_key=job.request_key,
            attempt=attempt_no,
            http_status=result.http_status,
            error=result.error or None,
            duration_ms=ms_between(requested_at, received_at),
        )
        try:
            with transaction.atomic():
                raw_log = RawInferenceLog.objects.create(
                    job=job,
                    attempt_no=attempt_no,
                    request_payload=form_fields,
                    response_payload=result.response_payload,
                    http_status=result.http_status,
                    requested_at=requested_at,
                    received_at=received_at,
                )
                job.retry_count = attempt_no - 1
                job.save(update_fields=["retry_count", "updated_at"])
        except IntegrityError:
            # CK-08: 이미 기록된 시도
            log_event(
                logger,
                "raw.duplicate",
                logging.WARNING,
                job_id=job.id,
                request_key=job.request_key,
                attempt=attempt_no,
                error="이미 기록된 시도입니다 (CK-08)",
            )
            return None
        if result.http_status == 200:
            return refine_inference(job, raw_log)
        errors.append(result.error)
        if attempt_no < max_attempts:
            time.sleep(settings.AI_RETRY_BACKOFF_SEC[attempt_no - 1])

    # 예: FastAPI timeout x4 / FastAPI timeout x3, HTTP 500 x1
    summary = ", ".join(f"{error} x{count}" for error, count in Counter(errors).items())
    fail_job(job, f"FastAPI {summary}")
    return None


# ---------- PL-03 정제: 응답 검사 · 판정 · 결과 저장 ----------

# AI 응답 약속 (12 문서 10.1): AI 서버가 만드는 필수 필드
# max_confidence·predicted_label은 백엔드가 계산 (AI가 보내도 원천에만 남고 쓰지 않음)
RESPONSE_FIELDS = ("model_key", "detections", "frame_quality")
DETECTION_FIELDS = ("class_id", "class_name", "box_confidence", "bbox")
FRAME_QUALITIES = ("ok", "blur")
# 이물 종류 대응표 (04 문서 TBL-08-C03·C04, 4는 비워 둔 번호)
CLASS_NAMES = {
    0: "leaf_paper",
    1: "plastic_stone_metal",
    2: "twig",
    3: "insect",
    4: "rubber_glove",
    5: "disease_browning",
    6: "green_onion_pepper",
}


def refine_inference(job, raw_log):
    """
    PL-03 정제: 마지막 성공 원천(HTTP 200)으로 결과·검출·UNKNOWN 경보·요청 SUCCESS를
    한 트랜잭션에서 저장. 응답이 깨졌거나 모르는 모델이면 판정 없이 FAILED (원천은 남음)
    끝난 요청(RUNNING이 아님)은 바꾸지 않고 None (12 문서 7.2)
    """
    payload = raw_log.response_payload
    if not is_valid_response(payload):
        fail_job(job, "invalid response")
        return None
    ai_model = AIModel.objects.filter(model_key=payload["model_key"]).first()
    if ai_model is None:
        fail_job(job, "unknown model_key")
        return None

    # 백엔드 계산: 최고 신뢰도는 0.3 미만 박스까지 포함, 검출이 없으면 None (JR-03)
    max_confidence = max(
        (d["box_confidence"] for d in payload["detections"]), default=None
    )
    decision, reasons = judge(
        payload["detections"], payload["frame_quality"], max_confidence
    )
    # 0.3 미만 박스는 노이즈로 보고 원천에만 남김
    detections = [
        d
        for d in payload["detections"]
        if d["box_confidence"] >= settings.DETECT_MIN_CONF
    ]
    finished_at = timezone.now()
    save_started = time.perf_counter()
    try:
        with transaction.atomic():
            # 그 사이 끝난 요청은 건드리지 않게 잠그고 상태를 다시 봄 (12 문서 7.2)
            current = InspectionJob.objects.select_for_update().get(id=job.id)
            if current.status != JobStatus.RUNNING:
                return None
            event = InferenceEvent.objects.create(
                job=job,
                ai_model=ai_model,
                frame_ref=job.frame_ref,
                predicted_label="foreign_object" if detections else "clean",
                max_confidence=max_confidence,
                decision=decision,
                rule_version=settings.RULE_VERSION,
                detect_count=len(detections),
                reasons=reasons,
                captured_at=job.captured_at,
            )
            DetectionResult.objects.bulk_create(
                [
                    DetectionResult(
                        inference_event=event,
                        class_id=d["class_id"],
                        class_name=d["class_name"],
                        box_confidence=d["box_confidence"],
                        bbox=d["bbox"],
                    )
                    for d in detections
                ]
            )
            alert = None
            if decision == Decision.UNKNOWN:
                # BR-05: 판정불가는 재검수 경보 1건
                alert = Alert.objects.create(
                    alert_type=AlertType.UNKNOWN,
                    inference_event=event,
                    device=job.device,
                    message="판정불가: 육안 재검수 필요",
                )
            job.status = JobStatus.SUCCESS
            job.finished_at = finished_at
            job.durations_ms = {
                "ai_http": ms_between(raw_log.requested_at, raw_log.received_at),
                "total": ms_between(job.created_at, finished_at),
            }
            job.save(
                update_fields=["status", "finished_at", "durations_ms", "updated_at"]
            )
            transaction.on_commit(lambda: broadcast_event_created(event))
            if alert:
                transaction.on_commit(lambda: broadcast_alert_opened(alert))
    except IntegrityError:
        # TC-06: 같은 요청의 결과가 이미 있음 (InferenceEvent.job_id UNIQUE)
        log_event(
            logger,
            "result.duplicate",
            logging.WARNING,
            job_id=job.id,
            request_key=job.request_key,
            error="같은 요청의 결과가 이미 있습니다 (TC-06)",
        )
        return None
    # 저장 = 결과 · 검출 · 경보 · 요청 SUCCESS를 한 트랜잭션으로 커밋하기까지
    log_event(
        logger,
        "result.saved",
        job_id=job.id,
        request_key=job.request_key,
        event_id=event.id,
        decision=decision,
        detect_count=len(detections),
        duration_ms=round((time.perf_counter() - save_started) * 1000),
    )
    log_event(
        logger,
        "job.done",
        job_id=job.id,
        request_key=job.request_key,
        status=JobStatus.SUCCESS,
        duration_ms=job.durations_ms["total"],
    )
    return event


def is_valid_response(payload):
    """
    응답 검사 (12 문서 10.1 응답 약속, PL-03 1번): 필수 필드, frame_quality ok·blur,
    검출마다 class_id 0~6과 class_name 짝, box_confidence 0~1, bbox [x1, y1, x2, y2]
    """
    if not isinstance(payload, dict) or not all(f in payload for f in RESPONSE_FIELDS):
        return False
    if payload["frame_quality"] not in FRAME_QUALITIES:
        return False
    detections = payload["detections"]
    return isinstance(detections, list) and all(
        is_valid_detection(d) for d in detections
    )


def is_valid_detection(detection):
    """검출 1건 검사: 필수 필드, 대응표의 class_id · class_name 짝, 신뢰도 0~1, bbox 모양"""
    if not isinstance(detection, dict) or not all(
        f in detection for f in DETECTION_FIELDS
    ):
        return False
    class_id = detection["class_id"]
    return (
        is_integer(class_id)
        # 대응표 밖 class_id는 class_name이 null이어도 통과시키지 않음 (12 문서 10.1)
        and class_id in CLASS_NAMES
        and CLASS_NAMES.get(class_id) == detection["class_name"]
        and is_confidence(detection["box_confidence"])
        and is_bbox(detection["bbox"])
    )


def is_bbox(value):
    """원본 사진 픽셀 좌표 [x1, y1, x2, y2], 0 ≤ x1 < x2, 0 ≤ y1 < y2"""
    if not isinstance(value, list) or len(value) != 4:
        return False
    if not all(is_number(v) for v in value):
        return False
    x1, y1, x2, y2 = value
    return 0 <= x1 < x2 and 0 <= y1 < y2


def is_integer(value):
    # JSON true·false는 정수로 보지 않음
    return isinstance(value, int) and not isinstance(value, bool)


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_confidence(value):
    return is_number(value) and 0 <= value <= 1


def judge(detections, frame_quality, max_confidence):
    """
    판정 규칙 R1.0 (03 문서 4장): 위에서부터 처음 맞는 조건으로 판정
    max_confidence는 백엔드가 detections에서 계산한 값 (AI가 보낸 값은 쓰지 않음)
    """
    sure = [d for d in detections if d["box_confidence"] >= settings.NG_CONF]
    if sure:
        return Decision.NG, [
            f"foreign_object:{d['class_name']}:{d['box_confidence']:.2f}" for d in sure
        ]
    if frame_quality != "ok":
        return Decision.UNKNOWN, [f"frame_quality:{frame_quality}"]
    if (
        max_confidence is not None
        and settings.DETECT_MIN_CONF <= max_confidence < settings.NG_CONF
    ):
        return Decision.UNKNOWN, [f"low_confidence:{max_confidence:.2f}"]
    return Decision.OK, []


# ---------- 요청 실패 처리 ----------


def fail_job(job, error_message):
    """
    요청 실패: FAILED, 오류 메시지, 완료 시각, 생성부터 완료까지 걸린 시간
    FAILED는 불량(NG)이 아니며 재검수 대기에도 들어가지 않음
    끝난 요청(SUCCESS·FAILED)은 바꾸지 않음 (12 문서 7.2)
    """
    finished_at = timezone.now()
    with transaction.atomic():
        # 그 사이 끝난 요청은 건드리지 않게 잠그고 상태를 다시 봄 (12 문서 7.2)
        current = InspectionJob.objects.select_for_update().get(id=job.id)
        if current.status not in (JobStatus.PENDING, JobStatus.RUNNING):
            return
        job.status = JobStatus.FAILED
        job.error_message = error_message
        job.finished_at = finished_at
        job.durations_ms = {"total": ms_between(job.created_at, finished_at)}
        job.save(
            update_fields=[
                "status",
                "error_message",
                "finished_at",
                "durations_ms",
                "updated_at",
            ]
        )
        transaction.on_commit(lambda: broadcast_job_failed(job))
    log_event(
        logger,
        "job.failed",
        logging.ERROR,
        job_id=job.id,
        request_key=job.request_key,
        status=JobStatus.FAILED,
        error=error_message,
        duration_ms=job.durations_ms["total"],
    )


def ms_between(start, end):
    return round((end - start).total_seconds() * 1000)


# ---------- 실시간 전송 (PL-04): 커밋 뒤에 보내는 메시지 모양 ----------


def broadcast_device_status(device):
    broadcast(
        "device.status",
        {
            "id": device.id,
            "device_role": device.device_role,
            "last_seen_at": device.last_seen_at,
            "last_motion_at": device.last_motion_at,
            "motion_started_at": device.motion_started_at,
        },
    )


def broadcast_alert_resolved(alert):
    broadcast(
        "alert.resolved",
        {
            "id": alert.id,
            "status": alert.status,
            "resolved_by_id": alert.resolved_by_id,
            "resolve_note": alert.resolve_note,
            "gap_ended_at": alert.gap_ended_at,
            "resolved_at": alert.resolved_at,
        },
    )


def broadcast_job_failed(job):
    broadcast(
        "job.failed",
        {
            "id": job.id,
            "scheduled_at": job.scheduled_at,
            "error_message": job.error_message,
            "finished_at": job.finished_at,
        },
    )


def broadcast_event_created(event):
    broadcast(
        "event.created",
        {
            "id": event.id,
            "job_id": event.job_id,
            "decision": event.decision,
            "max_confidence": event.max_confidence,
            "detect_count": event.detect_count,
            "frame_ref": event.frame_ref,
            "captured_at": event.captured_at,
            "recorded_at": event.recorded_at,
        },
    )


def broadcast_alert_opened(alert):
    broadcast(
        "alert.opened",
        {
            "id": alert.id,
            "alert_type": alert.alert_type,
            "device_id": alert.device_id,
            "inference_event_id": alert.inference_event_id,
            "message": alert.message,
            "gap_started_at": alert.gap_started_at,
            "created_at": alert.created_at,
        },
    )


def broadcast_session_changed(session):
    # 작업자·관리자 화면의 가동 상태 표시 (12 문서 10.2)
    broadcast(
        "session.changed",
        {
            "id": session.id,
            "status": session.status,
            "started_at": session.started_at,
            "ended_at": session.ended_at,
        },
    )


# ---------- 최종 판정 계산 · 검사 이력 조회 ----------


def final_decision_fields(event):
    """
    최종 판정(BR-23) = 가장 최근 정정 → 재검수 → AI 판정. 저장하지 않고 조회할 때 계산
    final_source = 최종 판정을 정한 출처 CORRECTION · REVIEW · AI (G7)
    event = 조회하는 표에서 검사 결과까지 가는 경로 (검사 요청은 "event", 재검수는 "inference_event")
    결과가 없는 검사 실패 줄은 둘 다 None
    """
    corrections = DecisionCorrection.objects.filter(
        inference_event=OuterRef(f"{event}__id")
    )
    latest_correction = corrections.order_by("-corrected_at", "-id").values(
        "after_decision"
    )[:1]
    review_decision = f"{event}__review__review_decision"
    return {
        "final_decision": Coalesce(
            Subquery(latest_correction), F(review_decision), F(f"{event}__decision")
        ),
        "final_source": Case(
            When(Exists(corrections), then=Value(FinalSource.CORRECTION)),
            When(
                Q(**{f"{review_decision}__isnull": False}),
                then=Value(FinalSource.REVIEW),
            ),
            When(Q(**{f"{event}__isnull": False}), then=Value(FinalSource.AI)),
            default=None,
            output_field=CharField(),
        ),
    }


def inspection_history():
    """
    검사 이력 (SCR-03-1): 결과가 있는 요청(SUCCESS)과 검사 실패(FAILED)를 최근 순으로 섞음
    행마다 최종 판정과 그 출처 (final_decision_fields)
    """
    return (
        InspectionJob.objects.filter(status__in=[JobStatus.SUCCESS, JobStatus.FAILED])
        .select_related("device", "event__ai_model", "event__review__reviewer")
        .annotate(**final_decision_fields("event"))
        .order_by("-scheduled_at", "-id")
    )


def inspection_detail_history():
    """
    검사 이력 상세: 이물 목록, 정정 이력(오래된 순), AI 호출 시도(시도 번호 순, G4)까지 함께 읽음
    시도는 원천 응답 로그에서 번호 · 상태 · 시각만 쓰므로 요청 · 응답 본문은 읽지 않음
    """
    return inspection_history().prefetch_related(
        Prefetch(
            "event__detections",
            queryset=DetectionResult.objects.order_by("id"),
        ),
        Prefetch(
            "event__corrections",
            queryset=DecisionCorrection.objects.select_related("corrected_by").order_by(
                "corrected_at", "id"
            ),
        ),
        Prefetch(
            "raw_logs",
            queryset=RawInferenceLog.objects.defer(
                "request_payload", "response_payload"
            ).order_by("attempt_no"),
        ),
    )


def filter_inspection_history(queryset, filters):
    """
    기간(from·to, 촬영 날짜 BR-13), AI 판정(검사 실패 FAILED 포함), 최종 판정으로 거름
    회차시각은 촬영 시각을 회차 칸(검사 간격) 시작으로 내린 값이라 날짜가 같고, 검사 실패 줄에도 있어 이 칸으로 거름
    """
    if filters.get("from"):
        queryset = queryset.filter(scheduled_at__date__gte=filters["from"])
    if filters.get("to"):
        queryset = queryset.filter(scheduled_at__date__lte=filters["to"])
    decision = filters.get("decision")
    if decision == JobStatus.FAILED:
        queryset = queryset.filter(status=JobStatus.FAILED)
    elif decision:
        queryset = queryset.filter(event__decision=decision)
    if filters.get("final"):
        queryset = queryset.filter(final_decision=filters["final"])
    return queryset


# ---------- 육안 재검수 (U-03) ----------


def create_review(user, inference_event, review_decision, note=""):
    """
    U-03 육안 재검수 저장 + 같은 결과의 열린 판정불가 경보 자동 해소 (한 트랜잭션)
    결과당 1건이며 저장한 재검수는 고치지 않음 (틀렸으면 관리자가 판정 정정)
    """
    now = timezone.now()
    try:
        with transaction.atomic():
            review = ManualReview.objects.create(
                inference_event=inference_event,
                reviewer=user,
                review_decision=review_decision,
                note=note,
                reviewed_at=now,
            )
            alerts = list(
                Alert.objects.filter(
                    inference_event=inference_event,
                    alert_type=AlertType.UNKNOWN,
                    status=AlertStatus.OPEN,
                )
            )
            for alert in alerts:
                # 자동 해소라 해소자는 비워 둠
                alert.status = AlertStatus.RESOLVED
                alert.resolved_at = now
                alert.save(update_fields=["status", "resolved_at", "updated_at"])
            transaction.on_commit(lambda: broadcast_review_created(review))
            for alert in alerts:
                transaction.on_commit(
                    lambda alert=alert: broadcast_alert_resolved(alert)
                )
    except IntegrityError:
        # inference_event_id UNIQUE: 같은 결과를 이미 재검수함
        raise AlreadyReviewed()
    return review


def review_list(day=None):
    """
    그날 재검수 목록 (SCR-04-E08, SCR-05-E06, G1): 한국시간 재검수 시각 날짜, 최근 재검수 순
    day가 없으면 오늘. 최종 판정은 검사 이력과 같은 계산 (재검수 뒤 정정이 있으면 정정 판정)
    """
    day = day or timezone.localdate()
    return (
        ManualReview.objects.filter(reviewed_at__date=day)
        .select_related("reviewer", "inference_event__job__device")
        .annotate(**final_decision_fields("inference_event"))
        .order_by("-reviewed_at", "-id")
    )


def broadcast_review_created(review):
    broadcast(
        "review.created",
        {
            "id": review.id,
            "inference_event_id": review.inference_event_id,
            "review_decision": review.review_decision,
            "reviewed_at": review.reviewed_at,
        },
    )


# ---------- 판정 정정 (U-05) ----------


def current_final_decision(event):
    """
    최종 판정 (BR-23): 가장 최근 정정 → 재검수 → AI 판정
    """
    correction = event.corrections.order_by("-corrected_at", "-id").first()
    if correction:
        return correction.after_decision
    review = ManualReview.objects.filter(inference_event=event).first()
    if review:
        return review.review_decision
    return event.decision


def create_correction(user, job, after_decision, correction_reason):
    """
    U-05 판정 정정 (관리자): AI 판정·재검수 판정은 고치지 않고 정정 1줄을 추가 (BR-22)
    정정 전 판정 = 정정 직전 최종 판정
    """
    with transaction.atomic():
        # 두 관리자가 동시에 정정해도 정정 전 판정이 어긋나지 않게 결과 행을 잠금
        event = InferenceEvent.objects.select_for_update().filter(job=job).first()
        if event is None:
            raise CorrectionRejected(
                "검사 결과가 없는 요청(검사 실패)은 정정할 수 없습니다."
            )
        before_decision = current_final_decision(event)
        if before_decision == Decision.UNKNOWN:
            raise CorrectionRejected(
                "판정불가 결과는 먼저 재검수해야 정정할 수 있습니다."
            )
        if before_decision == after_decision:
            raise CorrectionRejected("정정 전과 같은 판정입니다.")
        correction = DecisionCorrection.objects.create(
            inference_event=event,
            corrected_by=user,
            before_decision=before_decision,
            after_decision=after_decision,
            correction_reason=correction_reason,
        )
        transaction.on_commit(lambda: broadcast_correction_created(correction))
    return correction


def correction_list(day=None):
    """
    그날 판정 정정 이력 (SCR-05-E06, G2): 한국시간 정정 시각 날짜, 최근 정정 순
    day가 없으면 오늘. 같은 결과를 두 번 정정하면 2줄 (KPI-15 정정 건수와 같은 기준)
    """
    day = day or timezone.localdate()
    return (
        DecisionCorrection.objects.filter(corrected_at__date=day)
        .select_related("corrected_by", "inference_event")
        .order_by("-corrected_at", "-id")
    )


def broadcast_correction_created(correction):
    broadcast(
        "correction.created",
        {
            "id": correction.id,
            "inference_event_id": correction.inference_event_id,
            "before_decision": correction.before_decision,
            "after_decision": correction.after_decision,
            "corrected_at": correction.corrected_at,
        },
    )


# ---------- 실시간 현황 · 오늘 KPI ----------


def build_live_state(now=None):
    """
    SCR-02 실시간 현황: 화면 진입과 WebSocket 재연결 때 한 번에 받는 값
    가동 세션, 카메라 상태, 최신 결과 20건(검사 실패 줄 포함), 열린 경보, 오늘 해소된 경보, 오늘 KPI
    """
    now = now or timezone.now()
    monitor = Device.objects.filter(
        device_role=DeviceRole.MONITOR, is_active=True
    ).first()
    window = timedelta(seconds=settings.FLOW_WINDOW_SEC)
    return {
        "session": get_running_session(),
        "cameras": Device.objects.filter(is_active=True).order_by("device_role"),
        # 감시 카메라 움직임이 1분 안에 있으면 배추가 흐르는 중 (BR-06과 같은 기준)
        "line_flowing": bool(
            monitor
            and monitor.last_motion_at
            and monitor.last_motion_at >= now - window
        ),
        "active_model": AIModel.objects.filter(is_active=True).first(),
        "rule_version": settings.RULE_VERSION,
        "recent": inspection_history()[:20],
        "open_alerts": Alert.objects.filter(status=AlertStatus.OPEN)
        .select_related("device", "resolved_by")
        .order_by("-created_at", "-id"),
        # 한국시간 오늘 해소된 경보, 판정불가 포함, 최근 해소 순 (G3)
        "resolved_alerts_today": Alert.objects.filter(
            status=AlertStatus.RESOLVED, resolved_at__date=timezone.localdate(now)
        )
        .select_related("device", "resolved_by")
        .order_by("-resolved_at", "-id"),
        "kpi": today_kpi(now),
    }


def today_kpi(now):
    """
    오늘 KPI (05 문서 KPI-01~09, KPI-13~16): Mart가 아니라 정제 테이블에서 바로 계산
    날짜 기준은 한국시간, 결과는 촬영 시각(captured_at), 요청은 회차시각(scheduled_at),
    검사 공백은 공백 시작(gap_started_at) (BR-13), 정정은 정정 시각(corrected_at, 정정 목록과 같음)
    분모가 0인 비율은 N/A(None)
    """
    today = timezone.localdate(now)
    by_decision = {
        "ok": Count("id", filter=Q(decision=Decision.OK)),
        "ng": Count("id", filter=Q(decision=Decision.NG)),
        "unknown": Count("id", filter=Q(decision=Decision.UNKNOWN)),
    }
    events = InferenceEvent.objects.filter(captured_at__date=today)
    counts = events.aggregate(total=Count("id"), **by_decision)
    last_30m = InferenceEvent.objects.filter(
        captured_at__gt=now - timedelta(minutes=30), captured_at__lte=now
    ).aggregate(**by_decision)
    jobs = InspectionJob.objects.filter(scheduled_at__date=today).aggregate(
        finished=Count(
            "id", filter=Q(status__in=[JobStatus.SUCCESS, JobStatus.FAILED])
        ),
        failed=Count("id", filter=Q(status=JobStatus.FAILED)),
        avg_ai_ms=Avg(Cast(KT("durations_ms__ai_http"), FloatField())),
    )
    # KPI-14: 최종 판정은 검사 이력과 같은 계산 (BR-23). 재검수 전 판정불가는 분모에서 빠짐
    finals = (
        InspectionJob.objects.filter(event__captured_at__date=today)
        .annotate(**final_decision_fields("event"))
        .aggregate(
            ok=Count("id", filter=Q(final_decision=Decision.OK)),
            ng=Count("id", filter=Q(final_decision=Decision.NG)),
        )
    )
    hourly = (
        events.annotate(hour=ExtractHour("captured_at"))
        .values("hour")
        .annotate(**by_decision)
        .order_by("hour")
    )
    return {
        "date": today,
        **counts,
        "defect_rate": percent(counts["ng"], counts["ok"] + counts["ng"]),
        "defect_rate_30m": percent(last_30m["ng"], last_30m["ok"] + last_30m["ng"]),
        "unknown_rate": percent(counts["unknown"], counts["total"]),
        "failure_rate": percent(jobs["failed"], jobs["finished"]),
        "avg_ai_ms": (
            round(jobs["avg_ai_ms"]) if jobs["avg_ai_ms"] is not None else None
        ),
        "review_waiting": InferenceEvent.objects.filter(
            decision=Decision.UNKNOWN, review__isnull=True
        ).count(),
        # 검사 공백 경보가 열려 있으면 화면 불량률 칸에 "검사 공백 중"
        "gap_open": Alert.objects.filter(
            alert_type=AlertType.INSPECTION_GAP, status=AlertStatus.OPEN
        ).exists(),
        "gap_minutes": gap_minutes(today, now),
        "final_ok": finals["ok"],
        "final_ng": finals["ng"],
        "final_defect_rate": percent(finals["ng"], finals["ok"] + finals["ng"]),
        "correction_count": correction_list(today).count(),
        "hourly": list(hourly),
    }


def gap_minutes(day, now):
    """
    KPI-13 검사 공백 시간: 그날 시작한 검사 공백 경보마다 (공백 끝 − 공백 시작)을 분 단위로 올려 더함
    (09 문서 3.7 · 10 문서 검증 쿼리와 같은 순서라 일별 집계 mart_daily.gap_minutes에 다시 씀)
    날짜는 한국시간 공백 시작 기준 (BR-13). 진행 중인 공백(끝이 비어 있음)은 지금까지
    """
    gaps = Alert.objects.filter(
        alert_type=AlertType.INSPECTION_GAP, gap_started_at__date=day
    ).values_list("gap_started_at", "gap_ended_at")
    minute = timedelta(minutes=1)
    return sum(
        math.ceil(max((ended_at or now) - started_at, timedelta()) / minute)
        for started_at, ended_at in gaps
    )


def percent(part, whole):
    """
    비율(%) 소수 첫째 자리, 분모가 0이면 N/A(None)
    """
    return round(part * 100 / whole, 1) if whole else None


# ---------- PL-07 재판정 (관리 명령 rejudge) ----------
# 10번 로그 자리(265 · 321 · 435행)를 밀지 않게 파일 끝에 둠

REJUDGE_RESOLVE_NOTE = "재판정으로 판정 변경"


@dataclass
class RejudgeChange:
    """
    결과 1건의 재판정에서 바뀐 것 (출력용): 판정 전 · 뒤, 근거, 검출 수 전 · 뒤
    """

    job_id: int
    captured_at: datetime
    before: str
    after: str
    reasons: list
    detections_before: int
    detections_after: int

    @property
    def decision_changed(self):
        return self.before != self.after

    @property
    def detections_changed(self):
        return self.detections_before != self.detections_after


@dataclass
class RejudgeDay:
    """
    하루 재판정 결과: 결과 수, 기록을 고친 결과 수, 판정 · 검출이 바뀐 결과, 성공 원천이 없어 건너뛴 요청,
    판정불가 경보 연 수 · 해소한 수, 끝난 뒤 재검수 대기 수
    """

    day: object
    total: int = 0
    updated: int = 0
    changes: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    opened: int = 0
    resolved: int = 0
    review_waiting: int = 0

    @property
    def redetected(self):
        return sum(change.detections_changed for change in self.changes)

    @property
    def decision_changes(self):
        return sum(change.decision_changed for change in self.changes)


def rejudge_day(day, dry_run=False):
    """
    PL-07 재판정 하루 (12 문서 5.7): 그날(한국시간 촬영 시각) 성공 요청의 결과를 마지막 성공 원천(HTTP 200)으로
    지금 판정 규칙(settings DETECT_MIN_CONF · NG_CONF · RULE_VERSION)에 맞춰 다시 판정. 날짜마다 한 트랜잭션
    - 결과의 판정 · 근거 · 규칙 버전 · 검출 수 · 예측 라벨을 고치고, 저장 기준을 넘는 검출이 달라지면 검출을 다시 만듦
    - 새로 UNKNOWN이고 재검수가 없으면 판정불가 경보를 열고, UNKNOWN에서 바뀐 결과의 열린 판정불가 경보는 시스템이 해소
    - 바꾸지 않는 것: 원천, 재검수, 정정, 요청 상태, 이미 해소된 경보. dry_run이면 계산만 하고 저장 안 함
    """
    result = RejudgeDay(day)
    with transaction.atomic():
        # 그 사이 검사 · 재검수가 같은 결과를 바꾸지 않게 결과 행을 잠금 (SQLite는 건너뜀)
        events = list(
            InferenceEvent.objects.select_for_update(of=("self",))
            .filter(captured_at__date=day, job__status=JobStatus.SUCCESS)
            .select_related("job", "job__device", "review")
            .prefetch_related(
                Prefetch("detections", queryset=DetectionResult.objects.order_by("id"))
            )
            .order_by("captured_at", "id")
        )
        # 요청마다 마지막 성공 원천 (시도 번호 순으로 덮어써 마지막이 남음)
        raw_logs = {
            raw_log.job_id: raw_log
            for raw_log in RawInferenceLog.objects.filter(
                job_id__in=[event.job_id for event in events], http_status=200
            ).order_by("job_id", "attempt_no")
        }
        result.total = len(events)
        for event in events:
            raw_log = raw_logs.get(event.job_id)
            payload = raw_log.response_payload if raw_log else None
            if payload is None or not is_valid_response(payload):
                result.skipped.append(event.job_id)
            else:
                rejudge_event(event, payload, result, dry_run)
            if event.decision == Decision.UNKNOWN and not hasattr(event, "review"):
                result.review_waiting += 1
    return result


def rejudge_event(event, payload, result, dry_run):
    """
    결과 1건 다시 판정 (refine_inference와 같은 계산). 바뀐 것이 있으면 result에 더하고, dry_run이 아니면 저장
    event의 판정은 새 값으로 바꿔 둠 (재검수 대기 수를 새 판정으로 셈)
    """
    max_confidence = max(
        (d["box_confidence"] for d in payload["detections"]), default=None
    )
    decision, reasons = judge(
        payload["detections"], payload["frame_quality"], max_confidence
    )
    detections = [
        d
        for d in payload["detections"]
        if d["box_confidence"] >= settings.DETECT_MIN_CONF
    ]
    old_rows = [
        (row.class_id, row.class_name, row.box_confidence, row.bbox)
        for row in event.detections.all()
    ]
    new_rows = [
        (d["class_id"], d["class_name"], d["box_confidence"], d["bbox"])
        for d in detections
    ]
    fields = {
        "predicted_label": "foreign_object" if detections else "clean",
        "max_confidence": max_confidence,
        "decision": decision,
        "rule_version": settings.RULE_VERSION,
        "detect_count": len(detections),
        "reasons": reasons,
    }
    updates = {
        name: value for name, value in fields.items() if getattr(event, name) != value
    }
    if not updates and old_rows == new_rows:
        return
    before = event.decision
    result.updated += 1
    if before != decision or old_rows != new_rows:
        result.changes.append(
            RejudgeChange(
                event.job_id,
                event.captured_at,
                before,
                decision,
                reasons,
                len(old_rows),
                len(new_rows),
            )
        )
    for name, value in updates.items():
        setattr(event, name, value)
    if not dry_run and updates:
        event.save(update_fields=[*updates, "updated_at"])
    if not dry_run and old_rows != new_rows:
        event.detections.all().delete()
        DetectionResult.objects.bulk_create(
            [
                DetectionResult(
                    inference_event=event,
                    class_id=d["class_id"],
                    class_name=d["class_name"],
                    box_confidence=d["box_confidence"],
                    bbox=d["bbox"],
                )
                for d in detections
            ]
        )
    if before != Decision.UNKNOWN and decision == Decision.UNKNOWN:
        open_rejudge_alert(event, result, dry_run)
    elif before == Decision.UNKNOWN and decision != Decision.UNKNOWN:
        resolve_rejudge_alerts(event, result, dry_run)


def open_rejudge_alert(event, result, dry_run):
    """
    새로 UNKNOWN: 재검수가 없고 열린 판정불가 경보도 없으면 1건 (BR-05, refine_inference와 같은 경보)
    """
    if hasattr(event, "review"):
        return
    if Alert.objects.filter(
        inference_event=event, alert_type=AlertType.UNKNOWN, status=AlertStatus.OPEN
    ).exists():
        return
    result.opened += 1
    if dry_run:
        return
    alert = Alert.objects.create(
        alert_type=AlertType.UNKNOWN,
        inference_event=event,
        device=event.job.device,
        message="판정불가: 육안 재검수 필요",
    )
    transaction.on_commit(lambda: broadcast_alert_opened(alert))


def resolve_rejudge_alerts(event, result, dry_run):
    """
    UNKNOWN에서 바뀜: 그 결과의 열린 판정불가 경보를 시스템이 해소 (해소자 없음, 사유 = 재판정으로 판정 변경)
    """
    alerts = list(
        Alert.objects.filter(
            inference_event=event, alert_type=AlertType.UNKNOWN, status=AlertStatus.OPEN
        )
    )
    result.resolved += len(alerts)
    if dry_run:
        return
    now = timezone.now()
    for alert in alerts:
        alert.status = AlertStatus.RESOLVED
        alert.resolved_at = now
        alert.resolve_note = REJUDGE_RESOLVE_NOTE
        alert.save(
            update_fields=["status", "resolved_at", "resolve_note", "updated_at"]
        )
        transaction.on_commit(lambda alert=alert: broadcast_alert_resolved(alert))
