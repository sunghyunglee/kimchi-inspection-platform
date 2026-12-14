// SCR-02 작업자 메인 · 실시간 (/inspection/), 작업자·관리자
// 함수색인 SCR-02: startSession · stopSession · renderSession · reloadLive · renderEvent · renderAlert · renderKpi
// 나머지는 화면을 그리는 도우미. 사용자 값과 API 값은 textContent로만 넣는다
// WebSocket 전까지 실시간 현황을 10초마다 다시 불러온다 (10번 단계에서 connectWs()가 이 타이머를 대신함)
const REFRESH_SEC = 10;
const ALERT_TYPE_TEXT = {
    UNKNOWN: "UNKNOWN",
    INSPECTION_GAP: "검사 공백",
    MONITOR_CHECK: "감시 점검",
    MONITOR_OFFLINE: "감시 끊김",
};
const AUTO_RESOLVE_TEXT = {
    INSPECTION_GAP: "자동 (사진 재수신)",
    MONITOR_OFFLINE: "자동 (영상 재수신)",
    MONITOR_CHECK: "자동",
};

const pageMessage = document.getElementById("pageMessage");
const refreshState = document.getElementById("refreshState");
const modelBadge = document.getElementById("modelBadge");
const sessionButton = document.getElementById("sessionButton");
const stopPanel = document.getElementById("stopPanel");
const endNote = document.getElementById("endNote");
const stopConfirmButton = document.getElementById("stopConfirmButton");
const stopCancelButton = document.getElementById("stopCancelButton");
const recentTableBody = document.getElementById("recentTableBody");
const latestButton = document.getElementById("latestButton");
const frameImage = document.getElementById("frameImage");
const frameOverlay = document.getElementById("frameOverlay");
const frameEmpty = document.getElementById("frameEmpty");
const frameCaption = document.getElementById("frameCaption");

let live = null; // 마지막으로 받은 실시간 현황
let lastSuccessAt = null; // 마지막 갱신 성공 시각
let loading = false; // 실시간 현황 불러오는 중 (10초 차례는 겹치지 않음)
let reloadAgain = false; // 불러오는 중에 시작 · 종료가 성공하면 끝난 뒤 한 번 더
let starting = false; // 검사 시작 요청 중 (그동안 갱신이 와도 버튼은 잠긴 채)
let refreshTimer = null;
let pinnedJobId = null; // 행을 눌러 고정한 검사 요청 id (null = 최신 따라감)
let shownJobId = null; // 상세 칸에 보이는(또는 불러온) 검사 요청 id
let detailRequestId = null; // 마지막으로 요청한 상세 id (늦게 온 응답은 버림)
let detail = null; // 상세 칸에 보이는 상세 응답
let frameStatus = "none"; // 판정 사진 상태: none · loading · ok · error

// ---------- 화면 진입 ----------

async function initInspectionPage() {
    const me = await loadCurrentUser(); // 작업자 · 관리자 모두 (역할 제한 없음)
    if (!me) {
        return;
    }
    startClock();
    sessionButton.addEventListener("click", onSessionButtonClick);
    stopConfirmButton.addEventListener("click", stopSession);
    stopCancelButton.addEventListener("click", closeStopPanel);
    recentTableBody.addEventListener("click", onRecentTableClick);
    latestButton.addEventListener("click", clearSelection);
    frameImage.addEventListener("load", onFrameLoad);
    frameImage.addEventListener("error", onFrameError);
    document.addEventListener("visibilitychange", onVisibilityChange);
    await reloadLive();
    startAutoRefresh();
}

// ---------- 자동 갱신 ----------

function startAutoRefresh() {
    if (!refreshTimer) {
        refreshTimer = setInterval(reloadLive, REFRESH_SEC * 1000);
    }
}

function stopAutoRefresh() {
    clearInterval(refreshTimer);
    refreshTimer = null;
}

// 탭이 안 보이면 멈추고, 다시 보이면 바로 1번 + 타이머 다시
function onVisibilityChange() {
    if (document.hidden) {
        stopAutoRefresh();
        return;
    }
    reloadLive();
    startAutoRefresh();
}

