// SCR-05 관리자 대시보드 (/dashboard/)
// API 4개(실시간 현황 · 오늘 재검수 · 오늘 정정 · 오늘 실패 요청)를 10초마다 함께 부르고, [새로고침]도 같은 함수 (결정 ②)
// 고른 실패 줄만 상세(시도 기록)를 따로 부름. 쓰기 요청은 경보 수동 해소 · 일일 마감
// 마감 조건 확인은 실시간 현황을 그릴 때마다, 일별 통계는 처음 · 마감 뒤에 따로 부름 (PL-06). 사용자 값과 API 값은 textContent로만 넣는다

const REFRESH_SEC = 10; // SCR-02 실시간과 같은 간격
const LOAD_FAILED = "불러오지 못했습니다 · 10초 뒤 다시 시도합니다";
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
const CAMERA_ROLES = [
    { role: "INSPECTION", name: "검사 카메라", lastSeen: "마지막 사진" },
    { role: "MONITOR", name: "감시 카메라", lastSeen: "마지막 영상" },
];
const GAP_HINT = "사진이 다시 오면 자동 해소. 수동 해소하면 공백 끝 = 감시 카메라 마지막 움직임 (해소 시각보다 늦으면 해소 시각)";
const RESOLVED_COLUMNS = 4;
const REVIEW_COLUMNS = 4;
const FAILURE_COLUMNS = 3;
const ATTEMPT_COLUMNS = 5;
// 쪽 나누기 · 표 줄 수: 목록이 길어지거나 비어도 칸 · 표 높이와 쪽 버튼 자리가 그대로 (ui.js createListPager · fillRows)
const LIST_PAGE_SIZE = 5; // 오늘 해소된 경보 · 재검수 · 정정 이력 · 실패 요청 한 쪽 5줄
const OPEN_ALERT_PAGE_SIZE = 2; // 열린 경보 카드 한 쪽 2장 (검사 공백과 감시 카메라 경보가 같이 열려도 한 쪽)
const END_REPORT_PAGE_SIZE = 3; // 종료 보고 한 쪽 3줄
const ATTEMPT_ROWS = 4; // 시도 기록 표 줄 수 = AI 서버 호출 최대 횟수 (settings AI_MAX_RETRY 3 + 1)
const DAILY_ROWS = 7; // 일별 통계 표 줄 수 = 최근 7일

const pageMessage = document.getElementById("pageMessage");
const refreshButton = document.getElementById("refreshButton");
const lastLoaded = document.getElementById("lastLoaded");
const modelBadge = document.getElementById("modelBadge");
const cameraCards = document.getElementById("cameraCards");
const kpiGrid = document.getElementById("kpiGrid");
const kpiMessage = document.getElementById("kpiMessage");
const unknownLine = document.getElementById("unknownLine");
const alertCards = document.getElementById("alertCards");
const alertEmpty = document.getElementById("alertEmpty");
const resolvedTableBody = document.getElementById("resolvedTableBody");
const reviewTableBody = document.getElementById("reviewTableBody");
const correctionList = document.getElementById("correctionList");
const failureTableBody = document.getElementById("failureTableBody");
const failureMore = document.getElementById("failureMore");
const attemptBox = document.getElementById("attemptBox");
const attemptEmpty = document.getElementById("attemptEmpty");
const attemptTableWrap = document.getElementById("attemptTableWrap");
const attemptTableBody = document.getElementById("attemptTableBody");
const attemptError = document.getElementById("attemptError");
const attemptLink = document.getElementById("attemptLink");
const closeChecks = document.getElementById("closeChecks");

let today = kstParts(new Date()).date; // 오늘 (한국 시간), live kpi.date가 바뀌면(자정을 넘김) 다음 갱신부터 그 날짜
let refreshTimer = null;
let loadingAll = false; // 갱신 진행 중 (10초 차례는 건너뜀)
let refreshAgain = false; // 갱신 · 해소 중에 다시 부르라는 요청이 있었음 → 끝난 뒤 한 번
let resolvingCount = 0; // 수동 해소 요청 중인 카드 수 (그동안 갱신은 건너뜀)
let lastSuccessAt = null; // API 1~4가 모두 성공한 마지막 시각
const shown = { live: false, reviews: false, corrections: false, failures: false }; // 한 번이라도 그렸는지 (갱신 실패 때 앞 내용을 둘지)
const resolvedIds = new Set(); // 이 창에서 해소한 경보 id (그 전에 출발한 갱신 응답이 카드를 다시 그리지 않게)
let selectedJobId = null; // 고른 실패 줄 (검사 요청 id)
let attemptSeq = 0; // 시도 기록 요청 번호 (늦게 온 응답은 버림)
let lastResolved = []; // 마지막으로 받은 목록 (쪽을 넘기면 이것으로 다시 그림)
let lastReviews = [];
let lastCorrections = [];
let lastFailures = [];

const openAlertPager = createListPager(document.getElementById("openAlertPager"), OPEN_ALERT_PAGE_SIZE, showOpenAlertPage);
const resolvedPager = createListPager(document.getElementById("resolvedPager"), LIST_PAGE_SIZE, () =>
    renderResolved(lastResolved)
);
const reviewPager = createListPager(document.getElementById("reviewPager"), LIST_PAGE_SIZE, () =>
    renderReviews(lastReviews)
);
const correctionPager = createListPager(document.getElementById("correctionPager"), LIST_PAGE_SIZE, () =>
    renderCorrections(lastCorrections)
);
const failurePager = createListPager(document.getElementById("failurePager"), LIST_PAGE_SIZE, renderFailureRows);

// ---------- 화면 진입 ----------

async function initDashboardPage() {
    const me = await loadCurrentUser("ADMIN"); // 작업자는 /inspection/ 으로 (설계서의 403은 API 응답)
    if (!me) {
        return;
    }
    // 불러오기 전에도 표 자리를 다 잡아 둠 (빈 줄, ui.js fillRows)
    fillRows(resolvedTableBody, RESOLVED_COLUMNS, LIST_PAGE_SIZE);
    fillRows(reviewTableBody, REVIEW_COLUMNS, LIST_PAGE_SIZE);
    fillRows(failureTableBody, FAILURE_COLUMNS, LIST_PAGE_SIZE);
    fillRows(attemptTableBody, ATTEMPT_COLUMNS, ATTEMPT_ROWS);
    fillRows(dailyTableBody, DAILY_COLUMNS, DAILY_ROWS);
    startClock(); // 머리 줄 현재 시간 (timefmt.js)
    setInterval(tickElapsed, 1000); // 카메라 「N초 전」 · 공백 「N분 N초째」 글자만 (API 호출 없음)
    refreshButton.addEventListener("click", onRefresh);
    alertCards.addEventListener("submit", onResolveSubmit);
    reviewTableBody.addEventListener("click", onHistoryLinkClick);
    reviewTableBody.addEventListener("keydown", onHistoryLinkKeydown);
    correctionList.addEventListener("click", onHistoryLinkClick);
    correctionList.addEventListener("keydown", onHistoryLinkKeydown);
    failureTableBody.addEventListener("click", onFailureClick);
    failureTableBody.addEventListener("keydown", onFailureKeydown);
    document.addEventListener("visibilitychange", onVisibilityChange);
    await refreshAll();
    startAutoRefresh();
}

