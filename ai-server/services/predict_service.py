"""
실제 AI 계산: 사진 → YOLO 추론 → 응답 약속 모양의 박스 목록, 흐림 판단
모델은 models/yolo_model.py에서 읽어 둔 것을 받아 쓴다 (여기서 다시 읽지 않음)
"""

import logging
import threading

import cv2
import numpy as np
from logs import log_event
from models.yolo_model import CLASS_NAMES, IMGSZ, NMS_IOU, PREDICT_CONF

logger = logging.getLogger("ai-server")

# 흐림 (판정 규칙 R1.0, 설계 12 문서 9장 BLUR_MIN_VAR):
# 회색조로 읽기 → 긴 변 640으로 맞춤(비율 유지, INTER_AREA) → 라플라시안 분산이 이 값 미만이면 blur
BLUR_MIN_VAR = 100
BLUR_LONG_SIDE = 640

# 모델 하나를 여러 요청이 동시에 쓰지 않게 (Ultralytics 모델은 스레드 안전하지 않음)
predict_lock = threading.Lock()


def read_image(data):
    """받은 바이트 → 컬러 사진 (비었거나 사진이 아니면 None)"""
    if not data:
        return None  # 빈 파일은 imdecode가 오류를 내므로 먼저 거름
    return cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)


def run_predict(model, image):
    """잠금을 잡고 YOLO 추론 1회, 사진 1장의 결과를 돌려줌"""
    with predict_lock:
        return model.predict(
            image, imgsz=IMGSZ, conf=PREDICT_CONF, iou=NMS_IOU, verbose=False
        )[0]


def detect(model, image):
    """
    YOLO 박스 → 응답 약속 모양. bbox는 원본 사진 픽셀 [x1, y1, x2, y2]
    대응표에 없는 번호나 넓이가 0인 박스는 버리고 로그 (한 박스 때문에 요청 전체가 FAILED 되지 않게)
    """
    result = run_predict(model, image)
    height, width = image.shape[:2]
    detections = []
    for class_id, confidence, box in zip(
        result.boxes.cls.tolist(),
        result.boxes.conf.tolist(),
        result.boxes.xyxy.tolist(),
    ):
        class_id = int(class_id)
        x1 = max(0.0, round(box[0], 1))
        y1 = max(0.0, round(box[1], 1))
        x2 = min(float(width), round(box[2], 1))
        y2 = min(float(height), round(box[3], 1))
        if class_id not in CLASS_NAMES or not (x1 < x2 and y1 < y2):
            log_event(
                logger,
                "predict.box_dropped",
                logging.WARNING,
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
