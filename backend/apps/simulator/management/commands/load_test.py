import logging
import os
import time

from apps.common.logs import log_event
from apps.inspections.tasks import enqueue_inference
from apps.simulator import services
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

logger = logging.getLogger(__name__)

# 끝나기를 기다리는 최대 초 한도
MAX_WAIT_SEC = 600


class Command(BaseCommand):
    """
    부하 시험 (개발용, DEBUG=True일 때만, 모니터링 실험): 검사 요청 N건을 한꺼번에 큐에 넣고 끝날 때까지 기다림
    Worker 컨테이너에서 실행 (접수 지표 M01이 Worker 지표 폴더에 남아 Prometheus에 잡힘):
      docker compose exec worker python manage.py load_test --count 30
    흐름: 시험용 세션(간격 1초) · 사진 1장 · 요청 N건 → 큐에 넣음 → 세션 닫음 → 1초마다 DB에서 끝난 수를 셈
    로그(JSON 1줄): loadtest.started · loadtest.queued · loadtest.done (Prometheus 값과 맞춰 볼 결과)
    """

    help = "부하 시험 (개발용): 검사 요청 N건을 한꺼번에 큐에 넣고 끝날 때까지 기다림. DEBUG=True일 때만"

    def add_arguments(self, parser):
        parser.add_argument(
            "--count",
            type=int,
            default=1,
            metavar="N",
            help=f"요청 건수 1~{services.LOAD_MAX_COUNT} (기본 1)",
        )
        parser.add_argument(
            "--wait",
            type=int,
            default=120,
            metavar="SEC",
            help=f"끝나기를 기다리는 최대 초 1~{MAX_WAIT_SEC} (기본 120). 넘으면 미완료로 셈",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            # 시험 요청이 실제 환경 DB에 쓰이지 않게
            raise CommandError("개발용 명령입니다. DEBUG=True일 때만 실행합니다.")
        count, wait = options["count"], options["wait"]
        if not 1 <= count <= services.LOAD_MAX_COUNT:
            raise CommandError(f"--count는 1~{services.LOAD_MAX_COUNT}입니다: {count}")
        if not 1 <= wait <= MAX_WAIT_SEC:
            raise CommandError(f"--wait는 1~{MAX_WAIT_SEC}초입니다: {wait}")
        if not os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
            self.stdout.write(
                self.style.WARNING(
                    "Worker 컨테이너 밖에서 실행 중: 접수 지표(M01)가 Prometheus에 안 잡힙니다. "
                    "docker compose exec worker python manage.py load_test 로 실행하세요."
                )
            )
        try:
            run = services.start_load_test(count)
        except services.LoadTestRefused as error:
            raise CommandError(str(error)) from None
        log_event(
            logger,
            "loadtest.started",
            session_id=run.session.id,
            count=count,
            frame_ref=run.frame_ref,
        )
        self.stdout.write(
            f"부하 시험 시작: 요청 {count}건 · 세션 #{run.session.id} (간격 "
            f"{run.session.interval_sec}초) · 사진 {run.frame_ref}"
        )

        started_at = timezone.now()
        queued = sum(1 for job in run.jobs if enqueue_inference(job))
        services.close_load_session(run)
        queue_ms = services.ms(started_at, timezone.now())
        log_event(
            logger,
            "loadtest.queued",
            session_id=run.session.id,
            queued=queued,
            duration_ms=queue_ms,
        )
        self.stdout.write(
            f"큐에 넣음 {queued}/{count}건 ({queue_ms}ms). 세션은 닫음, 실행은 Worker가 계속"
        )

        success, failed, unfinished = self.wait_until_done(run, started_at, wait)
        summary = services.load_summary(run)
        log_event(
            logger,
            "loadtest.done",
            logging.WARNING if failed or unfinished else logging.INFO,
            session_id=run.session.id,
            count=count,
            success=success,
            failed=failed,
            unfinished=unfinished,
            **summary,
        )
        self.stdout.write(
            f"결과: 성공 {success} · 실패 {failed} · 미완료 {unfinished} (요청 {count}건)"
        )
        self.stdout.write(
            f"시간: 대기 평균 {summary['wait_ms_avg'] / 1000:.2f}초 · 전체 평균 "
            f"{summary['total_ms_avg'] / 1000:.2f}초 · 전체 최대 {summary['total_ms_max'] / 1000:.2f}초 · "
            f"첫 요청 → 마지막 끝 {summary['span_ms'] / 1000:.2f}초 · AI 다시 부름 {summary['retries']}번"
        )

    def wait_until_done(self, run, started_at, wait):
        """
        1초마다 DB에서 끝난 수를 셈. 바뀔 때만 1줄 찍음. 다 끝나거나 wait초가 지나면 멈춤
        """
        last = None
        while True:
            progress = services.load_progress(run)
            elapsed = (timezone.now() - started_at).total_seconds()
            if progress != last:
                success, failed, unfinished = progress
                self.stdout.write(
                    f"  {elapsed:5.1f}초: 끝 {success + failed}/{len(run.jobs)} "
                    f"(성공 {success} · 실패 {failed})"
                )
                last = progress
            if progress[2] == 0 or elapsed >= wait:
                return progress
            time.sleep(1)
