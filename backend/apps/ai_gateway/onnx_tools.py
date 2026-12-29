"""
PC 전용 도구: .pt(PyTorch) → .onnx 변환과, .pt 결과 vs AI 서버(.onnx) 결과 비교에 쓰는 것
관리 명령 export_onnx · compare_onnx가 씀
PyTorch · Ultralytics는 requirements-export.txt로 PC backend .venv에만 설치 (Django 이미지 · CI에는 없음)
그래서 Ultralytics는 쓸 때만 import 한다
"""

import hashlib
import os

from django.conf import settings
from django.core.management.base import CommandError

# 가중치 자리 (둘 다 Git · 이미지에 안 넣음)
# .pt = backend/weights/, 만든 .onnx = AI 서버가 읽는 ai-server/models/ (compose · k8s가 읽기 전용으로 연결)
WEIGHT_NAME = "exp6_hsvs04"
PT_PATH = settings.BASE_DIR / "weights" / f"{WEIGHT_NAME}.pt"
ONNX_PATH = settings.BASE_DIR.parent / "ai-server" / "models" / f"{WEIGHT_NAME}.onnx"

# AI 서버(ai-server/models/yolo_model.py)와 같은 추론 설정
IMGSZ = 640
PREDICT_CONF = 0.25
NMS_IOU = 0.7
CLASS_IDS = list(range(7))

# 변환 설정: 입력 크기 자유(dynamic). 640 정사각으로 고정하면 .pt와 점수가 달라짐
ONNX_OPSET = 18

# 비교에 쓰는 사진: 이 확장자만. Test · Bridge는 모델을 마지막에 한 번만 보는 세트라 비교에 쓰지 않음
PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp"}
CLOSED_SETS = {"test", "bridge"}


def load_yolo(pt_path):
    """
    .pt를 Ultralytics로 읽고 Class 번호가 0~6인지 확인
    PyTorch · Ultralytics가 없으면 설치 방법을 알려 주고 멈춤
    """
    if not pt_path.is_file():
        raise CommandError(f".pt 파일이 없습니다: {pt_path}")
    # 인터넷에 묻거나 빠진 라이브러리를 저절로 설치하지 않게 (필요한 것은 requirements-export.txt에 모두 있음)
    os.environ.setdefault("YOLO_OFFLINE", "1")
    try:
        from ultralytics import YOLO
    except ImportError:
        raise CommandError(
            "PyTorch · Ultralytics가 없습니다. "
            "PC backend .venv에서 uv pip install -r requirements-export.txt 뒤 다시 실행하세요."
        ) from None
    model = YOLO(str(pt_path))
    if sorted(model.names) != CLASS_IDS:
        raise CommandError(f"Class 번호가 0~6이 아닙니다: {sorted(model.names)}")
    return model


def collect_photos(paths):
    """
    사진 파일 · 폴더(아래 폴더까지) → [(받은 경로, [사진 파일, ...]), ...]
    경로에 test · bridge 폴더가 있으면 멈춤 (Train · Val 사진만)
    """
    groups = []
    for path in paths:
        path = path.expanduser().absolute()
        if CLOSED_SETS & {part.lower() for part in path.parts}:
            raise CommandError(f"Test · Bridge 사진은 쓰지 않습니다: {path}")
        if path.is_file():
            files = [path]
        elif path.is_dir():
            files = sorted(
                p
                for p in path.rglob("*")
                if p.suffix.lower() in PHOTO_SUFFIXES and p.is_file()
            )
        else:
            raise CommandError(f"없는 경로입니다: {path}")
        if not files:
            raise CommandError(f"사진이 없습니다: {path}")
        groups.append((path, files))
    return groups


def file_summary(path):
    """파일 크기 (바이트)와 sha256 앞 8자리"""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return f"{path.stat().st_size} bytes, sha256 {digest[:8]}"


def box_iou(a, b):
    """두 박스 [x1, y1, x2, y2]가 겹친 정도 (0~1)"""
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    inter = width * height
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union


def match_boxes(pt_boxes, ai_boxes, min_iou=0.5):
    """
    .pt 박스와 AI 서버 박스를 짝지음: 점수 높은 .pt 박스부터, 같은 종류 중 가장 많이 겹치는 AI 박스
    박스 = (class_id, 점수, [x1, y1, x2, y2])
    순서로 짝짓지 않음 (점수가 거의 같은 두 박스는 순서가 바뀔 수 있어서)
    돌려줌: 짝 목록 [(.pt 박스, AI 박스)], 짝 없는 .pt 박스, 짝 없는 AI 박스
    """
    remaining = list(ai_boxes)
    pairs, pt_only = [], []
    for pt_box in sorted(pt_boxes, key=lambda box: -box[1]):
        same_class = [box for box in remaining if box[0] == pt_box[0]]
        best = max(same_class, key=lambda box: box_iou(pt_box[2], box[2]), default=None)
        if best is None or box_iou(pt_box[2], best[2]) < min_iou:
            pt_only.append(pt_box)
            continue
        remaining.remove(best)
        pairs.append((pt_box, best))
    return pairs, pt_only, remaining


def box_differences(pairs):
    """짝마다 점수 차 · 좌표 차(4개 중 가장 큰 것, 픽셀)의 최대값"""
    score_diff = max((abs(pt[1] - ai[1]) for pt, ai in pairs), default=0.0)
    box_diff = max(
        (max(abs(p - a) for p, a in zip(pt[2], ai[2])) for pt, ai in pairs),
        default=0.0,
    )
    return score_diff, box_diff
