from django.views.generic import TemplateView
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from . import services
from .serializers import InspectionSessionSerializer, SessionStopSerializer


class InspectionPageView(TemplateView):
    """
    SCR-02 작업자 메인 (/inspection/)
    지금은 로그인 뒤 이동할 껍데기, 화면 내용은 화면 단계에서 채움
    """

    template_name = "inspections/inspection.html"


class DashboardPageView(TemplateView):
    """
    SCR-05 관리자 대시보드 (/dashboard/)
    지금은 로그인 뒤 이동할 껍데기, 화면 내용은 화면 단계에서 채움
    """

    template_name = "inspections/dashboard.html"


class SessionViewSet(viewsets.GenericViewSet):
    """
    검사 가동 세션 API (SCR-02, 작업자·관리자)
    - POST /api/v1/sessions/start/ : U-01 검사 시작
    - POST /api/v1/sessions/stop/  : U-02 검사 종료·종료 보고
    """

    serializer_class = InspectionSessionSerializer
    permission_classes = [permissions.IsAuthenticated]

    @action(detail=False, methods=["post"])
    def start(self, request):
        try:
            session = services.start_session(request.user)
        except services.SessionAlreadyRunning as error:
            return Response(
                {
                    "detail": str(error),
                    "session": InspectionSessionSerializer(error.session).data,
                },
                status=status.HTTP_409_CONFLICT,
            )
        return Response(
            InspectionSessionSerializer(session).data, status=status.HTTP_201_CREATED
        )

    @action(detail=False, methods=["post"])
    def stop(self, request):
        serializer = SessionStopSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = services.stop_session(request.user, **serializer.validated_data)
        return Response(InspectionSessionSerializer(session).data)
