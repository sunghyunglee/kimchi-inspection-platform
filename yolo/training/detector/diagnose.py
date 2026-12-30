"""학습된 모델의 Val 결과를 진단한다 (학습 없음).

Val 예측(conf 0.01)을 한 번만 해서 runs/<이름>/diag/val_preds.json 에 저장하고, 진단마다 다시 쓴다.

    python -m detector.diagnose iou runs/<이름>     # IoU 0.5 와 0.3 으로 같은 예측을 채점해 비교
    python -m detector.diagnose miss runs/<이름>    # 놓친 박스마다 원인을 나누고 잘라 낸 그림을 저장
    python -m detector.diagnose fp runs/<이름>      # 헛박스에 번호를 붙여 모음 그림으로 저장 (사람이 판정)
    python -m detector.diagnose sizes runs/<이름> --class-id 5   # 한 Class 정답 박스의 학습 입력 크기 분포 (Train · Val)
    python -m detector.diagnose zoom runs/<이름> --class-id 5    # 정답 둘레를 잘라 키워 다시 예측 (진단용, 서비스에 안 씀)
    python -m detector.diagnose train-recall runs/<이름> --class-id 5   # 같은 Class를 Train에서는 찾는지 Val과 비교
    python -m detector.diagnose fp-score runs/<이름> --missing 1-3,7 --missing-wrong 5 --label-class 9 \
        --label-box 12 --review 20                   # 사람 판정을 넣어 보정 Precision을 계산
"""
import argparse
import csv
import json
from pathlib import Path

import yaml

from detector.dataset import split_config_path
from detector.evaluate import EVAL_CONFIG, box_px, iou, judge_r10, match_image, ratio, score_images, size_group
from split.config import load_config
from split.index import read_label

LOOSE_IOU = 0.3   # 참고용 느슨한 기준 (얇고 긴 물체의 박스 어긋남 확인)

# 놓친 원인 (위에서부터 먼저 맞는 것 하나)
MISS_TYPES = {
    "CLASS": "다른 Class로 찾음",            # 다른 Class 예측(conf 기준 이상)이 IoU 0.5 이상 (evaluate의 CLASS와 같음)
    "TAKEN": "옆 정답에 빼앗김",              # 같은 Class 예측이 IoU 0.5 이상인데 그 예측이 다른 정답과 맞춰짐 (붙어 있는 이물)
    "SHIFT": "박스 어긋남",                   # 같은 Class 예측(conf 기준 이상)이 IoU 0.3~0.5
    "LOWCONF": "점수 부족",                   # 같은 Class 예측이 IoU 0.5 이상인데 conf가 0.01~기준 미만
    "MISS": "못 봄",                          # 위 어느 것도 아님
}

# 헛박스 사람 판정 (라벨 검수 기준서 v1.0의 판정 이름을 따름). 번호를 적지 않은 헛박스는 "모델 잘못"
FP_JUDGES = {
    "missing": "라벨 누락",        # MISSING: 기준서 v1.7.3상 이물인데 정답 박스가 없음 (모델 Class도 맞음)
    "missing_wrong": "라벨 누락·모델 Class 틀림",  # MISSING이지만 모델 Class가 기준서와 다름 (보정에서 헛박스로 둠)
    "label_class": "라벨 Class",   # CLASS: 정답 박스는 있는데 정답 Class가 기준서와 다르고 모델 Class가 맞음
    "label_box": "라벨 박스",      # BOX: 정답 박스가 BBox 기준서 v1.2와 달라 어긋남
    "review": "판정 보류",         # REVIEW: 기준서로 정할 수 없음 (보정에서 헛박스로 둠)
}
LABEL_ERRORS = ("missing", "label_class", "label_box")
FP_PER_SHEET = 60   # 모음 그림 한 장에 10칸 × 6줄


def load_run(run: Path) -> tuple[dict, dict, list[int], dict[int, str]]:
    """평가 기준, 학습 설정, 평가 Class, Class 이름을 읽는다."""
    ev = yaml.safe_load(EVAL_CONFIG.read_text(encoding="utf-8"))
    train_args = yaml.safe_load((run / "args.yaml").read_text(encoding="utf-8"))
    split_cfg = load_config(split_config_path(Path(train_args["data"])))
    return ev, train_args, split_cfg["rules"]["eval_classes"], split_cfg["classes"]


