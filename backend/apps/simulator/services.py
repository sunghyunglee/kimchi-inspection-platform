"""
라인 시뮬레이터 (개발용). 모델이 없고 다른 앱을 부르기만 함 (이 앱을 부르는 앱은 없음)
카메라 쪽만 흉내 냄: 검사 간격마다 검사 카메라 사진 1장 저장(12 문서 2장), 감시 카메라 값 갱신(5.8 2·3단계)
검사 접수(PL-01 → 큐) · 경보 점검(PL-05) · 감시 카메라 판단(PL-08)은 Celery Beat가 함 (settings CELERY_BEAT_SCHEDULE)
"""

import shutil
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from apps.devices.models import Device, DeviceRole
from apps.devices.services import update_monitor_motion
from django.conf import settings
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
    """

    pauses: list = field(default_factory=list)
    gaps: list = field(default_factory=list)
    monitor_offs: list = field(default_factory=list)
    images: list = field(default_factory=list)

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
    number = photo_number(now)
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
    검사 카메라 사진 1장: FRAME_DIR/YYYY/MM/DD/HHMMSS.jpg (한국 시간, find_latest_frame과 같은 규칙)
    images가 있으면 사진 자리 번호로 돌려 쓰고, 없으면 시각을 적은 회색 JPG
    회색 JPG는 Mock용: 실제 AI 서버는 흐림(frame_quality blur)으로 판단할 수 있음
    .part 이름으로 다 쓴 뒤 .jpg로 바꿈 → 검사 접수가 반쯤 쓴 사진을 고르지 않음 (실제 카메라도 같은 약속)
    """
    local = timezone.localtime(now)
    path = settings.FRAME_DIR / local.strftime("%Y/%m/%d") / f"{local:%H%M%S}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.part")
    if plan.images:
        shutil.copyfile(plan.images[number % len(plan.images)], part)
    else:
        image = Image.new("RGB", (640, 480), (90, 90, 90))
        ImageDraw.Draw(image).text(
            (24, 24), f"{local:%Y-%m-%d %H:%M:%S}", fill=(255, 255, 255)
        )
        image.save(part, "JPEG")
    part.replace(path)
    return path.relative_to(settings.MEDIA_ROOT).as_posix()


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
