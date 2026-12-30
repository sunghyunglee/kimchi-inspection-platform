import os
import shutil
import tempfile
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

from apps.accounts.models import User
from apps.alerts.models import Alert, AlertStatus, AlertType
from apps.alerts.services import check_alerts, watch_monitor_camera
from apps.devices.models import Device, DeviceRole, DeviceType
from apps.inspections.models import InspectionJob, InspectionSession, JobStatus
from apps.inspections.services import create_inspection_job
from apps.inspections.tasks import enqueue_inference
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from PIL import Image
from prometheus_client import REGISTRY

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

    def test_next_step_is_next_second(self):
        self.assertEqual(
            services.next_step(at(8, 0, 3) + timedelta(microseconds=500)), at(8, 0, 4)
        )
        self.assertEqual(services.next_step(at(8, 0, 5)), at(8, 0, 6))

    def test_photo_on_interval(self):
        # 사진 자리 = 0시부터 검사 간격 단위. 60초면 매 분 정각(08:00 = 480번), 30초면 0초 · 30초
        self.assertEqual(services.photo_number(at(8, 0)), 480)
        self.assertIsNone(services.photo_number(at(8, 0, 30)))
        with override_settings(INSPECTION_INTERVAL_SEC=30):
            self.assertEqual(services.photo_number(at(8, 0, 30)), 961)
            self.assertIsNone(services.photo_number(at(8, 0, 31)))


