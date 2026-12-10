import uuid
from datetime import datetime, timedelta
from io import StringIO
from unittest import mock

from apps.accounts.models import User
from apps.devices.models import Device, DeviceRole, DeviceType
from apps.inspections.models import (
    InspectionJob,
    InspectionSession,
    JobStatus,
    SessionStatus,
)
from apps.inspections.tests import InspectionResultTestData
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from . import services
from .models import Alert, AlertStatus, AlertType


class AlertConstraintTest(InspectionResultTestData):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.monitor = Device.objects.create(
            device_code="CAM-02",
            device_name="라인 감시 카메라",
            device_role=DeviceRole.MONITOR,
            device_type=DeviceType.MOCK,
        )

    def make_alert(self, **extra):
        fields = {
            "device": self.monitor,
            "alert_type": AlertType.MONITOR_CHECK,
            "message": "감시 카메라 점검 필요",
        }
        fields.update(extra)
        return Alert.objects.create(**fields)

    def make_gap_alert(self, **extra):
        fields = {
            "device": self.device,
            "alert_type": AlertType.INSPECTION_GAP,
            "message": "검사 사진이 오지 않음",
            "gap_started_at": self.scheduled_at,
        }
        fields.update(extra)
        return self.make_alert(**fields)

    def test_auto_resolved_gap_allowed(self):
        alert = self.make_gap_alert(
            status=AlertStatus.RESOLVED,
            gap_ended_at=self.scheduled_at + timedelta(minutes=15),
            resolved_at=timezone.now(),
        )
        self.assertIsNone(alert.resolved_by)
        self.assertEqual(alert.resolve_note, "")

    def test_resolved_without_resolved_at_rejected(self):
        # CK-13
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_alert(status=AlertStatus.RESOLVED)

    def test_unknown_without_event_rejected(self):
        # CK-14
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_alert(device=self.device, alert_type=AlertType.UNKNOWN)

    def test_monitor_alert_with_event_rejected(self):
        # CK-14
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_alert(inference_event=self.event)

    def test_gap_without_started_at_rejected(self):
        # CK-14
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_gap_alert(gap_started_at=None)

    def test_gap_ended_before_started_rejected(self):
        # CK-14
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_gap_alert(
                status=AlertStatus.RESOLVED,
                gap_ended_at=self.scheduled_at - timedelta(minutes=1),
                resolved_at=timezone.now(),
            )

    def test_manual_resolve_without_note_rejected(self):
        # CK-19
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_alert(
                status=AlertStatus.RESOLVED,
                resolved_at=timezone.now(),
                resolved_by=self.admin,
            )

    def test_manual_resolve_unknown_rejected(self):
        # CK-19
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_alert(
                device=self.device,
                alert_type=AlertType.UNKNOWN,
                inference_event=self.event,
                status=AlertStatus.RESOLVED,
                resolved_at=timezone.now(),
                resolved_by=self.admin,
                resolve_note="직접 확인",
            )

    def test_two_open_same_device_type_rejected(self):
        # CK-20
        self.make_alert()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_alert()

    def test_two_open_unknown_for_different_events_allowed(self):
        # CK-20 예외
        second_job = self.make_job(
            scheduled_at=self.scheduled_at + timedelta(minutes=1)
        )
        second_event = self.make_event(second_job)
        for event in [self.event, second_event]:
            self.make_alert(
                device=self.device,
                alert_type=AlertType.UNKNOWN,
                inference_event=event,
                message="판정불가 재검수 필요",
            )
        self.assertEqual(
            Alert.objects.filter(
                alert_type=AlertType.UNKNOWN, status=AlertStatus.OPEN
            ).count(),
            2,
        )


