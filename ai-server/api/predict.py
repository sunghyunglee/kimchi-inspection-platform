"""
AI 서버 주소 2개 (설계 12 문서 10.1): GET /health, POST /predict/image
요청을 받아 확인하고 services를 불러 결과를 JSON으로 돌려준다. 판정 · 저장은 Django가 한다
"""

import logging
import time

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


def error_response(status_code, error, detail):
    # 오류 본문 약속 (설계 12 문서 10.1): {"error": "코드", "detail": "설명"}
    return JSONResponse(
        status_code=status_code, content={"error": error, "detail": detail}
    )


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
    사진 1장 추론. 폼 4칸은 로그로 요청을 찾는 데만 씀 (frame_ref를 파일 경로로 쓰지 않음)
    """
    model = yolo_model.model
    if model is None:
        return error_response(503, "model_not_loaded", "모델을 읽지 못했습니다")
    started = time.perf_counter()
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        return error_response(400, "image_too_large", "사진이 20MB보다 큽니다")
    try:
        # 사진 읽기 · 추론 · 흐림 판단 중 예외는 모두 약속한 오류 본문으로 (설계 12 문서 10.1)
        image = read_image(data)
        if image is None:
            return error_response(400, "invalid_image", "사진을 읽을 수 없습니다")
        detections = detect(model, image)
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
        return error_response(500, "inference_error", "추론 중 오류가 났습니다")
    elapsed_ms = int((time.perf_counter() - started) * 1000)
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
