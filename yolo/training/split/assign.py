"""설정의 규칙대로 세션을 Train/Val/Test/Bridge에 배정한다 (전수 계산, 사람이 고르지 않음).

선택 기준(순서대로): 1) Val·Test를 통틀어 평가 Class별 최소 박스 수가 가장 큰 배치
2) Val의 Class별 최소 박스 수가 큰 배치  3) Train 장수가 큰 배치  4) 동점이면 seed로 선택

선택 규칙(설정에 있을 때만): train_or_bridge_sessions(Train 쪽과 같은 소품 쌍이 알려진 세션은 Val·Test 금지),
val_images(Val 장수 범위), piece_sizes(조각 크기를 미리 정함)
"""
import itertools

import numpy as np

from split.index import Image

TRAIN, VAL, TEST, BRIDGE = 0, 1, 2, 3


def class_counts(images: list[Image], classes: list[int]) -> np.ndarray:
    """평가 Class별 박스 수."""
    counts = np.zeros(len(classes), dtype=np.int64)
    for img in images:
        for box in img.boxes:
            if box[0] in classes:
                counts[classes.index(box[0])] += 1
    return counts


def piece_groups(images: list[Image], groups: dict) -> dict[str, list[Image]]:
    """조각 세션을 파일명 범위(앞 13자리)로 그룹(파·고추)별로 나눈다. 빠지거나 겹치는 사진이 있으면 멈춘다."""
    result = {}
    for name, rng in groups.items():
        result[name] = sorted((img for img in images if rng["first"] <= img.name[:13] <= rng["last"]), key=lambda i: i.name)
    covered = [img.name for imgs in result.values() for img in imgs]
    if sorted(covered) != sorted(img.name for img in images):
        raise ValueError("조각 세션의 사진이 그룹 범위에 정확히 한 번씩 들어가지 않음")
    return result


def piece_sizes(group_size: int, piece_min: int, n_sets: int):
    """한 그룹을 촬영 순서대로 n_sets개 연속 구간으로 나누는 모든 크기 조합."""
    for cut in itertools.combinations(range(1, group_size), n_sets - 1):
        sizes = np.diff((0, *cut, group_size))
        if sizes.min() >= piece_min:
            yield tuple(int(s) for s in sizes)


def cut_pieces(group: list[Image], sizes: tuple[int, ...]) -> list[list[Image]]:
    """크기대로 앞에서부터 잘라 세트 순서(piece_order)대로 돌려준다."""
    edges = np.cumsum((0, *sizes))
    return [group[edges[k]:edges[k + 1]] for k in range(len(sizes))]