// ---------- 10초 갱신 · [새로고침] (결정 ②) ----------

function startAutoRefresh() {
    clearInterval(refreshTimer);
    refreshTimer = setInterval(() => refreshAll(), REFRESH_SEC * 1000);
}

// 탭이 안 보이면 멈추고, 다시 보이면 바로 1번 + 타이머 다시 (SCR-02와 같음)
function onVisibilityChange() {
    if (document.hidden) {
        clearInterval(refreshTimer);
        refreshTimer = null;
        return;
    }
    refreshAll();
    startAutoRefresh();
}

// [새로고침]: 위 메시지를 지우고 바로 갱신, 10초 타이머는 다시 셈
function onRefresh() {
    showMessage(pageMessage, "");
    startAutoRefresh();
    refreshAll({ again: true });
}

// API 1~4를 함께 부르고 받은 것만 그림. 진행 중이면 건너뜀 (again이면 끝난 뒤 한 번),
// 수동 해소 요청 중이면 건너뛰고 해소가 끝난 뒤 한 번
async function refreshAll({ again = false } = {}) {
    if (resolvingCount > 0) {
        refreshAgain = true;
        return;
    }
    if (loadingAll) {
        refreshAgain = refreshAgain || again;
        return;
    }
    loadingAll = true;
    setRefreshState("loading");
    const day = today;
    const [liveResult, reviewResult, correctionResult, failureResult] = await Promise.allSettled([
        loadJson("/api/v1/inspection/live/"),
        loadJson(`/api/v1/reviews/?date=${day}`),
        loadJson(`/api/v1/corrections/?date=${day}`),
        loadJson(`/api/v1/inspections/?decision=FAILED&from=${day}&to=${day}`),
    ]);
    let allOk = false;
    try {
        const failures = settledValue(failureResult);
        const corrections = settledValue(correctionResult);
        if (failures) {
            renderFailures(failures, day);
        } else if (!shown.failures) {
            showFailureError();
        }
        if (corrections) {
            renderCorrections(corrections);
        } else if (!shown.corrections) {
            showCorrectionError(correctionResult.reason);
        }
        const reviews = settledValue(reviewResult);
        if (reviews) {
            renderReviews(reviews);
        } else if (!shown.reviews) {
            showTableMessage(reviewTableBody, REVIEW_COLUMNS, LIST_PAGE_SIZE, LOAD_FAILED, reviewPager);
        }
        const live = settledValue(liveResult);
        if (live) {
            renderLive(live, { failures, corrections });
        } else if (!shown.live) {
            showLiveError();
        }
        allOk = Boolean(live && reviews && corrections && failures);
    } finally {
        loadingAll = false; // 그리다 오류가 나도 다음 차례는 돎
        if (allOk) {
            lastSuccessAt = new Date();
        }
        setRefreshState(allOk ? "ok" : "fail");
    }
    if (refreshAgain && resolvingCount === 0) {
        refreshAgain = false;
        await refreshAll();
    }
}

// GET → JSON. 실패면 { status, detail }을 던짐 (네트워크 오류는 status 0, 401은 apiFetch가 로그인 화면으로)
async function loadJson(url) {
    let response;
    try {
        response = await apiFetch(url);
    } catch (error) {
        throw { status: 0, detail: "" };
    }
    if (!response.ok) {
        throw { status: response.status, detail: await readError(response) };
    }
    return response.json();
}

function settledValue(result) {
    return result.status === "fulfilled" ? result.value : null;
}

// 머리 줄: 「마지막 갱신 HH:MM:SS」 = API 1~4가 모두 성공한 시각, 하나라도 실패면 「갱신 실패 · 마지막 갱신 HH:MM:SS」
function setRefreshState(state) {
    if (state === "loading") {
        refreshButton.disabled = true;
        refreshButton.textContent = "불러오는 중…";
        return;
    }
    refreshButton.disabled = false;
    refreshButton.textContent = "새로고침";
    if (state === "ok") {
        lastLoaded.textContent = `마지막 갱신 ${formatTime(lastSuccessAt)}`;
        delete lastLoaded.dataset.state;
        return;
    }
    lastLoaded.textContent = lastSuccessAt ? `갱신 실패 · 마지막 갱신 ${formatTime(lastSuccessAt)}` : "갱신 실패";
    lastLoaded.dataset.state = "fail";
}

// ---------- 실시간 현황으로 그리는 칸 (E01 · 모델 · E02 · E03 · E04 · E05 · E09) ----------

function renderLive(live, { failures, corrections }) {
    const openAlerts = currentOpenAlerts(live);
    renderTabs(openAlerts);
    renderModelBadge(live);
    renderCameras(live, openAlerts);
    renderKpi(live.kpi, failures, corrections);
    renderOpenAlerts(openAlerts);
    renderResolved(live.resolved_alerts_today);
    renderCloseChecks(live, openAlerts);
    shown.live = true;
    if (live.kpi.date !== today) {
        // 자정을 넘김: 다음 갱신부터 새 날짜로 재검수 · 정정 · 실패 목록, 고른 실패 줄은 지움
        today = live.kpi.date;
        clearFailureSelection();
    }
}

// 열린 경보 = live open_alerts에서 이 창이 방금 해소한 경보를 뺀 것
// (해소 전에 출발한 갱신 응답에는 아직 열림으로 옴, 서버 목록에서 빠지면 기억도 지움)
function currentOpenAlerts(live) {
    const ids = new Set(live.open_alerts.map((alert) => alert.id));
    resolvedIds.forEach((id) => {
        if (!ids.has(id)) {
            resolvedIds.delete(id);
        }
    });
    return live.open_alerts.filter((alert) => !resolvedIds.has(alert.id));
}

// E01 「대시보드 N」: 열린 경보 수 (판정불가 포함), 0이면 숨김
function renderTabs(openAlerts) {
    const count = document.getElementById("openAlertCount");
    count.textContent = String(openAlerts.length);
    count.hidden = !openAlerts.length;
}

function renderModelBadge(live) {
    modelBadge.hidden = false;
    if (live.model_key) {
        modelBadge.textContent = `사용 중 모델 ${live.model_key} · 규칙 ${live.rule_version}`;
        delete modelBadge.dataset.state;
    } else {
        modelBadge.textContent = "사용 중 모델 없음";
        modelBadge.dataset.state = "fail";
    }
}

// live를 처음부터 못 받으면 그 칸들에 안내 (한 번 그린 뒤 실패면 앞 화면을 그대로 둠)
function showLiveError() {
    setText("cameraSummary", "");
    cameraCards.replaceChildren(mutedText(LOAD_FAILED));
    setText("sessionLine", "");
    kpiGrid.hidden = true;
    kpiMessage.hidden = false;
    kpiMessage.textContent = LOAD_FAILED;
    setText("openAlertSummary", "-");
    unknownLine.classList.add("is-off");
    alertCards.replaceChildren(mutedText(LOAD_FAILED));
    openAlertPager.slice([]);
    alertEmpty.hidden = true;
    showTableMessage(resolvedTableBody, RESOLVED_COLUMNS, LIST_PAGE_SIZE, LOAD_FAILED, resolvedPager);
    setText("closeDate", "");
    closeChecks.replaceChildren(mutedItem(LOAD_FAILED));
}

