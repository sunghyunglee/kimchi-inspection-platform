from apps.inspections import services, tasks
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    """
    검사 1회 접수 (Celery Beat 단계 전까지 매 분 실행을 대신함)
    PL-01 요청 생성 → 큐에 넣음. PL-02 AI 호출·원천 저장 → PL-03 정제·판정은 Worker가 실행
    검사가 끝날 때까지 기다리지 않음: 결과는 Worker 터미널 로그 · 검사 이력 화면에서 확인
    매 분 자동 실행은 카메라 사진 저장(매 분 정각)과 겹치지 않게 정각에서 몇 초 뒤에 돌림
    (Celery Beat 단계에서 설정). 순서가 바뀌어도 회차는 빠지지 않고 다음 실행에서 잡힘
    """

    help = "검사 1회 접수: PL-01 요청 생성 후 큐에 넣음 (PL-02 · 03은 Worker가 실행)"

    def handle(self, *args, **options):
        result = services.create_inspection_job()
        if result.job is None:
            self.stdout.write(f"요청을 만들지 않았습니다: {result.skip_reason}")
            return
        job = result.job
        scheduled = timezone.localtime(job.scheduled_at)
        self.stdout.write(
            self.style.SUCCESS(
                f"요청 {job.id} 생성: 회차 {scheduled:%H:%M}, 사진 {job.frame_ref}"
            )
        )

        task_id = tasks.enqueue_inference(job)
        if task_id:
            self.stdout.write(self.style.SUCCESS(f"큐에 넣음: task {task_id}"))
            return
        # 큐에 못 넣음: enqueue_inference가 요청을 FAILED로 닫음
        self.stdout.write(self.style.ERROR(f"검사 실패: {job.error_message}"))