// GET /api/v1/inspection/live/ → E01~E10 전부 다시 그림
// 10초 차례는 불러오는 중이면 건너뛰고, 시작 · 종료 뒤(force)에는 끝난 뒤 한 번 더
async function reloadLive({ force = false } = {}) {
    if (loading) {
        reloadAgain = reloadAgain || force;
        return;
    }
    loading = true;
    try {
        const data = await fetchLive();
        if (data) {
            live = data;
            renderModel(live);
            renderGapBanner(live);
            renderSession(live);
            renderRecent(live);
            renderAlerts(live);
            renderKpi(live);
            lastSuccessAt = new Date();
            refreshState.textContent = `자동 갱신 ${REFRESH_SEC}초 · 마지막 갱신 ${formatTime(lastSuccessAt)}`;
            delete refreshState.dataset.state;
            await showLatestDetail();
        }
    } catch (error) {
        setRefreshFailed(); // 받은 값을 그리다 난 오류: 화면에는 갱신 실패, 오류 내용은 콘솔에 그대로
        throw error;
    } finally {
        loading = false; // 오류가 나도 다음 차례는 돎
    }
    if (reloadAgain) {
        reloadAgain = false;
        await reloadLive();
    }
}

// 실시간 현황 응답. 실패하면 null: 401은 타이머만 멈춤(apiFetch가 로그아웃 중), 그 밖은 "갱신 실패"
async function fetchLive() {
    let response;
    try {
        response = await apiFetch("/api/v1/inspection/live/");
    } catch (error) {
        setRefreshFailed(); // 네트워크 실패: 화면은 그대로, 다음 차례에 다시
        return null;
    }
    if (response.status === 401) {
        stopAutoRefresh();
        reloadAgain = false;
        return null;
    }
    if (!response.ok) {
        setRefreshFailed();
        return null;
    }
    return response.json();
}

function setRefreshFailed() {
    const last = lastSuccessAt ? formatTime(lastSuccessAt) : "-";
    refreshState.textContent = `갱신 실패 · 마지막 성공 ${last}`;
    refreshState.dataset.state = "fail";
}

// ---------- E02 모델 · E03 검사 공백 띠 ----------

function renderModel(data) {
    if (data.model_key) {
        modelBadge.textContent = `사용 중 모델 ${data.model_key} · 규칙 ${data.rule_version}`;
        delete modelBadge.dataset.state;
    } else {
        modelBadge.textContent = "사용 중 모델 없음";
        modelBadge.dataset.state = "fail";
    }
}

function findOpenGap(data) {
    return data.open_alerts.find((alert) => alert.alert_type === "INSPECTION_GAP") || null;
}

function findCamera(data, role) {
    return data.cameras.find((camera) => camera.device_role === role) || null;
}

function renderGapBanner(data) {
    const banner = document.getElementById("gapBanner");
    const gap = findOpenGap(data);
    banner.hidden = !gap;
    if (!gap) {
        return;
    }
    const now = new Date();
    const minutes = Math.floor((now - new Date(gap.gap_started_at)) / 60000);
    const monitor = findCamera(data, "MONITOR");
    const flow = monitor && monitor.motion_started_at
        ? `(감시 카메라 흐름 ${formatKst(monitor.motion_started_at)}~) `
        : " ";
    setText(
        "gapBannerText",
        `라인은 돌고 있는데${flow}검사 카메라 ${gap.device_code} 사진이 ${minutes}분째 없습니다. 커넥터·케이블을 확인하세요.`
    );
    const meta = [`공백 시작 ${formatKst(gap.gap_started_at)}`];
    if (data.session) {
        meta.push(`못 찍은 사진 ${missedRounds(gap.gap_started_at, data.session, now)}장`);
    }
    meta.push(`경보 ${formatKst(gap.created_at)}`);
    setText("gapBannerMeta", meta.join(" · "));
}

// 못 찍은 사진 = 공백 시작 뒤 첫 회차부터 지금까지 지난 회차 수
// 회차 = 세션 시작 분 + 주기의 배수 (공백이 분 중간에 시작되면 다음 회차부터 셈)
function missedRounds(gapStartedAt, session, now) {
    const step = session.interval_sec * 1000;
    const base = new Date(session.started_at);
    base.setSeconds(0, 0);
    const first = base.getTime() + Math.ceil((new Date(gapStartedAt) - base) / step) * step;
    return now < first ? 0 : Math.floor((now - first) / step) + 1;
}

// ---------- E04 검사 상태 · E05 검사 시작 / 종료 ----------

