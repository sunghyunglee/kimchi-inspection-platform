import uuid

from apps.accounts.models import User
from apps.devices.models import Device, DeviceRole, DeviceType
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone

from .models import InspectionJob, InspectionSession, SessionStatus


class InspectionSessionConstraintTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="pass1234!", full_name="작업자"
        )

    def make_stopped_session(self):
        return InspectionSession.objects.create(
            started_by=self.worker,
            ended_by=self.worker,
            status=SessionStatus.STOPPED,
            ended_at=timezone.now(),
        )

    def test_two_running_sessions_rejected(self):
        # CK-06
        InspectionSession.objects.create(started_by=self.worker)
        with self.assertRaises(IntegrityError), transaction.atomic():
            InspectionSession.objects.create(started_by=self.worker)

    def test_stopped_sessions_with_one_running_allowed(self):
        self.make_stopped_session()
        self.make_stopped_session()
        InspectionSession.objects.create(started_by=self.worker)
        self.assertEqual(InspectionSession.objects.count(), 3)

    def test_stopped_without_end_rejected(self):
        # CK-05
        with self.assertRaises(IntegrityError), transaction.atomic():
            InspectionSession.objects.create(
                started_by=self.worker, status=SessionStatus.STOPPED
            )

    def test_running_with_ended_at_rejected(self):
        # CK-05
        with self.assertRaises(IntegrityError), transaction.atomic():
            InspectionSession.objects.create(
                started_by=self.worker, ended_at=timezone.now()
            )

    def test_zero_interval_rejected(self):
        # CK-05
        with self.assertRaises(IntegrityError), transaction.atomic():
            InspectionSession.objects.create(started_by=self.worker, interval_sec=0)


class InspectionJobConstraintTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        worker = User.objects.create_user(
            "worker1", password="pass1234!", full_name="작업자"
        )
        cls.device = Device.objects.create(
            device_code="CAM-01",
            device_name="컨베이어 상단 검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
        )
        cls.session = InspectionSession.objects.create(started_by=worker)
        cls.scheduled_at = timezone.now().replace(second=0, microsecond=0)

    def make_job(self, **extra):
        fields = {
            "session": self.session,
            "device": self.device,
            "request_key": uuid.uuid4(),
            "scheduled_at": self.scheduled_at,
        }
        fields.update(extra)
        return InspectionJob.objects.create(**fields)

    def test_same_session_scheduled_rejected(self):
        # CK-21
        self.make_job()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_job()

    def test_retry_count_over_three_rejected(self):
        # CK-07
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_job(retry_count=4)

    def test_invalid_status_rejected(self):
        # CK-07
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_job(status="DONE")

    def test_session_with_jobs_protected(self):
        self.make_job()
        with self.assertRaises(ProtectedError):
            self.session.delete()