def val_preds(run: Path, train_args: dict) -> list[dict]:
    """Val 사진별 정답과 예측(conf 0.01 이상)을 돌려준다. 처음 한 번만 예측하고 파일로 저장한다."""
    cache = run / "diag" / "val_preds.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    data = yaml.safe_load(Path(train_args["data"]).read_text(encoding="utf-8"))
    image_dir = Path(data["path"]) / data["val"]
    label_dir = image_dir.parent / "labels"

    from ultralytics import YOLO

    model = YOLO(run / "weights" / "best.pt")
    rows = []
    for r in model.predict(str(image_dir), conf=0.01, imgsz=train_args["imgsz"], stream=True, verbose=False):
        rows.append({
            "image": Path(r.path).name,
            "shape": list(r.orig_shape),
            "gts": [list(g) for g in read_label(label_dir / f"{Path(r.path).stem}.txt")],
            "preds": [[int(c), round(float(s), 4), *map(float, b)]
                      for c, s, b in zip(r.boxes.cls, r.boxes.conf, r.boxes.xywhn)],
        })
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return rows


def at_conf(rows: list[dict], conf: float) -> list[tuple[list, list]]:
    return [([tuple(g) for g in r["gts"]], [tuple(p) for p in r["preds"] if p[1] >= conf]) for r in rows]


def check_same_as_eval(run: Path, strict: list[dict]) -> None:
    """IoU 0.5 채점이 evaluate 결과(eval_val/per_class.csv)와 같은지 확인한다. 다르면 진단 숫자를 믿지 않는다."""
    path = run / "eval_val" / "per_class.csv"
    if not path.exists():
        print("확인: eval_val/per_class.csv 없음 (python -m detector.evaluate 먼저)")
        return
    with open(path, encoding="utf-8-sig") as f:
        ev_rows = {int(r["class_id"]): r for r in csv.DictReader(f)}
    diff = [s["class_id"] for s in strict
            if any(int(ev_rows[s["class_id"]][k]) != s[k] for k in ("tp", "fn", "fp"))]
    print("확인: IoU 0.5 채점이 evaluate 결과와", "같음" if not diff else f"다름 (Class {diff})")


def cmd_iou(run: Path) -> None:
    ev, train_args, classes, names = load_run(run)
    images = at_conf(val_preds(run, train_args), ev["conf"])
    strict, _ = score_images(images, classes, ev["match_iou"])
    loose, _ = score_images(images, classes, LOOSE_IOU)

    print(f"{run.name}  conf {ev['conf']}  IoU {ev['match_iou']} → {LOOSE_IOU}")
    print(f"{'Class':14s} {'정답':>4}   {'맞춤':>9}   {'놓침':>9}   {'헛박스':>9}")
    total = [0] * 7
    for s, l in zip(strict, loose):
        name = names[s["class_id"]]
        print(f"{name:14s} {s['instances']:>4}   {s['tp']:>3} → {l['tp']:>3}   {s['fn']:>3} → {l['fn']:>3}"
              f"   {s['fp']:>3} → {l['fp']:>3}")
        for i, v in enumerate((s["instances"], s["tp"], l["tp"], s["fn"], l["fn"], s["fp"], l["fp"])):
            total[i] += v
    n, tp_s, tp_l, fn_s, fn_l, fp_s, fp_l = total
    print(f"{'합계':14s} {n:>4}   {tp_s:>3} → {tp_l:>3}   {fn_s:>3} → {fn_l:>3}   {fp_s:>3} → {fp_l:>3}")
    print(f"IoU {LOOSE_IOU}에서 새로 맞춤 = 박스 어긋남으로 놓침·헛박스가 같이 잡히던 것: {tp_l - tp_s}개")
    check_same_as_eval(run, strict)

    out = run / "diag" / "iou_compare.csv"
    with open(out, "w", encoding="utf-8-sig") as f:
        f.write("class_id,class_name,instances,tp_iou50,tp_iou30,fn_iou50,fn_iou30,fp_iou50,fp_iou30\n")
        for s, l in zip(strict, loose):
            f.write(f"{s['class_id']},{names[s['class_id']]},{s['instances']},{s['tp']},{l['tp']},"
                    f"{s['fn']},{l['fn']},{s['fp']},{l['fp']}\n")
    print("저장:", out)


def miss_type(gt: tuple, preds: list[tuple], pred_hit: list[bool], conf: float, match_iou: float) -> tuple[str, float]:
    """놓친 정답 하나의 원인과 근거 예측의 conf(없으면 0)를 돌려준다. preds는 conf 0.01 이상 전부."""
    def best(cands: list[tuple]) -> float:
        return max((p[1] for p in cands), default=0.0)

    over = [(p, i) for i, p in enumerate(preds) if p[1] >= conf]
    other = [p for p, _ in over if p[0] != gt[0] and iou(gt[1:], p[2:]) >= match_iou]
    if other:
        return "CLASS", best(other)
    same = [(p, i) for p, i in over if p[0] == gt[0]]
    taken = [p for p, i in same if pred_hit[i] and iou(gt[1:], p[2:]) >= match_iou]
    if taken:
        return "TAKEN", best(taken)
    shift = [p for p, _ in same if LOOSE_IOU <= iou(gt[1:], p[2:]) < match_iou]
    if shift:
        return "SHIFT", best(shift)
    low = [p for p in preds if p[0] == gt[0] and p[1] < conf and iou(gt[1:], p[2:]) >= match_iou]
    if low:
        return "LOWCONF", best(low)
    return "MISS", 0.0


