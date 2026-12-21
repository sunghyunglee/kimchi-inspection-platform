// SCR-01-2 회원가입: 입력값을 보내고, 400이면 칸마다 서버 문구를 보여 준다
const signupForm = document.getElementById("signupForm");
const signupMessage = document.getElementById("signupMessage");
const signupButton = document.getElementById("signupButton");
const SIGNUP_FIELDS = ["username", "password", "password_confirm", "full_name", "email"];

async function submitSignup(event) {
    event.preventDefault();
    clearErrors();
    const payload = {};
    SIGNUP_FIELDS.forEach((field) => {
        const value = signupForm[field].value;
        payload[field] = field.startsWith("password") ? value : value.trim();
    });

    signupButton.disabled = true;
    try {
        // 가입은 토큰 없이 보냄 (apiFetch를 쓰지 않음)
        const response = await fetch("/api/v1/accounts/signup/", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (response.status === 201) {
            window.location.href = "/accounts/login/?signup=done";
            return;
        }
        showErrors(await response.json());
    } catch (error) {
        showMessage(signupMessage, "서버에 연결하지 못했습니다.");
    } finally {
        signupButton.disabled = false;
    }
}

// 400 응답의 칸별 문구를 그 칸 아래에, 맞는 칸이 없으면 메시지 줄에 보여 줌
function showErrors(errors) {
    Object.entries(errors).forEach(([field, messages]) => {
        const target = signupForm.querySelector(`[data-error-for="${field}"]`);
        const text = Array.isArray(messages) ? messages.join(" ") : String(messages);
        if (target) {
            target.textContent = text;
        } else {
            showMessage(signupMessage, text);
        }
    });
}

function clearErrors() {
    signupForm.querySelectorAll(".field-error").forEach((element) => {
        element.textContent = "";
    });
    showMessage(signupMessage, "");
}

signupForm.addEventListener("submit", submitSignup);
