"""split 실행: 배정 → 누수 검사 → (--seal일 때만) 봉인.

python -m split.run          배정과 누수 검사만 한다. 아무것도 봉인하지 않는다.
python -m split.run --seal   누수 검사 7가지가 모두 0일 때만 봉인한다. (5번은 판정 파일 반영 후 값)
5번(이물 조각 유사도)은 image_check.crop_blocks_seal: false 이면 봉인을 막지 않고, 의심 쌍 전부를
seal.json known_leak에 참고 기록으로 남긴다 (같은 촬영·같은 사진 기준 1~4번은 그대로 0이어야 봉인).
원본 사진 폴더(image_check.images_dir)가 없으면 사진 검사 3·4·5는 대기로 두고, 봉인도 하지 않는다.
"""
import argparse
import csv
import sys

from split.assign import make_split
from split.config import load_config, project_path
from split.image_check import image_checks
from split.index import Image, assign_sessions, load_images, merge_sessions
from split.leak_check import label_checks
from split.review import apply_review, load_review
from split.seal import seal_split


def print_summary(images: list[Image], assignment: dict[str, str], cfg: dict) -> None:
    """세트별 사진 수, 빈 사진 수, 평가 Class별 박스 수."""
    classes = cfg["rules"]["eval_classes"]
    print(f"{'set':<8}{'images':>7}{'empty':>7}" + "".join(f"{'c' + str(c):>6}" for c in classes))
    for s in cfg["sets"]:
        group = [i for i in images if assignment[i.name] == s]
        labels = [b[0] for i in group for b in i.boxes]
        print(f"{s:<8}{len(group):>7}{sum(1 for i in group if not i.boxes):>7}"
              + "".join(f"{labels.count(c):>6}" for c in classes))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="split 배정·누수 검사·봉인")
    parser.add_argument("--seal", action="store_true", help="누수 검사 7가지가 모두 0이면 봉인")
    args = parser.parse_args(argv)

    cfg = load_config()
    images = load_images(project_path(cfg["paths"]["manifest"]))
    sessions = merge_sessions(assign_sessions(images, cfg["session"]["gap_minutes"]), cfg["session"].get("merge", []))
    result = make_split(sessions, cfg)
    assignment = result["assignment"]
    out_dir = project_path(cfg["paths"]["output_dir"])

    print(f"{cfg['version']}: 세션 {len(sessions)}개, 후보 {result['n_candidates']}개, 동점 {result['n_ties']}개")
    print(f"S01 조각(파·고추 각각): {result['piece_sizes']}")
    for s, names in result["sessions"].items():
        print(f"  {s}: {', '.join(names)}")
    print_summary(images, assignment, cfg)

    checks = label_checks(images, sessions, assignment, cfg)
    images_dir = project_path(cfg["image_check"]["images_dir"])
    pairs_path = out_dir / "leak_pairs.csv"
    known: list[dict] = []
    if images_dir.is_dir():
        pairs_path.unlink(missing_ok=True)           # 이전 실행의 의심 쌍 목록이 남지 않게
        counts, rows = image_checks(images, assignment, images_dir, cfg)
        review_cfg = cfg["image_check"].get("review")
        if review_cfg:
            review = load_review(project_path(review_cfg["file"]))
            counts["5_crop"], known = apply_review(rows, review, review_cfg["allow_same_sets"])
            print(f"5번 판정 반영: 판정 {len(review)}쌍, 한계로 기록 {len(known)}쌍, 판정 안 됨·봉인 막음 {counts['5_crop']}쌍")
        elif not cfg["image_check"].get("crop_blocks_seal", True):
            known = [r for r in rows if r["check"] == "5_crop"]
            counts["5_crop"] = 0
            print(f"5번은 참고 기록: 의심 쌍 {len(known)}개를 seal.json known_leak에 남김 (봉인은 막지 않음)")
        checks.update(counts)
        if rows:
            out_dir.mkdir(parents=True, exist_ok=True)
            with open(pairs_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            print(f"의심 쌍 {len(rows)}개: {pairs_path} 를 PC에서 직접 보고 판단 (애매하면 세션 합침)")
    else:
        print(f"사진 폴더 없음({images_dir}): 사진 검사 3·4·5 대기")
    print("누수 검사:", checks)

    if not args.seal:
        print("봉인 안 함 (--seal 없이 실행)")
        return 0
    try:
        seal = seal_split(images, assignment, checks, out_dir, cfg, known)
    except (ValueError, FileExistsError) as e:
        print("봉인 안 함:", e)
        return 1
    print(f"봉인 완료: {out_dir} {seal['counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
