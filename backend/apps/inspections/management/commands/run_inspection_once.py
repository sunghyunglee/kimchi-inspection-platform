from apps.inspections import services
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    """
    검사 1회 실행 (Celery 단계 전까지 매 분 실행을 대신함)
    지금은 PL-01 요청 생성까지. 다음 단계에서 AI 호출·정제를 이어 붙임
    """

    help = "검사 1회 실행: PL-01 요청 생성"

    def handle(self, *args, **options):
        result = services.create_inspection_job()
        if result.job is None:
            self.stdout.write(f"요청을 만들지 않았습니다: {result.skip_reason}")
            return
        scheduled = timezone.localtime(result.job.scheduled_at)
        self.stdout.write(
            self.style.SUCCESS(
                f"요청 {result.job.id} 생성: 회차 {scheduled:%H:%M}, 사진 {result.frame_ref}"
            )
        )
