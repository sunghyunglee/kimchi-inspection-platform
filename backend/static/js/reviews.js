// SCR-04 재검수 (/inspection/reviews/)
// 왼쪽: 재검수 대기(E02) · 오늘 처리한 재검수(E08), 가운데: 선택한 결과(E03 · E04), 오른쪽: 재검수 입력(E05~E07)
// 번호 두 가지: 상세는 검사 요청 id(job), 저장과 주소는 검사 결과 id(event)
// 자동 갱신 없음: 들어올 때 · [새로고침] · 저장 뒤에만 다시 부름 (결정 ①). 사용자 값과 API 값은 textContent로만 넣는다

const PAGE_SIZE = 50; // 서버 HistoryPagination과 같음
const QUEUE_COLUMNS = 6;
const TODAY_COLUMNS = 7;
const QUEUE_URL = "/api/v1/inspections/?decision=UNKNOWN&final=UNKNOWN"; // 날짜 없음 = 지난 날짜까지 전부

const pageMessage = document.getElementById("pageMessage");
const refreshButton = document.getElementById("refreshButton");
const queueSummary = document.getElementById("queueSummary");
const queueTableBody = document.getElementById("queueTableBody");
const queuePager = document.getElementById("queuePager");
const todaySummary = document.getElementById("todaySummary");
const todayTableBody = document.getElementById("todayTableBody");
const resultEmpty = document.getElementById("resultEmpty");
const resultRetry = document.getElementById("resultRetry");
const resultBody = document.getElementById("resultBody");
const frameImage = document.getElementById("frameImage");
const frameOverlay = document.getElementById("frameOverlay");
const frameEmpty = document.getElementById("frameEmpty");
const frameCaption = document.getElementById("frameCaption");
const reviewForm = document.getElementById("reviewForm");
const reviewDecisionField = document.getElementById("reviewDecisionField");
const reviewNote = document.getElementById("reviewNote");
const reviewError = document.getElementById("reviewError");
const reviewSave = document.getElementById("reviewSave");
const reviewResult = document.getElementById("reviewResult");

let me = null; // 로그인 사용자 (재검수자 칸에만 씀, 결정 ⑫)
let start = null; // 처음 주소 값 { page, event }
let opened = false; // 처음 목록을 받아 고를 줄을 정했는지 (처음 목록이 실패하면 [다시 시도] · [새로고침] 때 정함)
let page = 1; // 재검수 대기 쪽
let queueCount = 0; // 재검수 대기 전체 건수 (마지막으로 받은 값)
let queueRows = []; // 지금 쪽 줄
let selected = null; // 고른 줄 { eventId, jobId }
let result = null; // 가운데에 그린 상세 응답
let resultSeq = 0; // 상세 요청 번호 (늦게 온 응답은 버림)
let liveAlerts = null; // 마지막으로 받은 열린 경보 (live 실패면 null)
let locked = false; // 불러오기 · 저장 중 (입력 · 줄 고르기 · 쪽 이동 · [새로고침] 잠금)
let frameStatus = "none"; // 사진 상태: none · loading · ok · error

// ---------- 화면 진입 ----------

async function initReviewsPage() {
    me = await loadCurrentUser(); // 작업자 · 관리자 모두 저장 (FR-14)
    if (!me) {
        return;
    }
    setText("reviewerText", `${me.full_name} (${me.username}) · 로그인 사용자로 자동`);
    startClock();
    setInterval(tickWaitCells, 1000); // 대기 칸 글자만 (API 호출 없음)
    refreshButton.addEventListener("click", onRefresh);
    queueTableBody.addEventListener("click", onQueueClick);
    queueTableBody.addEventListener("keydown", onQueueKeydown);
    queuePager.addEventListener("click", onPagerClick);
    todayTableBody.addEventListener("click", onTodayClick);
    todayTableBody.addEventListener("keydown", onTodayKeydown);
    resultRetry.addEventListener("click", onResultRetry);
    frameImage.addEventListener("load", onFrameLoad);
    frameImage.addEventListener("error", onFrameError);
    reviewForm.addEventListener("submit", submitReview);
    reviewForm.addEventListener("change", updateFormState);

    start = readQuery();
    page = start.page;
    await loadAll();
}

