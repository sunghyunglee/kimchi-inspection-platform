"""
Celery 작업 (PL-02 · 03을 Worker에서 실행)
큐에는 요청 id만 넣고, 사진 경로 · 촬영 시각 · 카메라는 Worker가 요청 행에서 읽음 (12 문서 5.2)
검사 일(AI 호출 · 원천 저장 · 정제 · 실패 처리)은 services.run_inference가 그대로 함. 여기서는 실행 · 시간 제한 · 로그만
"""

import logging

from apps.common.logs import log_event
from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded
from django.utils import timezone

from . import services
from .models import InspectionJob

logger = logging.getLogger(__name__)


@shared_task(bind=True)
def run_inference_task(self, job_id):
    """
    검사 요청 1건 실행. 같은 요청이 두 번 와도 run_inference의 조건부 UPDATE가 한 번만 실행
    soft 시간 제한(CELERY_TASK_SOFT_TIME_LIMIT)을 넘으면 요청을 FAILED "time limit"으로 닫음
    task 줄 = Worker가 받은 작업 1번, job 줄(services) = 검사 요청 1건. task_id로 Celery 로그와 이어 찾음
    """
    started_at = timezone.now()
    log_event(logger, "task.started", job_id=job_id, task_id=self.request.id)
    try:
        services.run_inference(job_id)
    except SoftTimeLimitExceeded:
        # 끝난 요청(SUCCESS · FAILED)이면 fail_job이 그대로 둠
        services.fail_job(InspectionJob.objects.get(id=job_id), "time limit")
    status = InspectionJob.objects.values_list("status", flat=True).get(id=job_id)
    log_event(
        logger,
        "task.done",
        job_id=job_id,
        task_id=self.request.id,
        status=status,
        duration_ms=services.ms_between(started_at, timezone.now()),
    )
