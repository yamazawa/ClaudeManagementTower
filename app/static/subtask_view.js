/**
 * MR一覧・MR内容
 *
 * 選択中のIssueのMR一覧・MR内容を表示し、MRの状態に応じた操作を行う。
 */

// MR内容の添付の要素ID・表示中のMRの添付の部品
const MR_ATTACHMENT_IDS = attachmentElementIds("mr-attach");
let mrAttachmentForm = null;
// MR内容の音声入力の要素ID・音声入力の操作（MRをまたいで使い回す）
const MR_VOICE_IDS = { mic: "mr-voice-mic", status: "mr-voice-status" };
let mrVoiceControl = null;

/**
 * MR一覧の表示対象
 *
 * MRステータスフィルタの選択中は、選択中のいずれかのステータスのMRを表示する。
 */
function filterSubtasks(subtasks) {
  if (isMrStatusFilterActive()) return subtasks.filter((s) => selectedMrStatuses.has(mrStatus(s)));
  const states = SUBTASK_FILTER_STATES[document.getElementById("subtask-filter").value];
  return subtasks.filter((s) => states.includes(s.lifecycle_state));
}

function renderSubtaskList() {
  const container = document.getElementById("subtask-list-container");
  if (!container) return;
  const subtasks = filterSubtasks(currentSubtasks);
  container.innerHTML =
    subtasks.length === 0
      ? '<p class="empty">該当するMRはありません。</p>'
      : `<ul id="subtask-list-items">${subtasks.map(renderSubtaskRow).join("")}</ul>`;
  container.querySelectorAll(".subtask-row").forEach((row) => {
    row.addEventListener("click", () => selectSubtask(Number(row.dataset.subtaskId)));
    row.querySelector(".title-number").addEventListener("click", (e) => e.stopPropagation());
  });
  highlightSelectedSubtaskRow();
  updateIssueToggleButton();
  ensureSubtaskSelection(subtasks);
}

/**
 * 選択中のMRがMR一覧から外れた場合に、先頭のMRを選択し直す
 *
 * 選択中のMRが表示中の場合は選択し直さない。
 * 表示するMRが無い場合は、MR内容の表示を消してペインを閉じる。
 */
function ensureSubtaskSelection(visibleSubtasks) {
  if (visibleSubtasks.some((s) => s.id === currentSelectedSubtaskId)) return;
  const [first] = visibleSubtasks;
  if (first) selectSubtask(first.id);
  else clearSubtaskSelection();
}

/**
 * MRの選択を外し、MR未選択の表示に戻す
 *
 * 未選択のまま一覧を描画し直した場合は、MR内容を描画し直さない。
 */
function clearSubtaskSelection() {
  if (currentSelectedSubtaskId === null && !isSubtaskDetailShown()) return;
  currentSelectedSubtaskId = null;
  highlightSelectedSubtaskRow();
  renderSubtaskDetail(null);
}

function isSubtaskDetailShown() {
  return document.getElementById("subtask-actions") !== null;
}

/**
 * MR名の保存
 *
 * 編集対象はMR固有名のみ。保存後は命名規則に沿うため見出しを描画し直す。
 */
async function saveSubtaskTitle(subtaskId, suffix) {
  const { error } = await patchTitle(`/api/subtasks/${subtaskId}`, suffix);
  if (error) return error;
  await refreshSubtaskStates().catch(() => {});
  refreshSelectedSubtaskTitle();
  return null;
}

/**
 * 選択中MRの見出しタイトルを描画し直す
 *
 * 編集中（テキストボックス表示中）は描画し直さない。
 */
function refreshSelectedSubtaskTitle() {
  const titleEl = document.getElementById("subtask-title");
  const selected = currentSubtasks.find((s) => s.id === currentSelectedSubtaskId);
  if (!titleEl || !selected || titleEl.querySelector(".title-input")) return;
  titleEl.outerHTML = renderMrTitle(selected, { id: "subtask-title" });
  setupSubtaskTitleEditing(selected.id);
}

/**
 * MR一覧の1行
 *
 * Issue一覧と同様に番号リンク・1行省略のタイトル・状態を並べる。
 * リンクのクリックではMRを選択しない。
 */
function renderSubtaskRow(s) {
  return `
    <li class="subtask-row" data-subtask-id="${s.id}">
      ${renderSubtaskNumber(s)}
      ${renderMrTitle(s, { className: "subtask-row-title" })}
      ${renderSubtaskState(s)}
    </li>
  `;
}