// ---------- 주소 (?page&event) ----------

// page · event는 1 이상 정수만, 틀린 값은 버림 (결정 ④)
function readQuery() {
    const params = new URLSearchParams(window.location.search);
    return {
        page: positiveInt(params.get("page")) || 1,
        event: positiveInt(params.get("event")),
    };
}

// history.replaceState: 새로고침하면 같은 쪽 · 같은 결과
function writeQuery() {
    const params = new URLSearchParams({ page: String(page) });
    if (selected) {
        params.set("event", String(selected.eventId));
    }
    history.replaceState(null, "", `${window.location.pathname}?${params}`);
}

function positiveInt(text) {
    return /^[1-9]\d{0,8}$/.test(text || "") ? Number(text) : null;
}

// ---------- 불러오기 ----------

// 대기 목록(지금 쪽) · 오늘 목록 · live를 같이 부름. 하나가 실패해도 나머지는 그림
// keep: [새로고침] (고른 줄 유지), back: 저장 · 새로고침 뒤 (빈 쪽이면 앞 쪽)
async function loadAll({ keep = false, back = false } = {}) {
    await runLocked(async () => {
        const others = Promise.allSettled([loadToday(), loadLive()]);
        if (await loadQueue({ back })) {
            await settleSelection({ keep });
        }
        await others;
    });
}

// 잠근 채로 일을 하고, 끝나면 성공이든 실패든 풂
async function runLocked(work) {
    setLocked(true);
    try {
        await work();
    } finally {
        setLocked(false);
    }
}

// GET 재검수 대기 한 쪽. 네트워크 실패면 null
async function fetchQueue(pageNo) {
    try {
        return await apiFetch(`${QUEUE_URL}&page=${pageNo}`);
    } catch (error) {
        return null;
    }
}

// 지금 쪽을 불러 그림. 쪽 범위 밖(404)이면 저장 · 새로고침 뒤엔 앞 쪽, 그 밖엔 1쪽으로 다시 (결정 ⑦)
async function loadQueue({ back = false } = {}) {
    queueSummary.textContent = "불러오는 중…";
    let response = await fetchQueue(page);
    if (response && response.status === 404 && page > 1) {
        page = back ? page - 1 : 1;
        response = await fetchQueue(page);
        if (response && response.status === 404 && page > 1) {
            page = 1;
            response = await fetchQueue(page);
        }
    }
    if (response && response.status === 401) {
        return false; // apiFetch가 로그인 화면으로 보내는 중
    }
    if (!response || !response.ok) {
        showQueueError();
        return false;
    }
    renderQueue(await response.json());
    setText("lastLoaded", `마지막 조회 ${formatTime(new Date())}`);
    writeQuery();
    return true;
}

// 목록을 받은 뒤 고를 줄 정하기 (처음 목록을 받았을 때는 처음 열기 규칙)
async function settleSelection({ keep = false } = {}) {
    if (!opened) {
        opened = true;
        await selectOnOpen(start.event);
        return;
    }
    if (keep && selected) {
        // [새로고침]: 고른 줄이 남아 있으면 선택 · 입력 그대로 (상세는 다시 부르지 않음, 결정 ⑨)
        const eventId = selected.eventId;
        const onPage = queueRows.find((r) => r.event_id === eventId);
        const { row, failed } = onPage ? { row: onPage } : await findEventPage(eventId);
        if (row || failed) {
            // 찾다가 목록을 못 불러왔으면 있는지 모르므로 선택 · 입력을 지우지 않음 (이미 재검수됐으면 저장 때 409)
            markSelectedRows();
            writeQuery();
            if (failed) {
                showMessage(pageMessage, `목록을 불러오지 못해 위치를 확인하지 못했습니다 · 결과 #${eventId}`);
            }
            return;
        }
        clearSelection();
        showMessage(pageMessage, "이미 재검수된 결과입니다");
        return;
    }
    if (!selected) {
        showResultMessage(emptyResultText());
    }
}

