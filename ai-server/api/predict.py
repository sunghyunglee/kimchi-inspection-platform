"""
AI 서버 주소 (설계 12 문서 10.1): GET /health
요청을 받아 확인하고 결과를 JSON으로 돌려준다. 판정 · 저장은 Django가 한다
"""

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from models import yolo_model
from schemas.predict_schema import ErrorResponse, HealthResponse

router = APIRouter(tags=["predict"])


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
