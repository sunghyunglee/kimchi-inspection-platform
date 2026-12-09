from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from .models import InspectionSession, SessionStatus


class SessionAlreadyRunning(Exception):
    """
    이미 가동 중인 세션이 있음 (CK-06). 화면에 기존 세션을 돌려주기 위해 세션을 담음
    """

    def __init__(self, session):
        super().__init__("이미 가동 중인 검사가 있습니다.")
        self.session = session


class NoRunningSession(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "가동 중인 검사가 없습니다."
    default_code = "no_running_session"


def get_running_session():
    return (
        InspectionSession.objects.select_related("started_by")
        .filter(status=SessionStatus.RUNNING)
        .first()
    )


def start_session(user):
    """
    U-01 검사 시작: RUNNING 세션 INSERT (검사 주기 60초 기본값)
    """
    running = get_running_session()
    if running:
        raise SessionAlreadyRunning(running)
    try:
        with transaction.atomic():
            return InspectionSession.objects.create(started_by=user)
    except IntegrityError:
        # [검사 시작] 연타로 두 요청이 동시에 들어와 CK-06에 걸린 경우 (TC-05)
        raise SessionAlreadyRunning(get_running_session())


def stop_session(user, end_note=""):
    """
    U-02 검사 종료·종료 보고: 상태·종료자·종료 시각·특이사항을 한 번에 저장 (BR-24)
    """
    with transaction.atomic():
        session = (
            InspectionSession.objects.select_for_update()
            .filter(status=SessionStatus.RUNNING)
            .first()
        )
        if session is None:
            raise NoRunningSession()
        session.status = SessionStatus.STOPPED
        session.ended_by = user
        session.ended_at = timezone.now()
        session.end_note = end_note
        session.save(
            update_fields=["status", "ended_by", "ended_at", "end_note", "updated_at"]
        )
    return session
