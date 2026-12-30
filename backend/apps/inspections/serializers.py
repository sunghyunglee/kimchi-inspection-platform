"""
검사 API의 입력 · 응답 모양: 세션, 카메라 사진 받기, 검사 이력(목록 · 상세), 재검수, 판정 정정, 실시간 현황
"""

from apps.ai_gateway.serializers import InferenceAttemptSerializer
from apps.alerts.serializers import AlertSerializer
from apps.devices.models import Device
from rest_framework import serializers

from .models import (
    Decision,
    DecisionCorrection,
    DetectionResult,
    InspectionJob,
    InspectionSession,
    JobStatus,
    ManualReview,
)

# ---------- 검사 세션 ----------


class InspectionSessionSerializer(serializers.ModelSerializer):
    """
    검사 가동 세션 (SCR-02 라인 상태)
    """

    started_by_name = serializers.CharField(
        source="started_by.full_name", read_only=True
    )
    ended_by_name = serializers.CharField(
        source="ended_by.full_name", default=None, read_only=True
    )

    class Meta:
        model = InspectionSession
        fields = [
            "id",
            "status",
            "interval_sec",
            "started_by",
            "started_by_name",
            "started_at",
            "ended_by",
            "ended_by_name",
            "ended_at",
            "end_note",
        ]
        read_only_fields = fields


class SessionStopSerializer(serializers.Serializer):
    """
    검사 종료 = 종료 보고 (BR-24)
    특이사항: 검사 공백·검사 실패 원인과 조치, 검사 못 한 배추의 육안 확인 결과
    """

    end_note = serializers.CharField(required=False, allow_blank=True, default="")


# ---------- 카메라 사진 받기 (검사 카메라 프로그램) ----------


class CaptureRequestSerializer(serializers.Serializer):
    """
    촬영 요청 응답: 찍을 회차 시각(한국 시간 표기) · 검사 간격(초)
    """

    round_at = serializers.DateTimeField()
    interval_sec = serializers.IntegerField()


class CameraFrameUploadSerializer(serializers.Serializer):
    """
    사진 보내기 입력: multipart 칸 file에 JPEG 1장 (Worker가 AI 서버에 보낼 때와 같은 칸 이름)
    크기 · JPEG · 가동 중 검사 확인은 services.save_camera_frame
    """

    file = serializers.FileField()


class CameraFrameSerializer(serializers.Serializer):
    """
    받은 사진 응답: 저장 경로(MEDIA_ROOT 기준) · 크기(바이트) · sha256
    """

    frame_ref = serializers.CharField()
    bytes = serializers.IntegerField()
    sha256 = serializers.CharField()


# ---------- 검사 이력 (목록 · 상세) ----------


class InspectionHistoryQuerySerializer(serializers.Serializer):
    """
    검사 이력 필터 (SCR-03-1-E02): ?from=&to=&decision=&final=
    decision=FAILED는 검사 실패 줄, decision=UNKNOWN&final=UNKNOWN은 재검수 대기
    """

    to = serializers.DateField(required=False)
    decision = serializers.ChoiceField(
        choices=[*Decision.values, JobStatus.FAILED], required=False
    )
    final = serializers.ChoiceField(choices=Decision.values, required=False)

    def get_fields(self):
        fields = super().get_fields()
        # from은 파이썬 예약어라 클래스 안에 바로 쓸 수 없어 여기서 추가
        fields["from"] = serializers.DateField(required=False)
        return fields

    def validate(self, attrs):
        if attrs.get("from") and attrs.get("to") and attrs["from"] > attrs["to"]:
            raise serializers.ValidationError("시작일이 종료일보다 늦습니다.")
        return attrs


