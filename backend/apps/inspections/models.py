from django.conf import settings
from django.db import models
from django.utils import timezone


class SessionStatus(models.TextChoices):
    RUNNING = "RUNNING", "가동 중"
    STOPPED = "STOPPED", "종료"


class JobStatus(models.TextChoices):
    PENDING = "PENDING", "대기"
    RUNNING = "RUNNING", "처리 중"
    SUCCESS = "SUCCESS", "성공"
    FAILED = "FAILED", "실패"


class InspectionSession(models.Model):
    """
    검사 가동 세션
    """

    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="started_sessions",
        verbose_name="시작자",
    )
    ended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="ended_sessions",
        verbose_name="종료자",
    )
    status = models.CharField(
        "상태",
        max_length=10,
        choices=SessionStatus.choices,
        default=SessionStatus.RUNNING,
    )
    interval_sec = models.IntegerField("검사주기(초)", default=60)
    end_note = models.TextField("종료특이사항", blank=True, default="")
    started_at = models.DateTimeField("시작일시", default=timezone.now)
    ended_at = models.DateTimeField("종료일시", null=True, blank=True)
    updated_at = models.DateTimeField("수정일시", auto_now=True)

    class Meta:
        db_table = "inspection_session"
        constraints = [
            # CK-05
            models.CheckConstraint(
                condition=models.Q(interval_sec__gt=0)
                & (
                    models.Q(
                        status=SessionStatus.RUNNING,
                        ended_at__isnull=True,
                        ended_by__isnull=True,
                    )
                    | models.Q(
                        status=SessionStatus.STOPPED,
                        ended_at__isnull=False,
                        ended_by__isnull=False,
                    )
                ),
                name="ck_inspection_session_status",
            ),
            # CK-06
            models.UniqueConstraint(
                fields=["status"],
                condition=models.Q(status=SessionStatus.RUNNING),
                name="uq_inspection_session_running",
            ),
        ]

    def __str__(self):
        return f"세션 {self.pk}"


class InspectionJob(models.Model):
    """
    검사 요청
    """

    session = models.ForeignKey(
        InspectionSession,
        on_delete=models.PROTECT,
        related_name="jobs",
        verbose_name="세션",
    )
    device = models.ForeignKey(
        "devices.Device",
        on_delete=models.PROTECT,
        related_name="jobs",
        verbose_name="장치",
    )
    request_key = models.UUIDField("요청키", unique=True)
    scheduled_at = models.DateTimeField("회차시각")
    status = models.CharField(
        "상태", max_length=10, choices=JobStatus.choices, default=JobStatus.PENDING
    )
    error_message = models.TextField("오류메시지", blank=True, default="")
    retry_count = models.IntegerField("재시도횟수", default=0)
    durations_ms = models.JSONField("처리시간(ms)", blank=True, default=dict)
    created_at = models.DateTimeField("생성일시", auto_now_add=True)
    finished_at = models.DateTimeField("완료일시", null=True, blank=True)
    updated_at = models.DateTimeField("수정일시", auto_now=True)

    class Meta:
        db_table = "inspection_job"
        constraints = [
            # CK-07
            models.CheckConstraint(
                condition=models.Q(status__in=JobStatus.values)
                & models.Q(retry_count__range=(0, 3)),
                name="ck_inspection_job_status",
            ),
            # CK-21
            models.UniqueConstraint(
                fields=["session", "scheduled_at"],
                name="uq_inspection_job_session_scheduled",
            ),
        ]
        indexes = [
            # IX-03
            models.Index(
                fields=["status", "scheduled_at"], name="ix_job_status_scheduled"
            ),
        ]

    def __str__(self):
        return str(self.request_key)
