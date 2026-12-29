"""
AI 서버 주소 2개 (설계 12 문서 10.1): GET /health, POST /predict/image
요청을 받아 확인하고 services를 불러 결과를 JSON으로 돌려준다. 판정 · 저장은 Django가 한다
추론 1건마다 지표 M05 · M07을 남김 (metrics.py). 시험 스위치 2개는 모니터링 실험 때만 켬
"""

import logging
import os
import random
import time

import metrics
from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import JSONResponse
from logs import log_event
from models import yolo_model
from schemas.predict_schema import ErrorResponse, HealthResponse, PredictResponse
from services.predict_service import detect, frame_quality, read_image

logger = logging.getLogger("ai-server")

router = APIRouter(tags=["predict"])

# 사진 1장 크기 한도 20MB (넘으면 400 image_too_large)
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def read_test_switches(environ=os.environ):
    """
    시험 스위치 2개 (모니터링 실험, 참고 자료 12-5의 delay_ms · force_error와 같은 일). 없거나 0이면 꺼짐
    - AI_TEST_DELAY_MS: 추론 전에 일부러 기다리는 시간(밀리초, 0~5000) → AI 서버 느려짐
    - AI_TEST_ERROR_RATE: 일부러 503 test_error로 답하는 비율(0~1, 0.3 = 30%) → AI 오류 잦아짐
    값이 틀리면 AI 서버가 켜지지 않게 오류 (모르는 사이 시험 값으로 도는 일이 없게)
    """
    delay_ms = int(environ.get("AI_TEST_DELAY_MS") or 0)
    error_rate = float(environ.get("AI_TEST_ERROR_RATE") or 0)
    if not 0 <= delay_ms <= 5000:
        raise ValueError(f"AI_TEST_DELAY_MS는 0~5000 (밀리초): {delay_ms}")
    if not 0 <= error_rate <= 1:
        raise ValueError(f"AI_TEST_ERROR_RATE는 0~1 (비율): {error_rate}")
    return delay_ms, error_rate


# 켤 때 1번 읽음 (compose.override.yaml이 맨 위 .env 값을 넘겨 줌). 바꾸려면 AI 서버를 다시 만듦
TEST_DELAY_MS, TEST_ERROR_RATE = read_test_switches()


def error_response(status_code, error, detail):
    # 오류 본문 약속 (설계 12 문서 10.1): {"error": "코드", "detail": "설명"}
    return JSONResponse(
        status_code=status_code, content={"error": error, "detail": detail}
    )


def predict_error(status_code, error, detail):
    # /predict/image 오류 응답 + M07에 오류 코드로 1건
    metrics.record_result(error)
    return error_response(status_code, error, detail)


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={503: {"model": ErrorResponse}},
)
def health():
    # 모델을 읽었으면 ok와 model_key, 못 읽었으면 503
    if yolo_model.model is None:
        return error_response(503, "model_not_loaded", "모델을 읽지 못했습니다")
    return {"status": "ok", "model_key": yolo_model.MODEL_KEY}


@router.post(
    "/predict/image",
    response_model=PredictResponse,
    responses={
        400: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def predict_image(
    file: UploadFile = File(...),
    request_key: str = Form(...),
    device_code: str = Form(...),
    frame_ref: str = Form(...),
    captured_at: str = Form(...),
):
    """
    사진 1장 추론. 폼 4칸은 추론에 쓰지 않음 (frame_ref를 파일 경로로 쓰지 않음)
    request_key · device_code는 로그로 요청을 찾는 데 쓰고, frame_ref · captured_at은 받기만 함
    """
    model = yolo_model.model
    if model is None:
        return predict_error(503, "model_not_loaded", "모델을 읽지 못했습니다")
    # 시험 스위치 (꺼져 있으면 지나감). 기다린 시간은 M05 ai_delay, 꺼져 있으면 0으로 남김 (자료와 같음)
    delay_started = time.perf_counter()
    if TEST_DELAY_MS:
        time.sleep(TEST_DELAY_MS / 1000)
    metrics.record_stage("ai_delay", time.perf_counter() - delay_started)
    if TEST_ERROR_RATE and random.random() < TEST_ERROR_RATE:
        log_event(
            logger,
            "predict.test_error",
            logging.WARNING,
            request_key=request_key,
            device_code=device_code,
            error="시험 스위치 AI_TEST_ERROR_RATE",
        )
        return predict_error(503, "test_error", "시험 스위치로 낸 오류입니다")
    # 여기부터 실제 처리 시간 (응답 elapsed_ms · M05 ai_pipeline, 시험 지연은 빠짐)
    started = time.perf_counter()
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        return predict_error(400, "image_too_large", "사진이 20MB보다 큽니다")
    try:
        # 사진 읽기 · 추론 · 흐림 판단 중 예외는 모두 약속한 오류 본문으로 (설계 12 문서 10.1)
        image = read_image(data)
        if image is None:
            return predict_error(400, "invalid_image", "사진을 읽을 수 없습니다")
        detections = detect(model, image, request_key)
        quality = frame_quality(data)
    except Exception:
        log_event(
            logger,
            "predict.error",
            logging.ERROR,
            exc_info=True,
            request_key=request_key,
            device_code=device_code,
        )
        return predict_error(500, "inference_error", "추론 중 오류가 났습니다")
    elapsed = time.perf_counter() - started
    elapsed_ms = int(elapsed * 1000)
    metrics.record_stage("ai_pipeline", elapsed)
    metrics.record_result("success")
    # 요청마다 1줄: 받은 사진 읽기 · 추론 · 흐림 판단까지 걸린 시간 (응답의 elapsed_ms와 같은 값)
    log_event(
        logger,
        "predict.done",
        request_key=request_key,
        device_code=device_code,
        detect_count=len(detections),
        frame_quality=quality,
        duration_ms=elapsed_ms,
    )
    return {
        "model_key": yolo_model.MODEL_KEY,
        "detections": detections,
        "frame_quality": quality,
        "elapsed_ms": elapsed_ms,
    }
