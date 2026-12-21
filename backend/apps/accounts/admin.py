"""
관리자 사이트의 사용자 화면: 가입 승인(사용여부 체크)을 여기서 함
최고관리자가 아니면 작업자 계정만 고칠 수 있고, 역할 · 권한 칸은 읽기만 됨. 계정 삭제는 막음
"""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import User, UserRole


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = (
        "username",
        "full_name",
        "role",
        "is_active",
        "is_staff",
        "date_joined",
    )
    list_filter = ("role", "is_active")
    search_fields = ("username", "full_name", "email")
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("개인 정보", {"fields": ("full_name", "email", "role")}),
        (
            "권한",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("주요 일시", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("username", "full_name", "password1", "password2"),
            },
        ),
    )

    # 최고관리자만 바꿀 수 있는 칸 (권한을 받은 관리자가 스스로 권한을 올리지 못하게)
    superuser_only_fields = (
        "role",
        "is_staff",
        "is_superuser",
        "groups",
        "user_permissions",
    )

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = super().get_readonly_fields(request, obj)
        if request.user.is_superuser:
            return readonly_fields
        return (*readonly_fields, *self.superuser_only_fields)

    def has_change_permission(self, request, obj=None):
        # 최고관리자가 아니면 작업자 계정만 수정(가입 승인)할 수 있다
        if obj is not None and not request.user.is_superuser:
            if obj.role != UserRole.WORKER:
                return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False
