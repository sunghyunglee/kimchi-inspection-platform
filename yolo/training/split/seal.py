"""분할 결과 저장·봉인과 가드 로더.

- 봉인은 누수 검사 7가지가 모두 0일 때만 한다(5번은 사람 판정 반영 후 값, split/review.py). 이미 봉인된 폴더는 덮어쓰지 않는다(다시 나누지 않음).
- Test·Bridge 목록은 open_set()으로만 연다. 열 때마다 access_log.csv에 남기고, 한도(기본 1회)를 넘으면 멈춘다.
- 목록 파일이 봉인 때와 달라졌으면(SHA-256 불일치) 열지 않는다.
"""
import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path

from split.index import Image

SEAL_FILE = "seal.json"
LOG_FILE = "access_log.csv"
REQUIRED_CHECKS = {"1_session_overlap", "2_filename_overlap", "3_md5", "4_phash", "5_crop",
                   "6_class4_boxes", "7_total_mismatch"}

KNOWN_LEAK_FIELDS = ("class", "image_a", "set_a", "box_a", "image_b", "set_b", "box_b")


def list_hash(names: list[str]) -> str:
    return hashlib.sha256("\n".join(sorted(names)).encode("utf-8")).hexdigest()


def reference_exclude(known_leak: list[dict], sets: list[str]) -> dict[str, list[str]]:
    """세트별로, 알려진 같음 쌍에 들어 있는 사진(Train 제외). 그 세트를 열 때 참고 점수에서만 뺀다."""
    return {s: sorted({r[f"image_{x}"] for r in known_leak for x in "ab" if r[f"set_{x}"] == s})
            for s in sets if s != "train"}


def seal_split(images: list[Image], assignment: dict[str, str], checks: dict[str, int], out_dir: Path, cfg: dict,
               known_leak: list[dict] | None = None) -> dict:
    """검사가 모두 0이면 세트별 목록·전체 CSV·seal.json을 쓴다.

    known_leak: 사람이 같음으로 판정했지만 허용된 세트 사이(예: Train–Bridge)의 쌍. seal.json에 한계로 남기고,
    그 세트를 열 때 참고 점수에서 뺄 사진 목록(reference_exclude)도 미리 적어 둔다.
    """
    known_leak = known_leak or []
    if set(checks) != REQUIRED_CHECKS:
        raise ValueError(f"누수 검사 7가지 결과가 모두 있어야 봉인함 (빠짐: {sorted(REQUIRED_CHECKS - set(checks))})")
    bad = {k: v for k, v in checks.items() if v}
    if bad:
        raise ValueError(f"누수 검사가 0이 아니라 봉인하지 않음: {bad}")
    if (out_dir / SEAL_FILE).exists():
        raise FileExistsError(f"{out_dir}는 이미 봉인됨. 데이터가 바뀌면 새 버전(split_v2)으로 만든다")

    out_dir.mkdir(parents=True, exist_ok=True)
    by_set = {s: sorted(n for n, v in assignment.items() if v == s) for s in cfg["sets"]}
    for s, names in by_set.items():
        (out_dir / f"{s}.txt").write_text("\n".join(names) + "\n", encoding="utf-8")
    with open(out_dir / f"{cfg['version']}.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["image_name", "set", "session", "boxes"])
        for img in sorted(images, key=lambda i: i.name):
            writer.writerow([img.name, assignment[img.name], img.session, len(img.boxes)])

    seal = {
        "version": cfg["version"],
        "sealed_at": datetime.now().isoformat(timespec="seconds"),
        "seed": cfg["seed"],
        "counts": {s: len(v) for s, v in by_set.items()},
        "list_sha256": {s: list_hash(v) for s, v in by_set.items()},
        "checks": checks,
        "open_limit": cfg["seal"]["open_limit"],
        "known_leak": [{k: r[k] for k in KNOWN_LEAK_FIELDS} for r in known_leak],
        "reference_exclude": reference_exclude(known_leak, cfg["sets"]),
    }
    (out_dir / SEAL_FILE).write_text(json.dumps(seal, ensure_ascii=False, indent=2), encoding="utf-8")
    return seal


def open_set(name: str, out_dir: Path, purpose: str) -> list[str]:
    """봉인된 세트의 사진 목록을 연다. 한도가 있는 세트(Test·Bridge)는 기록을 남기고 횟수를 센다."""
    seal = json.loads((out_dir / SEAL_FILE).read_text(encoding="utf-8"))
    names = (out_dir / f"{name}.txt").read_text(encoding="utf-8").split()
    if list_hash(names) != seal["list_sha256"][name]:
        raise ValueError(f"{name}.txt가 봉인 때와 다름. 열지 않는다")

    limit = seal["open_limit"].get(name)
    if limit is None:
        return names
    log = out_dir / LOG_FILE
    used = 0
    if log.exists():
        with open(log, encoding="utf-8", newline="") as f:
            used = sum(1 for row in csv.DictReader(f) if row["set"] == name)
    if used >= limit:
        raise PermissionError(f"{name}은 이미 {used}회 열림 (한도 {limit}회). {LOG_FILE}를 확인")
    is_new = not log.exists()
    with open(log, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(["time", "set", "purpose"])
        writer.writerow([datetime.now().isoformat(timespec="seconds"), name, purpose])
    return names
