from django.urls import path

from .views import DevicePageView

urlpatterns = [
    path("dashboard/devices/", DevicePageView.as_view(), name="device-page"),
]
