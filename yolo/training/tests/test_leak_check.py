"""가짜 데이터로 split/leak_check.py의 라벨 검사를 검사한다. 일부러 누수를 넣어 잡아내는지 본다."""
from split.assign import make_split
from split.leak_check import label_checks
from tests.test_assign import fake_cfg, fake_sessions, img


def setup():
    sessions = fake_sessions()
    images = [i for v in sessions.values() for i in v]
    cfg = fake_cfg()
    cfg["expected"] = {"images": len(images), "boxes": sum(len(i.boxes) for i in images)}
    return sessions, images, cfg, make_split(sessions, cfg)["assignment"]


def test_clean_split_has_zero():
    sessions, images, cfg, a = setup()
    assert label_checks(images, sessions, a, cfg) == {
        "1_session_overlap": 0, "2_filename_overlap": 0, "6_class4_boxes": 0, "7_total_mismatch": 0}


def test_detects_split_session_and_bad_piece_order():
    sessions, images, cfg, a = setup()
    a = dict(a)
    first_a = sessions["A"][0].name
    a[first_a] = "test" if a[first_a] != "test" else "val"            # 세션 A를 두 세트로 쪼갬
    pa = sessions["P"][:4]
    a[pa[0].name], a[pa[-1].name] = a[pa[-1].name], a[pa[0].name]      # 파 구간 순서를 뒤집음
    result = label_checks(images, sessions, a, cfg)
    assert result["1_session_overlap"] >= 2


def test_detects_class4_and_missing_image():
    sessions, images, cfg, a = setup()
    images = images + [img("250415_100000000000.jpg", [(4, .5, .5, .1, .1)])]
    result = label_checks(images, sessions, a, cfg)
    assert result["6_class4_boxes"] == 1
    assert result["7_total_mismatch"] > 0


def test_detects_same_stem_in_two_sets():
    sessions, images, cfg, a = setup()
    a = dict(a)
    name = sessions["A"][0].name
    other = "bridge" if a[name] != "bridge" else "train"
    a[name.replace(".jpg", ".png")] = other
    assert label_checks(images, sessions, a, cfg)["2_filename_overlap"] == 1