/**
 * MRの表示ステータス
 *
 * 未解決のMRで実装ジョブが実行中の場合はResolvingとする。
 * ResolvedのMRがマージ待ち・マージ中の場合はMergingとする。
 * MergedのMRのリポジトリでデプロイ実行中の場合はDeployingとする。
 */
function mrStatus(s) {
  const isOpen = SUBTASK_FILTER_STATES.unresolved.includes(s.lifecycle_state);
  if (isOpen && isJobActive(s.latest_job)) return MR_STATUS.resolving;
  if (s.lifecycle_state === LIFECYCLE.resolved && isMergeActive(s.latest_merge)) return MR_STATUS.merging;
  if (s.lifecycle_state === LIFECYCLE.merged && s.deploying) return MR_STATUS.deploying;
  return s.lifecycle_state;
}

/**
 * MRの状態表示
 *
 * 一覧の行と詳細の見出しで共通に使う。
 * Resolving・Mergingはツールチップに意味（マージ待ちの場合はマージ待ち）を出す。
 * マージ失敗はResolvedのままの場合のみ併記し、ツールチップに理由を出す。
 * 状態ごとの色分け用に、状態名のクラスを付ける。
 */
function renderSubtaskState(s) {
  const status = mrStatus(s);
  const label = MR_STATUS_LABELS[status] || status;
  const merge = s.latest_merge;
  const showFailure = status === MR_STATUS.resolved && merge && merge.status === MERGE_STATUS.failed;
  const suffix = showFailure ? `（${MERGE_STATUS_LABELS[merge.status]}）` : "";
  const tooltipText = showFailure ? merge.error_message : mrStatusTooltip(status, merge);
  const tooltip = tooltipText ? ` title="${escapeAttr(tooltipText)}"` : "";
  const className = subtaskStateClassName(status, showFailure);
  return `<span class="${className}"${tooltip}>${label}${suffix}</span>`;
}

/**
 * MRの状態表示のクラス名
 *
 * マージ失敗を併記する場合は警告色のクラスを足す。
 */
function subtaskStateClassName(status, showFailure) {
  const classes = ["subtask-state", `state-${escapeAttr(status)}`];
  if (showFailure) classes.push("state-merge-failed");
  return classes.join(" ");
}

function mrStatusTooltip(status, merge) {
  if (status === MR_STATUS.merging) return MERGE_STATUS_LABELS[merge.status];
  return MR_STATUS_TOOLTIPS[status] || "";
}

function highlightSelectedSubtaskRow() {
  document
    .querySelectorAll(".subtask-row")
    .forEach((row) =>
      row.classList.toggle("active", Number(row.dataset.subtaskId) === currentSelectedSubtaskId)
    );
}

/* MR作成フォームの初期化

フォームはIssue切り替え後も使い回すため、入力値と状態表示を初期状態に戻す。
MR自動作成中は作成ボタンを無効のままにする。
*/
function resetSubtaskForm() {
  const form = document.getElementById("subtask-form");
  form.reset();
  form.title.value = nextDefaultMrSuffix();
  form.querySelector("button").disabled = false;
  document.getElementById("subtask-form-status").textContent = "";
  updateSubtaskFormPrefix();
}

/**
 * MR作成フォームの「Issue名ー」表示を更新する
 *
 * 省略表示時も区切り文字が残るよう、Issue名と区切り文字を別要素に設定する。
 */
function updateSubtaskFormPrefix() {
  const prefixEl = document.getElementById("subtask-form-prefix");
  document.getElementById("subtask-form-prefix-title").textContent = currentIssueTitle;
  document.getElementById("subtask-form-prefix-separator").textContent = MR_NAME_SEPARATOR;
  prefixEl.title = currentIssueTitle;
}

/**
 * MR作成フォームに初期入力するMR固有名
 *
 * ①から順に走査し、表示中IssueのMR名と重複しない最初の番号を返す。
 * サーバー側で空欄時に割り当てる連番（core/mr_naming.py）と合わせる。
 */
function nextDefaultMrSuffix() {
  const used = new Set(currentSubtasks.map((s) => s.title));
  let n = 1;
  while (used.has(`${currentIssueTitle}${MR_NAME_SEPARATOR}${numberLabel(n)}`)) n++;
  return numberLabel(n);
}

