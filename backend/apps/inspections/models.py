"""
검사 흐름 테이블 6개와 선택값
세션(InspectionSession) → 요청(InspectionJob) → 결과(InferenceEvent) → 검출(DetectionResult)
결과에 사람이 더하는 것: 육안 재검수(ManualReview, 결과당 1건), 판정 정정(DecisionCorrection, 여러 건)
"""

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


class Decision(models.TextChoices):
    OK = "OK", "정상"
    NG = "NG", "불량"
    UNKNOWN = "UNKNOWN", "판정불가"


class ReviewDecision(models.TextChoices):
    OK = "OK", "정상"
    NG = "NG", "불량"


class FinalSource(models.TextChoices):
    """
    최종 판정을 정한 출처 (BR-23 순서). 컬럼이 아니라 조회할 때 계산하는 값
    """

    CORRECTION = "CORRECTION", "판정 정정"
    REVIEW = "REVIEW", "육안 재검수"
    AI = "AI", "AI 판정"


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
        verbose_name = "검사 가동 세션"
        verbose_name_plural = "검사 가동 세션"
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
    frame_ref = models.CharField("프레임경로", max_length=255)
    captured_at = models.DateTimeField("촬영일시")
    status = models.CharField(
        "상태", max_length=10, choices=JobStatus.choices, default=JobStatus.PENDING
    )
    error_message = models.TextField("오류메시지", blank=True, default="")
    retry_count = models.IntegerField("재시도횟수", default=0)
    durations_ms = models.JSONField("처리시간(ms)", blank=True, default=dict)
    created_at = models.DateTimeField("생성일시", auto_now_add=True)
    started_at = models.DateTimeField("시작일시", null=True, blank=True)
    finished_at = models.DateTimeField("완료일시", null=True, blank=True)
    updated_at = models.DateTimeField("수정일시", auto_now=True)

    class Meta:
        db_table = "inspection_job"
        verbose_name = "검사 요청"
        verbose_name_plural = "검사 요청"
        constraints = [
            # CK-07: 시작 전(PENDING)이면 시작 시각 없음, 처리 중·성공이면 시작 시각 있음
            models.CheckConstraint(
                condition=models.Q(status__in=JobStatus.values)
                & models.Q(retry_count__range=(0, 3))
                & (
                    ~models.Q(status=JobStatus.PENDING)
                    | models.Q(started_at__isnull=True)
                )
                & (
                    ~models.Q(status__in=[JobStatus.RUNNING, JobStatus.SUCCESS])
                    | models.Q(started_at__isnull=False)
                ),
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


class InferenceEvent(models.Model):
    """
    검사 결과
    """

    job = models.OneToOneField(
        InspectionJob,
        on_delete=models.PROTECT,
        related_name="event",
        verbose_name="요청",
    )
    ai_model = models.ForeignKey(
        "ai_gateway.AIModel",
        on_delete=models.PROTECT,
        related_name="events",
        verbose_name="AI모델",
    )
    frame_ref = models.CharField("프레임경로", max_length=255)
    predicted_label = models.CharField("예측라벨", max_length=50)
    max_confidence = models.FloatField("최고신뢰도", null=True, blank=True)
    decision = models.CharField("AI판정", max_length=8, choices=Decision.choices)
    rule_version = models.CharField("판정규칙버전", max_length=20)
    detect_count = models.IntegerField("검출수")
    reasons = models.JSONField("판정근거", blank=True, default=list)
    captured_at = models.DateTimeField("촬영일시")
    recorded_at = models.DateTimeField("기록일시", auto_now_add=True)
    updated_at = models.DateTimeField("수정일시", auto_now=True)

    class Meta:
        db_table = "inference_event"
        verbose_name = "검사 결과"
        verbose_name_plural = "검사 결과"
        constraints = [
            # CK-10
            models.CheckConstraint(
                condition=models.Q(decision__in=Decision.values)
                & (
                    models.Q(max_confidence__isnull=True)
                    | models.Q(max_confidence__range=(0, 1))
                )
                & models.Q(detect_count__gte=0),
                name="ck_inference_event_decision",
            ),
        ]
        indexes = [
            # IX-01
            models.Index(fields=["captured_at"], name="ix_event_captured"),
            # IX-02
            models.Index(
                fields=["decision", "captured_at"], name="ix_event_decision_captured"
            ),
        ]

    def __str__(self):
        return f"결과 {self.pk}"


class DetectionResult(models.Model):
    """
    이물 검출 상세
    """

    inference_event = models.ForeignKey(
        InferenceEvent,
        on_delete=models.CASCADE,
        related_name="detections",
        verbose_name="검사결과",
    )
    class_id = models.IntegerField("클래스ID")
    class_name = models.CharField("이물종류", max_length=50)
    box_confidence = models.FloatField("박스신뢰도")
    bbox = models.JSONField("박스좌표")

    class Meta:
        db_table = "detection_result"
        verbose_name = "이물 검출 상세"
        verbose_name_plural = "이물 검출 상세"
        constraints = [
            # CK-11
            models.CheckConstraint(
                condition=models.Q(box_confidence__range=(0, 1)),
                name="ck_detection_result_confidence",
            ),
        ]

    def __str__(self):
        return f"{self.inference_event_id}-{self.class_name}"


class ManualReview(models.Model):
    """
    육안 재검수
    """

    inference_event = models.OneToOneField(
        InferenceEvent,
        on_delete=models.PROTECT,
        related_name="review",
        verbose_name="검사결과",
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reviews",
        verbose_name="재검수자",
    )
    review_decision = models.CharField(
        "재검수판정", max_length=8, choices=ReviewDecision.choices
    )
    note = models.TextField("비고", blank=True, default="")
    reviewed_at = models.DateTimeField("검수일시", default=timezone.now)

    class Meta:
        db_table = "manual_review"
        verbose_name = "육안 재검수"
        verbose_name_plural = "육안 재검수"
        constraints = [
            # CK-12
            models.CheckConstraint(
                condition=models.Q(review_decision__in=ReviewDecision.values),
                name="ck_manual_review_decision",
            ),
        ]

    def __str__(self):
        return f"{self.inference_event_id}-{self.review_decision}"


class DecisionCorrection(models.Model):
    """
    판정 정정
    """

    inference_event = models.ForeignKey(
        InferenceEvent,
        on_delete=models.PROTECT,
        related_name="corrections",
        verbose_name="검사결과",
    )
    corrected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="corrections",
        verbose_name="정정자",
    )
    before_decision = models.CharField(
        "정정전판정", max_length=8, choices=ReviewDecision.choices
    )
    after_decision = models.CharField(
        "정정후판정", max_length=8, choices=ReviewDecision.choices
    )
    correction_reason = models.CharField("정정사유", max_length=255)
    corrected_at = models.DateTimeField("정정일시", default=timezone.now)

    class Meta:
        db_table = "decision_correction"
        verbose_name = "판정 정정"
        verbose_name_plural = "판정 정정"
        constraints = [
            # CK-18
            models.CheckConstraint(
                condition=models.Q(before_decision__in=ReviewDecision.values)
                & models.Q(after_decision__in=ReviewDecision.values)
                & ~models.Q(before_decision=models.F("after_decision"))
                & ~models.Q(correction_reason=""),
                name="ck_decision_correction_change",
            ),
        ]
        indexes = [
            # IX-06
            models.Index(
                fields=["inference_event", "corrected_at"],
                name="ix_correction_event_corrected",
            ),
        ]

    def __str__(self):
        return (
            f"{self.inference_event_id}: {self.before_decision}→{self.after_decision}"
        )