def save_crop(image: Path, shape: list[int], gt: tuple, out: Path) -> None:
    """정답 박스 둘레를 넉넉히(박스의 3배, 최소 160px) 잘라 초록 테두리를 그려 저장한다. PC 안에만 둔다."""
    import cv2

    img = cv2.imread(str(image))
    if img is None:
        return
    h, w = shape
    cx, cy, bw, bh = gt[1] * w, gt[2] * h, gt[3] * w, gt[4] * h
    half = max(bw, bh, 160 / 3) * 1.5
    x1, y1 = int(max(0, cx - half)), int(max(0, cy - half))
    x2, y2 = int(min(w, cx + half)), int(min(h, cy + half))
    crop = img[y1:y2, x1:x2].copy()
    cv2.rectangle(crop, (int(cx - bw / 2 - x1), int(cy - bh / 2 - y1)),
                  (int(cx + bw / 2 - x1), int(cy + bh / 2 - y1)), (0, 255, 0), 2)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), crop)


def cmd_miss(run: Path) -> None:
    ev, train_args, classes, names = load_run(run)
    rows = val_preds(run, train_args)
    data = yaml.safe_load(Path(train_args["data"]).read_text(encoding="utf-8"))
    image_dir = Path(data["path"]) / data["val"]
    crop_dir = run / "diag" / "miss_crops"

    misses = []
    for r in rows:
        gts = [tuple(g) for g in r["gts"] if g[0] in classes]
        preds = [tuple(p) for p in r["preds"] if p[0] in classes]
        used = [p for p in preds if p[1] >= ev["conf"]]
        gt_hit, used_hit = match_image(gts, used, ev["match_iou"])
        hit_of = {id(p): h for p, h in zip(used, used_hit)}
        pred_hit = [hit_of.get(id(p), False) for p in preds]
        for n, (gt, hit) in enumerate(zip(gts, gt_hit)):
            if hit:
                continue
            kind, conf = miss_type(gt, preds, pred_hit, ev["conf"], ev["match_iou"])
            px = box_px(gt[1:], r["shape"], train_args["imgsz"])
            crop = crop_dir / kind / f"{names[gt[0]]}_{Path(r['image']).stem}_{n}.jpg"
            save_crop(image_dir / r["image"], r["shape"], gt, crop)
            misses.append({"image": r["image"], "class_id": gt[0], "class_name": names[gt[0]], "type": kind,
                           "type_ko": MISS_TYPES[kind], "conf": round(conf, 3), "size_px": round(px, 1),
                           "size": size_group(px, ev["size_bins_px"]), "crop": str(crop.relative_to(run))})

    kinds = list(MISS_TYPES)
    print(f"{run.name}  conf {ev['conf']}  IoU {ev['match_iou']}  놓침 {len(misses)}개 원인")
    print(f"{'Class':14s}" + "".join(f"{MISS_TYPES[k]:>10s}" for k in kinds) + f"{'합계':>6s}")
    for c in classes:
        mine = [m for m in misses if m["class_id"] == c]
        print(f"{names[c]:14s}" + "".join(f"{sum(m['type'] == k for m in mine):>10d}" for k in kinds)
              + f"{len(mine):>6d}")
    print(f"{'합계':14s}" + "".join(f"{sum(m['type'] == k for m in misses):>10d}" for k in kinds)
          + f"{len(misses):>6d}")
    for size in ("small", "medium", "large"):
        mine = [m for m in misses if m["size"] == size]
        print(f"크기 {size:6s} {len(mine):>3d}개: "
              + ", ".join(f"{MISS_TYPES[k]} {sum(m['type'] == k for m in mine)}" for k in kinds))
    low = sorted(m["conf"] for m in misses if m["type"] == "LOWCONF")
    if low:
        print(f"점수 부족 {len(low)}개의 conf: 0.10 미만 {sum(c < 0.10 for c in low)}, "
              f"0.10~0.20 {sum(0.10 <= c < 0.20 for c in low)}, 0.20~{ev['conf']} {sum(c >= 0.20 for c in low)}")
    check_class_as_eval(run, misses)

    out = run / "diag" / "miss_causes.csv"
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(misses[0]) if misses else ["image"])
        writer.writeheader()
        writer.writerows(misses)
    print("저장:", out)
    print("잘라 낸 그림(PC 안에만):", crop_dir)


