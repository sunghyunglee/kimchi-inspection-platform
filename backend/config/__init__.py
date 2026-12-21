# Django가 켜질 때 Celery 앱도 불러 둠: tasks.py의 @shared_task가 이 앱(설정 · Redis 주소)을 쓰게
from .celery import app as celery_app

__all__ = ("celery_app",)
