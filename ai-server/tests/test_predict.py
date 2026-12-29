import cv2
import numpy as np
import pytest
from conftest import FakeSession
from services.predict_service import box_scale, letterbox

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


def photo_row(x1, y1, x2, y2, class_id, score):
    """
    sharp_photo(1280x720)의 원본 픽셀 박스 → 가짜 세션 출력 한 줄 (모델 입력 사진의 가운데 · 크기)
    1280x720은 반으로 줄여 640x360, 위아래 12픽셀씩 채워 640x384가 모델 입력
    """
    mx1, my1, mx2, my2 = x1 * 0.5, y1 * 0.5 + 12, x2 * 0.5, y2 * 0.5 + 12
    return [(mx1 + mx2) / 2, (my1 + my2) / 2, mx2 - mx1, my2 - my1, class_id, score]


def post(client, data, form=FORM):
    return client.post(
        "/predict/image", files={"file": ("x.jpg", data, "image/jpeg")}, data=form
    )


def test_detections_use_english_names_and_original_pixels(client, use_model):
    fake = use_model(FakeSession([photo_row(100.04, 50, 300.06, 260, 1, 0.91234)]))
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
    # 모델에는 640x384 사진 1장 (1, 3, 세로, 가로)
    assert fake.calls[-1] == (1, 3, 384, 640)


@pytest.mark.parametrize(
    "height, width, padded_size, gain, pad",
    [
        # 가로 사진: 반으로 줄이고 위아래만 채움
        (720, 1280, (384, 640), (0.5, 0.5), (0, 12)),
        # 세로 사진: 줄이지 않고 좌우만 채움
        (640, 360, (640, 384), (1.0, 1.0), (12, 0)),
        # 큰 사진: 줄인 크기가 32의 배수라 안 채움
        (2268, 3024, (480, 640), (640 / 3024, 480 / 2268), (0, 0)),
        # 작은 사진: 640에 맞춰 키움
        (50, 100, (320, 640), (6.4, 6.4), (0, 0)),
        # 줄인 세로(512.46 → 512)가 32의 배수라 안 채운 사진
        # 되돌릴 때는 .pt처럼 입력 크기에서 비율을 다시 구해 가로를 639로 셈
        (675, 843, (512, 640), (639 / 843, 512 / 675), (0, 0)),
    ],
)
def test_letterbox_and_box_scale(height, width, padded_size, gain, pad):
    padded = letterbox(np.zeros((height, width, 3), np.uint8))
    assert padded.shape[:2] == padded_size
    got_gain, got_pad = box_scale(padded.shape[:2], (height, width))
    assert got_gain == pytest.approx(gain)
    assert got_pad == pad
    if pad[1]:
        assert (padded[0] == 114).all()  # 채운 자리는 회색 114


def test_overlapping_boxes_same_class_keep_best_only(client, use_model):
    use_model(
        FakeSession(
            [
                photo_row(100, 100, 300, 300, 2, 0.8),
                # 같은 종류, 많이 겹침 → 점수 높은 것만
                photo_row(105, 105, 305, 305, 2, 0.9),
                # 다른 종류는 겹쳐도 남김
                photo_row(100, 100, 300, 300, 3, 0.7),
                # 같은 종류라도 안 겹치면 남김
                photo_row(600, 400, 700, 500, 2, 0.6),
            ]
        )
    )
    detections = post(client, jpeg(sharp_photo())).json()["detections"]
    assert [(d["class_id"], d["box_confidence"]) for d in detections] == [
        (2, 0.9),
        (3, 0.7),
        (2, 0.6),
    ]


def test_score_must_be_above_0_25(client, use_model):
    use_model(
        FakeSession(
            [
                # 0.25 그대로는 버림 (Ultralytics와 같음)
                photo_row(100, 100, 200, 200, 0, 0.25),
                photo_row(400, 100, 500, 200, 0, 0.26),
            ]
        )
    )
    detections = post(client, jpeg(sharp_photo())).json()["detections"]
    assert [d["box_confidence"] for d in detections] == [0.26]


def test_no_detection_is_empty_list(client, use_model):
    use_model(FakeSession([]))
    assert post(client, jpeg(sharp_photo())).json()["detections"] == []


def test_bad_boxes_dropped_or_clipped(client, use_model):
    use_model(
        FakeSession(
            [
                photo_row(-5, -5, 2000, 900, 0, 0.8),  # 사진 밖 → 자름
                photo_row(10, 10, 10, 50, 2, 0.7),  # 넓이 0 → 버림
                photo_row(10, 10, 50, 50, 9, 0.6),  # 대응표에 없는 번호 → 버림
            ],
            classes=10,
        )
    )
    detections = post(client, jpeg(sharp_photo())).json()["detections"]
    assert [d["bbox"] for d in detections] == [[0.0, 0.0, 1280.0, 720.0]]


def test_blurred_photo_is_blur(client, use_model):
    use_model(FakeSession([]))
    blurred = cv2.GaussianBlur(sharp_photo(), (0, 0), 25)
    assert post(client, jpeg(blurred)).json()["frame_quality"] == "blur"


def test_unreadable_photo_is_400(client, use_model):
    use_model(FakeSession([]))
    for data in (b"not an image", b""):
        response = post(client, data)
        assert response.status_code == 400
        assert response.json()["error"] == "invalid_image"


def test_too_large_photo_is_400(client, use_model, monkeypatch):
    import api.predict

    use_model(FakeSession([]))
    monkeypatch.setattr(api.predict, "MAX_UPLOAD_BYTES", 10)
    response = post(client, jpeg(sharp_photo()))
    assert response.status_code == 400
    assert response.json()["error"] == "image_too_large"


def test_missing_form_field_is_422(client, use_model):
    use_model(FakeSession([]))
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
    use_model(FakeSession(error=RuntimeError("boom")))
    response = post(client, jpeg(sharp_photo()))
    assert response.status_code == 500
    assert response.json()["error"] == "inference_error"


def test_error_outside_inference_is_500(client, use_model):
    # 길고 가는 사진(1×1300)은 흐림 계산에서 예외가 남. 추론 밖 예외도 약속한 오류 본문으로 답함
    use_model(FakeSession([]))
    response = post(client, jpeg(np.zeros((1300, 1, 3), dtype=np.uint8)))
    assert response.status_code == 500
    body = response.json()
    assert body["error"] == "inference_error"
    assert body["detail"] == "추론 중 오류가 났습니다"
