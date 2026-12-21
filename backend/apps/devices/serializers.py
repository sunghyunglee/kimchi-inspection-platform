"""
카메라 API의 입력 · 응답 모양: 목록 · 등록, 수정, 카메라 경보 이력
"""

from apps.alerts.models import Alert
from rest_framework import serializers

from .models import Device


class DeviceSerializer(serializers.ModelSerializer):
    """
    카메라 목록·등록 (SCR-06)
    최신 값 3개(last_seen_at·last_motion_at·motion_started_at)는 PL-01·PL-08이 갱신하므로 읽기만
    """

    class Meta:
        model = Device
        fields = [
            "id",
            "device_code",
            "device_name",
            "device_role",
            "device_type",
            "is_active",
            "last_seen_at",
            "last_motion_at",
            "motion_started_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "last_seen_at",
            "last_motion_at",
            "motion_started_at",
            "created_at",
            "updated_at",
        ]
        # 같은 역할 사용 중 1대(CK-03)는 services에서 409로 처리
        validators = []


class DeviceUpdateSerializer(serializers.ModelSerializer):
    """
    카메라 수정: 이름, 사용 중 지정·사용 중지만
    장치코드·역할·종류는 등록 뒤 바꾸지 않음 (카메라를 바꾸면 새 줄로 등록)
    """

    class Meta:
        model = Device
        fields = ["device_name", "is_active"]


class DeviceAlertQuerySerializer(serializers.Serializer):
    """
    카메라 경보 이력 조회 조건 (?days=7)
    """

    days = serializers.IntegerField(min_value=1, max_value=30, default=7)


class DeviceAlertSerializer(serializers.ModelSerializer):
    """
    카메라 경보 이력 한 줄: 발생, 종류, 공백 구간, 해소, 해소한 사람·사유
    resolved_by_name이 비어 있고 해소됐으면 자동 해소
    """

    resolved_by_name = serializers.CharField(
        source="resolved_by.full_name", default=None, read_only=True
    )

    class Meta:
        model = Alert
        fields = [
            "id",
            "alert_type",
            "status",
            "message",
            "gap_started_at",
            "gap_ended_at",
            "created_at",
            "resolved_at",
            "resolved_by_name",
            "resolve_note",
        ]