// 처음 열기: ?event= 줄 (다른 쪽까지 찾음), 없으면 첫 줄 (결정 ④). 정할 때까지 가운데는 「불러오는 중…」
async function selectOnOpen(eventId) {
    showResultMessage("불러오는 중…");
    if (eventId === null) {
        if (queueRows.length) {
            await selectRow(queueRows[0]);
        } else {
            showResultMessage(emptyResultText());
        }
        return;
    }
    const onPage = queueRows.find((r) => r.event_id === eventId);
    const { row, failed } = onPage ? { row: onPage } : await findEventPage(eventId);
    if (row) {
        await selectRow(row);
        return;
    }
    showMessage(
        pageMessage,
        failed
            ? `목록을 불러오지 못해 찾지 못했습니다 · 결과 #${eventId}`
            : `대기 목록에 없는 결과입니다 (이미 재검수했을 수 있습니다) · 결과 #${eventId}`
    );
    if (page !== 1) {
        page = 1;
        await loadQueue();
    }
    clearSelection();
}

// 지금 쪽에 없는 결과를 1쪽부터 마지막 쪽까지 차례로 찾음. 찾으면 그 쪽을 그림
// 돌려주는 값: { row } 찾음 · {} 끝까지 봤는데 없음 · { failed: true } 보다가 목록을 못 불러옴 (있는지 모름)
async function findEventPage(eventId) {
    const last = Math.ceil(queueCount / PAGE_SIZE);
    const current = page;
    queueSummary.textContent = `결과 #${eventId} 찾는 중…`;
    for (let pageNo = 1; pageNo <= last; pageNo += 1) {
        if (pageNo === current) {
            continue;
        }
        const response = await fetchQueue(pageNo);
        if (!response || !response.ok) {
            renderQueueSummary();
            return { failed: true }; // 찾다가 못 불러오면 멈춤
        }
        const data = await response.json();
        const row = data.results.find((r) => r.event_id === eventId);
        if (row) {
            page = pageNo;
            renderQueue(data);
            return { row };
        }
    }
    renderQueueSummary();
    return {};
}

// GET /api/v1/reviews/ (날짜 없음 = 한국 시간 오늘, 최근 순, 쪽 없음)
async function loadToday() {
    todaySummary.textContent = "불러오는 중…";
    let response;
    try {
        response = await apiFetch("/api/v1/reviews/");
    } catch (error) {
        response = null;
    }
    if (response && response.status === 401) {
        return;
    }
    if (!response || !response.ok) {
        showTodayError();
        return;
    }
    renderToday(await response.json());
}

// GET /api/v1/inspection/live/ : 탭 숫자(kpi.review_waiting)와 경보 줄(open_alerts)
async function loadLive() {
    let data = null;
    try {
        const response = await apiFetch("/api/v1/inspection/live/");
        data = response.ok ? await response.json() : null;
    } catch (error) {
        data = null;
    }
    liveAlerts = data ? data.open_alerts : null;
    renderTabCount(data ? data.kpi.review_waiting : 0); // 실패면 숨김 (결정 ⑪)
    renderAlertLine();
}

function renderTabCount(count) {
    const element = document.getElementById("reviewWaitingCount");
    element.textContent = String(count);
    element.hidden = !count;
}

// ---------- E02 재검수 대기 ----------

function renderQueue(data) {
    queueCount = data.count;
    queueRows = data.results;
    if (!queueRows.length) {
        renderTableMessage(queueTableBody, QUEUE_COLUMNS, "재검수 대기 없음");
    } else {
        queueTableBody.replaceChildren(...queueRows.map(renderQueueRow));
    }
    renderQueueSummary();
    renderPager();
}

