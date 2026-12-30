"""split/import_split.py 테스트 (가짜 zip·라벨, 원본 데이터 없이)."""
import json
import zipfile

import pytest

from split.import_split import check_sets, read_zip_sets, write_imported
from split.index import Image
from split.seal import list_hash

SETS = {"train": {"images": "d/images/train/", "labels": "d/labels/train/"},
        "test": {"images": "d/images/test/", "labels": "d/labels/test/"}}
CFG = {"version": "split_v0", "source": {"zip": "x.zip"}, "seal": {"open_limit": {"test": 1}}}


@pytest.fixture
def fake(tmp_path):
    """가짜 zip(train a·b, test c, b는 라벨 TXT 없음)과 같은 내용의 manifest 라벨."""
    zip_path = tmp_path / "team.zip"
    with zipfile.ZipFile(zip_path, "w") as z:
        for s, n in [("train", "a"), ("train", "b"), ("test", "c")]:
            z.writestr(f"d/images/{s}/{n}.jpg", b"jpg")
        z.writestr("d/labels/train/a.txt", "3 0.5 0.5 0.1 0.1\n")
        z.writestr("d/labels/test/c.txt", "1 0.2 0.2 0.1 0.1\n")
    texts = {"a.jpg": "3 0.5 0.5 0.1 0.1\n", "b.jpg": "", "c.jpg": "1 0.2 0.2 0.1 0.1\n"}
    images = {}
    for name, text in texts.items():
        label = tmp_path / name.replace(".jpg", ".txt")
        label.write_text(text, encoding="utf-8")
        images[name] = Image(name, label, "scene", [])
    return zip_path, images


def test_read_zip_sets_lists_images_and_labels(fake):
    zip_path, _ = fake
    sets = read_zip_sets(zip_path, SETS)
    assert sets == {"train": {"a.jpg": "3 0.5 0.5 0.1 0.1\n", "b.jpg": ""}, "test": {"c.jpg": "1 0.2 0.2 0.1 0.1\n"}}


def test_check_sets_passes_when_same(fake):
    zip_path, images = fake
    check_sets(read_zip_sets(zip_path, SETS), images)


def test_check_sets_stops_on_label_diff_missing_or_duplicate(fake):
    zip_path, images = fake
    sets = read_zip_sets(zip_path, SETS)
    with pytest.raises(ValueError, match="label_diff"):
        check_sets({**sets, "test": {"c.jpg": "2 0.2 0.2 0.1 0.1\n"}}, images)
    with pytest.raises(ValueError, match="missing"):
        check_sets({"train": sets["train"]}, images)
    with pytest.raises(ValueError, match="duplicate"):
        check_sets({**sets, "val": {"a.jpg": "3 0.5 0.5 0.1 0.1\n"}}, images)


def test_write_imported_writes_lists_and_refuses_overwrite(tmp_path):
    out = tmp_path / "split_v0"
    seal = write_imported({"train": ["b.jpg", "a.jpg"], "test": ["c.jpg"]}, out, CFG)

    assert (out / "train.txt").read_text(encoding="utf-8").split() == ["a.jpg", "b.jpg"]
    assert seal["list_sha256"]["train"] == list_hash(["a.jpg", "b.jpg"])
    assert json.loads((out / "seal.json").read_text(encoding="utf-8"))["checks"] == "not_run"
    with pytest.raises(FileExistsError):
        write_imported({"train": ["a.jpg"]}, out, CFG)
