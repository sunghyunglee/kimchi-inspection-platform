"""
카메라 장치 테이블: 검사 카메라 · 감시 카메라의 등록 정보와 최신 수신 · 움직임 시각
"""

from django.db import models


class DeviceRole(models.TextChoices):
    INSPECTION = "INSPECTION", "검사 카메라"
    MONITOR = "MONITOR", "감시 카메라"


class DeviceType(models.TextChoices):
    MOCK = "MOCK", "MOCK"
    USB = "USB", "USB"
    JETSON = "JETSON", "JETSON"


class Device(models.Model):
    """
    카메라 장치
    """

    device_code = models.CharField("장치코드", max_length=30, unique=True)
    device_name = models.CharField("장치명", max_length=50)
    device_role = models.CharField(
        "장치역할", max_length=10, choices=DeviceRole.choices
    )
    device_type = models.CharField(
        "장치종류", max_length=10, choices=DeviceType.choices
    )
    is_active = models.BooleanField("사용여부", default=False)
    last_seen_at = models.DateTimeField("최종수신일시", null=True, blank=True)
    last_motion_at = models.DateTimeField("최종움직임일시", null=True, blank=True)
    motion_started_at = models.DateTimeField("흐름시작일시", null=True, blank=True)
    created_at = models.DateTimeField("생성일시", auto_now_add=True)
    updated_at = models.DateTimeField("수정일시", auto_now=True)

    class Meta:
        db_table = "device"
        verbose_name = "카메라 장치"
        verbose_name_plural = "카메라 장치"
        constraints = [
            # CK-02
            models.CheckConstraint(
                condition=models.Q(device_role__in=DeviceRole.values)
                & models.Q(device_type__in=DeviceType.values),
                name="ck_device_role_type",
            ),
            # CK-03
            models.UniqueConstraint(
                fields=["device_role"],
                condition=models.Q(is_active=True),
                name="uq_device_active_role",
            ),
            # CK-17
            models.CheckConstraint(
                condition=models.Q(device_role=DeviceRole.MONITOR)
                | models.Q(last_motion_at__isnull=True, motion_started_at__isnull=True),
                name="ck_device_monitor_motion",
            ),
        ]

    def __str__(self):
        return self.device_code
