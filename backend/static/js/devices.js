// SCR-06 카메라 관리 (/dashboard/devices/), 관리자만
// API를 부르는 함수 = 함수색인 08의 loadDevices · registerDevice · setActive · loadAlerts (+ 모델 표시용 loadModel)
// 나머지는 화면을 그리는 도우미. 사용자 값과 API 값은 textContent로만 넣는다
// 자동 갱신 없음: [새로고침]과 등록 · 지정 · 중지 성공 뒤에만 전체를 다시 불러온다 (WebSocket은 10번 단계)
const ALERT_DAYS = 7;
const MONITOR_RECEIVE_SEC = 30; // 감시 영상 끊김 기준 (PL-08 단계에서 설정값이 생김)
const ROLE_TEXT = { INSPECTION: "검사 INSPECTION", MONITOR: "감시 MONITOR" };
const ALERT_TYPE_TEXT = {
    INSPECTION_GAP: "검사 공백",
    MONITOR_OFFLINE: "감시 끊김",
    MONITOR_CHECK: "감시 점검",
};
const AUTO_RESOLVE_TEXT = {
    INSPECTION_GAP: "자동 (사진 재수신)",
    MONITOR_OFFLINE: "자동 (영상 재수신)",
    MONITOR_CHECK: "자동",
};
const CHECK_MARK = { ok: "✓", fail: "✗", wait: "…" };

const pageMessage = document.getElementById("pageMessage");
const clockText = document.getElementById("clockText");
const lastUpdatedText = document.getElementById("lastUpdated");
const refreshButton = document.getElementById("refreshButton");
const modelBadge = document.getElementById("modelBadge");
const deviceTableBody = document.getElementById("deviceTableBody");
const alertTableBody = document.getElementById("alertTableBody");
const registerForm = document.getElementById("registerForm");
const registerButton = document.getElementById("registerButton");
const registerMessage = document.getElementById("registerMessage");

let devices = []; // 마지막으로 받은 카메라 목록
let loadedAt = null; // 마지막 갱신 시각 = 상대 시간 "(N초 전)"과 30초 판단의 기준
let refreshRun = null; // 진행 중인 전체 불러오기
let refreshAgain = false; // 불러오는 중에 변경이 성공하면 끝난 뒤 한 번 더

class ApiError extends Error {
    constructor(status, message) {
        super(message);
        this.status = status;
    }
}

// ---------- 화면 진입 ----------

async function initDevicesPage() {
    const me = await loadCurrentUser("ADMIN"); // 작업자면 /inspection/ 으로 이동
    if (!me) {
        return;
    }
    startClock();
    refreshButton.addEventListener("click", () => refreshAll({ clearMessage: true }));
    registerForm.addEventListener("submit", registerDevice);
    deviceTableBody.addEventListener("click", onDeviceTableClick);
    await refreshAll();
}

// ---------- 전체 불러오기 (진입 · 새로고침 · 변경 성공 뒤) ----------

async function refreshAll({ clearMessage = false } = {}) {
    if (refreshRun) {
        refreshAgain = true; // 다시 시작하지 않고, 끝난 뒤 한 번 더 불러옴
        return refreshRun;
    }
    if (clearMessage) {
        showMessage(pageMessage, "");
    }
    refreshRun = runRefresh().finally(() => {
        refreshRun = null;
    });
    await refreshRun;
    if (refreshAgain) {
        refreshAgain = false;
        await refreshAll();
    }
}

async function runRefresh() {
    setBusy(refreshButton, true, "불러오는 중…");
    try {
        const [deviceResult, modelResult] = await Promise.allSettled([
            loadDevices(),
            loadModel(),
        ]);
        if (deviceResult.status === "rejected") {
            // 이전 화면 · 마지막 갱신은 그대로 두고 경보 이력도 건너뜀
            showLoadError(deviceResult.reason, "카메라 목록을 불러오");
            return;
        }
        devices = deviceResult.value;
        loadedAt = new Date();
        const live = modelResult.status === "fulfilled" ? modelResult.value : null;
        renderDeviceTable(devices);
        renderMonitor(devices);
        renderModel(live);
        renderReady(devices, live);
        lastUpdatedText.textContent = `마지막 갱신 ${formatTime(loadedAt)}`;
        await loadAlerts(devices);
    } finally {
        setBusy(refreshButton, false, "새로고침");
    }
}

// E01 · E02 · E03: GET /api/v1/devices/
async function loadDevices() {
    const response = await apiFetch("/api/v1/devices/");
    if (!response.ok) {
        throw new ApiError(response.status, await readError(response));
    }
    return response.json();
}