// 촬영 시각 · 카메라 · AI 판정 · 최고 신뢰도 · 판정 근거 · 대기
function renderQueueRow(row) {
    const tr = document.createElement("tr");
    tr.dataset.eventId = row.event_id;
    tr.dataset.jobId = row.id;
    tr.tabIndex = 0; // Enter로도 고름
    tr.classList.toggle("is-selected", Boolean(selected) && selected.eventId === row.event_id);
    addCell(tr, formatKst(row.captured_at));
    addCell(tr, row.device_code);
    addCell(tr).append(decisionBadge(row.decision));
    addCell(tr, row.max_confidence === null ? "-" : row.max_confidence.toFixed(2));
    addCell(tr, reasonsText(row.reasons)).className = "cell-wrap";
    const wait = addCell(tr, waitText(secondsSince(row.captured_at)));
    wait.className = "wait-cell";
    wait.dataset.capturedAt = row.captured_at;
    return tr;
}

function renderQueueSummary() {
    queueSummary.textContent = `${queueCount}건 · AI 판정 UNKNOWN이고 재검수가 없는 결과`;
}

// 대기 = 지금 − 촬영 시각: N초 · N분 N초 · N시간 N분 · N일 N시간
function waitText(seconds) {
    if (seconds < 60) {
        return `${seconds}초`;
    }
    if (seconds < 3600) {
        return `${Math.floor(seconds / 60)}분 ${seconds % 60}초`;
    }
    if (seconds < 86400) {
        return `${Math.floor(seconds / 3600)}시간 ${Math.floor((seconds % 3600) / 60)}분`;
    }
    return `${Math.floor(seconds / 86400)}일 ${Math.floor((seconds % 86400) / 3600)}시간`;
}

function tickWaitCells() {
    const now = new Date();
    queueTableBody.querySelectorAll("td.wait-cell").forEach((cell) => {
        cell.textContent = waitText(secondsSince(cell.dataset.capturedAt, now));
    });
}

// 쪽 버튼: ‹ · 1 · … · 지금 앞뒤 2개 · … · 끝 · › (1쪽뿐이면 숨김, SCR-03과 같은 규칙)
// history.js에서 복사해 고쳐 씀. 다른 점: renderPager는 인자 없이 page · queueCount를 씀, pageNumbers 안 목록 이름 numbers,
// pagerButton에 data-off(원래 꺼진 ‹ · ›), lockPagerButtons는 새 함수. 공통 파일로 모으기는 SCR-05 머지 뒤 refactor에서
function renderPager() {
    const last = Math.max(1, Math.ceil(queueCount / PAGE_SIZE));
    queuePager.hidden = last === 1;
    if (last === 1) {
        return;
    }
    const first = (page - 1) * PAGE_SIZE + 1;
    setText("queuePagerSummary", `${queueCount}건 중 ${first}–${Math.min(page * PAGE_SIZE, queueCount)} · 최신순`);
    const buttons = [pagerButton("‹", page - 1, { label: "이전 쪽", disabled: page === 1 })];
    pageNumbers(page, last).forEach((n) => {
        if (n === null) {
            const gap = document.createElement("span");
            gap.className = "pager-gap";
            gap.textContent = "…";
            buttons.push(gap);
        } else {
            buttons.push(pagerButton(String(n), n, { current: n === page }));
        }
    });
    buttons.push(pagerButton("›", page + 1, { label: "다음 쪽", disabled: page === last }));
    document.getElementById("queuePagerButtons").replaceChildren(...buttons);
    lockPagerButtons();
}

// 쪽 번호 목록: 1 · 끝 · 지금 앞뒤 2개, 사이가 비면 null(…)
function pageNumbers(current, last) {
    const pages = new Set([1, last]);
    for (let n = current - 2; n <= current + 2; n += 1) {
        if (n >= 1 && n <= last) {
            pages.add(n);
        }
    }
    const numbers = [];
    [...pages]
        .sort((a, b) => a - b)
        .forEach((n, index, sorted) => {
            if (index && n - sorted[index - 1] > 1) {
                numbers.push(null);
            }
            numbers.push(n);
        });
    return numbers;
}

