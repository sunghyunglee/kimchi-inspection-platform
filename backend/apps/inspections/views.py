from django.views.generic import TemplateView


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
