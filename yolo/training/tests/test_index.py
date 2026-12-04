"""가짜 데이터로 split/index.py를 검사한다 (실제 데이터는 쓰지 않음)."""
import pytest

from split.index import assign_sessions, load_images, read_label

HEADER = "image_name,label_relative_path,scene_type\n"


def make_data(tmp_path, items):
    """items: [(파일명, 라벨 내용, 장면)] → 가짜 manifest와 라벨 파일을 만든다."""
    (tmp_path / "labels").mkdir()
    lines = [HEADER]
    for name, label, scene in items:
        txt = name.replace(".jpg", ".txt")
        (tmp_path / "labels" / txt).write_text(label, encoding="utf-8")
        lines.append(f"{name},labels/{txt},{scene}\n")
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("".join(lines), encoding="utf-8")
    return manifest


def test_read_label(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("1 0.5 0.5 0.1 0.2\n\n6 0.1 0.2 0.03 0.04\n", encoding="utf-8")
    assert read_label(p) == [(1, 0.5, 0.5, 0.1, 0.2), (6, 0.1, 0.2, 0.03, 0.04)]


def test_read_label_bad_line(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("1 0.5 0.5 0.1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_label(p)


def test_sessions_split_on_gap_and_date(tmp_path):
    box = "1 0.5 0.5 0.1 0.1\n"
    manifest = make_data(tmp_path, [
        ("250410_100000000001.jpg", box, "kimchi_with_target"),
        ("250410_101900000002.jpg", box, "kimchi_with_target"),  # 19분 뒤 → 같은 세션
        ("250410_103900000003.jpg", "", "normal_kimchi"),         # 20분 뒤(정확히) → 같은 세션
        ("250410_110000000004.jpg", box, "kimchi_with_target"),  # 21분 뒤 → 새 세션
        ("250411_110100000005.jpg", box, "kimchi_with_target"),  # 다음 날 → 새 세션
    ])
    images = load_images(manifest)
    sessions = assign_sessions(images, gap_minutes=20)
    assert {s: len(v) for s, v in sessions.items()} == {"S01": 3, "S02": 1, "S03": 1}
    assert images[2].boxes == []


def test_duplicate_name_rejected(tmp_path):
    box = "1 0.5 0.5 0.1 0.1\n"
    manifest = make_data(tmp_path, [("250410_100000000001.jpg", box, "a")])
    manifest.write_text(manifest.read_text(encoding="utf-8") + "250410_100000000001.jpg,labels/250410_100000000001.txt,a\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_images(manifest)
