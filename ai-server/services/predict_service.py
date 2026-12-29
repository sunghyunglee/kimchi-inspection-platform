"""
실제 AI 계산: 사진 → 크기 맞추기 → ONNX Runtime 추론 → 겹친 박스 정리(NMS) → 응답 약속 모양의 박스 목록, 흐림 판단
모델은 models/yolo_model.py에서 읽어 둔 세션을 받아 쓴다 (여기서 다시 읽지 않음)
크기 맞추기 · 박스 정리는 Ultralytics 추론(.pt)과 같은 규칙이라 결과가 같다 (backend compare_onnx로 확인)
"""

import logging
import threading

import cv2
import numpy as np
from logs import log_event
from models.yolo_model import (
    CLASS_NAMES,
    IMGSZ,
    MAX_DET,
    NMS_IOU,
    PAD_VALUE,
    PREDICT_CONF,
    STRIDE,
)

logger = logging.getLogger("ai-server")

# 흐림 (판정 규칙 R1.0, 설계 12 문서 9장 BLUR_MIN_VAR):
# 회색조로 읽기 → 긴 변 640으로 맞춤(비율 유지, INTER_AREA) → 라플라시안 분산이 이 값 미만이면 blur
BLUR_MIN_VAR = 100
BLUR_LONG_SIDE = 640

# 박스 정리 (Ultralytics와 같은 값)
# NMS 전에 남길 후보 최대 수, 종류마다 박스를 이만큼 떨어뜨려 같은 종류끼리만 겹침을 봄
MAX_NMS = 30000
CLASS_OFFSET = 7680

# 한 번에 사진 1장만 추론 (동시에 돌리면 CPU를 나눠 써서 둘 다 느려짐)
predict_lock = threading.Lock()


def read_image(data):
    """받은 바이트 → 컬러 사진 (비었거나 사진이 아니면 None)"""
    if not data:
        return None  # 빈 파일은 imdecode가 오류를 내므로 먼저 거름
    return cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)


def letterbox(image):
    """
    사진 크기 맞추기: 긴 변을 640에 맞추고(비율 유지), 모자란 쪽만 32의 배수까지 회색으로 채움
    예: 1280x720 → 640x360으로 줄이고 위아래 12픽셀씩 채워 640x384
    """
    height, width = image.shape[:2]
    ratio = min(IMGSZ / height, IMGSZ / width)
    new_width = max(round(width * ratio), 1)
    new_height = max(round(height * ratio), 1)
    pad_x = (IMGSZ - new_width) % STRIDE / 2
    pad_y = (IMGSZ - new_height) % STRIDE / 2
    if (new_width, new_height) != (width, height):
        image = cv2.resize(
            image, (new_width, new_height), interpolation=cv2.INTER_LINEAR
        )
    top, bottom = round(pad_y - 0.1), round(pad_y + 0.1)
    left, right = round(pad_x - 0.1), round(pad_x + 0.1)
    padded = cv2.copyMakeBorder(
        image,
        top,
        bottom,
        left,
        right,
        cv2.BORDER_CONSTANT,
        value=(PAD_VALUE, PAD_VALUE, PAD_VALUE),
    )
    return padded


def box_scale(input_shape, image_shape):
    """
    모델 입력 픽셀 → 원본 사진 픽셀로 되돌릴 비율 (가로, 세로)과 왼쪽 · 위쪽에 채운 픽셀 수
    Ultralytics(.pt)가 박스를 되돌리는 계산과 똑같이, 입력 크기 (세로, 가로)에서 비율을 다시 구함
    대부분 letterbox가 줄인 비율과 같음. 채운 곳 없는 몇몇 크기(예: 843x675)만 가로를 640 대신 639로 셈 → .pt 결과와 같게 그대로 따름
    """
    input_height, input_width = input_shape
    height, width = image_shape
    gain = min(input_height / height, input_width / width)
    new_width = max(round(width * gain), 1)
    new_height = max(round(height * gain), 1)
    pad_x = round((input_width - new_width) / 2 - 0.1)
    pad_y = round((input_height - new_height) / 2 - 0.1)
    return (new_width / width, new_height / height), (pad_x, pad_y)


def to_input(padded):
    """BGR 사진 (세로, 가로, 3) → 모델 입력 (1, 3, 세로, 가로): RGB 순서, 0~1 float32"""
    rgb = padded[..., ::-1].transpose(2, 0, 1)
    return np.ascontiguousarray(rgb, dtype=np.float32)[None] / 255.0


