"""가짜 분할로 split/seal.py의 봉인과 가드 로더를 검사한다."""
import pytest

from split.assign import make_split
from split.seal import REQUIRED_CHECKS, open_set, seal_split
from tests.test_assign import fake_cfg, fake_sessions

CLEAN = {k: 0 for k in REQUIRED_CHECKS}


def setup():
    sessions = fake_sessions()
    images = [i for v in sessions.values() for i in v]
    cfg = fake_cfg()
    cfg.update(version="split_test", seal={"open_limit": {"test": 1, "bridge": 1}})
    return images, make_split(sessions, cfg)["assignment"], cfg


def test_refuses_when_a_check_fails_or_is_missing(tmp_path):
    images, a, cfg = setup()
    with pytest.raises(ValueError):
        seal_split(images, a, {**CLEAN, "5_crop": 2}, tmp_path, cfg)
    without_photo_checks = {k: v for k, v in CLEAN.items() if k not in ("3_md5", "4_phash", "5_crop")}
    with pytest.raises(ValueError):
        seal_split(images, a, without_photo_checks, tmp_path, cfg)
    assert not any(tmp_path.iterdir())                           # 아무 파일도 쓰지 않음


def test_seals_once_and_never_overwrites(tmp_path):
    images, a, cfg = setup()
    seal = seal_split(images, a, CLEAN, tmp_path, cfg)
    assert sum(seal["counts"].values()) == len(images)
    assert (tmp_path / "split_test.csv").exists() and (tmp_path / "test.txt").exists()
    with pytest.raises(FileExistsError):
        seal_split(images, a, CLEAN, tmp_path, cfg)


def test_test_set_opens_only_once_and_is_logged(tmp_path):
    images, a, cfg = setup()
    seal_split(images, a, CLEAN, tmp_path, cfg)
    assert open_set("train", tmp_path, "학습") == open_set("train", tmp_path, "학습")   # 한도 없는 세트
    names = open_set("test", tmp_path, "R0·최종 모델 함께 평가")
    assert sorted(names) == sorted(n for n, s in a.items() if s == "test")
    with pytest.raises(PermissionError):
        open_set("test", tmp_path, "다시 열기")
    log = (tmp_path / "access_log.csv").read_text(encoding="utf-8").splitlines()
    assert len(log) == 2 and log[1].endswith(",test,R0·최종 모델 함께 평가")


def test_changed_list_is_not_opened(tmp_path):
    images, a, cfg = setup()
    seal_split(images, a, CLEAN, tmp_path, cfg)
    path = tmp_path / "bridge.txt"
    path.write_text(path.read_text(encoding="utf-8").replace(".jpg", ".JPG", 1), encoding="utf-8")
    with pytest.raises(ValueError):
        open_set("bridge", tmp_path, "TensorRT FP16 평가")
    assert not (tmp_path / "access_log.csv").exists()


def test_known_leak_is_recorded_with_reference_exclude(tmp_path):
    images, a, cfg = setup()
    bridge = next(n for n, s in a.items() if s == "bridge")
    train = next(n for n, s in a.items() if s == "train")
    known = [{"check": "5_crop", "class": 1, "distance": 8, "image_a": bridge, "set_a": "bridge", "box_a": 0,
              "image_b": train, "set_b": "train", "box_b": 1}]
    seal = seal_split(images, a, CLEAN, tmp_path, cfg, known)
    assert seal["known_leak"][0]["image_a"] == bridge
    assert seal["reference_exclude"] == {"val": [], "test": [], "bridge": [bridge]}
