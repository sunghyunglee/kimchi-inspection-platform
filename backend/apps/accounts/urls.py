from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .views import LoginAPIView, MeAPIView, SignupAPIView

urlpatterns = [
    path("signup/", SignupAPIView.as_view(), name="signup-api"),
    path("token/", LoginAPIView.as_view(), name="token-api"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh-api"),
    path("me/", MeAPIView.as_view(), name="me-api"),
]
