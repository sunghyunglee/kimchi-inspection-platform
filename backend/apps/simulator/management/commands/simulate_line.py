import time
from datetime import timedelta
from pathlib import Path

from apps.simulator import services
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone


class Command(BaseCommand):
    """
    라인 시뮬레이터 (개발용, DEBUG=True일 때만). 실제 시간으로 1초마다 한 걸음(services.tick)
    카메라 쪽만: 검사 접수 · 경보 점검 · 감시 카메라 판단은 Celery Beat + Worker가 함
    검사 시작·종료는 지금처럼 화면이나 API로 함
    """

    help = (
        "라인 시뮬레이터 (개발용): 검사 간격(INSPECTION_INTERVAL_SEC)마다 검사 카메라 사진 저장, "
        "10초마다 감시 카메라 값 갱신. 검사 · 경보 점검 · 감시 카메라 판단은 Celery Beat가 함. Ctrl+C로 멈춤. "
        "실제 검사 카메라를 쓸 때는 --monitor-only"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--pause",
            action="append",
            default=[],
            metavar="HH:MM-HH:MM",
            help="라인 멈춤 구간(점심): 사진 없음, 감시 카메라 영상은 오지만 움직임 없음. 여러 번 줄 수 있음",
        )
        parser.add_argument(
            "--gap",
            action="append",
            default=[],
            metavar="HH:MM-HH:MM",
            help="커넥터 빠짐 구간: 움직임은 있고 사진만 없음 → 5분 뒤 검사 공백 경보. 여러 번 줄 수 있음",
        )
        parser.add_argument(
            "--monitor-off",
            action="append",
            default=[],
            metavar="HH:MM-HH:MM",
            help="감시 카메라 영상 끊김 구간: 사진은 그대로, 감시 카메라 값 없음 → 30초 뒤 끊김 경보. 여러 번 줄 수 있음",
        )
        parser.add_argument(
            "--images",
            metavar="DIR",
            help="돌려 쓸 jpg 폴더. 없으면 시각을 적은 회색 JPG를 만듦",
        )
        parser.add_argument(
            "--minutes", type=int, metavar="N", help="N분 뒤 멈춤. 없으면 Ctrl+C까지"
        )
        parser.add_argument(
            "--monitor-only",
            action="store_true",
            help="감시 카메라 값만 씀. 검사 카메라 사진은 실제 카메라가 카메라 API로 보냄 (--images · --gap과 같이 쓰지 않음)",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            # 가짜 카메라 값이 실제 환경 DB에 쓰이지 않게
            raise CommandError("개발용 명령입니다. DEBUG=True일 때만 실행합니다.")
        try:
            plan = services.LinePlan(
                pauses=[services.parse_window(text) for text in options["pause"]],
                gaps=[services.parse_window(text) for text in options["gap"]],
                monitor_offs=[
                    services.parse_window(text) for text in options["monitor_off"]
                ],
            )
        except ValueError as error:
            raise CommandError(str(error))
        if options["monitor_only"]:
            if options["images"] or options["gap"]:
                raise CommandError(
                    "--monitor-only는 사진을 만들지 않아 --images · --gap과 같이 쓰지 않습니다."
                )
            plan.monitor_only = True
        if options["images"]:
            plan.images = sorted(Path(options["images"]).expanduser().glob("*.jpg"))
            if not plan.images:
                raise CommandError(f"jpg 파일이 없습니다: {options['images']}")
        for line in services.check_cameras():
            self.stdout.write(self.style.WARNING(line))

        start = timezone.now()
        end = None
        if options["minutes"] is not None:
            end = start + timedelta(minutes=options["minutes"])
        if plan.monitor_only:
            self.stdout.write(
                "라인 시뮬레이터 시작 (감시 카메라 값만, 검사 카메라 사진은 카메라 API로 받음). Ctrl+C로 멈춤"
            )
        else:
            self.stdout.write(
                f"라인 시뮬레이터 시작 (사진 폴더 {settings.FRAME_DIR}, "
                f"검사 간격 {settings.INSPECTION_INTERVAL_SEC}초). Ctrl+C로 멈춤"
            )
        # 감시 카메라 값을 먼저 씀 → 오래된 값 때문에 감시 카메라 점검 · 끊김 경보가 열리지 않음
        if not plan.is_monitor_off(start):
            for line in services.watch_monitor(plan, start.replace(microsecond=0)):
                self.stdout.write(line)
        try:
            while True:
                step = services.next_step(timezone.now())
                if end and step > end:
                    break
                time.sleep(max(0.0, (step - timezone.now()).total_seconds()))
                for line in services.tick(plan, step):
                    self.stdout.write(f"{timezone.localtime(step):%H:%M:%S} {line}")
        except KeyboardInterrupt:
            pass
        self.stdout.write("라인 시뮬레이터를 멈췄습니다.")
