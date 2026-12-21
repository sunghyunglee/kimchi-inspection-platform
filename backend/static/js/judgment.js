// 판정 표시 도우미 (화면 공통: SCR-02 실시간 · SCR-03 검사 이력, SCR-04 재검수도 같이 씀)
// 판정 배지 · 판정 근거 글자 · 이물 박스를 화면마다 같은 모양으로 그린다
// 사용자 값과 API 값은 textContent로만 넣는다

// 판정 배지: OK · NG · UNKNOWN, 검사 실패는 "FAILED" → "검사 실패" (색은 style.css decision-badge)
function decisionBadge(decision) {
    const badge = document.createElement("span");
    badge.className = "decision-badge";
    badge.dataset.decision = decision;
    badge.textContent = decision === "FAILED" ? "검사 실패" : decision;
    return badge;
}

// 판정 근거 코드를 한국어로 (숫자 기준 0.3 · 0.5는 화면에 박지 않음)
function reasonsText(reasons) {
    if (!reasons || !reasons.length) {
        return "저장 기준 이상 이물 없음 → OK";
    }
    return reasons.map(reasonText).join(", ");
}

// 근거 코드 1개 → 한국어 (모르는 코드는 그대로 보여 줌)
function reasonText(code) {
    const [kind, ...rest] = code.split(":");
    if (kind === "foreign_object" && rest.length === 2) {
        return `이물 ${rest[0]} ${rest[1]}`;
    }
    if (code === "frame_quality:blur") {
        return "사진 흐림 → 판정불가";
    }
    if (kind === "low_confidence" && rest.length === 1) {
        return `애매한 신뢰도 ${rest[0]} → 판정불가`;
    }
    return code;
}

// 이물 박스: bbox [x1, y1, x2, y2] 사진 픽셀 → 사진 원래 크기(naturalWidth · naturalHeight) 대비 %
// 사진이 다 불러와진 뒤(load) 부른다. 박스 색은 AI 판정(decision)으로 정함
function drawDetectionBoxes(overlay, image, detections, decision) {
    const width = image.naturalWidth;
    const height = image.naturalHeight;
    overlay.dataset.decision = decision;
    overlay.replaceChildren(
        ...detections.map((d) => {
            const [x1, y1, x2, y2] = d.bbox;
            const box = document.createElement("div");
            box.className = "bbox";
            box.style.left = `${(x1 / width) * 100}%`;
            box.style.top = `${(y1 / height) * 100}%`;
            box.style.width = `${((x2 - x1) / width) * 100}%`;
            box.style.height = `${((y2 - y1) / height) * 100}%`;
            const label = document.createElement("span");
            label.className = "bbox-label";
            label.textContent = `${d.class_name} ${d.box_confidence.toFixed(2)}`;
            box.append(label);
            return box;
        })
    );
}
