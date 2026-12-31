// SCR-03 검사 이력 · 판정 정정 · 검사 실패 상세 (/inspection/history/), 작업자·관리자
// 함수색인 SCR-03: loadHistory · openDetail · submitCorrection
// 나머지는 화면을 그리는 도우미. 사용자 값과 API 값은 textContent로만 넣는다
// 자동 갱신 없음: [조회] · 쪽 이동 · 정정 저장 뒤에만 다시 불러온다 (시계만 1초)
// 판정 배지 · 판정 근거 글자 · 이물 박스는 judgment.js (SCR-02와 같은 모양)
const PAGE_SIZE = 20; // 한 쪽 줄 수: page_size로 서버에 보냄 (서버 기본 50, 화면은 오른쪽 상세 칸 높이에 맞춰 20)
const DETAIL_PAGE_SIZE = 5; // 결과 상세의 이물 목록 · 정정 이력 한 쪽 줄 수
const LIST_COLUMNS = 7;
const DECISION_VALUES = ["OK", "NG", "UNKNOWN", "FAILED"]; // AI 판정 필터 (FAILED = 검사 실패 줄)
const FINAL_VALUES = ["OK", "NG"];
const SOURCE_TEXT = { CORRECTION: "정정", REVIEW: "재검수", AI: "AI" };

const pageMessage = document.getElementById("pageMessage");
const filterForm = document.getElementById("filterForm");
const fromDate = document.getElementById("fromDate");
const toDate = document.getElementById("toDate");
const decisionFilter = document.getElementById("decisionFilter");
const finalFilter = document.getElementById("finalFilter");
const searchButton = document.getElementById("searchButton");
const filterError = document.getElementById("filterError");
const listSummary = document.getElementById("listSummary");
const historyTableBody = document.getElementById("historyTableBody");
const pager = document.getElementById("pager");
const detailEmpty = document.getElementById("detailEmpty");
const detailRetry = document.getElementById("detailRetry");
const resultDetail = document.getElementById("resultDetail");
const failureDetail = document.getElementById("failureDetail");
const frameImage = document.getElementById("frameImage");
const frameOverlay = document.getElementById("frameOverlay");
const frameEmpty = document.getElementById("frameEmpty");
const frameCaption = document.getElementById("frameCaption");
const correctionButton = document.getElementById("correctionButton");
const correctionDialog = document.getElementById("correctionDialog");
const correctionForm = document.getElementById("correctionForm");
const correctionReason = document.getElementById("correctionReason");
const correctionError = document.getElementById("correctionError");
const correctionCancel = document.getElementById("correctionCancel");
const correctionSave = document.getElementById("correctionSave");

let me = null; // 로그인 사용자 (정정 버튼 · 정정자 표시, 결정 ⑫)
let query = null; // 마지막으로 조회한 조건 { from, to, decision, final } (쪽 이동은 칸 값이 아니라 이 값)
let page = 1;
let selectedJobId = null; // 상세에 보이는(또는 불러오는) 검사 요청 id
let detailSeq = 0; // 상세 요청 번호 (늦게 온 응답은 버림, 결정 ⑪)
let detail = null; // 상세에 보이는 상세 응답
let listLoading = false; // 목록 불러오는 중 ([조회] 잠금)
let listAgain = null; // 불러오는 중에 다시 부르면 끝난 뒤 한 번 더 ({ selectFirst })
let saving = false; // 정정 저장 요청 중 (취소 · Esc 막음)
let frameStatus = "none"; // 판정 사진 상태: none · loading · ok · error
// 결과 상세의 이물 목록 · 정정 이력 쪽 나누기 (ui.js). 다른 검사를 고르면 1쪽부터
const objectsPager = createListPager(
    document.getElementById("objectsPager"),
    DETAIL_PAGE_SIZE,
    () => detail && renderObjects(detail)
);
const correctionPager = createListPager(
    document.getElementById("correctionPager"),
    DETAIL_PAGE_SIZE,
    () => detail && renderCorrections(detail)
);
let pagedJobId = null; // 이물 · 정정 쪽 번호가 가리키는 검사 요청 id

// ---------- 화면 진입 ----------

