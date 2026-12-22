import json
import logging
import uuid
from datetime import UTC, datetime

from apps.common.logs import JsonFormatter, log_event
from apps.common.realtime import broadcast
from django.test import SimpleTestCase


class JsonLogFormatTest(SimpleTestCase):
    """
    로그 공통 형식 (12 문서 473행): 로그 1건 = JSON 1줄
    """

    logger = logging.getLogger("apps.common.tests")

    def line(self, *args, **fields):
        # log_event 1번 → 터미널에 찍히는 JSON 1줄 (글자 그대로) + 읽은 값
        with self.assertLogs(self.logger, "INFO") as logs:
            log_event(self.logger, *args, **fields)
        text = JsonFormatter().format(logs.records[0])
        return text, json.loads(text)

    def test_one_line_with_fields(self):
        request_key = uuid.uuid4()
        text, line = self.line(
            "job.created",
            job_id=7,
            request_key=request_key,
            scheduled_at=datetime(2026, 12, 10, 1, 16, tzinfo=UTC),
            frame_ref=None,
            error="사용 중인 검사 카메라가 없습니다",
        )
        self.assertNotIn("\n", text)
        # 한글은 그대로 (\uXXXX로 바꾸지 않음)
        self.assertIn("사용 중인 검사 카메라가 없습니다", text)
        self.assertEqual(
            list(line),
            [
                "time",
                "level",
                "component",
                "event",
                "job_id",
                "request_key",
                "scheduled_at",
                "error",
            ],
        )
        self.assertEqual(line["level"], "INFO")
        self.assertEqual(line["component"], "django")
        self.assertEqual(line["event"], "job.created")
        self.assertEqual(line["request_key"], str(request_key))
        # 시각은 한국 시간, None인 칸(frame_ref)은 빠짐
        self.assertEqual(line["scheduled_at"], "2026-12-10T10:16:00+09:00")
        self.assertTrue(line["time"].endswith("+09:00"))

    def test_exception_goes_to_error(self):
        try:
            1 / 0
        except ZeroDivisionError:
            _, line = self.line("task.failed", logging.ERROR, exc_info=True, job_id=7)
        self.assertEqual(line["level"], "ERROR")
        self.assertIn("ZeroDivisionError", line["error"])

    def test_broadcast_is_debug_only(self):
        # 화면 전송 줄은 요청마다 여러 줄이라 보통(INFO)은 찍지 않음
        with self.assertNoLogs("apps.realtime", "INFO"):
            broadcast("job.failed", {"id": 1})
        with self.assertLogs("apps.realtime", "DEBUG") as logs:
            broadcast("job.failed", {"id": 1})
        self.assertEqual(logs.records[0].event, "broadcast")

    def test_celery_repeat_lines_off(self):
        # Celery가 작업마다 찍는 줄(Worker 받음 · 끝남, Beat 보냄)은 LOGGING에서 WARNING부터만
        # Worker · Beat를 -l info로 켜도 이 세 곳은 경고 · 오류 줄만 나옴
        for name in ("celery.worker.strategy", "celery.app.trace", "celery.beat"):
            with self.subTest(name=name):
                self.assertEqual(logging.getLogger(name).level, logging.WARNING)
