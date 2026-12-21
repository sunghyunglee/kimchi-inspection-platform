import json
import shutil
import tempfile
import uuid
from io import BytesIO
from pathlib import Path
from unittest import mock

import requests
from apps.accounts.models import User
from apps.devices.models import Device, DeviceRole, DeviceType
from apps.inspections.models import InspectionJob, InspectionSession
from django.conf import settings
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from .checks import check_mock_schedule
from .models import AIModel, RawInferenceLog
from .services import call_predict, parse_mock_schedule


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

    def raw_response(self, status_code, content):
        # 본문 바이트를 실제로 읽는 requests 응답 (json() · text가 진짜로 동작)
        res = requests.Response()
        res.status_code = status_code
        res.raw = BytesIO(content)
        res.encoding = "utf-8"
        return res

    @override_settings(AI_USE_MOCK=True, AI_MOCK_SCHEDULE="")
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
    def test_request_error_has_no_response(self, post):
        # 본문을 받다 끊김 (Timeout·ConnectionError가 아닌 requests 예외)
        post.side_effect = requests.exceptions.ChunkedEncodingError
        result = call_predict(self.frame_path, self.fields)
        self.assertIsNone(result.http_status)
        self.assertIsNone(result.response_payload)
        self.assertEqual(result.error, "request error")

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

    @mock.patch("apps.ai_gateway.services.requests.post")
    def test_non_standard_numbers_kept_as_text(self, post):
        # R1-01: NaN · Infinity · 무한대가 되는 수는 DB(jsonb)에 못 넣으므로 본문을 글자로 남김
        for number in ("NaN", "Infinity", "-Infinity", "1e400"):
            with self.subTest(number=number):
                body = (
                    f'{{"model_key": "mock", "detections": [], "elapsed_ms": {number}}}'
                )
                post.return_value = self.raw_response(200, body.encode())
                result = call_predict(self.frame_path, self.fields)
                self.assertEqual(result.http_status, 200)
                self.assertEqual(result.response_payload, body)
                self.assertEqual(result.error, "")

    @mock.patch("apps.ai_gateway.services.requests.post")
    def test_unstorable_text_kept_as_text(self, post):
        # R1-01: 글자(키 포함) 속 NUL · 짝 없는 서로게이트도 본문을 글자로 남김
        bodies = (
            '{"model_key": "mock\\u0000", "detections": []}',
            '{"model_key": "mock\\ud800", "detections": []}',
            '{"model_key": "mock", "detections": [], "\\udc00": 1}',
        )
        for body in bodies:
            with self.subTest(body=body):
                post.return_value = self.raw_response(200, body.encode())
                result = call_predict(self.frame_path, self.fields)
                self.assertEqual(result.response_payload, body)
        # JSON이 아닌 본문 속 NUL 바이트는 \u0000 여섯 글자로 바꿔 남김
        post.return_value = self.raw_response(502, b"<html>\x00Bad Gateway</html>")
        result = call_predict(self.frame_path, self.fields)
        self.assertEqual(result.response_payload, "<html>\\u0000Bad Gateway</html>")
        self.assertEqual(result.error, "HTTP 502")

    @mock.patch("apps.ai_gateway.services.requests.post")
    def test_storable_json_parsed_as_before(self, post):
        # 한글 · 짝이 맞는 서로게이트(이모지) · 큰 유한수는 지금처럼 JSON으로 읽음
        body = {
            "model_key": "mock",
            "detections": [],
            "detail": "사진 \U0001f600",
            "elapsed_ms": 1e308,
        }
        post.return_value = self.raw_response(200, json.dumps(body).encode())
        result = call_predict(self.frame_path, self.fields)
        self.assertEqual(result.response_payload, body)


@override_settings(AI_USE_MOCK=True)
class MockScheduleTest(SimpleTestCase):
    """
    Mock 시각표: 촬영 시각(한국 시간)별로 응답 약속 모양 그대로 다른 결과를 냄
    """

    schedule = "10:15=unknown, 10:16=ng, 10:17=blur, 11:10-11:12=timeout"

    def predict(self, utc_time):
        # 한국 시간 = UTC + 9시간 (예: 01:15Z = 10:15)
        fields = {
            "request_key": "3f2a9c1e-7b1d-5c55-9a0e-2d4b6f8a1c33",
            "device_code": "CAM-01",
            "frame_ref": "frames/2026/12/10/101500.jpg",
            "captured_at": f"2026-12-10T{utc_time}Z",
        }
        with override_settings(AI_MOCK_SCHEDULE=self.schedule):
            return call_predict(Path("unused.jpg"), fields)

    def box_confidence(self, result):
        [box] = result.response_payload["detections"]
        return box["box_confidence"]

    def test_parse(self):
        self.assertEqual(
            parse_mock_schedule(self.schedule),
            [
                (615, 616, "unknown"),
                (616, 617, "ng"),
                (617, 618, "blur"),
                (670, 672, "timeout"),
            ],
        )
        self.assertEqual(parse_mock_schedule(""), [])

    def test_parse_rejects_bad_entries(self):
        for text in ["10:15", "10:15=maybe", "25:00=ng", "11:12-11:10=timeout"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_mock_schedule(text)

    def test_results_by_time(self):
        self.assertEqual(self.predict("01:14:00").response_payload["detections"], [])
        unknown = self.box_confidence(self.predict("01:15:00"))
        self.assertTrue(settings.DETECT_MIN_CONF <= unknown < settings.NG_CONF)
        ng = self.box_confidence(self.predict("01:16:30"))
        self.assertGreaterEqual(ng, settings.NG_CONF)
        blur = self.predict("01:17:00").response_payload
        self.assertEqual((blur["frame_quality"], blur["detections"]), ("blur", []))
        timeout = self.predict("02:11:00")
        self.assertEqual(
            (timeout.http_status, timeout.response_payload, timeout.error),
            (None, None, "timeout"),
        )
        # 끝 분은 포함하지 않음 (11:12는 고정 응답)
        self.assertEqual(self.predict("02:12:00").http_status, 200)

    @override_settings(DETECT_MIN_CONF=0.25, NG_CONF=0.6)
    def test_box_follows_thresholds(self):
        # 기준값이 바뀌어도(R1.1) 판정불가·불량 박스가 그 사이·위에 옴
        unknown = self.box_confidence(self.predict("01:15:00"))
        self.assertTrue(0.25 <= unknown < 0.6)
        self.assertGreaterEqual(self.box_confidence(self.predict("01:16:00")), 0.6)

    def test_check_reports_bad_schedule(self):
        with override_settings(AI_MOCK_SCHEDULE="10:15=maybe"):
            [error] = check_mock_schedule(None)
        self.assertEqual(error.id, "ai_gateway.E001")
        with override_settings(AI_MOCK_SCHEDULE=self.schedule):
            self.assertEqual(check_mock_schedule(None), [])