/**
 * 連番の表示文字列
 *
 * 丸数字が無い番号は半角数字にする。
 */
function numberLabel(n) {
  const range = CIRCLED_NUMBER_RANGES.find((r) => r.first <= n && n <= r.last);
  return range ? String.fromCodePoint(range.base + n - range.first) : String(n);
}

function selectSubtask(subtaskId) {
  currentSelectedSubtaskId = subtaskId;
  highlightSelectedSubtaskRow();
  const subtask = currentSubtasks.find((s) => s.id === subtaskId) || null;
  renderSubtaskDetail(subtask);
}

/**
 * MR見出しの種別表示
 *
 * PR作成前はリンクにせず「MR」のみ表示する。
 */
function renderSubtaskNumber(s) {
  return renderTitleNumber("MR", s.pr_url);
}

function renderSubtaskDetail(s) {
  const el = document.getElementById("subtask-detail-body");
  const heading = document.getElementById("subtask-heading");
  stopMrVoiceInput();
  if (!s) {
    mrAttachmentForm = null;
    heading.textContent = "MR";
    el.innerHTML = '<p class="empty">一覧からMRを選択してください。</p>';
    setSectionShown(SECTION_IDS.mr, false);
    return;
  }
  setSectionShown(SECTION_IDS.mr, true);

  heading.innerHTML =
    `${renderSubtaskNumber(s)}${renderMrTitle(s, { id: "subtask-title" })}${renderSubtaskState(s)}`;
  el.innerHTML = `
    <p id="subtask-title-status" class="title-status empty"></p>
    ${renderMrOriginHtml(s)}
    <div class="instruction-form">
      ${renderAttachmentFormHtml(MR_ATTACHMENT_IDS)}
      <textarea id="instruction-${s.id}" name="instruction" aria-label="指示内容" placeholder="Claudeへの指示内容を入力してください（添付ファイルはS1、S2などのIDで指定できます）">${escapeHtml(s.instruction)}</textarea>
      <div class="subtask-actions">
        <div id="subtask-actions" class="subtask-action-buttons" data-subtask-id="${s.id}"></div>
        ${renderVoiceMicButtonHtml(MR_VOICE_IDS.mic)}
      </div>
      ${renderVoiceStatusHtml(MR_VOICE_IDS.status)}
    </div>
    <p id="subtask-action-status" class="title-status empty"></p>
    <p class="job-status empty" data-subtask-id="${s.id}"></p>
    <section class="review-points" data-subtask-id="${s.id}" hidden></section>
    <iframe class="report-frame" sandbox="" data-subtask-id="${s.id}" hidden></iframe>
  `;

  bindDraft(document.getElementById(`instruction-${s.id}`), DRAFT_KINDS.mr, s.id);
  setupMrOriginLink(s);
  setupMrAttachmentForm(s.id);
  setupMrVoiceInput(s.id);
  renderSubtaskActions(s);
  setupSubtaskTitleEditing(s.id);

  restoreJobState(s);
}

/**
 * MRの作成元のCLIの対話へのリンク
 *
 * CLIタブの対話の中で作成したMRのみ表示する。
 */
function renderMrOriginHtml(s) {
  if (!s.cli_session) return "";
  return `
    <p class="cli-created-mrs mr-origin">
      <span class="cli-created-mrs-title">${CLI_VIEW_MESSAGES.originLabel}</span>
      <button type="button" id="mr-origin-cli" class="cli-created-mr-link" title="${escapeAttr(CLI_VIEW_MESSAGES.originTooltip)}">CLI ${escapeHtml(s.cli_session.title)}</button>
    </p>
  `;
}

function setupMrOriginLink(s) {
  document
    .getElementById("mr-origin-cli")
    ?.addEventListener("click", () => runBusyAction(() => openMrOriginCliSession(s.cli_session, s.id)));
}

/**
 * MR見出しのタイトル編集の初期化
 *
 * Issue名とMR固有名をそれぞれクリックして別々に編集する。
 * Issue名の編集はIssue名の変更（紐づくMR名の書き換えを含む）とする。
 * 命名規則に沿わない場合は全体をクリックしてMR固有名を編集する。
 */
