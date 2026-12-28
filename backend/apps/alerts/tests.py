import uuid
from datetime import datetime, timedelta
from io import StringIO
from unittest import mock

from apps.accounts.models import User, UserRole
from apps.devices.models import Device, DeviceRole, DeviceType
from apps.inspections.models import (
    InspectionJob,
    InspectionSession,
    JobStatus,
    SessionStatus,
)
from apps.inspections.services import gap_minutes
from apps.inspections.tests import InspectionResultTestData
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from . import services, tasks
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
        cls.admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="이관리",
            role=UserRole.ADMIN,
            is_staff=True,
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
        # 11:59 회차가 마지막 요청, 13:00 다시 흐르기 시작
        self.make_job(
            JobStatus.SUCCESS, created_at=self.at(11, 59, 5), minute=59, hour=11
        )
        self.set_inspection(last_seen_at=self.at(11, 59, 5))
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

    def test_gap_counts_from_next_round(self, broadcast):
        # 12:30 회차 사진을 12:30:40에 처리(수신)하고 카메라가 멈춤
        # 공백 기준 = 12:30 + 1분 = 12:31 (수신 시각 12:30:40 + 1분이 아님) → 12:36에 경보
        self.make_job(
            JobStatus.SUCCESS, created_at=self.at(12, 30, 40), minute=30, hour=12
        )
        self.set_inspection(last_seen_at=self.at(12, 30, 40))
        self.set_monitor(
            last_motion_at=self.at(12, 35, 50), motion_started_at=self.at(12, 0)
        )
        result = services.check_alerts(now=self.at(12, 36))
        alert = result.opened[0]
        self.assertEqual(alert.alert_type, AlertType.INSPECTION_GAP)
        self.assertEqual(alert.gap_started_at, self.at(12, 31))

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

    def resolve_gap_manually(self, at):
        # 13:05 검사 공백 경보 → 관리자가 흐르는 중에 수동 해소 (BR-21: 공백 끝 = 감시 카메라 마지막 움직임)
        services.check_alerts(now=self.at(13, 5))
        alert = Alert.objects.get(alert_type=AlertType.INSPECTION_GAP)
        self.set_monitor(last_motion_at=at - timedelta(seconds=10))
        return services.resolve_alert(self.admin, alert, "커넥터 확인", now=at)

    def test_no_gap_right_after_manual_resolve(self, broadcast):
        # 13:10 수동 해소 (공백 끝 13:09:50), 사진은 여전히 없음 → 다음 점검에서 같은 공백으로 다시 열지 않음
        first = self.resolve_gap_manually(self.at(13, 10))
        self.assertEqual(first.gap_ended_at, self.at(13, 9, 50))
        self.set_monitor(last_motion_at=self.at(13, 10, 50))
        result = services.check_alerts(now=self.at(13, 11))
        self.assertEqual(result.opened, [])
        self.set_monitor(last_motion_at=self.at(13, 14, 40))
        result = services.check_alerts(now=self.at(13, 14, 49))
        self.assertEqual(result.opened, [])

    def test_gap_reopens_five_minutes_after_resolved_end(self, broadcast):
        # 앞 공백 끝 13:09:50부터 5분 → 13:14:50에 새 경보, 공백 시작 = 앞 공백 끝
        self.resolve_gap_manually(self.at(13, 10))
        self.set_monitor(last_motion_at=self.at(13, 14, 40))
        result = services.check_alerts(now=self.at(13, 14, 50))
        alert = result.opened[0]
        self.assertEqual(alert.alert_type, AlertType.INSPECTION_GAP)
        self.assertEqual(alert.gap_started_at, self.at(13, 9, 50))
        self.assertEqual(Alert.objects.filter(status=AlertStatus.OPEN).count(), 1)

    def test_gap_minutes_do_not_overlap_after_manual_resolve(self, broadcast):
        # 13:00 ~ 13:09:50 (10분) + 13:09:50 ~ 13:20 진행 중 (11분) = 21분
        # 같은 시작으로 다시 열렸다면 10분 + 20분 = 30분
        self.resolve_gap_manually(self.at(13, 10))
        self.set_monitor(last_motion_at=self.at(13, 14, 40))
        services.check_alerts(now=self.at(13, 14, 50))
        day = timezone.localdate(self.at(13, 0))
        self.assertEqual(gap_minutes(day, self.at(13, 20)), 21)

    def test_new_flow_counts_from_flow_start_after_resolved_gap(self, broadcast):
        # 수동 해소 뒤 라인이 멈췄다가 13:30에 다시 흐르면 공백 기준은 흐름 시작 13:30 (앞 공백 끝보다 늦음)
        self.resolve_gap_manually(self.at(13, 10))
        self.set_monitor(
            last_motion_at=self.at(13, 34, 50), motion_started_at=self.at(13, 30)
        )
        self.assertEqual(services.check_alerts(now=self.at(13, 34, 59)).opened, [])
        alert = services.check_alerts(now=self.at(13, 35)).opened[0]
        self.assertEqual(alert.gap_started_at, self.at(13, 30))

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

    def test_monitor_check_follows_long_interval(self, broadcast):
        # 마지막 사진 수신 70초 전: 검사 간격 60초면 사진이 끊긴 것으로 보고 건너뜀,
        # 90초면 다음 사진 전이라 "들어오는 중"으로 보고 점검 (기준 = max(60초, 간격 + 접수 주기 5초))
        self.set_inspection(last_seen_at=self.at(13, 3, 50))
        self.set_monitor(last_motion_at=self.at(12, 59), motion_started_at=None)
        self.assertEqual(services.check_alerts(now=self.at(13, 5)).opened, [])
        InspectionSession.objects.filter(pk=self.session.pk).update(interval_sec=90)
        result = services.check_alerts(now=self.at(13, 5))
        self.assertEqual(
            [alert.alert_type for alert in result.opened], [AlertType.MONITOR_CHECK]
        )

    def test_alert_opened_logged(self, broadcast):
        with self.assertLogs("apps.alerts", "INFO") as logs:
            alert = services.check_alerts(now=self.at(13, 5)).opened[0]
        [record] = logs.records
        self.assertEqual((record.event, record.levelname), ("alert.opened", "WARNING"))
        self.assertEqual(
            (
                record.fields["alert_id"],
                record.fields["alert_type"],
                record.fields["device_code"],
                record.fields["gap_started_at"],
            ),
            (alert.id, AlertType.INSPECTION_GAP, "CAM-01", self.at(13, 0)),
        )

    def test_missing_camera_warns(self, broadcast):
        # 가동 중인데 카메라 지정이 빠짐: 검사 접수는 조용히 건너뛰고, 경보 점검이 1분에 1번 경고
        Device.objects.filter(pk=self.inspection.pk).update(is_active=False)
        with self.assertLogs("apps.alerts", "WARNING") as logs:
            services.check_alerts(now=self.at(13, 5))
        [record] = logs.records
        self.assertEqual(record.event, "alert_check.skipped")
        self.assertEqual(
            record.fields["error"],
            "사용 중인 검사 카메라 또는 감시 카메라가 없습니다 (FR-03 설정 누락)",
        )

    def test_beat_task_runs_check(self, broadcast):
        # Beat 작업 1번 = check_alerts 1번 (테스트에서는 작업이 그 자리에서 실행)
        job = self.make_job(
            JobStatus.PENDING, created_at=timezone.now() - timedelta(minutes=3)
        )
        tasks.check_alerts_task.apply()
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.FAILED)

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

    def test_stale_running_counts_from_start(self, broadcast):
        # RUNNING은 실행 시작부터 셈: 큐에서 3분 기다리다 막 시작한 요청은 그대로, 시작하고 3분 지난 요청만 닫음
        now = timezone.now()
        waited = self.make_job(
            JobStatus.RUNNING, created_at=now - timedelta(minutes=3), started_at=now
        )
        stuck = self.make_job(
            JobStatus.RUNNING,
            created_at=now - timedelta(minutes=4),
            started_at=now - timedelta(minutes=3),
            minute=1,
        )
        with self.captureOnCommitCallbacks(execute=True):
            result = services.check_alerts()
        self.assertEqual(result.stale_jobs, [stuck])
        waited.refresh_from_db()
        stuck.refresh_from_db()
        self.assertEqual(waited.status, JobStatus.RUNNING)
        self.assertEqual(stuck.status, JobStatus.FAILED)
        self.assertEqual(stuck.error_message, "stale job (worker lost)")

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

    def make_job(self, status, created_at, minute=0, hour=12, started_at=None):
        if started_at is None and status != JobStatus.PENDING:
            started_at = created_at
        job = InspectionJob.objects.create(
            session=self.session,
            device=self.inspection,
            request_key=uuid.uuid4(),
            scheduled_at=self.at(hour, minute),
            frame_ref=f"frames/2026/12/10/{hour:02d}{minute:02d}00.jpg",
            captured_at=self.at(hour, minute),
            status=status,
            started_at=started_at,
        )
        # created_at은 auto_now_add라 만든 뒤 바꿈
        InspectionJob.objects.filter(pk=job.pk).update(created_at=created_at)
        job.refresh_from_db()
        return job


