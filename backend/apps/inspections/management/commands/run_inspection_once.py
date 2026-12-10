from apps.inspections import services
from apps.inspections.models import JobStatus
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    """
    검사 1회 실행 (Celery 단계 전까지 매 분 실행을 대신함)
    PL-01 요청 생성 → PL-02 AI 호출·원천 저장. 정제(PL-03)는 다음 단계에서 이어 붙임
    """

    help = "검사 1회 실행: PL-01 요청 생성, PL-02 AI 호출·원천 저장"

    def handle(self, *args, **options):
        result = services.create_inspection_job()
        if result.job is None:
            self.stdout.write(f"요청을 만들지 않았습니다: {result.skip_reason}")
            return
        job = result.job
        scheduled = timezone.localtime(job.scheduled_at)
        self.stdout.write(
            self.style.SUCCESS(
                f"요청 {job.id} 생성: 회차 {scheduled:%H:%M}, 사진 {result.frame_ref}"
            )
        )

        raw_log = services.run_inference(job.id, result.frame_ref, result.captured_at)
        if raw_log:
            self.stdout.write(
                self.style.SUCCESS(
                    f"AI 응답 저장: 시도 {raw_log.attempt_no}, HTTP {raw_log.http_status}"
                )
            )
            return
        job.refresh_from_db()
        if job.status == JobStatus.FAILED:
            self.stdout.write(self.style.ERROR(f"검사 실패: {job.error_message}"))
