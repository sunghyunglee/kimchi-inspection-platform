"""
라인 시뮬레이터 (개발용). 모델이 없고 다른 앱을 부르기만 함 (이 앱을 부르는 앱은 없음)
카메라 쪽만 흉내 냄: 검사 간격마다 검사 카메라 사진 1장 저장(12 문서 2장), 감시 카메라 값 갱신(5.8 2·3단계)
실제 검사 카메라(카메라 API)를 쓸 때는 monitor_only로 감시 카메라 값만 씀
검사 접수(PL-01 → 큐) · 경보 점검(PL-05) · 감시 카메라 판단(PL-08)은 Celery Beat가 함 (settings CELERY_BEAT_SCHEDULE)
부하 시험(load_test 명령, 모니터링 실험)은 맨 아래: 요청 여러 건을 Beat 없이 한꺼번에 만듦
"""

import shutil
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from apps.accounts.models import User, UserRole
from apps.devices.models import Device, DeviceRole
from apps.devices.services import update_monitor_motion
from apps.inspections.models import InspectionJob, JobStatus
from apps.inspections.services import (
    SessionAlreadyRunning,
    frame_path_at,
    get_running_session,
    make_request_key,
    round_start,
    start_session,
    stop_session,
)
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw

# 한 걸음 = 1초. 사진(검사 간격마다), 감시 카메라(10초마다)가 모두 1초 자리
STEP_SEC = 1


@dataclass
class Window:
    """
    하루 중 구간 [start, end), 한국 시간
    """

    start: time
    end: time

    def contains(self, now):
        return self.start <= timezone.localtime(now).time() < self.end


def parse_window(text):
    """
    "12:00-13:00" → Window. 끝이 시작보다 늦어야 함
    """
    try:
        start, end = (
            datetime.strptime(part.strip(), "%H:%M").time() for part in text.split("-")
        )
    except ValueError:
        raise ValueError(f"구간 형식이 틀렸습니다: {text} (예: 12:00-13:00)") from None
    if end <= start:
        raise ValueError(f"구간 끝이 시작보다 늦어야 합니다: {text}")
    return Window(start, end)


@dataclass
class LinePlan:
    """
    pauses: 라인 멈춤(점심). 사진 없음, 감시 카메라 영상은 오지만 움직임 없음 (TC-07)
    gaps: 커넥터 빠짐. 움직임은 있고 사진만 없음 → 검사 공백 경보 (TC-08)
    monitor_offs: 감시 카메라 영상 끊김. 사진은 그대로, 감시 카메라 값을 쓰지 않음 → 끊김 경보 (TC-15)
    images: 돌려 쓸 사진. 비어 있으면 시각을 적은 회색 JPG를 만듦
    monitor_only: 감시 카메라 값만 씀. 검사 카메라 사진은 실제 카메라가 카메라 API로 보냄
    """

    pauses: list = field(default_factory=list)
    gaps: list = field(default_factory=list)
    monitor_offs: list = field(default_factory=list)
    images: list = field(default_factory=list)
    monitor_only: bool = False

    def is_paused(self, now):
        return any(window.contains(now) for window in self.pauses)

    def is_gap(self, now):
        return any(window.contains(now) for window in self.gaps)

    def is_monitor_off(self, now):
        return any(window.contains(now) for window in self.monitor_offs)


def next_step(now):
    """
    now 다음 1초 자리 (실제 시간 루프가 이 시각까지 기다림)
    """
    return now.replace(microsecond=0) + timedelta(seconds=STEP_SEC)


def photo_number(now):
    """
    오늘 몇 번째 사진 자리인지 (한국 시간 0시부터 검사 간격 단위). 자리에 딱 맞지 않으면 None
    검사 간격 60초면 매 분 정각
    """
    local = timezone.localtime(now)
    seconds = local.hour * 3600 + local.minute * 60 + local.second
    number, rest = divmod(seconds, settings.INSPECTION_INTERVAL_SEC)
    return None if rest else number


def tick(plan, now):
    """
    한 걸음. now = 1초 자리 시각. 한 일을 글 줄 목록으로 돌려줌
    같은 걸음 안 순서: 사진 → 감시 카메라
    """
    lines = []
    number = None if plan.monitor_only else photo_number(now)
    if number is not None and not (plan.is_paused(now) or plan.is_gap(now)):
        lines.append(f"사진 저장 {save_frame(plan, now, number)}")
    if now.second % settings.MONITOR_CHECK_SEC == 0:
        before = now - timedelta(seconds=settings.MONITOR_CHECK_SEC)
        if plan.is_monitor_off(now):
            if not plan.is_monitor_off(before):
                lines.append("감시 카메라: 영상 끊김 (구간 시작)")
        else:
            if plan.is_monitor_off(before):
                lines.append("감시 카메라: 영상 다시 들어옴 (구간 끝)")
            lines += watch_monitor(plan, now)
    return lines