async function initHistoryPage() {
    // 불러오기 전에도 표 자리를 다 잡아 둠 (목록 20줄 · 이물 5줄 · 정정 5줄)
    fillRows(historyTableBody, LIST_COLUMNS, PAGE_SIZE);
    fillRows(document.getElementById("objectsTableBody"), 4, DETAIL_PAGE_SIZE);
    fillRows(document.getElementById("correctionTableBody"), 5, DETAIL_PAGE_SIZE);
    me = await loadCurrentUser(); // 작업자 · 관리자 모두 (정정 버튼만 관리자)
    if (!me) {
        return;
    }
    startClock();
    filterForm.addEventListener("submit", onFilterSubmit);
    historyTableBody.addEventListener("click", onHistoryTableClick);
    historyTableBody.addEventListener("keydown", onHistoryTableKeydown);
    pager.addEventListener("click", onPagerClick);
    detailRetry.addEventListener("click", onDetailRetry);
    frameImage.addEventListener("load", onFrameLoad);
    frameImage.addEventListener("error", onFrameError);
    correctionButton.addEventListener("click", openCorrectionDialog);
    correctionForm.addEventListener("submit", submitCorrection);
    correctionForm.addEventListener("input", updateSaveState);
    correctionForm.addEventListener("change", updateSaveState);
    correctionCancel.addEventListener("click", closeCorrectionDialog);
    correctionDialog.addEventListener("cancel", onDialogCancel);

    const start = readQuery();
    query = start.filters;
    page = start.page;
    fillFilterForm(query);
    if (start.id !== null) {
        openDetail(start.id); // 이 쪽에 없는 줄이어도 엶 (다른 날짜도)
    }
    await loadHistory({ selectFirst: start.id === null });
}

// ---------- 주소 (?from&to&decision&final&page&id) ----------

// 틀린 값(날짜 모양 아님, 선택지에 없는 값, 1 이상 정수 아님)은 그 값만 버리고 기본값 (결정 ⑥)
function readQuery() {
    const params = new URLSearchParams(window.location.search);
    const today = kstParts(new Date()).date;
    const decision = params.get("decision");
    const final = params.get("final");
    return {
        filters: {
            from: validDate(params.get("from")) || today,
            to: validDate(params.get("to")) || today,
            decision: DECISION_VALUES.includes(decision) ? decision : "",
            final: FINAL_VALUES.includes(final) ? final : "",
        },
        page: positiveInt(params.get("page")) || 1,
        id: positiveInt(params.get("id")),
    };
}

// history.replaceState: 새로고침하면 같은 조건 · 쪽 · 상세 (기간과 쪽은 기본값과 같아도 남김)
function writeQuery() {
    const params = new URLSearchParams({ from: query.from, to: query.to });
    if (query.decision) {
        params.set("decision", query.decision);
    }
    if (query.final) {
        params.set("final", query.final);
    }
    params.set("page", String(page));
    if (selectedJobId !== null) {
        params.set("id", String(selectedJobId));
    }
    history.replaceState(null, "", `${window.location.pathname}?${params}`);
}

// API 주소 쿼리 (빈 값은 뺌)
function buildQuery(filters, pageNo) {
    const params = new URLSearchParams();
    ["from", "to", "decision", "final"].forEach((name) => {
        if (filters[name]) {
            params.set(name, filters[name]);
        }
    });
    params.set("page", String(pageNo));
    params.set("page_size", String(PAGE_SIZE));
    return params.toString();
}

function validDate(text) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(text || "")) {
        return null;
    }
    const date = new Date(`${text}T00:00:00Z`);
    return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === text ? text : null;
}

function positiveInt(text) {
    return /^[1-9]\d{0,8}$/.test(text || "") ? Number(text) : null;
}

function fillFilterForm(filters) {
    fromDate.value = filters.from;
    toDate.value = filters.to;
    decisionFilter.value = filters.decision;
    finalFilter.value = filters.final;
}

// ---------- 조회 · 목록 ----------

// [조회] (Enter 포함): 화면에서 날짜를 먼저 보고, 통과하면 1쪽부터
function onFilterSubmit(event) {
    event.preventDefault();
    if (listLoading) {
        return;
    }
    filterError.textContent = "";
    if (!fromDate.value || !toDate.value) {
        filterError.textContent = "시작일과 종료일을 모두 고르세요.";
        return;
    }
    if (fromDate.value > toDate.value) {
        filterError.textContent = "시작일이 종료일보다 늦습니다."; // 서버 문구와 같음
        return;
    }
    query = {
        from: fromDate.value,
        to: toDate.value,
        decision: decisionFilter.value,
        final: finalFilter.value,
    };
    page = 1;
    selectedJobId = null;
    detailSeq += 1; // 고르던 상세 응답은 버림 (조회 뒤 첫 줄을 새로 엶)
    showMessage(pageMessage, "");
    writeQuery();
    loadHistory({ selectFirst: true });
}

