from django.urls import path

from .views import DashboardPageView, HistoryPageView, InspectionPageView

urlpatterns = [
    path("inspection/", InspectionPageView.as_view(), name="inspection-page"),
    path(
        "inspection/history/", HistoryPageView.as_view(), name="inspection-history-page"
    ),
    path("dashboard/", DashboardPageView.as_view(), name="dashboard-page"),
]
