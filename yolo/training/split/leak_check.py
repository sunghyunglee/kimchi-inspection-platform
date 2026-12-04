"""분할 후 자동 누수 검사. 검사 결과가 하나라도 0이 아니면 분할은 무효다.

라벨만으로 하는 검사(이 파일 앞부분): 1 세션·구간 겹침, 2 파일명 겹침, 6 Class 4 박스, 7 합계 불일치
사진이 필요한 검사(3 MD5, 4 pHash, 5 crop 유사도)는 다음 단계에서 추가한다.
"""
from pathlib import PurePath

from split.assign import piece_groups
from split.index import Image


def check_sessions(sessions: dict[str, list[Image]], assignment: dict[str, str], cfg: dict) -> int:
    """1. 세션이 두 세트 이상에 걸친 수 + 조각 세션에서 촬영 순서(Train→Val→Test→Bridge)를 어긴 수."""
    rules = cfg["rules"]
    order = rules["piece_order"]
    bad = 0
    for name, imgs in sessions.items():
        if name == rules["piece_session"]:
            for group in piece_groups(imgs, rules["piece_groups"]).values():
                ranks = [order.index(assignment[i.name]) for i in group]
                bad += sum(1 for a, b in zip(ranks, ranks[1:]) if b < a)
        elif len({assignment[i.name] for i in imgs}) > 1:
            bad += 1
    return bad


def check_filenames(assignment: dict[str, str]) -> int:
    """2. 확장자를 뺀 같은 파일명이 두 세트 이상에 있는 수."""
    sets_by_stem: dict[str, set[str]] = {}
    for name, s in assignment.items():
        sets_by_stem.setdefault(PurePath(name).stem, set()).add(s)
    return sum(1 for v in sets_by_stem.values() if len(v) > 1)


def check_class4(images: list[Image]) -> int:
    """6. Class 4(고무장갑) 박스 수. 고무장갑은 배경 처리이므로 0이어야 한다."""
    return sum(1 for img in images for box in img.boxes if box[0] == 4)


def check_totals(images: list[Image], assignment: dict[str, str], cfg: dict) -> int:
    """7. 사진 수·박스 수가 설정의 기대값과 다르거나, 배정이 빠지거나 남는 수."""
    expected = cfg["expected"]
    names = {img.name for img in images}
    bad = abs(len(images) - expected["images"]) + abs(sum(len(i.boxes) for i in images) - expected["boxes"])
    bad += len(names ^ set(assignment))
    bad += sum(1 for s in assignment.values() if s not in cfg["sets"])
    return bad


def label_checks(images: list[Image], sessions: dict[str, list[Image]], assignment: dict[str, str], cfg: dict) -> dict[str, int]:
    return {
        "1_session_overlap": check_sessions(sessions, assignment, cfg),
        "2_filename_overlap": check_filenames(assignment),
        "6_class4_boxes": check_class4(images),
        "7_total_mismatch": check_totals(images, assignment, cfg),
    }