def check_class_as_eval(run: Path, misses: list[dict]) -> None:
    """놓침 수와 '다른 Class로 찾음' 수가 evaluate 실패 목록(eval_val/failures.csv)과 같은지 확인한다."""
    path = run / "eval_val" / "failures.csv"
    if not path.exists():
        print("확인: eval_val/failures.csv 없음 (python -m detector.evaluate 먼저)")
        return
    with open(path, encoding="utf-8-sig") as f:
        fns = [r for r in csv.DictReader(f) if r["kind"] == "FN"]
    same = len(fns) == len(misses) and sum(r["type"] == "CLASS" for r in fns) == sum(
        m["type"] == "CLASS" for m in misses)
    print("확인: 놓침 수 · 다른 Class 수가 evaluate 실패 목록과", "같음" if same else
          f"다름 (evaluate 놓침 {len(fns)} · CLASS {sum(r['type'] == 'CLASS' for r in fns)})")


def fp_list(rows: list[dict], conf: float, match_iou: float, classes: list[int]) -> list[dict]:
    """헛박스(conf 기준 이상, 같은 Class + IoU 0.5로 못 맞춘 예측)를 늘 같은 순서로 번호를 붙여 돌려준다."""
    items = []
    for r in rows:
        gts = [tuple(g) for g in r["gts"] if g[0] in classes]
        preds = [tuple(p) for p in r["preds"] if p[0] in classes and p[1] >= conf]
        _, pred_hit = match_image(gts, preds, match_iou)
        for pred, hit in zip(preds, pred_hit):
            if hit:
                continue
            overlaps = [g for g in gts if iou(g[1:], pred[2:]) >= match_iou]
            same = any(g[0] == pred[0] for g in overlaps)
            kind = "DUPLICATE" if same else "CLASS" if overlaps else "BACKGROUND"
            items.append({"image": r["image"], "clean": not r["gts"], "type": kind, "class_id": pred[0],
                          "conf": round(pred[1], 3), "box": pred[2:], "shape": r["shape"], "gts": r["gts"]})
    order = {"BACKGROUND": 0, "CLASS": 1, "DUPLICATE": 2}
    items.sort(key=lambda f: (order[f["type"]], f["class_id"], -f["conf"], f["image"]))
    for no, f in enumerate(items, 1):
        f["no"] = no
    return items


