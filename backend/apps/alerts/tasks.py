"""
Celery 작업: 경보 점검 (PL-05, Beat 일정)
"""

from celery import shared_task

from . import services


@shared_task
def check_alerts_task():
    """
    Beat가 ALERT_CHECK_SEC마다 부름: 경보 점검 · 멈춘 요청 정리
    손으로 1번 돌릴 때는 관리 명령 check_alerts_once (같은 함수)
    """
    services.check_alerts()