def make_split(sessions: dict[str, list[Image]], cfg: dict) -> dict:
    """규칙을 모두 만족하는 배치를 전부 계산하고, 선택 기준 1위를 사진별 세트로 돌려준다."""
    rules = cfg["rules"]
    sets = cfg["sets"]
    classes = rules["eval_classes"]
    if rules["piece_order"] != sets:
        raise ValueError("piece_order는 sets와 같은 순서여야 함")

    piece = piece_groups(sessions[rules["piece_session"]], rules["piece_groups"])
    group_sizes = {len(g) for g in piece.values()}
    if len(group_sizes) != 1:
        raise ValueError("파·고추 그룹 크기가 서로 다름 (같은 크기로 나누는 규칙)")
    group_size = group_sizes.pop()

    fixed = [s for s in sorted(sessions) if set(s.split("+")) & set(rules["train_only_sessions"])]  # 합친 묶음 포함
    free = [s for s in sorted(sessions) if s not in fixed and s != rules["piece_session"]]

    total_images = sum(len(v) for v in sessions.values())
    total_boxes = class_counts([i for v in sessions.values() for i in v], classes)

    # 세션별 장수 · 박스 · 빈 사진
    n = np.array([len(sessions[s]) for s in free])
    box = np.array([class_counts(sessions[s], classes) for s in free])
    empty = np.array([sum(1 for i in sessions[s] if not i.boxes) for s in free])

    # 자유 세션의 모든 배정 (세트 수 ^ 세션 수)
    codes = np.array(list(itertools.product(range(len(sets)), repeat=len(free))), dtype=np.int8)
    size = np.stack([(codes == k) @ n for k in range(len(sets))], axis=1)
    boxes = np.stack([(codes == k).astype(np.int32) @ box for k in range(len(sets))], axis=1)  # (N, sets, classes)
    empties = np.stack([(codes == k) @ empty for k in range(len(sets))], axis=1)
    for s in fixed:
        size[:, TRAIN] += len(sessions[s])
        boxes[:, TRAIN] += class_counts(sessions[s], classes)
        empties[:, TRAIN] += sum(1 for i in sessions[s] if not i.boxes)

    lo, hi = rules["test_images"]
    val_lo, val_hi = rules.get("val_images", [0, total_images])
    train_min = rules["train_min_ratio_non_bridge"] * (total_images - rules["bridge_images"])
    box_min = rules["train_min_box_ratio"] * total_boxes

    # 조각 크기와 상관없이 이미 불가능한 배정은 먼저 뺀다 (계산 시간 단축, 결과는 같음)
    n_groups = len(piece)
    add_lo = n_groups * rules["piece_min"]
    add_hi = n_groups * (group_size - (len(sets) - 1) * rules["piece_min"])
    keep = ((empties[:, TEST] >= rules["min_empty_images"]["test"])
            & (empties[:, BRIDGE] >= rules["min_empty_images"]["bridge"])
            & (size[:, BRIDGE] + add_lo <= rules["bridge_images"]) & (size[:, BRIDGE] + add_hi >= rules["bridge_images"])
            & (size[:, TEST] + add_lo <= hi) & (size[:, TEST] + add_hi >= lo))
    for s in rules.get("train_or_bridge_sessions", []):
        if s not in free:
            raise ValueError(f"train_or_bridge_sessions의 {s}가 자유 세션이 아님")
        keep &= ~np.isin(codes[:, free.index(s)], [VAL, TEST])
    index = np.flatnonzero(keep)
    size, boxes = size[index], boxes[index]

    candidates = []
    if "piece_sizes" in rules:
        fixed_sizes = tuple(int(rules["piece_sizes"][k]) for k in sets)
        if sum(fixed_sizes) != group_size or min(fixed_sizes) < rules["piece_min"]:
            raise ValueError("piece_sizes의 합이 그룹 크기와 다르거나 piece_min보다 작음")
        size_options = [fixed_sizes]
    else:
        size_options = list(piece_sizes(group_size, rules["piece_min"], len(sets)))

    for sizes in size_options:
        cuts = {g: cut_pieces(imgs, sizes) for g, imgs in piece.items()}
        add_size = np.array([sum(len(cuts[g][k]) for g in cuts) for k in range(len(sets))])
        add_box = np.array([sum(class_counts(cuts[g][k], classes) for g in cuts) for k in range(len(sets))])
        tot_size = size + add_size
        tot_box = boxes + add_box
        ok = ((tot_size[:, BRIDGE] == rules["bridge_images"]) & (tot_size[:, TEST] >= lo) & (tot_size[:, TEST] <= hi)
              & (tot_size[:, VAL] >= val_lo) & (tot_size[:, VAL] <= val_hi)
              & (tot_size[:, TRAIN] >= train_min) & np.all(tot_box[:, TRAIN] >= box_min, axis=1))
        for i in np.flatnonzero(ok):
            val_min = int(tot_box[i, VAL].min())
            eval_min = min(val_min, int(tot_box[i, TEST].min()))
            candidates.append(((eval_min, val_min, int(tot_size[i, TRAIN])), int(index[i]), sizes))

    if not candidates:
        raise ValueError("규칙을 모두 만족하는 배치가 없음")
    best_key = max(c[0] for c in candidates)
    ties = sorted((c for c in candidates if c[0] == best_key), key=lambda c: (c[1], c[2]))
    chosen = ties[int(np.random.default_rng(cfg["seed"]).integers(len(ties)))]
    _, idx, sizes = chosen

    assignment = {}
    for s, k in zip(free, codes[idx]):
        for img in sessions[s]:
            assignment[img.name] = sets[k]
    for s in fixed:
        for img in sessions[s]:
            assignment[img.name] = sets[TRAIN]
    for g, imgs in piece.items():
        for k, part in enumerate(cut_pieces(imgs, sizes)):
            for img in part:
                assignment[img.name] = sets[k]

    by_set = {sets[k]: [s for s, c in zip(free, codes[idx]) if c == k] for k in range(len(sets))}
    by_set[sets[TRAIN]] = sorted(by_set[sets[TRAIN]] + fixed)
    return {
        "assignment": assignment,
        "sessions": by_set,
        "piece_sizes": dict(zip(sets, sizes)),
        "n_candidates": len(candidates),
        "n_ties": len(ties),
        "key": best_key,
    }
