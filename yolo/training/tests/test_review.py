"""split/review.py: 사람 판정이 5_crop에 맞게 반영되는지 검사한다."""
import pytest

from split.review import apply_review, load_review

HEADER = "class,image_a,box_a,image_b,box_b,verdict,reviewed_by,note\n"
ALLOW = [["train", "bridge"]]


def row(set_a, set_b, a="a.jpg", b="b.jpg"):
    return {"check": "5_crop", "class": 1, "distance": 8, "image_a": a, "set_a": set_a, "box_a": 0,
            "image_b": b, "set_b": set_b, "box_b": 1}


def write(tmp_path, lines):
    path = tmp_path / "review.csv"
    path.write_text(HEADER + "".join(lines), encoding="utf-8")
    return path


def test_verdicts(tmp_path):
    review = load_review(write(tmp_path, ["1,b.jpg,1,a.jpg,0,same,me,\n",          # A·B 순서가 바뀌어도 같은 쌍
                                          "1,c.jpg,0,d.jpg,1,different,me,\n"]))
    assert apply_review([row("bridge", "train")], review, ALLOW) == (0, [row("bridge", "train")])   # 허용된 세트: 한계로 기록
    assert apply_review([row("val", "train")], review, ALLOW) == (1, [])          # Val이 끼면 같음은 봉인을 막음
    assert apply_review([row("test", "train", "c.jpg", "d.jpg")], review, ALLOW) == (0, [])        # 다름은 누수 아님
    assert apply_review([row("test", "train", "e.jpg", "f.jpg")], review, ALLOW) == (1, [])        # 판정 없음은 막음


def test_no_file_means_no_verdicts(tmp_path):
    assert load_review(tmp_path / "none.csv") == {}


def test_bad_or_duplicate_verdict_stops(tmp_path):
    with pytest.raises(ValueError):
        load_review(write(tmp_path, ["1,a.jpg,0,b.jpg,1,maybe,me,\n"]))
    with pytest.raises(ValueError):
        load_review(write(tmp_path, ["1,a.jpg,0,b.jpg,1,same,me,\n", "1,b.jpg,1,a.jpg,0,different,me,\n"]))
