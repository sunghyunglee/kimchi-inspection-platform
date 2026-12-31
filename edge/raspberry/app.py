"""
라즈베리파이 신호등 (Python 기본 기능만, Pi에 설치할 것 없음)
- 1초마다 PC Django의 신호등 API(GET /api/v1/signal/status/, 읽기만)를 읽음
  Pi 안 127.0.0.1:18000 = SSH 터널(tunnel.sh)로 PC의 Django port-forward 18000
- 웹 화면 127.0.0.1:8080: 초록 · 빨강 두 불, 항목 이름, [켜짐 확인] · [꺼짐 확인] 버튼
  PC 브라우저는 같은 터널로 http://127.0.0.1:18080
- 판단은 check_rules.py. 터미널에는 확인 시작 · 항목 결과만 한 줄씩 (키 · 주소는 찍지 않음)
사용 (Pi): cd ~/kimchi-signal && python3 -u app.py   (같은 폴더의 signal.key를 읽음, PC의 send.sh가 씀)
"""

import argparse
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from check_rules import MODE_NAMES, Check, clock

HERE = Path(__file__).resolve().parent
KEY_FILE = HERE / "signal.key"
STATUS_PATH = "/api/v1/signal/status/"
POLL_SEC = 1  # 서버를 읽는 간격
TIMEOUT_SEC = 3  # 한 번 읽을 때 기다리는 시간
BUTTONS = {"/api/check/on": "on", "/api/check/off": "off"}


class State:
    """
    읽기 스레드와 화면 요청이 같이 쓰는 값 (lock으로 하나씩)
    """

    def __init__(self):
        self.lock = threading.Lock()
        self.check = None  # 지금(또는 마지막) 확인
        self.connection = {"ok": False, "text": "아직 읽기 전", "server_now": "-"}

    def snapshot(self):
        now = time.monotonic()
        with self.lock:
            return {
                "connection": dict(self.connection),
                "check": self.check.to_dict(now) if self.check else None,
            }

    def start(self, mode):
        with self.lock:
            self.check = Check(mode, time.monotonic())
        print(f"{self.connection['server_now']} [{MODE_NAMES[mode]}] 시작", flush=True)


def read_key():
    if not KEY_FILE.is_file():
        raise SystemExit(
            f"멈춤: {KEY_FILE.name} 없음 (PC에서 edge/raspberry/send.sh로 보냄)"
        )
    key = KEY_FILE.read_text(encoding="utf-8").strip()
    if not key:
        raise SystemExit(f"멈춤: {KEY_FILE.name}가 비어 있음")
    return key


def fetch(server, key, job_id):
    """
    신호등 API 한 번. 붙잡은 검사 요청이 있으면 ?job=번호로 그 요청을 받음
    """
    url = server + STATUS_PATH + (f"?job={job_id}" if job_id else "")
    request = urllib.request.Request(
        url, headers={"X-Signal-Key": key, "Accept": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SEC) as response:
        return json.load(response)


def poll_forever(state, server, key):
    while True:
        sent = time.monotonic()
        with state.lock:
            job_id = state.check.job_id if state.check else None
        data = None
        try:
            data = fetch(server, key, job_id)
            text = "연결됨"
        except urllib.error.HTTPError as error:
            text = (
                "신호등 키가 맞지 않음"
                if error.code == 403
                else f"서버 응답 {error.code}"
            )
        except (urllib.error.URLError, OSError, ValueError):
            text = "연결 안 됨 (터널 · port-forward · Django 확인)"
        lines = []
        with state.lock:
            server_now = clock(data["now"]) if data else state.connection["server_now"]
            state.connection = {
                "ok": data is not None,
                "text": text,
                "server_now": server_now,
            }
            if state.check:
                lines = state.check.update(data, sent, time.monotonic())
        for line in lines:
            print(f"{server_now} {line}", flush=True)
        time.sleep(max(0, POLL_SEC - (time.monotonic() - sent)))


class Handler(BaseHTTPRequestHandler):
    state = None

    def do_GET(self):
        if self.path == "/":
            body = (HERE / "index.html").read_bytes()
            self.reply(200, body, "text/html; charset=utf-8")
        elif self.path == "/api/state":
            self.reply_json(self.state.snapshot())
        else:
            self.reply(404, b"not found", "text/plain; charset=utf-8")

    def do_POST(self):
        mode = BUTTONS.get(self.path)
        # 버튼은 이 화면에서만: 다른 사이트의 폼이 보낼 수 없는 머리글을 요구
        if mode is None or self.headers.get("X-Signal-Button") != "1":
            self.reply(404, b"not found", "text/plain; charset=utf-8")
            return
        self.state.start(mode)
        self.reply_json(self.state.snapshot())

    def reply_json(self, value):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.reply(200, body, "application/json; charset=utf-8")

    def reply(self, code, body, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        # 화면이 1초마다 묻는 줄은 찍지 않음 (확인 결과만 출력)
        pass


def main():
    parser = argparse.ArgumentParser(description="라즈베리파이 신호등")
    parser.add_argument("--server", default="http://127.0.0.1:18000")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    key = read_key()
    state = State()
    Handler.state = state
    threading.Thread(
        target=poll_forever, args=(state, args.server, key), daemon=True
    ).start()
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(
        f"신호등 켜짐: 화면 http://127.0.0.1:{args.port} (PC는 터널로 18080), 끄기 Ctrl+C",
        flush=True,
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("신호등 끔", flush=True)


if __name__ == "__main__":
    main()
