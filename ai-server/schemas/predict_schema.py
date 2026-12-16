"""
AI 서버 응답 모양 (설계 12 문서 10.1 약속). Swagger(/docs)에 이 모양이 그대로 보인다
요청은 사진 + 폼 4칸(multipart)이라 api/predict.py에서 File · Form으로 받는다
"""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"]
    model_key: str


class ErrorResponse(BaseModel):
    error: str
    detail: str


class Detection(BaseModel):
    class_id: int
    class_name: str
    box_confidence: float
    bbox: list[float]  # 원본 사진 픽셀 [x1, y1, x2, y2]


class PredictResponse(BaseModel):
    model_key: str
    detections: list[Detection]
    frame_quality: Literal["ok", "blur"]
    elapsed_ms: int
