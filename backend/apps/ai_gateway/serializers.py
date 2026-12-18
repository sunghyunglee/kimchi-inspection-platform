from rest_framework import serializers

from .models import RawInferenceLog


class InferenceAttemptSerializer(serializers.ModelSerializer):
    """
    AI 호출 시도 한 줄 (SCR-05-E07, G4): 원천 응답 로그에서 요청 · 응답 본문은 빼고 줌
    http_status = null이면 타임아웃 · 연결 실패
    """

    class Meta:
        model = RawInferenceLog
        fields = ["attempt_no", "http_status", "requested_at", "received_at"]
        read_only_fields = fields