function renderSession(data) {
    const session = data.session;
    const badge = document.getElementById("sessionBadge");
    const meta = document.getElementById("sessionMeta");
    badge.hidden = false;
    if (session) {
        setText("sessionTitle", `검사 가동 세션 #${session.id}`);
        badge.textContent = "가동 중";
        badge.dataset.state = "on";
        meta.textContent = `시작 ${formatKst(session.started_at)} · 시작자 ${session.started_by_name} · ${session.interval_sec}초 간격`;
        meta.hidden = false;
    } else {
        setText("sessionTitle", "가동 중인 검사 없음");
        badge.textContent = "멈춤";
        badge.dataset.state = "off";
        meta.hidden = true;
    }

    const gap = findOpenGap(data);
    const inspection = findCamera(data, "INSPECTION");
    const monitor = findCamera(data, "MONITOR");
    let inspectionLine = "검사 사용 중 카메라 없음";
    if (inspection) {
        const ago = formatAgo(inspection.last_seen_at);
        inspectionLine = `검사 ${inspection.device_code} 마지막 사진 ${formatKst(inspection.last_seen_at)}${ago ? ` ${ago}` : ""}`;
        if (gap) {
            inspectionLine += ` · 공백 ${formatMinute(gap.gap_started_at)}~`;
        }
    }
    setText("inspectionCamLine", inspectionLine);
    let monitorLine = "감시 사용 중 카메라 없음";
    if (monitor) {
        let flow = "흐름 없음";
        if (data.line_flowing) {
            flow = monitor.motion_started_at
                ? `흐름 있음 ${formatKst(monitor.motion_started_at)}~`
                : "흐름 있음";
        }
        monitorLine = `감시 ${monitor.device_code} ${flow} · 영상 ${formatKst(monitor.last_seen_at)}`;
    }
    setText("monitorCamLine", monitorLine);
    setText("todayTotal", `${data.kpi.total}건`);
    setText("defectRate30m", rateText(data.kpi.defect_rate_30m));
    setText("lineInspection", inspection ? inspection.device_code : "사용 중 카메라 없음");
    setText("lineMonitor", monitor ? monitor.device_code : "사용 중 카메라 없음");
    setText("lineGap", todayGapText(data));

    // 종료 패널이 열려 있는데 다른 사람이 먼저 종료함
    if (!session && !stopPanel.hidden) {
        closeStopPanel();
        showMessage(pageMessage, "다른 사용자가 검사를 종료했습니다.", "info");
    }
    if (!starting) {
        renderSessionButton(session); // 시작 요청 중이면 startSession이 끝날 때 정함
    }
}

// 오늘 공백: 열린 것 우선 "13:00 ~ 진행 중", 없으면 오늘 해소된 마지막 공백 "13:00 ~ 13:08 (8분)"
function todayGapText(data) {
    const open = findOpenGap(data);
    if (open) {
        return formatGap(open.gap_started_at, null);
    }
    const resolved = data.resolved_alerts_today.find((alert) => alert.alert_type === "INSPECTION_GAP");
    return resolved ? formatGap(resolved.gap_started_at, resolved.gap_ended_at) : "없음";
}

function renderSessionButton(session) {
    sessionButton.disabled = false;
    if (session) {
        sessionButton.textContent = "검사 종료 · 종료 보고";
        sessionButton.dataset.action = "stop";
    } else {
        sessionButton.textContent = "검사 시작";
        sessionButton.dataset.action = "start";
    }
}

function onSessionButtonClick() {
    if (sessionButton.dataset.action === "stop") {
        openStopPanel();
    } else {
        startSession();
    }
}

// U-01 검사 시작: POST /api/v1/sessions/start/
async function startSession() {
    showMessage(pageMessage, "");
    starting = true;
    setBusy(sessionButton, true, "시작 중…");
    try {
        const response = await apiFetch("/api/v1/sessions/start/", { method: "POST" });
        if (response.status === 201) {
            const session = await response.json();
            showMessage(pageMessage, `검사를 시작했습니다 (세션 #${session.id}).`, "info");
            await reloadLive({ force: true });
        } else if (response.status === 409) {
            showMessage(pageMessage, await readError(response)); // 다른 사람이 먼저 시작함
            await reloadLive({ force: true });
        } else if (!handleAuthStatus(response.status)) {
            showMessage(pageMessage, `검사를 시작하지 못했습니다. (오류 ${response.status})`);
        }
    } catch (error) {
        showMessage(pageMessage, "서버에 연결하지 못했습니다.");
    } finally {
        starting = false;
        renderSessionButton(live ? live.session : null);
    }
}

