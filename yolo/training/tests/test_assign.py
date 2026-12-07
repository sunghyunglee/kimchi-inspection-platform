"""가짜 세션으로 split/assign.py를 검사한다 (실제 데이터는 쓰지 않음)."""
from pathlib import Path

import pytest

from split.assign import make_split
from split.index import Image, merge_sessions

SETS = ["train", "val", "test", "bridge"]


def img(name, boxes, scene="kimchi_with_target"):
    return Image(name, Path("x.txt"), scene, boxes)


def fake_sessions():
    """조각 세션 P(파 4 · 고추 4), Train 고정 세션 T, 자유 세션 A~D (크기 5·6·7·8)."""
    pa = [img(f"250410_10000{i}000000.jpg", [(6, .5, .5, .1, .1)]) for i in range(4)]
    gochu = [img(f"250410_10100{i}000000.jpg", [(6, .5, .5, .1, .1)]) for i in range(4)]
    sessions = {"P": pa + gochu, "T": [img(f"250513_01000{i}000000.jpg", [(1, .5, .5, .1, .1)], "object_only") for i in range(3)]}
    for s, (day, k) in {"A": ("250411", 5), "B": ("250412", 6), "C": ("250413", 7), "D": ("250414", 8)}.items():
        sessions[s] = [img(f"{day}_1000{i:02d}000000.jpg", [(1, .5, .5, .1, .1)]) for i in range(k)]
    return sessions


def fake_cfg(**rule_overrides):
    rules = {
        "train_only_sessions": ["T"],
        "piece_session": "P",
        "piece_groups": {"pa": {"first": "250410_100000", "last": "250410_100999"},
                         "gochu": {"first": "250410_101000", "last": "250410_101999"}},
        "piece_order": SETS,
        "piece_min": 1,
        "bridge_images": 9,
        "test_images": [7, 8],
        "train_min_ratio_non_bridge": 0.3,
        "train_min_box_ratio": 0.1,
        "min_empty_images": {"test": 0, "bridge": 0},
        "eval_classes": [1, 6],
    }
    rules.update(rule_overrides)
    return {"seed": 42, "sets": SETS, "rules": rules}


def test_result_follows_rules():
    sessions = fake_sessions()
    result = make_split(sessions, fake_cfg())
    a = result["assignment"]
    count = {k: sum(1 for v in a.values() if v == k) for k in SETS}
    assert len(a) == sum(len(v) for v in sessions.values())          # 모든 사진이 정확히 한 번 배정
    assert count["bridge"] == 9 and 7 <= count["test"] <= 8           # 장수 규칙
    assert all(a[i.name] == "train" for i in sessions["T"])           # Train 고정 세션
    for s in "ABCD":                                                  # 자유 세션은 쪼개지지 않음
        assert len({a[i.name] for i in sessions[s]}) == 1
    for group in (sessions["P"][:4], sessions["P"][4:]):              # 조각은 촬영 순서대로 Train→Val→Test→Bridge
        order = [SETS.index(a[i.name]) for i in group]
        assert order == sorted(order) and set(order) == {0, 1, 2, 3}


def test_same_result_every_time():
    assert make_split(fake_sessions(), fake_cfg())["assignment"] == make_split(fake_sessions(), fake_cfg())["assignment"]


def test_impossible_rules_stop():
    with pytest.raises(ValueError):
        make_split(fake_sessions(), fake_cfg(bridge_images=100))


def test_merged_train_only_session_goes_to_train():
    sessions = merge_sessions(fake_sessions(), [["A", "T"]])       # T(Train 고정)와 합친 A도 Train
    a = make_split(sessions, fake_cfg())["assignment"]
    assert {a[i.name] for i in sessions["A+T"]} == {"train"}


def test_train_or_bridge_session_never_in_val_or_test():
    for s in "ABCD":
        a = make_split(fake_sessions(), fake_cfg(train_or_bridge_sessions=[s]))["assignment"]
        assert {a[i.name] for i in fake_sessions()[s]} <= {"train", "bridge"}


def test_val_range_and_fixed_piece_sizes():
    sizes = {"train": 1, "val": 1, "test": 1, "bridge": 1}
    result = make_split(fake_sessions(), fake_cfg(val_images=[5, 8], piece_sizes=sizes))
    count = {k: sum(1 for v in result["assignment"].values() if v == k) for k in SETS}
    assert 5 <= count["val"] <= 8
    assert result["piece_sizes"] == sizes
    with pytest.raises(ValueError):
        make_split(fake_sessions(), fake_cfg(piece_sizes={"train": 1, "val": 1, "test": 1, "bridge": 2}))
