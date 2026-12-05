/**
 * Issueのクローズ確認項目
 *
 * MRの実行時にClaudeが出力した確認項目を、Issue内容のMR一覧の下にチェックボックス付きで表示する。
 * チェック状態はサーバーに保存し、全項目をチェックするまでIssueを閉じられない。
 */

const CLOSE_CHECK_SAVE_FAILED = "チェック状態の保存に失敗しました";

function closeChecksUrl(projectId, issueNumber) {
  return `/api/projects/${projectId}/issues/${issueNumber}/close-checks`;
}

/**
 * DB上のクローズ確認項目の取得（GitHubへは問い合わせない）
 */
async function fetchIssueCloseChecks(projectId, issueNumber) {
  const response = await fetch(closeChecksUrl(projectId, issueNumber));
  if (!response.ok) throw new Error(`クローズ確認項目の取得に失敗しました: ${response.status}`);
  return response.json();
}

function countUncheckedCloseChecks(checks) {
  return checks.filter((c) => !c.checked).length;
}

/**
 * MR数の集計に未チェックのクローズ確認項目数を加える
 */
function withCloseCheckCounts(counts, checks) {
  return { ...counts, unchecked_close_checks: countUncheckedCloseChecks(checks) };
}

/**
 * 表示中Issueのクローズ確認項目を描画する
 *
 * 項目が無い場合は欄ごと隠す。
 */
function renderCloseChecks() {
  const block = document.getElementById("close-check-block");
  const container = document.getElementById("close-check-container");
  if (!block || !container) return;
  block.hidden = currentCloseChecks.length === 0;
  container.innerHTML = `<ul class="close-checks">${currentCloseChecks.map(renderCloseCheckItem).join("")}</ul>`;
  const issueNumber = currentIssueNumber;
  container
    .querySelectorAll("input[type=checkbox]")
    .forEach((box) => box.addEventListener("change", () => onChangeCloseCheck(issueNumber, box)));
}

function renderCloseCheckItem(check) {
  return `<li><label>
    <input type="checkbox" data-check-id="${check.id}" ${check.checked ? "checked" : ""}>
    <span>${escapeHtml(check.text)}</span>
  </label></li>`;
}

/**
 * チェック状態を保存し、Issueの閉じるボタンに反映する
 *
 * 失敗時はチェックを戻して通知する。
 */
async function onChangeCloseCheck(issueNumber, box) {
  const checked = box.checked;
  const checkId = Number(box.dataset.checkId);
  box.disabled = true;
  try {
    const response = await fetch(`${closeChecksUrl(currentProjectId, issueNumber)}/${checkId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ checked }),
    });
    if (!response.ok) throw new Error(response.statusText);
    applyCloseCheckState(issueNumber, checkId, checked);
  } catch (error) {
    box.checked = !checked;
    alert(CLOSE_CHECK_SAVE_FAILED);
  } finally {
    box.disabled = false;
  }
}

function applyCloseCheckState(issueNumber, checkId, checked) {
  if (issueNumber !== currentIssueNumber) return;
  const check = currentCloseChecks.find((c) => c.id === checkId);
  if (check) check.checked = checked;
  updateIssueMrCounts(issueNumber, currentSubtasks);
  updateIssueToggleButton();
}