function openStopPanel() {
    showMessage(pageMessage, "");
    sessionButton.hidden = true;
    stopPanel.hidden = false;
    endNote.focus();
}

function closeStopPanel() {
    stopPanel.hidden = true;
    endNote.value = "";
    setText("endNoteError", "");
    sessionButton.hidden = false;
}

// U-02 검사 종료 · 종료 보고: POST /api/v1/sessions/stop/ {end_note} (비어 있어도 보냄)
async function stopSession() {
    showMessage(pageMessage, "");
    setText("endNoteError", "");
    setBusy(stopConfirmButton, true, "종료 중…");
    stopCancelButton.disabled = true;
    try {
        const response = await apiFetch("/api/v1/sessions/stop/", {
            method: "POST",
            body: JSON.stringify({ end_note: endNote.value.trim() }),
        });
        if (response.ok) {
            const session = await response.json();
            closeStopPanel();
            showMessage(pageMessage, `검사를 종료했습니다 (세션 #${session.id}).`, "info");
            await reloadLive({ force: true });
        } else if (response.status === 409) {
            showMessage(pageMessage, await readError(response)); // 다른 사람이 먼저 종료함
            closeStopPanel();
            await reloadLive({ force: true });
        } else if (response.status === 400) {
            setText("endNoteError", await readError(response)); // 패널 · 입력값 유지
        } else if (!handleAuthStatus(response.status)) {
            showMessage(pageMessage, `검사를 종료하지 못했습니다. (오류 ${response.status})`);
        }
    } catch (error) {
        showMessage(pageMessage, "서버에 연결하지 못했습니다.");
    } finally {
        setBusy(stopConfirmButton, false, "종료 확정");
        stopCancelButton.disabled = false;
    }
}

// ---------- E08 최근 판정 목록 ----------

function renderRecent(data) {
    const rows = data.recent;
    if (!rows.length) {
        renderTableMessage(recentTableBody, 4, "검사 결과가 없습니다.");
        return;
    }
    const gaps = gapRows(data, rowTime(rows[rows.length - 1]));
    const fragment = document.createDocumentFragment();
    rows.forEach((row) => {
        while (gaps.length && new Date(gaps[0].gap_started_at) >= new Date(rowTime(row))) {
            fragment.append(renderGapRow(gaps.shift()));
        }
        fragment.append(renderEvent(row));
    });
    recentTableBody.replaceChildren(fragment);
}

// 결과 줄 시각 = 촬영 시각, 검사 실패 줄은 회차시각
function rowTime(row) {
    return row.captured_at || row.scheduled_at;
}

// 띠 줄 = 검사 공백 경보(열린 것 + 오늘 해소된 것), 가장 오래된 행보다 이른 공백은 뺌, 최근 순
function gapRows(data, oldest) {
    return [...data.open_alerts, ...data.resolved_alerts_today]
        .filter((alert) => alert.alert_type === "INSPECTION_GAP")
        .filter((alert) => new Date(alert.gap_started_at) >= new Date(oldest))
        .sort((a, b) => new Date(b.gap_started_at) - new Date(a.gap_started_at));
}

function renderGapRow(alert) {
    const row = document.createElement("tr");
    row.className = "gap-row";
    let text;
    if (alert.status === "OPEN") {
        text = `${formatMinute(alert.gap_started_at)} ~ 지금 검사 사진 없음 · ${formatMinute(alert.created_at)} 검사 공백 경보`;
    } else {
        const minutes = Math.round((new Date(alert.gap_ended_at) - new Date(alert.gap_started_at)) / 60000);
        const length = minutes < 1 ? "1분 미만" : `${minutes}분`;
        text = `${formatMinute(alert.gap_started_at)} ~ ${formatMinute(alert.gap_ended_at)} 검사 사진 없음 (${length})`;
    }
    addCell(row, text).colSpan = 4;
    return row;
}

// 결과 줄 1개: 시각 · AI 판정(최종이 다르면 작게) · 최고 신뢰도 · 이물
function renderEvent(row) {
    const tr = document.createElement("tr");
    tr.dataset.jobId = row.id;
    if (row.id === pinnedJobId) {
        tr.classList.add("is-selected");
    }
    addCell(tr, formatKst(rowTime(row)));
    const judge = addCell(tr);
    if (row.status === "FAILED") {
        judge.append(makeBadge("decision-badge", "검사 실패", { decision: "FAILED" }));
        tr.title = row.error_message;
        addCell(tr, "-");
        addCell(tr, "-");
        return tr;
    }
    judge.append(makeBadge("decision-badge", row.decision, { decision: row.decision }));
    if (row.final_decision && row.final_decision !== row.decision) {
        const final = document.createElement("small");
        final.className = "muted";
        final.textContent = ` → 최종 ${row.final_decision}`;
        judge.append(final);
    }
    addCell(tr, row.max_confidence === null ? "-" : row.max_confidence.toFixed(2));
    addCell(tr, row.detect_count ? String(row.detect_count) : "-");
    return tr;
}

