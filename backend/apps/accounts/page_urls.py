from django.urls import path

from .views import LoginPageView, SignupPageView

urlpatterns = [
    path("login/", LoginPageView.as_view(), name="login-page"),
    path("signup/", SignupPageView.as_view(), name="signup-page"),
]
