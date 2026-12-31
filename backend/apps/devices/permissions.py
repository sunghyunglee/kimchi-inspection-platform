"""
장치 인증. 검사 카메라 프로그램(Windows)이 부르는 카메라 API (inspections/views.py CameraViewSet),
라즈베리파이 신호등이 읽는 신호등 API (analytics/views.py SignalViewSet)가 가져다 씀
"""

import hmac

from django.conf import settings
from rest_framework.permissions import BasePermission


class HasDeviceKey(BasePermission):
    """
    장치 키 확인의 공통 부분 (사람 로그인 JWT 대신). 아래 클래스가 머리글 이름 · 설정 이름 · 안내 문구만 정함
    설정 값이 비어 있으면 모두 거절. 비교는 hmac.compare_digest (맞는 글자 수에 따라 걸리는 시간이 달라지지 않게)
    틀리면 403. 장치가 1초마다 묻기 때문에 키가 틀린 요청은 로그를 남기지 않음 (장치 쪽 화면에 403이 보임)
    """

    key_header = ""
    key_setting = ""

    def has_permission(self, request, view):
        expected = getattr(settings, self.key_setting)
        given = request.headers.get(self.key_header, "")
        return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


class HasCameraKey(HasDeviceKey):
    """
    머리글 X-Camera-Key가 settings.CAMERA_KEY와 같을 때만 허용 (검사 카메라 프로그램, 카메라 API)
    """

    key_header = "X-Camera-Key"
    key_setting = "CAMERA_KEY"
    message = "카메라 키가 맞지 않습니다."


class HasSignalKey(HasDeviceKey):
    """
    머리글 X-Signal-Key가 settings.SIGNAL_KEY와 같을 때만 허용 (라즈베리파이 신호등, 읽기 전용 API)
    """

    key_header = "X-Signal-Key"
    key_setting = "SIGNAL_KEY"
    message = "신호등 키가 맞지 않습니다."