// ---------- E02 카메라 상태 ----------

function renderCameras(live, openAlerts) {
    setText("cameraSummary", `사용 중 카메라 ${live.cameras.length}대`);
    cameraCards.replaceChildren(
        ...CAMERA_ROLES.map((info) => {
            const camera = live.cameras.find((item) => item.device_role === info.role);
            return camera ? cameraCard(camera, info, live, openAlerts) : missingCamera(info);
        })
    );
    const session = live.session;
    setText(
        "sessionLine",
        session
            ? `세션 #${session.id} 가동 중 · 시작 ${formatKst(session.started_at)} ${session.started_by_name} · ${session.interval_sec}초 간격`
            : "가동 중 세션 없음"
    );
    markClipped(document.getElementById("cameraPanel"));
}

// 검사 카메라: 마지막 사진 · 열린 검사 공백이면 강조와 공백 시작
// 감시 카메라: 마지막 영상 · 흐름 있음/없음(live line_flowing) · 흐름 시작 · 마지막 움직임 · 감시 점검 · 끊김 경보 배지
function cameraCard(camera, info, live, openAlerts) {
    const card = document.createElement("article");
    card.className = "camera-card";
    card.dataset.deviceRole = camera.device_role;
    const head = document.createElement("h4");
    head.append(`${info.name} ${camera.device_code}`);
    const list = document.createElement("dl");
    list.className = "info-list is-oneline";
    addInfo(list, info.lastSeen, timeWithAgo(camera.last_seen_at));
    if (camera.device_role === "INSPECTION") {
        const gap = openAlerts.find((alert) => alert.alert_type === "INSPECTION_GAP");
        card.dataset.state = gap ? "gap" : "normal";
        if (gap) {
            head.append(stateBadge("INSPECTION_GAP", "검사 공백"));
        }
        // 공백 시작 줄은 늘 두고 열린 공백이 없으면 안 보이게만 함 (카드 높이가 그대로)
        addInfo(list, "공백 시작", gap ? sinceText(gap.gap_started_at) : "").forEach((element) =>
            element.classList.toggle("is-off", !gap)
        );
    } else {
        card.dataset.state = "normal";
        head.append(live.line_flowing ? stateBadge("flow", "흐름 있음") : stateBadge("noflow", "흐름 없음"));
        openAlerts
            .filter((alert) => alert.alert_type === "MONITOR_CHECK" || alert.alert_type === "MONITOR_OFFLINE")
            .forEach((alert) => head.append(stateBadge(alert.alert_type, ALERT_TYPE_TEXT[alert.alert_type])));
        addInfo(list, "흐름 시작", formatKst(camera.motion_started_at));
        addInfo(list, "마지막 움직임", formatKst(camera.last_motion_at));
    }
    card.append(head, list);
    return card;
}

// 그 역할의 사용 중 카메라가 없으면 카메라 관리로 가는 줄
function missingCamera(info) {
    const line = document.createElement("p");
    line.className = "camera-missing";
    line.dataset.deviceRole = info.role;
    const link = document.createElement("a");
    link.href = "/dashboard/devices/";
    link.textContent = "카메라 관리에서 지정 →";
    line.append(`사용 중인 ${info.name} 없음 · `, link);
    return line;
}

function addInfo(list, label, value) {
    const term = document.createElement("dt");
    term.textContent = label;
    const detail = document.createElement("dd");
    detail.append(value);
    list.append(term, detail);
    return [term, detail];
}

// "HH:MM:SS (N초 전)" : 뒤 글자는 1초마다 tickElapsed가 고침. 값이 없으면 "아직 없음"
function timeWithAgo(value) {
    const fragment = document.createDocumentFragment();
    if (!value) {
        fragment.append("아직 없음");
        return fragment;
    }
    const ago = document.createElement("span");
    ago.className = "muted";
    ago.dataset.ago = value;
    ago.textContent = formatAgo(value);
    fragment.append(`${formatKst(value)} `, ago);
    return fragment;
}

// "HH:MM:SS (N분 N초째)" : 뒤 글자는 1초마다 tickElapsed가 고침
function sinceText(value) {
    const fragment = document.createDocumentFragment();
    const since = document.createElement("span");
    since.dataset.since = value;
    since.textContent = `(${elapsedText(value)}째)`;
    fragment.append(`${formatKst(value)} `, since);
    return fragment;
}

function elapsedText(value) {
    const seconds = secondsSince(value);
    if (seconds < 60) {
        return `${seconds}초`;
    }
    if (seconds < 3600) {
        return `${Math.floor(seconds / 60)}분 ${seconds % 60}초`;
    }
    return `${Math.floor(seconds / 3600)}시간 ${Math.floor((seconds % 3600) / 60)}분`;
}

function tickElapsed() {
    document.querySelectorAll("[data-ago]").forEach((element) => {
        element.textContent = formatAgo(element.dataset.ago);
    });
    document.querySelectorAll("[data-since]").forEach((element) => {
        element.textContent = `(${elapsedText(element.dataset.since)}째)`;
    });
}

function stateBadge(state, text) {
    const badge = document.createElement("span");
    badge.className = "state-badge";
    badge.dataset.state = state;
    badge.textContent = text;
    return badge;
}

// ---------- E03 오늘 KPI · 두 기준 (결정 ⑤) ----------

// failures · corrections는 이번 갱신에 받은 응답 (못 받았으면 null → 「건」만)
function renderKpi(kpi, failures, corrections) {
    kpiMessage.hidden = true;
    kpiGrid.hidden = false;
    setKpi("total", String(kpi.total), failures ? `건 · 요청 ${kpi.total + failures.count}` : "건");
    setKpi("ai", `${kpi.ok} · ${kpi.ng} · ${kpi.unknown}`);
    setKpi("final", `${kpi.final_ok} · ${kpi.final_ng}`);
    setKpi(
        "defect",
        `${rateText(kpi.defect_rate)}/${rateText(kpi.final_defect_rate)}`, // 그림처럼 붙여 씀 (칸이 좁음)
        kpi.gap_open ? "검사 공백 중" : "%",
        kpi.gap_open
    );
    setKpi("review", String(kpi.review_waiting));
    const latest = corrections && corrections.length ? corrections[0] : null; // 정정 목록은 최근 순
    setKpi(
        "correction",
        String(kpi.correction_count),
        latest ? `건 (${minuteText(latest.captured_at)} ${latest.before_decision}→${latest.after_decision})` : "건"
    );
    setKpi("unknown_rate", rateText(kpi.unknown_rate));
    setKpi("failure", rateText(kpi.failure_rate), failures ? `% (FAILED ${failures.count})` : "%");
    // 진행 중인 공백은 받은 시점 값 (10초마다 바뀜)
    setKpi("gap", String(kpi.gap_minutes), kpi.gap_open ? "분 · 진행 중" : "분", kpi.gap_open);
    setKpi("avg_ai", kpi.avg_ai_ms === null ? "N/A" : String(kpi.avg_ai_ms));
}