def save_frame(plan, now, number):
    """
    검사 카메라 사진 1장: FRAME_DIR/YYYY/MM/DD/HHMMSS.jpg (한국 시간, 카메라 API와 같은 frame_path_at)
    images가 있으면 사진 자리 번호로 돌려 쓰고, 없으면 시각을 적은 회색 JPG
    회색 JPG는 Mock용: 실제 AI 서버는 흐림(frame_quality blur)으로 판단할 수 있음
    .part 이름으로 다 쓴 뒤 .jpg로 바꿈 → 검사 접수가 반쯤 쓴 사진을 고르지 않음 (카메라 API도 같은 약속)
    """
    local = timezone.localtime(now)
    path = frame_path_at(now)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.part")
    if plan.images:
        shutil.copyfile(plan.images[number % len(plan.images)], part)
    else:
        save_gray_jpeg(part, f"{local:%Y-%m-%d %H:%M:%S}")
    part.replace(path)
    return path.relative_to(settings.MEDIA_ROOT).as_posix()


def save_gray_jpeg(path, text):
    """
    시각 등을 적은 회색 JPG 1장 (사진 폴더가 없을 때 · 부하 시험)
    """
    image = Image.new("RGB", (640, 480), (90, 90, 90))
    ImageDraw.Draw(image).text((24, 24), text, fill=(255, 255, 255))
    image.save(path, "JPEG")


def watch_monitor(plan, now):
    """
    감시 카메라 영상 1장을 받은 것으로 침 (5.8의 2·3단계). 멈춤 구간만 움직임 없음
    끊김 경보 · 자동 해소(4~6단계)는 Beat 감시 카메라 판단(alerts.watch_monitor_camera)이 함
    """
    monitor = Device.objects.filter(
        device_role=DeviceRole.MONITOR, is_active=True
    ).first()
    if monitor is None:
        return []
    started_before = monitor.motion_started_at
    update_monitor_motion(monitor, now, moving=not plan.is_paused(now))
    if monitor.motion_started_at and monitor.motion_started_at != started_before:
        return ["감시 카메라: 흐름 시작"]
    if started_before and monitor.motion_started_at is None:
        return ["감시 카메라: 흐름 끝 (1분 넘게 움직임 없음)"]
    return []


def check_cameras():
    """
    시작 전 확인: 사용 중 검사 카메라·감시 카메라가 없으면 알림 줄
    """
    lines = []
    for role, name in (
        (DeviceRole.INSPECTION, "검사 카메라"),
        (DeviceRole.MONITOR, "감시 카메라"),
    ):
        if not Device.objects.filter(device_role=role, is_active=True).exists():
            lines.append(
                f"사용 중인 {name}가 없습니다. /admin/ 또는 카메라 관리 API에서 지정하세요."
            )
    return lines


# ---------- 부하 시험 (load_test 명령, 모니터링 실험) ----------

# 부하 시험 세션의 검사 간격(초): 요청 N건이 1초 간격 회차 N개를 하나씩 차지 (같은 회차 UNIQUE를 피함)
LOAD_INTERVAL_SEC = 1
# 한 번에 넣는 요청 수 한도 (실험 B = 30건)
LOAD_MAX_COUNT = 50
# 시험 사진 폴더 (MEDIA_ROOT 아래). 검사 접수(find_latest_frame)는 frames/만 보므로 Beat가 고르지 않음
LOAD_DIR = "loadtest"


class LoadTestRefused(Exception):
    """
    부하 시험을 시작하지 않음: 가동 중인 검사 · 검사 카메라 · 관리자 계정
    """


@dataclass
class LoadRun:
    """
    부하 시험 1번: 시험용 세션 · 세션을 연 관리자 · 사진 · 만든 요청
    """

    session: object
    user: object
    frame_ref: str
    jobs: list