@mock.patch("apps.inspections.services.broadcast")
class WatchMonitorTest(TestCase):
    """
    PL-08 감시 카메라 판단 4~7단계 (TC-15 끊김, TC-16 점검 자동 해소)
    마지막 영상 13:04:29 → 13:05:00에 판단하면 31초 없음
    """

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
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
        self.set_monitor(
            last_seen_at=self.at(13, 4, 29), last_motion_at=self.at(13, 4, 20)
        )

    def at(self, hour, minute, second=0):
        return timezone.make_aware(datetime(2026, 12, 10, hour, minute, second))

    def set_monitor(self, **fields):
        Device.objects.filter(pk=self.monitor.pk).update(**fields)

    def watch(self, hour, minute, second=0):
        return services.watch_monitor_camera(now=self.at(hour, minute, second))

    def make_alert(self, alert_type, **fields):
        return Alert.objects.create(
            device=self.monitor, alert_type=alert_type, message="감시 카메라", **fields
        )

    def test_offline_after_30_seconds(self, broadcast):
        # 30초까지는 아님, 넘으면 끊김 경보 1건. 계속 끊겨도 OPEN 1건만 (CK-20)
        self.assertEqual(self.watch(13, 4, 59).opened, [])
        alert = self.watch(13, 5).opened[0]
        self.assertEqual(alert.alert_type, AlertType.MONITOR_OFFLINE)
        self.assertEqual(alert.device, self.monitor)
        self.assertEqual(alert.message, "감시 카메라 끊김: 영상 30초 넘게 없음")
        self.assertEqual(self.watch(13, 5, 10).opened, [])
        self.assertEqual(Alert.objects.count(), 1)

    def test_offline_closes_open_check(self, broadcast):
        # TC-15: 점검 경보가 열려 있으면 끊김 경보를 열면서 같은 트랜잭션에서 닫음
        check = self.make_alert(AlertType.MONITOR_CHECK)
        with self.captureOnCommitCallbacks(execute=True):
            result = self.watch(13, 5)
        check.refresh_from_db()
        self.assertEqual(result.resolved, [check])
        self.assertEqual(check.status, AlertStatus.RESOLVED)
        self.assertEqual(check.resolve_note, "끊김 경보로 전환")
        self.assertIsNone(check.resolved_by)
        self.assertEqual(check.resolved_at, self.at(13, 5))
        self.assertEqual(
            [call.args[0] for call in broadcast.call_args_list],
            ["alert.opened", "alert.resolved"],
        )

    def test_last_offline_resolved_is_latest(self, broadcast):
        # 끊김 · 점검 경보의 다시 세는 기준 = 해소된 끊김 경보 중 가장 늦은 해소 시각 (열린 경보는 안 봄)
        self.assertIsNone(services.last_offline_resolved_at(self.monitor))
        for minute in (4, 1):
            alert = self.make_alert(AlertType.MONITOR_OFFLINE)
            Alert.objects.filter(id=alert.id).update(
                status=AlertStatus.RESOLVED, resolved_at=self.at(13, minute)
            )
        self.make_alert(AlertType.MONITOR_OFFLINE)
        self.assertEqual(
            services.last_offline_resolved_at(self.monitor), self.at(13, 4)
        )

    def test_offline_resolved_when_seen_again(self, broadcast):
        # TC-15: 영상이 다시 들어오면 끊김 경보 자동 해소 (해소자 없음, 사유만)
        offline = self.make_alert(AlertType.MONITOR_OFFLINE)
        self.assertEqual(self.watch(13, 5).resolved, [])
        self.set_monitor(last_seen_at=self.at(13, 5, 10))
        with self.assertLogs("apps.alerts", "INFO") as logs:
            result = self.watch(13, 5, 20)
        offline.refresh_from_db()
        self.assertEqual(result.resolved, [offline])
        self.assertEqual(offline.status, AlertStatus.RESOLVED)
        self.assertEqual(offline.resolve_note, "영상 다시 수신")
        self.assertIsNone(offline.resolved_by)
        [record] = logs.records
        self.assertEqual((record.event, record.levelname), ("alert.resolved", "INFO"))
        self.assertEqual(
            (record.fields["alert_type"], record.fields["resolve_note"]),
            (AlertType.MONITOR_OFFLINE, "영상 다시 수신"),
        )

    def test_check_resolved_when_moving_again(self, broadcast):
        # TC-16: 영상만 들어와서는 안 닫히고, 움직임이 다시 잡히면 자동 해소
        check = self.make_alert(AlertType.MONITOR_CHECK)
        self.set_monitor(
            last_seen_at=self.at(13, 4, 50), last_motion_at=self.at(12, 58)
        )
        self.assertEqual(self.watch(13, 5).resolved, [])
        self.set_monitor(last_motion_at=self.at(13, 4, 55))
        result = self.watch(13, 5, 10)
        check.refresh_from_db()
        self.assertEqual(result.resolved, [check])
        self.assertEqual(check.resolve_note, "움직임 다시 감지")

    def test_stopped_session_no_offline_but_resolves(self, broadcast):
        # BR-18: 가동 중이 아니면 끊김 경보를 열지 않음. 자동 해소는 세션과 상관없이
        InspectionSession.objects.filter(pk=self.session.pk).update(
            status=SessionStatus.STOPPED, ended_at=self.at(12, 0), ended_by=self.worker
        )
        self.assertEqual(self.watch(13, 5).opened, [])
        offline = self.make_alert(AlertType.MONITOR_OFFLINE)
        self.set_monitor(last_seen_at=self.at(13, 5))
        self.assertEqual(self.watch(13, 5, 10).resolved, [offline])

    def test_offline_counts_from_manual_resolve(self, broadcast):
        # 관리자가 끊김 경보를 닫은 뒤에도 영상이 없으면 해소 시각부터 30초 뒤 다시 경보
        self.set_monitor(last_seen_at=self.at(13, 0))
        self.make_alert(
            AlertType.MONITOR_OFFLINE,
            status=AlertStatus.RESOLVED,
            resolved_by=self.worker,
            resolve_note="카메라 교체 중",
            resolved_at=self.at(13, 4, 40),
        )
        self.assertEqual(self.watch(13, 5).opened, [])
        self.assertEqual(len(self.watch(13, 5, 11).opened), 1)

    def test_no_record_no_offline(self, broadcast):
        # 영상을 받은 적 없는 감시 카메라는 판단하지 않음 (감시 카메라 점검과 같은 규칙)
        self.set_monitor(last_seen_at=None)
        self.assertEqual(self.watch(13, 5).opened, [])

    def test_no_monitor_quiet(self, broadcast):
        # 카메라 지정 누락 경고는 경보 점검이 1분에 1번 (10초마다 남기지 않음)
        Device.objects.filter(pk=self.monitor.pk).update(is_active=False)
        with self.assertNoLogs("apps.alerts"):
            result = self.watch(13, 5)
        self.assertEqual((result.opened, result.resolved), ([], []))

    def test_beat_task_watches_monitor(self, broadcast):
        # Beat 작업 1번 = watch_monitor_camera 1번
        self.set_monitor(last_seen_at=timezone.now() - timedelta(minutes=1))
        tasks.watch_monitor_camera_task.apply()
        self.assertTrue(
            Alert.objects.filter(
                alert_type=AlertType.MONITOR_OFFLINE, status=AlertStatus.OPEN
            ).exists()
        )


