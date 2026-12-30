"""Train 이물 조각을 다른 Train 사진에 붙여 합성 학습 사진을 만든다 (복사-붙여넣기 합성).

- 재료(조각·배경)는 봉인된 Train 사진에서만 고른다. Val·Test·Bridge 사진은 열지 않는다.
- 조각 = 정답 박스 + 가장자리 여백(feather_px). 여백은 부드럽게 섞어 네모 자국을 줄인다.
- 크기·색은 바꾸지 않는다 (같은 카메라·거리, 갈변·파고추 색 보호). 90도 회전·좌우 뒤집기만.
- 붙일 자리는 기존 정답 박스·앞서 붙인 조각과 겹치지 않는 곳만. 못 찾으면 그 조각은 건너뛴다.
- Class는 설정 순서대로 돌아가며 고른다 (적은 Class도 같은 수로 들어감).

결과 (원본에서 만든 사진이라 data/ 아래, Git 제외):
  data/synth/<이름>/images/*.jpg, labels/*.txt  합성 사진·라벨 (배경 사진의 원래 라벨 + 붙인 박스)
  data/synth/<이름>/synth_meta.csv              조각마다 출처 사진·박스·붙인 위치·회전 기록
  data/synth/<이름>/synth.json                  설정·봉인 해시·출처 목록·Class별 개수
  data/synth/<이름>/qa_sheet.jpg (+ qa_list.csv) 사람 검수용 crop 모음
  data/yolo/<분할>_<이름>/                       학습용 데이터셋 (봉인 Train + 합성, Val은 그대로)

    python -m detector.synth configs/synth/synth_v1.yaml --smoke   # 6장만 → data/synth/synth_v1_smoke/
    python -m detector.synth configs/synth/synth_v1.yaml           # 전체 + 데이터셋
"""
import argparse
import csv
import json
import random
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import yaml

from detector.dataset import build_set, write_data_yaml
from split.config import ROOT, load_config, project_path
from split.index import load_images
from split.seal import SEAL_FILE, open_set

SMOKE_IMAGES = 6
QA_SAMPLES = 20
QA_CELL = 360
TRIES = 50
NAMES = {0: "leaf", 1: "plastic", 2: "twig", 3: "bug", 5: "brown", 6: "onion"}
META_FIELDS = ["synth_image", "background", "piece_no", "class_id", "source_image",
               "source_box", "dest_box", "rot90", "flip"]


def to_px(box, w, h):
    """YOLO (class, cx, cy, bw, bh) 비율 → (class, x1, y1, x2, y2) 픽셀 정수."""
    c, cx, cy, bw, bh = box
    return c, round((cx - bw / 2) * w), round((cy - bh / 2) * h), round((cx + bw / 2) * w), round((cy + bh / 2) * h)


def to_yolo(c, x1, y1, x2, y2, w, h):
    return f"{c} {(x1 + x2) / 2 / w:.6f} {(y1 + y2) / 2 / h:.6f} {(x2 - x1) / w:.6f} {(y2 - y1) / h:.6f}"


def overlaps(a, b, margin):
    """(x1, y1, x2, y2) 두 사각형이 margin 여유를 두고 겹치는지."""
    return not (a[2] + margin <= b[0] or b[2] + margin <= a[0] or a[3] + margin <= b[1] or b[3] + margin <= a[1])


def cut_piece(img, box_px, feather):
    """정답 박스 + 사방 feather 여백을 잘라 조각과, 조각 안에서 박스 위치를 돌려준다."""
    h, w = img.shape[:2]
    _, x1, y1, x2, y2 = box_px
    cx1, cy1, cx2, cy2 = max(0, x1 - feather), max(0, y1 - feather), min(w, x2 + feather), min(h, y2 + feather)
    return img[cy1:cy2, cx1:cx2].copy(), (x1 - cx1, y1 - cy1, x2 - cx1, y2 - cy1)


def turn(piece, inner, rot90, flip):
    """조각과 안쪽 박스를 같이 90도 단위 회전·좌우 뒤집기."""
    for _ in range(rot90):
        h = piece.shape[0]
        piece = np.ascontiguousarray(np.rot90(piece, -1))      # 시계 방향 90도
        x1, y1, x2, y2 = inner
        inner = (h - y2, x1, h - y1, x2)
    if flip:
        w = piece.shape[1]
        piece = np.ascontiguousarray(piece[:, ::-1])
        x1, y1, x2, y2 = inner
        inner = (w - x2, y1, w - x1, y2)
    return piece, inner


def soft_mask(shape, inner, feather):
    """박스 안쪽은 1(조각 그대로), 바깥 여백은 박스에서 멀어질수록 0으로 내려가는 마스크."""
    h, w = shape[:2]
    x1, y1, x2, y2 = inner
    xs, ys = np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32)
    dx = np.maximum(np.maximum(x1 - xs, xs - (x2 - 1)), 0)[None, :]
    dy = np.maximum(np.maximum(y1 - ys, ys - (y2 - 1)), 0)[:, None]
    dist = np.sqrt(dx ** 2 + dy ** 2)
    return np.clip(1 - dist / (feather + 1), 0, 1)[..., None]


