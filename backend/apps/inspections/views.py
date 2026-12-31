"""
검사 화면 4개(SCR-02 ~ SCR-05)와 검사 API (세션, 카메라 사진 받기, 검사 이력 · 정정, 재검수, 정정 이력, 실시간 현황)
"""

from apps.accounts.permissions import IsAdminRole
from apps.devices.permissions import HasCameraKey
from django.views.generic import TemplateView
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .serializers import (
    CameraFrameSerializer,
    CameraFrameUploadSerializer,
    CaptureRequestSerializer,
    CorrectionCreateSerializer,
    CorrectionListQuerySerializer,
    CorrectionListSerializer,
    DecisionCorrectionSerializer,
    InspectionDetailSerializer,
    InspectionHistoryQuerySerializer,
    InspectionHistorySerializer,
    InspectionSessionSerializer,
    LiveStateSerializer,
    ManualReviewSerializer,
    ReviewCreateSerializer,
    ReviewListQuerySerializer,
    ReviewListSerializer,
    SessionStopSerializer,
)


class InspectionPageView(TemplateView):
    """
    SCR-02 작업자 메인 (/inspection/)
    화면 틀만 내려주고, 값은 inspection.js가 실시간 현황 API로 채움 (10초마다 갱신, 검사 시작 · 종료도 이 화면에서)
    """

    template_name = "inspections/inspection.html"


class HistoryPageView(TemplateView):
    """
    SCR-03 검사 이력 · 판정 정정 · 검사 실패 상세 (/inspection/history/)
    세 화면을 한 주소에서 왼쪽 목록 · 오른쪽 상세 · 정정 모달로 보임
    화면 틀만 내려주고, 값은 history.js가 검사 이력 API로 채움 (정정 버튼은 관리자만)
    """

    template_name = "inspections/history.html"


class ReviewPageView(TemplateView):
    """
    SCR-04 재검수 (/inspection/reviews/)
    왼쪽 재검수 대기 · 오늘 처리한 재검수, 가운데 선택한 결과, 오른쪽 재검수 입력
    화면 틀만 내려주고, 값은 reviews.js가 검사 이력 · 재검수 API로 채움 (작업자 · 관리자 모두 저장)
    """

    template_name = "inspections/reviews.html"


class DashboardPageView(TemplateView):
    """
    SCR-05 관리자 대시보드 (/dashboard/)
    화면 틀만 내려주고, 값은 dashboard.js가 실시간 현황 · 재검수 · 정정 · 검사 이력 API로 채움
    관리자 전용 화면 (작업자가 열면 /inspection/으로 보냄)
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


class CameraViewSet(viewsets.GenericViewSet):
    """
    카메라 API (검사 카메라 프로그램, Windows): 사람 로그인(JWT) 대신 카메라 키(X-Camera-Key)
    - GET  /api/v1/camera/capture-request/ : 지금 찍을 회차가 있으면 200 (회차 시각 · 검사 간격), 없으면 204
    - POST /api/v1/camera/frames/          : JPEG 1장(multipart file)을 frames/에 저장 → 201 (저장 경로 · 크기 · sha256)
    그 뒤는 지금 흐름 그대로: Beat 검사 접수가 이 사진으로 요청을 만들고 Worker가 AI 서버(Jetson)로 보냄
    """

    authentication_classes = []
    permission_classes = [HasCameraKey]
    parser_classes = [MultiPartParser]

    @action(detail=False, methods=["get"], url_path="capture-request")
    def capture_request(self, request):
        capture = services.capture_request()
        if capture is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(CaptureRequestSerializer(capture).data)

    @action(detail=False, methods=["post"])
    def frames(self, request):
        serializer = CameraFrameUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        frame = services.save_camera_frame(serializer.validated_data["file"])
        return Response(
            CameraFrameSerializer(frame).data, status=status.HTTP_201_CREATED
        )


class HistoryPagination(PageNumberPagination):
    # 한 쪽 기본 50행, ?page_size=로 줄일 수 있음 (최대 50)
    # 검사 이력 화면은 20행, 재검수 대기는 8행을 보냄 (SCR-03-1-E04)
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 50


class InspectionViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    """
    검사 이력 API (SCR-03-1·03-3, SCR-04, 로그인 사용자)
    - GET /api/v1/inspections/?from=&to=&decision=&final=&page=&page_size= : 목록, 검사 실패 줄 포함
    - GET /api/v1/inspections/{id}/ : 상세 (id = 검사 요청 id, AI 호출 시도 포함)
    - POST /api/v1/inspections/{id}/corrections/ : U-05 판정 정정 (관리자)
    """

    permission_classes = [permissions.IsAuthenticated]
    pagination_class = HistoryPagination

    def get_queryset(self):
        if self.action == "retrieve":
            return services.inspection_detail_history()
        if self.action == "corrections":
            return services.inspection_history()
        query = InspectionHistoryQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        return services.filter_inspection_history(
            services.inspection_history(), query.validated_data
        )

    def get_serializer_class(self):
        if self.action == "retrieve":
            return InspectionDetailSerializer
        if self.action == "corrections":
            return CorrectionCreateSerializer
        return InspectionHistorySerializer

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole])
    def corrections(self, request, pk=None):
        job = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        correction = services.create_correction(
            request.user, job, **serializer.validated_data
        )
        return Response(
            DecisionCorrectionSerializer(correction).data,
            status=status.HTTP_201_CREATED,
        )


class ReviewViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """
    육안 재검수 API (SCR-02·SCR-04·SCR-05, 작업자·관리자)
    - GET /api/v1/reviews/?date=YYYY-MM-DD : 그날 재검수 목록 (date 없으면 오늘, 최근 순)
    - POST /api/v1/reviews/ : U-03 재검수 저장 (판정불가 결과 1건당 1번)
    """

    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        query = ReviewListQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        return services.review_list(query.validated_data.get("date"))

    def get_serializer_class(self):
        if self.action == "list":
            return ReviewListSerializer
        return ReviewCreateSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = services.create_review(request.user, **serializer.validated_data)
        return Response(
            ManualReviewSerializer(review).data, status=status.HTTP_201_CREATED
        )


class CorrectionViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """
    판정 정정 이력 API (SCR-05-E06, 관리자, 읽기만)
    - GET /api/v1/corrections/?date=YYYY-MM-DD : 그날 정정 목록 (date 없으면 오늘, 최근 순)
    정정 저장은 검사 이력 API의 POST /api/v1/inspections/{id}/corrections/ (U-05)
    """

    permission_classes = [IsAdminRole]
    serializer_class = CorrectionListSerializer

    def get_queryset(self):
        query = CorrectionListQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        return services.correction_list(query.validated_data.get("date"))


class LiveStateAPIView(APIView):
    """
    실시간 현황 API (SCR-02, 로그인 사용자)
    - GET /api/v1/inspection/live/ : 최신 결과 20건, 열린 경보, 오늘 해소된 경보, 오늘 KPI, 재검수 대기
      (오늘 KPI는 SCR-05 관리자 대시보드도 같이 씀: 검사 공백 시간 · 최종 불량률 · 정정 건수)
    화면 진입과 WebSocket 재연결 때 한 번에 받음 (그 뒤 변화는 WebSocket)
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(LiveStateSerializer(services.build_live_state()).data)
