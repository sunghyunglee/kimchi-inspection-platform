"""
12번 모니터링 지표 (Prometheus, 참고 자료 12-5 STEP 2~4)
- Worker가 세는 검사 지표: M01 접수 · M02 완료(성공 · 실패 사유) · M04 대기 시간 · M06 전체 완료 시간
  Worker는 프로세스 2개(--concurrency=2)가 따로 세므로 각자 값을 PROMETHEUS_MULTIPROC_DIR 폴더에 쓰고,
  Worker가 켜질 때 연 9101 주소(start_worker_exporter)에서 합쳐 보여 줌 → Prometheus job worker
- Django가 내보내는 값: M03 Redis 큐 길이 (/pipeline-metrics, 부를 때마다 Redis에 물음) → Prometheus job pipeline
- 지표는 여러 건의 합 · 평균만. 요청 1건 추적은 로그(request_key), OK/NG 숫자는 화면 몫이라 구분값에 넣지 않음
"""

import logging
import os

from apps.common.logs import log_event
from django.conf import settings
from django.http import HttpResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
    multiprocess,
    start_http_server,
)
from redis import Redis
from redis.exceptions import RedisError

from .models import JobStatus

logger = logging.getLogger(__name__)

# Worker 지표 주소: 컨테이너끼리 worker:9101 (monitoring/prometheus.yml)
WORKER_METRICS_PORT = 9101

# ---------- 지표 정의 ----------

# M01 검사 접수: 요청을 큐에 넣은 건수 (Beat의 검사 접수 · 부하 시험 모두 tasks.enqueue_inference를 지남)
JOBS_QUEUED = Counter("kimchi_jobs_queued_total", "검사 요청을 큐에 넣은 건수")

# M02 검사 완료: 상태(SUCCESS · FAILED)와 실패 사유 묶음. 성공은 사유 none
JOBS_FINISHED = Counter(
    "kimchi_jobs_finished_total",
    "끝난 검사 요청 건수 (상태 · 실패 사유)",
    ["status", "reason"],
)

# M04 · M06 구간 시간(초): queue_wait = 요청 생성 → Worker 시작, end_to_end = 요청 생성 → 끝
# 12-3의 AI 서버 M05(ai_pipeline · ai_delay)도 같은 이름에 구간만 다름. 칸 나누기(buckets)는 자료와 같음
STAGE_SECONDS = Histogram(
    "kimchi_stage_duration_seconds",
    "검사 구간별 걸린 시간 (초)",
    ["stage"],
    buckets=(0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 120, 300, 600),
)

# 실패 사유 묶음: 오류 글(error_message) 앞부분 → 사유 5개
# 오류 글을 그대로 넣지 않음 (예: "FastAPI timeout x3, HTTP 500 x1"처럼 값 종류가 끝없이 늘지 않게)
FAIL_REASONS = (
    ("queue unavailable", "queue"),  # 큐(Redis)에 못 넣음
    ("FastAPI", "ai"),  # AI 서버 호출 4번 모두 실패
    ("time limit", "time_limit"),  # Worker 시간 제한(40초)을 넘음
    ("frame not found", "frame"),  # 사진 파일이 없음
    ("invalid response", "response"),  # AI 응답 모양이 약속과 다름
    ("unknown model_key", "response"),  # 등록되지 않은 모델
)


# ---------- 기록 (tasks.py가 부름) ----------


def fail_reason(error_message):
    """
    오류 글 → 실패 사유 묶음. 목록에 없는 글은 other
    """
    for prefix, reason in FAIL_REASONS:
        if error_message.startswith(prefix):
            return reason
    return "other"


def record_queued():
    """
    M01: 요청 1건을 큐에 넣음
    """
    JOBS_QUEUED.inc()


def record_finished(job):
    """
    M02 · M04 · M06: 끝난 요청 1건 (SUCCESS · FAILED). 아직 안 끝난 요청은 세지 않음
    대기 시간(M04)도 끝날 때 요청 행의 시작 시각으로 함께 기록. 큐에 못 넣은 요청은 시작 시각이 없어 대기 시간을 안 남김
    멈춘 요청 정리(2분, alerts)로 닫힌 요청은 세지 않음: 로그 job.failed로 봄
    """
    if job.status == JobStatus.SUCCESS:
        reason = "none"
    elif job.status == JobStatus.FAILED:
        reason = fail_reason(job.error_message)
    else:
        return
    JOBS_FINISHED.labels(job.status, reason).inc()
    if job.started_at:
        STAGE_SECONDS.labels("queue_wait").observe(
            seconds_between(job.created_at, job.started_at)
        )
    STAGE_SECONDS.labels("end_to_end").observe(
        seconds_between(job.created_at, job.finished_at)
    )


def seconds_between(start, end):
    # 시각이 조금 어긋나 음수가 나오면 0 (자료와 같음)
    return max(0.0, (end - start).total_seconds())


# ---------- 보여 주기 ----------


def start_worker_exporter():
    """
    Worker가 켜질 때 1번 (config/celery.py worker_ready): 9101에서 Worker 지표를 보여 줌
    PROMETHEUS_MULTIPROC_DIR가 없으면(PC 터미널에서 celery를 직접 켤 때) 열지 않음. 자료와 같음
    """
    if not os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        return
    # 아직 한 건도 없어도 0으로 보이게 구분값을 미리 만듦 (Grafana 그래프가 비지 않게)
    JOBS_FINISHED.labels(JobStatus.SUCCESS, "none")
    for reason in sorted({reason for _, reason in FAIL_REASONS}):
        JOBS_FINISHED.labels(JobStatus.FAILED, reason)
    for stage in ("queue_wait", "end_to_end"):
        STAGE_SECONDS.labels(stage)
    # 프로세스마다 폴더에 쓴 값 파일을 합쳐서 보여 주는 모음
    registry = CollectorRegistry()
    multiprocess.MultiProcessCollector(registry)
    start_http_server(WORKER_METRICS_PORT, addr="0.0.0.0", registry=registry)
    log_event(logger, "metrics.exporter.started", port=WORKER_METRICS_PORT)


def pipeline_metrics(request):
    """
    /pipeline-metrics (Prometheus job pipeline, 10초마다): M03 Redis 큐 길이
    부를 때마다 Redis에 기다리는 작업 수(llen)를 물어 그 값만 돌려줌
    Redis에 못 닿으면 503 → Prometheus Targets에서 pipeline이 DOWN으로 보임
    """
    registry = CollectorRegistry()
    depth = Gauge(
        "kimchi_redis_queue_depth",
        "Redis 큐에서 Worker를 기다리는 작업 수",
        registry=registry,
    )
    queue = getattr(settings, "CELERY_TASK_DEFAULT_QUEUE", "celery")
    try:
        with Redis.from_url(
            settings.CELERY_BROKER_URL, socket_connect_timeout=2, socket_timeout=2
        ) as client:
            depth.set(client.llen(queue))
    except RedisError:
        return HttpResponse("Redis queue query failed", status=503)
    return HttpResponse(generate_latest(registry), content_type=CONTENT_TYPE_LATEST)