class InspectionHistorySerializer(serializers.ModelSerializer):
    """
    검사 이력 목록 한 줄 (SCR-03-1-E03, SCR-04-E02)
    id = 검사 요청 id. 검사 실패(FAILED) 줄은 결과 칸이 비어 있음 (SCR-03-3-E01)
    final_source = 최종 판정 출처 CORRECTION · REVIEW · AI (G7), reasons = 판정 근거 (G9)
    retry_count = 재시도 수 (SCR-05-E07 실패 현황 「시도」 칸)
    live recent 행과 상세도 이 모양을 씀
    """

    device_code = serializers.CharField(source="device.device_code", read_only=True)
    event_id = serializers.IntegerField(source="event.id", default=None, read_only=True)
    captured_at = serializers.DateTimeField(
        source="event.captured_at", default=None, read_only=True
    )
    decision = serializers.CharField(
        source="event.decision", default=None, read_only=True
    )
    final_decision = serializers.CharField(read_only=True)
    final_source = serializers.CharField(read_only=True)
    max_confidence = serializers.FloatField(
        source="event.max_confidence", default=None, read_only=True
    )
    detect_count = serializers.IntegerField(
        source="event.detect_count", default=None, read_only=True
    )
    reasons = serializers.JSONField(
        source="event.reasons", default=None, read_only=True
    )
    model_version = serializers.CharField(
        source="event.ai_model.model_version", default=None, read_only=True
    )

    class Meta:
        model = InspectionJob
        fields = [
            "id",
            "status",
            "scheduled_at",
            "device_code",
            "event_id",
            "captured_at",
            "decision",
            "final_decision",
            "final_source",
            "max_confidence",
            "detect_count",
            "reasons",
            "model_version",
            "error_message",
            "retry_count",
        ]
        read_only_fields = fields


class DetectionResultSerializer(serializers.ModelSerializer):
    """
    이물 검출 한 줄 (검사 이력 상세의 detections)
    """

    class Meta:
        model = DetectionResult
        fields = ["id", "class_id", "class_name", "box_confidence", "bbox"]
        read_only_fields = fields


class ManualReviewSerializer(serializers.ModelSerializer):
    """
    육안 재검수 한 줄 (재검수 저장 응답, 검사 이력 상세의 review)
    """

    reviewer_name = serializers.CharField(source="reviewer.full_name", read_only=True)

    class Meta:
        model = ManualReview
        fields = [
            "id",
            "inference_event",
            "review_decision",
            "note",
            "reviewer",
            "reviewer_name",
            "reviewed_at",
        ]
        read_only_fields = fields


class DecisionCorrectionSerializer(serializers.ModelSerializer):
    """
    판정 정정 한 줄 (정정 저장 응답, 검사 이력 상세의 corrections)
    """

    corrected_by_name = serializers.CharField(
        source="corrected_by.full_name", read_only=True
    )

    class Meta:
        model = DecisionCorrection
        fields = [
            "id",
            "inference_event",
            "before_decision",
            "after_decision",
            "correction_reason",
            "corrected_by",
            "corrected_by_name",
            "corrected_at",
        ]
        read_only_fields = fields


class InspectionDetailSerializer(InspectionHistorySerializer):
    """
    검사 이력 상세 (SCR-03-1-E05~E09, 검사 실패 줄은 SCR-03-3-E03, SCR-02-E07, SCR-05-E07)
    request_key = 검사 요청 키(BR-16), recorded_at = 결과 저장 시각 (검사 실패 줄은 null)
    attempts = AI 호출 시도 (시도 번호 순). 사진을 못 찾았거나 호출 전에 멈춘 요청은 빈 목록
    """

    frame_ref = serializers.CharField(
        source="event.frame_ref", default=None, read_only=True
    )
    predicted_label = serializers.CharField(
        source="event.predicted_label", default=None, read_only=True
    )
    rule_version = serializers.CharField(
        source="event.rule_version", default=None, read_only=True
    )
    recorded_at = serializers.DateTimeField(
        source="event.recorded_at", default=None, read_only=True
    )
    detections = DetectionResultSerializer(
        source="event.detections", many=True, read_only=True
    )
    review = ManualReviewSerializer(source="event.review", read_only=True)
    corrections = DecisionCorrectionSerializer(
        source="event.corrections", many=True, read_only=True
    )
    attempts = InferenceAttemptSerializer(source="raw_logs", many=True, read_only=True)

    class Meta(InspectionHistorySerializer.Meta):
        fields = InspectionHistorySerializer.Meta.fields + [
            "request_key",
            "frame_ref",
            "predicted_label",
            "rule_version",
            "recorded_at",
            "detections",
            "review",
            "corrections",
            "finished_at",
            "attempts",
        ]
        read_only_fields = fields


