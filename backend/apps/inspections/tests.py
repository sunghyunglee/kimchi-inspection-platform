import uuid

from apps.accounts.models import User, UserRole
from apps.ai_gateway.models import AIModel
from apps.devices.models import Device, DeviceRole, DeviceType
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    Decision,
    DecisionCorrection,
    DetectionResult,
    InferenceEvent,
    InspectionJob,
    InspectionSession,
    ManualReview,
    ReviewDecision,
    SessionStatus,
)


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


class InspectionTestData(TestCase):
    """요청 테스트와 결과 테스트가 같이 쓰는 준비 데이터 (테스트 메서드 없음)"""

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="pass1234!", full_name="작업자"
        )
        cls.device = Device.objects.create(
            device_code="CAM-01",
            device_name="컨베이어 상단 검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
        )
        cls.session = InspectionSession.objects.create(started_by=cls.worker)
        cls.scheduled_at = timezone.now().replace(second=0, microsecond=0)

    @classmethod
    def make_job(cls, **extra):
        fields = {
            "session": cls.session,
            "device": cls.device,
            "request_key": uuid.uuid4(),
            "scheduled_at": cls.scheduled_at,
        }
        fields.update(extra)
        return InspectionJob.objects.create(**fields)


class InspectionJobConstraintTest(InspectionTestData):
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


class InspectionResultTestData(InspectionTestData):
    """결과 1건(UNKNOWN)까지 만들어 둔 준비 데이터 (테스트 메서드 없음)"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.admin = User.objects.create_user(
            "admin1",
            password="pass1234!",
            full_name="관리자",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.ai_model = AIModel.objects.create(
            model_key="mock",
            model_name="YOLO 이물 검출",
            model_version="v0",
            weight_path="weights/mock.pt",
        )
        cls.job = cls.make_job()
        cls.event = cls.make_event(cls.job)

    @classmethod
    def make_event(cls, job, **extra):
        fields = {
            "job": job,
            "ai_model": cls.ai_model,
            "frame_ref": "frames/CAM-01/0001.jpg",
            "predicted_label": "foreign_object",
            "max_confidence": 0.45,
            "decision": Decision.UNKNOWN,
            "rule_version": "R1.0",
            "detect_count": 0,
            "captured_at": cls.scheduled_at,
        }
        fields.update(extra)
        return InferenceEvent.objects.create(**fields)


class InferenceEventConstraintTest(InspectionResultTestData):
    def test_second_event_for_same_job_rejected(self):
        # UK (job_id)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_event(self.job)

    def test_invalid_decision_rejected(self):
        # CK-10
        with self.assertRaises(IntegrityError), transaction.atomic():
            InferenceEvent.objects.filter(pk=self.event.pk).update(decision="MAYBE")

    def test_confidence_over_one_rejected(self):
        # CK-10
        with self.assertRaises(IntegrityError), transaction.atomic():
            InferenceEvent.objects.filter(pk=self.event.pk).update(max_confidence=1.3)

    def test_negative_detect_count_rejected(self):
        # CK-10
        with self.assertRaises(IntegrityError), transaction.atomic():
            InferenceEvent.objects.filter(pk=self.event.pk).update(detect_count=-1)

    def test_box_confidence_over_one_rejected(self):
        # CK-11
        with self.assertRaises(IntegrityError), transaction.atomic():
            DetectionResult.objects.create(
                inference_event=self.event,
                class_id=1,
                class_name="plastic_stone_metal",
                box_confidence=1.5,
                bbox=[10, 20, 30, 40],
            )

    def test_detections_deleted_with_event(self):
        # CASCADE
        for class_id, class_name in [(1, "plastic_stone_metal"), (2, "twig")]:
            DetectionResult.objects.create(
                inference_event=self.event,
                class_id=class_id,
                class_name=class_name,
                box_confidence=0.9,
                bbox=[10, 20, 30, 40],
            )
        self.event.delete()
        self.assertEqual(DetectionResult.objects.count(), 0)


class ManualReviewConstraintTest(InspectionResultTestData):
    def test_second_review_for_same_event_rejected(self):
        # UK (inference_event_id)
        ManualReview.objects.create(
            inference_event=self.event,
            reviewer=self.worker,
            review_decision=ReviewDecision.OK,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            ManualReview.objects.create(
                inference_event=self.event,
                reviewer=self.worker,
                review_decision=ReviewDecision.NG,
            )

    def test_unknown_review_decision_rejected(self):
        # CK-12
        with self.assertRaises(IntegrityError), transaction.atomic():
            ManualReview.objects.create(
                inference_event=self.event,
                reviewer=self.worker,
                review_decision=Decision.UNKNOWN,
            )


class DecisionCorrectionConstraintTest(InspectionResultTestData):
    def make_correction(self, **extra):
        fields = {
            "inference_event": self.event,
            "corrected_by": self.admin,
            "before_decision": ReviewDecision.OK,
            "after_decision": ReviewDecision.NG,
            "correction_reason": "사진 우측 하단 비닐 확인",
        }
        fields.update(extra)
        return DecisionCorrection.objects.create(**fields)

    def test_same_before_after_rejected(self):
        # CK-18
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_correction(after_decision=ReviewDecision.OK)

    def test_empty_reason_rejected(self):
        # CK-18
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_correction(correction_reason="")

    def test_correction_of_correction_allowed(self):
        self.make_correction()
        self.make_correction(
            before_decision=ReviewDecision.NG,
            after_decision=ReviewDecision.OK,
            correction_reason="재확인 결과 배추 잎 그림자",
        )
        self.assertEqual(self.event.corrections.count(), 2)

    def test_event_with_corrections_protected(self):
        # PROTECT
        self.make_correction()
        with self.assertRaises(ProtectedError):
            self.event.delete()


class PageShellTest(TestCase):
    """로그인 뒤 이동할 화면 껍데기 (역할 확인은 api.js loadCurrentUser가 함)."""

    def test_inspection_page(self):
        response = self.client.get(reverse("inspection-page"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inspections/inspection.html")
        self.assertContains(response, "loadCurrentUser()")

    def test_dashboard_page(self):
        response = self.client.get(reverse("dashboard-page"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inspections/dashboard.html")
        self.assertContains(response, 'loadCurrentUser("ADMIN")')