// E06 · E05 셋째 줄: GET /api/v1/inspection/live/ 의 model_key · rule_version만 씀
async function loadModel() {
    const response = await apiFetch("/api/v1/inspection/live/");
    if (!response.ok) {
        throw new ApiError(response.status, await readError(response));
    }
    const live = await response.json();
    return { model_key: live.model_key, rule_version: live.rule_version };
}

// E04: 카메라마다 GET /api/v1/devices/{id}/alerts/?days=7 (사용 안 함 포함), 합쳐 발생 최신순
async function loadAlerts(list) {
    if (!list.length) {
        renderTableMessage(alertTableBody, 6, "최근 7일 카메라 경보가 없습니다.");
        return;
    }
    const results = await Promise.allSettled(list.map((device) => fetchDeviceAlerts(device)));
    if (results.some((result) => result.status === "rejected" && handleAuthStatus(result.reason.status))) {
        return;
    }
    const rows = [];
    const failed = [];
    results.forEach((result, index) => {
        if (result.status === "fulfilled") {
            rows.push(...result.value);
        } else {
            failed.push(list[index].device_code);
        }
    });
    if (failed.length === list.length) {
        renderTableMessage(alertTableBody, 6, "경보 이력을 불러오지 못했습니다.");
        return;
    }
    if (failed.length) {
        showMessage(pageMessage, `일부 카메라의 경보 이력을 불러오지 못했습니다 (${failed.join(", ")}).`);
    }
    rows.sort((a, b) => new Date(b.created_at) - new Date(a.created_at) || b.id - a.id);
    renderAlerts(rows);
}

async function fetchDeviceAlerts(device) {
    const response = await apiFetch(`/api/v1/devices/${device.id}/alerts/?days=${ALERT_DAYS}`);
    if (!response.ok) {
        throw new ApiError(response.status, await readError(response));
    }
    const alerts = await response.json();
    // 응답에 카메라가 없어 화면이 붙임
    return alerts.map((alert) => ({ ...alert, device_code: device.device_code }));
}

// ---------- 카메라 등록 (E07): POST /api/v1/devices/ ----------

async function registerDevice(event) {
    event.preventDefault();
    clearFieldErrors();
    showMessage(registerMessage, "");

    const data = {
        device_code: registerForm.device_code.value.trim(),
        device_name: registerForm.device_name.value.trim(),
        device_role: registerForm.device_role.value,
        device_type: registerForm.device_type.value,
        is_active: false, // 사용 중 지정은 목록에서
    };
    const missing = ["device_code", "device_name", "device_role", "device_type"].filter(
        (field) => !data[field]
    );
    if (missing.length) {
        missing.forEach((field) => setFieldError(field, "필수 입력입니다."));
        return;
    }

    setBusy(registerButton, true, "등록 중…");
    try {
        const response = await apiFetch("/api/v1/devices/", {
            method: "POST",
            body: JSON.stringify(data),
        });
        if (response.status === 201) {
            registerForm.reset(); // 종류는 MOCK으로 돌아감
            showMessage(
                registerMessage,
                `${data.device_code} 등록했습니다. 사용 중 지정은 목록에서 하세요.`,
                "info"
            );
            await refreshAll();
        } else if (handleAuthStatus(response.status)) {
            return;
        } else if (response.status === 400) {
            await showFieldErrors(response); // 장치코드 중복도 여기
        } else if (response.status === 409) {
            showMessage(registerMessage, await readError(response));
        } else {
            showMessage(registerMessage, `등록하지 못했습니다. (오류 ${response.status})`);
        }
    } catch (error) {
        showMessage(registerMessage, "서버에 연결하지 못했습니다."); // 입력값은 그대로
    } finally {
        setBusy(registerButton, false, "등록");
    }
}

// ---------- 사용 중 지정 · 사용 중지 (E02): PATCH /api/v1/devices/{id}/ ----------

function onDeviceTableClick(event) {
    const button = event.target.closest("button[data-action]");
    if (!button || button.disabled) {
        return;
    }
    setActive(Number(button.dataset.deviceId), button.dataset.action === "activate", button);
}