# ---------- 재검수 · 판정 정정 목록 ----------


class ReviewListQuerySerializer(serializers.Serializer):
    """
    재검수 목록 날짜 (?date=YYYY-MM-DD). 없으면 오늘 (한국시간)
    """

    date = serializers.DateField(required=False)


class ReviewListSerializer(serializers.ModelSerializer):
    """
    그날 재검수 목록 한 줄 (SCR-04-E08, SCR-05-E06, G1)
    job_id = 검사 요청 id (상세 · 정정 주소), event_id = 검사 결과 id
    final_decision = 지금 최종 판정 (재검수 뒤 정정이 있으면 정정 판정)
    final_source = 최종 판정 출처 REVIEW · CORRECTION (정정을 짝수 번 해 판정이 같아져도 CORRECTION)
    """

    job_id = serializers.IntegerField(source="inference_event.job_id", read_only=True)
    event_id = serializers.IntegerField(source="inference_event_id", read_only=True)
    captured_at = serializers.DateTimeField(
        source="inference_event.captured_at", read_only=True
    )
    device_code = serializers.CharField(
        source="inference_event.job.device.device_code", read_only=True
    )
    reviewer_name = serializers.CharField(source="reviewer.full_name", read_only=True)
    final_decision = serializers.CharField(read_only=True)
    final_source = serializers.CharField(read_only=True)

    class Meta:
        model = ManualReview
        fields = [
            "id",
            "job_id",
            "event_id",
            "captured_at",
            "device_code",
            "review_decision",
            "note",
            "reviewer_name",
            "reviewed_at",
            "final_decision",
            "final_source",
        ]
        read_only_fields = fields


class CorrectionListQuerySerializer(serializers.Serializer):
    """
    정정 목록 날짜 (?date=YYYY-MM-DD). 없으면 오늘 (한국시간)
    """

    date = serializers.DateField(required=False)


class CorrectionListSerializer(serializers.ModelSerializer):
    """
    그날 판정 정정 이력 한 줄 (SCR-05-E06, G2)
    job_id = 검사 요청 id (상세 · 정정 주소), event_id = 검사 결과 id
    """

    job_id = serializers.IntegerField(source="inference_event.job_id", read_only=True)
    event_id = serializers.IntegerField(source="inference_event_id", read_only=True)
    captured_at = serializers.DateTimeField(
        source="inference_event.captured_at", read_only=True
    )
    corrected_by_name = serializers.CharField(
        source="corrected_by.full_name", read_only=True
    )

    class Meta:
        model = DecisionCorrection
        fields = [
            "id",
            "job_id",
            "event_id",
            "captured_at",
            "before_decision",
            "after_decision",
            "correction_reason",
            "corrected_by_name",
            "corrected_at",
        ]
        read_only_fields = fields


# ---------- 재검수 · 판정 정정 입력 ----------


class ReviewCreateSerializer(serializers.ModelSerializer):
    """
    U-03 육안 재검수 입력 (SCR-04-E05~E07): 판정불가(UNKNOWN) 결과에 재검수 판정 OK·NG, 비고
    """

    class Meta:
        model = ManualReview
        fields = ["inference_event", "review_decision", "note"]
        # 결과당 1건(UNIQUE)은 services에서 409로 돌려주려고 DRF 자동 400 검사를 끔
        extra_kwargs = {"inference_event": {"validators": []}}

    def validate_inference_event(self, value):
        if value.decision != Decision.UNKNOWN:
            raise serializers.ValidationError(
                "판정불가(UNKNOWN) 결과만 재검수할 수 있습니다."
            )
        return value


