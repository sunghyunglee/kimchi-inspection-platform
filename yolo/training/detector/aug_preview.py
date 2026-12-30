"""학습 전에 색 증강(밝기 hsv_v · 채도 hsv_s) 범위를 Train 사진 몇 장으로 미리 본다.

Ultralytics의 HSV 증강은 밝기(V)나 채도(S)에 (1 - 값) ~ (1 + 값) 배를 곱한다.
여기서는 그 양 끝값을 그대로 적용해, 이물·갈변이 여전히 알아볼 수 있는지 눈으로 확인한다.
사진은 학습 입력 크기(640)로 줄인 뒤 정답 박스 주변을 잘라 보여 준다 (모델이 보는 해상도).
결과는 runs/aug_preview/ 에만 저장한다 (Git 제외).

    python -m detector.aug_preview --hsv-v 0.4 0.6
    python -m detector.aug_preview --hsv-s 0.7 0.4 0.2 --pick 1 1 6 6 0
"""
import argparse
import csv
import random

import cv2
import numpy as np

from split.config import load_config, project_path
from split.index import load_images

IMGSZ = 640
CELL = 480
PICK = (5, 5, 1, 6)  # 기본으로 미리 볼 Class: 갈변 2장, 플라스틱 1장, 파·고추 1장
NAMES = {0: "leaf", 1: "plastic", 2: "twig", 3: "bug", 5: "brown", 6: "onion"}
CHANNEL = {"v": 2, "s": 1}  # HSV에서 밝기 V = 2번, 채도 S = 1번 채널


def scale_hsv(img: np.ndarray, channel: str, gain: float) -> np.ndarray:
    """밝기(v) 또는 채도(s) 채널에 gain 배를 곱한다. Ultralytics RandomHSV와 같은 계산."""
    hsv = list(cv2.split(cv2.cvtColor(img, cv2.COLOR_BGR2HSV)))
    lut = np.clip(np.arange(256) * gain, 0, 255).astype(np.uint8)
    i = CHANNEL[channel]
    hsv[i] = cv2.LUT(hsv[i], lut)
    return cv2.cvtColor(cv2.merge(hsv), cv2.COLOR_HSV2BGR)


def crop_cell(img: np.ndarray, box: tuple, text: str) -> np.ndarray:
    """박스 주변(박스 3배, 최소 96px)을 잘라 테두리와 글자를 넣고 CELL 크기로 키운다."""
    H, W = img.shape[:2]
    _, x, y, w, h = box
    side = min(max(int(max(w * W, h * H) * 3), 96), H, W)
    l = min(max(int(x * W - side / 2), 0), W - side)
    t = min(max(int(y * H - side / 2), 0), H - side)
    c = cv2.resize(img[t:t + side, l:l + side], (CELL, CELL), interpolation=cv2.INTER_NEAREST)
    k = CELL / side
    p1 = (int(((x - w / 2) * W - l) * k), int(((y - h / 2) * H - t) * k))
    p2 = (int(((x + w / 2) * W - l) * k), int(((y + h / 2) * H - t) * k))
    cv2.rectangle(c, p1, p2, (0, 255, 255), 2)
    cv2.rectangle(c, (0, 0), (CELL, 30), (0, 0, 0), -1)
    cv2.putText(c, text, (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 1, cv2.LINE_AA)
    return c


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="색 증강(밝기·채도) 범위 미리보기")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--hsv-v", type=float, nargs="+", help="비교할 밝기 hsv_v 값들")
    group.add_argument("--hsv-s", type=float, nargs="+", help="비교할 채도 hsv_s 값들")
    parser.add_argument("--pick", type=int, nargs="+", default=list(PICK), help="미리 볼 Class (한 장씩)")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    channel, values = ("s", args.hsv_s) if args.hsv_s else ("v", args.hsv_v or [0.4, 0.6])

    cfg = load_config()
    out = project_path(cfg["paths"]["output_dir"])
    rows = csv.DictReader(open(out / f"{cfg['version']}.csv", encoding="utf-8"))
    train = {r["image_name"] for r in rows if r["set"] == "train"}
    images = [i for i in load_images(project_path(cfg["paths"]["manifest"])) if i.name in train]
    raw = project_path(cfg["image_check"]["images_dir"])

    rng = random.Random(args.seed)
    picks, used = [], set()
    for cls in args.pick:
        cands = [(i.name, b) for i in images if i.name not in used for b in i.boxes if b[0] == cls]
        name, box = rng.choice(cands)
        picks.append((name, box)); used.add(name)

    gains = [("orig", 1.0)]
    for v in values:
        gains += [(f"{channel}{v} x{1 - v:.2f}", 1 - v), (f"{channel}{v} x{1 + v:.2f}", 1 + v)]

    grid = []
    for no, (name, box) in enumerate(picks, 1):
        img = cv2.imread(str(raw / name))
        H, W = img.shape[:2]
        img = cv2.resize(img, (IMGSZ, round(H * IMGSZ / W)) if W >= H else (round(W * IMGSZ / H), IMGSZ),
                         interpolation=cv2.INTER_AREA)
        grid.append(np.hstack([crop_cell(scale_hsv(img, channel, g), box, f"{no} {NAMES[box[0]]} {label}")
                               for label, g in gains]))
        print(f"{no} {NAMES[box[0]]:8s} {name}")

    dst = project_path("runs/aug_preview"); dst.mkdir(parents=True, exist_ok=True)
    path = dst / f"hsv_{channel}_{'_'.join(str(v) for v in values)}.jpg"
    cv2.imwrite(str(path), np.vstack(grid), [cv2.IMWRITE_JPEG_QUALITY, 92])
    print("미리보기 ->", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
