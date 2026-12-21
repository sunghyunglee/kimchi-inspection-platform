// 모든 API 호출이 지나가는 공통 함수
// - access 토큰을 Authorization 헤더에 붙인다
// - 401(access 만료)이면 refresh로 1번 재발급하고 같은 요청을 다시 보낸다
// - 재발급도 실패하면 로그아웃한다
const ACCESS_TOKEN_KEY = "access_token";
const REFRESH_TOKEN_KEY = "refresh_token";
const LOGIN_URL = "/accounts/login/";
const ROLE_LABELS = { WORKER: "작업자", ADMIN: "관리자" };

let refreshing = null; // 동시에 여러 요청이 401을 받아도 재발급은 1번만

async function apiFetch(url, options = {}) {
    const response = await fetch(url, withToken(options));
    if (response.status !== 401) {
        return response;
    }
    if (!(await refreshToken())) {
        logout();
        return response;
    }
    return fetch(url, withToken(options));
}

function withToken(options) {
    const headers = new Headers(options.headers || {});
    const access = localStorage.getItem(ACCESS_TOKEN_KEY);
    if (access) {
        headers.set("Authorization", `Bearer ${access}`);
    }
    if (options.body && !headers.has("Content-Type")) {
        headers.set("Content-Type", "application/json");
    }
    return { ...options, headers };
}

function refreshToken() {
    if (!refreshing) {
        refreshing = requestNewAccess().finally(() => {
            refreshing = null;
        });
    }
    return refreshing;
}

async function requestNewAccess() {
    const refresh = localStorage.getItem(REFRESH_TOKEN_KEY);
    if (!refresh) {
        return false;
    }
    const response = await fetch("/api/v1/accounts/token/refresh/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh }),
    });
    if (!response.ok) {
        return false;
    }
    const data = await response.json();
    localStorage.setItem(ACCESS_TOKEN_KEY, data.access);
    return true;
}

// 로그아웃: 브라우저의 토큰 2개를 지우고 로그인 화면으로 (서버 블랙리스트 없음)
function logout() {
    localStorage.removeItem(ACCESS_TOKEN_KEY);
    localStorage.removeItem(REFRESH_TOKEN_KEY);
    window.location.href = LOGIN_URL;
}

// 화면 메시지 영역에 글자를 넣는다 (alert 대신, 사용자 값은 textContent로만)
function showMessage(element, text, type = "error") {
    element.textContent = text;
    element.dataset.type = type;
}

// 로그인 뒤 화면 공통: 내 정보로 이름·역할을 표시하고 역할별 메뉴를 보인다
// requiredRole 화면에 다른 역할이 오면 작업자 화면으로 보낸다 (실제 권한 검사는 API가 함)
async function loadCurrentUser(requiredRole = null) {
    if (!localStorage.getItem(ACCESS_TOKEN_KEY)) {
        logout();
        return null;
    }
    // 연결 실패 · 서버 오류(5xx)는 로그아웃하지 않고 화면 메시지 줄에 안내만 한다 (토큰은 그대로)
    const pageMessage = document.getElementById("pageMessage");
    let response;
    try {
        response = await apiFetch("/api/v1/accounts/me/");
    } catch (error) {
        showMessage(pageMessage, "서버에 연결하지 못했습니다.");
        return null;
    }
    if (response.status >= 500) {
        showMessage(pageMessage, `내 정보를 불러오지 못했습니다. (오류 ${response.status})`);
        return null;
    }
    if (!response.ok) {
        logout();
        return null;
    }
    const me = await response.json();
    if (requiredRole && me.role !== requiredRole) {
        window.location.href = "/inspection/";
        return null;
    }
    document.getElementById("userName").textContent =
        `${me.full_name} (${ROLE_LABELS[me.role]})`;
    document.querySelectorAll("[data-role]").forEach((element) => {
        element.hidden = element.dataset.role !== me.role;
    });
    return me;
}

document.addEventListener("DOMContentLoaded", () => {
    const logoutButton = document.getElementById("logoutButton");
    if (logoutButton) {
        logoutButton.addEventListener("click", logout);
    }
});
