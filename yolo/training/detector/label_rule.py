"""라벨 기준을 Train 라벨에 적용한 학습용 데이터셋을 만든다 (원본 데이터셋 · 원본 라벨은 안 건드림).

지금 규칙: 한 Class에서 학습 입력(긴 변 imgsz) 기준 sqrt(가로×세로)가 min_px 미만인 박스를 Train 라벨에서 뺀다.
  - 근거(갈변, 12-30 진단): 640에서 16px 미만 갈변은 학습 때 본 Train 사진에서도 2~9%만 찾음 → 배울 수 없는 크기.
    기준서 갈변 정의(보이는 갈변 부위만, 점박이 제외)에 맞춰 Train 라벨을 정리한다.
  - Train 라벨만 바꾼다. Val은 원본 그대로 둬서 공식 비교(K1)를 유지한다. Test · Bridge는 만들지 않는다.
  - 사진은 복사하지 않고 원본 데이터셋과 같은 원본 사진으로 가는 링크를 만든다 (봉인 사진 목록 그대로).

결과 (data/ 아래, Git 제외):
  data/yolo/<원본>_<이름>/train · val/images, labels   학습용 데이터셋
  data/yolo/<원본>_<이름>/data.yaml                    원본 data.yaml에서 path만 바꿈
  data/yolo/<원본>_<이름>/removed.csv                  뺀 박스 목록 (사진 · 줄 · 크기)

    python -m detector.label_rule data/yolo/split_v1/data.yaml --class-id 5 --min-px 16 --name brown16
"""
import argparse
import csv
import shutil
from pathlib import Path

import yaml

from detector.diagnose import image_size
from detector.evaluate import box_px

SETS = ("train", "val")   # Test · Bridge는 열지 않음
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png")


def keep_lines(lines: list[str], shape: tuple[int, int], class_id: int, min_px: float,
               imgsz: int) -> tuple[list[str], list[tuple[int, float]]]:
    """라벨 줄 중 남길 줄과, 뺀 줄의 (줄 번호, 크기 px)를 돌려준다. 남기는 줄은 글자 그대로 둔다."""
    kept, removed = [], []
    for no, line in enumerate(lines):
        parts = line.split()
        if parts and int(parts[0]) == class_id:
            px = box_px(tuple(map(float, parts[1:5])), shape, imgsz)
            if px < min_px:
                removed.append((no, round(px, 1)))
                continue
        kept.append(line)
    return kept, removed


def build(src_yaml: Path, class_id: int, min_px: float, name: str, imgsz: int) -> Path:
    src = yaml.safe_load(src_yaml.read_text(encoding="utf-8"))
    for locked in ("test", "bridge"):
        if locked in src:
            raise PermissionError(f"{src_yaml}에 {locked}가 있음. train · val만 있는 데이터셋에서 만든다")
    src_root = Path(src["path"])
    out_root = src_root.parent / f"{src_root.name}_{name}"
    if out_root.exists():
        shutil.rmtree(out_root)   # 링크와 라벨 복사본만 지운다. 원본 사진 · 원본 데이터셋은 그대로

    removed_rows, counts = [], {}
    for split in SETS:
        src_img, src_lbl = src_root / src[split], (src_root / src[split]).parent / "labels"
        out_img, out_lbl = out_root / src[split], (out_root / src[split]).parent / "labels"
        out_img.mkdir(parents=True)
        out_lbl.mkdir()
        photos = changed = 0
        for image in sorted(src_img.iterdir()):
            if image.suffix.lower() not in IMAGE_SUFFIXES:
                continue
            photos += 1
            (out_img / image.name).symlink_to(image.resolve())
            label = src_lbl / f"{image.stem}.txt"
            text = label.read_text(encoding="utf-8") if label.exists() else ""
            if split == "train" and text.strip():
                lines = text.splitlines()
                kept, removed = keep_lines(lines, image_size(image), class_id, min_px, imgsz)
                if removed:
                    changed += 1
                    text = "\n".join(kept) + ("\n" if kept else "")
                    removed_rows += [{"image": image.name, "line": no, "size_px": px} for no, px in removed]
            (out_lbl / f"{image.stem}.txt").write_text(text, encoding="utf-8")
        counts[split] = (photos, changed)

    data = {**src, "path": str(out_root.resolve())}
    (out_root / "data.yaml").write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    with open(out_root / "removed.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["image", "line", "size_px"])
        writer.writeheader()
        writer.writerows(removed_rows)

    for split, (photos, changed) in counts.items():
        note = f", 라벨 바뀐 사진 {changed}장" if split == "train" else ", 라벨 그대로"
        print(f"{split}: 사진 {photos}장{note}")
    print(f"뺀 박스: Class {class_id}, {imgsz} 기준 {min_px:g}px 미만 {len(removed_rows)}개 (Train만)")
    print("data.yaml ->", out_root / "data.yaml")
    return out_root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="라벨 기준을 Train 라벨에 적용한 학습용 데이터셋을 만든다")
    parser.add_argument("data_yaml", type=Path, help="원본 데이터셋의 data.yaml (예: data/yolo/split_v1/data.yaml)")
    parser.add_argument("--class-id", type=int, required=True)
    parser.add_argument("--min-px", type=float, required=True, help="이보다 작은 박스를 뺀다 (학습 입력 기준 px)")
    parser.add_argument("--name", required=True, help="새 데이터셋 이름 꼬리 (예: brown16)")
    parser.add_argument("--imgsz", type=int, default=640)
    args = parser.parse_args(argv)
    build(args.data_yaml, args.class_id, args.min_px, args.name, args.imgsz)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