async function setActive(deviceId, isActive, button) {
    const device = devices.find((item) => item.id === deviceId);
    const code = device ? device.device_code : `#${deviceId}`;
    const buttons = [...deviceTableBody.querySelectorAll("button[data-action]")];
    const wasDisabled = buttons.map((item) => item.disabled);
    const label = button.textContent;
    buttons.forEach((item) => {
        item.disabled = true;
    });
    button.textContent = "처리 중…";
    showMessage(pageMessage, "");

    let restore = true; // 목록을 다시 그리지 않을 때만 버튼을 원래대로
    try {
        const response = await apiFetch(`/api/v1/devices/${deviceId}/`, {
            method: "PATCH",
            body: JSON.stringify({ is_active: isActive }),
        });
        if (response.ok) {
            restore = false;
            showMessage(
                pageMessage,
                isActive ? `${code} 사용 중으로 지정했습니다.` : `${code} 사용 중지했습니다.`,
                "info"
            );
            await refreshAll();
        } else if (handleAuthStatus(response.status)) {
            restore = false;
        } else if (response.status === 409) {
            // 다른 관리자가 먼저 지정했을 수 있어 목록을 새로 받음 (자동 교체 없음)
            restore = false;
            showMessage(pageMessage, await readError(response));
            await refreshAll();
        } else if (response.status === 404) {
            restore = false;
            showMessage(pageMessage, "카메라를 찾을 수 없습니다.");
            await refreshAll();
        } else {
            showMessage(pageMessage, await readError(response));
        }
    } catch (error) {
        showMessage(pageMessage, "서버에 연결하지 못했습니다.");
    } finally {
        if (restore) {
            buttons.forEach((item, index) => {
                item.disabled = wasDisabled[index];
            });
            button.textContent = label;
        }
    }
}

// ---------- 그리기 ----------

function renderDeviceTable(list) {
    deviceTableBody.replaceChildren();
    if (!list.length) {
        renderTableMessage(
            deviceTableBody,
            9,
            "등록된 카메라가 없습니다. 오른쪽 카메라 등록에서 추가하세요."
        );
        return;
    }
    list.forEach((device) => {
        const isMonitor = device.device_role === "MONITOR";
        const row = document.createElement("tr");
        row.dataset.deviceId = device.id;
        if (isMonitor && device.is_active) {
            row.classList.add("is-selected"); // E03에 보이는 카메라
        }
        addCell(row, device.device_code);
        addCell(row, device.device_name).className = "cell-wrap";
        addCell(row).append(
            makeBadge("role-badge", ROLE_TEXT[device.device_role] || device.device_role, {
                deviceRole: device.device_role,
            })
        );
        addCell(row, device.device_type);
        addCell(row).append(
            makeBadge("status-badge", device.is_active ? "사용 중" : "사용 안 함", {
                state: device.is_active ? "on" : "off",
            })
        );
        addCell(row, formatRecent(device.last_seen_at));
        // 움직임 칸은 감시 카메라만 (검사 카메라는 항상 비어 있음, CK-17)
        addCell(row, isMonitor ? formatRecent(device.last_motion_at) : "-");
        addCell(row, isMonitor ? formatRecent(device.motion_started_at, "없음") : "-");
        addActiveButton(addCell(row), device, list);
        deviceTableBody.append(row);
    });
}

// E02: 사용 중이면 [사용 중지], 아니면 [사용 중 지정] (같은 역할에 사용 중 카메라가 있으면 꺼 둠)
function addActiveButton(cell, device, list) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn-ghost btn-small";
    button.dataset.deviceId = device.id;
    if (device.is_active) {
        button.dataset.action = "deactivate";
        button.textContent = "사용 중지";
    } else {
        button.dataset.action = "activate";
        button.textContent = "사용 중 지정";
        const current = list.find(
            (other) => other.device_role === device.device_role && other.is_active
        );
        if (current) {
            button.disabled = true;
            // 꺼진 버튼은 브라우저에 따라 title이 안 보여 칸에도 붙임
            cell.title = button.title = `사용 중인 카메라(${current.device_code})를 먼저 사용 중지하세요`;
        }
    }
    cell.append(button);
}

// E03: 사용 중 감시 카메라 1대
function renderMonitor(list) {
    const monitor = list.find((device) => device.device_role === "MONITOR" && device.is_active);
    document.getElementById("monitorEmpty").hidden = Boolean(monitor);
    document.getElementById("monitorBody").hidden = !monitor;
    document.getElementById("monitorCode").textContent = monitor ? monitor.device_code : "";
    if (!monitor) {
        return;
    }
    setText("monitorName", `${monitor.device_code} · ${monitor.device_name}`);
    setText("monitorRoleType", `MONITOR (감시) · ${monitor.device_type}`);

    const lastSeen = document.getElementById("monitorLastSeen");
    if (!monitor.last_seen_at) {
        lastSeen.textContent = "수신 기록 없음";
        lastSeen.dataset.state = "fail";
    } else {
        const receiving = isRecent(monitor.last_seen_at, MONITOR_RECEIVE_SEC);
        lastSeen.textContent = `${formatRecent(monitor.last_seen_at)} · ${
            receiving ? "정상" : `${MONITOR_RECEIVE_SEC}초 넘게 없음`
        }`;
        lastSeen.dataset.state = receiving ? "ok" : "fail";
    }
    setText("monitorLastMotion", formatRecent(monitor.last_motion_at));
    setText(
        "monitorFlowStart",
        formatRecent(monitor.motion_started_at, "없음 · 최근 1분 안에 움직임이 없어 비어 있음")
    );
    setText("monitorCreated", formatDateTime(monitor.created_at));
}

