from datetime import timedelta

from apps.devices.models import Device, DeviceRole, DeviceType
from apps.inspections.tests import InspectionResultTestData
from django.db import IntegrityError, transaction
from django.utils import timezone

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