function setKpi(name, value, unit = null, warn = false) {
    const cell = kpiGrid.querySelector(`.kpi-cell[data-kpi="${name}"]`);
    cell.querySelector(".kpi-value").textContent = value;
    const unitElement = cell.querySelector(".kpi-unit");
    if (unit !== null) {
        unitElement.textContent = unit;
    }
    if (warn) {
        unitElement.dataset.state = "warn";
    } else {
        delete unitElement.dataset.state;
    }
}

// 비율은 소수 첫째 자리 (SCR-02와 같음), null은 N/A
function rateText(value) {
    return value === null ? "N/A" : value.toFixed(1);
}

// 결과 시각 HH:MM (오늘이 아니면 MM-DD HH:MM)
function minuteText(value) {
    if (isToday(value)) {
        return formatMinute(value);
    }
    const parts = kstParts(new Date(value));
    return `${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
}

// ---------- E04 열린 경보 · 수동 해소 (결정 ⑥ ⑦) ----------

// 판정불가는 한 줄, 나머지는 카드. 카드는 경보 id로 맞춰 남은 카드는 글자만 고침 (입력 · 커서 · 칸 아래 오류가 그대로)
function renderOpenAlerts(openAlerts) {
    const unknownCount = openAlerts.filter((alert) => alert.alert_type === "UNKNOWN").length;
    const manual = openAlerts.filter((alert) => alert.alert_type !== "UNKNOWN");
    setText(
        "openAlertSummary",
        unknownCount ? `열림 ${openAlerts.length} (판정불가 ${unknownCount} 포함)` : `열림 ${openAlerts.length}`
    );
    unknownLine.classList.toggle("is-off", !unknownCount); // 자리는 늘 남김 (나타나도 아래 카드가 안 밀림)
    unknownLine.textContent = `판정불가 ${unknownCount}건 · 재검수 화면에서 입력 →`;

    alertCards.querySelectorAll(":scope > :not(article)").forEach((element) => element.remove()); // 불러오는 중 · 오류 글
    const ids = new Set(manual.map((alert) => alert.id));
    let lostInput = false;
    alertCards.querySelectorAll(":scope > article.alert-card").forEach((card) => {
        if (!ids.has(Number(card.dataset.alertId))) {
            lostInput = lostInput || Boolean(card.querySelector("textarea").value.trim());
            card.remove();
        }
    });
    manual.forEach((alert, index) => {
        let card = alertCards.querySelector(`:scope > article[data-alert-id="${alert.id}"]`);
        if (card) {
            updateAlertCard(card, alert);
        } else {
            card = alertCard(alert);
        }
        const at = alertCards.children[index] || null;
        if (at !== card) {
            alertCards.insertBefore(card, at); // 새 카드만 끼움 (남은 카드는 순서가 그대로라 옮기지 않음)
        }
    });
    alertEmpty.hidden = manual.length > 0;
    showOpenAlertPage();
    if (lostInput) {
        showMessage(pageMessage, "입력 중이던 경보가 해소되어 사라졌습니다 · 오늘 해소 표에서 확인하세요", "info");
    }
}

// 열린 경보 카드 쪽 나누기: 카드는 모두 두고(입력 중인 사유가 그대로) 이 쪽 카드만 보이게 함
// 사유를 입력 중인 카드가 새 경보에 밀려 다른 쪽으로 가면 그 카드가 있는 쪽을 보여 줌
function showOpenAlertPage() {
    const cards = [...alertCards.querySelectorAll(":scope > article.alert-card")];
    const focused = document.activeElement ? document.activeElement.closest("article.alert-card") : null;
    let shownCards = openAlertPager.slice(cards);
    if (focused && cards.includes(focused) && !shownCards.includes(focused)) {
        openAlertPager.page = Math.floor(cards.indexOf(focused) / OPEN_ALERT_PAGE_SIZE) + 1;
        shownCards = openAlertPager.slice(cards);
    }
    cards.forEach((card) => {
        card.hidden = !shownCards.includes(card);
    });
    markClipped(alertCards);
}

function alertCard(alert) {
    const card = document.createElement("article");
    card.className = "alert-card";
    card.dataset.alertId = alert.id;
    card.dataset.alertType = alert.alert_type;
    card.dataset.status = "OPEN";

    const head = document.createElement("div");
    head.className = "alert-head";
    const device = document.createElement("span");
    device.className = "alert-device";
    const time = document.createElement("time");
    head.append(stateBadge(alert.alert_type, ALERT_TYPE_TEXT[alert.alert_type]), device, time);
    const message = document.createElement("p");
    message.className = "alert-message clip";
    card.append(head, message);
    if (alert.alert_type === "INSPECTION_GAP") {
        const gap = document.createElement("p");
        gap.className = "alert-gap clip";
        card.append(gap);
    }
    card.append(resolveForm(alert));
    updateAlertCard(card, alert);
    return card;
}

// 남아 있는 카드는 글자만 고침 (form은 건드리지 않음)
function updateAlertCard(card, alert) {
    card.querySelector(".alert-device").textContent = alert.device_code || "-";
    card.querySelector(".alert-head time").textContent = formatKst(alert.created_at);
    card.querySelector(".alert-message").textContent = alert.message;
    const gap = card.querySelector(".alert-gap");
    if (gap && gap.dataset.start !== alert.gap_started_at) {
        gap.dataset.start = alert.gap_started_at;
        gap.replaceChildren("공백 시작 ", sinceText(alert.gap_started_at));
    }
}

function resolveForm(alert) {
    const form = document.createElement("form");
    form.className = "resolve-form";
    form.noValidate = true;
    const textareaId = `resolveNote${alert.id}`;
    const label = document.createElement("label");
    label.htmlFor = textareaId;
    label.textContent = "해소 사유 (필수)";
    const textarea = document.createElement("textarea");
    textarea.id = textareaId;
    textarea.name = "resolve_note";
    textarea.rows = 2;
    textarea.maxLength = 255; // DB 칸 길이 (alert.resolve_note)
    textarea.placeholder = "예: 커넥터 재체결 후 확인, 공백 구간 배추 육안 확인";
    const fieldError = document.createElement("p");
    fieldError.className = "field-error clip";
    fieldError.dataset.errorFor = "resolve_note";
    const formError = document.createElement("p");
    formError.className = "form-error clip";
    formError.setAttribute("role", "alert");
    const errors = document.createElement("div");
    errors.className = "resolve-errors"; // 칸 오류 · 요청 오류가 같이 쓰는 한 줄 자리 (나와도 카드 높이가 그대로)
    errors.append(fieldError, formError);
    const actions = document.createElement("div");
    actions.className = "resolve-actions";
    const button = document.createElement("button");
    button.type = "submit";
    button.className = "btn-primary btn-small";
    button.textContent = "수동 해소";
    actions.append(button);
    if (alert.alert_type === "INSPECTION_GAP") {
        const hint = document.createElement("p");
        hint.className = "muted";
        hint.textContent = GAP_HINT; // BR-21
        hint.title = GAP_HINT; // 좁은 화면에서 두 줄 넘게 잘려도 전체 글
        actions.append(hint);
    }
    form.append(label, textarea, errors, actions);
    return form;
}

// POST /api/v1/alerts/{id}/resolve/ (확인 창 없음, 사유 필수가 확인 역할)
async function onResolveSubmit(event) {
    const form = event.target.closest("form.resolve-form");
    if (!form) {
        return;
    }
    event.preventDefault();
    const card = form.closest("article.alert-card");
    const alertId = Number(card.dataset.alertId);
    const alertName = `${ALERT_TYPE_TEXT[card.dataset.alertType]} ${card.querySelector(".alert-device").textContent}`;
    const textarea = form.elements.resolve_note;
    const button = form.querySelector("button[type='submit']");
    const fieldError = form.querySelector('[data-error-for="resolve_note"]');
    const formError = form.querySelector(".form-error");
    if (button.disabled) {
        return;
    }
    fieldError.textContent = "";
    formError.textContent = "";
    const note = textarea.value.trim();
    if (!note) {
        fieldError.textContent = "해소 사유를 입력하세요."; // 서버 문구와 같음, 요청 안 함
        textarea.focus();
        return;
    }
    resolvingCount += 1; // 그동안 자동 갱신은 건너뜀
    button.disabled = true;
    button.textContent = "해소 중…";
    textarea.readOnly = true;
    let response = null;
    try {
        response = await apiFetch(`/api/v1/alerts/${alertId}/resolve/`, {
            method: "POST",
            body: JSON.stringify({ resolve_note: note }),
        });
    } catch (error) {
        response = null;
    }
    resolvingCount -= 1;
    if (response && response.status === 401) {
        return; // apiFetch가 로그인 화면으로 보내는 중
    }
    if (response && response.ok) {
        // 다른 창에서 먼저 해소한 경보도 200 (오류 아님)
        resolvedIds.add(alertId);
        card.remove();
        alertEmpty.hidden = Boolean(alertCards.querySelector(":scope > article"));
        showOpenAlertPage();
        showMessage(pageMessage, `경보를 해소했습니다 (경보 #${alertId} · ${alertName})`, "info");
        refreshAgain = false;
        await refreshAll({ again: true }); // 오늘 해소 표 · KPI · 마감 조건에 들어감
        return;
    }
    if (response && response.status === 404) {
        resolvedIds.add(alertId); // 없는 경보: 카드를 치우고 다시 불러옴
        card.remove();
        alertEmpty.hidden = Boolean(alertCards.querySelector(":scope > article"));
        showOpenAlertPage();
        showMessage(pageMessage, `이미 없는 경보입니다 (경보 #${alertId})`);
        refreshAgain = false;
        await refreshAll({ again: true });
        return;
    }
    button.disabled = false;
    button.textContent = "수동 해소";
    textarea.readOnly = false;
    if (!response) {
        formError.textContent = "연결이 끊겨 해소하지 못했습니다 · 다시 눌러 주세요";
    } else if (response.status === 400) {
        await showResolveErrors(response, fieldError, formError);
    } else {
        formError.textContent = await readError(response); // 403 등: 서버 detail 그대로
    }
    if (refreshAgain && resolvingCount === 0) {
        refreshAgain = false;
        refreshAll(); // 해소 요청 중에 건너뛴 갱신을 한 번
    }
}

