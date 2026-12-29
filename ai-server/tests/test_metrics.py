"""
AI 서버 지표 (metrics.py): M05 구간 시간 · M07 추론 결과, /metrics, 시험 스위치 2개
값은 기본 모음(REGISTRY)에서 테스트 전후 차이로 봄 (다른 테스트가 먼저 센 값이 있어도 됨)
"""

import logging

import main
import pytest
from api import predict
from conftest import FakeSession
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from test_logs import lines
from test_predict import FORM, jpeg, post, sharp_photo


def snapshot():
    def value(name, **labels):
        return REGISTRY.get_sample_value(name, labels) or 0.0

    seconds = "kimchi_stage_duration_seconds"
    result = {
        f"{stage}_{kind}": value(f"{seconds}_{kind}", stage=stage)
        for stage in ("ai_pipeline", "ai_delay")
        for kind in ("count", "sum")
    }
    for name in ("success", "test_error", "inference_error", "invalid_request"):
        result[name] = value("kimchi_ai_predict_total", result=name)
    return result


def changes(before):
    # 전후로 달라진 지표만 {이름: 늘어난 값}. 시간 합(sum)은 늘었는지만 봄
    after = snapshot()
    return {
        key: (after[key] - before[key] if not key.endswith("_sum") else "늘어남")
        for key in after
        if after[key] != before[key]
    }


def test_metrics_page_lists_ai_metrics(client):
    # Prometheus가 가져가는 주소: 한 건도 없어도 구분값이 0으로 보임
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    text = response.text
    assert 'kimchi_stage_duration_seconds_count{stage="ai_pipeline"}' in text
    assert 'kimchi_stage_duration_seconds_count{stage="ai_delay"}' in text
    assert 'kimchi_ai_predict_total{result="success"}' in text
    assert 'kimchi_ai_predict_total{result="test_error"}' in text


def test_metrics_page_not_in_api_docs(client):
    # 화면 · API가 아니라 API 문서(/docs)에는 안 나옴
    assert "/metrics" not in client.get("/openapi.json").json()["paths"]


def test_success_counts_pipeline_and_zero_delay(client, use_model):
    use_model(FakeSession([[200, 167, 100, 105, 1, 0.9]]))
    before = snapshot()
    assert post(client, jpeg(sharp_photo())).status_code == 200
    # 스위치가 꺼져 있어도 ai_delay는 1건(0초 가까이)으로 남음 (자료와 같음)
    assert changes(before) == {
        "ai_pipeline_count": 1,
        "ai_pipeline_sum": "늘어남",
        "ai_delay_count": 1,
        "ai_delay_sum": "늘어남",
        "success": 1,
    }


def test_inference_error_counts_result_without_pipeline(client, use_model):
    use_model(FakeSession(error=RuntimeError("boom")))
    before = snapshot()
    assert post(client, jpeg(sharp_photo())).status_code == 500
    changed = changes(before)
    assert changed["inference_error"] == 1
    assert "ai_pipeline_count" not in changed
    assert "success" not in changed


def test_missing_form_field_counts_invalid_request(client, use_model):
    use_model(FakeSession([]))
    before = snapshot()
    form = {k: v for k, v in FORM.items() if k != "request_key"}
    assert post(client, jpeg(sharp_photo()), form).status_code == 422
    assert changes(before) == {"invalid_request": 1}


def test_delay_switch_waits_before_inference(client, use_model, monkeypatch):
    # 50ms 기다림 → ai_delay에 0.05초 이상, 응답 elapsed_ms(실제 처리)에는 안 들어감
    monkeypatch.setattr(predict, "TEST_DELAY_MS", 50)
    use_model(FakeSession([]))
    before = REGISTRY.get_sample_value(
        "kimchi_stage_duration_seconds_sum", {"stage": "ai_delay"}
    )
    response = post(client, jpeg(sharp_photo()))
    assert response.status_code == 200
    after = REGISTRY.get_sample_value(
        "kimchi_stage_duration_seconds_sum", {"stage": "ai_delay"}
    )
    assert after - before >= 0.05
    assert response.json()["elapsed_ms"] < 50


def test_error_switch_answers_503_test_error(client, use_model, monkeypatch, caplog):
    # 비율 1 = 매번 오류. 모델은 부르지 않고, 경고 로그 1줄
    monkeypatch.setattr(predict, "TEST_ERROR_RATE", 1.0)
    fake = use_model(FakeSession([]))
    before = snapshot()
    with caplog.at_level(logging.INFO, logger="ai-server"):
        response = post(client, jpeg(sharp_photo()))
    assert response.status_code == 503
    assert response.json() == {
        "error": "test_error",
        "detail": "시험 스위치로 낸 오류입니다",
    }
    assert fake.calls == []
    changed = changes(before)
    assert changed["test_error"] == 1
    assert "ai_pipeline_count" not in changed
    [line] = lines(caplog, "predict.test_error")
    assert line["level"] == "WARNING"
    assert line["request_key"] == "rk-1"


def test_switches_off_by_default():
    assert predict.read_test_switches({}) == (0, 0.0)
    assert predict.read_test_switches(
        {"AI_TEST_DELAY_MS": "0", "AI_TEST_ERROR_RATE": "0"}
    ) == (0, 0.0)
    assert predict.read_test_switches(
        {"AI_TEST_DELAY_MS": "2000", "AI_TEST_ERROR_RATE": "0.3"}
    ) == (2000, 0.3)


@pytest.mark.parametrize(
    "environ",
    [
        {"AI_TEST_DELAY_MS": "5001"},
        {"AI_TEST_DELAY_MS": "-1"},
        {"AI_TEST_DELAY_MS": "abc"},
        {"AI_TEST_ERROR_RATE": "1.5"},
        {"AI_TEST_ERROR_RATE": "nan"},
    ],
)
def test_wrong_switch_value_stops_server(environ):
    with pytest.raises(ValueError):
        predict.read_test_switches(environ)


def start_app(monkeypatch, caplog, delay_ms, error_rate):
    # 스위치 값을 정해 AI 서버를 켰다 끈 뒤 test.switch.on 로그만 (모델 없음으로 시작)
    monkeypatch.setattr(main, "TEST_DELAY_MS", delay_ms)
    monkeypatch.setattr(main, "TEST_ERROR_RATE", error_rate)
    monkeypatch.setattr(main.yolo_model, "model", None)
    with caplog.at_level(logging.INFO, logger="ai-server"):
        with TestClient(main.app):
            pass
    return lines(caplog, "test.switch.on")


def test_switch_on_logs_warning_at_startup(monkeypatch, caplog):
    [line] = start_app(monkeypatch, caplog, 2000, 0.0)
    assert line["level"] == "WARNING"
    assert line["delay_ms"] == 2000
    assert line["error_rate"] == 0.0


def test_switch_off_no_warning_at_startup(monkeypatch, caplog):
    assert start_app(monkeypatch, caplog, 0, 0.0) == []
