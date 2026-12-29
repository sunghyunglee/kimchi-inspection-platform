"""
로그 공통 형식 (logs.py): 요청마다 JSON 1줄, request_key로 Django 쪽과 이어 찾음
"""

import json
import logging

from conftest import FakeSession
from logs import JsonFormatter
from test_predict import jpeg, post, sharp_photo


def lines(caplog, event):
    # 그 이름의 로그를 JSON 1줄로 바꿔서 (터미널에 찍히는 모양 그대로)
    formatter = JsonFormatter()
    return [
        json.loads(formatter.format(record))
        for record in caplog.records
        if getattr(record, "event", None) == event
    ]


def test_predict_logs_one_json_line(client, use_model, caplog):
    use_model(FakeSession([[200, 167, 100, 105, 1, 0.9]]))
    with caplog.at_level(logging.INFO, logger="ai-server"):
        body = post(client, jpeg(sharp_photo())).json()
    [line] = lines(caplog, "predict.done")
    assert line["level"] == "INFO"
    assert line["component"] == "fastapi"
    assert line["request_key"] == "rk-1"
    assert line["device_code"] == "CAM-01"
    assert line["detect_count"] == 1
    assert line["frame_quality"] == "ok"
    # 로그의 걸린 시간 = 응답의 elapsed_ms
    assert line["duration_ms"] == body["elapsed_ms"]
    assert line["time"].endswith("+09:00")


def test_predict_error_logs_exception(client, use_model, caplog):
    use_model(FakeSession(error=RuntimeError("boom")))
    with caplog.at_level(logging.INFO, logger="ai-server"):
        assert post(client, jpeg(sharp_photo())).status_code == 500
    [line] = lines(caplog, "predict.error")
    assert line["level"] == "ERROR"
    assert line["request_key"] == "rk-1"
    assert "RuntimeError: boom" in line["error"]
    assert lines(caplog, "predict.done") == []


def test_dropped_box_log_has_request_key(client, use_model, caplog):
    # 너비가 0인 박스는 버려지고, 그 로그도 request_key로 요청과 이어짐
    use_model(FakeSession([[200, 167, 0, 105, 1, 0.9]]))
    with caplog.at_level(logging.INFO, logger="ai-server"):
        body = post(client, jpeg(sharp_photo())).json()
    assert body["detections"] == []
    [line] = lines(caplog, "predict.box_dropped")
    assert line["level"] == "WARNING"
    assert line["request_key"] == "rk-1"