// 400: resolve_note는 칸 아래, 그 밖(판정불가 경보 등)은 카드 안 오류 줄
async function showResolveErrors(response, fieldError, formError) {
    let data = {};
    try {
        data = await response.json();
    } catch (error) {
        formError.textContent = `해소하지 못했습니다. (오류 ${response.status})`;
        return;
    }
    const others = [];
    Object.entries(data).forEach(([field, messages]) => {
        const text = [].concat(messages).join(" ");
        if (field === "resolve_note") {
            fieldError.textContent = text;
        } else {
            others.push(text);
        }
    });
    formError.textContent = others.join(" ");
}

// ---------- E05 오늘 해소된 경보 (결정 ⑧) ----------

// 한 쪽 5줄, 마지막 쪽 · 0건도 빈 줄로 5줄 (긴 사유는 한 줄에서 … , 마우스를 올리면 전체)
function renderResolved(rows) {
    lastResolved = rows;
    if (!rows.length) {
        showTableMessage(resolvedTableBody, RESOLVED_COLUMNS, LIST_PAGE_SIZE, "오늘 해소한 경보 없음", resolvedPager);
        return;
    }
    resolvedTableBody.replaceChildren(
        ...resolvedPager.slice(rows).map((alert) => {
            const tr = document.createElement("tr");
            addCell(tr, formatKst(alert.created_at));
            addCell(tr).append(stateBadge(alert.alert_type, ALERT_TYPE_TEXT[alert.alert_type]));
            addCell(tr, formatKst(alert.resolved_at));
            addCell(tr, resolveText(alert));
            return tr;
        })
    );
    fillRows(resolvedTableBody, RESOLVED_COLUMNS, LIST_PAGE_SIZE);
    markClipped(resolvedTableBody);
}

// 해소 방식: 수동 · 이름 · "사유" / 재검수 (판정불가) / 자동 (SCR-02 · SCR-06과 같은 문구)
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

// ---------- E06 재검수 · 정정 확인 (결정 ⑨) ----------

function renderReviews(rows) {
    shown.reviews = true;
    lastReviews = rows;
    if (!rows.length) {
        showTableMessage(reviewTableBody, REVIEW_COLUMNS, LIST_PAGE_SIZE, "오늘 재검수 없음", reviewPager);
        return;
    }
    reviewTableBody.replaceChildren(
        ...reviewPager.slice(rows).map((row) => {
            const tr = document.createElement("tr");
            tr.dataset.jobId = row.job_id;
            tr.tabIndex = 0;
            tr.title = "검사 이력에서 보기";
            addCell(tr, formatKst(row.captured_at));
            addCell(tr).append(decisionBadge("UNKNOWN")); // 재검수는 판정불가 결과에만 있음
            addCell(tr).append(decisionBadge(row.review_decision), ` ${row.reviewer_name}`);
            const final = addCell(tr);
            final.append(decisionBadge(row.final_decision));
            if (row.final_source === "CORRECTION") {
                const tag = document.createElement("span");
                tag.className = "source-tag";
                tag.dataset.source = "CORRECTION";
                tag.textContent = "정정";
                final.append(tag);
            }
            return tr;
        })
    );
    fillRows(reviewTableBody, REVIEW_COLUMNS, LIST_PAGE_SIZE);
    markClipped(reviewTableBody);
}

// 정정 줄: 촬영 날짜·시각은 늘 MM-DD HH:MM:SS (어제 결과를 오늘 정정한 줄도 있음)
// 한 쪽 5줄, 한 줄 높이는 그대로 (긴 사유는 … , 마우스를 올리면 전체 글)
function renderCorrections(rows) {
    shown.corrections = true;
    lastCorrections = rows;
    if (!rows.length) {
        correctionList.replaceChildren(mutedItem("오늘 정정 없음"));
        correctionPager.slice([]);
        return;
    }
    correctionList.replaceChildren(
        ...correctionPager.slice(rows).map((row) => {
            const item = document.createElement("li");
            item.dataset.jobId = row.job_id;
            item.tabIndex = 0;
            item.textContent =
                `촬영 ${formatKst(row.captured_at)} 결과 ${row.before_decision} → ${row.after_decision}` +
                ` · 정정 ${formatKst(row.corrected_at)} ${row.corrected_by_name} · 사유: ${row.correction_reason}`;
            item.title = `${item.textContent} (누르면 검사 이력에서 보기)`;
            return item;
        })
    );
}