function setupSubtaskTitleEditing(subtaskId) {
  const titleEl = document.getElementById("subtask-title");
  const statusEl = document.getElementById("subtask-title-status");
  const issueEl = titleEl.querySelector(".mr-title-issue");
  const suffixEl = titleEl.querySelector(".mr-title-suffix, .mr-title-whole");
  const issueNumber = currentIssueNumber;
  if (issueEl) makeTitleEditable(issueEl, statusEl, (title) => saveIssueTitle(issueNumber, title));
  makeTitleEditable(suffixEl, statusEl, (title) => saveSubtaskTitle(subtaskId, title));
}

function restoreJobState(s) {
  const job = s.latest_job;
  if (!job) {
    return;
  }

  const statusEl = document.querySelector(`.job-status[data-subtask-id="${s.id}"]`);
  renderJobStatus(statusEl, job);

  if (isJobActive(job)) {
    pollJob(job.id, s.id);
    return;
  }

  if (job.status === JOB_STATUS.succeeded && job.has_report) {
    showReport(job.id, s.id);
  }
}

async function pollSubtaskStates() {
  try {
    if (!document.hidden) {
      await Promise.all([refreshSubtaskStates(), refreshIssueListMrCounts()]);
    }
  } catch (error) {
    // サーバー再起動中などで取得に失敗しても自動更新を継続する
  }
  setTimeout(pollSubtaskStates, SUBTASK_POLL_MS);
}

/**
 * 表示中IssueのMR一覧の状態を再取得して反映する
 *
 * 変化があった場合のみ、一覧と詳細ペインの状態表示を更新する。
 * 入力中の指示内容などを消さないよう、詳細ペイン全体は再描画しない。
 */
async function refreshSubtaskStates() {
  const projectId = currentProjectId;
  const issueNumber = currentIssueNumber;
  if (projectId === null || issueNumber === null) return;
  const subtasks = await fetchIssueSubtasks(projectId, issueNumber);
  if (projectId !== currentProjectId || issueNumber !== currentIssueNumber) return;
  if (JSON.stringify(subtasks) === JSON.stringify(currentSubtasks)) return;

  currentSubtasks = subtasks;
  renderSubtaskList();
  updateIssueMrCounts(issueNumber, subtasks);
  refreshSelectedSubtaskState();
}

/**
 * 選択中MRの状態表示を更新する
 *
 * 見出しの番号・状態と操作ボタンのみ差し替える。
 */
function refreshSelectedSubtaskState() {
  const selected = currentSubtasks.find((s) => s.id === currentSelectedSubtaskId);
  if (!selected) return;
  const stateEl = document.querySelector("#subtask-heading .subtask-state");
  if (stateEl) stateEl.outerHTML = renderSubtaskState(selected);
  const numberEl = document.querySelector("#subtask-heading .title-number");
  if (numberEl) numberEl.outerHTML = renderSubtaskNumber(selected);
  renderSubtaskActions(selected);
}

function isJobActive(job) {
  return !!job && ACTIVE_JOB_STATUSES.includes(job.status);
}

/**
 * 実装ジョブの状態表示
 *
 * 状態を日本語で表示し、状態ごとの見た目のクラスを付ける。
 * 失敗理由がある場合は状態の下に表示し、ツールチップに全文を出す。
 */
function renderJobStatus(statusEl, job) {
  const label = JOB_STATUS_LABELS[job.status] || job.status;
  setJobStatusText(statusEl, `${JOB_STATUS_PREFIX}${label}`, JOB_STATUS_CLASSES[job.status]);
  if (JOB_STATUS_CLASSES[job.status] !== JOB_STATUS_CLASS.warning || !job.error_message) return;
  const errorEl = document.createElement("span");
  errorEl.className = JOB_STATUS_ERROR_CLASS;
  errorEl.textContent = job.error_message;
  errorEl.title = job.error_message;
  statusEl.appendChild(errorEl);
}

/**
 * ジョブ状態欄の文言と見た目を差し替える
 *
 * 見た目のクラスを指定しない場合は補足の文言として薄く表示する。
 */
function setJobStatusText(statusEl, text, statusClass = null) {
  statusEl.classList.remove(...Object.values(JOB_STATUS_CLASS));
  if (statusClass) statusEl.classList.add(statusClass);
  statusEl.classList.toggle("empty", !statusClass);
  statusEl.textContent = text;
}

/**
 * MRの操作ボタンを状態に応じて描画する
 *
 * 操作中・実装の実行中は全ボタンを無効化する。
 * 実装できない状態では指示内容を読み取り専用にし、音声入力を止める。
 */