function onRecentTableClick(event) {
    const row = event.target.closest("tr[data-job-id]");
    if (row) {
        selectRow(Number(row.dataset.jobId));
    }
}

// 행을 누르면 그 행에 고정 (10초 갱신이 와도 상세 유지)
function selectRow(jobId) {
    pinnedJobId = jobId;
    recentTableBody.querySelectorAll("tr[data-job-id]").forEach((row) => {
        row.classList.toggle("is-selected", Number(row.dataset.jobId) === jobId);
    });
    latestButton.hidden = false;
    loadDetail(jobId);
}

// [최신으로]: 고정을 풀고 최신 행으로
function clearSelection() {
    pinnedJobId = null;
    latestButton.hidden = true;
    recentTableBody.querySelectorAll("tr.is-selected").forEach((row) => {
        row.classList.remove("is-selected");
    });
    shownJobId = null;
    showLatestDetail();
}

// ---------- E06 판정 프레임 · E07 판정 상세 ----------

// 고정하지 않았으면 최신 행 상세: 최신 행 id가 바뀔 때만 상세 API를 부름
async function showLatestDetail() {
    if (pinnedJobId !== null || !live) {
        return;
    }
    if (!live.recent.length) {
        shownJobId = null;
        detail = null;
        renderNoResult();
        return;
    }
    if (live.recent[0].id !== shownJobId) {
        await loadDetail(live.recent[0].id);
    } else {
        updateFrameView(); // 검사 공백이 열리거나 풀렸을 수 있음
    }
}

// GET /api/v1/inspections/{id}/ (id = 검사 요청 id)
async function loadDetail(jobId) {
    detailRequestId = jobId;
    shownJobId = jobId;
    let response;
    try {
        response = await apiFetch(`/api/v1/inspections/${jobId}/`);
    } catch (error) {
        response = null;
    }
    if (detailRequestId !== jobId) {
        return; // 그 사이 다른 행을 눌렀음: 늦게 온 응답은 버림
    }
    if (!response || !response.ok) {
        if (response && handleAuthStatus(response.status)) {
            return;
        }
        detail = null;
        renderDetailError();
        return;
    }
    const data = await response.json();
    if (detailRequestId !== jobId) {
        return;
    }
    detail = data;
    renderDetail(detail);
    renderFrame(detail);
}

function renderDetail(data) {
    const failed = data.status === "FAILED";
    const badge = document.getElementById("detailDecision");
    badge.hidden = false;
    badge.textContent = failed ? "검사 실패" : data.decision;
    badge.dataset.decision = failed ? "FAILED" : data.decision;
    const label = pinnedJobId === null ? "(마지막 판정)" : "(선택한 판정)";
    const when = failed ? data.scheduled_at : data.captured_at;
    setText("detailTitle", `${data.device_code} · ${formatKst(when)} ${label}`);
    setText(
        "detailFinal",
        !failed && data.final_decision !== data.decision ? `→ 최종 ${data.final_decision}` : ""
    );
    const info = document.getElementById("detailInfo");
    const failure = document.getElementById("detailFailure");
    info.hidden = failed;
    failure.hidden = !failed;
    if (failed) {
        setText("detailSub", "");
        failure.textContent = `사유 ${data.error_message} · 요청키 ${data.request_key} · 재시도 ${data.retry_count}회`;
        return;
    }
    setText("detailSub", data.detect_count ? `이물 ${data.detect_count}개` : "이물 없음");
    setText(
        "detailPredicted",
        data.max_confidence === null
            ? data.predicted_label
            : `${data.predicted_label} · 최고 신뢰도 ${data.max_confidence.toFixed(2)}`
    );
    setText(
        "detailObjects",
        data.detections.length
            ? data.detections.map((d) => `${d.class_name} ${d.box_confidence.toFixed(2)}`).join(", ")
            : "없음"
    );
    setText("detailReasons", reasonsText(data.reasons));
    setText("detailModel", `${data.model_version || "-"} · ${data.rule_version}`);
    const key = document.getElementById("detailRequestKey");
    key.textContent = `${data.request_key.slice(0, 13)}…`;
    key.title = data.request_key;
    setText("detailFrameRef", data.frame_ref);
    setText("detailRecordedAt", formatKst(data.recorded_at));
    const review = reviewText(data);
    const reviewCell = document.getElementById("detailReview");
    reviewCell.textContent = review;
    reviewCell.hidden = !review;
    reviewCell.previousElementSibling.hidden = !review; // 재검수 · 정정이 있을 때만
}

