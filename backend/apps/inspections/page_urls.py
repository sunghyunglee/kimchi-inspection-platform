from django.urls import path

from .views import (
    DashboardPageView,
    HistoryPageView,
    InspectionPageView,
    ReviewPageView,
)

urlpatterns = [
    path("inspection/", InspectionPageView.as_view(), name="inspection-page"),
    path(
        "inspection/history/", HistoryPageView.as_view(), name="inspection-history-page"
    ),
    path(
        "inspection/reviews/", ReviewPageView.as_view(), name="inspection-review-page"
    ),
    path("dashboard/", DashboardPageView.as_view(), name="dashboard-page"),
]