// GET /api/v1/inspections/ (+ 실패 건수가 필요하면 같은 기간 decision=FAILED 1쪽을 함께, count만 씀)
async function loadHistory({ selectFirst = false } = {}) {
    if (listLoading) {
        listAgain = { selectFirst: selectFirst || Boolean(listAgain && listAgain.selectFirst) };
        return;
    }
    listLoading = true;
    setBusy(searchButton, true, "조회 중…");
    listSummary.textContent = "불러오는 중…";
    let firstPageAgain = false;
    try {
        firstPageAgain = await fetchAndRenderHistory(selectFirst);
    } finally {
        listLoading = false;
        setBusy(searchButton, false, "조회");
    }
    if (firstPageAgain) {
        page = 1; // 쪽 범위 밖(404): 1쪽으로 한 번만 다시
        await loadHistory({ selectFirst });
    } else if (listAgain) {
        const again = listAgain;
        listAgain = null;
        await loadHistory(again);
    }
}

// 목록을 받아 그림. 쪽 범위 밖(404)이면 true (1쪽으로 다시)
async function fetchAndRenderHistory(selectFirst) {
    const countFailed = !query.decision && !query.final; // 결정 ④
    let response;
    let failedResponse;
    try {
        [response, failedResponse] = await Promise.all([
            apiFetch(`/api/v1/inspections/?${buildQuery(query, page)}`),
            countFailed
                ? apiFetch(`/api/v1/inspections/?${buildQuery({ ...query, decision: "FAILED" }, 1)}`)
                : null,
        ]);
    } catch (error) {
        showListError(); // 네트워크 실패
        return false;
    }
    if (response.status === 401) {
        return false; // apiFetch가 로그인 화면으로 보내는 중
    }
    if (response.status === 404 && page !== 1) {
        return true;
    }
    if (response.status === 400) {
        showListMessage(await readError(response)); // 주소를 손으로 고친 경우 등: 서버 문구
        return false;
    }
    if (!response.ok) {
        showListError();
        return false;
    }
    const data = await response.json();
    renderHistory(data.results);
    renderSummary(data.count, await failedCount(data.count, failedResponse));
    renderPager(data.count, page);
    setText("lastLoaded", `마지막 조회 ${formatTime(new Date())}`);
    writeQuery();
    if (selectFirst) {
        if (data.results.length) {
            openDetail(data.results[0].id);
        } else {
            showDetailMessage("왼쪽 목록에서 검사를 고르세요.");
        }
    }
    return false;
}

// 실패 건수 M (결정 ④): 검사 실패만 고르면 전부, 판정 필터가 있으면 0, 둘 다 전체면 FAILED 조회 count
// FAILED 조회만 실패하면 null (머리에는 전체 건수만)
async function failedCount(count, failedResponse) {
    if (query.decision === "FAILED") {
        return count;
    }
    if (!failedResponse) {
        return 0;
    }
    if (!failedResponse.ok) {
        return null;
    }
    return (await failedResponse.json()).count;
}

// 목록 줄: 촬영 시각 · 카메라 · AI 판정 · 최종 판정(+ 출처) · 최고 신뢰도 · 검출 · 모델
// 마지막 쪽 · 0건도 빈 줄을 채워 언제나 PAGE_SIZE줄 (ui.js fillRows)
function renderHistory(rows) {
    if (!rows.length) {
        renderTableMessage(historyTableBody, LIST_COLUMNS, "조건에 맞는 검사가 없습니다.");
    } else {
        historyTableBody.replaceChildren(...rows.map(renderRow));
    }
    fillRows(historyTableBody, LIST_COLUMNS, PAGE_SIZE);
    markClipped(historyTableBody);
}

function renderRow(row) {
    const tr = document.createElement("tr");
    tr.dataset.jobId = row.id;
    tr.tabIndex = 0; // Enter로도 고름
    tr.classList.toggle("is-selected", row.id === selectedJobId);
    addCell(tr, formatKst(row.captured_at || row.scheduled_at)); // 검사 실패 줄은 회차시각
    addCell(tr, row.device_code);
    if (row.status === "FAILED") {
        tr.classList.add("is-failed");
        tr.title = row.error_message;
        addCell(tr).append(decisionBadge("FAILED"));
        addCell(tr, "검사 실패").className = "muted";
        addCell(tr, "-");
        addCell(tr, "-");
        addCell(tr, "-");
        return tr;
    }
    addCell(tr).append(decisionBadge(row.decision));
    addCell(tr).append(decisionBadge(row.final_decision), sourceTag(row.final_source));
    addCell(tr, row.max_confidence === null ? "-" : row.max_confidence.toFixed(2));
    addCell(tr, String(row.detect_count));
    addCell(tr, row.model_version || "-");
    return tr;
}

