"""
Celery 작업: 경보 점검 (PL-05), 감시 카메라 판단 (PL-08). 둘 다 Beat 일정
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


@shared_task
def watch_monitor_camera_task():
    """
    Beat가 MONITOR_CHECK_SEC마다 부름: 감시 카메라 끊김 경보 · 자동 해소
    """
    services.watch_monitor_camera()
