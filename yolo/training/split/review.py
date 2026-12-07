"""사람이 직접 본 검사 5(같은 소품 의심) 판정을 반영한다. 기준값(image_check)은 바꾸지 않는다.

판정 파일(CSV) 열: class, image_a, box_a, image_b, box_b, verdict, reviewed_by, note
- verdict는 same(같은 물건) 또는 different(다른 물건)만 쓴다.
- different: 누수가 아니므로 5_crop에서 뺀다.
- same이고 두 세트가 allow_same_sets에 있으면(예: Train–Bridge): 알려진 한계로 기록하고 봉인은 허용한다.
- 그 밖의 same(Val·Test가 끼는 경우)과 판정이 없는 쌍은 5_crop에 남아 봉인을 막는다.
"""
import csv
from pathlib import Path

VERDICTS = {"same", "different"}


def pair_key(row: dict) -> tuple:
    """Class와 두 (사진, 박스)로 쌍을 식별한다. A·B 순서는 상관없다."""
    a = (row["image_a"], str(row["box_a"]))
    b = (row["image_b"], str(row["box_b"]))
    return (str(row["class"]), *sorted([a, b]))


def load_review(path: Path) -> dict[tuple, str]:
    """판정 파일을 읽는다. 파일이 없으면 빈 판정."""
    if not path.is_file():
        return {}
    review = {}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["verdict"] not in VERDICTS:
                raise ValueError(f"판정은 same 또는 different만 씀: {row}")
            key = pair_key(row)
            if key in review:
                raise ValueError(f"같은 쌍이 두 번 판정됨: {key}")
            review[key] = row["verdict"]
    return review


def apply_review(rows: list[dict], review: dict[tuple, str], allow_same_sets: list[list[str]]) -> tuple[int, list[dict]]:
    """5_crop 의심 쌍 중 봉인을 막는 수와, 한계로 기록할 같음 쌍 목록을 돌려준다."""
    allowed = {frozenset(pair) for pair in allow_same_sets}
    blocking, known = 0, []
    for row in rows:
        if row["check"] != "5_crop":
            continue
        verdict = review.get(pair_key(row))
        if verdict == "different":
            continue
        if verdict == "same" and frozenset((row["set_a"], row["set_b"])) in allowed:
            known.append(row)
            continue
        blocking += 1
    return blocking, known
