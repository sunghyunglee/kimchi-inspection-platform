from detector.label_rule import keep_lines


def test_keep_lines_removes_only_small_boxes_of_one_class():
    lines = ["5 0.5 0.5 0.01 0.01", "5 0.5 0.5 0.1 0.1", "2 0.5 0.5 0.01 0.01"]
    kept, removed = keep_lines(lines, (640, 640), 5, 16, 640)
    assert kept == ["5 0.5 0.5 0.1 0.1", "2 0.5 0.5 0.01 0.01"]   # 다른 Class의 작은 박스는 그대로
    assert removed == [(0, 6.4)]
