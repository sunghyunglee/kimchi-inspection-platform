"""가짜 사진(부드러운 난수 무늬)으로 split/image_check.py를 검사한다. 실제 사진은 쓰지 않는다."""
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image as PILImage

from split.image_check import image_checks
from tests.test_assign import img

CFG = {"rules": {"eval_classes": [1, 3]},
       "image_check": {"phash_max_distance": 5, "crop_phash_max_distance": 8, "crop_min_px": 16}}
BUG_BOX = (3, 0.5, 0.5, 0.5, 0.5)          # 128x128 사진의 가운데 32~96px


def noise(seed, size=128):
    """seed마다 다른 부드러운 무늬. 8x8 난수를 크게 늘려 실제 사진처럼 완만하게 만든다."""
    small = np.random.default_rng(seed).integers(0, 256, (8, 8, 3), dtype=np.uint8)
    return np.array(PILImage.fromarray(small).resize((size, size), PILImage.BILINEAR))


def save(folder: Path, name: str, pixels: np.ndarray):
    PILImage.fromarray(pixels).save(folder / name, quality=95)


def test_clean_photos_have_zero(tmp_path):
    images = [img(f"25041{i}_100000000000.jpg", [BUG_BOX]) for i in range(4)]
    for i, im in enumerate(images):
        save(tmp_path, im.name, noise(i))
    assignment = dict(zip([i.name for i in images], ["train", "val", "test", "bridge"]))
    counts, rows = image_checks(images, assignment, tmp_path, CFG)
    assert counts == {"3_md5": 0, "4_phash": 0, "5_crop": 0} and rows == []


def test_detects_copy_and_brightened_copy_across_sets(tmp_path):
    a, b, c, d = (img(f"25041{i}_100000000000.jpg", []) for i in range(4))
    save(tmp_path, a.name, noise(1))
    shutil.copy(tmp_path / a.name, tmp_path / b.name)                                   # 똑같은 파일
    save(tmp_path, c.name, np.clip(noise(1).astype(int) + 8, 0, 255).astype(np.uint8))   # 살짝 밝게 다시 저장
    save(tmp_path, d.name, noise(2))
    assignment = {a.name: "train", b.name: "val", c.name: "test", d.name: "test"}
    counts, rows = image_checks([a, b, c, d], assignment, tmp_path, CFG)
    assert counts["3_md5"] == 1                       # a·b
    assert counts["4_phash"] == 3                     # a·b, a·c, b·c (d는 다른 사진)


def test_same_set_duplicates_are_not_counted(tmp_path):
    a, b = img("250411_100000000000.jpg", []), img("250411_100100000000.jpg", [])
    save(tmp_path, a.name, noise(1))
    shutil.copy(tmp_path / a.name, tmp_path / b.name)
    counts, _ = image_checks([a, b], {a.name: "train", b.name: "train"}, tmp_path, CFG)
    assert counts == {"3_md5": 0, "4_phash": 0, "5_crop": 0}


def test_detects_same_object_in_different_photos(tmp_path):
    patch = noise(99, 64)
    images = []
    for i in range(3):
        pixels = noise(i)
        if i < 2:
            pixels[32:96, 32:96] = patch              # 같은 벌레를 다른 사진 두 장에 붙임
        images.append(img(f"25041{i}_100000000000.jpg", [BUG_BOX]))
        save(tmp_path, images[-1].name, pixels)
    assignment = {images[0].name: "train", images[1].name: "test", images[2].name: "val"}
    counts, rows = image_checks(images, assignment, tmp_path, CFG)
    assert counts["5_crop"] == 1 and counts["4_phash"] == 0
    assert (rows[0]["image_a"], rows[0]["image_b"], rows[0]["class"]) == (images[0].name, images[1].name, 3)


def test_missing_photo_stops(tmp_path):
    with pytest.raises(FileNotFoundError):
        image_checks([img("250411_100000000000.jpg", [])], {"250411_100000000000.jpg": "train"}, tmp_path, CFG)
