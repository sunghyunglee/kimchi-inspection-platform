"""detector/train.py 의 학습 전 확인 테스트 (실제 학습은 하지 않음)."""
import pytest
import yaml

from detector.train import check_dataset, load_train_config
from split.seal import list_hash

NAMES = {"train": ["a.jpg", "b.jpg"], "val": ["c.jpg"]}


@pytest.fixture
def dataset(tmp_path):
    """가짜 데이터셋 폴더 + data.yaml + 그 목록으로 만든 봉인 정보."""
    for s, names in NAMES.items():
        (tmp_path / s / "images").mkdir(parents=True)
        for n in names:
            (tmp_path / s / "images" / n).write_bytes(b"jpg")
    data = {"path": str(tmp_path), "train": "train/images", "val": "val/images", "names": {0: "x"}}
    data_yaml = tmp_path / "data.yaml"
    data_yaml.write_text(yaml.safe_dump(data), encoding="utf-8")
    seal = {"version": "split_test", "list_sha256": {s: list_hash(n) for s, n in NAMES.items()}}
    return tmp_path, data_yaml, seal


def write_config(tmp_path, cfg):
    path = tmp_path / "baseline.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return path


def test_load_train_config_ok(tmp_path):
    cfg = load_train_config(write_config(tmp_path, {"data": "d.yaml", "model": "yolo11n.pt", "epochs": 70}))
    assert cfg["epochs"] == 70


def test_load_train_config_requires_data_and_model(tmp_path):
    with pytest.raises(KeyError):
        load_train_config(write_config(tmp_path, {"model": "yolo11n.pt"}))


def test_load_train_config_rejects_run_folder_keys(tmp_path):
    with pytest.raises(ValueError):
        load_train_config(write_config(tmp_path, {"data": "d.yaml", "model": "yolo11n.pt", "name": "x"}))


def test_check_dataset_matches_seal(dataset):
    _, data_yaml, seal = dataset
    assert check_dataset(data_yaml, seal) == seal["list_sha256"]


def test_check_dataset_detects_changed_list(dataset):
    root, data_yaml, seal = dataset
    (root / "train" / "images" / "extra.jpg").write_bytes(b"jpg")
    with pytest.raises(ValueError):
        check_dataset(data_yaml, seal)


def test_check_dataset_blocks_test_set(dataset):
    _, data_yaml, seal = dataset
    data = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    data["test"] = "test/images"
    data_yaml.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(PermissionError):
        check_dataset(data_yaml, seal)
        