// E06: 사용 중 모델 · 규칙 (live 실패면 null)
function renderModel(live) {
    if (!live) {
        modelBadge.textContent = "사용 중 모델 확인 실패";
        modelBadge.dataset.state = "fail";
    } else if (!live.model_key) {
        modelBadge.textContent = "사용 중 모델 없음";
        modelBadge.dataset.state = "fail";
    } else {
        modelBadge.textContent = `사용 중 모델 ${live.model_key} · 규칙 ${live.rule_version}`;
        modelBadge.dataset.state = "ok";
    }
}

// E05: 가동 준비 4줄 (화면 표시만)
function renderReady(list, live) {
    const inspection = list.find((device) => device.device_role === "INSPECTION" && device.is_active);
    const monitor = list.find((device) => device.device_role === "MONITOR" && device.is_active);

    setCheck("inspection", inspection ? "ok" : "fail", inspection ? inspection.device_code : "없음");

    if (!monitor) {
        setCheck("monitor", "fail", "없음");
    } else if (isRecent(monitor.last_seen_at, MONITOR_RECEIVE_SEC)) {
        setCheck("monitor", "ok", `${monitor.device_code} · ${agoText(monitor.last_seen_at)}`);
    } else {
        setCheck("monitor", "fail", `${monitor.device_code} · 영상 없음`);
    }

    if (!live) {
        setCheck("model", "fail", "확인 실패");
    } else {
        setCheck("model", live.model_key ? "ok" : "fail", live.model_key || "없음");
    }

    if (inspection && isToday(inspection.last_seen_at)) {
        setCheck("photo", "ok", `오늘 ${formatTime(new Date(inspection.last_seen_at))}`);
    } else {
        setCheck("photo", "wait", "검사 시작 뒤 첫 사진으로 확인");
    }
}

function setCheck(name, state, value) {
    const item = document.querySelector(`#readyList li[data-check="${name}"]`);
    item.dataset.state = state;
    item.querySelector(".check-mark").textContent = CHECK_MARK[state];
    item.querySelector(".check-value").textContent = value;
}

// E04: 합친 경보 이력
function renderAlerts(rows) {
    alertTableBody.replaceChildren();
    if (!rows.length) {
        renderTableMessage(alertTableBody, 6, "최근 7일 카메라 경보가 없습니다.");
        return;
    }
    rows.forEach((alert) => {
        const row = document.createElement("tr");
        row.title = alert.message;
        addCell(row, formatKst(alert.created_at));
        addCell(row).append(
            makeBadge("alert-badge", ALERT_TYPE_TEXT[alert.alert_type] || alert.alert_type, {
                alertType: alert.alert_type,
            })
        );
        addCell(row, alert.device_code);
        addCell(row, formatGap(alert.gap_started_at, alert.gap_ended_at));
        addCell(row, alert.status === "OPEN" ? "열림" : formatKst(alert.resolved_at));
        addCell(row, resolveText(alert)).className = "cell-wrap"; // 사유가 길면 줄바꿈
        alertTableBody.append(row);
    });
}

// 해소 방식 · 사유: 열림 / 수동 · 이름 · "사유" / 자동 (경보 종류별)
function resolveText(alert) {
    if (alert.status === "OPEN") {
        return "열림";
    }
    if (alert.resolved_by_name) {
        const note = alert.resolve_note ? ` · "${alert.resolve_note}"` : "";
        return `수동 · ${alert.resolved_by_name}${note}`;
    }
    return AUTO_RESOLVE_TEXT[alert.alert_type] || "자동";
}

// ---------- 시간 (한국 시간) ----------

const KST_FORMAT = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
});

function kstParts(date) {
    const parts = {};
    KST_FORMAT.formatToParts(date).forEach(({ type, value }) => {
        parts[type] = value;
    });
    parts.date = `${parts.year}-${parts.month}-${parts.day}`;
    parts.time = `${parts.hour}:${parts.minute}:${parts.second}`;
    return parts;
}

