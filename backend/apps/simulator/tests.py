import shutil
import tempfile
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path

from apps.accounts.models import User
from apps.alerts.models import Alert, AlertStatus, AlertType
from apps.devices.models import Device, DeviceRole, DeviceType
from apps.inspections.models import InspectionJob, InspectionSession, JobStatus
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from PIL import Image

from . import services


def at(hour, minute, second=0):
    return timezone.make_aware(datetime(2026, 12, 1, hour, minute, second))


class WindowTest(SimpleTestCase):
    def test_contains_start_not_end(self):
        window = services.parse_window("12:00-13:00")
        self.assertTrue(window.contains(at(12, 0)))
        self.assertTrue(window.contains(at(12, 59, 55)))
        self.assertFalse(window.contains(at(13, 0)))

    def test_bad_window_rejected(self):
        for text in ("1200-1300", "12:00", "13:00-12:00"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                services.parse_window(text)

    def test_gap_span_shows_date_across_days(self):
        self.assertEqual(services.gap_span(at(8, 2), at(8, 8)), "08:02:00~08:08:00")
        next_day = at(8, 8) + timedelta(days=1)
        self.assertEqual(
            services.gap_span(at(19, 32), next_day), "12-01 19:32:00~12-02 08:08:00"
        )

    def test_next_step_is_next_five_seconds(self):
        self.assertEqual(
            services.next_step(at(8, 0, 3) + timedelta(microseconds=500)), at(8, 0, 5)
        )
        self.assertEqual(services.next_step(at(8, 0, 5)), at(8, 0, 10))


class LineSimulatorTest(TestCase):
    """
    tick(now)을 지난 고정 날짜로 5초씩 돌림 (sleep 없음, 사진 폴더는 임시 폴더)
    """

    fixtures = ["mock_model"]

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.monitor = Device.objects.create(
            device_code="MON-01",
            device_name="감시 카메라",
            device_role=DeviceRole.MONITOR,
            device_type=DeviceType.MOCK,
            is_active=True,
        )

    def setUp(self):
        self.media = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.media)
        override = override_settings(
            MEDIA_ROOT=self.media,
            FRAME_DIR=self.media / "frames",
            AI_USE_MOCK=True,
            AI_MOCK_SCHEDULE="",
        )
        override.enable()
        self.addCleanup(override.disable)
        self.day_dir = self.media / "frames" / "2026" / "12" / "01"

    def start_session(self):
        return InspectionSession.objects.create(
            started_by=self.worker, started_at=at(8, 0)
        )

    def run_line(self, plan, start, end):
        lines = []
        now = start
        while now <= end:
            lines += services.tick(plan, now)
            now += timedelta(seconds=services.STEP_SEC)
        return lines

    def job_minutes(self):
        return [
            timezone.localtime(job.scheduled_at).strftime("%H:%M")
            for job in InspectionJob.objects.order_by("scheduled_at")
        ]

    def test_frame_saved_on_the_minute(self):
        plan = services.LinePlan(run_jobs=False)
        services.tick(plan, at(8, 0))
        services.tick(plan, at(8, 0, 5))
        self.assertEqual([p.name for p in self.day_dir.iterdir()], ["080000.jpg"])
        with Image.open(self.day_dir / "080000.jpg") as image:
            self.assertEqual(image.format, "JPEG")

    def test_no_frame_in_pause_or_gap(self):
        plan = services.LinePlan(
            pauses=[services.parse_window("12:00-13:00")],
            gaps=[services.parse_window("13:00-13:15")],
            run_jobs=False,
        )
        for now in (at(12, 30), at(13, 5), at(13, 15)):
            services.tick(plan, now)
        self.assertEqual([p.name for p in self.day_dir.iterdir()], ["131500.jpg"])

    def test_images_folder_reused(self):
        source = self.media / "source"
        source.mkdir()
        (source / "a.jpg").write_bytes(b"a")
        (source / "b.jpg").write_bytes(b"b")
        plan = services.LinePlan(images=sorted(source.glob("*.jpg")), run_jobs=False)
        services.tick(plan, at(8, 0))
        services.tick(plan, at(8, 1))
        # 분 번호(08:00 = 480)로 돌려 씀
        self.assertEqual((self.day_dir / "080000.jpg").read_bytes(), b"a")
        self.assertEqual((self.day_dir / "080100.jpg").read_bytes(), b"b")

    def test_no_jobs_keeps_camera_only(self):
        self.start_session()
        plan = services.LinePlan(run_jobs=False)
        self.run_line(plan, at(8, 0), at(8, 1))
        self.assertEqual(len(list(self.day_dir.iterdir())), 2)
        self.assertFalse(InspectionJob.objects.exists())
        self.monitor.refresh_from_db()
        self.assertEqual(self.monitor.last_seen_at, at(8, 1))

    def test_gap_alert_opens_and_resolves(self):
        # TC-08: 움직임은 있는데 08:02~08:07 사진 없음 → 공백 경보 → 08:08 사진으로 자동 해소
        self.start_session()
        plan = services.LinePlan(gaps=[services.parse_window("08:02-08:08")])
        lines = self.run_line(plan, at(8, 0), at(8, 8, 30))
        self.assertEqual(self.job_minutes(), ["08:00", "08:01", "08:08"])
        self.assertFalse(
            InspectionJob.objects.exclude(status=JobStatus.SUCCESS).exists()
        )
        alert = Alert.objects.get()
        self.assertEqual(alert.alert_type, AlertType.INSPECTION_GAP)
        self.assertEqual(alert.status, AlertStatus.RESOLVED)
        self.assertEqual(alert.gap_started_at, at(8, 2))
        self.assertEqual(alert.gap_ended_at, at(8, 8))
        self.assertEqual(alert.resolved_at, at(8, 8, 5))
        self.assertIn(f"경보 {alert.id} 생성: 검사 공백 (CAM-01)", lines)
        self.assertIn(f"경보 {alert.id} 자동 해소: 검사 공백 08:02:00~08:08:00", lines)

    def test_pause_ends_flow_without_alert(self):
        # TC-07: 점심에는 사진도 움직임도 없음 → 흐름 끝, 경보 없음, 영상 수신은 계속
        self.start_session()
        plan = services.LinePlan(pauses=[services.parse_window("08:02-08:10")])
        lines = self.run_line(plan, at(8, 0), at(8, 9, 30))
        self.assertEqual(self.job_minutes(), ["08:00", "08:01"])
        self.assertFalse(Alert.objects.exists())
        self.monitor.refresh_from_db()
        self.assertIsNone(self.monitor.motion_started_at)
        self.assertEqual(self.monitor.last_motion_at, at(8, 1, 50))
        self.assertEqual(self.monitor.last_seen_at, at(8, 9, 30))
        self.assertIn("감시 카메라: 흐름 끝 (1분 넘게 움직임 없음)", lines)

    def test_stale_monitor_values_start_new_flow(self):
        # 어제 값이 남은 감시 카메라로 시작해도 흐름 시작은 지금 → 바로 공백 경보가 열리지 않음
        yesterday = at(19, 31) - timedelta(days=1)
        InspectionSession.objects.create(
            started_by=self.worker, started_at=yesterday.replace(hour=8, minute=0)
        )
        Device.objects.filter(pk=self.monitor.pk).update(
            last_seen_at=yesterday,
            last_motion_at=yesterday,
            motion_started_at=yesterday,
        )
        lines = self.run_line(services.LinePlan(), at(8, 0, 10), at(8, 0, 30))
        self.assertFalse(Alert.objects.exists())
        self.monitor.refresh_from_db()
        self.assertEqual(self.monitor.motion_started_at, at(8, 0, 10))
        self.assertIn("감시 카메라: 흐름 시작", lines)

    def test_command_needs_debug(self):
        with self.assertRaises(CommandError):
            call_command("simulate_line", stdout=StringIO())

    @override_settings(DEBUG=True)
    def test_command_rejects_bad_window(self):
        with self.assertRaises(CommandError):
            call_command("simulate_line", "--pause", "1200", stdout=StringIO())

    @override_settings(DEBUG=True)
    def test_command_writes_monitor_first_and_stops(self):
        out = StringIO()
        call_command("simulate_line", "--minutes", "0", stdout=out)
        self.assertIn("라인 시뮬레이터를 멈췄습니다.", out.getvalue())
        self.monitor.refresh_from_db()
        self.assertIsNotNone(self.monitor.motion_started_at)
