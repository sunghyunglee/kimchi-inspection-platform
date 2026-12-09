from rest_framework import serializers

from .models import InspectionSession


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
