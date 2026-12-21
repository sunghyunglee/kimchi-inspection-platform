"""
경보 테이블: 판정불가(재검수 필요), 검사 공백, 감시 카메라 점검 · 끊김
"""

from django.conf import settings
from django.db import models


class AlertType(models.TextChoices):
    UNKNOWN = "UNKNOWN", "재검수 필요"
    INSPECTION_GAP = "INSPECTION_GAP", "검사 공백"
    MONITOR_CHECK = "MONITOR_CHECK", "감시 카메라 점검"
    MONITOR_OFFLINE = "MONITOR_OFFLINE", "감시 카메라 끊김"


class AlertStatus(models.TextChoices):
    OPEN = "OPEN", "해소 전"
    RESOLVED = "RESOLVED", "해소"


class Alert(models.Model):
    """
    경보
    """

    inference_event = models.ForeignKey(
        "inspections.InferenceEvent",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="alerts",
        verbose_name="검사결과",
    )
    device = models.ForeignKey(
        "devices.Device",
        on_delete=models.PROTECT,
        related_name="alerts",
        verbose_name="장치",
    )
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="resolved_alerts",
        verbose_name="해소자",
    )
    alert_type = models.CharField("경보종류", max_length=20, choices=AlertType.choices)
    message = models.CharField("메시지", max_length=255)
    status = models.CharField(
        "상태", max_length=10, choices=AlertStatus.choices, default=AlertStatus.OPEN
    )
    resolve_note = models.CharField("해소사유", max_length=255, blank=True, default="")
    gap_started_at = models.DateTimeField("공백시작일시", null=True, blank=True)
    gap_ended_at = models.DateTimeField("공백종료일시", null=True, blank=True)
    created_at = models.DateTimeField("생성일시", auto_now_add=True)
    resolved_at = models.DateTimeField("해소일시", null=True, blank=True)
    updated_at = models.DateTimeField("수정일시", auto_now=True)

    class Meta:
        db_table = "alert"
        verbose_name = "경보"
        verbose_name_plural = "경보"
        constraints = [
            # CK-13
            models.CheckConstraint(
                condition=models.Q(alert_type__in=AlertType.values)
                & (
                    models.Q(status=AlertStatus.OPEN, resolved_at__isnull=True)
                    | models.Q(status=AlertStatus.RESOLVED, resolved_at__isnull=False)
                ),
                name="ck_alert_type_status",
            ),
            # CK-14
            models.CheckConstraint(
                condition=(
                    models.Q(
                        alert_type=AlertType.UNKNOWN, inference_event__isnull=False
                    )
                    | (
                        ~models.Q(alert_type=AlertType.UNKNOWN)
                        & models.Q(inference_event__isnull=True)
                    )
                )
                & (
                    models.Q(
                        alert_type=AlertType.INSPECTION_GAP,
                        gap_started_at__isnull=False,
                    )
                    | (
                        ~models.Q(alert_type=AlertType.INSPECTION_GAP)
                        & models.Q(gap_started_at__isnull=True)
                    )
                )
                & (
                    models.Q(gap_ended_at__isnull=True)
                    | models.Q(
                        alert_type=AlertType.INSPECTION_GAP,
                        status=AlertStatus.RESOLVED,
                        gap_ended_at__gte=models.F("gap_started_at"),
                    )
                ),
                name="ck_alert_target",
            ),
            # CK-19
            models.CheckConstraint(
                condition=models.Q(resolved_by__isnull=True)
                | (
                    models.Q(status=AlertStatus.RESOLVED)
                    & ~models.Q(resolve_note="")
                    & ~models.Q(alert_type=AlertType.UNKNOWN)
                ),
                name="ck_alert_manual_resolve",
            ),
            # CK-20
            models.UniqueConstraint(
                fields=["device", "alert_type"],
                condition=models.Q(status=AlertStatus.OPEN)
                & ~models.Q(alert_type=AlertType.UNKNOWN),
                name="uq_alert_open_device_type",
            ),
        ]
        indexes = [
            # IX-04
            models.Index(
                fields=["status", "created_at"], name="ix_alert_status_created"
            ),
        ]

    def __str__(self):
        return f"{self.alert_type} {self.pk}"