// 정정 목록 403(권한이 바뀐 경우)은 서버 문구, 그 밖은 「불러오지 못했습니다」
function showCorrectionError(reason) {
    const text = reason && reason.status === 403 && reason.detail ? reason.detail : LOAD_FAILED;
    correctionList.replaceChildren(mutedItem(text));
    correctionPager.slice([]);
}

// 재검수 줄 · 정정 줄 → 검사 이력 상세 (정정은 상세에서)
function onHistoryLinkClick(event) {
    const row = event.target.closest("[data-job-id]");
    if (row) {
        window.location.href = `/inspection/history/?id=${row.dataset.jobId}`;
    }
}

function onHistoryLinkKeydown(event) {
    if (event.key === "Enter") {
        onHistoryLinkClick(event);
    }
}

// ---------- E07 실패 현황 (결정 ⑩) ----------

// 오늘 회차의 실패 요청 첫 쪽(50줄)을 화면에서 5줄씩, 고른 줄은 같은 job id가 있으면 그대로 (시도 기록은 다시 부르지 않음)
function renderFailures(data, day) {
    shown.failures = true;
    const rows = data.results;
    lastFailures = rows;
    const more = data.count > rows.length;
    setText(
        "failureSummary",
        more ? `${data.count}건 중 최근 ${rows.length}건 · 판정이 아니라 작업 실패` : `FAILED ${data.count} · 판정이 아니라 작업 실패`
    );
    failureMore.classList.toggle("is-off", !more); // 자리는 늘 남김
    failureMore.href = `/inspection/history/?from=${day}&to=${day}&decision=FAILED`;
    if (!rows.length) {
        showTableMessage(failureTableBody, FAILURE_COLUMNS, LIST_PAGE_SIZE, "오늘 실패한 검사 요청 없음", failurePager);
        clearFailureSelection();
        attemptBox.classList.add("is-off");
        return;
    }
    attemptBox.classList.remove("is-off");
    renderFailureRows();
    if (selectedJobId !== null && !rows.some((row) => row.id === selectedJobId)) {
        clearFailureSelection(); // 50줄 밖으로 밀림
    }
    markSelectedFailure();
}

// 실패 줄 한 쪽 (쪽을 넘겨도 고른 줄은 그대로, 그 줄이 이 쪽에 있으면 표시)
function renderFailureRows() {
    failureTableBody.replaceChildren(
        ...failurePager.slice(lastFailures).map((row) => {
            const tr = document.createElement("tr");
            tr.dataset.jobId = row.id;
            tr.tabIndex = 0;
            tr.title = "시도별 기록 보기";
            addCell(tr, formatKst(row.scheduled_at));
            addCell(tr, row.error_message || "-");
            addCell(tr, String(row.retry_count));
            return tr;
        })
    );
    fillRows(failureTableBody, FAILURE_COLUMNS, LIST_PAGE_SIZE);
    markSelectedFailure();
    markClipped(failureTableBody);
}

function showFailureError() {
    setText("failureSummary", "-");
    showTableMessage(failureTableBody, FAILURE_COLUMNS, LIST_PAGE_SIZE, LOAD_FAILED, failurePager);
    attemptBox.classList.add("is-off");
}

function onFailureClick(event) {
    const row = event.target.closest("tr[data-job-id]");
    if (row) {
        openFailure(Number(row.dataset.jobId));
    }
}

function onFailureKeydown(event) {
    if (event.key === "Enter") {
        onFailureClick(event);
    }
}

function markSelectedFailure() {
    failureTableBody.querySelectorAll("tr[data-job-id]").forEach((row) => {
        row.classList.toggle("is-selected", Number(row.dataset.jobId) === selectedJobId);
    });
}

function clearFailureSelection() {
    selectedJobId = null;
    attemptSeq += 1; // 오는 중인 시도 기록 응답은 버림
    markSelectedFailure();
    showAttemptText("왼쪽에서 실패 요청을 고르세요");
}

// 안내 글 · 시도 표 · 오류 줄 · 이력 링크는 자리를 늘 남기고 보이기만 바꿈 (시도 칸 높이가 그대로)
function showAttemptText(text) {
    attemptEmpty.hidden = false;
    attemptEmpty.textContent = text;
    attemptTableWrap.classList.add("is-off");
    attemptError.classList.add("is-off");
    attemptLink.classList.add("is-off");
}

// GET /api/v1/inspections/{job id}/ 의 attempts (요청 번호가 다르면 늦게 온 응답이라 버림)
async function openFailure(jobId) {
    selectedJobId = jobId;
    markSelectedFailure();
    const seq = ++attemptSeq;
    showAttemptText("불러오는 중…");
    let data = null;
    try {
        data = await loadJson(`/api/v1/inspections/${jobId}/`);
    } catch (error) {
        data = null;
    }
    if (seq !== attemptSeq) {
        return;
    }
    if (!data) {
        showAttemptText("시도 기록을 불러오지 못했습니다"); // 줄 선택은 그대로, 다시 누르면 다시 부름
        return;
    }
    renderAttempts(data);
}

// 시도 · 요청 · 확정 · 걸린 시간(확정 − 요청, 초 소수 첫째) · 응답(HTTP 코드, 없으면 「응답 없음」)
function renderAttempts(data) {
    if (data.attempts.length) {
        attemptEmpty.hidden = true;
        attemptTableWrap.classList.remove("is-off");
        attemptTableBody.replaceChildren(
            ...data.attempts.map((attempt) => {
                const tr = document.createElement("tr");
                addCell(tr, String(attempt.attempt_no));
                addCell(tr, formatKst(attempt.requested_at));
                addCell(tr, formatKst(attempt.received_at));
                addCell(tr, durationText(attempt.requested_at, attempt.received_at));
                addCell(tr, attempt.http_status === null ? "응답 없음" : String(attempt.http_status));
                return tr;
            })
        );
        fillRows(attemptTableBody, ATTEMPT_COLUMNS, ATTEMPT_ROWS);
    } else {
        showAttemptText("AI 서버 호출 기록 없음 (사진을 찾지 못했거나 요청이 멈춘 경우)");
    }
    attemptError.classList.toggle("is-off", !data.error_message);
    attemptError.textContent = `오류: ${data.error_message || ""}`;
    attemptLink.classList.remove("is-off");
    attemptLink.href = `/inspection/history/?id=${data.id}`;
    markClipped(attemptBox);
}

function durationText(requestedAt, receivedAt) {
    if (!requestedAt || !receivedAt) {
        return "-";
    }
    return `${((new Date(receivedAt) - new Date(requestedAt)) / 1000).toFixed(1)}초`;
}

