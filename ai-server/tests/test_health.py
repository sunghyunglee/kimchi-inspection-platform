import main
from conftest import FakeSession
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
    use_model(FakeSession())
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "model_key": "kimchi-yolo11n-640-tmp1"}


def use_weight_file(monkeypatch, tmp_path, session):
    # 파일은 있고, ONNX Runtime이 그 파일을 읽으면 session이 나오게
    weight = tmp_path / "w.onnx"
    weight.write_bytes(b"x")
    monkeypatch.setattr(yolo_model, "MODEL_PATH", weight)
    monkeypatch.setattr(
        yolo_model.ort, "InferenceSession", lambda path, providers: session
    )


def test_load_model_without_file_is_none(monkeypatch, tmp_path):
    monkeypatch.setattr(yolo_model, "MODEL_PATH", tmp_path / "none.onnx")
    assert yolo_model.load_model() is None


def test_load_model_with_broken_file_is_none(monkeypatch, tmp_path):
    # 깨진 파일은 진짜 ONNX Runtime이 예외를 냄. 서버가 꺼지지 않게 None으로 돌려줌
    weight = tmp_path / "broken.onnx"
    weight.write_bytes(b"not an onnx file")
    monkeypatch.setattr(yolo_model, "MODEL_PATH", weight)
    assert yolo_model.load_model() is None


def test_load_model_reads_session(monkeypatch, tmp_path):
    session = FakeSession()
    use_weight_file(monkeypatch, tmp_path, session)
    assert yolo_model.load_model() is session


def test_load_model_rejects_wrong_class_numbers(monkeypatch, tmp_path):
    use_weight_file(monkeypatch, tmp_path, FakeSession(classes=8))
    assert yolo_model.load_model() is None


def test_load_model_rejects_fixed_input_size(monkeypatch, tmp_path):
    # 640 정사각으로 고정해 변환한 파일은 .pt와 점수가 달라서 받지 않음
    use_weight_file(monkeypatch, tmp_path, FakeSession(input_size=(640, 640)))
    assert yolo_model.load_model() is None


def test_startup_warms_up_once(monkeypatch):
    fake = FakeSession()
    monkeypatch.setattr(yolo_model, "model", fake)
    with TestClient(main.app):
        pass
    assert fake.calls == [(1, 3, 640, 640)]
