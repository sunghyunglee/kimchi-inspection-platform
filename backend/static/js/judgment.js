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

// 사진 틀 가로 : 세로 (style.css .frame-stage aspect-ratio와 같은 값, 검사 카메라 사진 1464 × 1000)
const FRAME_RATIO = 1464 / 1000;

// 이물 박스: bbox [x1, y1, x2, y2] 사진 픽셀 → 사진 원래 크기(naturalWidth · naturalHeight) 대비 %
// 사진이 다 불러와진 뒤(load) 부른다. 박스 색은 AI 판정(decision)으로 정함
function drawDetectionBoxes(overlay, image, detections, decision) {
    const width = image.naturalWidth;
    const height = image.naturalHeight;
    fitFrameImage(image, overlay);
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
            // 이름표가 사진 밖으로 안 나가게: 위 끝에 붙은 박스는 박스 안쪽 위에, 오른쪽에 있는 박스는 오른쪽 끝에 맞춤
            box.classList.toggle("label-inside", y1 / height < 0.06);
            box.classList.toggle("label-right", x1 / width > 0.6);
            const label = document.createElement("span");
            label.className = "bbox-label";
            label.textContent = `${d.class_name} ${d.box_confidence.toFixed(2)}`;
            box.append(label);
            return box;
        })
    );
}

// 사진 틀(frame-stage)은 언제나 같은 크기라 사진이 있든 없든 · 불러오는 중이든 아래 내용이 안 움직임
// 사진 비율이 틀과 다르면 틀 가운데에 줄여 넣고, 박스 자리(overlay)도 사진이 그려진 자리에 맞춤
function fitFrameImage(image, overlay) {
    const ratio = image.naturalWidth / image.naturalHeight;
    let width = 100;
    let height = 100;
    if (ratio > FRAME_RATIO) {
        height = (FRAME_RATIO / ratio) * 100;
    } else {
        width = (ratio / FRAME_RATIO) * 100;
    }
    const place = {
        left: `${(100 - width) / 2}%`,
        top: `${(100 - height) / 2}%`,
        width: `${width}%`,
        height: `${height}%`,
    };
    Object.assign(image.style, place);
    Object.assign(overlay.style, place);
}