function pagerButton(text, pageNo, { label = "", disabled = false, current = false } = {}) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "pager-button";
    button.dataset.page = pageNo;
    button.dataset.off = disabled ? "1" : "";
    button.textContent = text;
    button.disabled = disabled;
    if (label) {
        button.setAttribute("aria-label", label);
    }
    if (current) {
        button.setAttribute("aria-current", "page");
    }
    return button;
}

// 잠금 중에는 쪽 버튼도 꺼 둠 (원래 꺼진 ‹ · ›는 그대로)
function lockPagerButtons() {
    queuePager.querySelectorAll("button[data-page]").forEach((button) => {
        button.disabled = locked || button.dataset.off === "1";
    });
}

function onPagerClick(event) {
    const button = event.target.closest("button[data-page]");
    if (button && !button.disabled && button.getAttribute("aria-current") !== "page") {
        goPage(Number(button.dataset.page));
    }
}

// 쪽 이동: 선택 · 입력 · 문구를 지우고 그 쪽만 부름. 자동 선택은 하지 않음 (처음 열기와 다름)
async function goPage(pageNo) {
    if (locked) {
        return;
    }
    page = pageNo;
    clearSelection();
    showMessage(pageMessage, "");
    showMessage(reviewResult, "");
    const panel = document.getElementById("queuePanel");
    if (panel.getBoundingClientRect().top < 0) {
        panel.scrollIntoView({ block: "start" });
    }
    await runLocked(async () => {
        if (await loadQueue()) {
            showResultMessage(emptyResultText());
        }
    });
}

// 목록 자리 문구 + [다시 시도] (그 목록만 다시, 대기는 지금 쪽)
function showQueueError() {
    renderTableMessage(queueTableBody, QUEUE_COLUMNS, "재검수 대기를 불러오지 못했습니다.");
    queueSummary.textContent = "-";
    queuePager.hidden = true;
    if (!opened) {
        showResultMessage("왼쪽 대기 목록에서 결과를 고르세요"); // 처음 목록이 실패했을 때만 (고른 줄이 있으면 그대로)
    }
    queueTableBody.querySelector("td").append(
        retryButton(async () => {
            await runLocked(async () => {
                if (await loadQueue()) {
                    await settleSelection({ keep: true });
                }
            });
        })
    );
}

// ---------- 줄 선택 · 선택한 결과 (E03 · E04) ----------

function onQueueClick(event) {
    const row = event.target.closest("tr[data-event-id]");
    if (row) {
        chooseRow(row);
    }
}

function onQueueKeydown(event) {
    const row = event.target.closest("tr[data-event-id]");
    if (row && event.key === "Enter") {
        chooseRow(row);
    }
}

// 사람이 줄을 고름: 저장 · 불러오기 중이면 무시, 이미 고른 줄이면 입력을 지우지 않음
function chooseRow(tr) {
    const eventId = Number(tr.dataset.eventId);
    if (locked || (selected && selected.eventId === eventId)) {
        return;
    }
    showMessage(pageMessage, "");
    showMessage(reviewResult, "");
    selectRow({ event_id: eventId, id: Number(tr.dataset.jobId) });
}

// 줄 표시 · 주소 · 입력 지우기 → 상세 부르기
async function selectRow(row) {
    selected = { eventId: row.event_id, jobId: row.id };
    markSelectedRows();
    writeQuery();
    resetReviewForm();
    await openResult(row.id);
}

function markSelectedRows() {
    queueTableBody.querySelectorAll("tr[data-event-id]").forEach((tr) => {
        tr.classList.toggle("is-selected", Boolean(selected) && Number(tr.dataset.eventId) === selected.eventId);
    });
}

// 선택 없앰: 가운데 · 입력 비움, 주소 event 지움 (저장 · 409 · 쪽 이동 · 고른 줄이 사라졌을 때)
function clearSelection() {
    selected = null;
    resultSeq += 1; // 오고 있던 상세 응답은 버림
    markSelectedRows();
    writeQuery();
    resetReviewForm();
    showResultMessage(emptyResultText());
}