// ---------- E09 마감 조건 · E10 종료 보고 · 마감 버튼 · E08 일별 통계 (PL-06) ----------

// 마감 조건은 마감 조건 확인 API로 (BR-25 세 조건, 날짜 = 실시간 현황의 오늘). [마감]은 세 조건이 모두 맞을 때만 켜짐
function renderCloseChecks(live) {
    closeDay = live.kpi.date;
    setText("closeDate", `${closeDay} 기준`);
    loadCloseCheck();
}

const CLOSE_CHECK_TEXT = {
    session: "가동 중 세션 없음",
    alerts: "열린 경보 0건",
    reviews: "재검수 대기 0건",
};
const DAILY_COLUMNS = 8;
let lastEndReports = [];
const endReportPager = createListPager(document.getElementById("endReportPager"), END_REPORT_PAGE_SIZE, () =>
    renderEndReports(lastEndReports)
);

const closeButton = document.getElementById("closeButton");
const closeHint = document.getElementById("closeHint");
const closeConfirm = document.getElementById("closeConfirm");
const closeYes = document.getElementById("closeYes");
const closeNo = document.getElementById("closeNo");
const closeMessage = document.getElementById("closeMessage");
const endReports = document.getElementById("endReports");
const dailyTableBody = document.getElementById("dailyTableBody");
const defectBars = document.getElementById("defectBars");

let closeDay = null; // 마감할 날짜 = 실시간 현황의 오늘 (한국 시간)
let closeCheckSeq = 0; // 마감 조건 확인 요청 번호 (늦게 온 응답은 버림)
let closeCheckShown = false; // 마감 조건을 한 번이라도 그렸는지
let canClose = false; // 마지막으로 받은 마감 조건 3개가 모두 맞음
let closing = false; // 마감 요청 중 (그동안 마감 조건 확인은 건너뜀)
let dailyKey; // 그린 일별 통계의 「날짜 · 마지막 마감」 (바뀌면 다시 부름: 처음 · 마감 뒤 · 다른 창의 마감 · 자정)
let dailyLoading = false;
let dailyShown = false;

// GET /api/v1/statistics/close-check/?date= : 조건 3개 · 종료 보고 · 마지막 마감 (BR-25, ③ 재검수 대기만 그날)
async function loadCloseCheck() {
    if (closing) {
        return; // 마감이 끝나면 다시 부름
    }
    const seq = ++closeCheckSeq;
    let data;
    try {
        data = await loadJson(`/api/v1/statistics/close-check/?date=${closeDay}`);
    } catch (error) {
        if (seq === closeCheckSeq && !closeCheckShown) {
            showCloseCheckError();
        }
        return;
    }
    if (seq !== closeCheckSeq) {
        return;
    }
    renderCloseCheck(data);
}

function renderCloseCheck(data) {
    closeCheckShown = true;
    canClose = data.can_close;
    closeChecks.replaceChildren(...data.checks.map(closeCheckItem));
    renderEndReports(data.end_reports);
    renderLastClose(data.last_close);
    updateCloseButton();
    const key = `${data.date} ${data.last_close ? data.last_close.snapshot_id : "-"}`;
    if (key !== dailyKey && !dailyLoading) {
        loadDaily(key);
    }
}

// 처음부터 못 받으면 조건 칸에 안내, [마감]은 꺼짐 (한 번 그린 뒤 실패면 앞 화면을 그대로 둠, 서버가 마감 때 다시 확인)
// 일별 통계는 따로 한 번 부름 (마감 조건을 받으면 그때 다시)
function showCloseCheckError() {
    canClose = false;
    closeChecks.replaceChildren(mutedItem(LOAD_FAILED));
    endReports.replaceChildren();
    endReportPager.slice([]);
    setText("lastClose", "");
    updateCloseButton();
    if (!dailyShown && !dailyLoading) {
        loadDaily(dailyKey);
    }
}

function closeCheckItem(check) {
    const item = document.createElement("li");
    item.dataset.check = check.key;
    item.dataset.state = check.ok ? "ok" : "fail";
    const mark = document.createElement("span");
    mark.className = "check-mark";
    mark.textContent = check.ok ? "✓" : "✗";
    const name = document.createElement("span");
    name.className = "check-text";
    name.textContent = CLOSE_CHECK_TEXT[check.key] || check.key;
    const value = document.createElement("span");
    value.className = "check-value";
    if (check.key === "session") {
        value.textContent = check.count ? "가동 중" : "없음";
    } else {
        value.textContent = `${check.count}건`;
    }
    item.append(mark, name, value);
    return item;
}

// 종료 보고 (G12): 그날 끝난 세션의 종료 시각 · 종료자 · 특이사항 (끝난 순), 한 쪽 3줄 · 줄마다 두 줄 높이 그대로
function renderEndReports(reports) {
    lastEndReports = reports;
    if (!reports.length) {
        endReports.replaceChildren(mutedItem("이날 종료된 세션 없음"));
        endReportPager.slice([]);
        return;
    }
    endReports.replaceChildren(
        ...endReportPager.slice(reports).map((report) => {
            const item = document.createElement("li");
            const head = document.createElement("span");
            head.className = "end-report-head clip";
            head.textContent = `세션 #${report.session_id} · ${formatMinute(report.ended_at)} 종료 · ${report.ended_by_name || "-"}`;
            const note = document.createElement("span");
            note.className = "muted clip";
            note.textContent = report.end_note ? `특이사항: ${report.end_note}` : "특이사항 없음";
            item.append(head, note);
            return item;
        })
    );
    markClipped(endReports);
}

function renderLastClose(last) {
    setText(
        "lastClose",
        last
            ? `마지막 마감 ${formatMinute(last.generated_at)} · ${last.executed_by_name} (스냅샷 #${last.snapshot_id}) · 다시 마감하면 그날 집계를 새로 만듭니다`
            : "아직 마감하지 않았습니다"
    );
    markClipped(document.getElementById("closePanel"));
}

// [마감]: 조건이 모두 맞고, 마감 중이 아니고, 확인 칸이 닫혀 있을 때만 켜짐. 조건이 깨지면 확인 칸을 닫음
// 확인 칸은 닫혀도 자리를 남김 (is-off, 열려도 아래 안내 줄이 안 움직임)
function updateCloseButton() {
    if (!canClose && !closing) {
        closeConfirm.classList.add("is-off");
    }
    closeButton.disabled = closing || !canClose || !closeConfirm.classList.contains("is-off");
    if (closing) {
        closeHint.textContent = "마감 중…";
    } else {
        closeHint.textContent = canClose ? "조건이 모두 맞습니다" : "조건이 모두 맞아야 켜집니다";
    }
}

// [마감] → 같은 칸에서 한 번 더 확인 (alert · confirm 창 없음)
function onCloseClick() {
    if (!canClose || closing) {
        return;
    }
    setText("closeConfirmText", `${closeDay} 마감할까요? 그날 검사 결과를 집계해 일별 통계에 넣습니다.`);
    showMessage(closeMessage, "");
    closeConfirm.classList.remove("is-off");
    updateCloseButton();
    closeYes.focus();
}

