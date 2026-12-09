from django.urls import path

from .views import DashboardPageView, InspectionPageView

urlpatterns = [
    path("inspection/", InspectionPageView.as_view(), name="inspection-page"),
    path("dashboard/", DashboardPageView.as_view(), name="dashboard-page"),
]
