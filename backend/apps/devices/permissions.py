"""
장치 인증. 검사 카메라 프로그램(Windows)이 부르는 카메라 API (inspections/views.py CameraViewSet),
라즈베리파이 신호등이 읽는 신호등 API (analytics/views.py SignalViewSet)가 가져다 씀
"""

import hmac

from django.conf import settings
from rest_framework.permissions import BasePermission


class HasCameraKey(BasePermission):
    """
    머리글 X-Camera-Key가 settings.CAMERA_KEY와 같을 때만 허용 (사람 로그인 JWT 대신)
    CAMERA_KEY가 비어 있으면 모두 거절. 비교는 hmac.compare_digest (맞는 글자 수에 따라 걸리는 시간이 달라지지 않게)
    틀리면 403. 카메라 프로그램이 1초마다 묻기 때문에 키가 틀린 요청은 로그를 남기지 않음 (카메라 쪽 화면에 403이 보임)
    """

    message = "카메라 키가 맞지 않습니다."

    def has_permission(self, request, view):
        expected = settings.CAMERA_KEY
        given = request.headers.get("X-Camera-Key", "")
        return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


class HasSignalKey(BasePermission):
    """
    머리글 X-Signal-Key가 settings.SIGNAL_KEY와 같을 때만 허용 (라즈베리파이 신호등, 읽기 전용 API)
    카메라 키와 같은 방식: 비어 있으면 모두 거절, hmac.compare_digest로 비교, 1초마다 묻기 때문에 틀린 요청에 로그를 따로 더하지 않음
    """

    message = "신호등 키가 맞지 않습니다."

    def has_permission(self, request, view):
        expected = settings.SIGNAL_KEY
        given = request.headers.get("X-Signal-Key", "")
        return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())
