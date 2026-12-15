// 화면 공통 도우미 (표 칸 · 글자 · 배지 · 버튼 · 오류 글자)
// 검사 · 검사 이력 · 재검수 · 대시보드 · 카메라 관리 화면 스크립트에 글자까지 같게 있던 함수만 모음 (base.html에서 timefmt.js 다음에 읽음)
// 사용자 값과 API 값은 textContent로만 넣는다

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

function setText(id, text) {
    document.getElementById(id).textContent = text;
}

function makeBadge(className, text, data) {
    const badge = document.createElement("span");
    badge.className = className;
    badge.textContent = text;
    Object.assign(badge.dataset, data);
    return badge;
}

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
