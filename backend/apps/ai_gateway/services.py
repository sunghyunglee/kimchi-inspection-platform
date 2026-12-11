import copy
from dataclasses import dataclass

import requests
from django.conf import settings

# 응답 약속(12 문서 10.1)대로 AI 서버가 만드는 필드만 담은 고정 응답 (FastAPI 연결 전까지 사용)
# max_confidence·predicted_label은 백엔드가 계산하므로 넣지 않음
MOCK_RESPONSE = {
    "model_key": "mock",
    "detections": [],
    "frame_quality": "ok",
    "elapsed_ms": 0,
}


@dataclass
class PredictResult:
    http_status: int | None = None
    response_payload: dict | list | str | None = None
    error: str = ""


def call_predict(frame_path, form_fields):
    """
    FastAPI POST /predict/image 1회 호출 (12 문서 10.1)
    응답을 받으면 상태 코드와 본문을 그대로, 타임아웃·연결 실패면 둘 다 None
    """
    if settings.AI_USE_MOCK:
        return PredictResult(
            http_status=200, response_payload=copy.deepcopy(MOCK_RESPONSE)
        )

    url = f"{settings.AI_SERVER_URL}/predict/image"
    try:
        with open(frame_path, "rb") as frame:
            response = requests.post(
                url,
                files={"file": (frame_path.name, frame, "image/jpeg")},
                data=form_fields,
                timeout=settings.AI_TIMEOUT_SEC,
            )
    except requests.Timeout:
        return PredictResult(error="timeout")
    except requests.ConnectionError:
        return PredictResult(error="connection error")

    try:
        payload = response.json()
    except ValueError:
        # JSON이 아닌 본문도 원천에 그대로 남김
        payload = response.text
    error = "" if response.status_code == 200 else f"HTTP {response.status_code}"
    return PredictResult(
        http_status=response.status_code, response_payload=payload, error=error
    )
