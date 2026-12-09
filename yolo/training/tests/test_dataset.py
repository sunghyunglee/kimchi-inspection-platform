"""detector/dataset.py 테스트 (가짜 사진·라벨, 원본 데이터 없이)."""
import pytest
import yaml

from detector.dataset import build_set, main, split_config_path, write_data_yaml
from split.config import project_path
from split.index import Image


@pytest.fixture
def raw(tmp_path):
    """가짜 원본: 사진 2장(내용은 아무 바이트) + 라벨 2개(하나는 빈 TXT = 배경)."""
    images_dir, labels_dir = tmp_path / "images", tmp_path / "labels"
    images_dir.mkdir()
    labels_dir.mkdir()
    labels = {"a.jpg": "3 0.5 0.5 0.1 0.1\n", "b.jpg": ""}
    images = {}
    for name, text in labels.items():
        (images_dir / name).write_bytes(b"jpg")
        label = labels_dir / name.replace(".jpg", ".txt")
        label.write_text(text, encoding="utf-8")
        images[name] = Image(name, label, "scene", [])
    return images, images_dir, tmp_path / "out"


def test_build_set_links_images_and_copies_labels(raw):
    images, images_dir, out = raw
    assert build_set("train", ["a.jpg", "b.jpg"], images, images_dir, out) == 2

    link = out / "train" / "images" / "a.jpg"
    assert link.is_symlink() and link.resolve() == (images_dir / "a.jpg").resolve()
    assert (out / "train" / "labels" / "a.txt").read_text(encoding="utf-8") == "3 0.5 0.5 0.1 0.1\n"
    assert (out / "train" / "labels" / "b.txt").read_text(encoding="utf-8") == ""  # 빈 TXT 유지


def test_build_set_rebuild_keeps_originals(raw):
    images, images_dir, out = raw
    build_set("train", ["a.jpg", "b.jpg"], images, images_dir, out)
    build_set("train", ["a.jpg"], images, images_dir, out)

    assert sorted(p.name for p in (out / "train" / "images").iterdir()) == ["a.jpg"]
    assert (images_dir / "b.jpg").is_file()  # 원본은 지워지지 않음


def test_build_set_missing_file_stops_before_writing(raw):
    images, images_dir, out = raw
    with pytest.raises(FileNotFoundError):
        build_set("train", ["a.jpg", "zzz.jpg"], images, images_dir, out)
    assert not (out / "train").exists()


def test_write_data_yaml_only_given_sets(tmp_path):
    path = write_data_yaml(tmp_path, ["train", "val"], {0: "나뭇잎·종이", 4: "고무장갑"})
    data = yaml.safe_load(path.read_text(encoding="utf-8"))

    assert data["path"] == str(tmp_path.resolve())
    assert data["train"] == "train/images" and data["val"] == "val/images"
    assert "test" not in data
    assert data["names"] == {0: "나뭇잎·종이", 4: "고무장갑"}


def test_open_without_purpose_is_rejected():
    with pytest.raises(SystemExit):
        main(["--open", "test"])
        


def test_split_config_path_follows_data_yaml(tmp_path):
    new = write_data_yaml(tmp_path, ["train"], {0: "나뭇잎·종이"}, "configs/split_other.yaml")
    assert yaml.safe_load(new.read_text(encoding="utf-8"))["split_config"] == "configs/split_other.yaml"
    assert split_config_path(new) == project_path("configs/split_other.yaml")

    (tmp_path / "old").mkdir()
    old = write_data_yaml(tmp_path / "old", ["train"], {0: "나뭇잎·종이"})  # 예전 data.yaml (split_config 없음)
    assert split_config_path(old) == project_path("configs/split.yaml")
