"""
Celery 작업: 검사 접수(PL-01, Beat 일정) · 검사 실행(PL-02 · 03, Worker)
큐에는 요청 id만 넣고, 사진 경로 · 촬영 시각 · 카메라는 Worker가 요청 행에서 읽음 (12 문서 5.2)
검사 일(요청 생성 · AI 호출 · 원천 저장 · 정제 · 실패 처리)은 services가 그대로 함. 여기서는 접수 · 실행 · 시간 제한 · 로그 · 지표만
지표(12번 모니터링): 접수 M01은 큐에 넣은 뒤, 완료 M02 · 대기 M04 · 전체 M06은 요청이 끝난 뒤 (metrics.py)
"""

import logging

from apps.common.logs import log_event
from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded
from django.utils import timezone
from kombu.exceptions import OperationalError

from . import metrics, services
from .models import InspectionJob

logger = logging.getLogger(__name__)


@shared_task
def create_inspection_job_task():
    """
    Beat가 INSPECTION_CHECK_SEC마다 부름: 새 회차 사진이 있으면 요청을 만들고 큐에 넣음
    사진이 없으면(아직 안 찍힘 · 라인 정지 · 검사 공백) 아무것도 하지 않음. 같은 회차는 UNIQUE가 1건만 남김
    손으로 1번 돌릴 때는 관리 명령 run_inspection_once (같은 두 함수)
    """
    result = services.create_inspection_job()
    if result.job:
        enqueue_inference(result.job)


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
    job = InspectionJob.objects.get(id=job_id)
    # 이 작업이 시작한 요청만 지표에 셈 (같은 요청이 두 번 와도 1번만: 두 번째는 시작 시각이 이 작업보다 앞)
    if job.started_at and job.started_at >= started_at:
        metrics.record_finished(job)
    log_event(
        logger,
        "task.done",
        job_id=job_id,
        task_id=self.request.id,
        status=job.status,
        duration_ms=services.ms_between(started_at, timezone.now()),
    )


def enqueue_inference(job):
    """
    검사 요청 1건 접수: 요청 id를 큐에 넣음 → Worker가 run_inference_task로 실행
    create_inspection_job이 요청 행을 커밋한 뒤에 부름 (Worker가 행을 바로 찾도록, 트랜잭션 안에서 부르지 않음)
    큐(Redis)에 못 넣으면 요청을 FAILED "queue unavailable"로 닫음: 접수 성공으로 치지 않고 OK/NG도 만들지 않음
    돌려주는 값: task id (못 넣으면 None)
    """
    started_at = timezone.now()
    try:
        task = run_inference_task.delay(job.id)
    except OperationalError:
        # Redis가 꺼졌거나 주소가 틀림 (Celery가 짧게 몇 번 다시 해 본 뒤에 남)
        services.fail_job(job, "queue unavailable")
        metrics.record_finished(job)
        return None
    metrics.record_queued()
    log_event(
        logger,
        "job.queued",
        job_id=job.id,
        request_key=job.request_key,
        task_id=task.id,
        duration_ms=services.ms_between(started_at, timezone.now()),
    )
    return task.id