function renderSummary(count, failed) {
    if (failed === null) {
        listSummary.textContent = `전체 ${count}건 · 최신순`;
        return;
    }
    const text = `결과 ${count - failed}건 · 검사 실패 ${failed}건`;
    listSummary.textContent = count ? `${text} · 최신순` : text;
}

// 쪽 버튼: ‹ · 1 · … · 지금 앞뒤 2개 · … · 끝 · › (1쪽뿐이면 안 보이게, 자리는 그대로, 결정 ⑤)
function renderPager(count, current) {
    const last = Math.max(1, Math.ceil(count / PAGE_SIZE));
    setPagerIdle(pager, last === 1);
    if (last === 1) {
        return;
    }
    const first = (current - 1) * PAGE_SIZE + 1;
    setText("pagerSummary", `${count}건 중 ${first}–${Math.min(current * PAGE_SIZE, count)} · 최신순`);
    const buttons = [pagerButton("‹", current - 1, { label: "이전 쪽", disabled: current === 1 })];
    pageNumbers(current, last).forEach((n) => {
        if (n === null) {
            const gap = document.createElement("span");
            gap.className = "pager-gap";
            gap.textContent = "…";
            buttons.push(gap);
        } else {
            buttons.push(pagerButton(String(n), n, { current: n === current }));
        }
    });
    buttons.push(pagerButton("›", current + 1, { label: "다음 쪽", disabled: current === last }));
    document.getElementById("pagerButtons").replaceChildren(...buttons);
}

// 쪽 번호 목록: 1 · 끝 · 지금 앞뒤 2개, 사이가 비면 null(…)
function pageNumbers(current, last) {
    const pages = new Set([1, last]);
    for (let n = current - 2; n <= current + 2; n += 1) {
        if (n >= 1 && n <= last) {
            pages.add(n);
        }
    }
    const result = [];
    [...pages]
        .sort((a, b) => a - b)
        .forEach((n, index, sorted) => {
            if (index && n - sorted[index - 1] > 1) {
                result.push(null);
            }
            result.push(n);
        });
    return result;
}

function pagerButton(text, pageNo, { label = "", disabled = false, current = false } = {}) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "pager-button";
    button.dataset.page = pageNo;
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

function onPagerClick(event) {
    const button = event.target.closest("button[data-page]");
    if (button && !button.disabled && button.getAttribute("aria-current") !== "page") {
        goPage(Number(button.dataset.page));
    }
}

// 쪽 이동: 마지막으로 조회한 조건 그대로 page만 바꿈 → 첫 줄 자동 선택, 목록 맨 위로
async function goPage(pageNo) {
    page = pageNo;
    selectedJobId = null;
    detailSeq += 1;
    showMessage(pageMessage, "");
    writeQuery();
    const panel = document.getElementById("historyPanel");
    if (panel.getBoundingClientRect().top < 0) {
        panel.scrollIntoView({ block: "start" });
    }
    await loadHistory({ selectFirst: true });
}

function showListMessage(text) {
    renderTableMessage(historyTableBody, LIST_COLUMNS, text);
    fillRows(historyTableBody, LIST_COLUMNS, PAGE_SIZE);
    listSummary.textContent = "-";
    setPagerIdle(pager, true);
}

// 네트워크 · 500: 목록 자리에 문구 + [다시 시도] (이전 상세는 그대로)
function showListError() {
    showListMessage("검사 이력을 불러오지 못했습니다.");
    const retry = document.createElement("button");
    retry.type = "button";
    retry.className = "btn-ghost btn-small table-retry";
    retry.textContent = "다시 시도";
    retry.addEventListener("click", () => {
        retry.disabled = true;
        loadHistory({ selectFirst: selectedJobId === null });
    });
    historyTableBody.querySelector("td").append(retry);
}

// ---------- 줄 선택 · 상세 ----------

