import logging
import time
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime

from apps.ai_gateway.models import RawInferenceLog
from apps.ai_gateway.services import call_predict
from apps.alerts.models import Alert, AlertStatus, AlertType
from apps.common.realtime import broadcast
from apps.devices.models import Device, DeviceRole
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from .models import InspectionJob, InspectionSession, JobStatus, SessionStatus

logger = logging.getLogger(__name__)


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


def get_running_session():
    return (
        InspectionSession.objects.select_related("started_by")
        .filter(status=SessionStatus.RUNNING)
        .first()
    )


def start_session(user):
    """
    U-01 검사 시작: RUNNING 세션 INSERT (검사 주기 60초 기본값)
    """
    running = get_running_session()
    if running:
        raise SessionAlreadyRunning(running)
    try:
        with transaction.atomic():
            return InspectionSession.objects.create(started_by=user)
    except IntegrityError:
        # [검사 시작] 연타로 두 요청이 동시에 들어와 CK-06에 걸린 경우 (TC-05)
        raise SessionAlreadyRunning(get_running_session())


def stop_session(user, end_note=""):
    """
    U-02 검사 종료·종료 보고: 상태·종료자·종료 시각·특이사항을 한 번에 저장 (BR-24)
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
    return session


@dataclass
class JobRequest:
    """
    PL-01 결과. 요청을 만들지 않았으면 job은 None이고 skip_reason에 이유
    frame_ref·captured_at은 PL-02 요청 본문에 그대로 씀
    """

    job: InspectionJob | None = None
    frame_ref: str = ""
    captured_at: datetime | None = None
    skip_reason: str = ""


def find_latest_frame(after, now):
    """
    오늘 폴더(frames/YYYY/MM/DD/HHMMSS.jpg)에서 after 이후에 찍힌 가장 최근 사진 1장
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
        if captured_at > now or (after and captured_at <= after):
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
    PL-01 요청 생성: 가동 중 세션 + 사용 중 검사 카메라 + 새 사진이 있을 때만
    카메라 최종 수신 시각 갱신, 검사 공백 경보 해소, 요청 INSERT를 한 트랜잭션으로
    """
    now = now or timezone.now()
    session = get_running_session()
    if session is None:
        return JobRequest(skip_reason="가동 중인 검사가 없습니다.")
    camera = Device.objects.filter(
        device_role=DeviceRole.INSPECTION, is_active=True
    ).first()
    if camera is None:
        logger.warning("사용 중인 검사 카메라가 없습니다 (FR-03 설정 누락)")
        return JobRequest(skip_reason="사용 중인 검사 카메라가 없습니다.")
    frame = find_latest_frame(after=camera.last_seen_at, now=now)
    if frame is None:
        # BR-15: 라인 정지·검사 공백 구간은 요청도 실패도 만들지 않음
        return JobRequest(skip_reason="새 사진이 없습니다.")

    path, captured_at = frame
    scheduled_at = captured_at.replace(second=0, microsecond=0)
    try:
        with transaction.atomic():
            camera.last_seen_at = now
            camera.save(update_fields=["last_seen_at", "updated_at"])
            gap = Alert.objects.filter(
                device=camera,
                alert_type=AlertType.INSPECTION_GAP,
                status=AlertStatus.OPEN,
            ).first()
            if gap:
                # BR-07: 사진 1장이 다시 들어오면 검사 공백 경보 자동 해소
                gap.status = AlertStatus.RESOLVED
                gap.gap_ended_at = now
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
            )
            transaction.on_commit(lambda: broadcast_device_status(camera))
            if gap:
                transaction.on_commit(lambda: broadcast_alert_resolved(gap))
    except IntegrityError:
        # 같은 회차를 이미 만듦 (TC-05), 카메라 갱신도 함께 취소됨
        return JobRequest(skip_reason="같은 회차 요청이 이미 있습니다.")

    return JobRequest(
        job=job,
        frame_ref=path.relative_to(settings.MEDIA_ROOT).as_posix(),
        captured_at=captured_at,
    )


def run_inference(job_id, frame_ref, captured_at):
    """
    PL-02 AI 호출 · 원천 저장 (트랜잭션 밖에서 호출)
    시도마다 원천 1줄을 바로 커밋하고, 4번 모두 실패하면 요청을 FAILED로 닫음
    HTTP 200을 받으면 그 원천을 돌려줌 (정제 PL-03은 다음 단계에서 이어 붙임)
    """
    # 같은 작업이 두 번 전달돼도 한 번만 실행 (조건부 UPDATE)
    started = InspectionJob.objects.filter(id=job_id, status=JobStatus.PENDING).update(
        status=JobStatus.RUNNING, updated_at=timezone.now()
    )
    if not started:
        return None
    job = InspectionJob.objects.select_related("device").get(id=job_id)

    frame_path = settings.MEDIA_ROOT / frame_ref
    if not frame_path.is_file():
        fail_job(job, "frame not found")
        return None

    form_fields = {
        "request_key": str(job.request_key),
        "device_code": job.device.device_code,
        "frame_ref": frame_ref,
        "captured_at": captured_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    errors = []
    max_attempts = settings.AI_MAX_RETRY + 1
    for attempt_no in range(1, max_attempts + 1):
        requested_at = timezone.now()
        result = call_predict(frame_path, form_fields)
        received_at = timezone.now()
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
            return None
        if result.http_status == 200:
            return raw_log
        errors.append(result.error)
        if attempt_no < max_attempts:
            time.sleep(settings.AI_RETRY_BACKOFF_SEC[attempt_no - 1])

    # 예: FastAPI timeout x4 / FastAPI timeout x3, HTTP 500 x1
    summary = ", ".join(f"{error} x{count}" for error, count in Counter(errors).items())
    fail_job(job, f"FastAPI {summary}")
    return None


def fail_job(job, error_message):
    """
    요청 실패: FAILED, 오류 메시지, 완료 시각, 생성부터 완료까지 걸린 시간
    FAILED는 불량(NG)이 아니며 재검수 대기에도 들어가지 않음
    """
    finished_at = timezone.now()
    with transaction.atomic():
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


def ms_between(start, end):
    return round((end - start).total_seconds() * 1000)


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
