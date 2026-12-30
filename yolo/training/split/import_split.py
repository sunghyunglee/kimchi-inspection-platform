"""다른 사람이 나눈 분할(YOLO 폴더 구조 zip)을 목록으로 가져와 잠근다.

- 사진·라벨은 꺼내지 않는다. zip 안 폴더의 파일 이름으로 세트별 목록만 만든다.
- zip 라벨이 manifest의 최종 라벨과 같은지 확인한다(하나라도 다르면 멈춤).
  데이터셋은 detector.dataset이 원본 사진·manifest 라벨로 만든다.
- 누수 검사를 하지 않은 분할이므로 seal.json에 checks: not_run 으로 남긴다. Test·Bridge 횟수 제한은 같다.
- 이미 가져온 폴더는 덮어쓰지 않는다.

    python -m split.import_split configs/split_v0.yaml
"""
import argparse
import json
import zipfile
from datetime import datetime
from pathlib import Path

from split.config import load_config, project_path
from split.index import Image, load_images
from split.seal import SEAL_FILE, list_hash


def read_zip_sets(zip_path: Path, sets: dict[str, dict]) -> dict[str, dict[str, str]]:
    """세트별 {사진 파일명: zip 라벨 내용}. 라벨 TXT가 없는 사진은 빈 문자열."""
    out = {}
    with zipfile.ZipFile(zip_path) as z:
        files = [n for n in z.namelist() if not n.endswith("/")]
        for s, folders in sets.items():
            labels = {Path(n).stem: z.read(n).decode("utf-8")
                      for n in files if n.startswith(folders["labels"]) and n.endswith(".txt")}
            out[s] = {Path(n).name: labels.get(Path(n).stem, "")
                      for n in files if n.startswith(folders["images"])}
    return out


def check_sets(sets: dict[str, dict[str, str]], images: dict[str, Image]) -> None:
    """중복·빠짐·모르는 파일·라벨 차이가 하나라도 있으면 멈춘다."""
    names = [n for d in sets.values() for n in d]
    missing = sorted(set(images) - set(names))
    unknown = sorted(set(names) - set(images))
    label_diff = sorted(n for d in sets.values() for n, text in d.items() if n in images
                        and text.split() != Path(images[n].label_path).read_text(encoding="utf-8").split())
    problems = {"duplicate": len(names) - len(set(names)), "missing": len(missing),
                "unknown": len(unknown), "label_diff": len(label_diff)}
    bad = {k: v for k, v in problems.items() if v}
    if bad:
        raise ValueError(f"가져오지 않음: {bad} (예: {(missing + unknown + label_diff)[:3]})")


def write_imported(sets: dict[str, list[str]], out_dir: Path, cfg: dict) -> dict:
    """세트별 목록과 seal.json을 쓴다. 이미 있으면 덮어쓰지 않는다."""
    if (out_dir / SEAL_FILE).exists():
        raise FileExistsError(f"{out_dir}는 이미 가져옴. 덮어쓰지 않는다")
    out_dir.mkdir(parents=True, exist_ok=True)
    by_set = {s: sorted(names) for s, names in sets.items()}
    for s, names in by_set.items():
        (out_dir / f"{s}.txt").write_text("\n".join(names) + "\n", encoding="utf-8")
    seal = {
        "version": cfg["version"],
        "imported_at": datetime.now().isoformat(timespec="seconds"),
        "source": cfg["source"]["zip"],
        "counts": {s: len(v) for s, v in by_set.items()},
        "list_sha256": {s: list_hash(v) for s, v in by_set.items()},
        "checks": "not_run",
        "open_limit": cfg["seal"]["open_limit"],
    }
    (out_dir / SEAL_FILE).write_text(json.dumps(seal, ensure_ascii=False, indent=2), encoding="utf-8")
    return seal


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="다른 사람이 나눈 분할을 목록으로 가져와 잠근다")
    parser.add_argument("config", type=Path, help="configs/split_v0.yaml")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    images = {img.name: img for img in load_images(project_path(cfg["paths"]["manifest"]))}
    sets = read_zip_sets(Path(cfg["source"]["zip"]), cfg["source"]["sets"])
    check_sets(sets, images)
    seal = write_imported({s: list(d) for s, d in sets.items()}, project_path(cfg["paths"]["output_dir"]), cfg)
    print(f"{seal['version']}: {seal['counts']} -> {cfg['paths']['output_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