function onHistoryTableClick(event) {
    const row = event.target.closest("tr[data-job-id]");
    if (row) {
        selectRow(Number(row.dataset.jobId));
    }
}

function onHistoryTableKeydown(event) {
    const row = event.target.closest("tr[data-job-id]");
    if (row && event.key === "Enter") {
        selectRow(Number(row.dataset.jobId));
    }
}

// 줄을 직접 고름: 이전 안내 문구(예: 「판정을 정정했습니다.」)는 지우고 상세
function selectRow(jobId) {
    showMessage(pageMessage, "");
    openDetail(jobId);
}

function markSelectedRow() {
    historyTableBody.querySelectorAll("tr[data-job-id]").forEach((row) => {
        row.classList.toggle("is-selected", Number(row.dataset.jobId) === selectedJobId);
    });
}

// GET /api/v1/inspections/{id}/ (id = 검사 요청 id) → 결과 상세 또는 검사 실패 상세
async function openDetail(jobId) {
    selectedJobId = jobId;
    markSelectedRow();
    writeQuery();
    detailSeq += 1;
    const seq = detailSeq;
    let response;
    try {
        response = await apiFetch(`/api/v1/inspections/${jobId}/`);
    } catch (error) {
        response = null;
    }
    if (seq !== detailSeq) {
        return; // 그 사이 다른 줄을 골랐음: 늦게 온 응답은 버림
    }
    if (response && response.status === 401) {
        return;
    }
    if (response && response.status === 404) {
        selectedJobId = null;
        markSelectedRow();
        writeQuery(); // 주소 id 지움
        showDetailMessage("찾을 수 없는 검사입니다.");
        return;
    }
    if (!response || !response.ok) {
        showDetailMessage("상세를 불러오지 못했습니다.", jobId);
        return;
    }
    const data = await response.json();
    if (seq !== detailSeq) {
        return;
    }
    detail = data;
    if (detail.status === "FAILED") {
        renderFailureDetail(detail);
    } else {
        renderResultDetail(detail);
    }
}

// 상세 자리 문구 (빈 상태 · 404 · 오류). retryJobId가 있으면 [다시 시도]
function showDetailMessage(text, retryJobId = null) {
    detail = null;
    resultDetail.classList.add("is-off");
    failureDetail.classList.add("is-off");
    setText("detailTitle", "상세");
    setText("detailIds", "");
    detailEmpty.textContent = text;
    detailEmpty.hidden = false;
    detailRetry.hidden = retryJobId === null;
    detailRetry.disabled = false;
    detailRetry.dataset.jobId = retryJobId === null ? "" : String(retryJobId);
}

function onDetailRetry() {
    detailRetry.disabled = true;
    openDetail(Number(detailRetry.dataset.jobId));
}

// 안내 · 결과 상세 · 실패 상세는 같은 자리에 겹쳐 두고 하나만 보임 (is-off: 자리는 남김)
// → 자리 높이가 언제나 가장 큰 칸(결과 상세)이라 어떤 줄을 골라도 상세 칸 크기가 같음
function showDetailArea(area) {
    detailEmpty.hidden = true;
    detailRetry.hidden = true;
    resultDetail.classList.toggle("is-off", area !== resultDetail);
    failureDetail.classList.toggle("is-off", area !== failureDetail);
}

// SCR-03-1 결과 상세 (E05~E10)
function renderResultDetail(data) {
    showDetailArea(resultDetail);
    setText("detailTitle", `결과 상세 · ${formatKst(data.captured_at)}`);
    setText("detailIds", `요청 #${data.id} · 결과 #${data.event_id}`);
    renderFrame(data);
    renderFlow(data);
    if (pagedJobId !== data.id) {
        objectsPager.page = 1;
        correctionPager.page = 1;
        pagedJobId = data.id;
    }
    renderObjects(data);
    renderReview(data);
    renderCorrections(data);
    renderCorrectionButton(data);
    renderWorkerTodo(data);
    markClipped(resultDetail);
    if (correctionDialog.open) {
        fillCorrectionBefore(data); // 정정 400 뒤 다시 부른 상세: 정정 전 판정을 새 값으로
    }
}

