"""사진이 필요한 누수 검사: 3 MD5, 4 pHash, 5 이물 crop 유사도.

세트가 다른 사진(또는 같은 Class의 crop) 쌍만 센다. 0이 아니면 의심 쌍 목록을 PC에서 직접 보고 판단하고,
애매하면 두 세션을 합쳐 다시 배정한다. 이 검사가 끝나기 전에는 봉인하지 않는다.
"""
import hashlib
from pathlib import Path

import imagehash
import numpy as np
from PIL import Image as PILImage
from PIL import ImageOps

from split.index import Box, Image


def crop_box(photo: PILImage.Image, box: Box, min_px: int) -> PILImage.Image:
    """YOLO 박스를 픽셀로 바꿔 박스 안쪽만 자른다. min_px보다 작은 박스는 중심 기준으로 min_px까지 넓힌다."""
    w, h = photo.size
    _, cx, cy, bw, bh = box
    half_w = max(bw * w, min_px) / 2
    half_h = max(bh * h, min_px) / 2
    return photo.crop((round(max(0, cx * w - half_w)), round(max(0, cy * h - half_h)),
                       round(min(w, cx * w + half_w)), round(min(h, cy * h + half_h))))


def close_pairs(bits: np.ndarray, sets: list[str], max_distance: int) -> list[tuple[int, int, int]]:
    """세트가 다른 두 항목 중 해밍 거리가 max_distance 이하인 (i, j, 거리) 목록."""
    pairs = []
    for i in range(len(bits) - 1):
        dist = (bits[i + 1:] != bits[i]).sum(axis=1)
        for k in np.nonzero(dist <= max_distance)[0]:
            j = i + 1 + int(k)
            if sets[i] != sets[j]:
                pairs.append((i, j, int(dist[k])))
    return pairs


def image_checks(images: list[Image], assignment: dict[str, str], images_dir: Path, cfg: dict) -> tuple[dict[str, int], list[dict]]:
    """검사 3·4·5의 의심 쌍 수와, PC에서 확인할 의심 쌍 목록을 돌려준다."""
    ic = cfg["image_check"]
    missing = [img.name for img in images if not (images_dir / img.name).is_file()]
    if missing:
        raise FileNotFoundError(f"사진 {len(missing)}장이 {images_dir}에 없음 (예: {missing[:3]})")

    sets = [assignment[img.name] for img in images]
    digests, photo_bits, crops = [], [], []          # crops: (Class, 사진 번호, 박스 번호, 해시 비트)
    for n, img in enumerate(images):
        path = images_dir / img.name
        digests.append(hashlib.md5(path.read_bytes()).hexdigest())
        with PILImage.open(path) as raw:
            photo = ImageOps.exif_transpose(raw).convert("RGB")
        photo_bits.append(imagehash.phash(photo).hash.flatten())
        for b, box in enumerate(img.boxes):
            if box[0] in cfg["rules"]["eval_classes"]:
                crop = crop_box(photo, box, ic["crop_min_px"])
                crops.append((box[0], n, b, imagehash.phash(crop).hash.flatten()))

    rows = []

    def add(check, i, j, distance, cls="", box_i="", box_j=""):
        rows.append({"check": check, "class": cls, "distance": distance,
                     "image_a": images[i].name, "set_a": sets[i], "box_a": box_i,
                     "image_b": images[j].name, "set_b": sets[j], "box_b": box_j})

    for i in range(len(images)):                     # 3. 완전히 같은 파일
        for j in range(i + 1, len(images)):
            if digests[i] == digests[j] and sets[i] != sets[j]:
                add("3_md5", i, j, 0)
    for i, j, d in close_pairs(np.array(photo_bits), sets, ic["phash_max_distance"]):   # 4. 거의 같은 사진
        add("4_phash", i, j, d)
    for cls in sorted({c[0] for c in crops}):        # 5. 같은 Class의 거의 같은 이물
        group = [c for c in crops if c[0] == cls]
        bits = np.array([c[3] for c in group])
        for a, b, d in close_pairs(bits, [sets[c[1]] for c in group], ic["crop_phash_max_distance"]):
            add("5_crop", group[a][1], group[b][1], d, cls, group[a][2], group[b][2])

    counts = {k: sum(1 for r in rows if r["check"] == k) for k in ("3_md5", "4_phash", "5_crop")}
    return counts, rows