def start_load_test(count, now=None):
    """
    부하 시험 준비: 시험용 세션(간격 1초)을 열고, 시험 사진 1장을 만들고, 요청 count건을 만듦 (큐에는 아직 안 넣음)
    요청은 같은 사진을 1초 간격 회차로 나눠 씀 (실제 라인처럼 Beat가 1건씩 고르지 않고 한꺼번에)
    세션은 관리자 계정(가장 먼저 만든 활성 관리자)으로 열고, 시험 요청은 지우지 않음 (세션 종료 보고에 부하 시험이라 남김)
    실제 검사가 가동 중이면 거절: 실제 요청과 섞이지 않게
    """
    now = now or timezone.now()
    if get_running_session():
        raise LoadTestRefused(
            "가동 중인 검사가 있습니다. 작업자 화면에서 [검사 종료] 뒤 다시 실행하세요."
        )
    camera = Device.objects.filter(
        device_role=DeviceRole.INSPECTION, is_active=True
    ).first()
    if camera is None:
        raise LoadTestRefused("사용 중인 검사 카메라가 없습니다.")
    user = (
        User.objects.filter(role=UserRole.ADMIN, is_active=True).order_by("id").first()
    )
    if user is None:
        raise LoadTestRefused(
            "관리자 계정이 없습니다. python manage.py createsuperuser 뒤 다시 실행하세요."
        )
    try:
        session = start_session(user, interval_sec=LOAD_INTERVAL_SEC)
    except SessionAlreadyRunning:
        raise LoadTestRefused(
            "방금 다른 검사가 시작됐습니다. 다시 실행하세요."
        ) from None
    frame_ref = save_load_photo(now)
    first = round_start(session, session.started_at)
    with transaction.atomic():
        jobs = []
        for number in range(count):
            scheduled_at = first + timedelta(seconds=number * LOAD_INTERVAL_SEC)
            jobs.append(
                InspectionJob.objects.create(
                    session=session,
                    device=camera,
                    request_key=make_request_key(session.id, scheduled_at),
                    scheduled_at=scheduled_at,
                    frame_ref=frame_ref,
                    captured_at=scheduled_at,
                )
            )
    return LoadRun(session=session, user=user, frame_ref=frame_ref, jobs=jobs)


def save_load_photo(now):
    """
    시험 사진 1장: MEDIA_ROOT/loadtest/YYYY/MM/DD/HHMMSS.jpg (한국 시간). 같은 시험의 요청이 모두 이 사진을 씀
    """
    local = timezone.localtime(now)
    path = (
        settings.MEDIA_ROOT
        / LOAD_DIR
        / local.strftime("%Y/%m/%d")
        / f"{local:%H%M%S}.jpg"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    save_gray_jpeg(path, f"load test {local:%Y-%m-%d %H:%M:%S}")
    return path.relative_to(settings.MEDIA_ROOT).as_posix()


def close_load_session(run):
    """
    요청을 큐에 다 넣으면 시험용 세션을 바로 닫음. 실행은 세션과 상관없이 Worker가 계속함
    열어 두면 사진 · 감시 카메라 값이 없어 검사 공백 · 감시 끊김 경보가 시험 중에 열릴 수 있음
    """
    stop_session(
        run.user, end_note=f"부하 시험 load_test {len(run.jobs)}건 (시험 요청)"
    )


def load_progress(run):
    """
    지금까지 끝난 요청 수: (성공, 실패, 아직 안 끝남)
    """
    statuses = list(
        InspectionJob.objects.filter(id__in=[job.id for job in run.jobs]).values_list(
            "status", flat=True
        )
    )
    success = statuses.count(JobStatus.SUCCESS)
    failed = statuses.count(JobStatus.FAILED)
    return success, failed, len(statuses) - success - failed


def load_summary(run):
    """
    끝난 요청의 시간 (밀리초): Prometheus M04 · M06과 같은 구간을 DB에서 계산 → 지표와 맞춰 볼 수 있음
    - wait_ms_avg: 요청 생성 → Worker 시작 (M04 queue_wait), total_ms_avg · max: 요청 생성 → 끝 (M06 end_to_end)
    - span_ms: 첫 요청 생성 → 마지막 요청 끝 (시험 전체), retries: AI 서버를 다시 부른 횟수 합
    """
    jobs = InspectionJob.objects.filter(
        id__in=[job.id for job in run.jobs], finished_at__isnull=False
    )
    waits = [ms(job.created_at, job.started_at) for job in jobs if job.started_at]
    totals = [ms(job.created_at, job.finished_at) for job in jobs]
    return {
        "wait_ms_avg": average(waits),
        "total_ms_avg": average(totals),
        "total_ms_max": max(totals, default=0),
        "span_ms": (
            ms(
                min(job.created_at for job in jobs),
                max(job.finished_at for job in jobs),
            )
            if totals
            else 0
        ),
        "retries": sum(job.retry_count for job in jobs),
    }


def ms(start, end):
    return max(0, round((end - start).total_seconds() * 1000))


def average(values):
    return round(sum(values) / len(values)) if values else 0