// 판정 근거 코드를 한국어로 (숫자 기준 0.3 · 0.5는 화면에 박지 않음)
function reasonsText(reasons) {
    if (!reasons || !reasons.length) {
        return "저장 기준 이상 이물 없음 → OK";
    }
    return reasons.map(reasonText).join(", ");
}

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

// "재검수 OK · 김작업 10:16" / "정정 NG · 박관리 10:20" (정정은 가장 최근 것)
function reviewText(data) {
    const parts = [];
    if (data.review) {
        parts.push(`재검수 ${data.review.review_decision} · ${data.review.reviewer_name} ${formatMinute(data.review.reviewed_at)}`);
    }
    if (data.corrections && data.corrections.length) {
        const last = data.corrections[data.corrections.length - 1];
        parts.push(`정정 ${last.after_decision} · ${last.corrected_by_name} ${formatMinute(last.corrected_at)}`);
    }
    return parts.join(" / ");
}

function renderDetailError() {
    document.getElementById("detailDecision").hidden = true;
    setText("detailTitle", "상세를 불러오지 못했습니다.");
    setText("detailFinal", "");
    setText("detailSub", "");
    clearDetailInfo();
    updateFrameView();
}

function renderNoResult() {
    document.getElementById("detailDecision").hidden = true;
    setText("detailTitle", "-");
    setText("detailFinal", "");
    setText("detailSub", "검사 결과가 없습니다.");
    clearDetailInfo();
    updateFrameView();
}

function clearDetailInfo() {
    document.getElementById("detailInfo").hidden = false;
    document.getElementById("detailFailure").hidden = true;
    document.querySelectorAll("#detailInfo dd").forEach((cell) => {
        cell.textContent = "-";
        cell.title = "";
        cell.hidden = false;
        cell.previousElementSibling.hidden = false;
    });
}

// 사진: /media/{frame_ref} (DEBUG만). 검사 실패 줄은 사진 없음
function renderFrame(data) {
    if (data.status !== "FAILED") {
        const src = `/media/${encodeURI(data.frame_ref)}`;
        if (frameImage.dataset.src !== src) {
            frameStatus = "loading";
            frameImage.dataset.src = src;
            frameImage.src = src; // load → onFrameLoad(), error → onFrameError()
        }
    }
    updateFrameView();
}

function onFrameLoad() {
    frameStatus = "ok";
    updateFrameView();
}

function onFrameError() {
    frameStatus = "error";
    updateFrameView();
}

// 무엇을 보일지 (10초 갱신마다 다시 정함):
// 검사 공백 중 + 최신 보기 → "새 검사 사진 없음", 실패 줄 → 안내, 사진 오류 → frame_ref 글자, 그 밖 → 사진 + 박스
function updateFrameView() {
    frameOverlay.replaceChildren();
    const gap = live ? findOpenGap(live) : null;
    if (gap && pinnedJobId === null) {
        const inspection = findCamera(live, "INSPECTION");
        const last = inspection ? formatKst(inspection.last_seen_at) : "-";
        showFrameMessage(`새 검사 사진 없음 · ${formatMinute(gap.gap_started_at)}부터 · 마지막 사진 ${last}`);
        return;
    }
    if (!detail) {
        showFrameMessage(live && !live.recent.length ? "아직 판정 사진이 없습니다." : "");
        return;
    }
    if (detail.status === "FAILED") {
        showFrameMessage("검사 실패 줄은 결과 사진이 없습니다");
        return;
    }
    if (frameStatus === "error") {
        showFrameMessage(`사진을 열 수 없습니다 · ${detail.frame_ref}`);
        return;
    }
    frameEmpty.hidden = true;
    frameCaption.textContent = detail.frame_ref;
    frameImage.hidden = frameStatus !== "ok";
    if (frameStatus === "ok") {
        drawBoxes();
    }
}

