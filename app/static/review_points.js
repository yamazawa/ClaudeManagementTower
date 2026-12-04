/**
 * 実行レポートのレビュー時の確認項目
 *
 * レポートはスクリプト不可のiframeで表示するため、確認項目はレポートの外（先頭）に描画する。
 * チェック状態はサーバーに保存し、Issueを閉じる時の確認に使う。
 */

const REVIEW_POINTS_HEADING = "レビュー時の確認ポイント";
const REVIEW_POINT_SAVE_FAILED = "チェック状態の保存に失敗しました";
const UNCHECKED_REVIEW_POINTS_WARNING = (count) =>
  `MRに未チェックの確認項目が${count}件あります。`;

function reviewPointsUrl(jobId) {
  return `/api/jobs/${jobId}/review-points`;
}

async function fetchReviewPoints(jobId) {
  const response = await fetch(reviewPointsUrl(jobId));
  return response.ok ? response.json() : [];
}

/**
 * 確認項目を取得してチェックボックス付きで描画する
 *
 * 項目が無い場合は欄ごと隠す。
 */
async function showReviewPoints(jobId, subtaskId) {
  const container = document.querySelector(`.review-points[data-subtask-id="${subtaskId}"]`);
  if (!container) return;
  const points = await fetchReviewPoints(jobId);
  container.hidden = points.length === 0;
  container.innerHTML = renderReviewPointsHtml(points);
  container
    .querySelectorAll("input[type=checkbox]")
    .forEach((box) => box.addEventListener("change", () => onChangeReviewPoint(jobId, box)));
}

function renderReviewPointsHtml(points) {
  const items = points
    .map(
      (p) => `<li><label>
        <input type="checkbox" data-point-id="${p.id}" ${p.checked ? "checked" : ""}>
        <span>${escapeHtml(p.text)}</span>
      </label></li>`
    )
    .join("");
  return `<h3>${REVIEW_POINTS_HEADING}</h3><ul>${items}</ul>`;
}

/**
 * チェック状態を保存する（失敗時はチェックを戻して通知する）
 */
async function onChangeReviewPoint(jobId, box) {
  const checked = box.checked;
  box.disabled = true;
  try {
    const response = await fetch(`${reviewPointsUrl(jobId)}/${box.dataset.pointId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ checked }),
    });
    if (!response.ok) throw new Error(response.statusText);
  } catch (error) {
    box.checked = !checked;
    alert(REVIEW_POINT_SAVE_FAILED);
  } finally {
    box.disabled = false;
  }
}

/**
 * Issueを閉じる前の確認文に添える、未チェックの確認項目の警告文を返す
 *
 * 取得に失敗した場合は警告なしとする（クローズ自体はサーバー側の条件で判定する）。
 */
async function fetchUncheckedReviewPointsWarning(projectId, issueNumber) {
  try {
    const response = await fetch(
      `/api/projects/${projectId}/issues/${issueNumber}/unchecked-review-points`
    );
    if (!response.ok) return "";
    const { count } = await response.json();
    return count > 0 ? UNCHECKED_REVIEW_POINTS_WARNING(count) : "";
  } catch (error) {
    return "";
  }
}