def fp_cell(image: Path, f: dict) -> "np.ndarray":
    """헛박스 하나를 240px 칸으로 그린다. 노랑 = 모델 헛박스, 초록 = 정답 박스(Class 번호)."""
    import cv2
    import numpy as np

    cell = np.zeros((270, 240, 3), np.uint8)
    img = cv2.imread(str(image))
    if img is not None:
        h, w = f["shape"]
        cx, cy, bw, bh = f["box"][0] * w, f["box"][1] * h, f["box"][2] * w, f["box"][3] * h
        side = int(max(bw, bh, 96) * 2)
        sx = int(min(max(0, cx - side / 2), max(0, w - side)))
        sy = int(min(max(0, cy - side / 2), max(0, h - side)))
        crop = img[sy:sy + side, sx:sx + side].copy()
        thick = max(2, side // 150)
        for g in f["gts"]:
            gx1, gy1 = int((g[1] - g[3] / 2) * w) - sx, int((g[2] - g[4] / 2) * h) - sy
            gx2, gy2 = int((g[1] + g[3] / 2) * w) - sx, int((g[2] + g[4] / 2) * h) - sy
            cv2.rectangle(crop, (gx1, gy1), (gx2, gy2), (0, 200, 0), thick)
            cv2.putText(crop, str(g[0]), (max(0, gx1), max(12, gy1 - 3)), cv2.FONT_HERSHEY_SIMPLEX,
                        side / 400, (0, 200, 0), thick)
        cv2.rectangle(crop, (int(cx - bw / 2) - sx, int(cy - bh / 2) - sy),
                      (int(cx + bw / 2) - sx, int(cy + bh / 2) - sy), (0, 255, 255), thick)
        scale = 240 / max(crop.shape[:2])
        crop = cv2.resize(crop, (round(crop.shape[1] * scale), round(crop.shape[0] * scale)))
        cell[30:30 + crop.shape[0], :crop.shape[1]] = crop
    text = f"{f['no']} c{f['class_id']} {f['conf']:.2f} {f['type'][0]}{' clean' if f['clean'] else ''}"
    cv2.putText(cell, text, (4, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
    return cell


def cmd_fp(run: Path) -> None:
    import cv2
    import numpy as np

    ev, train_args, classes, names = load_run(run)
    rows = val_preds(run, train_args)
    data = yaml.safe_load(Path(train_args["data"]).read_text(encoding="utf-8"))
    image_dir = Path(data["path"]) / data["val"]
    items = fp_list(rows, ev["conf"], ev["match_iou"], classes)
    out_dir = run / "diag" / "fp_sheets"
    out_dir.mkdir(parents=True, exist_ok=True)
    for start in range(0, len(items), FP_PER_SHEET):
        cells = [fp_cell(image_dir / f["image"], f) for f in items[start:start + FP_PER_SHEET]]
        while len(cells) % 10:
            cells.append(np.zeros_like(cells[0]))
        sheet = np.vstack([np.hstack(cells[i:i + 10]) for i in range(0, len(cells), 10)])
        cv2.imwrite(str(out_dir / f"fp_{start // FP_PER_SHEET + 1:02d}.jpg"), sheet)

    with open(out_dir / "fp_list.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["no", "image", "clean", "type", "class_id", "class_name", "conf"])
        for i in items:
            writer.writerow([i["no"], i["image"], i["clean"], i["type"], i["class_id"], names[i["class_id"]],
                             i["conf"]])

    print(f"{run.name}  conf {ev['conf']}  IoU {ev['match_iou']}  헛박스 {len(items)}개")
    for kind, ko in (("BACKGROUND", "B 배경"), ("CLASS", "C 다른 Class 자리"), ("DUPLICATE", "D 중복")):
        mine = [i for i in items if i["type"] == kind]
        if mine:
            print(f"{ko:12s} {len(mine):>3d}개  번호 {mine[0]['no']}~{mine[-1]['no']}  "
                  + ", ".join(f"c{c} {sum(i['class_id'] == c for i in mine)}" for c in classes
                              if any(i["class_id"] == c for i in mine)))
    clean = [i for i in items if i["clean"]]
    print(f"깨끗한 사진의 헛박스 {len(clean)}개 ({len({i['image'] for i in clean})}장): "
          + ", ".join(str(i["no"]) for i in clean))
    print("모음 그림(PC 안에만):", out_dir)


def parse_numbers(text: str) -> set[int]:
    """"1-3,7" → {1, 2, 3, 7}"""
    out = set()
    for part in text.replace(" ", "").split(","):
        if part:
            a, _, b = part.partition("-")
            out.update(range(int(a), int(b or a) + 1))
    return out


def cmd_fp_score(run: Path, judged: dict[str, set[int]]) -> None:
    ev, train_args, classes, names = load_run(run)
    rows = val_preds(run, train_args)
    items = fp_list(rows, ev["conf"], ev["match_iou"], classes)
    every = [n for nums in judged.values() for n in nums]
    if len(every) != len(set(every)):
        raise SystemExit("같은 번호가 두 판정에 들어 있음")
    if any(n < 1 or n > len(items) for n in every):
        raise SystemExit(f"번호는 1~{len(items)}")
    for i in items:
        i["judge"] = next((k for k, nums in judged.items() if i["no"] in nums), "model")

    table, _ = score_images(at_conf(rows, ev["conf"]), classes, ev["match_iou"])
    print(f"{run.name}  헛박스 {len(items)}개 사람 판정: 모델 잘못 {sum(i['judge'] == 'model' for i in items)}, "
          + ", ".join(f"{ko} {len(judged[k])}" for k, ko in FP_JUDGES.items()))
    print(f"{'Class':14s} {'맞춤':>4} {'헛박스':>5} {'라벨 잘못':>6} {'공식 P':>7} {'보정 P':>7}")
    tp_all = fp_all = err_all = 0
    for row in table:
        c = row["class_id"]
        err = sum(i["class_id"] == c and i["judge"] in LABEL_ERRORS for i in items)
        tp_all, fp_all, err_all = tp_all + row["tp"], fp_all + row["fp"], err_all + err
        print(f"{names[c]:14s} {row['tp']:>4} {row['fp']:>5} {err:>6} {str(ratio(row['tp'], row['tp'] + row['fp'])):>7}"
              f" {str(ratio(row['tp'], row['tp'] + row['fp'] - err)):>7}")
    print(f"{'합계':14s} {tp_all:>4} {fp_all:>5} {err_all:>6} {str(ratio(tp_all, tp_all + fp_all)):>7}"
          f" {str(ratio(tp_all, tp_all + fp_all - err_all)):>7}")
    print("보정 P = 맞춤 / (맞춤 + 헛박스 - 라벨 잘못). 판정 보류는 헛박스로 둠. 라벨은 고치지 않음(K1 Val 그대로).")

    low, high = ev["judge"]["low"], ev["judge"]["high"]
    for r in rows:
        if r["gts"]:
            continue
        result = judge_r10([p[1] for p in r["preds"] if p[1] >= ev["conf"]], low, high)
        if result == "OK":
            continue
        mine = [i for i in items if i["image"] == r["image"] and i["conf"] >= low]
        label = [i for i in mine if i["judge"] in ("missing", "missing_wrong")]
        print(f"깨끗한 사진 {r['image']}: R1.0 {result}, 0.3 이상 헛박스 {len(mine)}개 중 라벨 누락 {len(label)}개"
              + (" → 실제로는 이물 사진" if label else ""))

    out = run / "diag" / "fp_judged.csv"
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["no", "image", "clean", "type", "class_id", "class_name", "conf", "judge", "judge_ko"])
        for i in items:
            writer.writerow([i["no"], i["image"], i["clean"], i["type"], i["class_id"], names[i["class_id"]],
                             i["conf"], i["judge"], FP_JUDGES.get(i["judge"], "모델 잘못")])
    print("저장:", out)


SIZE_EDGES = (8, 16, 24, 32)   # 크기 분포 구간 (학습 입력 px). 16 · 32는 eval.yaml size_bins_px와 같음


def image_size(path: Path) -> tuple[int, int]:
    """사진의 (높이, 너비). EXIF 회전(5~8)이면 가로 · 세로를 바꾼다 (Ultralytics와 같은 방향)."""
    from PIL import Image

    with Image.open(path) as im:
        w, h = im.size
        if im.getexif().get(274, 1) in (5, 6, 7, 8):
            w, h = h, w
    return h, w


def touch_groups(boxes: list[tuple]) -> list[list[tuple]]:
    """겹치거나 맞닿은 박스끼리 묶는다 (비율 좌표 cx, cy, w, h)."""
    def touch(a: tuple, b: tuple) -> bool:
        return (abs(a[0] - b[0]) * 2 <= a[2] + b[2]) and (abs(a[1] - b[1]) * 2 <= a[3] + b[3])

    groups: list[list[tuple]] = []
    for box in boxes:
        joined = [g for g in groups if any(touch(box, o) for o in g)]
        merged = [box] + [o for g in joined for o in g]
        groups = [g for g in groups if all(g is not j for j in joined)] + [merged]
    return groups


def merged_box(group: list[tuple]) -> tuple[float, float, float, float]:
    x1 = min(b[0] - b[2] / 2 for b in group)
    y1 = min(b[1] - b[3] / 2 for b in group)
    x2 = max(b[0] + b[2] / 2 for b in group)
    y2 = max(b[1] + b[3] / 2 for b in group)
    return ((x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1)


def size_line(label: str, px: list[float]) -> str:
    if not px:
        return f"{label:18s}   0개"
    px = sorted(px)
    bins, lo = [], 0
    for edge in SIZE_EDGES:
        bins.append(f"{lo}~{edge} {sum(lo <= v < edge for v in px)}")
        lo = edge
    bins.append(f"{lo}~ {sum(v >= lo for v in px)}")
    mid = px[len(px) // 2]
    return f"{label:18s} {len(px):>4d}개  중앙 {mid:5.1f}px  " + " · ".join(bins)


def cmd_sizes(run: Path, class_id: int) -> None:
    ev, train_args, _, names = load_run(run)
    data = yaml.safe_load(Path(train_args["data"]).read_text(encoding="utf-8"))
    imgsz = train_args["imgsz"]
    print(f"{names[class_id]} (Class {class_id}) 정답 박스 크기 = 긴 변 {imgsz}로 줄였을 때 sqrt(가로×세로) px")
    rows = []
    for split in ("train", "val"):        # Test · Bridge는 열지 않음
        image_dir = Path(data["path"]) / data[split]
        label_dir = image_dir.parent / "labels"
        each, merged, photos, touching = [], [], 0, 0
        for image in sorted(image_dir.iterdir()):
            label = label_dir / f"{image.stem}.txt"
            if not label.exists():
                continue
            boxes = [b[1:] for b in read_label(label) if b[0] == class_id]
            if not boxes:
                continue
            photos += 1
            shape = image_size(image)
            for b in boxes:
                px = box_px(b, shape, imgsz)
                each.append(px)
                rows.append({"set": split, "image": image.name, "kind": "box", "size_px": round(px, 1)})
            for g in touch_groups(boxes):
                px = box_px(merged_box(g), shape, imgsz)
                merged.append(px)
                touching += len(g) if len(g) > 1 else 0
                rows.append({"set": split, "image": image.name, "kind": f"group{len(g)}", "size_px": round(px, 1)})
        print(f"[{split}] 사진 {photos}장")
        print(size_line("  박스 하나씩", each))
        print(size_line("  붙은 것 묶으면", merged) + f"  (서로 붙은 박스 {touching}개)")
        small = ev["size_bins_px"][0]
        print(f"  {small}px 미만: 하나씩 {sum(v < small for v in each)}개 → 묶으면 {sum(v < small for v in merged)}개")

    out = run / "diag" / f"sizes_class{class_id}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["set", "image", "kind", "size_px"])
        writer.writeheader()
        writer.writerows(rows)
    print("저장:", out)


ZOOMS = (1, 2, 4)   # 확대 배율: 1 = 원본 사진 그대로, 2 = 긴 변의 1/2을 잘라 640으로, 4 = 1/4을 잘라 640으로


def zoom_crop(gt: tuple, shape: tuple[int, int], zoom: int) -> tuple[int, int, int, int]:
    """정답 박스를 가운데 두고 사진 긴 변의 1/zoom 크기 정사각형을 고른다 (사진 밖으로 나가면 안쪽으로 민다)."""
    h, w = shape
    side = min(max(h, w) // zoom, h, w) if zoom > 1 else None
    if side is None:
        return 0, 0, w, h
    cx, cy = gt[1] * w, gt[2] * h
    x1 = int(min(max(0, cx - side / 2), w - side))
    y1 = int(min(max(0, cy - side / 2), h - side))
    return x1, y1, x1 + side, y1 + side


def to_crop(box: tuple, shape: tuple[int, int], crop: tuple[int, int, int, int]) -> tuple:
    """사진 비율 좌표 (cx, cy, w, h)를 잘라 낸 칸의 비율 좌표로 바꾼다."""
    h, w = shape
    x1, y1, x2, y2 = crop
    cw, ch = x2 - x1, y2 - y1
    return ((box[0] * w - x1) / cw, (box[1] * h - y1) / ch, box[2] * w / cw, box[3] * h / ch)


def cmd_zoom(run: Path, class_id: int) -> None:
    import cv2
    from ultralytics import YOLO

    ev, train_args, _, names = load_run(run)
    rows = val_preds(run, train_args)
    data = yaml.safe_load(Path(train_args["data"]).read_text(encoding="utf-8"))
    image_dir = Path(data["path"]) / data["val"]
    imgsz = train_args["imgsz"]
    model = YOLO(run / "weights" / "best.pt")

    results = []
    for r in rows:
        gts = [tuple(g) for g in r["gts"] if g[0] == class_id]
        if not gts:
            continue
        img = cv2.imread(str(image_dir / r["image"]))
        shape = tuple(r["shape"])
        for n, gt in enumerate(gts):
            row = {"image": r["image"], "no": n}
            for zoom in ZOOMS:
                crop = zoom_crop(gt, shape, zoom)
                x1, y1, x2, y2 = crop
                pred = model.predict(img[y1:y2, x1:x2], conf=0.01, imgsz=imgsz, verbose=False)[0]
                g = to_crop(gt[1:], shape, crop)
                cw, ch = x2 - x1, y2 - y1
                row[f"px_x{zoom}"] = round(box_px(g, (ch, cw), imgsz), 1)
                best = 0.0
                for c, sc, b in zip(pred.boxes.cls, pred.boxes.conf, pred.boxes.xywhn):
                    if int(c) == class_id and iou(g, tuple(map(float, b))) >= LOOSE_IOU:
                        best = max(best, float(sc))
                row[f"conf_x{zoom}"] = round(best, 3)
            results.append(row)

    conf = ev["conf"]
    print(f"{run.name}  {names[class_id]} Val 정답 {len(results)}개를 잘라 키워 다시 예측 (conf 0.01, 같은 Class · IoU {LOOSE_IOU} 이상)")
    print(f"{'배율':>4} {'640에서 중앙 크기':>14} {'conf ' + str(conf) + ' 이상 찾음':>14} {'0.01 이상 반응':>12}")
    for zoom in ZOOMS:
        px = sorted(r[f"px_x{zoom}"] for r in results)
        found = sum(r[f"conf_x{zoom}"] >= conf for r in results)
        weak = sum(r[f"conf_x{zoom}"] > 0 for r in results)
        print(f"{'x' + str(zoom):>4} {px[len(px) // 2] if px else 0:>12.1f}px {found:>10d}/{len(results)} {weak:>10d}/{len(results)}")
    print("x1 = 원본 사진 그대로 (exp6 평가와 같음). 서비스 입력은 x1 그대로이고, 이 표는 원인 확인용이다.")

    out = run / "diag" / f"zoom_class{class_id}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]) if results else ["image"])
        writer.writeheader()
        writer.writerows(results)
    print("저장:", out)


RECALL_EDGES = (8, 16, 32)   # 찾은 비율을 나눠 볼 크기 칸 (640 기준 px)


def class_recall(images: list[tuple[list, list, tuple]], class_id: int, conf: float, match_iou: float,
                 imgsz: int) -> dict[str, list[int]]:
    """한 Class 정답을 크기 칸별 [정답 수, 찾은 수]로 센다. 매칭은 평가(K2)와 같은 규칙: 같은 Class · IoU match_iou 이상."""
    labels = [f"{a}~{b}" for a, b in zip((0,) + RECALL_EDGES, RECALL_EDGES)] + [f"{RECALL_EDGES[-1]}~"]
    table = {"전체": [0, 0], **{k: [0, 0] for k in labels}}
    for gts, preds, shape in images:
        gts = [tuple(g) for g in gts if g[0] == class_id]
        preds = [tuple(p) for p in preds if p[0] == class_id and p[1] >= conf]
        hit, _ = match_image(gts, preds, match_iou)
        for gt, ok in zip(gts, hit):
            px = box_px(gt[1:], shape, imgsz)
            k = labels[sum(px >= e for e in RECALL_EDGES)]
            for key in ("전체", k):
                table[key][0] += 1
                table[key][1] += ok
    return table


def cmd_train_recall(run: Path, class_id: int) -> None:
    from ultralytics import YOLO

    ev, train_args, _, names = load_run(run)
    data = yaml.safe_load(Path(train_args["data"]).read_text(encoding="utf-8"))
    imgsz = train_args["imgsz"]
    image_dir = Path(data["path"]) / data["train"]
    label_dir = image_dir.parent / "labels"
    model = YOLO(run / "weights" / "best.pt")

    train = []
    for image in sorted(image_dir.iterdir()):
        if image.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            continue
        gts = read_label(label_dir / f"{image.stem}.txt")
        if not any(g[0] == class_id for g in gts):
            continue
        r = model.predict(str(image), conf=ev["conf"], imgsz=imgsz, verbose=False)[0]
        preds = [(int(c), float(s), *map(float, b)) for c, s, b in zip(r.boxes.cls, r.boxes.conf, r.boxes.xywhn)]
        train.append((gts, preds, tuple(r.orig_shape)))
    val = [(r["gts"], r["preds"], tuple(r["shape"])) for r in val_preds(run, train_args)]

    tables = {"Train": class_recall(train, class_id, ev["conf"], ev["match_iou"], imgsz),
              "Val": class_recall(val, class_id, ev["conf"], ev["match_iou"], imgsz)}
    print(f"{run.name}  {names[class_id]} 찾은 비율 (conf {ev['conf']}, 같은 Class · IoU {ev['match_iou']}, 크기 = 640 기준 px)")
    print(f"Train {names[class_id]} 정답이 있는 사진 {len(train)}장, Val은 평가와 같은 예측")
    keys = list(tables["Train"])
    print(f"{'세트':<6}" + "".join(f"{k:>12}" for k in keys))
    rows = []
    for name, table in tables.items():
        cells = [f"{table[k][1]}/{table[k][0]}" for k in keys]
        print(f"{name:<6}" + "".join(f"{c:>12}" for c in cells))
        rows += [{"set": name, "size": k, "gt": table[k][0], "found": table[k][1],
                  "recall": ratio(table[k][1], table[k][0])} for k in keys]
    print("Train은 모델이 학습 때 본 사진이라 높게 나오는 게 정상이다. Val과의 차이를 본다.")

    out = run / "diag" / f"train_recall_class{class_id}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["set", "size", "gt", "found", "recall"])
        writer.writeheader()
        writer.writerows(rows)
    print("저장:", out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="학습된 모델의 Val 진단 (학습 없음)")
    parser.add_argument("command", choices=("iou", "miss", "fp", "fp-score", "sizes", "zoom", "train-recall"))
    parser.add_argument("run_dir", type=Path, help="runs/<이름>")
    parser.add_argument("--class-id", type=int, default=5, help="sizes · zoom · train-recall: 볼 Class (기본 5 병해·갈변)")
    for key, ko in FP_JUDGES.items():
        parser.add_argument(f"--{key.replace('_', '-')}", default="", help=f"fp-score: {ko} 번호 (예: 1-3,7)")
    args = parser.parse_args(argv)
    run = args.run_dir.resolve()
    if args.command == "fp-score":
        cmd_fp_score(run, {k: parse_numbers(getattr(args, k)) for k in FP_JUDGES})
    elif args.command == "sizes":
        cmd_sizes(run, args.class_id)
    elif args.command == "zoom":
        cmd_zoom(run, args.class_id)
    elif args.command == "train-recall":
        cmd_train_recall(run, args.class_id)
    else:
        {"iou": cmd_iou, "miss": cmd_miss, "fp": cmd_fp}[args.command](run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
