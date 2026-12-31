"""
라즈베리파이 신호등의 확인 규칙: 켜짐 확인 7 · 꺼짐 확인 3을 순서대로 하나씩
- 확인되면 초록 2초 뒤 다음 항목, 정한 시간 안에 확인되지 않으면 그 항목에서 빨강으로 멈춤
- 모두 확인되면 초록 10초 뒤 끔 (초록이 쓸데없이 켜져 있지 않게), 빨강은 다시 확인할 때까지 켜 둠
- 기준 시각 = [확인]을 누른 뒤 처음 받은 서버 시각. 감시 카메라 · 사진 · 검사 요청은 그 뒤에 새로 생긴 값만 인정,
  검사 시작 · 검사 종료 · 남은 일은 지금 상태로 판단 (13:00 재가동처럼 세션이 이미 열려 있어도 통과)
- 서버 시각끼리만 비교하고 Pi 시계는 비교하지 않음. 기다린 시간은 Pi의 time.monotonic()으로 셈
화면 · 네트워크 없이 값만 받아 판단 (app.py가 1초마다 update를 부름, test_check_rules.py로 확인)
"""

from datetime import datetime

GREEN_HOLD_SEC = 2  # 항목 하나가 확인되면 초록을 켜 두는 시간
DONE_HOLD_SEC = 10  # 모두 확인된 뒤 초록을 켜 두는 시간, 그 뒤 끔
NO_RESPONSE_SEC = (
    10  # 서버 응답이 이만큼 없으면 지금 항목 빨강 (터널 · port-forward · Django)
)
DEFAULT_INTERVAL_SEC = 60  # 세션의 검사 간격을 모를 때

ITEMS = {
    "on": [
        ("platform", "플랫폼"),
        ("monitor", "감시 카메라"),
        ("session", "검사 시작"),
        ("photo", "검사 카메라"),
        ("job", "검사 요청"),
        ("worker", "Worker"),
        ("ai", "Jetson AI"),
    ],
    "off": [
        ("ended", "검사 종료"),
        ("photo_stop", "사진 멈춤"),
        ("remaining", "남은 일 0"),
    ],
}
MODE_NAMES = {"on": "켜짐 확인", "off": "꺼짐 확인"}


def wait_sec(key, interval_sec):
    """
    항목마다 기다리는 시간(초). 검사 카메라 · 사진 멈춤은 검사 간격에 맞춰 늘어남
    """
    return {
        "platform": NO_RESPONSE_SEC,
        "monitor": 30,  # 감시 카메라 끊김 경보 기준과 같음
        "session": 300,  # 작업자가 [검사 시작]을 누를 때까지
        "photo": interval_sec * 2,
        "job": 30,  # Beat가 5초마다 접수
        "worker": 30,
        "ai": 60,  # AI 5초 제한과 다시 시도 시간
        "ended": 300,  # 작업자가 종료 보고를 적고 [검사 종료]를 누를 때까지
        # 종료 뒤 이만큼 사진이 없으면 초록 (이미 지났으면 바로)
        "photo_stop": interval_sec + 10,
        "remaining": 10,
    }[key]


def parse_time(value):
    """
    서버가 준 시각 글자(ISO 8601, +09:00)를 datetime으로. 없으면 None
    """
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def clock(value):
    """
    화면 · 출력용 서버 시각 HH:MM:SS
    """
    moment = parse_time(value) if isinstance(value, str) else value
    return moment.strftime("%H:%M:%S") if moment else "-"


