"""
AI 서버 검사: 켜진 AI 서버에 /health와 실제 추론(/predict/image)을 보내 응답을 확인한다
통과하면 종료 코드 0, 하나라도 틀리면 1 (CI는 1이면 실패로 멈추고 아티팩트를 만들지 않음)

검사 사진은 이 파일이 직접 그린다 (800x600 PNG: 회색 바둑판 바탕 + 빨간 네모). 실제 검사 사진은 쓰지 않음
- 기본: 어느 모델이든 /health ok, /predict/image 200, 응답 약속 모양(model_key · detections · frame_quality · elapsed_ms)
- --probe-model: ci/make_probe_model.py로 만든 가짜 모델일 때만. insect 박스가 빨간 네모 자리에 오는지까지 확인
  (색 순서 RGB · 0~1 나누기 · 크기 맞추기 · 박스 되돌리기가 틀리면 박스가 없거나 자리가 어긋남)

실행 (Python 기본 모듈만 씀, 설치 필요 없음)
  python3 ci/probe.py 28001 --probe-model    CI · PC에서 가짜 모델로
  python3 ci/probe.py 8001                   EC2에서 진짜 모델로 (모양만 확인)
"""

import argparse
import json
import struct
import sys
import time
import urllib.error
import urllib.request
import uuid
import zlib
from datetime import datetime, timezone

# 검사 사진: 가로 · 세로, 빨간 네모 자리 [x1, y1, x2, y2] (원본 사진 픽셀)
WIDTH, HEIGHT = 800, 600
RED_BOX = (300, 200, 500, 400)
# 바둑판 한 칸 크기와 두 회색 (흐리지 않은 사진이 되게)
TILE = 16
GRAYS = (90, 170)


def make_png():
    """검사 사진을 PNG 바이트로 (회색 바둑판 + 빨간 네모)"""
    x1, y1, x2, y2 = RED_BOX
    rows = bytearray()
    for y in range(HEIGHT):
        rows.append(0)  # PNG 줄 머리: 필터 없음
        for x in range(WIDTH):
            if x1 <= x < x2 and y1 <= y < y2:
                rows += bytes((255, 0, 0))
            else:
                gray = GRAYS[(x // TILE + y // TILE) % 2]
                rows += bytes((gray, gray, gray))

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)  # 8비트 RGB
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(rows), 6))
        + chunk(b"IEND", b"")
    )


class ProbeError(Exception):
    """검사에서 기대와 다른 것을 찾음"""


def expect(ok, message):
    # assert 대신 씀 (python -O로 돌려도 검사가 빠지지 않게)
    if not ok:
        raise ProbeError(message)


def wait_health(base, wait_sec):
    """/health가 200이 될 때까지 기다림 (켜지는 중이면 연결 거부 · 503). 돌려줌: (본문, 기다린 초)"""
    started = time.time()
    last_error = "응답 없음"
    while time.time() - started < wait_sec:
        try:
            with urllib.request.urlopen(f"{base}/health", timeout=5) as response:
                return json.load(response), time.time() - started
        except urllib.error.HTTPError as error:
            last_error = f"HTTP {error.code} {error.read().decode(errors='replace')}"
        except (urllib.error.URLError, ConnectionError, TimeoutError) as error:
            last_error = str(error)
        time.sleep(1)
    raise ProbeError(f"/health가 {wait_sec}초 안에 200이 아님: {last_error}")


