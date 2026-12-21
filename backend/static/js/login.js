// SCR-01-1 로그인: 토큰 발급 → 브라우저에 저장 → 내 정보로 역할 확인 → 역할별 화면 이동
const loginForm = document.getElementById("loginForm");
const loginMessage = document.getElementById("loginMessage");
const loginButton = document.getElementById("loginButton");

async function submitLogin(event) {
    event.preventDefault();
    const username = loginForm.username.value.trim();
    const password = loginForm.password.value;
    if (!username || !password) {
        showMessage(loginMessage, "아이디와 비밀번호를 입력하세요.");
        return;
    }

    loginButton.disabled = true;
    showMessage(loginMessage, "");
    try {
        // 토큰 발급은 apiFetch를 쓰지 않음: 옛 토큰을 붙이지 않고, 틀린 비밀번호의 401이 재발급 · 로그아웃으로 넘어가지 않게 함
        const response = await fetch("/api/v1/accounts/token/", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username, password }),
        });
        const data = await response.json();
        if (!response.ok) {
            // 401 문구는 서버가 정함: 틀린 비밀번호 / 승인 대기
            showMessage(loginMessage, data.detail || "로그인하지 못했습니다.");
            return;
        }
        saveToken(data.access, data.refresh);
        await redirectByRole();
    } catch (error) {
        showMessage(loginMessage, "서버에 연결하지 못했습니다.");
    } finally {
        loginButton.disabled = false;
    }
}

function saveToken(access, refresh) {
    localStorage.setItem(ACCESS_TOKEN_KEY, access);
    localStorage.setItem(REFRESH_TOKEN_KEY, refresh);
}

// 내 정보(API-18)의 역할로 이동: 관리자 = /dashboard/, 그 밖 = /inspection/
async function redirectByRole() {
    const response = await apiFetch("/api/v1/accounts/me/");
    if (!response.ok) {
        showMessage(loginMessage, "사용자 정보를 가져오지 못했습니다.");
        return;
    }
    const me = await response.json();
    window.location.href = me.role === "ADMIN" ? "/dashboard/" : "/inspection/";
}

loginForm.addEventListener("submit", submitLogin);

// 가입 직후 넘어온 경우 안내
if (new URLSearchParams(window.location.search).get("signup") === "done") {
    showMessage(loginMessage, "가입되었습니다. 관리자 승인 후 로그인할 수 있습니다.", "info");
}