class Check:
    """
    확인 한 번 ([켜짐 확인] 또는 [꺼짐 확인]을 누를 때마다 새로 만듦)
    update(data, sent, now): data = 서버 응답(dict, 실패면 None), sent = 그 요청을 보낸 Pi 시각,
    now = 지금 Pi 시각 (둘 다 time.monotonic()). 바뀐 항목이 있으면 출력할 줄을 돌려줌
    """

    def __init__(self, mode, now):
        self.mode = mode
        self.items = [
            {"key": key, "name": name, "state": "wait", "note": ""}
            for key, name in ITEMS[mode]
        ]
        self.index = 0
        self.pressed = now  # 누른 시각: 이 뒤에 보낸 요청의 응답만 씀
        self.item_started = now  # 지금 항목을 보기 시작한 시각 (기다리는 시간 계산)
        self.last_response = now  # 마지막으로 응답을 받은 시각
        self.hold_until = None  # 초록 2초가 끝나는 시각
        self.result = None  # None = 확인 중, "green" = 모두 확인, "red" = 멈춤
        self.finished = None
        self.t0 = None  # 기준 시각 (서버)
        self.base = None  # 사진 · 요청 기준 = 기준 시각과 세션 시작 중 늦은 것
        self.interval_sec = DEFAULT_INTERVAL_SEC
        self.job_id = None  # 켜짐 5번에서 붙잡은 검사 요청 (6 · 7번은 이 요청만 봄)
        self.ended_at = None  # 꺼짐 확인: 세션이 끝난 시각 (서버)
        self.items[0]["state"] = "checking"

    @property
    def current(self):
        return self.items[self.index] if self.result is None else None

    def lamp(self, now):
        """
        불 두 개 중 지금 켤 것: green · red · off
        """
        if self.result == "red":
            return "red"
        if self.result == "green":
            return "green" if now < self.finished + DONE_HOLD_SEC else "off"
        if self.hold_until is not None:
            return "green"
        return "off"

    def update(self, data, sent, now):
        lines = []
        if self.result is not None:
            return lines
        if data is not None and sent >= self.pressed:
            self.last_response = now
            if self.t0 is None:
                self.t0 = parse_time(data["now"])
        else:
            data = None
        if self.hold_until is not None:
            if now < self.hold_until:
                return lines
            self.hold_until = None
            self.index += 1
            self.item_started = now
            self.items[self.index]["state"] = "checking"
        item = self.items[self.index]
        ok, red_note, wait_note = False, "", ""
        if data is not None:
            ok, red_note, wait_note = self.judge(item["key"], data, now)
            item["note"] = wait_note
        waited = now - self.item_started
        if red_note:
            self.stop(item, red_note, lines)
        elif ok:
            self.confirm(item, now, lines)
        elif now - self.last_response >= NO_RESPONSE_SEC:
            self.stop(item, f"플랫폼 응답 없음 ({NO_RESPONSE_SEC}초)", lines)
        elif waited >= wait_sec(item["key"], self.interval_sec):
            limit = wait_sec(item["key"], self.interval_sec)
            self.stop(item, f"{limit}초 안에 확인 안 됨. {wait_note}".strip(), lines)
        return lines

    def confirm(self, item, now, lines):
        item["state"] = "green"
        lines.append(self.line(item, "초록", item["note"]))
        if self.index == len(self.items) - 1:
            self.result = "green"
            self.finished = now
            lines.append(f"[{MODE_NAMES[self.mode]}] 모두 확인")
        else:
            self.hold_until = now + GREEN_HOLD_SEC

    def stop(self, item, note, lines):
        item["state"] = "red"
        item["note"] = note
        self.result = "red"
        lines.append(self.line(item, "빨강", note))

    def line(self, item, color, note):
        text = f"[{MODE_NAMES[self.mode]}] {self.index + 1}/{len(self.items)} {item['name']} {color}"
        return f"{text}: {note}" if note else text

    def judge(self, key, data, now):
        """
        지금 항목 하나를 서버 값으로 판단: (확인됨, 바로 빨강 사유, 화면에 보일 상태)
        """
        session = data.get("session")
        job = data.get("job")
        frame_at = parse_time(data.get("frame_at"))
        if key == "platform":
            return True, "", f"기준 시각 {clock(self.t0)}"
        if key == "monitor":
            monitor = data.get("monitor")
            if monitor is None:
                return False, "", "사용 중 감시 카메라 없음"
            seen = parse_time(monitor["last_seen_at"])
            if seen and seen >= self.t0:
                return True, "", f"수신 {clock(seen)}"
            return False, "", f"마지막 수신 {clock(seen)}, 새 값을 기다림"
        if key == "session":
            if session and session["status"] == "RUNNING":
                started = parse_time(session["started_at"])
                self.base = max(self.t0, started)
                self.interval_sec = session["interval_sec"]
                return True, "", f"가동 중 ({clock(started)} 시작)"
            return False, "", "[검사 시작]을 기다림"
        if key == "photo":
            if frame_at and frame_at >= self.base:
                return True, "", f"사진 {clock(frame_at)}"
            return False, "", f"마지막 사진 {clock(frame_at)}, 새 사진을 기다림"
        if key == "job":
            if job and parse_time(job["captured_at"]) >= self.base:
                self.job_id = job["id"]
                return True, "", f"요청 {job['id']}번 ({clock(job['created_at'])} 생성)"
            return False, "", "새 사진의 검사 요청을 기다림"
        if key in ("worker", "ai"):
            if job is None or job["id"] != self.job_id:
                return False, "", f"요청 {self.job_id}번을 다시 읽는 중"
            if key == "worker":
                if job["started_at"]:
                    return (
                        True,
                        "",
                        f"요청 {job['id']}번 {clock(job['started_at'])} 시작",
                    )
                return False, "", f"요청 {job['id']}번 시작을 기다림"
            if job["status"] == "SUCCESS":
                return True, "", f"요청 {job['id']}번 {clock(job['finished_at'])} 완료"
            if job["status"] == "FAILED":
                return False, f"요청 {job['id']}번 검사 실패", ""
            return False, "", f"요청 {job['id']}번 검사 중"
        if key == "ended":
            if session is None or session["status"] != "RUNNING":
                self.ended_at = parse_time(session["ended_at"]) if session else None
                if session:
                    self.interval_sec = session["interval_sec"]
                return True, "", f"종료 {clock(self.ended_at)}"
            return False, "", "[검사 종료]를 기다림"
        if key == "photo_stop":
            since = self.ended_at or self.t0
            if frame_at and frame_at > since:
                return False, f"종료 뒤 사진 {clock(frame_at)}", ""
            limit = wait_sec(key, self.interval_sec)
            if self.ended_at:
                # 서버 시각끼리: 종료한 지 이미 limit초가 지났으면 바로 초록
                watched = (parse_time(data["now"]) - self.ended_at).total_seconds()
            else:
                watched = now - self.item_started
            if watched >= limit:
                return True, "", f"{limit}초 동안 새 사진 없음"
            return False, "", f"새 사진이 없는지 지켜보는 중 ({int(watched)}/{limit}초)"
        if key == "remaining":
            alerts, reviews = data["open_alerts"], data["pending_reviews"]
            if alerts == 0 and reviews == 0:
                return True, "", "열린 경보 0 · 재검수 대기 0"
            return False, "", f"열린 경보 {alerts} · 재검수 대기 {reviews}"
        raise ValueError(key)

    def to_dict(self, now):
        """
        화면(index.html)에 줄 값
        """
        return {
            "mode": self.mode,
            "title": MODE_NAMES[self.mode],
            "lamp": self.lamp(now),
            "result": self.result,
            "t0": clock(self.t0),
            "items": self.items,
        }