function emptyResultText() {
    return queueCount ? "왼쪽 대기 목록에서 결과를 고르세요" : "재검수할 결과가 없습니다";
}

// GET /api/v1/inspections/{요청 id}/ → 사진 · 박스 · 정보 (늦게 온 응답은 버림)
async function openResult(jobId) {
    resultSeq += 1;
    const seq = resultSeq;
    showResultMessage("불러오는 중…");
    let response;
    try {
        response = await apiFetch(`/api/v1/inspections/${jobId}/`);
    } catch (error) {
        response = null;
    }
    if (seq !== resultSeq || (response && response.status === 401)) {
        return;
    }
    if (response && response.status === 404) {
        showResultMessage("찾을 수 없는 결과입니다");
        return;
    }
    if (!response || !response.ok) {
        showResultMessage("결과를 불러오지 못했습니다.", jobId);
        return;
    }
    const data = await response.json();
    if (seq !== resultSeq) {
        return;
    }
    renderResult(data);
}

// 가운데 자리 문구 (빈 상태 · 불러오는 중 · 404 · 오류). retryJobId가 있으면 [다시 시도]. 입력은 잠김
function showResultMessage(text, retryJobId = null) {
    result = null;
    resultBody.hidden = true;
    setText("resultTitle", "선택한 결과");
    setText("resultIds", "");
    resultEmpty.textContent = text;
    resultEmpty.hidden = false;
    resultRetry.hidden = retryJobId === null;
    resultRetry.disabled = false;
    resultRetry.dataset.jobId = retryJobId === null ? "" : String(retryJobId);
    updateFormState();
}

function onResultRetry() {
    resultRetry.disabled = true;
    openResult(Number(resultRetry.dataset.jobId));
}

function renderResult(data) {
    result = data;
    resultEmpty.hidden = true;
    resultRetry.hidden = true;
    resultBody.hidden = false;
    setText("resultTitle", `선택한 결과 · ${formatKst(data.captured_at)}`);
    setText("resultIds", `요청 #${data.id} · 결과 #${data.event_id}`);
    renderFrame(data);
    renderInfo(data);
    renderAlertLine();
    updateFormState();
}