// E05 사진: /media/{frame_ref} (DEBUG만), 박스는 사진이 다 불러와진 뒤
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
    if (!detail || detail.status === "FAILED") {
        return; // 결과 상세가 아닐 때 늦게 온 load · error
    }
    if (frameStatus === "error") {
        frameImage.hidden = true;
        frameEmpty.textContent = `사진을 열 수 없습니다 · ${detail.frame_ref}`;
        frameEmpty.hidden = false;
        frameCaption.textContent = "";
        return;
    }
    const loaded = frameStatus === "ok";
    frameImage.hidden = !loaded;
    frameEmpty.hidden = loaded;
    frameEmpty.textContent = loaded ? "" : "사진 불러오는 중…";
    frameCaption.textContent = `원본 프레임 · ${detail.frame_ref}`;
    if (loaded) {
        drawDetectionBoxes(frameOverlay, frameImage, detail.detections, detail.decision);
    }
}

// E06 판정 흐름 4칸 + 정보 줄
function renderFlow(data) {
    const last = lastCorrection(data);
    setFlowStep("ai", decisionBadge(data.decision));
    setFlowStep(
        "review",
        data.review
            ? decisionBadge(data.review.review_decision)
            : mutedText(data.decision === "UNKNOWN" ? "대기" : "없음")
    );
    setFlowStep("correction", last ? decisionBadge(last.after_decision) : mutedText("없음"));
    setFlowStep("final", decisionBadge(data.final_decision), sourceTag(data.final_source));
    setText("infoReasons", reasonsText(data.reasons));
    setText(
        "infoLabel",
        data.max_confidence === null
            ? data.predicted_label
            : `${data.predicted_label} · ${data.max_confidence.toFixed(2)}`
    );
    setText("infoRule", `${data.rule_version} · ${data.model_version || "-"}`);
    setText("infoDevice", data.device_code);
    setText("infoTimes", `촬영 ${formatKst(data.captured_at)} · 저장 ${formatKst(data.recorded_at)}`);
}

function setFlowStep(step, ...nodes) {
    document.querySelector(`#decisionFlow li[data-step="${step}"] .flow-value`).replaceChildren(...nodes);
}

// E07 이물 목록: 번호 = class_id, 좌표는 정수로 반올림
function renderObjects(data) {
    const body = document.getElementById("objectsTableBody");
    const shown = objectsPager.slice(data.detections);
    if (!shown.length) {
        renderTableMessage(body, 4, "검출된 이물 없음");
    } else {
        body.replaceChildren(
            ...shown.map((d) => {
                const tr = document.createElement("tr");
                addCell(tr, String(d.class_id));
                addCell(tr, d.class_name);
                addCell(tr, d.box_confidence.toFixed(2));
                addCell(tr, `[${d.bbox.map((value) => Math.round(value)).join(", ")}]`);
                return tr;
            })
        );
    }
    fillRows(body, 4, DETAIL_PAGE_SIZE); // 0 ~ 5개 어느 쪽이든 5줄 → 아래 재검수 결과 · 정정 이력이 안 움직임
    markClipped(body);
}

// E08 재검수 결과: 정보 3줄과 안내 한 줄을 같은 자리에 겹쳐 둠 (재검수가 있든 없든 칸 높이 같음)
function renderReview(data) {
    const info = document.getElementById("reviewInfo");
    const empty = document.getElementById("reviewEmpty");
    info.classList.toggle("is-off", !data.review);
    empty.classList.toggle("is-off", Boolean(data.review));
    if (!data.review) {
        if (data.decision === "UNKNOWN") {
            // 재검수 화면(SCR-04)에서 이 결과 줄을 골라 엶 (주소 번호 = 검사 결과 id)
            const link = document.createElement("a");
            link.href = `/inspection/reviews/?event=${data.event_id}`;
            link.textContent = "재검수 대기 · 재검수 화면에서 입력 →";
            empty.replaceChildren(link);
        } else {
            empty.textContent = "재검수 대상 아님";
        }
        return;
    }
    document.getElementById("reviewDecision").replaceChildren(decisionBadge(data.review.review_decision));
    setText("reviewNote", data.review.note || "-");
    setText("reviewBy", `${data.review.reviewer_name} · ${formatKst(data.review.reviewed_at)}`);
}

// E09 정정 이력 (오래된 순)
function renderCorrections(data) {
    const body = document.getElementById("correctionTableBody");
    const shown = correctionPager.slice(data.corrections);
    if (!shown.length) {
        renderTableMessage(body, 5, "정정 없음");
    } else {
        body.replaceChildren(
            ...shown.map((c) => {
                const tr = document.createElement("tr");
                addCell(tr, formatKst(c.corrected_at));
                addCell(tr).append(decisionBadge(c.before_decision));
                addCell(tr).append(decisionBadge(c.after_decision));
                addCell(tr, c.correction_reason); // 긴 사유는 한 줄로 줄이고 마우스를 올리면 전체
                addCell(tr, c.corrected_by_name);
                return tr;
            })
        );
    }
    fillRows(body, 5, DETAIL_PAGE_SIZE);
    markClipped(body);
}