def nms(boxes, scores, iou):
    """
    겹친 박스 정리: 점수 높은 박스부터 고르고, 고른 박스와 iou보다 많이 겹치는 박스는 버림
    돌려줌: 고른 박스 번호 (점수 높은 순)
    """
    order = scores.argsort()[::-1]
    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    keep = []
    while order.size:
        best, rest = order[0], order[1:]
        keep.append(best)
        x1 = np.maximum(boxes[best, 0], boxes[rest, 0])
        y1 = np.maximum(boxes[best, 1], boxes[rest, 1])
        x2 = np.minimum(boxes[best, 2], boxes[rest, 2])
        y2 = np.minimum(boxes[best, 3], boxes[rest, 3])
        inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
        overlap = inter / (areas[best] + areas[rest] - inter + 1e-9)
        order = rest[overlap <= iou]
    return np.array(keep, dtype=int)


def run_predict(session, image):
    """
    사진 1장 추론 (추론만 잠금을 잡음)
    돌려줌: [(class_id, 점수, [x1, y1, x2, y2]), ...] 원본 사진 픽셀, 점수 높은 순
    """
    height, width = image.shape[:2]
    padded = letterbox(image)
    feed = {session.get_inputs()[0].name: to_input(padded)}
    with predict_lock:
        output = session.run(None, feed)[0]
    # 출력 (1, 4 + 종류 수, 후보 수) → 후보마다 [가운데 x, 가운데 y, 너비, 높이, 종류별 점수 ...]
    candidates = output[0].T
    class_scores = candidates[:, 4:]
    class_ids = class_scores.argmax(axis=1)
    scores = class_scores[np.arange(len(candidates)), class_ids]
    keep = scores > PREDICT_CONF
    candidates, class_ids, scores = candidates[keep], class_ids[keep], scores[keep]
    if len(scores) > MAX_NMS:
        top = scores.argsort()[::-1][:MAX_NMS]
        candidates, class_ids, scores = candidates[top], class_ids[top], scores[top]
    center_x, center_y, box_w, box_h = candidates[:, :4].T
    boxes = np.stack(
        [
            center_x - box_w / 2,
            center_y - box_h / 2,
            center_x + box_w / 2,
            center_y + box_h / 2,
        ],
        axis=1,
    )
    picked = nms(boxes + class_ids[:, None] * CLASS_OFFSET, scores, NMS_IOU)
    picked = picked[:MAX_DET]
    boxes, class_ids, scores = boxes[picked], class_ids[picked], scores[picked]
    # 채운 만큼 빼고 줄인 비율로 나눠 원본 사진 픽셀로, 사진 밖으로 나간 부분은 자름
    (gain_x, gain_y), (pad_x, pad_y) = box_scale(padded.shape[:2], (height, width))
    boxes[:, [0, 2]] = ((boxes[:, [0, 2]] - pad_x) / gain_x).clip(0, width)
    boxes[:, [1, 3]] = ((boxes[:, [1, 3]] - pad_y) / gain_y).clip(0, height)
    return [
        (int(class_id), float(score), [float(value) for value in box])
        for class_id, score, box in zip(class_ids, scores, boxes)
    ]


def detect(model, image, request_key=None):
    """
    추론 결과 → 응답 약속 모양. bbox는 원본 사진 픽셀 [x1, y1, x2, y2]
    대응표에 없는 번호나 넓이가 0인 박스는 버리고 로그 (한 박스 때문에 요청 전체가 FAILED 되지 않게)
    request_key는 버린 박스 로그를 그 요청과 잇는 데만 씀
    """
    height, width = image.shape[:2]
    detections = []
    for class_id, confidence, box in run_predict(model, image):
        x1 = max(0.0, round(box[0], 1))
        y1 = max(0.0, round(box[1], 1))
        x2 = min(float(width), round(box[2], 1))
        y2 = min(float(height), round(box[3], 1))
        if class_id not in CLASS_NAMES or not (x1 < x2 and y1 < y2):
            log_event(
                logger,
                "predict.box_dropped",
                logging.WARNING,
                request_key=request_key,
                class_id=class_id,
                bbox=box,
            )
            continue
        detections.append(
            {
                "class_id": class_id,
                "class_name": CLASS_NAMES[class_id],
                "box_confidence": round(confidence, 4),
                "bbox": [x1, y1, x2, y2],
            }
        )
    return detections


def blur_variance(data):
    """받은 바이트를 회색조로 따로 읽어 긴 변 640으로 맞춘 뒤 라플라시안 분산"""
    gray = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    height, width = gray.shape
    scale = BLUR_LONG_SIDE / max(height, width)
    if scale != 1:
        size = (round(width * scale), round(height * scale))
        gray = cv2.resize(gray, size, interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def frame_quality(data):
    """흐림 판단: 라플라시안 분산이 BLUR_MIN_VAR 미만이면 blur, 아니면 ok"""
    return "blur" if blur_variance(data) < BLUR_MIN_VAR else "ok"