// E03 사진 + 이물 박스 (SCR-03과 같은 방식, 사진 원래 크기 대비 %)
function renderFrame(data) {
    const src = `/media/${encodeURI(data.frame_ref)}`;
    if (frameImage.dataset.src !== src) {
        frameStatus = "loading";
        frameImage.dataset.src = src;
        frameImage.src = src; // load → onFrameLoad(), error → onFrameError()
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

function updateFrameView() {
    frameOverlay.replaceChildren();
    if (!result) {
        return; // 가운데가 문구일 때 늦게 온 load · error
    }
    if (frameStatus === "error") {
        frameImage.hidden = true;
        frameEmpty.textContent = `사진을 열 수 없습니다 · ${result.frame_ref}`;
        frameEmpty.hidden = false;
        frameCaption.textContent = "";
        return;
    }
    const loaded = frameStatus === "ok";
    frameImage.hidden = !loaded;
    frameEmpty.hidden = loaded;
    frameEmpty.textContent = loaded ? "" : "사진 불러오는 중…";
    const captured = kstParts(new Date(result.captured_at));
    frameCaption.textContent = `원본 사진 · ${result.device_code} · ${captured.date} ${captured.time}`;
    if (loaded) {
        drawDetectionBoxes(frameOverlay, frameImage, result.detections, result.decision);
    }
}

// E04 AI 판정 정보 (이름은 한국어만, 숫자 기준 0.3 · 0.5는 안 박음)
function renderInfo(data) {
    document.getElementById("infoDecision").replaceChildren(decisionBadge(data.decision));
    setText("infoLabel", data.predicted_label || "-");
    setText("infoConfidence", data.max_confidence === null ? "-" : data.max_confidence.toFixed(2));
    setText("infoReasons", reasonsText(data.reasons));
    setText("infoRule", `${data.rule_version || "-"} · ${data.model_version || "-"}`);
    const objects = document.getElementById("infoObjects");
    if (!data.detections.length) {
        const item = document.createElement("li");
        item.className = "muted";
        item.textContent = "검출된 이물 없음";
        objects.replaceChildren(item);
        return;
    }
    objects.replaceChildren(
        ...data.detections.map((d) => {
            const item = document.createElement("li");
            const box = d.bbox.map((value) => Math.round(value)).join(", ");
            item.textContent = `${d.class_id} ${d.class_name} · ${d.box_confidence.toFixed(2)} · [${box}]`;
            return item;
        })
    );
}

// 경보 줄: 마지막 live의 열린 경보 중 이 결과의 판정불가 경보 (live 실패면 「-」)
function renderAlertLine() {
    if (!result) {
        return;
    }
    const line = document.getElementById("infoAlert");
    if (liveAlerts === null) {
        line.textContent = "-";
        return;
    }
    const openAlert = liveAlerts.find((a) => a.alert_type === "UNKNOWN" && a.inference_event === result.event_id);
    if (!openAlert) {
        line.textContent = "열린 경보 없음";
        return;
    }
    const badge = document.createElement("span");
    badge.className = "alert-badge";
    badge.dataset.alertType = "UNKNOWN";
    badge.textContent = "UNKNOWN";
    line.replaceChildren(badge, ` 열림 ${formatKst(openAlert.created_at)}`);
}

// ---------- E05~E07 재검수 입력 · 저장 ----------

function selectedDecision() {
    const checked = reviewForm.querySelector('input[name="review_decision"]:checked');
    return checked ? checked.value : "";
}

// 입력 켜고 끄기: 결과를 그렸고 잠금이 아닐 때만, [저장]은 OK · NG까지 골랐을 때만
function updateFormState() {
    const enabled = !locked && Boolean(result);
    reviewDecisionField.disabled = !enabled;
    reviewNote.disabled = !enabled;
    reviewSave.disabled = !enabled || !selectedDecision();
}

// 입력값 · 칸 오류 · 저장 오류 지우기 (저장 성공 문구는 따로)
function resetReviewForm() {
    reviewForm.reset();
    reviewForm.querySelectorAll("[data-error-for]").forEach((element) => {
        element.textContent = "";
    });
    reviewError.textContent = "";
    updateFormState();
}

// 저장 · 불러오기 중 잠금
function setLocked(value) {
    locked = value;
    refreshButton.disabled = value;
    lockPagerButtons();
    updateFormState();
}

// POST /api/v1/reviews/ {inference_event: 결과 id, review_decision, note}
async function submitReview(event) {
    event.preventDefault();
    const decision = selectedDecision();
    if (locked || !result || !decision) {
        return;
    }
    const target = result;
    reviewForm.querySelectorAll("[data-error-for]").forEach((element) => {
        element.textContent = "";
    });
    reviewError.textContent = "";
    showMessage(reviewResult, "");
    showMessage(pageMessage, ""); // 이전 안내(찾기 실패 등)는 저장하면 지움
    setLocked(true);
    reviewSave.textContent = "저장 중…";
    let response;
    try {
        response = await apiFetch("/api/v1/reviews/", {
            method: "POST",
            body: JSON.stringify({
                inference_event: target.event_id,
                review_decision: decision,
                note: reviewNote.value.trim(),
            }),
        });
    } catch (error) {
        response = null;
    }
    reviewSave.textContent = "저장";
    setLocked(false);
    if (response && response.status === 401) {
        return; // apiFetch가 로그인 화면으로 보내는 중
    }
    if (response && response.status === 201) {
        // 다음 결과는 사람이 다시 고름 (다른 배추에 잘못 넣지 않게, 결정 ⑦)
        clearSelection();
        showMessage(reviewResult, `재검수를 저장했습니다 · 촬영 ${formatKst(target.captured_at)} → ${decision}`, "info");
        await loadAll({ back: true }); // 그 줄 빠지고 탭 숫자 줄고, 오늘 목록 · 경보 해소 반영
        return;
    }
    if (response && response.status === 409) {
        // 다른 사람이 먼저 재검수함: 그 줄이 사라지므로 선택 없앰 (문구는 남김)
        const text = await readError(response);
        clearSelection();
        reviewError.textContent = text;
        await loadAll({ back: true });
        return;
    }
    if (response && response.status === 400) {
        await showReviewErrors(response);
        return;
    }
    reviewError.textContent = "저장하지 못했습니다. 다시 시도해 주세요.";
}

// 400: 칸 오류(review_decision · note)는 칸 아래, inference_event · detail은 #reviewError
async function showReviewErrors(response) {
    let data = {};
    try {
        data = await response.json();
    } catch (error) {
        reviewError.textContent = `저장하지 못했습니다. (오류 ${response.status})`;
        return;
    }
    const others = [];
    Object.entries(data).forEach(([field, messages]) => {
        const text = [].concat(messages).join(" ");
        const element = reviewForm.querySelector(`[data-error-for="${field}"]`);
        if (element) {
            element.textContent = text;
        } else {
            others.push(text);
        }
    });
    reviewError.textContent = others.join(" ");
}

// ---------- [새로고침] (결정 ⑨) ----------

async function onRefresh() {
    if (locked) {
        return;
    }
    showMessage(pageMessage, ""); // 이전 안내는 지우고, 새로 불러온 결과로 다시 띄움
    await loadAll({ keep: true, back: true });
}

// ---------- E08 오늘 처리한 재검수 ----------

// 촬영 · AI 판정 · 재검수 · 비고 · 재검수자 · 시각 · 최종 (정정이 있으면 「정정」, 다시 정정해 재검수와 같아져도)
function renderToday(rows) {
    todaySummary.textContent = `${rows.length}건`;
    if (!rows.length) {
        renderTableMessage(todayTableBody, TODAY_COLUMNS, "오늘 처리한 재검수 없음");
        return;
    }
    todayTableBody.replaceChildren(
        ...rows.map((row) => {
            const tr = document.createElement("tr");
            tr.dataset.jobId = row.job_id;
            tr.tabIndex = 0;
            tr.title = "검사 이력에서 보기";
            addCell(tr, formatKst(row.captured_at));
            addCell(tr).append(decisionBadge("UNKNOWN")); // 재검수는 판정불가 결과에만 있음
            addCell(tr).append(decisionBadge(row.review_decision));
            addCell(tr, row.note || "-").className = "cell-wrap";
            addCell(tr, row.reviewer_name);
            addCell(tr, formatKst(row.reviewed_at));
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
}

function showTodayError() {
    renderTableMessage(todayTableBody, TODAY_COLUMNS, "오늘 재검수를 불러오지 못했습니다.");
    todaySummary.textContent = "-";
    todayTableBody.querySelector("td").append(retryButton(loadToday));
}

// 줄 → 검사 이력 상세 (상세와 정정은 검사 이력에서)
function onTodayClick(event) {
    const row = event.target.closest("tr[data-job-id]");
    if (row) {
        window.location.href = `/inspection/history/?id=${row.dataset.jobId}`;
    }
}

function onTodayKeydown(event) {
    if (event.key === "Enter") {
        onTodayClick(event);
    }
}

// ---------- 공통 도우미 ----------

function addCell(row, text = "") {
    const cell = document.createElement("td");
    cell.textContent = text;
    row.append(cell);
    return cell;
}

function renderTableMessage(tbody, columns, text) {
    const row = document.createElement("tr");
    const cell = addCell(row, text);
    cell.colSpan = columns;
    cell.className = "table-empty";
    tbody.replaceChildren(row);
}

// 목록 자리 [다시 시도] (누르면 꺼지고, 다시 그릴 때 사라짐)
function retryButton(onClick) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn-ghost btn-small table-retry";
    button.textContent = "다시 시도";
    button.addEventListener("click", () => {
        button.disabled = true;
        onClick();
    });
    return button;
}

function setText(id, text) {
    document.getElementById(id).textContent = text;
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

document.addEventListener("DOMContentLoaded", initReviewsPage);
