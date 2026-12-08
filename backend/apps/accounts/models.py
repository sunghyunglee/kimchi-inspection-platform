from django.contrib.auth.models import AbstractUser
from django.contrib.auth.models import UserManager as DjangoUserManager
from django.db import models


class UserRole(models.TextChoices):
    WORKER = "WORKER", "작업자"
    ADMIN = "ADMIN", "관리자"


class UserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", UserRole.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """
    사용자 정보
    """

    first_name = None
    last_name = None
    full_name = models.CharField("성명", max_length=50)
    role = models.CharField(
        "역할", max_length=10, choices=UserRole.choices, default=UserRole.WORKER
    )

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
