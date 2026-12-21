"""
로그 공통 형식 (12 문서 473행): 로그 1건 = JSON 1줄
한 줄 = time · level · component · event + 그 일의 값(request_key · detect_count · duration_ms · error 등)
request_key로 Django 쪽 검사 요청 로그와 이어 찾는다
사진 내용은 넣지 않는다. backend/apps/common/logs.py와 같은 모양 (켜는 setup_logging만 더 있음)
"""

import json
import logging
from datetime import datetime, timedelta, timezone

# 로그를 남긴 프로그램
COMPONENT = "fastapi"
# 로그 시각은 한국 시간 (PC · 컨테이너 시간대와 상관없이)
KST = timezone(timedelta(hours=9))


class JsonFormatter(logging.Formatter):
    """
    로그 1건 → JSON 1줄 (한글은 그대로)
    """

    def format(self, record):
        line = {
            "time": datetime.fromtimestamp(record.created, KST).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "component": COMPONENT,
            "event": getattr(record, "event", record.getMessage()),
        }
        line.update(getattr(record, "fields", {}))
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False, default=to_text)


def to_text(value):
    """
    JSON이 바로 못 쓰는 값: 시각은 한국 시간, 나머지(UUID 등)는 글자
    """
    if isinstance(value, datetime):
        return value.astimezone(KST).isoformat(timespec="seconds")
    return str(value)


def setup_logging():
    """
    켤 때 1번 (main.py): 이 서버의 로그를 JSON 1줄로 터미널에 찍음 (uvicorn 자체 로그는 그대로)
    """
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler])


def log_event(logger, event, level=logging.INFO, exc_info=False, **fields):
    """
    로그 1줄 남기기. event = 일어난 일 이름(예: predict.done), fields = 그 일의 값
    exc_info=True면 예외 내용을 error 칸에 넣음. 값이 None인 칸은 뺀다
    """
    fields = {key: value for key, value in fields.items() if value is not None}
    logger.log(
        level, event, exc_info=exc_info, extra={"event": event, "fields": fields}
    )
