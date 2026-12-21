"""
계정 API의 입력 · 응답 모양: 내 정보, 회원가입, 로그인(JWT 발급)
"""

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import User


class UserSerializer(serializers.ModelSerializer):
    """
    내 정보 응답용 Serializer

    - 화면이 role로 이동할 곳과 메뉴를 고른다
    - 비밀번호는 절대 노출하지 않음
    """

    class Meta:
        model = User
        fields = ["id", "username", "full_name", "email", "role"]
        read_only_fields = fields


class SignupSerializer(serializers.ModelSerializer):
    """
    회원가입용 Serializer

    - password, password_confirm 입력을 받음
    - 두 비밀번호 일치와 Django 비밀번호 규칙을 검사
    - create_user()로 비밀번호를 해시 저장, 작업자(WORKER)·승인 대기로 가입
    """

    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    password_confirm = serializers.CharField(
        write_only=True, style={"input_type": "password"}
    )

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "full_name",
            "email",
            "password",
            "password_confirm",
        ]
        read_only_fields = ["id"]

    def validate(self, attrs):
        """
        비밀번호 확인 + Django 비밀번호 규칙(AUTH_PASSWORD_VALIDATORS) 검사
        """
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError(
                {"password_confirm": "비밀번호가 일치하지 않습니다."}
            )

        # 아이디·성명과 비슷한 비밀번호도 막도록 저장 전 User로 검사
        user = User(
            username=attrs["username"],
            full_name=attrs["full_name"],
            email=attrs.get("email", ""),
        )
        try:
            validate_password(attrs["password"], user)
        except DjangoValidationError as error:
            raise serializers.ValidationError({"password": list(error.messages)})

        return attrs

    def create(self, validated_data):
        """
        회원 생성

        - password_confirm 는 DB에 저장하지 않으므로 제거
        - role·is_staff는 모델 기본값(WORKER, False), 관리자 역할은 고를 수 없음
        - is_active=False: 관리자가 /admin/에서 승인하기 전까지 로그인 불가
        """
        validated_data.pop("password_confirm")
        return User.objects.create_user(**validated_data, is_active=False)


class LoginSerializer(TokenObtainPairSerializer):
    """
    로그인용 Serializer (Simple JWT TokenObtainPairSerializer 확장)

    - authenticate()로 아이디·비밀번호 확인 → RefreshToken.for_user()로 access·refresh 발급
    - 실패 문구를 화면설계(SCR-01-1)대로 바꿈
    """

    default_error_messages = {
        "no_active_account": "아이디 또는 비밀번호가 맞지 않습니다.",
        "pending_account": "관리자 승인 후 로그인할 수 있습니다.",
    }

    def validate(self, attrs):
        try:
            return super().validate(attrs)
        except AuthenticationFailed:
            # authenticate()는 승인 대기(is_active=False) 계정도 None을 돌려주므로
            # 비밀번호가 맞는 승인 대기 계정만 따로 알려 준다
            user = User.objects.filter(username=attrs[self.username_field]).first()
            if user and not user.is_active and user.check_password(attrs["password"]):
                raise AuthenticationFailed(
                    self.error_messages["pending_account"], "pending_account"
                )
            raise