@mock.patch("apps.inspections.services.broadcast")
class CheckAlertsTest(TestCase):
    """
    PL-05 경보 점검 · 멈춘 요청 정리 (13:00 재가동, 13:05 검사 공백 예)
    """

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.inspection = Device.objects.create(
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
        self.session = InspectionSession.objects.create(
            started_by=self.worker, started_at=self.at(8, 0)
        )
        # 11:59 마지막 사진, 13:00 다시 흐르기 시작
        self.set_inspection(last_seen_at=self.at(11, 59))
        self.set_monitor(
            last_motion_at=self.at(13, 4, 30), motion_started_at=self.at(13, 0)
        )

    def at(self, hour, minute, second=0):
        return timezone.make_aware(datetime(2026, 12, 10, hour, minute, second))

    def set_inspection(self, **fields):
        Device.objects.filter(pk=self.inspection.pk).update(**fields)

    def set_monitor(self, **fields):
        Device.objects.filter(pk=self.monitor.pk).update(**fields)

    def test_gap_alert_after_five_minutes(self, broadcast):
        # 13:05: max(13:00, 11:59 + 1분, 08:00) = 13:00에서 5분
        with self.captureOnCommitCallbacks(execute=True):
            result = services.check_alerts(now=self.at(13, 5))
        alert = result.opened[0]
        self.assertEqual(alert.alert_type, AlertType.INSPECTION_GAP)
        self.assertEqual(alert.device, self.inspection)
        self.assertEqual(alert.gap_started_at, self.at(13, 0))
        self.assertEqual(alert.message, "검사 공백: 검사 카메라를 확인하세요")
        self.assertEqual(broadcast.call_args.args[0], "alert.opened")

    def test_no_gap_before_five_minutes(self, broadcast):
        result = services.check_alerts(now=self.at(13, 4, 59))
        self.assertEqual(result.opened, [])

    def test_no_gap_while_line_stopped(self, broadcast):
        # 점심: 감시 카메라 움직임 없음 = 라인 정지, 경보 없음
        self.set_monitor(last_motion_at=self.at(12, 0), motion_started_at=None)
        result = services.check_alerts(now=self.at(12, 30))
        self.assertEqual(result.opened, [])
        self.assertFalse(Alert.objects.exists())

    def test_no_second_gap_alert(self, broadcast):
        services.check_alerts(now=self.at(13, 5))
        result = services.check_alerts(now=self.at(13, 6))
        self.assertEqual(result.opened, [])
        self.assertEqual(Alert.objects.count(), 1)

    def test_no_session_no_alert_but_stale_job_cleaned(self, broadcast):
        # BR-18: 세션이 닫혀 있으면 경보 없음, 멈춘 요청 정리는 함
        job = self.make_job(JobStatus.RUNNING, created_at=self.at(12, 50))
        self.session.status = SessionStatus.STOPPED
        self.session.ended_by = self.worker
        self.session.ended_at = self.at(13, 0)
        self.session.save()
        result = services.check_alerts(now=self.at(13, 5))
        self.assertEqual(result.skip_reason, "가동 중인 검사가 없습니다.")
        self.assertFalse(Alert.objects.exists())
        self.assertEqual(result.stale_jobs, [job])

    def test_monitor_check_alert(self, broadcast):
        # 검사 사진은 들어오는데 감시 카메라 움직임이 12:59 이후 없음
        self.set_inspection(last_seen_at=self.at(13, 4, 40))
        self.set_monitor(last_motion_at=self.at(12, 59), motion_started_at=None)
        result = services.check_alerts(now=self.at(13, 5))
        alert = result.opened[0]
        self.assertEqual(alert.alert_type, AlertType.MONITOR_CHECK)
        self.assertEqual(alert.device, self.monitor)
        self.assertEqual(alert.message, "감시 카메라 점검: 움직임 5분 없음")

    def test_monitor_check_counts_from_offline_resolved(self, broadcast):
        self.set_inspection(last_seen_at=self.at(13, 4, 40))
        self.set_monitor(last_motion_at=self.at(12, 50), motion_started_at=None)
        Alert.objects.create(
            device=self.monitor,
            alert_type=AlertType.MONITOR_OFFLINE,
            message="감시 카메라 끊김",
            status=AlertStatus.RESOLVED,
            resolved_at=self.at(13, 2),
        )
        result = services.check_alerts(now=self.at(13, 5))
        self.assertEqual(result.opened, [])

    def test_stale_jobs_failed(self, broadcast):
        old = self.make_job(
            JobStatus.PENDING, created_at=timezone.now() - timedelta(minutes=3)
        )
        fresh = self.make_job(JobStatus.RUNNING, created_at=timezone.now(), minute=1)
        with self.captureOnCommitCallbacks(execute=True):
            result = services.check_alerts()
        self.assertEqual(result.stale_jobs, [old])
        old.refresh_from_db()
        fresh.refresh_from_db()
        self.assertEqual(old.status, JobStatus.FAILED)
        self.assertEqual(old.error_message, "stale job (worker lost)")
        self.assertIsNotNone(old.finished_at)
        self.assertEqual(fresh.status, JobStatus.RUNNING)
        self.assertEqual(broadcast.call_args.args[0], "job.failed")

    def test_command_output(self, broadcast):
        self.make_job(
            JobStatus.PENDING, created_at=timezone.now() - timedelta(minutes=3)
        )
        Device.objects.filter(pk=self.monitor.pk).update(is_active=False)
        out = StringIO()
        call_command("check_alerts_once", stdout=out)
        self.assertIn(
            "경보 점검 건너뜀: 사용 중인 검사 카메라 또는 감시 카메라가 없습니다.",
            out.getvalue(),
        )
        self.assertIn("실패 처리: stale job (worker lost)", out.getvalue())

    def make_job(self, status, created_at, minute=0):
        job = InspectionJob.objects.create(
            session=self.session,
            device=self.inspection,
            request_key=uuid.uuid4(),
            scheduled_at=self.at(12, minute),
            status=status,
        )
        # created_at은 auto_now_add라 만든 뒤 바꿈
        InspectionJob.objects.filter(pk=job.pk).update(created_at=created_at)
        job.refresh_from_db()
        return job
