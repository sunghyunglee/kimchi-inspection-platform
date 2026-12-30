from detector.diagnose import class_recall, merged_box, miss_type, parse_numbers, to_crop, touch_groups, zoom_crop


def test_miss_type_each_cause():
    gt = (2, 0.5, 0.5, 0.1, 0.1)
    assert miss_type(gt, [(1, 0.9, 0.5, 0.5, 0.1, 0.1)], [False], 0.25, 0.5) == ("CLASS", 0.9)
    assert miss_type(gt, [(2, 0.8, 0.5, 0.5, 0.1, 0.1)], [True], 0.25, 0.5) == ("TAKEN", 0.8)
    assert miss_type(gt, [(2, 0.7, 0.55, 0.5, 0.1, 0.1)], [False], 0.25, 0.5) == ("SHIFT", 0.7)
    assert miss_type(gt, [(2, 0.12, 0.5, 0.5, 0.1, 0.1)], [False], 0.25, 0.5) == ("LOWCONF", 0.12)
    assert miss_type(gt, [(2, 0.9, 0.9, 0.9, 0.1, 0.1)], [False], 0.25, 0.5) == ("MISS", 0.0)


def test_parse_numbers_ranges():
    assert parse_numbers("1-3, 7,10-10") == {1, 2, 3, 7, 10}
    assert parse_numbers("") == set()


def test_touch_groups_and_merged_box():
    a, b, c = (0.10, 0.10, 0.10, 0.10), (0.18, 0.10, 0.10, 0.10), (0.80, 0.80, 0.05, 0.05)
    groups = touch_groups([a, b, c])
    assert sorted(len(g) for g in groups) == [1, 2]
    cx, cy, w, h = merged_box([a, b])
    assert abs(w - 0.18) < 1e-9 and abs(h - 0.10) < 1e-9 and abs(cx - 0.14) < 1e-9


def test_zoom_crop_and_to_crop():
    shape = (3000, 4000)
    gt = (5, 0.99, 0.5, 0.01, 0.01)
    assert zoom_crop(gt, shape, 1) == (0, 0, 4000, 3000)
    x1, y1, x2, y2 = zoom_crop(gt, shape, 4)
    assert (x2 - x1, y2 - y1) == (1000, 1000) and x2 == 4000      # 오른쪽 끝이면 안쪽으로 밀림
    cx, cy, w, h = to_crop(gt[1:], shape, (x1, y1, x2, y2))
    assert abs(w - 0.04) < 1e-9 and abs(h - 0.03) < 1e-9 and abs(cy - 0.5) < 1e-9


def test_class_recall_by_size():
    shape = (640, 640)
    gts = [(5, 0.2, 0.2, 0.01, 0.01), (5, 0.6, 0.6, 0.05, 0.05), (2, 0.8, 0.8, 0.1, 0.1)]
    preds = [(5, 0.9, 0.6, 0.6, 0.05, 0.05), (5, 0.1, 0.2, 0.2, 0.01, 0.01)]   # 작은 것은 conf 0.25 미만
    table = class_recall([(gts, preds, shape)], 5, 0.25, 0.5, 640)
    assert table["전체"] == [2, 1]
    assert table["0~8"] == [1, 0] and table["32~"] == [1, 1]
