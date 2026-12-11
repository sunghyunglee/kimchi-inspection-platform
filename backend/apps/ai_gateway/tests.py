import shutil
import tempfile
import uuid
from pathlib import Path
from unittest import mock

import requests
from apps.accounts.models import User
from apps.devices.models import Device, DeviceRole, DeviceType
from apps.inspections.models import InspectionJob, InspectionSession
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from .models import AIModel, RawInferenceLog
from .services import call_predict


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
            frame_ref="frames/CAM-01/0001.jpg",
            captured_at=timezone.now(),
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


@override_settings(AI_USE_MOCK=False, AI_SERVER_URL="http://ai-server:8001")
class CallPredictTest(SimpleTestCase):
    """
    FastAPI POST /predict/image 1회 호출 (12 문서 10.1)
    """

    def setUp(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        self.frame_path = folder / "101500.jpg"
        self.frame_path.write_bytes(b"jpg")
        self.fields = {
            "request_key": "3f2a9c1e-7b1d-5c55-9a0e-2d4b6f8a1c33",
            "device_code": "CAM-01",
            "frame_ref": "frames/2026/12/10/101500.jpg",
            "captured_at": "2026-12-10T01:15:00Z",
        }

    def response(self, status_code, body):
        res = mock.Mock(status_code=status_code)
        res.json.return_value = body
        return res

    @override_settings(AI_USE_MOCK=True)
    @mock.patch("apps.ai_gateway.services.requests.post")
    def test_mock_returns_fixed_response(self, post):
        result = call_predict(self.frame_path, self.fields)
        post.assert_not_called()
        self.assertEqual(result.http_status, 200)
        self.assertEqual(result.response_payload["model_key"], "mock")
        self.assertEqual(result.response_payload["detections"], [])
        self.assertEqual(result.response_payload["frame_quality"], "ok")

    @mock.patch("apps.ai_gateway.services.requests.post")
    def test_success_sends_file_and_fields(self, post):
        body = {"model_key": "yolo-kimchi-v1.0", "detections": []}
        post.return_value = self.response(200, body)
        result = call_predict(self.frame_path, self.fields)
        self.assertEqual(result.http_status, 200)
        self.assertEqual(result.response_payload, body)
        self.assertEqual(result.error, "")
        args, kwargs = post.call_args
        self.assertEqual(args[0], "http://ai-server:8001/predict/image")
        self.assertEqual(kwargs["data"], self.fields)
        self.assertEqual(kwargs["timeout"], 5)
        self.assertIn("file", kwargs["files"])

    @mock.patch("apps.ai_gateway.services.requests.post")
    def test_timeout_has_no_response(self, post):
        post.side_effect = requests.Timeout
        result = call_predict(self.frame_path, self.fields)
        self.assertIsNone(result.http_status)
        self.assertIsNone(result.response_payload)
        self.assertEqual(result.error, "timeout")

    @mock.patch("apps.ai_gateway.services.requests.post")
    def test_connection_error_has_no_response(self, post):
        post.side_effect = requests.ConnectionError
        result = call_predict(self.frame_path, self.fields)
        self.assertIsNone(result.http_status)
        self.assertEqual(result.error, "connection error")

    @mock.patch("apps.ai_gateway.services.requests.post")
    def test_server_error_kept_as_is(self, post):
        body = {"error": "inference_error", "detail": "추론 오류"}
        post.return_value = self.response(500, body)
        result = call_predict(self.frame_path, self.fields)
        self.assertEqual(result.http_status, 500)
        self.assertEqual(result.response_payload, body)
        self.assertEqual(result.error, "HTTP 500")

    @mock.patch("apps.ai_gateway.services.requests.post")
    def test_non_json_body_kept_as_text(self, post):
        res = mock.Mock(status_code=502, text="Bad Gateway")
        res.json.side_effect = ValueError
        post.return_value = res
        result = call_predict(self.frame_path, self.fields)
        self.assertEqual(result.http_status, 502)
        self.assertEqual(result.response_payload, "Bad Gateway")
