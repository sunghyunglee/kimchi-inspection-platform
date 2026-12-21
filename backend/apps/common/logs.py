"""
로그 공통 형식 (12 문서 473행): 로그 1건 = JSON 1줄
한 줄 = time · level · component · event + 그 일의 값(job_id · request_key · status · duration_ms · error 등)
같은 검사 요청은 request_key로 Django · AI 서버 로그를 이어 찾는다 (백엔드 줄에는 job_id도 있음)
비밀번호 · 토큰 · 사진 내용은 넣지 않는다. ai-server/logs.py도 같은 모양
"""

import json
import logging
from datetime import datetime, timedelta, timezone

# 로그를 남긴 프로그램. runserver · 관리 명령은 django
COMPONENT = "django"
# 로그 시각은 한국 시간 (PC · 컨테이너 시간대와 상관없이)
KST = timezone(timedelta(hours=9))


class JsonFormatter(logging.Formatter):
    """
    settings LOGGING이 쓰는 형식: 로그 1건 → JSON 1줄 (한글은 그대로)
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


def log_event(logger, event, level=logging.INFO, exc_info=False, **fields):
    """
    로그 1줄 남기기. event = 일어난 일 이름(예: job.created), fields = 그 일의 값
    exc_info=True면 예외 내용을 error 칸에 넣음. 값이 None인 칸은 뺀다
    """
    fields = {key: value for key, value in fields.items() if value is not None}
    logger.log(
        level, event, exc_info=exc_info, extra={"event": event, "fields": fields}
    )
