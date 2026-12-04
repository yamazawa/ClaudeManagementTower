/**
 * 一覧の行数制限
 *
 * 一覧の行数が上限（CSS変数--list-row-limit）を超える時、上限行までの高さに収めてスクロールさせる。
 * 上限以下の時は高さを制限しない。
 * 一覧の再描画・表示切替・画面幅の変更のたびに高さを測り直す。
 */

const LIST_ROW_LIMIT_SELECTORS = [
  "#project-list-items",
  "#issue-list-items",
  ".repo-item-list",
  "#subtask-list-items",
];

let listRowLimitFrame = null;

function listRowLimit() {
  const value = getComputedStyle(document.documentElement).getPropertyValue("--list-row-limit");
  return Number.parseInt(value, 10) || 0;
}

/**
 * 1つの一覧の高さを、上限行の下端までに制限する
 *
 * 非表示の一覧は高さを測れないため、表示された時の測り直しに任せる。
 */
function applyListRowLimit(listEl, limit) {
  const rows = listEl.children;
  if (limit <= 0 || rows.length <= limit) {
    if (listEl.classList.contains("list-row-limited")) listEl.classList.remove("list-row-limited");
    listEl.style.maxHeight = "";
    return;
  }
  if (listEl.offsetParent === null) return;
  const lastRow = rows[limit - 1];
  const rowBottom = lastRow.getBoundingClientRect().bottom + Number.parseFloat(getComputedStyle(lastRow).marginBottom);
  const height = rowBottom - listEl.getBoundingClientRect().top + listEl.scrollTop;
  if (!listEl.classList.contains("list-row-limited")) listEl.classList.add("list-row-limited");
  listEl.style.maxHeight = `${Math.ceil(height)}px`;
}

function applyAllListRowLimits() {
  listRowLimitFrame = null;
  const limit = listRowLimit();
  document.querySelectorAll(LIST_ROW_LIMIT_SELECTORS.join(",")).forEach((el) => applyListRowLimit(el, limit));
}

function scheduleListRowLimits() {
  if (listRowLimitFrame !== null) return;
  listRowLimitFrame = requestAnimationFrame(applyAllListRowLimits);
}

function setupListRowLimit() {
  const root = document.getElementById("issue-view");
  if (!root) return;
  new MutationObserver(scheduleListRowLimits).observe(root, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["hidden", "class"],
  });
  window.addEventListener("resize", scheduleListRowLimits);
  scheduleListRowLimits();
}

setupListRowLimit();
