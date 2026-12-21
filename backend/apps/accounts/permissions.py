"""
역할 권한 검사. 관리자 전용 API가 가져다 씀 (inspections · alerts · devices의 views.py)
"""

from rest_framework.permissions import BasePermission

from .models import UserRole


class IsAdminRole(BasePermission):
    """
    관리자(User.role = ADMIN)만 허용
    작업자는 403, 토큰이 없으면 인증 단계에서 401
    """

    message = "관리자만 사용할 수 있습니다."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role == UserRole.ADMIN)