class LineSimulatorTest(TestCase):
    """
    tick(now)을 지난 고정 날짜로 1초씩 돌림 (sleep 없음, 사진 폴더는 임시 폴더)
    검사 접수 · 경보 점검은 Beat 작업과 같은 함수를 시각만 정해서 부름 (Worker는 테스트 설정으로 그 자리에서 실행)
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

    def run_line(self, plan, start, end, beat=True):
        """
        start~end를 1초씩: 카메라(tick) + Beat 대신 검사 접수(INSPECTION_CHECK_SEC마다) · 경보 점검(매 분 30초)
        · 감시 카메라 판단(MONITOR_CHECK_SEC마다)
        """
        lines = []
        now = start
        while now <= end:
            lines += services.tick(plan, now)
            if beat and now.second % settings.INSPECTION_CHECK_SEC == 0:
                result = create_inspection_job(now=now)
                if result.job:
                    enqueue_inference(result.job)
            if beat and now.second == 30:
                check_alerts(now=now)
            if beat and now.second % settings.MONITOR_CHECK_SEC == 0:
                watch_monitor_camera(now=now)
            now += timedelta(seconds=services.STEP_SEC)
        return lines

    def job_minutes(self):
        return [
            timezone.localtime(job.scheduled_at).strftime("%H:%M")
            for job in InspectionJob.objects.order_by("scheduled_at")
        ]

    def test_frame_saved_on_the_minute(self):
        # 검사 간격 60초 = 매 분 정각. 다 쓴 뒤 이름을 바꾸므로 .part 파일이 남지 않음
        self.run_line(services.LinePlan(), at(8, 0), at(8, 0, 59), beat=False)
        self.assertEqual([p.name for p in self.day_dir.iterdir()], ["080000.jpg"])
        with Image.open(self.day_dir / "080000.jpg") as image:
            self.assertEqual(image.format, "JPEG")

    @override_settings(INSPECTION_INTERVAL_SEC=30)
    def test_frame_every_interval(self):
        self.run_line(services.LinePlan(), at(8, 0), at(8, 1), beat=False)
        self.assertEqual(
            sorted(p.name for p in self.day_dir.iterdir()),
            ["080000.jpg", "080030.jpg", "080100.jpg"],
        )

    def test_no_frame_in_pause_or_gap(self):
        plan = services.LinePlan(
            pauses=[services.parse_window("12:00-13:00")],
            gaps=[services.parse_window("13:00-13:15")],
        )
        for now in (at(12, 30), at(13, 5), at(13, 15)):
            services.tick(plan, now)
        self.assertEqual([p.name for p in self.day_dir.iterdir()], ["131500.jpg"])

    def test_images_folder_reused(self):
        source = self.media / "source"
        source.mkdir()
        (source / "a.jpg").write_bytes(b"a")
        (source / "b.jpg").write_bytes(b"b")
        plan = services.LinePlan(images=sorted(source.glob("*.jpg")))
        services.tick(plan, at(8, 0))
        services.tick(plan, at(8, 1))
        # 분 번호(08:00 = 480)로 돌려 씀
        self.assertEqual((self.day_dir / "080000.jpg").read_bytes(), b"a")
        self.assertEqual((self.day_dir / "080100.jpg").read_bytes(), b"b")

    def test_camera_only(self):
        # 시뮬레이터는 사진 · 감시 카메라 값만. 요청은 Beat(검사 접수)가 만듦
        self.start_session()
        self.run_line(services.LinePlan(), at(8, 0), at(8, 1), beat=False)
        self.assertEqual(len(list(self.day_dir.iterdir())), 2)
        self.assertFalse(InspectionJob.objects.exists())
        self.monitor.refresh_from_db()
        self.assertEqual(self.monitor.last_seen_at, at(8, 1))

    def test_monitor_only_writes_no_frame(self):
        # 실제 검사 카메라(카메라 API)를 쓸 때: 감시 카메라 값만, 사진은 만들지 않음
        self.start_session()
        plan = services.LinePlan(monitor_only=True)
        self.run_line(plan, at(8, 0), at(8, 1), beat=False)
        self.assertFalse(self.day_dir.exists())
        self.monitor.refresh_from_db()
        self.assertEqual(self.monitor.last_seen_at, at(8, 1))

    def test_gap_alert_opens_and_resolves(self):
        # TC-08: 움직임은 있는데 08:02~08:07 사진 없음 → 공백 경보 → 08:08 사진으로 자동 해소
        self.start_session()
        plan = services.LinePlan(gaps=[services.parse_window("08:02-08:08")])
        self.run_line(plan, at(8, 0), at(8, 8, 30))
        self.assertEqual(self.job_minutes(), ["08:00", "08:01", "08:08"])
        self.assertFalse(
            InspectionJob.objects.exclude(status=JobStatus.SUCCESS).exists()
        )
        alert = Alert.objects.get()
        self.assertEqual(alert.alert_type, AlertType.INSPECTION_GAP)
        self.assertEqual(alert.status, AlertStatus.RESOLVED)
        self.assertEqual(alert.gap_started_at, at(8, 2))
        self.assertEqual(alert.gap_ended_at, at(8, 8))
        # 08:07:30 경보 점검에서 열리고, 08:08:00 사진을 같은 걸음의 검사 접수가 잡아 해소
        self.assertEqual(alert.resolved_at, at(8, 8))

    def test_monitor_off_alert_opens_and_resolves(self):
        # TC-15: 08:02~08:04 감시 카메라 영상 끊김 (마지막 영상 08:01:50)
        # → 08:02:30 판단에서 30초 넘어 끊김 경보 → 08:04:00 영상으로 자동 해소. 사진은 그대로
        self.start_session()
        plan = services.LinePlan(monitor_offs=[services.parse_window("08:02-08:04")])
        lines = self.run_line(plan, at(8, 0), at(8, 2, 20))
        self.assertFalse(Alert.objects.exists())
        lines += self.run_line(plan, at(8, 2, 21), at(8, 2, 30))
        alert = Alert.objects.get()
        self.assertEqual(
            (alert.alert_type, alert.status),
            (AlertType.MONITOR_OFFLINE, AlertStatus.OPEN),
        )
        lines += self.run_line(plan, at(8, 2, 31), at(8, 4, 30))
        alert.refresh_from_db()
        self.assertEqual(alert.status, AlertStatus.RESOLVED)
        self.assertEqual(alert.resolved_at, at(8, 4))
        self.assertEqual(alert.resolve_note, "영상 다시 수신")
        self.assertEqual(Alert.objects.count(), 1)
        self.assertEqual(
            self.job_minutes(), ["08:00", "08:01", "08:02", "08:03", "08:04"]
        )
        self.assertIn("감시 카메라: 영상 끊김 (구간 시작)", lines)
        self.assertIn("감시 카메라: 영상 다시 들어옴 (구간 끝)", lines)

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
        for option in ("--pause", "--gap", "--monitor-off"):
            with self.subTest(option=option), self.assertRaises(CommandError):
                call_command("simulate_line", option, "1200", stdout=StringIO())

    @override_settings(DEBUG=True)
    def test_command_monitor_only(self):
        out = StringIO()
        call_command("simulate_line", "--monitor-only", "--minutes", "0", stdout=out)
        self.assertIn("감시 카메라 값만", out.getvalue())
        for option in ("--images", "--gap"):
            with self.subTest(option=option), self.assertRaises(CommandError):
                call_command(
                    "simulate_line",
                    "--monitor-only",
                    option,
                    "12:00-13:00" if option == "--gap" else str(self.media),
                    stdout=StringIO(),
                )

    @override_settings(DEBUG=True)
    def test_command_writes_monitor_first_and_stops(self):
        out = StringIO()
        call_command("simulate_line", "--minutes", "0", stdout=out)
        self.assertIn("검사 간격 60초", out.getvalue())
        self.assertIn("라인 시뮬레이터를 멈췄습니다.", out.getvalue())
        self.monitor.refresh_from_db()
        self.assertIsNotNone(self.monitor.motion_started_at)


@override_settings(DEBUG=True)
class LoadTestCommandTest(TestCase):
    """
    부하 시험 load_test: 요청 N건을 한꺼번에 만들고 큐에 넣음 (테스트에서는 Worker 작업이 그 자리에서 실행)
    """

    fixtures = ["mock_model"]

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            "admin1", password="kimchi-admin-01", full_name="김관리"
        )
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

    def run_command(self, *args):
        out = StringIO()
        with self.assertLogs("apps.simulator", "INFO") as logs:
            call_command("load_test", *args, stdout=out)
        events = {
            record.event: record.fields
            for record in logs.records
            if hasattr(record, "event")
        }
        return out.getvalue(), events

    def test_jobs_run_and_session_closes(self):
        output, events = self.run_command("--count", "3")
        session = InspectionSession.objects.get()
        # 시험용 세션: 간격 1초, 관리자가 열고, 요청을 넣은 뒤 바로 닫음
        self.assertEqual(session.interval_sec, 1)
        self.assertEqual(session.started_by, self.admin)
        self.assertEqual(session.status, "STOPPED")
        self.assertEqual(session.end_note, "부하 시험 load_test 3건 (시험 요청)")
        jobs = list(InspectionJob.objects.order_by("scheduled_at"))
        self.assertEqual([job.status for job in jobs], [JobStatus.SUCCESS] * 3)
        # 1초 간격 회차 3개, 사진은 frames 밖 loadtest/ 1장을 같이 씀
        gaps = [
            (b.scheduled_at - a.scheduled_at).seconds for a, b in zip(jobs, jobs[1:])
        ]
        self.assertEqual(gaps, [1, 1])
        self.assertEqual({job.frame_ref for job in jobs}, {jobs[0].frame_ref})
        self.assertTrue(jobs[0].frame_ref.startswith("loadtest/"))
        self.assertTrue((self.media / jobs[0].frame_ref).is_file())
        self.assertIn("큐에 넣음 3/3건", output)
        self.assertIn("결과: 성공 3 · 실패 0 · 미완료 0 (요청 3건)", output)
        self.assertEqual(events["loadtest.started"]["count"], 3)
        self.assertEqual(events["loadtest.queued"]["queued"], 3)
        done = events["loadtest.done"]
        self.assertEqual(
            (done["success"], done["failed"], done["unfinished"]), (3, 0, 0)
        )
        self.assertEqual(done["retries"], 0)
        self.assertGreaterEqual(done["total_ms_max"], done["total_ms_avg"])

    def test_beat_does_not_pick_load_photo(self):
        # 시험 사진은 frames/ 밖이라, 다음 실제 검사의 검사 접수가 고르지 않음
        self.run_command("--count", "1")
        InspectionSession.objects.create(started_by=self.worker)
        self.assertIsNone(create_inspection_job().job)

    def test_refused_while_inspection_running(self):
        InspectionSession.objects.create(started_by=self.worker)
        with self.assertRaisesMessage(CommandError, "가동 중인 검사가 있습니다"):
            call_command("load_test", stdout=StringIO())
        self.assertFalse(InspectionJob.objects.exists())

    def test_refused_without_camera(self):
        Device.objects.filter(pk=self.camera.pk).update(is_active=False)
        with self.assertRaisesMessage(CommandError, "사용 중인 검사 카메라가 없습니다"):
            call_command("load_test", stdout=StringIO())
        self.assertFalse(InspectionSession.objects.exists())

    def test_count_and_wait_ranges(self):
        for args in (
            ["--count", "0"],
            ["--count", "51"],
            ["--wait", "0"],
            ["--wait", "601"],
        ):
            with self.subTest(args=args), self.assertRaises(CommandError):
                call_command("load_test", *args, stdout=StringIO())
        self.assertFalse(InspectionSession.objects.exists())

    @override_settings(DEBUG=False)
    def test_needs_debug(self):
        with self.assertRaisesMessage(CommandError, "DEBUG=True"):
            call_command("load_test", stdout=StringIO())

    def test_warns_outside_worker_container(self):
        # PROMETHEUS_MULTIPROC_DIR가 없으면(Worker 컨테이너 밖) 접수 지표가 안 잡힌다고 알림
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PROMETHEUS_MULTIPROC_DIR", None)
            output, _ = self.run_command("--count", "1")
        self.assertIn("Worker 컨테이너 밖에서 실행 중", output)

    def test_counts_metrics(self):
        # Worker 지표: 접수 M01 · 완료 M02가 요청 수만큼 늘어남
        def value(name, **labels):
            return REGISTRY.get_sample_value(name, labels) or 0.0

        before = (
            value("kimchi_jobs_queued_total"),
            value("kimchi_jobs_finished_total", status="SUCCESS", reason="none"),
        )
        self.run_command("--count", "2")
        after = (
            value("kimchi_jobs_queued_total"),
            value("kimchi_jobs_finished_total", status="SUCCESS", reason="none"),
        )
        self.assertEqual((after[0] - before[0], after[1] - before[1]), (2, 2))
