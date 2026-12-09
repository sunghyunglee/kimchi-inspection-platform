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
