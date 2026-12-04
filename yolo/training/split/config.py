"""설정 파일(configs/split.yaml)을 읽는다. 경로는 프로젝트 폴더 기준."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_config(path: Path = ROOT / "configs" / "split.yaml") -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def project_path(relative: str) -> Path:
    return ROOT / relative