class CorrectionCreateSerializer(serializers.ModelSerializer):
    """
    U-05 판정 정정 입력 (SCR-03-2-E03·E04): 정정 후 판정 OK·NG, 사유 필수
    정정 전 판정은 서버가 정정 직전 최종 판정으로 채움
    """

    class Meta:
        model = DecisionCorrection
        fields = ["after_decision", "correction_reason"]


# ---------- 실시간 현황 ----------


class LiveCameraSerializer(serializers.ModelSerializer):
    """
    실시간 현황의 카메라 상태 (SCR-02-E04): 검사 카메라 마지막 사진, 감시 카메라 움직임
    """

    class Meta:
        model = Device
        fields = [
            "id",
            "device_code",
            "device_role",
            "last_seen_at",
            "last_motion_at",
            "motion_started_at",
        ]
        read_only_fields = fields


class HourlyCountSerializer(serializers.Serializer):
    """
    시간대별 AI 판정 수 (KPI-09, 한국시간 기준 시)
    """

    hour = serializers.IntegerField()
    ok = serializers.IntegerField()
    ng = serializers.IntegerField()
    unknown = serializers.IntegerField()


class TodayKpiSerializer(serializers.Serializer):
    """
    오늘 KPI (SCR-02-E10, SCR-05-E03, 05 문서 KPI-01~09·KPI-13~16). 비율이 null이면 N/A
    gap_minutes = 검사 공백 시간(분, KPI-13), final_ok · final_ng = 최종 판정 건수,
    final_defect_rate = 최종 기준 불량률(KPI-14), correction_count = 정정 건수(KPI-15)
    """

    date = serializers.DateField()
    total = serializers.IntegerField()
    ok = serializers.IntegerField()
    ng = serializers.IntegerField()
    unknown = serializers.IntegerField()
    defect_rate = serializers.FloatField(allow_null=True)
    defect_rate_30m = serializers.FloatField(allow_null=True)
    unknown_rate = serializers.FloatField(allow_null=True)
    failure_rate = serializers.FloatField(allow_null=True)
    avg_ai_ms = serializers.IntegerField(allow_null=True)
    review_waiting = serializers.IntegerField()
    gap_open = serializers.BooleanField()
    gap_minutes = serializers.IntegerField()
    final_ok = serializers.IntegerField()
    final_ng = serializers.IntegerField()
    final_defect_rate = serializers.FloatField(allow_null=True)
    correction_count = serializers.IntegerField()
    hourly = HourlyCountSerializer(many=True)


class LiveStateSerializer(serializers.Serializer):
    """
    실시간 현황 응답 (SCR-02): 가동 세션, 카메라, 사용 중 모델·규칙, 최신 결과 20건, 열린 경보, 오늘 해소된 경보, 오늘 KPI
    가동 중 세션이 없으면 session = null, 사용 중 모델이 없으면 model_key = null
    오늘 해소된 경보는 열린 경보와 같은 모양. 해소 방식은 resolved_by_name이 있으면 수동,
    alert_type이 UNKNOWN이면 재검수, 나머지는 자동
    """

    session = InspectionSessionSerializer(allow_null=True)
    cameras = LiveCameraSerializer(many=True)
    line_flowing = serializers.BooleanField()
    model_key = serializers.CharField(source="active_model.model_key", default=None)
    rule_version = serializers.CharField()
    recent = InspectionHistorySerializer(many=True)
    open_alerts = AlertSerializer(many=True)
    resolved_alerts_today = AlertSerializer(many=True)
    kpi = TodayKpiSerializer()