// SCR-03-2-E01 [판정 정정]: 관리자만, 최종 판정 UNKNOWN이면 꺼짐 (결정 ⑨ · ⑫)
function renderCorrectionButton(data) {
    const hint = document.getElementById("correctionHint");
    const admin = me.role === "ADMIN";
    correctionButton.hidden = !admin;
    if (!admin) {
        hint.textContent = "판정 정정은 관리자만 할 수 있습니다";
        return;
    }
    const unknown = data.final_decision === "UNKNOWN";
    correctionButton.disabled = unknown;
    hint.textContent = unknown ? "판정불가 결과는 먼저 재검수해야 정정할 수 있습니다" : "";
}

// E10 작업자 할 일: 최종 NG인데 AI 판정은 NG가 아닐 때만 (결정 ⑧)
// 띠는 사진 옆 칸(판정 정보 아래)에 있어 나타나도 아래 이물 목록이 안 움직임
function renderWorkerTodo(data) {
    const todo = document.getElementById("workerTodo");
    const show = data.final_decision === "NG" && data.decision !== "NG";
    todo.classList.toggle("is-off", !show);
    todo.textContent = show
        ? `작업자 할 일: 최종 판정이 NG로 바뀐 배추는 ${formatMinute(data.captured_at)} 전후로 다음 공정에 넘어간 바구니에서 찾아 회수 · 폐기합니다.`
        : "";
}

// SCR-03-3 검사 실패 상세 (E03 · E04): 결과가 없어 사진 · 정정 버튼 없음
function renderFailureDetail(data) {
    showDetailArea(failureDetail);
    setText("detailTitle", `실패 상세 · ${formatKst(data.scheduled_at)}`);
    setText("detailIds", `요청 #${data.id} · 결과 없음`);
    setText("failScheduled", formatKst(data.scheduled_at));
    setText("failStatus", "FAILED (검사 실패)");
    setText("failAttempts", `${data.retry_count + 1}번 (처음 1번 + 재시도 ${data.retry_count}번)`);
    setText("failError", data.error_message || "-");
    setText("failFinished", formatKst(data.finished_at));
    setText("failDevice", data.device_code);
    setText("failRequestKey", data.request_key);
    setText("failPhoto", "없음 (결과가 저장되지 않음)");
    setText(
        "failureTodo",
        `작업자 할 일: ${formatMinute(data.scheduled_at)}에 지나간 배추를 눈으로 확인하고, 종료 보고 특이사항에 적습니다. 화면에서 따로 입력하는 것은 없습니다.`
    );
    markClipped(failureDetail);
}

// ---------- 판정 정정 모달 (SCR-03-2, 관리자) ----------

function openCorrectionDialog() {
    if (!detail || detail.status === "FAILED" || me.role !== "ADMIN") {
        return;
    }
    correctionForm.reset();
    clearCorrectionErrors();
    setText("correctionTitle", `판정 정정 · ${formatKst(detail.captured_at)} 결과`);
    setText(
        "correctionMeta",
        `결과 #${detail.event_id} · 원래 값은 바뀌지 않고 정정 1건이 추가됩니다 · 정정자 ${me.full_name} (${me.username})`
    );
    fillCorrectionBefore(detail);
    correctionDialog.showModal();
    const first = correctionForm.querySelector('input[name="after_decision"]:not(:disabled)');
    if (first) {
        first.focus();
    }
}

// 정정 전 = 지금 최종 판정 + 출처 글자. 같은 값 라디오는 꺼서 고를 수 없게
function fillCorrectionBefore(data) {
    document
        .getElementById("beforeDecision")
        .replaceChildren(decisionBadge(data.final_decision), document.createTextNode(` ${beforeText(data)}`));
    correctionForm.querySelectorAll('input[name="after_decision"]').forEach((input) => {
        const same = input.value === data.final_decision;
        input.disabled = same;
        if (same) {
            input.checked = false;
        }
        input.nextElementSibling.textContent = same ? `${input.value} (지금과 같아서 꺼짐)` : input.value;
    });
    updateSaveState();
}

