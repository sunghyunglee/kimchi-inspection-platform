from apps.inspections import services
from apps.inspections.models import JobStatus
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    """
    검사 1회 실행 (Celery 단계 전까지 매 분 실행을 대신함)
    PL-01 요청 생성 → PL-02 AI 호출·원천 저장 → PL-03 정제·판정
    매 분 자동 실행은 카메라 사진 저장(매 분 정각)과 겹치지 않게 정각에서 몇 초 뒤에 돌림
    (Celery Beat 단계에서 설정). 순서가 바뀌어도 회차는 빠지지 않고 다음 실행에서 잡힘
    """

    help = "검사 1회 실행: PL-01 요청 생성, PL-02 AI 호출·원천 저장, PL-03 정제·판정"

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

        event = services.run_inference(job.id, result.frame_ref, result.captured_at)
        if event:
            line = f"판정 {event.decision}: 검출 {event.detect_count}개"
            if event.reasons:
                line += f", 근거 {', '.join(event.reasons)}"
            self.stdout.write(self.style.SUCCESS(line))
            return
        job.refresh_from_db()
        if job.status == JobStatus.FAILED:
            self.stdout.write(self.style.ERROR(f"검사 실패: {job.error_message}"))
