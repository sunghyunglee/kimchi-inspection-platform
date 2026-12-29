"""
YOLO 모델(.onnx)을 서버가 켤 때 한 번만 읽어 두는 곳 (요청마다 읽으면 느림)
학습 · 변환 코드는 여기 없고, PC backend에서 .pt를 바꿔 만든 .onnx 파일만 ONNX Runtime으로 읽는다
(변환: backend 폴더에서 python manage.py export_onnx)
다른 파일은 이 모듈의 model(ONNX Runtime 세션)을 가져다 쓴다
"""

import ast
import logging
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from logs import log_event

logger = logging.getLogger("ai-server")

# 서빙할 모델: 가중치 파일(저장소 · 이미지에 안 넣음)과 그 모델의 이름
# MODEL_KEY는 Django ai_model.model_key와 글자까지 같아야 함
# 모델을 바꾸면 파일 · 이 두 값 · ai_model 새 행을 함께 바꿈
MODEL_PATH = Path(__file__).resolve().parent / "exp6_hsvs04.onnx"
MODEL_KEY = "kimchi-yolo11n-640-tmp1"

# 추론 설정 (학습 · 평가 때와 같은 값, 설계 12 문서 10.1)
IMGSZ = 640
# 백엔드 DETECT_MIN_CONF(0.3)보다 낮게. 0.25~0.3 박스는 원천에만 남음
PREDICT_CONF = 0.25
NMS_IOU = 0.7
# 사진 크기 맞추기 (Ultralytics 추론과 같은 규칙): 긴 변을 640에 맞추고, 모자란 쪽만 32의 배수까지 회색(114)으로 채움
STRIDE = 32
PAD_VALUE = 114
# 사진 1장에서 돌려줄 박스 최대 수 (Ultralytics 기본값)
MAX_DET = 300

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


def read_names(session):
    """
    변환할 때 Ultralytics가 .onnx 안에 적어 둔 Class 이름 ({0: '...', 1: '...', ...})
    없거나 읽을 수 없으면 빈 dict
    """
    text = session.get_modelmeta().custom_metadata_map.get("names", "{}")
    try:
        names = ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return {}
    return names if isinstance(names, dict) else {}


def load_model():
    """
    .onnx 파일을 ONNX Runtime 세션으로 읽고 두 가지를 확인
    - 파일 안 Class 번호가 0~6인지
    - 입력 크기가 자유인지 (dynamic으로 변환한 파일. 640 정사각으로 고정한 파일은 .pt와 점수가 달라짐)
    파일이 없거나, 읽지 못하거나, 확인에 걸리면 None (서버는 켜지고 /health가 503)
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
    try:
        session = ort.InferenceSession(
            str(MODEL_PATH), providers=["CPUExecutionProvider"]
        )
    except Exception as error:
        # 깨졌거나 ONNX가 아닌 파일은 ONNX Runtime이 예외를 냄 (복사하다 끊긴 파일 등)
        log_event(
            logger,
            "model.load_failed",
            logging.ERROR,
            file=MODEL_PATH,
            error=f"가중치 파일을 읽지 못함 ({error})",
        )
        return None
    names = read_names(session)
    if sorted(names) != sorted(CLASS_NAMES):
        log_event(
            logger,
            "model.load_failed",
            logging.ERROR,
            file=MODEL_PATH,
            class_ids=sorted(names),
            error="Class 번호가 0~6이 아님",
        )
        return None
    # 입력 모양 (1, 3, 세로, 가로): 세로 · 가로가 숫자면 크기가 고정된 파일
    input_shape = session.get_inputs()[0].shape
    if isinstance(input_shape[2], int) or isinstance(input_shape[3], int):
        log_event(
            logger,
            "model.load_failed",
            logging.ERROR,
            file=MODEL_PATH,
            input_shape=input_shape,
            error="입력 크기가 고정된 파일 (dynamic으로 다시 변환)",
        )
        return None
    return session


def warm_up(session):
    """
    첫 추론은 오래 걸려서, 서버를 켤 때 빈 사진으로 한 번 미리 추론 (걸린 ms를 돌려줌)
    """
    started = time.perf_counter()
    blank = np.zeros((1, 3, IMGSZ, IMGSZ), dtype=np.float32)
    session.run(None, {session.get_inputs()[0].name: blank})
    return int((time.perf_counter() - started) * 1000)


# 이 파일을 처음 import할 때(서버가 켜질 때) 한 번만 읽음
model = load_model()
