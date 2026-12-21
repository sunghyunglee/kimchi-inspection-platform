"""
계정 API 3개(회원가입 · 로그인 · 내 정보)와 화면 2개(로그인 · 회원가입)
토큰 재발급은 Simple JWT의 View를 urls.py에서 바로 연결함
"""

from django.views.generic import TemplateView
from rest_framework import generics, permissions
from rest_framework_simplejwt.views import TokenObtainPairView

from .serializers import LoginSerializer, SignupSerializer, UserSerializer


class SignupAPIView(generics.CreateAPIView):
    """
    회원가입 API

    POST /api/v1/accounts/signup/
    응답 201: id, username, full_name, email (비밀번호는 write_only라 응답에 없음)
    """

    serializer_class = SignupSerializer
    permission_classes = [permissions.AllowAny]


class LoginAPIView(TokenObtainPairView):
    """
    로그인 API

    POST /api/v1/accounts/token/
    응답 200: access(30분), refresh(12시간)
    틀린 비밀번호, 승인 대기·사용 중지 계정은 401
    """

    serializer_class = LoginSerializer


class MeAPIView(generics.RetrieveAPIView):
    """
    현재 로그인한 사용자 정보 조회 API

    GET /api/v1/accounts/me/
    헤더: Authorization: Bearer <access_token>
    """

    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user


class LoginPageView(TemplateView):
    """
    SCR-01-1 로그인 화면 (/accounts/login/)
    """

    template_name = "accounts/login.html"


class SignupPageView(TemplateView):
    """
    SCR-01-2 회원가입 화면 (/accounts/signup/)
    """

    template_name = "accounts/signup.html"
