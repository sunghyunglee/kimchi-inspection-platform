"""
카메라 관리 화면(SCR-06)과 카메라 API (관리자 전용)
"""

from datetime import timedelta

from apps.accounts.permissions import IsAdminRole
from apps.alerts.models import AlertType
from django.utils import timezone
from django.views.generic import TemplateView
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from . import services
from .models import Device
from .serializers import (
    DeviceAlertQuerySerializer,
    DeviceAlertSerializer,
    DeviceSerializer,
    DeviceUpdateSerializer,
)


class DevicePageView(TemplateView):
    """
    SCR-06 카메라 관리 화면 (/dashboard/devices/)
    역할 확인은 화면 JS(loadCurrentUser("ADMIN")), 실제 권한 검사는 카메라 API(IsAdminRole)
    """

    template_name = "devices/devices.html"


class DeviceViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """
    카메라 관리 API (SCR-06, 관리자만)
    - GET   /api/v1/devices/                  : 카메라 목록
    - POST  /api/v1/devices/                  : 카메라 등록
    - PATCH /api/v1/devices/{id}/             : 이름 변경, 사용 중 지정·사용 중지
    - GET   /api/v1/devices/{id}/alerts/?days=7 : 카메라 경보 이력
    삭제 없음 (카메라를 바꾸면 새 줄로 등록하고 기존 카메라는 사용 중지)
    """

    queryset = Device.objects.order_by("device_role", "-is_active", "device_code")
    serializer_class = DeviceSerializer
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    def create(self, request, *args, **kwargs):
        serializer = DeviceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        device = services.create_device(**serializer.validated_data)
        return Response(DeviceSerializer(device).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        device = self.get_object()
        serializer = DeviceUpdateSerializer(device, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        device = services.update_device(device, **serializer.validated_data)
        return Response(DeviceSerializer(device).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["get"])
    def alerts(self, request, pk=None):
        """
        카메라 경보 이력: 검사 공백·감시 카메라 점검·끊김 (UNKNOWN은 재검수 화면 몫)
        """
        device = self.get_object()
        query = DeviceAlertQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        since = timezone.now() - timedelta(days=query.validated_data["days"])
        alerts = (
            device.alerts.select_related("resolved_by")
            .exclude(alert_type=AlertType.UNKNOWN)
            .filter(created_at__gte=since)
            .order_by("-created_at")
        )
        return Response(DeviceAlertSerializer(alerts, many=True).data)
