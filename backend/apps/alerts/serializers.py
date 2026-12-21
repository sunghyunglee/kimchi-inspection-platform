"""
경보 API의 응답 · 입력 모양: 경보 한 줄, 수동 해소 입력
"""

from rest_framework import serializers

from .models import Alert


class AlertSerializer(serializers.ModelSerializer):
    """
    경보 한 줄: 종류, 상태, 카메라, 공백 구간, 해소한 사람·사유
    resolved_by_name이 비어 있고 해소됐으면 자동 해소(시스템 또는 재검수)
    """

    device_code = serializers.CharField(source="device.device_code", read_only=True)
    resolved_by_name = serializers.CharField(
        source="resolved_by.full_name", default=None, read_only=True
    )

    class Meta:
        model = Alert
        fields = [
            "id",
            "alert_type",
            "status",
            "device_code",
            "inference_event",
            "message",
            "gap_started_at",
            "gap_ended_at",
            "created_at",
            "resolved_at",
            "resolved_by_name",
            "resolve_note",
        ]


class AlertResolveSerializer(serializers.ModelSerializer):
    """
    U-04 경보 수동 해소 입력 (SCR-05-E04): 해소 사유 필수 (CK-19)
    """

    class Meta:
        model = Alert
        fields = ["resolve_note"]
        extra_kwargs = {
            "resolve_note": {
                "required": True,
                "allow_blank": False,
                "error_messages": {
                    "required": "해소 사유를 입력하세요.",
                    "blank": "해소 사유를 입력하세요.",
                },
            }
        }
