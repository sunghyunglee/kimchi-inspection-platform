"""
AI 서버 응답 모양 (설계 12 문서 10.1 약속). Swagger(/docs)에 이 모양이 그대로 보인다
"""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"]
    model_key: str


class ErrorResponse(BaseModel):
    error: str
    detail: str
