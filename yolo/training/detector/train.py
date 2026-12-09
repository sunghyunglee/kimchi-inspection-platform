"""설정 파일 1개로 YOLO를 학습한다. 설정 파일 이름 = 결과 폴더 이름 (runs/<이름>/).

시작 전에 확인하고, 하나라도 어긋나면 학습하지 않는다.
- 설정 파일에 data·model이 있고, 결과 폴더를 정하는 project·name·exist_ok는 없음
- data.yaml에 test·bridge가 없음 (학습·모델 비교 중에는 Test를 보지 않는다)
- 데이터셋의 train·val 사진 목록이 봉인(seal.json)과 같음 (SHA-256). 봉인은 data.yaml의 split_config가 가리키는 분할
- 같은 이름의 결과 폴더가 아직 없음 (덮어쓰지 않는다)

끝나면 runs/<이름>/run_info.json 에 설정·데이터 해시·환경·시간을 남긴다.
Ultralytics가 실제로 쓴 전체 값은 같은 폴더의 args.yaml에 있다.

    python -m detector.train configs/train/baseline.yaml
    python -m detector.train configs/train/baseline.yaml --smoke   # 3 epoch 동작 확인 → runs/baseline_smoke/
"""
import argparse
import json
import platform
from datetime import datetime
from pathlib import Path

import yaml

from detector.dataset import split_config_path
from split.config import load_config, project_path
from split.seal import SEAL_FILE, list_hash

RUNS_DIR = project_path("runs")
TRAIN_SETS = ("train", "val")
LOCKED_SETS = ("test", "bridge")
RESERVED_KEYS = ("project", "name", "exist_ok")
SMOKE_EPOCHS = 3


def load_train_config(path: Path) -> dict:
    """학습 설정 파일을 읽고 필수·금지 키를 확인한다."""
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    missing = [k for k in ("data", "model") if k not in cfg]
    if missing:
        raise KeyError(f"{path.name}: 필수 키 없음 {missing}")
    reserved = [k for k in RESERVED_KEYS if k in cfg]
    if reserved:
        raise ValueError(f"{path.name}: {reserved}는 적지 않는다. 결과 폴더는 설정 파일 이름으로 정해진다")
    return cfg


def check_dataset(data_yaml: Path, seal: dict) -> dict[str, str]:
    """data.yaml의 train·val 사진 목록이 봉인과 같은지 확인하고 세트별 해시를 돌려준다."""
    data = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    locked = [s for s in LOCKED_SETS if s in data]
    if locked:
        raise PermissionError(f"data.yaml에 {locked}가 있음. 학습에는 train·val만 쓴다")

    root = Path(data["path"])
    hashes = {}
    for s in TRAIN_SETS:
        names = [p.name for p in (root / data[s]).iterdir()]
        hashes[s] = list_hash(names)
        if hashes[s] != seal["list_sha256"][s]:
            raise ValueError(f"{s} 사진 목록이 봉인({seal['version']})과 다름. python -m detector.dataset 으로 다시 만든다")
    return hashes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="설정 파일 1개로 YOLO를 학습한다")
    parser.add_argument("config", type=Path, help="configs/train/<이름>.yaml")
    parser.add_argument("--smoke", action="store_true", help=f"{SMOKE_EPOCHS} epoch만 돌려 메모리·시간 확인")
    args = parser.parse_args(argv)

    cfg = load_train_config(args.config)
    name = args.config.stem + ("_smoke" if args.smoke else "")
    if args.smoke:
        cfg["epochs"] = SMOKE_EPOCHS
    run_dir = RUNS_DIR / name
    if run_dir.exists():
        raise FileExistsError(f"{run_dir} 가 이미 있음. 덮어쓰지 않는다 (새 설정 파일 이름을 쓰거나 폴더를 직접 지운다)")

    data_yaml = project_path(cfg["data"])
    split_cfg = load_config(split_config_path(data_yaml))
    seal = json.loads((project_path(split_cfg["paths"]["output_dir"]) / SEAL_FILE).read_text(encoding="utf-8"))
    hashes = check_dataset(data_yaml, seal)

    import torch  # 무거운 라이브러리는 확인을 다 통과한 뒤에 불러온다
    import ultralytics
    from ultralytics import YOLO

    train_args = {k: v for k, v in cfg.items() if k != "model"}
    train_args["data"] = str(data_yaml)
    start = datetime.now()
    YOLO(cfg["model"]).train(**train_args, project=str(RUNS_DIR), name=name, exist_ok=False)
    end = datetime.now()

    info = {
        "run": name,
        "config": str(args.config),
        "settings": cfg,
        "split_version": seal["version"],
        "list_sha256": hashes,
        "best_weight": str(run_dir / "weights" / "best.pt"),
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU",
        "python": platform.python_version(),
        "torch": torch.__version__,
        "ultralytics": ultralytics.__version__,
        "start": start.isoformat(timespec="seconds"),
        "end": end.isoformat(timespec="seconds"),
        "minutes": round((end - start).total_seconds() / 60, 1),
        "test_bridge_used": False,
    }
    (run_dir / "run_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"학습 기록 -> {run_dir / 'run_info.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
