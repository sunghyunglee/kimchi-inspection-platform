// 한국 시간 표시 도우미 (화면 공통: SCR-02 · SCR-06, 다음 화면 단계도 같이 씀)
// 오늘 = HH:MM:SS, 다른 날 = MM-DD HH:MM:SS, 최근 값은 "(N초 전)" · "(N분 전)" (SCR-06 결정 ⑦)
// 기준 시각(base)을 넘기지 않으면 지금 시각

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

// Date → 한국 시간 조각 (연 · 월 · 일 · 시 · 분 · 초와 date = YYYY-MM-DD, time = HH:MM:SS)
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

// HH:MM:SS (Date를 받음: 마지막 갱신 · 조회 시각 표시)
function formatTime(date) {
    return kstParts(date).time;
}

// HH:MM (띠 줄 · 공백 시작처럼 분까지만)
function formatMinute(value) {
    if (!value) {
        return "-";
    }
    const parts = kstParts(new Date(value));
    return `${parts.hour}:${parts.minute}`;
}

// YYYY-MM-DD HH:MM, 값 없음 = "-"
function formatDateTime(value) {
    if (!value) {
        return "-";
    }
    const parts = kstParts(new Date(value));
    return `${parts.date} ${parts.hour}:${parts.minute}`;
}

function secondsSince(value, base = new Date()) {
    return Math.max(0, Math.floor((base - new Date(value)) / 1000));
}

// 60초 미만 "N초 전", 60분 미만 "N분 전", 그 위는 빈 글자
function agoText(value, base = new Date()) {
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

function formatAgo(value, base = new Date()) {
    const text = agoText(value, base);
    return text ? `(${text})` : "";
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

// 페이지 머리 줄 #clockText 시계: 1초마다 글자만 바뀜 (API 호출 없음)
function startClock() {
    tickClock();
    setInterval(tickClock, 1000);
}

function tickClock() {
    const clock = document.getElementById("clockText");
    if (clock) {
        const parts = kstParts(new Date());
        clock.textContent = `현재 시간 ${parts.date} ${parts.time}`;
    }
}
