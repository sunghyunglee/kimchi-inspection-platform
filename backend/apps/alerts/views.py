"""
경보 API: 관리자의 수동 해소 1개
경보 목록은 실시간 현황 API(inspections)와 카메라 경보 이력 API(devices)가 줌
"""

from apps.accounts.permissions import IsAdminRole
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from . import services
from .models import Alert
from .serializers import AlertResolveSerializer, AlertSerializer


class AlertViewSet(viewsets.GenericViewSet):
    """
    경보 API (SCR-05, 관리자만)
    - POST /api/v1/alerts/{id}/resolve/ : U-04 경보 수동 해소 (사유 필수)
    UNKNOWN 경보는 재검수(POST /api/v1/reviews/)로만 해소
    """

    queryset = Alert.objects.all()
    serializer_class = AlertResolveSerializer
    permission_classes = [permissions.IsAuthenticated, IsAdminRole]

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        alert = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        alert = services.resolve_alert(request.user, alert, **serializer.validated_data)
        return Response(AlertSerializer(alert).data)