def paste(bg, piece, mask, x, y):
    ph, pw = piece.shape[:2]
    area = bg[y:y + ph, x:x + pw].astype(np.float32)
    bg[y:y + ph, x:x + pw] = (area * (1 - mask) + piece.astype(np.float32) * mask).round().astype(np.uint8)


def qa_sheet(out_dir, rows, n, seed):
    """붙인 조각 n개를 주변과 함께 잘라 번호·Class를 적은 모음 사진을 만든다."""
    pick = random.Random(seed).sample(rows, min(n, len(rows)))
    cells = []
    for i, r in enumerate(pick, 1):
        img = cv2.imread(str(out_dir / "images" / r["synth_image"]))
        x1, y1, x2, y2 = map(int, r["dest_box"].split())
        side = max(x2 - x1, y2 - y1, 64) * 3
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        h, w = img.shape[:2]
        sx, sy = min(max(0, cx - side // 2), max(0, w - side)), min(max(0, cy - side // 2), max(0, h - side))
        crop = img[sy:sy + side, sx:sx + side].copy()
        s = QA_CELL / max(crop.shape[:2])
        crop = cv2.resize(crop, (round(crop.shape[1] * s), round(crop.shape[0] * s)))
        cell = np.zeros((QA_CELL + 30, QA_CELL, 3), np.uint8)
        cell[30:30 + crop.shape[0], :crop.shape[1]] = crop
        cv2.rectangle(cell, (round((x1 - sx) * s), 30 + round((y1 - sy) * s)),
                      (round((x2 - sx) * s), 30 + round((y2 - sy) * s)), (0, 255, 255), 2)
        cv2.putText(cell, f"{i} {NAMES.get(int(r['class_id']), r['class_id'])}", (6, 22),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 2)
        cells.append(cell)
        r["qa_no"] = i
    cols = 5
    while len(cells) % cols:
        cells.append(np.zeros_like(cells[0]))
    sheet = np.vstack([np.hstack(cells[i:i + cols]) for i in range(0, len(cells), cols)])
    cv2.imwrite(str(out_dir / "qa_sheet.jpg"), sheet)
    with open(out_dir / "qa_list.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["qa_no", *META_FIELDS, "judgement"])
        writer.writeheader()
        for r in pick:
            writer.writerow({**r, "judgement": ""})


def check(out_dir):
    """자동 검사: 라벨 5칸·좌표 0~1·크기 0보다 큼, 사진·라벨 이름 짝."""
    imgs = sorted(p.stem for p in (out_dir / "images").glob("*.jpg"))
    lbls = sorted(p.stem for p in (out_dir / "labels").glob("*.txt"))
    problems = [] if imgs == lbls else ["사진·라벨 이름이 짝이 안 맞음"]
    for p in (out_dir / "labels").glob("*.txt"):
        for line in p.read_text(encoding="utf-8").split("\n"):
            if not line.strip():
                continue
            parts = line.split()
            vals = list(map(float, parts[1:]))
            if len(parts) != 5 or not all(0 <= v <= 1 for v in vals) or vals[2] <= 0 or vals[3] <= 0:
                problems.append(f"{p.name}: {line}")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description="Train 조각으로 합성 학습 사진을 만든다")
    parser.add_argument("config", type=Path, help="configs/synth/<이름>.yaml")
    parser.add_argument("--smoke", action="store_true", help=f"{SMOKE_IMAGES}장만 만들어 확인 (데이터셋은 안 만듦)")
    args = parser.parse_args(argv)

    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    name = args.config.stem + ("_smoke" if args.smoke else "")
    count = SMOKE_IMAGES if args.smoke else cfg["images"]
    out_dir = project_path("data/synth") / name
    if out_dir.exists():
        raise FileExistsError(f"{out_dir} 가 이미 있음. 덮어쓰지 않는다 (새 설정 이름을 쓰거나 폴더를 직접 지운다)")

    split_cfg_path = project_path(cfg["split_config"])
    split_cfg = load_config(split_cfg_path)
    split_dir = project_path(split_cfg["paths"]["output_dir"])
    seal = json.loads((split_dir / SEAL_FILE).read_text(encoding="utf-8"))
    raw = project_path(split_cfg["image_check"]["images_dir"])
    images = {i.name: i for i in load_images(project_path(split_cfg["paths"]["manifest"]))}
    train = open_set("train", split_dir, "synth")          # Train은 횟수 제한 없음
    rng = random.Random(cfg["seed"])
    feather, margin = cfg["feather_px"], cfg["margin_px"]

    pool = {c: [(n, b) for n in train for b in images[n].boxes if b[0] == c] for c in cfg["classes"]}
    empty = [c for c, v in pool.items() if not v]
    if empty:
        raise ValueError(f"Train에 조각이 없는 Class: {empty}")

    (out_dir / "images").mkdir(parents=True)
    (out_dir / "labels").mkdir()
    rows, added = [], {c: 0 for c in cfg["classes"]}
    turn_no = 0
    for i in range(1, count + 1):
        bg_name = rng.choice(train)
        bg = cv2.imread(str(raw / bg_name))
        h, w = bg.shape[:2]
        taken = [to_px(b, w, h)[1:] for b in images[bg_name].boxes]
        lines = [" ".join(map(str, b)) for b in images[bg_name].boxes]   # 배경 사진의 원래 라벨 그대로
        synth_name = f"{name}_{i:04d}.jpg"
        for k in range(cfg["pieces_per_image"]):
            c = cfg["classes"][turn_no % len(cfg["classes"])]
            turn_no += 1
            src_name, box = rng.choice(pool[c])
            src = cv2.imread(str(raw / src_name))
            box_px = to_px(box, src.shape[1], src.shape[0])
            piece, inner = cut_piece(src, box_px, feather)
            rot90 = rng.randrange(4) if cfg["rotate"] else 0
            flip = rng.random() < 0.5 if cfg["rotate"] else False
            piece, inner = turn(piece, inner, rot90, flip)
            ph, pw = piece.shape[:2]
            if ph >= h or pw >= w:
                continue
            for _ in range(TRIES):
                x, y = rng.randrange(w - pw), rng.randrange(h - ph)
                rect = (x, y, x + pw, y + ph)
                if not any(overlaps(rect, t, margin) for t in taken):
                    break
            else:
                continue
            paste(bg, piece, soft_mask(piece.shape, inner, feather), x, y)
            dest = (x + inner[0], y + inner[1], x + inner[2], y + inner[3])
            taken.append(rect)
            lines.append(to_yolo(c, *dest, w, h))
            added[c] += 1
            rows.append({"synth_image": synth_name, "background": bg_name, "piece_no": k + 1, "class_id": c,
                         "source_image": src_name, "source_box": " ".join(map(str, box_px[1:])),
                         "dest_box": " ".join(map(str, dest)), "rot90": rot90, "flip": int(flip)})
        cv2.imwrite(str(out_dir / "images" / synth_name), bg, [cv2.IMWRITE_JPEG_QUALITY, 95])
        (out_dir / "labels" / f"{Path(synth_name).stem}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        if i % 50 == 0:
            print(f"  {i}/{count}장")

    with open(out_dir / "synth_meta.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=META_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    sources = sorted({r["source_image"] for r in rows} | {r["background"] for r in rows})
    outside = [n for n in sources if n not in set(train)]
    problems = check(out_dir) + ([f"Train 밖 재료: {outside[:3]}"] if outside else [])
    info = {
        "name": name, "created": datetime.now().isoformat(timespec="seconds"), "config": cfg,
        "split_version": seal["version"], "train_list_sha256": seal["list_sha256"]["train"],
        "images": count, "pieces_added": added, "skipped": count * cfg["pieces_per_image"] - len(rows),
        "synth_images": sorted(p.name for p in (out_dir / "images").glob("*.jpg")),
        "sources": sources, "auto_check_problems": len(problems),
    }
    (out_dir / "synth.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    qa_sheet(out_dir, rows, len(rows) if args.smoke else QA_SAMPLES, cfg["seed"])

    print(f"합성 {count}장 -> {out_dir}")
    print(f"붙인 조각 Class별: { {NAMES.get(c, c): v for c, v in added.items()} }  못 붙이고 건너뜀: {info['skipped']}")
    print(f"자동 검사 문제: {len(problems)}개" + ("" if not problems else f"  예: {problems[:3]}"))
    print(f"사람 검수용 -> {out_dir / 'qa_sheet.jpg'}")
    if problems or args.smoke:
        return 1 if problems else 0

    # 학습용 데이터셋: 봉인 Train·Val 그대로 + Train에 합성 사진 링크 추가
    ds_root = project_path("data/yolo") / f"{split_cfg['version']}_{name}"
    for s in ("train", "val"):
        build_set(s, open_set(s, split_dir, "synth dataset"), images, raw, ds_root)
    for p in sorted((out_dir / "images").glob("*.jpg")):
        (ds_root / "train" / "images" / p.name).symlink_to(p.resolve())
        (ds_root / "train" / "labels" / f"{p.stem}.txt").write_bytes((out_dir / "labels" / f"{p.stem}.txt").read_bytes())
    data_yaml = write_data_yaml(ds_root, ["train", "val"], split_cfg["classes"],
                                split_cfg_path.resolve().relative_to(ROOT).as_posix())
    data = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    data["synth"] = (out_dir / "synth.json").resolve().relative_to(ROOT).as_posix()
    data_yaml.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"데이터셋 -> {data_yaml}  (train {len(train)} + 합성 {count}장, val 그대로)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
