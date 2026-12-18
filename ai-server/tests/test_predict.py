import cv2
import numpy as np
from conftest import FakeModel

FORM = {
    "request_key": "rk-1",
    "device_code": "CAM-01",
    "frame_ref": "frames/x.jpg",
    "captured_at": "2026-12-15T01:00:00Z",
}


def jpeg(image):
    return cv2.imencode(".jpg", image)[1].tobytes()


def sharp_photo():
    rng = np.random.default_rng(0)
    return rng.integers(0, 256, (720, 1280, 3), dtype=np.uint8)


def post(client, data, form=FORM):
    return client.post(
        "/predict/image", files={"file": ("x.jpg", data, "image/jpeg")}, data=form
    )


def test_detections_use_english_names_and_original_pixels(client, use_model):
    fake = use_model(FakeModel([[100.04, 50, 300.06, 260, 0.91234, 1]]))
    response = post(client, jpeg(sharp_photo()))
    assert response.status_code == 200
    body = response.json()
    assert body["model_key"] == "kimchi-yolo11n-640-tmp1"
    assert body["frame_quality"] == "ok"
    assert body["detections"] == [
        {
            "class_id": 1,
            "class_name": "plastic_stone_metal",
            "box_confidence": 0.9123,
            "bbox": [100.0, 50.0, 300.1, 260.0],
        }
    ]
    assert fake.calls[-1] == {"imgsz": 640, "conf": 0.25, "iou": 0.7, "verbose": False}


def test_no_detection_is_empty_list(client, use_model):
    use_model(FakeModel([]))
    assert post(client, jpeg(sharp_photo())).json()["detections"] == []


def test_bad_boxes_dropped_or_clipped(client, use_model):
    use_model(
        FakeModel(
            [
                [-5, -5, 2000, 900, 0.8, 0],  # 사진 밖 → 자름
                [10, 10, 10, 50, 0.7, 2],  # 넓이 0 → 버림
                [10, 10, 50, 50, 0.6, 9],  # 대응표에 없는 번호 → 버림
            ]
        )
    )
    detections = post(client, jpeg(sharp_photo())).json()["detections"]
    assert [d["bbox"] for d in detections] == [[0.0, 0.0, 1280.0, 720.0]]


def test_blurred_photo_is_blur(client, use_model):
    use_model(FakeModel([]))
    blurred = cv2.GaussianBlur(sharp_photo(), (0, 0), 25)
    assert post(client, jpeg(blurred)).json()["frame_quality"] == "blur"


def test_unreadable_photo_is_400(client, use_model):
    use_model(FakeModel([]))
    for data in (b"not an image", b""):
        response = post(client, data)
        assert response.status_code == 400
        assert response.json()["error"] == "invalid_image"


def test_too_large_photo_is_400(client, use_model, monkeypatch):
    import api.predict

    use_model(FakeModel([]))
    monkeypatch.setattr(api.predict, "MAX_UPLOAD_BYTES", 10)
    response = post(client, jpeg(sharp_photo()))
    assert response.status_code == 400
    assert response.json()["error"] == "image_too_large"


def test_missing_form_field_is_422(client, use_model):
    use_model(FakeModel([]))
    form = {k: v for k, v in FORM.items() if k != "request_key"}
    response = post(client, jpeg(sharp_photo()), form)
    assert response.status_code == 422
    assert response.json() == {
        "error": "invalid_request",
        "detail": "요청 형식 오류: request_key",
    }


def test_predict_without_model_is_503(client):
    response = post(client, jpeg(sharp_photo()))
    assert response.status_code == 503
    assert response.json()["error"] == "model_not_loaded"


def test_inference_error_is_500(client, use_model):
    use_model(FakeModel(error=RuntimeError("boom")))
    response = post(client, jpeg(sharp_photo()))
    assert response.status_code == 500
    assert response.json()["error"] == "inference_error"


def test_error_outside_inference_is_500(client, use_model):
    # 길고 가는 사진(1×1300)은 흐림 계산에서 예외가 남. 추론 밖 예외도 약속한 오류 본문으로 답함
    use_model(FakeModel([]))
    response = post(client, jpeg(np.zeros((1300, 1, 3), dtype=np.uint8)))
    assert response.status_code == 500
    body = response.json()
    assert body["error"] == "inference_error"
    assert body["detail"] == "추론 중 오류가 났습니다"