function beforeText(data) {
    if (data.final_source === "CORRECTION") {
        return `현재 최종 판정 (정정 ${lastCorrection(data).after_decision}, AI는 ${data.decision})`;
    }
    if (data.final_source === "REVIEW") {
        return `현재 최종 판정 (재검수 ${data.review.review_decision}, AI는 ${data.decision})`;
    }
    return "현재 최종 판정 (AI 판정)";
}

function selectedAfter() {
    const checked = correctionForm.querySelector('input[name="after_decision"]:checked');
    return checked ? checked.value : null;
}

// [정정 저장]: 정정 후를 골랐고 지금과 다르고 사유가 공백 빼고 1자 이상일 때만
function updateSaveState() {
    const after = selectedAfter();
    correctionSave.disabled =
        saving || !detail || !after || after === detail.final_decision || !correctionReason.value.trim();
}

// POST /api/v1/inspections/{id}/corrections/ {after_decision, correction_reason}
async function submitCorrection(event) {
    event.preventDefault();
    updateSaveState();
    if (saving || correctionSave.disabled) {
        return;
    }
    const jobId = detail.id;
    const body = { after_decision: selectedAfter(), correction_reason: correctionReason.value.trim() };
    saving = true;
    clearCorrectionErrors();
    setBusy(correctionSave, true, "저장 중…");
    correctionCancel.disabled = true;
    let response;
    try {
        response = await apiFetch(`/api/v1/inspections/${jobId}/corrections/`, {
            method: "POST",
            body: JSON.stringify(body),
        });
    } catch (error) {
        response = null;
    }
    saving = false;
    setBusy(correctionSave, false, "정정 저장");
    correctionCancel.disabled = false;
    if (response && response.status === 201) {
        closeCorrectionDialog();
        showMessage(pageMessage, "판정을 정정했습니다.", "info");
        await Promise.all([openDetail(jobId), loadHistory()]); // 최종 판정 칸 · 출처 「정정」 반영
        return;
    }
    if (response && response.status === 401) {
        return;
    }
    if (response && response.status === 400) {
        await showCorrectionErrors(response);
        // 다른 창에서 먼저 정정했을 수 있음: 상세(정정 전 판정)와 목록 최종 판정 칸을 새 값으로
        openDetail(jobId);
        loadHistory();
    } else if (response && response.status === 403) {
        showMessage(correctionError, "관리자만 정정할 수 있습니다.");
    } else {
        showMessage(correctionError, "저장하지 못했습니다. 다시 시도해 주세요.");
    }
    updateSaveState();
}

// 400: 칸 오류는 칸 아래, detail · 칸이 없는 오류는 모달 아래 문구
async function showCorrectionErrors(response) {
    let data = {};
    try {
        data = await response.json();
    } catch (error) {
        showMessage(correctionError, `저장하지 못했습니다. (오류 ${response.status})`);
        return;
    }
    const others = [];
    Object.entries(data).forEach(([field, messages]) => {
        const text = [].concat(messages).join(" ");
        const element = correctionForm.querySelector(`[data-error-for="${field}"]`);
        if (element) {
            element.textContent = text;
        } else {
            others.push(text);
        }
    });
    if (others.length) {
        showMessage(correctionError, others.join(" "));
    }
}

function clearCorrectionErrors() {
    correctionForm.querySelectorAll("[data-error-for]").forEach((element) => {
        element.textContent = "";
    });
    showMessage(correctionError, "");
}

// [취소] · Esc: 입력을 버리고 닫음 (저장 요청 중에는 막음)
function closeCorrectionDialog() {
    if (saving) {
        return;
    }
    correctionDialog.close();
    correctionForm.reset();
    clearCorrectionErrors();
}

function onDialogCancel(event) {
    event.preventDefault(); // Esc도 closeCorrectionDialog를 거침
    closeCorrectionDialog();
}

// ---------- 공통 도우미 ----------

function lastCorrection(data) {
    return data.corrections.length ? data.corrections[data.corrections.length - 1] : null;
}

function sourceText(source) {
    return SOURCE_TEXT[source] || source;
}

function sourceTag(source) {
    const tag = document.createElement("span");
    tag.className = "source-tag";
    tag.dataset.source = source;
    tag.textContent = sourceText(source);
    return tag;
}

function mutedText(text) {
    const span = document.createElement("span");
    span.className = "muted";
    span.textContent = text;
    return span;
}

document.addEventListener("DOMContentLoaded", initHistoryPage);