def post_image(base, image):
    """사진 1장 + 폼 4칸(multipart)을 /predict/image로 보냄 (Worker와 같은 모양)"""
    boundary = uuid.uuid4().hex
    fields = {
        "request_key": f"probe-{boundary[:8]}",
        "device_code": "CI-PROBE",
        "frame_ref": "probe.png",
        "captured_at": datetime.now(timezone.utc).isoformat(),
    }
    parts = []
    for name, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode()
        )
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="probe.png"\r\n'
        "Content-Type: image/png\r\n\r\n".encode() + image + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    request = urllib.request.Request(
        f"{base}/predict/image",
        data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode(errors="replace")


def check_shape(body):
    """응답 약속 모양 (ai-server schemas/predict_schema.py)"""
    expect(
        isinstance(body.get("model_key"), str) and body["model_key"], "model_key 없음"
    )
    expect(isinstance(body.get("detections"), list), "detections가 목록이 아님")
    expect(
        body.get("frame_quality") in ("ok", "blur"), "frame_quality가 ok · blur가 아님"
    )
    expect(isinstance(body.get("elapsed_ms"), int), "elapsed_ms가 정수가 아님")
    for box in body["detections"]:
        expect(
            set(box) == {"class_id", "class_name", "box_confidence", "bbox"},
            f"박스 칸이 다름: {box}",
        )
        expect(0 < box["box_confidence"] <= 1, f"점수가 0~1 밖: {box}")
        x1, y1, x2, y2 = box["bbox"]
        expect(
            0 <= x1 < x2 <= WIDTH and 0 <= y1 < y2 <= HEIGHT, f"박스가 사진 밖: {box}"
        )


def check_probe_model(body):
    """
    가짜 모델 결과: 박스가 모두 insect이고 빨간 네모 자리에 모여 있는지
    - 박스들을 합친 범위와 빨간 네모가 절반 넘게 겹침 (칸 경계 때문에 조금 넓을 수 있음)
    - 네모 안쪽 칸은 점수 1.0에 가까움, 사진은 바둑판이라 흐리지 않음
    """
    boxes = body["detections"]
    expect(boxes, "박스 0개: 빨간 네모를 못 찾음 (색 순서 RGB · 0~1 나누기 확인)")
    expect(
        all(box["class_name"] == "insect" for box in boxes), "insect 아닌 박스가 있음"
    )
    union = (
        min(box["bbox"][0] for box in boxes),
        min(box["bbox"][1] for box in boxes),
        max(box["bbox"][2] for box in boxes),
        max(box["bbox"][3] for box in boxes),
    )
    ix1, iy1 = max(union[0], RED_BOX[0]), max(union[1], RED_BOX[1])
    ix2, iy2 = min(union[2], RED_BOX[2]), min(union[3], RED_BOX[3])
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)

    def area(box):
        return (box[2] - box[0]) * (box[3] - box[1])

    iou = inter / (area(union) + area(RED_BOX) - inter)
    expect(
        iou >= 0.5, f"박스 자리가 빨간 네모와 어긋남: 합친 범위 {union}, 겹침 {iou:.2f}"
    )
    best = max(box["box_confidence"] for box in boxes)
    expect(best >= 0.99, f"최고 점수 {best} (1.0이어야 함)")
    expect(body["frame_quality"] == "ok", "바둑판 사진인데 blur")
    return len(boxes), union, iou


def main():
    parser = argparse.ArgumentParser(
        description="AI 서버 /health · /predict/image 검사"
    )
    parser.add_argument("port", type=int, help="AI 서버 포트 (예: 28001)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--wait", type=int, default=60, help="켜질 때까지 기다릴 초")
    parser.add_argument(
        "--probe-model", action="store_true", help="가짜 모델 결과까지 확인 (CI · PC)"
    )
    args = parser.parse_args()
    base = f"http://{args.host}:{args.port}"
    try:
        health, waited = wait_health(base, args.wait)
        expect(health.get("status") == "ok", f"/health 본문이 다름: {health}")
        print(
            f"health  : ok (model_key {health.get('model_key')}, {waited:.0f}초 기다림)"
        )
        status, body = post_image(base, make_png())
        expect(status == 200, f"/predict/image HTTP {status}: {body}")
        check_shape(body)
        print(
            f"predict : 200, 박스 {len(body['detections'])}개, "
            f"frame_quality {body['frame_quality']}, elapsed_ms {body['elapsed_ms']}"
        )
        if args.probe_model:
            count, union, iou = check_probe_model(body)
            print(
                f"가짜 모델: insect {count}개, 합친 범위 {union}, 빨간 네모와 겹침 {iou:.2f}"
            )
    except ProbeError as error:
        print(f"결과: 실패 - {error}")
        return 1
    print("결과: 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
