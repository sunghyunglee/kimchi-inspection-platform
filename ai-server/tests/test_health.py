import sys
import types

import main
from conftest import FakeModel
from fastapi.testclient import TestClient
from models import yolo_model


def test_health_without_model_is_503(client):
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {
        "error": "model_not_loaded",
        "detail": "모델을 읽지 못했습니다",
    }


def test_health_with_model(client, use_model):
    use_model(FakeModel())
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "model_key": "kimchi-yolo11n-640-tmp1"}


def test_load_model_without_file_is_none(monkeypatch, tmp_path):
    monkeypatch.setattr(yolo_model, "MODEL_PATH", tmp_path / "none.pt")
    assert yolo_model.load_model() is None


def test_load_model_rejects_wrong_class_numbers(monkeypatch, tmp_path):
    weight = tmp_path / "w.pt"
    weight.write_bytes(b"x")
    monkeypatch.setattr(yolo_model, "MODEL_PATH", weight)
    eight = types.SimpleNamespace(names={i: str(i) for i in range(8)})
    fake_ultralytics = types.SimpleNamespace(YOLO=lambda path: eight)
    monkeypatch.setitem(sys.modules, "ultralytics", fake_ultralytics)
    assert yolo_model.load_model() is None


def test_startup_warms_up_once(monkeypatch):
    fake = FakeModel()
    monkeypatch.setattr(yolo_model, "model", fake)
    with TestClient(main.app):
        pass
    assert len(fake.calls) == 1
    assert fake.calls[0]["imgsz"] == 640
