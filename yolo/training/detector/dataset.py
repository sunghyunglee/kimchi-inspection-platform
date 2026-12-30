"""봉인된 분할을 Ultralytics가 읽는 폴더 구조로 만든다.

data/yolo/<version>/
  <set>/images/*.jpg  원본(data/raw/images)으로 가는 심볼릭 링크. 사진은 복사하지 않는다.
  <set>/labels/*.txt  manifest의 최종 라벨 복사본 (빈 TXT = 배경 사진, 그대로 둔다)
  data.yaml           학습·평가에 넘기는 설정

- 목록은 split.seal.open_set()으로만 읽는다 (SHA-256 대조, Test·Bridge 횟수 제한 그대로).
- 기본은 train·val만 만든다. test·bridge는 --open 으로 명시할 때만 만든다.
- 다시 실행하면 만들려는 세트 폴더만 지우고 새로 만든다. 원본·봉인 결과는 건드리지 않는다.

    python -m detector.dataset                                   # configs/split.yaml (split_v4)
    python -m detector.dataset --config configs/split_v0.yaml    # 다른 분할
    python -m detector.dataset --open test --purpose "최종 모델 Test 1회 평가"

data.yaml에 split_config(어느 분할 설정에서 만들었는지)를 남겨, 학습·평가가 같은 봉인을 찾아가게 한다.
"""
import argparse
import shutil
from pathlib import Path

import yaml

from split.config import ROOT, load_config, project_path
from split.index import Image, load_images
from split.seal import open_set

DEFAULT_SPLIT_CONFIG = "configs/split.yaml"
DEFAULT_SETS = ("train", "val")
LOCKED_SETS = ("test", "bridge")


def build_set(name: str, names: list[str], images: dict[str, Image], images_dir: Path, out_root: Path) -> int:
    """세트 하나의 images/·labels/ 폴더를 만들고 사진 수를 돌려준다."""
    missing = [n for n in names if n not in images or not (images_dir / n).is_file()]
    if missing:
        raise FileNotFoundError(f"{name}: manifest 또는 사진 폴더에 없는 파일 {len(missing)}개 (예: {missing[0]})")

    set_dir = out_root / name
    if set_dir.exists():
        shutil.rmtree(set_dir)  # 링크만 지운다. 링크가 가리키는 원본은 그대로
    img_dir, lbl_dir = set_dir / "images", set_dir / "labels"
    img_dir.mkdir(parents=True)
    lbl_dir.mkdir()

    for n in names:
        (img_dir / n).symlink_to((images_dir / n).resolve())
        shutil.copy2(images[n].label_path, lbl_dir / f"{Path(n).stem}.txt")
    return len(names)


def write_data_yaml(out_root: Path, sets: list[str], classes: dict[int, str], split_config: str | None = None) -> Path:
    """만들어진 세트만 넣어 data.yaml을 쓴다. Class 번호(0~6)는 분할 설정 그대로."""
    data = {"path": str(out_root.resolve()), **{s: f"{s}/images" for s in sets}, "names": classes}
    if split_config:
        data["split_config"] = split_config
    path = out_root / "data.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


def split_config_path(data_yaml: Path) -> Path:
    """data.yaml을 만든 분할 설정 파일. 적혀 있지 않으면(예전 data.yaml) configs/split.yaml."""
    data = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    return project_path(data.get("split_config", DEFAULT_SPLIT_CONFIG))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="봉인된 분할로 YOLO 데이터셋 폴더를 만든다")
    parser.add_argument("--config", type=Path, default=project_path(DEFAULT_SPLIT_CONFIG), help="분할 설정 파일")
    parser.add_argument("--open", choices=LOCKED_SETS, help="잠긴 세트를 만든다 (봉인 한도 1회 차감)")
    parser.add_argument("--purpose", help="--open 하는 이유 (access_log.csv에 기록)")
    args = parser.parse_args(argv)
    if args.open and not args.purpose:
        parser.error("--open 에는 --purpose 가 필요합니다")

    cfg = load_config(args.config)
    split_dir = project_path(cfg["paths"]["output_dir"])
    images_dir = project_path(cfg["image_check"]["images_dir"])
    out_root = project_path("data/yolo") / cfg["version"]
    images = {img.name: img for img in load_images(project_path(cfg["paths"]["manifest"]))}

    targets = [args.open] if args.open else list(DEFAULT_SETS)
    purpose = args.purpose or "build dataset"
    for name in targets:
        count = build_set(name, open_set(name, split_dir, purpose), images, images_dir, out_root)
        print(f"{name}: {count}장")

    sets = [s for s in (*DEFAULT_SETS, *LOCKED_SETS) if (out_root / s).is_dir()]
    split_config = args.config.resolve().relative_to(ROOT).as_posix()
    print(f"data.yaml -> {write_data_yaml(out_root, sets, cfg['classes'], split_config)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