function showFrameMessage(text) {
    frameImage.hidden = true;
    frameOverlay.replaceChildren();
    frameEmpty.textContent = text;
    frameEmpty.hidden = !text;
    frameCaption.textContent = "";
}

// 이물 박스: bbox [x1, y1, x2, y2] 사진 픽셀 → 사진 원래 크기(naturalWidth · naturalHeight) 대비 %
function drawBoxes() {
    const width = frameImage.naturalWidth;
    const height = frameImage.naturalHeight;
    frameOverlay.dataset.decision = detail.decision;
    frameOverlay.replaceChildren(
        ...detail.detections.map((d) => {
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

// ---------- E09 경보 ----------

function renderAlerts(data) {
    const openList = document.getElementById("openAlertList");
    const resolvedList = document.getElementById("resolvedAlertList");
    openList.replaceChildren(
        ...(data.open_alerts.length
            ? data.open_alerts.map((alert) => renderAlert(alert))
            : [emptyItem("열린 경보가 없습니다.")])
    );
    resolvedList.replaceChildren(
        ...(data.resolved_alerts_today.length
            ? data.resolved_alerts_today.map((alert) => renderAlert(alert))
            : [emptyItem("오늘 해소된 경보가 없습니다.")])
    );
    setText("openAlertCount", `열림 ${data.open_alerts.length}`);
    setText(
        "alertSummary",
        `열림 ${data.open_alerts.length} · 오늘 해소 ${data.resolved_alerts_today.length} · 재검수 대기 ${data.kpi.review_waiting}`
    );
}

// 경보 카드 1개: 열린 것은 내용, 해소된 것은 해소 시각과 방식. 작업자 화면에는 수동 해소 버튼 없음
function renderAlert(alert) {
    const item = document.createElement("li");
    item.className = "alert-card";
    item.dataset.alertType = alert.alert_type;
    item.dataset.status = alert.status;
    const head = document.createElement("div");
    head.className = "alert-head";
    if (alert.status === "RESOLVED") {
        head.append(makeBadge("status-badge", "RESOLVED", { state: "off" }));
    }
    head.append(makeBadge("alert-badge", ALERT_TYPE_TEXT[alert.alert_type] || alert.alert_type, {
        alertType: alert.alert_type,
    }));
    const device = document.createElement("strong");
    device.textContent = alert.device_code;
    const time = document.createElement("time");
    time.dateTime = alert.created_at;
    time.textContent = formatKst(alert.created_at);
    head.append(device, time);
    const body = document.createElement("p");
    if (alert.status === "RESOLVED") {
        body.textContent = `해소 ${formatKst(alert.resolved_at)} · ${resolveText(alert)}`;
    } else if (alert.alert_type === "INSPECTION_GAP") {
        body.textContent = `${alert.message} · 공백 시작 ${formatKst(alert.gap_started_at)}`;
    } else {
        body.textContent = alert.message;
    }
    item.append(head, body);
    if (alert.status === "OPEN" && alert.alert_type === "UNKNOWN") {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "btn-primary btn-small";
        button.disabled = true;
        button.title = "재검수 화면은 다음 단계(SCR-04)에서 열립니다";
        button.textContent = "재검수 입력";
        item.append(button);
    }
    return item;
}

// 해소 방식: 수동 · 이름 · "사유" / 판정불가는 재검수 / 그 밖은 경보 종류별 자동
function resolveText(alert) {
    if (alert.resolved_by_name) {
        const note = alert.resolve_note ? ` · "${alert.resolve_note}"` : "";
        return `수동 · ${alert.resolved_by_name}${note}`;
    }
    if (alert.alert_type === "UNKNOWN") {
        return "재검수";
    }
    return AUTO_RESOLVE_TEXT[alert.alert_type] || "자동";
}

function emptyItem(text) {
    const item = document.createElement("li");
    item.className = "alert-empty muted";
    item.textContent = text;
    return item;
}

// ---------- E10 오늘 KPI · E01 재검수 대기 수 ----------

function renderKpi(data) {
    const kpi = data.kpi;
    setText("kpiDate", `${kpi.date} · AI 판정 기준`);
    const values = {
        total: kpi.total,
        ok: kpi.ok,
        ng: kpi.ng,
        unknown: kpi.unknown,
        review_waiting: kpi.review_waiting,
        defect_rate: kpi.defect_rate,
        unknown_rate: kpi.unknown_rate,
        failure_rate: kpi.failure_rate,
        avg_ai_ms: kpi.avg_ai_ms,
        defect_rate_30m: kpi.defect_rate_30m,
    };
    Object.entries(values).forEach(([name, value]) => {
        const cell = document.querySelector(`.kpi-cell[data-kpi="${name}"]`);
        cell.querySelector(".kpi-value").textContent = kpiText(name, value);
    });
    // 검사 공백 중이면 불량률 숫자는 그대로, 단위 글자만 "검사 공백 중"
    const defectUnit = document.querySelector('.kpi-cell[data-kpi="defect_rate"] .kpi-unit');
    if (kpi.gap_open) {
        defectUnit.textContent = "검사 공백 중";
        defectUnit.dataset.state = "warn";
    } else {
        defectUnit.textContent = "%";
        delete defectUnit.dataset.state;
    }
    renderHourly(kpi.hourly);
    const count = document.getElementById("reviewWaitingCount");
    count.textContent = String(kpi.review_waiting);
    count.hidden = !kpi.review_waiting;
}

// 시간대별 막대: 높이 = 그 시간 합 / 가장 큰 시간 합, 아래부터 OK · UNKNOWN · NG
function renderHourly(hourly) {
    const chart = document.getElementById("hourlyChart");
    if (!hourly.length) {
        const empty = document.createElement("p");
        empty.className = "muted";
        empty.textContent = "오늘 판정 없음";
        chart.replaceChildren(empty);
        return;
    }
    const max = Math.max(...hourly.map((h) => h.ok + h.unknown + h.ng));
    chart.replaceChildren(
        ...hourly.map((h) => {
            const total = h.ok + h.unknown + h.ng;
            const hour = String(h.hour).padStart(2, "0");
            const bar = document.createElement("div");
            bar.className = "hour-bar";
            bar.title = `${hour}시 OK ${h.ok} · UNKNOWN ${h.unknown} · NG ${h.ng}`;
            const stack = document.createElement("div");
            stack.className = "hour-stack";
            stack.style.height = `${(total / max) * 100}%`;
            [["seg-ok", h.ok], ["seg-unknown", h.unknown], ["seg-ng", h.ng]].forEach(([name, value]) => {
                const seg = document.createElement("span");
                seg.className = name;
                seg.style.flexGrow = String(value);
                stack.append(seg);
            });
            const label = document.createElement("span");
            label.className = "hour-label";
            label.textContent = `${hour}시`;
            bar.append(stack, label);
            return bar;
        })
    );
}

const RATE_KPIS = ["defect_rate", "unknown_rate", "failure_rate", "defect_rate_30m"];

// 비율은 소수 첫째 자리, null은 N/A
function kpiText(name, value) {
    if (value === null) {
        return "N/A";
    }
    return RATE_KPIS.includes(name) ? value.toFixed(1) : String(value);
}

function rateText(value) {
    return value === null ? "N/A" : `${value.toFixed(1)}%`;
}

// ---------- 공통 도우미 ----------

function addCell(row, text = "") {
    const cell = document.createElement("td");
    cell.textContent = text;
    row.append(cell);
    return cell;
}

function makeBadge(className, text, data) {
    const badge = document.createElement("span");
    badge.className = className;
    badge.textContent = text;
    Object.assign(badge.dataset, data);
    return badge;
}

function renderTableMessage(tbody, columns, text) {
    const row = document.createElement("tr");
    const cell = addCell(row, text);
    cell.colSpan = columns;
    cell.className = "table-empty";
    tbody.replaceChildren(row);
}

function setText(id, text) {
    document.getElementById(id).textContent = text;
}

function setBusy(button, busy, label) {
    button.disabled = busy;
    button.textContent = label;
}

// 401 = 재발급도 실패(apiFetch가 로그아웃 중) → 타이머도 멈춤
function handleAuthStatus(status) {
    if (status === 401) {
        stopAutoRefresh();
        logout();
        return true;
    }
    return false;
}

// 응답 본문의 detail 또는 칸별 목록을 글자로 (JSON이 아니면 "오류 {status}")
async function readError(response) {
    try {
        const data = await response.json();
        if (data.detail) {
            return String(data.detail);
        }
        return Object.values(data).flat().join(" ") || `오류 ${response.status}`;
    } catch (error) {
        return `오류 ${response.status}`;
    }
}

document.addEventListener("DOMContentLoaded", initInspectionPage);
