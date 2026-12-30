"""학습된 모델을 Val(또는 열린 Test)로 평가해 지표·Class별 표·실패 목록으로 남긴다.

1. Ultralytics val(): Class별 AP50 · AP50-95 (conf 0.001로 계산, 모델끼리 비교용)
2. 운영 conf 기준 자체 지표: Class별 Precision·Recall, 이미지 단위 놓침률, 이미지당 헛박스
   - val()이 보여 주는 P·R은 F1이 최대인 conf 기준이라 여기 지표와 섞어 비교하지 않는다.
   - 매칭: 같은 Class + IoU ≥ match_iou. 점수 높은 예측부터 GT 하나에 예측 하나.
   - 객체가 1개라도 있으면 모든 Class에 점수를 낸다. 객체 수(instances)를 같은 줄에 적어
     "몇 개 중 몇 개"를 함께 본다. 객체가 0개면 계산할 수 없어 빈칸으로 둔다.
   - 평가 Class는 split.yaml의 eval_classes (Class 4 고무장갑 제외).
3. 실패 분석: 틀린 박스마다 종류와 크기를 기록한다 (같은 예측·매칭을 그대로 쓴다)
   - FN(놓침): CLASS = 그 자리에 다른 Class로 찍음 / MISS = 아예 못 찾음
   - FP(헛박스): CLASS = 다른 Class 이물 자리 / DUPLICATE = 같은 이물에 중복 / BACKGROUND = 이물 없는 곳
   - 크기: 학습 입력(긴 변 imgsz)으로 줄였을 때 sqrt(가로×세로) 픽셀, size_bins_px로 small·medium·large
4. 사진 단위 (보고용, 위 지표는 그대로):
   - 이물 사진을 전부 찾음 / 일부 놓침 / 전부 놓침으로 나눈다 (같은 conf·매칭)
   - 플랫폼 판정 R1.0(judge.low·high)으로 이물 사진·깨끗한 사진이 NG·UNKNOWN·OK 중 어디로 가는지 센다
5. 나눠 보기 (보고용): subgroups에 적은 사진 이름 구간으로 한 Class를 나눠 센다 (예: Class 6 파·고추)

결과: runs/<run>/eval_<set>/  (val() 그림 + summary.json + per_class.csv + per_subgroup.csv + failures.csv)
Test 결과 폴더가 이미 있으면 다시 평가하지 않는다 (Test 1회).

    python -m detector.evaluate runs/<이름>
    python -m detector.evaluate runs/<이름> --set test   # detector.dataset --open test 를 한 뒤에만
"""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import yaml

from detector.dataset import split_config_path
from split.config import load_config, project_path
from split.index import read_label

EVAL_CONFIG = project_path("configs/eval.yaml")

GtBox = tuple[int, float, float, float, float]            # (class, cx, cy, w, h) 0~1 비율
PredBox = tuple[int, float, float, float, float, float]   # (class, conf, cx, cy, w, h)


