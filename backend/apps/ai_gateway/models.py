"""
AI 모델 목록(AIModel)과 AI 서버 호출 시도마다 남기는 원천 응답 로그(RawInferenceLog)
"""

from django.db import models


class AIModel(models.Model):
    """
    AI 모델
    """

    model_key = models.CharField("모델키", max_length=50, unique=True)
    model_name = models.CharField("모델명", max_length=100)
    model_version = models.CharField("모델버전", max_length=30)
    weight_path = models.CharField("가중치경로", max_length=255)
    is_active = models.BooleanField("사용여부", default=False)
    created_at = models.DateTimeField("생성일시", auto_now_add=True)
    updated_at = models.DateTimeField("수정일시", auto_now=True)

    class Meta:
        db_table = "ai_model"
        verbose_name = "AI 모델"
        verbose_name_plural = "AI 모델"
        constraints = [
            # CK-04
            models.UniqueConstraint(
                fields=["is_active"],
                condition=models.Q(is_active=True),
                name="uq_ai_model_active",
            ),
        ]

    def __str__(self):
        return self.model_key


class RawInferenceLog(models.Model):
    """
    AI 원천 응답 로그
    """

    job = models.ForeignKey(
        "inspections.InspectionJob",
        on_delete=models.PROTECT,
        related_name="raw_logs",
        verbose_name="요청",
    )
    attempt_no = models.IntegerField("시도번호")
    request_payload = models.JSONField("요청본문")
    response_payload = models.JSONField("응답본문", null=True, blank=True)
    http_status = models.IntegerField("HTTP상태코드", null=True, blank=True)
    requested_at = models.DateTimeField("요청일시")
    received_at = models.DateTimeField("수신일시")

    class Meta:
        db_table = "raw_inference_log"
        verbose_name = "AI 원천 응답 로그"
        verbose_name_plural = "AI 원천 응답 로그"
        constraints = [
            # CK-08
            models.UniqueConstraint(
                fields=["job", "attempt_no"],
                name="uq_raw_inference_log_job_attempt",
            ),
            # CK-09
            models.CheckConstraint(
                condition=models.Q(attempt_no__range=(1, 4))
                & (
                    models.Q(http_status__isnull=True)
                    | models.Q(http_status__range=(100, 599))
                ),
                name="ck_raw_inference_log_attempt_http",
            ),
        ]
        indexes = [
            # IX-05
            models.Index(fields=["received_at"], name="ix_raw_log_received"),
        ]

    def __str__(self):
        return f"{self.job_id}-{self.attempt_no}"
