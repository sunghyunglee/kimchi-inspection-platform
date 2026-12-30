"""detector/evaluate.py 의 지표 계산 테스트 (모델 없이 가짜 GT·예측으로)."""
import pytest

from detector.evaluate import (box_px, find_failures, iou, judge_photos, judge_r10, match_image, score_images,
                                score_subgroups, size_group)

BOX = (0.5, 0.5, 0.2, 0.2)
CLASSES = [0, 1, 2, 3, 5, 6]


def test_iou_same_and_apart():
    assert iou(BOX, BOX) == pytest.approx(1.0)
    assert iou(BOX, (0.9, 0.9, 0.1, 0.1)) == 0.0


def test_match_needs_same_class():
    gt_hit, pred_hit = match_image([(3, *BOX)], [(1, 0.9, *BOX)], 0.5)
    assert gt_hit == [False] and pred_hit == [False]


def test_match_one_gt_takes_highest_conf_only():
    preds = [(3, 0.6, *BOX), (3, 0.9, *BOX)]
    gt_hit, pred_hit = match_image([(3, *BOX)], preds, 0.5)
    assert gt_hit == [True]
    assert pred_hit == [False, True]  # 낮은 점수 중복 예측은 헛박스


def test_score_images_counts():
    images = [
        ([(3, *BOX), (1, 0.2, 0.2, 0.1, 0.1)], [(3, 0.9, *BOX)]),  # 벌레 맞춤, 플라스틱 놓침
        ([], [(1, 0.8, *BOX)]),                                     # 배경 사진의 헛박스
        ([(4, *BOX)], []),                                          # Class 4는 평가에서 뺀다
    ]
    rows, summary = score_images(images, CLASSES, 0.5)
    by_class = {r["class_id"]: r for r in rows}

    assert by_class[3]["tp"] == 1 and by_class[3]["recall"] == 1.0
    assert by_class[1]["fn"] == 1 and by_class[1]["fp"] == 1 and by_class[1]["recall"] == 0.0
    assert 4 not in by_class
    assert summary["image_miss_rate"] == 1.0  # 이물 있는 사진 1장 중 1장에서 놓침
    assert summary["fp_per_image"] == pytest.approx(round(1 / 3, 4))
    assert summary["recall"] == 0.5


def test_score_images_scores_every_class_with_objects():
    # 객체가 1개뿐인 Class도 점수를 내고 전체 합계에 들어간다 (개수가 적다고 빼지 않음)
    images = [([(3, *BOX), (0, 0.2, 0.2, 0.1, 0.1)], [(3, 0.9, *BOX)])]  # 벌레 1개 맞춤, 나뭇잎 1개 놓침
    rows, summary = score_images(images, CLASSES, 0.5)
    by_class = {r["class_id"]: r for r in rows}

    assert by_class[3]["instances"] == 1 and by_class[3]["recall"] == 1.0
    assert by_class[0]["instances"] == 1 and by_class[0]["recall"] == 0.0
    assert summary["recall"] == 0.5          # 두 Class 모두 합계에 들어감
    assert by_class[2]["instances"] == 0 and by_class[2]["recall"] is None   # 객체 0개는 계산 불가 → 빈칸


def test_find_failures_types():
    gts = [(2, *BOX), (5, 0.2, 0.2, 0.1, 0.1)]                   # 나뭇가지, 갈변
    preds = [(0, 0.7, *BOX), (1, 0.6, 0.9, 0.9, 0.05, 0.05)]     # 나뭇가지 자리에 나뭇잎, 빈 곳에 플라스틱
    kinds = {(f["kind"], f["type"], f["class_id"]) for f in find_failures(gts, preds, 0.5)}
    assert kinds == {("FN", "CLASS", 2), ("FN", "MISS", 5), ("FP", "CLASS", 0), ("FP", "BACKGROUND", 1)}


def test_find_failures_duplicate():
    failures = find_failures([(3, *BOX)], [(3, 0.9, *BOX), (3, 0.5, *BOX)], 0.5)
    assert [(f["kind"], f["type"]) for f in failures] == [("FP", "DUPLICATE")]


def test_box_px_and_size_group():
    px = box_px((0.5, 0.5, 0.01, 0.01), (2704, 4848), 640)   # 4848 → 640 축소: 가로 6.4px, 세로 약 3.6px
    assert px == pytest.approx((6.4 * 0.01 * 2704 * 640 / 4848) ** 0.5)
    assert size_group(px, [16, 32]) == "small"
    assert size_group(20, [16, 32]) == "medium" and size_group(40, [16, 32]) == "large"


def test_photos_found_all_partial_all_missed():
    images = [
        ([(3, *BOX)], [(3, 0.9, *BOX)]),                                  # 전부 찾음
        ([(3, *BOX), (1, 0.2, 0.2, 0.1, 0.1)], [(3, 0.9, *BOX)]),         # 일부 놓침
        ([(2, *BOX)], [(1, 0.9, 0.9, 0.9, 0.05, 0.05)]),                  # 전부 놓침 (헛박스만 있음)
        ([], []),                                                         # 깨끗한 사진은 세지 않음
    ]
    _, summary = score_images(images, CLASSES, 0.5)
    assert summary["photos"] == {"foreign": 3, "found_all": 1, "partial_miss": 1, "all_missed": 1}
    assert summary["image_miss_rate"] == pytest.approx(round(2 / 3, 4))   # 기존 지표는 그대로


def test_judge_r10_thresholds():
    assert judge_r10([], 0.3, 0.5) == "OK"
    assert judge_r10([0.29], 0.3, 0.5) == "OK"          # 0.3 미만은 버림
    assert judge_r10([0.3, 0.49], 0.3, 0.5) == "UNKNOWN"
    assert judge_r10([0.35, 0.5], 0.3, 0.5) == "NG"     # 0.5 이상이 하나라도 있으면 NG


def test_judge_photos_foreign_and_clean():
    images = [
        ([(3, *BOX)], [(3, 0.9, *BOX)]),        # 이물 → NG
        ([(3, *BOX)], [(3, 0.27, *BOX)]),       # 이물인데 0.3 미만뿐 → OK (놓침)
        ([], [(1, 0.4, *BOX)]),                 # 깨끗한데 0.3~0.5 → UNKNOWN
        ([], []),                               # 깨끗 → OK
    ]
    table = judge_photos(images, 0.3, 0.5)
    assert table["foreign"] == {"NG": 1, "UNKNOWN": 0, "OK": 1}
    assert table["clean"] == {"NG": 0, "UNKNOWN": 1, "OK": 1}


def test_score_subgroups_by_name_range():
    groups = [{"name": "파", "class_id": 6, "from": "250410_144000", "to": "250410_151159"},
              {"name": "고추", "class_id": 6, "from": "250410_151200", "to": "250410_153000"}]
    names = ["250410_150559000", "250410_152339000", "250411_100000000"]
    images = [
        ([(6, *BOX)], [(6, 0.9, *BOX)]),                    # 파 맞춤
        ([(6, *BOX)], []),                                  # 고추 놓침
        ([(2, *BOX)], [(6, 0.8, 0.9, 0.9, 0.05, 0.05)]),    # 다른 사진의 Class 6 헛박스 → 그 밖
    ]
    rows = {r["group"]: r for r in score_subgroups(names, images, groups, 0.5)}
    assert (rows["파"]["tp"], rows["파"]["fn"], rows["파"]["fp"]) == (1, 0, 0)
    assert (rows["고추"]["tp"], rows["고추"]["fn"]) == (0, 1)
    assert rows["그 밖"]["fp"] == 1 and rows["그 밖"]["instances"] == 0
