"""
AI 서버(FastAPI) 호출 1회와 개발용 Mock 응답
호출만 맡고, 재시도 · 원천 저장 · 판정은 inspections/services.py가 함
"""

import copy
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime

import requests
from django.conf import settings
from django.utils import timezone

# 응답 약속(12 문서 10.1)대로 AI 서버가 만드는 필드만 담은 고정 응답 (AI_USE_MOCK=True일 때 사용)
# max_confidence·predicted_label은 백엔드가 계산하므로 넣지 않음
MOCK_RESPONSE = {
    "model_key": "mock",
    "detections": [],
    "frame_quality": "ok",
    "elapsed_ms": 0,
}

# Mock 시각표 (settings.AI_MOCK_SCHEDULE): 촬영 시각(한국 시간)에 따라 고정 응답 대신 다른 결과를 냄
# 화면에서 판정불가·불량·AI 실패 줄을 보기 위한 개발용. 판정은 Mock이 하지 않고 판정 규칙(judge)이 함
MOCK_KINDS = ("ok", "ng", "unknown", "blur", "timeout")
# 시각표의 ng·unknown 박스 (이물 종류·좌표는 고정, 신뢰도는 판정 기준값에서 계산)
MOCK_BOX = {
    "class_id": 1,
    "class_name": "plastic_stone_metal",
    "bbox": [120, 80, 220, 160],
}
# DB가 글자에 넣지 못하는 문자: NUL과 짝 없는 서로게이트 (PostgreSQL jsonb · text가 거절)
UNSTORABLE_CHARS = re.compile("[\x00\ud800-\udfff]")


@dataclass
class PredictResult:
    """
    AI 호출 1회의 결과. 응답을 받았으면 상태 코드와 본문, 못 받았으면 둘 다 None
    error = 실패 이유 글자 (HTTP 200이면 빈 글자). 검사 실패 메시지에 모아 씀
    """

    http_status: int | None = None
    response_payload: dict | list | str | None = None
    error: str = ""


def call_predict(frame_path, form_fields):
    """
    FastAPI POST /predict/image 1회 호출 (12 문서 10.1)
    응답을 받으면 상태 코드와 본문을 그대로, 타임아웃·연결 실패·그 밖의 요청 오류면 둘 다 None
    """
    if settings.AI_USE_MOCK:
        return mock_predict(form_fields)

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
    except requests.RequestException:
        # 본문을 받다 끊김 등 그 밖의 requests 예외도 응답 없음으로 돌려줌 (PL-02 재시도)
        return PredictResult(error="request error")

    try:
        payload = read_json(response)
    except ValueError:
        # JSON이 아닌 본문, DB에 넣을 수 없는 값이 든 JSON도 원천에 글자로 남김 (R1-01)
        # 글자 속 NUL은 DB가 받지 못하므로 \u0000 여섯 글자로 바꿈
        payload = response.text.replace("\x00", "\\u0000")
    error = "" if response.status_code == 200 else f"HTTP {response.status_code}"
    return PredictResult(
        http_status=response.status_code, response_payload=payload, error=error
    )


def read_json(response):
    """
    응답 본문을 JSON으로 읽음. DB(PostgreSQL jsonb)에 넣을 수 없는 값이 있으면 ValueError (R1-01)
    - NaN · Infinity · -Infinity, 너무 커서 무한대가 되는 수 (1e400 등)
    - 글자(객체 키 포함) 속 NUL(\\u0000) · 짝 없는 서로게이트(\\ud800 등)
    """
    payload = response.json(parse_constant=reject_constant, parse_float=finite_float)
    if any(UNSTORABLE_CHARS.search(text) for text in iter_texts(payload)):
        raise ValueError("NUL or lone surrogate")
    return payload


def reject_constant(name):
    raise ValueError(f"non-standard number: {name}")


def finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"number too large: {text}")
    return value


def iter_texts(value):
    """JSON 값 속 모든 글자 (객체 키 포함)"""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from iter_texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_texts(item)


def mock_predict(form_fields):
    """
    FastAPI 대신 응답 약속(12 문서 10.1) 모양 그대로 만든 응답. 시각표에 없는 시각은 고정 응답(검출 없음)
    - ng: 신뢰도가 NG 기준(NG_CONF) 이상인 박스 1개
    - unknown: 신뢰도가 저장 기준(DETECT_MIN_CONF)과 NG 기준 사이인 박스 1개
    - blur: 흐린 사진 (frame_quality blur)
    - timeout: 응답 없음 → 4번 시도(재시도 3번) 뒤 FAILED, 원천 4줄 (TC-04)
    """
    kind = mock_kind(form_fields["captured_at"])
    if kind == "timeout":
        return PredictResult(error="timeout")
    payload = copy.deepcopy(MOCK_RESPONSE)
    if kind == "ng":
        payload["detections"] = [mock_box((settings.NG_CONF + 1) / 2)]
    elif kind == "unknown":
        payload["detections"] = [
            mock_box((settings.DETECT_MIN_CONF + settings.NG_CONF) / 2)
        ]
    elif kind == "blur":
        payload["frame_quality"] = "blur"
    return PredictResult(http_status=200, response_payload=payload)


def mock_box(confidence):
    return {**MOCK_BOX, "box_confidence": confidence}


def mock_kind(captured_at):
    """
    촬영 시각(form_fields의 UTC 문자열)을 한국 시간 하루 중 분으로 바꿔 시각표에서 찾음
    시각표에 없으면 ok, 겹치면 앞에 적은 것
    """
    moment = datetime.strptime(captured_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    local = timezone.localtime(moment)
    minute = local.hour * 60 + local.minute
    for start, end, kind in parse_mock_schedule(settings.AI_MOCK_SCHEDULE):
        if start <= minute < end:
            return kind
    return "ok"


def parse_mock_schedule(text):
    """
    "10:15=unknown,11:10-11:12=timeout" → [(615, 616, "unknown"), (670, 672, "timeout")]
    숫자는 하루 중 분. HH:MM은 그 1분, HH:MM-HH:MM은 시작 분부터 끝 분 전까지
    (simulate_line --pause·--gap과 같은 규칙). 형식이 틀리면 ValueError
    """
    schedule = []
    for entry in filter(None, (part.strip() for part in text.split(","))):
        when, _, kind = entry.partition("=")
        start_text, _, end_text = when.partition("-")
        try:
            start = to_minute(start_text)
            end = to_minute(end_text) if end_text else start + 1
        except ValueError:
            raise ValueError(
                f"시각은 HH:MM 또는 HH:MM-HH:MM으로 적어야 함: {entry}"
            ) from None
        if end <= start:
            raise ValueError(f"끝 시각이 시작 시각보다 늦어야 함: {entry}")
        kind = kind.strip()
        if kind not in MOCK_KINDS:
            raise ValueError(f"종류는 {', '.join(MOCK_KINDS)} 중 하나: {entry}")
        schedule.append((start, end, kind))
    return schedule


def to_minute(text):
    moment = datetime.strptime(text.strip(), "%H:%M")
    return moment.hour * 60 + moment.minute
