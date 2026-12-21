"""
사용자 테이블: Django 기본 사용자에서 이름 두 칸을 빼고 성명(full_name) · 역할(role)을 더함
역할은 작업자(WORKER) · 관리자(ADMIN), is_active는 가입 승인 여부로 씀
"""

from django.contrib.auth.models import AbstractUser
from django.contrib.auth.models import UserManager as DjangoUserManager
from django.db import models
from django.utils import timezone


class UserRole(models.TextChoices):
    WORKER = "WORKER", "작업자"
    ADMIN = "ADMIN", "관리자"


class UserManager(DjangoUserManager):
    """
    createsuperuser로 만든 계정은 역할을 관리자(ADMIN)로 둠
    """

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", UserRole.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """
    사용자 정보
    """

    # AbstractUser 칸은 물리명을 Django 그대로 두고 표시 이름만 명세 논리명으로 바꾼다
    first_name = None
    last_name = None
    username = models.CharField(
        "아이디",
        max_length=150,
        unique=True,
        validators=[AbstractUser.username_validator],
        error_messages={"unique": "이미 사용 중인 아이디입니다."},
    )
    full_name = models.CharField("성명", max_length=50)
    email = models.EmailField("이메일", blank=True)
    role = models.CharField(
        "역할", max_length=10, choices=UserRole.choices, default=UserRole.WORKER
    )
    is_staff = models.BooleanField(
        "스태프여부",
        default=False,
        help_text="관리자 사이트 접속. 관리자(ADMIN)만 체크",
    )
    is_superuser = models.BooleanField(
        "최고관리자여부", default=False, help_text="시스템 운영 계정만 체크 (모든 권한)"
    )
    is_active = models.BooleanField(
        "사용여부",
        default=True,
        help_text="체크하면 가입 승인. 퇴사·정지 시 해제 (계정은 지우지 않음)",
    )
    last_login = models.DateTimeField("최종로그인일시", blank=True, null=True)
    date_joined = models.DateTimeField("가입일시", default=timezone.now)

    objects = UserManager()

    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        db_table = "accounts_user"
        verbose_name = "사용자 정보"
        verbose_name_plural = "사용자 정보"
        constraints = [
            # CK-01
            models.CheckConstraint(
                condition=(
                    models.Q(role=UserRole.ADMIN, is_staff=True)
                    | models.Q(role=UserRole.WORKER, is_staff=False)
                ),
                name="ck_accounts_user_role_staff",
                violation_error_message="관리자(ADMIN)만 스태프 권한을 가질 수 있습니다",
            ),
        ]

    def __str__(self):
        return self.username
