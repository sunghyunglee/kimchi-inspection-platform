"""
AI 서버 시작점: 앱을 만들고 주소(api/predict.py)를 연결한다
실행 (ai-server 폴더에서): uvicorn main:app --host 127.0.0.1 --port 8001
"""

import logging
from contextlib import asynccontextmanager

from logs import log_event, setup_logging

# 로그 설정을 다른 import보다 먼저: 모델이 import 때 읽혀서(models/yolo_model.py) 그 로그도 같은 모양으로
setup_logging()

from api.predict import error_response
from api.predict import router as predict_router
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from models import yolo_model

logger = logging.getLogger("ai-server")


@asynccontextmanager
async def lifespan(app):
    # 모델은 import 때 읽혀 있음. 여기서는 미리 추론 1회만 (첫 요청이 5초를 넘지 않게)
    if yolo_model.model is None:
        log_event(
            logger,
            "model.missing",
            logging.ERROR,
            file=yolo_model.MODEL_PATH,
            error="모델 없음, /health 503",
        )
    else:
        warmup_ms = yolo_model.warm_up(yolo_model.model)
        # 켤 때 미리 추론 1회에 걸린 시간
        log_event(
            logger,
            "model.ready",
            model_key=yolo_model.MODEL_KEY,
            file=yolo_model.MODEL_PATH.name,
            duration_ms=warmup_ms,
        )
    yield


app = FastAPI(title="김치 이물 검출 AI 서버", lifespan=lifespan)
app.include_router(predict_router)


@app.exception_handler(RequestValidationError)
def on_validation_error(request, exc):
    # FastAPI 기본 422 본문 대신 오류 본문 약속 모양으로
    fields = sorted({str(e["loc"][-1]) for e in exc.errors()})
    return error_response(
        422, "invalid_request", f"요청 형식 오류: {', '.join(fields)}"
    )
