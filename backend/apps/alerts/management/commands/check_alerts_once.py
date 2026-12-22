from apps.alerts import services
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    """
    경보 점검 1회를 손으로 (Beat가 ALERT_CHECK_SEC마다 하는 일과 같음: tasks.check_alerts_task, PL-05)
    """

    help = "경보 점검 1회: 검사 공백·감시 카메라 점검 경보, 멈춘 요청 정리"

    def handle(self, *args, **options):
        result = services.check_alerts()
        if result.skip_reason:
            self.stdout.write(f"경보 점검 건너뜀: {result.skip_reason}")
        for alert in result.opened:
            self.stdout.write(
                self.style.WARNING(
                    f"경보 {alert.id} 생성: {alert.get_alert_type_display()}"
                    f" ({alert.device.device_code})"
                )
            )
        for job in result.stale_jobs:
            self.stdout.write(
                self.style.WARNING(f"요청 {job.id} 실패 처리: {job.error_message}")
            )
        if not (result.skip_reason or result.opened or result.stale_jobs):
            self.stdout.write("새 경보와 멈춘 요청이 없습니다.")
