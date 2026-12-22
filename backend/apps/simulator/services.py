"""
라인 시뮬레이터 (개발용). 모델이 없고 다른 앱을 부르기만 함 (이 앱을 부르는 앱은 없음)
카메라 쪽: 매 분 정각 검사 카메라 사진 1장 저장(12 문서 2장), 감시 카메라 값 갱신(5.8 2·3단계)
Beat 대신 쪽: 매 분 INSPECTION_JOB_OFFSET_SEC초에 검사 1회 접수(PL-01 → 큐), 매 분 30초에 경보 점검(PL-05)
Celery Beat가 생기면(10번) Beat 대신 쪽만 걷어내고 카메라 쪽은 그대로 씀
"""

import shutil
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from apps.alerts.models import Alert, AlertStatus, AlertType
from apps.alerts.services import check_alerts
from apps.devices.models import Device, DeviceRole
from apps.devices.services import update_monitor_motion
from apps.inspections.services import create_inspection_job
from apps.inspections.tasks import enqueue_inference
from django.conf import settings
from django.utils import timezone
from PIL import Image, ImageDraw

# 한 걸음 = 5초. 사진(0초), 검사(5초), 감시 카메라(10초마다), 경보 점검(30초)이 모두 5초 자리
STEP_SEC = 5
ALERT_CHECK_SECOND = 30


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
    images: 돌려 쓸 사진. 비어 있으면 시각을 적은 회색 JPG를 만듦
    run_jobs: False면 카메라 쪽만 (검사·경보 점검을 Beat가 맡을 때)
    """

    pauses: list = field(default_factory=list)
    gaps: list = field(default_factory=list)
    images: list = field(default_factory=list)
    run_jobs: bool = True

    def is_paused(self, now):
        return any(window.contains(now) for window in self.pauses)

    def is_gap(self, now):
        return any(window.contains(now) for window in self.gaps)


def next_step(now):
    """
    now 다음 5초 자리 (실제 시간 루프가 이 시각까지 기다림)
    """
    now = now.replace(microsecond=0)
    return now + timedelta(seconds=STEP_SEC - now.second % STEP_SEC)


def tick(plan, now):
    """
    한 걸음. now = 5초 자리 시각. 한 일을 글 줄 목록으로 돌려줌
    같은 걸음 안 순서: 사진 → 감시 카메라 → 검사 → 경보 점검
    """
    lines = []
    if now.second == 0 and not (plan.is_paused(now) or plan.is_gap(now)):
        lines.append(f"사진 저장 {save_frame(plan, now)}")
    if now.second % settings.MONITOR_CHECK_SEC == 0:
        lines += watch_monitor(plan, now)
    if plan.run_jobs:
        if now.second == settings.INSPECTION_JOB_OFFSET_SEC:
            lines += run_inspection(now)
        if now.second == ALERT_CHECK_SECOND:
            lines += run_alert_check(now)
    return lines


def save_frame(plan, now):
    """
    검사 카메라 사진 1장: FRAME_DIR/YYYY/MM/DD/HHMMSS.jpg (한국 시간, find_latest_frame과 같은 규칙)
    images가 있으면 분마다 돌려 쓰고, 없으면 시각을 적은 회색 JPG
    회색 JPG는 Mock용: 실제 AI 서버는 흐림(frame_quality blur)으로 판단할 수 있음
    """
    local = timezone.localtime(now)
    path = settings.FRAME_DIR / local.strftime("%Y/%m/%d") / f"{local:%H%M%S}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    if plan.images:
        minute = local.hour * 60 + local.minute
        shutil.copyfile(plan.images[minute % len(plan.images)], path)
    else:
        image = Image.new("RGB", (640, 480), (90, 90, 90))
        ImageDraw.Draw(image).text(
            (24, 24), f"{local:%Y-%m-%d %H:%M:%S}", fill=(255, 255, 255)
        )
        image.save(path, "JPEG")
    return path.relative_to(settings.MEDIA_ROOT).as_posix()


def watch_monitor(plan, now):
    """
    감시 카메라 영상 1장을 받은 것으로 침 (PL-08 대신). 멈춤 구간만 움직임 없음
    끊김 경보·자동 해소(5.8의 4~6단계)는 PL-08 몫이라 하지 않음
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


def run_inspection(now):
    """
    Beat 대신: 검사 1회 접수 (PL-01 요청 생성 → 큐). run_inspection_once와 같은 함수
    PL-02 AI 호출 · PL-03 정제는 Worker가 실행하므로 판정은 Worker 터미널 로그에 나옴
    """
    open_gaps = list(
        Alert.objects.filter(
            alert_type=AlertType.INSPECTION_GAP, status=AlertStatus.OPEN
        ).values_list("id", flat=True)
    )
    result = create_inspection_job(now=now)
    if result.job is None:
        return [f"검사 건너뜀: {result.skip_reason}"]
    job = result.job
    lines = [f"요청 {job.id} 생성: 회차 {timezone.localtime(job.scheduled_at):%H:%M}"]
    for alert in Alert.objects.filter(id__in=open_gaps, status=AlertStatus.RESOLVED):
        lines.append(
            f"경보 {alert.id} 자동 해소: 검사 공백 "
            f"{gap_span(alert.gap_started_at, alert.gap_ended_at)}"
        )
    task_id = enqueue_inference(job)
    if task_id:
        lines.append(f"큐에 넣음: task {task_id}")
    else:
        lines.append(f"검사 실패: {job.error_message}")
    return lines


def gap_span(start, end):
    """
    공백 구간 글. 같은 날이면 시각만, 날짜를 넘기면 월-일도 붙임
    """
    start, end = timezone.localtime(start), timezone.localtime(end)
    fmt = "%H:%M:%S" if start.date() == end.date() else "%m-%d %H:%M:%S"
    return f"{start:{fmt}}~{end:{fmt}}"


def run_alert_check(now):
    """
    Beat 대신: 경보 점검 1회 (PL-05). check_alerts_once와 같은 함수
    """
    result = check_alerts(now=now)
    lines = [
        f"경보 {alert.id} 생성: {alert.get_alert_type_display()} ({alert.device.device_code})"
        for alert in result.opened
    ]
    lines += [
        f"요청 {job.id} 실패 처리: {job.error_message}" for job in result.stale_jobs
    ]
    return lines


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
