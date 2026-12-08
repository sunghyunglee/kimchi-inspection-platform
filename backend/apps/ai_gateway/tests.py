import uuid

from apps.accounts.models import User
from apps.devices.models import Device, DeviceRole, DeviceType
from apps.inspections.models import InspectionJob, InspectionSession
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from .models import AIModel, RawInferenceLog


class AIModelConstraintTest(TestCase):
    def test_two_active_models_rejected(self):
        # CK-04
        AIModel.objects.create(
            model_key="model-a",
            model_name="YOLO 이물 검출",
            model_version="v1.0",
            weight_path="weights/a.pt",
            is_active=True,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            AIModel.objects.create(
                model_key="model-b",
                model_name="YOLO 이물 검출",
                model_version="v1.1",
                weight_path="weights/b.pt",
                is_active=True,
            )


class RawInferenceLogConstraintTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        worker = User.objects.create_user(
            "worker1", password="pass1234!", full_name="작업자"
        )
        device = Device.objects.create(
            device_code="CAM-01",
            device_name="컨베이어 상단 검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
        )
        session = InspectionSession.objects.create(started_by=worker)
        cls.job = InspectionJob.objects.create(
            session=session,
            device=device,
            request_key=uuid.uuid4(),
            scheduled_at=timezone.now(),
        )

    def make_log(self, **extra):
        now = timezone.now()
        fields = {
            "job": self.job,
            "attempt_no": 1,
            "request_payload": {"request_key": str(self.job.request_key)},
            "requested_at": now,
            "received_at": now,
        }
        fields.update(extra)
        return RawInferenceLog.objects.create(**fields)

    def test_same_job_attempt_rejected(self):
        # CK-08
        self.make_log()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_log()

    def test_attempt_over_four_rejected(self):
        # CK-09
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_log(attempt_no=5)

    def test_http_status_over_599_rejected(self):
        # CK-09
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_log(http_status=600)

    def test_timeout_log_without_response_allowed(self):
        log = self.make_log()
        log.refresh_from_db()
        self.assertIsNone(log.http_status)
        self.assertIsNone(log.response_payload)
