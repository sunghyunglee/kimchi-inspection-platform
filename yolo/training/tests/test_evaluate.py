"""detector/evaluate.py 의 지표 계산 테스트 (모델 없이 가짜 GT·예측으로)."""
import pytest

from detector.evaluate import box_px, find_failures, iou, match_image, score_images, size_group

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
    rows, summary = score_images(images, CLASSES, 0.5, min_instances=1)
    by_class = {r["class_id"]: r for r in rows}

    assert by_class[3]["tp"] == 1 and by_class[3]["recall"] == 1.0
    assert by_class[1]["fn"] == 1 and by_class[1]["fp"] == 1 and by_class[1]["recall"] == 0.0
    assert 4 not in by_class
    assert summary["image_miss_rate"] == 1.0  # 이물 있는 사진 1장 중 1장에서 놓침
    assert summary["fp_per_image"] == pytest.approx(round(1 / 3, 4))
    assert summary["recall"] == 0.5


def test_score_images_small_class_is_na():
    rows, summary = score_images([([(3, *BOX)], [(3, 0.9, *BOX)])], CLASSES, 0.5, min_instances=10)
    assert {r["class_id"]: r["recall"] for r in rows}[3] == "N/A"
    assert 3 in summary["na_classes"]


def test_find_failures_types():
    gts = [(2, *BOX), (5, 0.2, 0.2, 0.1, 0.1)]                   # 나뭇가지, 갈변
    preds = [(0, 0.7, *BOX), (1, 0.6, 0.9, 0.9, 0.05, 0.05)]     # 나뭇가지 자리에 나뭇잎, 빈 곳에 플라스틱
    kinds = {(f["kind"], f["type"], f["class_id"]) for f in find_failures(gts, preds, 0.5)}
    assert kinds == {("FN", "CLASS", 2), ("FN", "MISS", 5), ("FP", "CLASS", 0), ("FP", "BACKGROUND", 1)}


def test_find_failures_duplicate():
    failures = find_failures([(3, *BOX)], [(3, 0.9, *BOX), (3, 0.5, *BOX)], 0.5)
    assert [(f["kind"], f["type"]) for f in failures] == [("FP", "DUPLICATE")]


def test_box_px_and_size_group():
    px = box_px((0.5, 0.5, 0.01, 0.01), (2704, 4848), 960)   # 4848 → 960 축소: 가로 9.6px, 세로 약 5.4px
    assert px == pytest.approx((9.6 * 0.01 * 2704 * 960 / 4848) ** 0.5)
    assert size_group(px, [16, 32]) == "small"
    assert size_group(20, [16, 32]) == "medium" and size_group(40, [16, 32]) == "large"
    