function isToday(value) {
    return Boolean(value) && kstParts(new Date(value)).date === kstParts(new Date()).date;
}

// 오늘 = HH:MM:SS, 다른 날 = MM-DD HH:MM:SS, 값 없음 = "-"
function formatKst(value) {
    if (!value) {
        return "-";
    }
    const parts = kstParts(new Date(value));
    return isToday(value) ? parts.time : `${parts.month}-${parts.day} ${parts.time}`;
}

function formatTime(date) {
    return kstParts(date).time;
}

function formatDateTime(value) {
    if (!value) {
        return "-";
    }
    const parts = kstParts(new Date(value));
    return `${parts.date} ${parts.hour}:${parts.minute}`;
}

function secondsSince(value, base = loadedAt) {
    return Math.max(0, Math.floor((base - new Date(value)) / 1000));
}

// 60초 미만 "N초 전", 60분 미만 "N분 전", 그 위는 빈 글자 (기준 = 마지막 갱신 시각)
function agoText(value, base = loadedAt) {
    if (!value || !base) {
        return "";
    }
    const seconds = secondsSince(value, base);
    if (seconds < 60) {
        return `${seconds}초 전`;
    }
    if (seconds < 3600) {
        return `${Math.floor(seconds / 60)}분 전`;
    }
    return "";
}

function formatAgo(value, base = loadedAt) {
    const text = agoText(value, base);
    return text ? `(${text})` : "";
}

// 최근 값: "07:50:08 (2초 전)", 값이 없으면 empty
function formatRecent(value, empty = "-") {
    if (!value) {
        return empty;
    }
    const ago = formatAgo(value);
    return ago ? `${formatKst(value)} ${ago}` : formatKst(value);
}

function isRecent(value, seconds) {
    return Boolean(value) && Boolean(loadedAt) && secondsSince(value) <= seconds;
}

// 공백 구간: "13:02 ~ 13:08 (6분)" · "13:02 ~ 진행 중" · "-" (시작과 끝 날짜가 다르면 시작에 MM-DD)
function formatGap(start, end) {
    if (!start) {
        return "-";
    }
    const from = kstParts(new Date(start));
    const to = kstParts(end ? new Date(end) : new Date());
    const fromText = `${from.date === to.date ? "" : `${from.month}-${from.day} `}${from.hour}:${from.minute}`;
    if (!end) {
        return `${fromText} ~ 진행 중`;
    }
    const minutes = Math.round((new Date(end) - new Date(start)) / 60000);
    const length = minutes < 1 ? "1분 미만" : `${minutes}분`;
    return `${fromText} ~ ${to.hour}:${to.minute} (${length})`;
}

function startClock() {
    tickClock();
    setInterval(tickClock, 1000); // 시계만 움직임 (API 호출 없음)
}

function tickClock() {
    const parts = kstParts(new Date());
    clockText.textContent = `현재 시간 ${parts.date} ${parts.time}`;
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

// 401 = 재발급도 실패(apiFetch가 로그아웃 중), 403 = 관리자가 아님 → 작업자 화면
function handleAuthStatus(status) {
    if (status === 401) {
        logout();
        return true;
    }
    if (status === 403) {
        window.location.href = "/inspection/";
        return true;
    }
    return false;
}

function showLoadError(error, action) {
    if (error instanceof ApiError) {
        if (!handleAuthStatus(error.status)) {
            showMessage(pageMessage, `${action}지 못했습니다. (오류 ${error.status})`);
        }
    } else {
        showMessage(pageMessage, "서버에 연결하지 못했습니다.");
    }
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

function clearFieldErrors() {
    registerForm.querySelectorAll("[data-error-for]").forEach((element) => {
        element.textContent = "";
    });
}

function setFieldError(field, text) {
    const element = registerForm.querySelector(`[data-error-for="${field}"]`);
    if (element) {
        element.textContent = text;
        return true;
    }
    return false;
}

// 400: 서버 문구를 칸마다, 칸이 없는 키는 등록 메시지에
async function showFieldErrors(response) {
    let data = {};
    try {
        data = await response.json();
    } catch (error) {
        showMessage(registerMessage, `등록하지 못했습니다. (오류 ${response.status})`);
        return;
    }
    const others = [];
    Object.entries(data).forEach(([field, messages]) => {
        const text = [].concat(messages).join(" ");
        if (!setFieldError(field, text)) {
            others.push(text);
        }
    });
    if (others.length) {
        showMessage(registerMessage, others.join(" "));
    }
}

document.addEventListener("DOMContentLoaded", initDevicesPage);
