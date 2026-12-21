"""
YOLO 가중치 파일을 서버가 켤 때 한 번만 읽어 두는 곳 (요청마다 읽으면 느림)
학습 코드는 여기 없고, 학습이 끝난 결과 파일(.pt)만 읽는다
다른 파일은 이 모듈의 model을 가져다 쓴다
"""

import logging
import time
from pathlib import Path

import numpy as np
from logs import log_event

logger = logging.getLogger("ai-server")

# 서빙할 모델: 가중치 파일(저장소에 안 올림)과 그 모델의 이름
# MODEL_KEY는 Django ai_model.model_key와 글자까지 같아야 함
# 모델을 바꾸면 파일 · 이 두 값 · ai_model 새 행을 함께 바꿈
MODEL_PATH = Path(__file__).resolve().parent / "exp6_hsvs04.pt"
MODEL_KEY = "kimchi-yolo11n-640-tmp1"

# 추론 설정 (학습 · 평가 때와 같은 값, 설계 12 문서 10.1)
IMGSZ = 640
# 백엔드 DETECT_MIN_CONF(0.3)보다 낮게. 0.25~0.3 박스는 원천에만 남음
PREDICT_CONF = 0.25
NMS_IOU = 0.7

# 이물 종류 대응표 (backend inspections/services.py의 CLASS_NAMES와 같은 글자)
# 모델 안의 names는 한글이라 응답에는 이 영어 이름을 씀
CLASS_NAMES = {
    0: "leaf_paper",
    1: "plastic_stone_metal",
    2: "twig",
    3: "insect",
    4: "rubber_glove",
    5: "disease_browning",
    6: "green_onion_pepper",
}


def load_model():
    """
    가중치 파일을 읽고 Class 번호가 0~6인지 확인
    파일이 없거나 번호가 다르면 None (서버는 켜지고 /health가 503)
    """
    if not MODEL_PATH.is_file():
        log_event(
            logger,
            "model.load_failed",
            logging.ERROR,
            file=MODEL_PATH,
            error="가중치 파일 없음",
        )
        return None
    from ultralytics import YOLO  # torch까지 불러오므로 파일이 있을 때만

    loaded = YOLO(str(MODEL_PATH))
    if sorted(loaded.names) != sorted(CLASS_NAMES):
        log_event(
            logger,
            "model.load_failed",
            logging.ERROR,
            file=MODEL_PATH,
            class_ids=sorted(loaded.names),
            error="Class 번호가 0~6이 아님",
        )
        return None
    return loaded


def warm_up(loaded):
    """
    첫 추론은 몇 초 걸려서, 서버를 켤 때 빈 사진으로 한 번 미리 추론 (걸린 ms를 돌려줌)
    """
    started = time.perf_counter()
    loaded.predict(
        np.zeros((IMGSZ, IMGSZ, 3), dtype=np.uint8), imgsz=IMGSZ, verbose=False
    )
    return int((time.perf_counter() - started) * 1000)


# 이 파일을 처음 import할 때(서버가 켜질 때) 한 번만 읽음
model = load_model()
