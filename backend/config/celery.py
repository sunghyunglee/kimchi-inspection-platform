"""
Celery 앱: Worker · Beat가 이 앱으로 Django 설정(CELERY_*, Beat 일정 포함)과 각 앱의 tasks.py를 찾는다
실행 (backend 폴더에서, 터미널 따로): celery -A config worker -l info / celery -A config beat -l info
"""

import os

from celery import Celery
from celery.signals import worker_init, worker_ready

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("config")
# settings.py의 CELERY_로 시작하는 값을 Celery 설정으로 읽음
app.config_from_object("django.conf:settings", namespace="CELERY")
# INSTALLED_APPS 각 앱의 tasks.py를 찾아 작업을 등록
app.autodiscover_tasks()


@worker_init.connect
def mark_worker_logs(**kwargs):
    """
    Worker에서 남긴 로그는 component를 worker로 (12 문서 473행: beat · worker · fastapi · channels)
    같은 services 코드라도 runserver · 관리 명령에서 돌면 django, Worker에서 돌면 worker로 찍힘
    """
    from apps.common import logs

    logs.COMPONENT = "worker"


@worker_ready.connect
def expose_worker_metrics(**kwargs):
    """
    Worker가 작업을 받을 준비가 되면 9101에서 지표를 보여 줌 (12번 모니터링, 참고 자료 12-5 STEP 3)
    프로세스 2개의 값을 합쳐 여는 일은 apps.inspections.metrics.start_worker_exporter
    """
    from apps.inspections import metrics

    metrics.start_worker_exporter()
