"""
마감 · 일별 통계 API (SCR-05 관리자 대시보드, 관리자만), 신호등 확인 값 API (라즈베리파이, 신호등 키)
"""

from apps.accounts.permissions import IsAdminRole
from apps.devices.permissions import HasSignalKey
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from . import services
from .serializers import (
    CloseCheckQuerySerializer,
    CloseCheckSerializer,
    CloseResultSerializer,
    CloseSerializer,
    DailyQuerySerializer,
    DailyStatsSerializer,
    SignalQuerySerializer,
    SignalStatusSerializer,
)


class StatisticsViewSet(viewsets.GenericViewSet):
    """
    마감 · 일별 통계 API (SCR-05-E08~E10, 관리자)
    - GET /api/v1/statistics/close-check/?date=YYYY-MM-DD : API-10 마감 조건 · 종료 보고 · 마지막 마감 (date 없으면 오늘)
    - POST /api/v1/statistics/close/ {"date": "YYYY-MM-DD"} : API-11 일일 마감 (PL-06)
    - GET /api/v1/statistics/daily/?from=&to= : API-12 일별 통계 (기본 오늘까지 7일, 최대 31일)
    """

    permission_classes = [IsAdminRole]
    serializer_class = CloseSerializer

    @action(detail=False, methods=["get"], url_path="close-check")
    def close_check(self, request):
        query = CloseCheckQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        result = services.close_check(query.validated_data.get("date"))
        return Response(CloseCheckSerializer(result).data)

    @action(detail=False, methods=["post"])
    def close(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = services.close_day(request.user, serializer.validated_data["date"])
        except services.CloseRejected as error:
            return Response(
                {"detail": str(error), "checks": error.checks},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(
            CloseResultSerializer(result).data, status=status.HTTP_201_CREATED
        )

    @action(detail=False, methods=["get"])
    def daily(self, request):
        query = DailyQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        result = services.daily_stats(**query.validated_data)
        return Response(DailyStatsSerializer(result).data)


class SignalViewSet(viewsets.GenericViewSet):
    """
    신호등 확인 값 API (라즈베리파이 신호등, edge/raspberry/): 사람 로그인(JWT) 대신 신호등 키(X-Signal-Key), 읽기만
    - GET /api/v1/signal/status/ : 켜짐 · 꺼짐 확인에 쓰는 지금 값 (서버 시각 · 감시 카메라 · 최근 세션 · 최신 사진 · 최근 요청 · 남은 일)
      ?job=번호 를 붙이면 최근 요청 대신 그 요청 (Pi가 붙잡은 요청 한 건을 시작 · 완료까지 따라감)
    Pi가 1초마다 묻기 때문에 로그를 따로 더하지 않음. 판단(초록 · 빨강)은 Pi의 check_rules.py가 함
    """

    authentication_classes = []
    permission_classes = [HasSignalKey]

    @action(detail=False, methods=["get"])
    def status(self, request):
        query = SignalQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        result = services.signal_status(job_id=query.validated_data.get("job"))
        return Response(SignalStatusSerializer(result).data)
