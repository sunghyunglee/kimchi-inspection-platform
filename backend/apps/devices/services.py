"""
카메라 업무 로직: 등록 · 수정(같은 역할의 사용 중 카메라는 1대), 감시 카메라 최신 값 갱신(PL-08)
"""

from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.exceptions import APIException

from .models import Device


class ActiveDeviceConflict(APIException):
    """
    같은 역할에 사용 중 카메라가 이미 있음 (CK-03). 자동 교체 없음
    """

    status_code = status.HTTP_409_CONFLICT
    default_detail = (
        "같은 역할에 사용 중인 카메라가 있습니다. 먼저 기존 카메라를 사용 중지하세요."
    )
    default_code = "active_device_conflict"


def check_active_role(device_role, exclude_id=None):
    """
    같은 역할에 사용 중 카메라가 있으면 409
    """
    others = Device.objects.filter(device_role=device_role, is_active=True)
    if exclude_id is not None:
        others = others.exclude(pk=exclude_id)
    current = others.first()
    if current:
        raise ActiveDeviceConflict(
            f"사용 중인 카메라({current.device_code})가 있습니다. "
            "먼저 기존 카메라를 사용 중지하세요."
        )


def create_device(**data):
    """
    카메라 등록. 사용 중으로 등록하면 같은 역할에 사용 중 카메라가 없어야 함
    """
    try:
        with transaction.atomic():
            if data.get("is_active"):
                check_active_role(data["device_role"])
            return Device.objects.create(**data)
    except IntegrityError:
        # 동시에 두 요청이 들어와 DB 제약(CK-03)에 걸린 경우
        raise ActiveDeviceConflict()


def update_device(device, **data):
    """
    이름 변경, 사용 중 지정·사용 중지
    """
    try:
        with transaction.atomic():
            if data.get("is_active") and not device.is_active:
                check_active_role(device.device_role, exclude_id=device.pk)
            for field, value in data.items():
                setattr(device, field, value)
            device.save(update_fields=[*data, "updated_at"])
    except IntegrityError:
        raise ActiveDeviceConflict()
    return device


def update_monitor_motion(monitor, now, moving):
    """
    PL-08 2·3단계 (12 문서 5.8): 감시 카메라 영상을 받았을 때 최신 값 3개만 갱신 (BR-17)
    받으면 last_seen_at, 움직이면 last_motion_at
    마지막 움직임이 흐름 판단 창(FLOW_WINDOW_SEC)보다 오래되면 흐름 끝(motion_started_at NULL)
    흐름 시작(motion_started_at) = 흐름이 끝난 뒤(또는 처음) 다시 움직인 시각
    영상이 끊겨 흐름 끝을 적지 못했어도, 다시 움직일 때 마지막 움직임이 오래됐으면 새 흐름으로 봄
    지금은 라인 시뮬레이터가 부르고, PL-08 watch_monitor_camera가 생기면 프레임 차이 결과로 부름
    """
    flow_ended = (
        monitor.last_motion_at is None
        or monitor.last_motion_at < now - timedelta(seconds=settings.FLOW_WINDOW_SEC)
    )
    monitor.last_seen_at = now
    if moving:
        if flow_ended or monitor.motion_started_at is None:
            monitor.motion_started_at = now
        monitor.last_motion_at = now
    elif flow_ended:
        monitor.motion_started_at = None
    monitor.save(
        update_fields=[
            "last_seen_at",
            "last_motion_at",
            "motion_started_at",
            "updated_at",
        ]
    )
    return monitor
