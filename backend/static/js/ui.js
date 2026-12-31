// 화면 공통 도우미 (표 칸 · 글자 · 배지 · 버튼 · 오류 글자)
// 검사 · 검사 이력 · 재검수 · 대시보드 · 카메라 관리 화면 스크립트에 글자까지 같게 있던 함수만 모음 (base.html에서 timefmt.js 다음에 읽음)
// 사용자 값과 API 값은 textContent로만 넣는다

function addCell(row, text = "") {
    const cell = document.createElement("td");
    cell.textContent = text;
    row.append(cell);
    return cell;
}

// 표 본문을 안내 글자 한 줄로 바꿈 (불러오는 중 · 없음 · 오류)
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

// 배지(span) 1개: class, 글자, data- 값
function makeBadge(className, text, data) {
    const badge = document.createElement("span");
    badge.className = className;
    badge.textContent = text;
    Object.assign(badge.dataset, data);
    return badge;
}

// 요청 중인 버튼을 끄고 글자를 바꿈 (끝나면 false와 원래 글자로 다시 부름)
function setBusy(button, busy, label) {
    button.disabled = busy;
    button.textContent = label;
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

// ---------- 쪽 나누기 (화면 안에서 자르는 목록) ----------
// 한 번에 받은 목록을 한 쪽 size개씩 보여 줌: 경보 칸 · 실시간 판정 표 · 오늘 처리한 재검수 · 결과 상세 이물 · 정정
// nav(.pager)에 "N건 중 1–5"와 ‹ 1 / M › 를 그리고, 쪽을 넘기면 onChange()로 다시 그림
// 쪽이 하나뿐이면 쪽 버튼은 안 보이게만 하고 자리는 남김(setPagerIdle) → 아래 내용이 안 움직임
// (서버가 쪽을 나눠 주는 검사 이력 · 재검수 대기는 각 화면의 번호 버튼을 그대로 쓰고 setPagerIdle · fillRows만 같이 씀)
function createListPager(nav, size, onChange) {
    const summary = document.createElement("span");
    summary.className = "muted";
    const prev = makePagerStep("‹", "이전 쪽", -1);
    const pageText = document.createElement("span");
    pageText.className = "pager-text";
    const next = makePagerStep("›", "다음 쪽", 1);
    const buttons = document.createElement("div");
    buttons.className = "pager-buttons";
    buttons.append(prev, pageText, next);
    nav.replaceChildren(summary, buttons);

    const pager = { page: 1, size };
    nav.addEventListener("click", (event) => {
        const button = event.target.closest("button[data-step]");
        if (button && !button.disabled) {
            pager.page += Number(button.dataset.step);
            onChange();
        }
    });

    // 이 쪽에 보일 것만 잘라 돌려줌 (목록이 줄어 쪽 수가 줄면 마지막 쪽)
    pager.slice = (items) => {
        const lastPage = Math.max(1, Math.ceil(items.length / size));
        pager.page = Math.min(Math.max(1, pager.page), lastPage);
        const first = (pager.page - 1) * size;
        const shown = items.slice(first, first + size);
        setPagerIdle(nav, lastPage === 1);
        summary.textContent = `${items.length}건 중 ${first + 1}–${first + shown.length}`;
        pageText.textContent = `${pager.page} / ${lastPage}`;
        prev.disabled = pager.page === 1;
        next.disabled = pager.page === lastPage;
        return shown;
    };
    return pager;
}

// 쪽 버튼 자리: 쪽이 하나뿐이거나 목록이 비었거나 오류면 안 보이게만 함 (자리는 그대로, style.css .pager.is-idle)
function setPagerIdle(nav, idle) {
    nav.classList.toggle("is-idle", idle);
}

// 표 줄 수 고정: 보일 줄 뒤에 빈 줄을 붙여 언제나 size줄
// 마지막 쪽 · 한 쪽뿐 · 0건 · 오류 안내 줄일 때도 표 높이가 같음 (줄 높이는 style.css .fixed-table)
function fillRows(tbody, columns, size) {
    for (let count = tbody.rows.length; count < size; count += 1) {
        const row = tbody.insertRow();
        row.className = "filler-row";
        row.setAttribute("aria-hidden", "true");
        row.insertCell().colSpan = columns;
    }
}

// 한 줄로 줄여 … 로 잘린 칸(td · dd · .clip)은 마우스를 올리면 전체 글이 보이게 title을 붙임
// 화면이 그린 title(요청키 등)은 건드리지 않고, 이 함수가 붙인 것만 다시 정함
function markClipped(root) {
    requestAnimationFrame(() => {
        root.querySelectorAll("td, dd, .clip").forEach((cell) => {
            const mine = "clipped" in cell.dataset;
            if (cell.title && !mine) {
                return;
            }
            if (cell.scrollWidth > cell.clientWidth + 1 || cell.scrollHeight > cell.clientHeight + 1) {
                cell.title = cell.textContent.trim();
                cell.dataset.clipped = "";
            } else if (mine) {
                cell.removeAttribute("title");
                delete cell.dataset.clipped;
            }
        });
    });
}

// 창 크기가 바뀌면 잘린 칸이 달라지므로 다시 정함
window.addEventListener("resize", () => markClipped(document.body));

function makePagerStep(text, label, step) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "pager-button";
    button.dataset.step = String(step);
    button.setAttribute("aria-label", label);
    button.textContent = text;
    return button;
}