class AlertResolveAPITest(InspectionResultTestData):
    """
    U-04 경보 수동 해소 (SCR-05, 관리자)
    """

    client_class = APIClient

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.monitor = Device.objects.create(
            device_code="MON-01",
            device_name="감시 카메라",
            device_role=DeviceRole.MONITOR,
            device_type=DeviceType.MOCK,
            is_active=True,
        )

    def setUp(self):
        self.client.force_authenticate(self.admin)
        self.now = timezone.now()

    def url(self, alert):
        return reverse("alert-resolve", args=[alert.id])

    def make_gap_alert(self, minutes_ago=120):
        return Alert.objects.create(
            device=self.device,
            alert_type=AlertType.INSPECTION_GAP,
            message="검사 공백: 검사 카메라를 확인하세요",
            gap_started_at=self.now - timedelta(minutes=minutes_ago),
        )

    def set_last_motion(self, value):
        Device.objects.filter(id=self.monitor.id).update(last_motion_at=value)

    def test_gap_ends_at_last_motion(self):
        # TC-17: 13:00 공백 시작, 13:20 라인 정지, 15:00 수동 해소 → 공백 끝 13:20
        alert = self.make_gap_alert(minutes_ago=120)
        last_motion = self.now - timedelta(minutes=100)
        self.set_last_motion(last_motion)
        response = self.client.post(
            self.url(alert), {"resolve_note": "라인 정지 확인"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], AlertStatus.RESOLVED)
        self.assertEqual(response.data["resolved_by_name"], "관리자")
        alert.refresh_from_db()
        self.assertEqual(alert.resolved_by, self.admin)
        self.assertEqual(alert.resolve_note, "라인 정지 확인")
        self.assertEqual(alert.gap_ended_at, last_motion)
        self.assertGreaterEqual(alert.resolved_at, self.now)

    def test_gap_end_not_before_gap_start(self):
        alert = self.make_gap_alert(minutes_ago=30)
        self.set_last_motion(self.now - timedelta(minutes=40))
        self.client.post(self.url(alert), {"resolve_note": "확인"}, format="json")
        alert.refresh_from_db()
        self.assertEqual(alert.gap_ended_at, alert.gap_started_at)

    def test_gap_without_motion_ends_at_resolved_at(self):
        alert = self.make_gap_alert()
        self.set_last_motion(None)
        self.client.post(self.url(alert), {"resolve_note": "확인"}, format="json")
        alert.refresh_from_db()
        self.assertEqual(alert.gap_ended_at, alert.resolved_at)

    def test_monitor_check_resolved(self):
        alert = Alert.objects.create(
            device=self.monitor,
            alert_type=AlertType.MONITOR_CHECK,
            message="감시 카메라 점검: 움직임 5분 없음",
        )
        response = self.client.post(
            self.url(alert), {"resolve_note": "렌즈 닦음"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        alert.refresh_from_db()
        self.assertEqual(alert.status, AlertStatus.RESOLVED)
        self.assertIsNone(alert.gap_ended_at)

    def test_blank_note_rejected(self):
        # CK-19: 사유 없는 수동 해소
        alert = self.make_gap_alert()
        for data in ({}, {"resolve_note": "   "}):
            response = self.client.post(self.url(alert), data, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(response.data["resolve_note"], ["해소 사유를 입력하세요."])
        alert.refresh_from_db()
        self.assertEqual(alert.status, AlertStatus.OPEN)

    def test_unknown_alert_rejected(self):
        # TC-18: UNKNOWN 경보는 재검수로만 해소
        alert = Alert.objects.create(
            device=self.device,
            inference_event=self.event,
            alert_type=AlertType.UNKNOWN,
            message="판정불가: 육안 재검수 필요",
        )
        response = self.client.post(
            self.url(alert), {"resolve_note": "확인"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["detail"], "판정불가 경보는 재검수로만 해소할 수 있습니다."
        )
        alert.refresh_from_db()
        self.assertEqual(alert.status, AlertStatus.OPEN)

    def test_already_resolved_returns_same(self):
        # 멱등: 두 번째 요청은 바꾸지 않고 200
        alert = self.make_gap_alert()
        self.client.post(self.url(alert), {"resolve_note": "처음"}, format="json")
        alert.refresh_from_db()
        response = self.client.post(
            self.url(alert), {"resolve_note": "두 번째"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["resolve_note"], "처음")
        resolved_at = alert.resolved_at
        alert.refresh_from_db()
        self.assertEqual(alert.resolved_at, resolved_at)

    def test_manual_resolve_logged(self):
        # 수동 해소 1건 = alert.resolved 1줄: 해소자 번호만, 사유 글은 남기지 않음. 두 번째(멱등)는 줄 없음
        alert = self.make_gap_alert()
        with self.assertLogs("apps.alerts", "INFO") as logs:
            self.client.post(
                self.url(alert), {"resolve_note": "커넥터 재체결"}, format="json"
            )
        [record] = logs.records
        alert.refresh_from_db()
        self.assertEqual((record.event, record.levelname), ("alert.resolved", "INFO"))
        self.assertEqual(
            (record.fields["alert_id"], record.fields["alert_type"]),
            (alert.id, AlertType.INSPECTION_GAP),
        )
        self.assertEqual(record.fields["device_code"], self.device.device_code)
        self.assertEqual(record.fields["resolved_by_id"], self.admin.id)
        self.assertEqual(record.fields["gap_ended_at"], alert.gap_ended_at)
        self.assertNotIn("resolve_note", record.fields)
        with self.assertNoLogs("apps.alerts", "INFO"):
            self.client.post(self.url(alert), {"resolve_note": "다시"}, format="json")

    def test_worker_forbidden_and_anonymous_unauthorized(self):
        alert = self.make_gap_alert()
        self.client.force_authenticate(self.worker)
        response = self.client.post(
            self.url(alert), {"resolve_note": "확인"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(None)
        response = self.client.post(
            self.url(alert), {"resolve_note": "확인"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        alert.refresh_from_db()
        self.assertEqual(alert.status, AlertStatus.OPEN)