def iou(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """(cx, cy, w, h) 두 박스의 IoU. 비율 좌표여도 IoU 값은 픽셀 좌표와 같다."""
    ax1, ay1, ax2, ay2 = a[0] - a[2] / 2, a[1] - a[3] / 2, a[0] + a[2] / 2, a[1] + a[3] / 2
    bx1, by1, bx2, by2 = b[0] - b[2] / 2, b[1] - b[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
    inter = max(0.0, min(ax2, bx2) - max(ax1, bx1)) * max(0.0, min(ay2, by2) - max(ay1, by1))
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 0 else 0.0


def match_image(gts: list[GtBox], preds: list[PredBox], match_iou: float) -> tuple[list[bool], list[bool]]:
    """사진 한 장의 GT별·예측별 맞춤 여부를 돌려준다."""
    gt_hit, pred_hit = [False] * len(gts), [False] * len(preds)
    for p in sorted(range(len(preds)), key=lambda i: -preds[i][1]):
        best, best_iou = None, match_iou
        for g, gt in enumerate(gts):
            if gt_hit[g] or gt[0] != preds[p][0]:
                continue
            value = iou(gt[1:], preds[p][2:])
            if value >= best_iou:
                best, best_iou = g, value
        if best is not None:
            gt_hit[best] = pred_hit[p] = True
    return gt_hit, pred_hit


def box_px(box: tuple[float, ...], shape: tuple[int, int], imgsz: int) -> float:
    """박스 크기 = 사진을 학습 입력(긴 변 imgsz)으로 줄였을 때 sqrt(가로×세로) 픽셀. shape = (높이, 너비)."""
    h, w = shape
    scale = imgsz / max(h, w)
    return ((box[2] * w * scale) * (box[3] * h * scale)) ** 0.5


def size_group(px: float, bins: list[int]) -> str:
    small, medium = bins
    return "small" if px < small else "medium" if px < medium else "large"


def find_failures(gts: list[GtBox], preds: list[PredBox], match_iou: float) -> list[dict]:
    """사진 한 장에서 틀린 박스(놓친 GT, 헛박스 예측)를 종류와 함께 돌려준다."""
    gt_hit, pred_hit = match_image(gts, preds, match_iou)
    failures = []
    for gt, hit in zip(gts, gt_hit):
        if hit:
            continue
        other = [p for p in preds if p[0] != gt[0] and iou(gt[1:], p[2:]) >= match_iou]
        failures.append({"kind": "FN", "type": "CLASS" if other else "MISS", "class_id": gt[0],
                         "other_class": max(other, key=lambda p: p[1])[0] if other else "",
                         "conf": "", "box": gt[1:]})
    for pred, hit in zip(preds, pred_hit):
        if hit:
            continue
        overlaps = [g for g in gts if iou(g[1:], pred[2:]) >= match_iou]
        same = any(g[0] == pred[0] for g in overlaps)
        failures.append({"kind": "FP", "type": "DUPLICATE" if same else "CLASS" if overlaps else "BACKGROUND",
                         "class_id": pred[0], "other_class": "" if same or not overlaps else overlaps[0][0],
                         "conf": round(pred[1], 3), "box": pred[2:]})
    return failures


def ratio(a: int, b: int) -> float | None:
    """분모가 0이면 계산할 수 없으므로 None (csv에서는 빈칸)."""
    return round(a / b, 4) if b else None


def score_images(images: list[tuple[list[GtBox], list[PredBox]]], classes: list[int],
                 match_iou: float) -> tuple[list[dict], dict]:
    """사진별 (GT, 예측)을 모아 Class별 표와 이미지 단위 요약을 만든다. 평가 Class 밖의 박스는 뺀다."""
    counts = {c: {"instances": 0, "tp": 0, "fp": 0} for c in classes}
    images_with_gt = missed_images = all_missed = fp_total = 0
    for gts, preds in images:
        gts = [g for g in gts if g[0] in counts]
        preds = [p for p in preds if p[0] in counts]
        gt_hit, pred_hit = match_image(gts, preds, match_iou)
        for gt, hit in zip(gts, gt_hit):
            counts[gt[0]]["instances"] += 1
            counts[gt[0]]["tp"] += hit
        for pred, hit in zip(preds, pred_hit):
            counts[pred[0]]["fp"] += not hit
        fp_total += pred_hit.count(False)
        if gts:
            images_with_gt += 1
            missed_images += not all(gt_hit)
            all_missed += not any(gt_hit)

    rows = [{
        "class_id": c, "instances": n["instances"], "tp": n["tp"],
        "fn": n["instances"] - n["tp"], "fp": n["fp"],
        "precision": ratio(n["tp"], n["tp"] + n["fp"]),
        "recall": ratio(n["tp"], n["instances"]),
    } for c, n in counts.items()]
    tp, inst, fp = (sum(r[k] for r in rows) for k in ("tp", "instances", "fp"))
    summary = {
        "images": len(images),
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, inst),
        "image_miss_rate": ratio(missed_images, images_with_gt),
        "fp_per_image": ratio(fp_total, len(images)),
        "photos": {"foreign": images_with_gt, "found_all": images_with_gt - missed_images,
                   "partial_miss": missed_images - all_missed, "all_missed": all_missed},
    }
    return rows, summary


def judge_r10(confs: list[float], low: float, high: float) -> str:
    """플랫폼 판정 R1.0: low 미만은 버리고, high 이상이 하나라도 있으면 NG, 남은 게 있으면 UNKNOWN, 없으면 OK."""
    kept = [c for c in confs if c >= low]
    if not kept:
        return "OK"
    return "NG" if max(kept) >= high else "UNKNOWN"


def judge_photos(images: list[tuple[list[GtBox], list[PredBox]]], low: float, high: float) -> dict:
    """이물 사진(정답 박스 있음)·깨끗한 사진이 R1.0으로 NG·UNKNOWN·OK 중 어디로 가는지 센다. 예측은 Class를 가리지 않는다."""
    table = {kind: {"NG": 0, "UNKNOWN": 0, "OK": 0} for kind in ("foreign", "clean")}
    for gts, preds in images:
        table["foreign" if gts else "clean"][judge_r10([p[1] for p in preds], low, high)] += 1
    return table


def score_subgroups(names: list[str], images: list[tuple[list[GtBox], list[PredBox]]],
                    subgroups: list[dict], match_iou: float) -> list[dict]:
    """사진 이름 구간(from ≤ 이름 앞부분 ≤ to)으로 한 Class를 나눠 센다. 어느 구간에도 없는 사진은 '그 밖'으로 모은다."""
    rows = []
    for class_id in sorted({g["class_id"] for g in subgroups}):
        groups = [g for g in subgroups if g["class_id"] == class_id]
        buckets = {g["name"]: [] for g in groups} | {"그 밖": []}
        for name, image in zip(names, images):
            key = name[:len(groups[0]["from"])]
            hit = next((g["name"] for g in groups if g["from"] <= key <= g["to"]), "그 밖")
            buckets[hit].append(image)
        for group, members in buckets.items():
            (row,), _ = score_images(members, [class_id], match_iou)
            rows.append({"class_id": class_id, "group": group, "images": len(members),
                         **{k: row[k] for k in ("instances", "tp", "fn", "fp", "precision", "recall")}})
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="학습된 모델을 평가한다")
    parser.add_argument("run_dir", type=Path, help="runs/<이름>")
    parser.add_argument("--set", default="val", choices=("val", "test", "bridge"))
    args = parser.parse_args(argv)
    args.run_dir = args.run_dir.resolve()  # 상대경로면 Ultralytics가 자기 전역 runs 폴더 아래로 보낸다

    ev = yaml.safe_load(EVAL_CONFIG.read_text(encoding="utf-8"))
    train_args = yaml.safe_load((args.run_dir / "args.yaml").read_text(encoding="utf-8"))
    split_cfg = load_config(split_config_path(Path(train_args["data"])))
    data = yaml.safe_load(Path(train_args["data"]).read_text(encoding="utf-8"))
    if args.set not in data:
        raise PermissionError(f"data.yaml에 {args.set}가 없음. 잠긴 세트는 detector.dataset --open 으로만 연다")
    out_dir = args.run_dir / f"eval_{args.set}"
    if args.set != "val" and out_dir.exists():
        raise FileExistsError(f"{out_dir} 가 이미 있음. {args.set}는 한 번만 평가한다")

    from ultralytics import YOLO  # 무거운 라이브러리는 확인을 다 통과한 뒤에 불러온다

    model = YOLO(args.run_dir / "weights" / "best.pt")
    imgsz = train_args["imgsz"]
    metrics = model.val(data=train_args["data"], split=args.set, imgsz=imgsz,
                        project=str(args.run_dir), name=out_dir.name, exist_ok=True, plots=True, verbose=False)

    image_dir = Path(data["path"]) / data[args.set]
    label_dir = image_dir.parent / "labels"
    classes = split_cfg["rules"]["eval_classes"]
    images, names, failures = [], [], []
    for r in model.predict(str(image_dir), conf=ev["conf"], imgsz=imgsz, stream=True, verbose=False):
        preds = [(int(c), float(s), *map(float, b))
                 for c, s, b in zip(r.boxes.cls, r.boxes.conf, r.boxes.xywhn)]
        gts = read_label(label_dir / f"{Path(r.path).stem}.txt")
        images.append((gts, preds))
        names.append(Path(r.path).stem)
        for f in find_failures([g for g in gts if g[0] in classes], [p for p in preds if p[0] in classes],
                               ev["match_iou"]):
            px = box_px(f.pop("box"), r.orig_shape, imgsz)
            failures.append({"image": Path(r.path).name, **f, "size_px": round(px, 1),
                             "size": size_group(px, ev["size_bins_px"])})

    rows, summary = score_images(images, classes, ev["match_iou"])
    summary["r10"] = judge_photos(images, ev["judge"]["low"], ev["judge"]["high"])
    sub_rows = score_subgroups(names, images, ev.get("subgroups", []), ev["match_iou"])
    ap = {int(c): metrics.box.class_result(i) for i, c in enumerate(metrics.box.ap_class_index)}
    for row in rows:
        row["class_name"] = split_cfg["classes"][row["class_id"]]
        found = row["class_id"] in ap          # 객체가 0개인 Class는 val()이 AP를 내지 않는다
        row["ap50"] = round(float(ap[row["class_id"]][2]), 4) if found else None
        row["ap50_95"] = round(float(ap[row["class_id"]][3]), 4) if found else None
    summary = {"run": args.run_dir.name, "set": args.set, "conf": ev["conf"], "match_iou": ev["match_iou"],
               "map50": round(float(metrics.box.map50), 4), "map50_95": round(float(metrics.box.map), 4), **summary,
               "failures": dict(sorted(Counter(f"{f['kind']}_{f['type']}" for f in failures).items())),
               "fn_by_size": dict(sorted(Counter(f["size"] for f in failures if f["kind"] == "FN").items()))}

    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    columns = ["class_id", "class_name", "instances", "tp", "fn", "fp", "precision", "recall", "ap50", "ap50_95"]
    with open(out_dir / "per_class.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    sub_columns = ["class_id", "group", "images", "instances", "tp", "fn", "fp", "precision", "recall"]
    with open(out_dir / "per_subgroup.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=sub_columns)
        writer.writeheader()
        writer.writerows(sub_rows)
    fail_columns = ["image", "kind", "type", "class_id", "other_class", "conf", "size_px", "size"]
    with open(out_dir / "failures.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fail_columns)
        writer.writeheader()
        writer.writerows(failures)

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    for row in rows:
        print({k: row[k] for k in columns})
    for row in sub_rows:
        print(row)
    print(f"평가 결과 -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
