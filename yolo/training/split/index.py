"""manifest와 YOLO 라벨을 읽어 사진 목록을 만들고 촬영 세션을 붙인다."""
import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

Box = tuple[int, float, float, float, float]  # (class, x, y, w, h)


@dataclass
class Image:
    name: str          # 파일명 (예: 250410_144403911987.jpg)
    label_path: Path
    scene: str         # manifest scene_type
    boxes: list[Box]
    session: str = ""  # S01, S02, ...


def shot_time(name: str) -> datetime:
    """파일명 앞 13자리(YYMMDD_HHMMSS)를 촬영 시각으로 읽는다."""
    return datetime.strptime(name[:13], "%y%m%d_%H%M%S")


def read_label(path: Path) -> list[Box]:
    """YOLO TXT를 읽는다. 한 줄이 5칸이 아니면 오류로 멈춘다."""
    boxes = []
    for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 5:
            raise ValueError(f"{path.name} {no}번째 줄: 5칸이 아님 ({line!r})")
        boxes.append((int(parts[0]), *map(float, parts[1:])))
    return boxes


def load_images(manifest: Path) -> list[Image]:
    """manifest의 모든 행을 읽어 파일명 순으로 돌려준다. 라벨 경로는 manifest 폴더 기준."""
    base = manifest.parent
    with open(manifest, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    images = []
    for row in rows:
        label_path = base / row["label_relative_path"]
        images.append(Image(row["image_name"], label_path, row["scene_type"], read_label(label_path)))
    names = [img.name for img in images]
    if len(names) != len(set(names)):
        raise ValueError("manifest에 같은 파일명이 두 번 이상 있음")
    return sorted(images, key=lambda img: img.name)


def assign_sessions(images: list[Image], gap_minutes: int) -> dict[str, list[Image]]:
    """촬영 시각 순으로 보고, 날짜가 바뀌거나 앞 사진과 gap_minutes분을 넘게 벌어지면 새 세션."""
    sessions: dict[str, list[Image]] = {}
    prev = None
    number = 0
    for img in sorted(images, key=lambda i: shot_time(i.name)):
        t = shot_time(img.name)
        if prev is None or t.date() != prev.date() or (t - prev).total_seconds() > gap_minutes * 60:
            number += 1
        img.session = f"S{number:02d}"
        sessions.setdefault(img.session, []).append(img)
        prev = t
    return sessions


def merge_sessions(sessions: dict[str, list[Image]], groups: list[list[str]]) -> dict[str, list[Image]]:
    """사진 검사로 같은 실물이 확인된 세션들을 한 묶음으로 합친다. 묶음 이름은 'S03+S12'처럼 붙인다.

    합치기만 하고 쪼개지 않는다. 없는 세션이나 두 묶음에 들어간 세션이 있으면 멈춘다.
    """
    listed = [s for g in groups for s in g]
    unknown = sorted(set(listed) - set(sessions))
    if unknown:
        raise ValueError(f"없는 세션: {unknown}")
    if len(listed) != len(set(listed)):
        raise ValueError("한 세션이 두 묶음에 들어 있음")
    merged = {s: imgs for s, imgs in sessions.items() if s not in listed}
    for group in groups:
        name = "+".join(sorted(group))
        merged[name] = sorted((img for s in group for img in sessions[s]), key=lambda i: i.name)
        for img in merged[name]:
            img.session = name
    return dict(sorted(merged.items()))