function renderSubtaskActions(s) {
  const container = document.getElementById("subtask-actions");
  if (!container || Number(container.dataset.subtaskId) !== s.id) return;
  const actions = SUBTASK_ACTIONS[s.lifecycle_state] || [];
  const busy = busySubtaskIds.has(s.id) || isJobActive(s.latest_job) || isMergeActive(s.latest_merge);
  container.innerHTML = actions.map((a) => renderSubtaskActionButton(a, busy)).join("");
  container
    .querySelectorAll("button")
    .forEach((b) => b.addEventListener("click", () => onClickSubtaskAction(s.id, b.dataset.action)));
  const editable = actions.some((a) => a.action === "execute");
  const textarea = document.getElementById(`instruction-${s.id}`);
  if (textarea) textarea.readOnly = !editable;
  mrAttachmentForm?.setDisabled(!editable || busy);
  setVoiceInputControlEnabled(mrVoiceControl, editable);
}

/**
 * MR内容の指示入力欄の音声入力の初期化
 *
 * マイクボタンは実行ボタン等の並びの外に置き、操作ボタンの描画し直しで消えないようにする。
 * 読み上げは行わない。
 */
function setupMrVoiceInput(subtaskId) {
  mrVoiceControl ??= createVoiceInputControl({ ids: MR_VOICE_IDS });
  setupVoiceInputControl(mrVoiceControl, document.getElementById(`instruction-${subtaskId}`));
}

/**
 * MR内容の聞き取りを止める（MRの切り替え・Issueタブから離れる時）
 */
function stopMrVoiceInput() {
  stopVoiceInputControl(mrVoiceControl);
}

/**
 * MR内容の添付ボタン・添付ファイル一覧の初期化
 *
 * 添付ファイルはMRのworktreeに保存する。
 * 指示内容の入力欄への画像の貼り付けも添付する。
 */
function setupMrAttachmentForm(subtaskId) {
  mrAttachmentForm = setupAttachmentForm({
    apiUrl: `/api/subtasks/${subtaskId}/attachments`,
    ids: MR_ATTACHMENT_IDS,
    pasteTarget: document.getElementById(`instruction-${subtaskId}`),
  });
}

function renderSubtaskActionButton(action, disabled) {
  const classes = ["subtask-action-button", action.primary ? "primary" : ""].filter(Boolean).join(" ");
  return (
    `<button type="button" class="${classes}" data-action="${action.action}"` +
    `${disabled ? " disabled" : ""}>${action.label}</button>`
  );
}

function setSubtaskBusy(subtaskId, busy) {
  if (busy) busySubtaskIds.add(subtaskId);
  else busySubtaskIds.delete(subtaskId);
  refreshSelectedSubtaskState();
}

async function onClickSubtaskAction(subtaskId, action) {
  const subtask = currentSubtasks.find((s) => s.id === subtaskId);
  if (!subtask) return;
  if (action === "execute") {
    await executeSubtask(subtask);
    return;
  }
  await runSubtaskStateAction(subtask, SUBTASK_STATE_ACTIONS[action]);
}

/**
 * Cancel・ReOpen・Mergeの実行
 *
 * 成功時はサーバーが返した状態を反映し、一覧とIssueのMR数も更新する。
 * 要求の応答待ちの間は更新中を表示する。
 */
async function runSubtaskStateAction(subtask, def) {
  if (!confirm(`MR「${subtask.title}」${def.confirm}`)) return;
  const statusEl = document.getElementById("subtask-action-status");
  setSubtaskBusy(subtask.id, true);
  statusEl.textContent = def.progress;
  const { body, error } = await runBusyAction(() => postAction(`/api/subtasks/${subtask.id}/${def.path}`));
  const latest = currentSubtasks.find((s) => s.id === subtask.id);
  if (!error && latest) latest.lifecycle_state = body.lifecycle_state;
  if (!error && latest && body.latest_merge) latest.latest_merge = body.latest_merge;
  if (!error && body.latest_merge) refreshMrStatuses().catch(() => {});
  busySubtaskIds.delete(subtask.id);
  updateIssueMrCounts(currentIssueNumber, currentSubtasks);
  renderSubtaskList();
  refreshSelectedSubtaskState();
  if (statusEl.isConnected) statusEl.textContent = error ? `失敗しました: ${error}` : def.done;
}