function onCloseCancel() {
    closeConfirm.classList.add("is-off");
    updateCloseButton();
    closeButton.focus();
}

// POST /api/v1/statistics/close/ {date}: 201 마감함 · 409 조건 안 맞음 / 같은 날짜 마감 중 / 합계 안 맞음 (서버 detail 그대로)
async function onCloseConfirm() {
    if (closing) {
        return;
    }
    const day = closeDay;
    closing = true;
    closeCheckSeq += 1; // 그 전에 출발한 마감 조건 응답은 버림
    setBusy(closeYes, true, "마감 중…");
    closeNo.disabled = true;
    updateCloseButton();
    let response = null;
    try {
        response = await apiFetch("/api/v1/statistics/close/", {
            method: "POST",
            body: JSON.stringify({ date: day }),
        });
    } catch (error) {
        response = null;
    }
    closing = false;
    setBusy(closeYes, false, "마감 실행");
    closeNo.disabled = false;
    if (response && response.status === 401) {
        return; // apiFetch가 로그인 화면으로 보내는 중
    }
    closeConfirm.classList.add("is-off");
    if (response && response.status === 201) {
        const result = await response.json();
        showMessage(
            closeMessage,
            `${day} 마감했습니다 · 검사 ${result.daily.total_count}건 (스냅샷 #${result.snapshot.id})`,
            "info"
        );
    } else if (!response) {
        showMessage(closeMessage, "연결이 끊겨 마감하지 못했습니다 · 다시 눌러 주세요");
    } else {
        showMessage(closeMessage, await readError(response));
    }
    updateCloseButton();
    loadCloseCheck(); // 조건 · 마지막 마감, 마감했으면 일별 통계도 다시
}

// GET /api/v1/statistics/daily/ (기본 최근 7일): key = 「날짜 · 마지막 마감」, 실패하면 다음 마감 조건 확인 때 다시
async function loadDaily(key) {
    dailyLoading = true;
    let data = null;
    try {
        data = await loadJson("/api/v1/statistics/daily/");
    } catch (error) {
        if (!dailyShown) {
            showDailyError();
        }
    } finally {
        dailyLoading = false;
    }
    if (data) {
        dailyKey = key;
        renderDaily(data);
    }
}

function showDailyError() {
    setText("statsRange", "");
    showTableMessage(dailyTableBody, DAILY_COLUMNS, DAILY_ROWS, LOAD_FAILED);
    defectBars.replaceChildren(mutedText(LOAD_FAILED));
}

// E08: 최근 날짜가 위. AI 판정은 그 기간 가장 많은 날 대비 길이의 누적 가로 막대 (OK · UNKNOWN · NG)
function renderDaily(data) {
    dailyShown = true;
    setText("statsRange", `${data.from} ~ ${data.to} · 마감한 날 ${data.days.length}일`);
    if (data.days.length) {
        const max = Math.max(1, ...data.days.map((day) => day.total_count));
        dailyTableBody.replaceChildren(...data.days.slice().reverse().map((day) => dailyRow(day, max)));
    } else {
        renderTableMessage(dailyTableBody, DAILY_COLUMNS, "이 기간에 마감한 날이 없습니다 (오늘 줄은 마감한 뒤에 생깁니다)");
    }
    fillRows(dailyTableBody, DAILY_COLUMNS, DAILY_ROWS); // 마감한 날이 7일보다 적어도 표는 7줄
    markClipped(dailyTableBody);
    renderDefectBars(data.defects);
}

function dailyRow(day, max) {
    const row = document.createElement("tr");
    row.dataset.date = day.stat_date;
    addCell(row, day.stat_date);
    addCell(row, String(day.total_count));
    const judge = document.createElement("div");
    judge.className = "judge-cell";
    const bar = document.createElement("div");
    bar.className = "day-bar";
    bar.style.width = `${(day.total_count / max) * 100}%`;
    [["seg-ok", day.ok_count], ["seg-unknown", day.unknown_count], ["seg-ng", day.ng_count]].forEach(([name, value]) => {
        const seg = document.createElement("span");
        seg.className = name;
        seg.style.flexGrow = String(value);
        bar.append(seg);
    });
    const track = document.createElement("div");
    track.className = "judge-track";
    track.append(bar);
    const counts = document.createElement("span");
    counts.textContent = `${day.ok_count} / ${day.ng_count} / ${day.unknown_count}`;
    judge.append(track, counts);
    judge.title = `AI OK ${day.ok_count} · NG ${day.ng_count} · UNKNOWN ${day.unknown_count}`;
    addCell(row).append(judge);
    addCell(row, `${day.final_ok_count} / ${day.final_ng_count}`);
    addCell(row, `${rateText(day.defect_rate)} / ${rateText(day.final_defect_rate)}`);
    addCell(row, String(day.failed_job_count));
    addCell(row, String(day.gap_minutes));
    addCell(row, day.avg_ai_ms === null ? "N/A" : String(day.avg_ai_ms));
    return row;
}

// 이물 종류별 검출 수 가로 막대 (class_id 순, 가장 많은 종류 대비 길이)
function renderDefectBars(defects) {
    if (!defects.length) {
        defectBars.replaceChildren(mutedText("이 기간 검출 없음"));
        return;
    }
    const max = Math.max(1, ...defects.map((defect) => defect.detect_count));
    defectBars.replaceChildren(
        ...defects.map((defect) => {
            const line = document.createElement("div");
            line.className = "defect-line";
            line.dataset.classId = String(defect.class_id);
            line.title = `검출 ${defect.detect_count}개 · 사진 ${defect.event_count}장`;
            const name = document.createElement("span");
            name.className = "defect-name";
            name.textContent = `${defect.class_id} ${defect.class_name}`;
            const track = document.createElement("span");
            track.className = "defect-track";
            const fill = document.createElement("span");
            fill.className = "defect-fill";
            fill.style.width = `${(defect.detect_count / max) * 100}%`;
            track.append(fill);
            const value = document.createElement("span");
            value.textContent = String(defect.detect_count);
            line.append(name, value, track);
            return line;
        })
    );
}

// ---------- 공통 도우미 ----------

// 표를 안내 한 줄(없음 · 오류)로 바꾸고 빈 줄을 채워 size줄 (쪽 버튼은 자리만 남김)
function showTableMessage(tbody, columns, size, text, pager = null) {
    renderTableMessage(tbody, columns, text);
    fillRows(tbody, columns, size);
    if (pager) {
        pager.slice([]);
    }
}

function mutedText(text) {
    const paragraph = document.createElement("p");
    paragraph.className = "muted";
    paragraph.textContent = text;
    return paragraph;
}

function mutedItem(text) {
    const item = document.createElement("li");
    item.className = "muted";
    item.textContent = text;
    return item;
}

document.addEventListener("DOMContentLoaded", initDashboardPage);

// 마감 버튼 · 확인 칸 (마감 집계 단계에서 더함, 위 initDashboardPage는 그대로)
document.addEventListener("DOMContentLoaded", () => {
    closeButton.addEventListener("click", onCloseClick);
    closeYes.addEventListener("click", onCloseConfirm);
    closeNo.addEventListener("click", onCloseCancel);
});
