/**
 * 音声入力の置き換え辞書（CLIタブ・MR内容で共通）
 *
 * 聞き取りの誤変換の文字列を、辞書の正しい文字列に置き換える。
 * 置き換えは文字列の単純な一致で行い、英字の大文字小文字は区別しない。
 * 同じ位置では誤変換の文字列が長い組を優先し、置き換え後の文字列は再度置き換えない。
 * 辞書は最初の表示時にサーバーから取得してキャッシュし、管理ダイアログで編集したら取り直す。
 */

const VOICE_DICTIONARY_API_URL = "/api/voice-dictionary";

const VOICE_DICTIONARY_MESSAGES = {
  button: "辞書",
  buttonTitle: "音声入力の置き換え辞書を開く（誤変換の文字列を正しい文字列に置き換えます）",
  save: "保存",
  delete: "削除",
  empty: "登録された組はありません",
  loadFailed: "辞書を取得できませんでした",
  saved: "保存しました",
  added: "追加しました",
  deleted: "削除しました",
  failed: (error) => `失敗しました: ${error}`,
  confirmDelete: (wrong) => `「${wrong}」の組を削除しますか？`,
  connectFailed: "サーバーに接続できませんでした",
};

// 管理ダイアログの要素ID
const VOICE_DICTIONARY_IDS = {
  dialog: "voice-dictionary-dialog",
  list: "voice-dictionary-list",
  newWrong: "voice-dictionary-new-wrong",
  newCorrect: "voice-dictionary-new-correct",
  add: "voice-dictionary-add",
  close: "voice-dictionary-close",
  status: "voice-dictionary-status",
};

// 入力欄の最大文字数（core/voice_dictionary.pyのVOICE_DICTIONARY_TEXT_MAX_LENGTHと合わせる）
const VOICE_DICTIONARY_TEXT_MAX_LENGTH = 200;

// キャッシュした辞書（組の一覧と、置き換えに使う照合の準備）
let voiceDictionary = buildVoiceDictionary([]);
// 取得中・取得済みの処理（最初の表示時に1回だけ取得するため）
let voiceDictionaryLoading = null;
// 管理ダイアログの操作を繋いだか
let voiceDictionaryDialogReady = false;

/**
 * 文を辞書で置き換える
 *
 * dictionaryを省略した場合はキャッシュした辞書を使う。
 */
function applyVoiceDictionary(text, dictionary = voiceDictionary) {
  if (!text || !dictionary.pattern) return text;
  return text.replace(dictionary.pattern, (match) => dictionary.corrects.get(match.toLowerCase()) ?? match);
}

/**
 * 組の一覧から置き換えの照合を準備する
 *
 * 誤変換の文字列が長い順に並べた正規表現で、同じ位置では長い組を優先させる。
 */
function buildVoiceDictionary(entries) {
  const sorted = entries.filter((e) => e.wrong).sort((a, b) => b.wrong.length - a.wrong.length);
  const corrects = new Map(sorted.map((e) => [e.wrong.toLowerCase(), e.correct]));
  const source = sorted.map((e) => escapeVoiceDictionaryRegExp(e.wrong)).join("|");
  return { entries, corrects, pattern: source ? new RegExp(source, "giu") : null };
}

function escapeVoiceDictionaryRegExp(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * 辞書をサーバーから取得してキャッシュする
 *
 * 取得済みなら取り直さない（force指定時は取り直す）。
 * 取得に失敗した場合は前の辞書のままにする。
 */
function loadVoiceDictionary({ force = false } = {}) {
  if (voiceDictionaryLoading && !force) return voiceDictionaryLoading;
  voiceDictionaryLoading = fetchVoiceDictionaryEntries().then((entries) => {
    if (entries) voiceDictionary = buildVoiceDictionary(entries);
    else voiceDictionaryLoading = null;
    return Boolean(entries);
  });
  return voiceDictionaryLoading;
}

async function fetchVoiceDictionaryEntries() {
  try {
    const response = await fetch(VOICE_DICTIONARY_API_URL);
    return response.ok ? (await response.json()).entries : null;
  } catch (error) {
    return null;
  }
}

/**
 * マイクボタンの隣に置く、管理ダイアログを開くボタン
 */
function renderVoiceDictionaryButtonHtml(id) {
  return `<button type="button" id="${id}" class="subtask-action-button voice-dictionary-button" title="${VOICE_DICTIONARY_MESSAGES.buttonTitle}">${VOICE_DICTIONARY_MESSAGES.button}</button>`;
}

/**
 * 管理ダイアログを開く
 *
 * 開くたびにサーバーから取り直して一覧を表示する。
 */
async function openVoiceDictionaryDialog() {
  setupVoiceDictionaryDialog();
  setVoiceDictionaryStatus("");
  document.getElementById(VOICE_DICTIONARY_IDS.dialog).showModal();
  await refreshVoiceDictionaryList();
}

function setupVoiceDictionaryDialog() {
  if (voiceDictionaryDialogReady) return;
  voiceDictionaryDialogReady = true;
  const dialog = document.getElementById(VOICE_DICTIONARY_IDS.dialog);
  document.getElementById(VOICE_DICTIONARY_IDS.close).addEventListener("click", () => dialog.close());
  document.getElementById(VOICE_DICTIONARY_IDS.add).addEventListener("click", onAddVoiceDictionaryEntry);
  const list = document.getElementById(VOICE_DICTIONARY_IDS.list);
  list.addEventListener("click", onClickVoiceDictionaryList);
  dialog.addEventListener("keydown", onKeydownVoiceDictionaryDialog);
  for (const key of ["newWrong", "newCorrect"]) {
    document.getElementById(VOICE_DICTIONARY_IDS[key]).maxLength = VOICE_DICTIONARY_TEXT_MAX_LENGTH;
  }
}

/**
 * 辞書を取り直して一覧を表示し直す
 */
async function refreshVoiceDictionaryList() {
  const loaded = await loadVoiceDictionary({ force: true });
  if (!loaded) setVoiceDictionaryStatus(VOICE_DICTIONARY_MESSAGES.loadFailed);
  const list = document.getElementById(VOICE_DICTIONARY_IDS.list);
  const entries = voiceDictionary.entries;
  list.innerHTML = entries.length
    ? entries.map(renderVoiceDictionaryRowHtml).join("")
    : `<tr><td colspan="3" class="voice-dictionary-empty">${VOICE_DICTIONARY_MESSAGES.empty}</td></tr>`;
}

function renderVoiceDictionaryRowHtml(entry) {
  const input = (field, value) =>
    `<input type="text" data-field="${field}" maxlength="${VOICE_DICTIONARY_TEXT_MAX_LENGTH}" value="${escapeAttr(value)}" />`;
  return `<tr data-id="${entry.id}">
    <td>${input("wrong", entry.wrong)}</td>
    <td>${input("correct", entry.correct)}</td>
    <td class="voice-dictionary-row-actions">
      <button type="button" class="subtask-action-button" data-action="save">${VOICE_DICTIONARY_MESSAGES.save}</button>
      <button type="button" class="subtask-action-button" data-action="delete">${VOICE_DICTIONARY_MESSAGES.delete}</button>
    </td>
  </tr>`;
}

function onClickVoiceDictionaryList(event) {
  const button = event.target.closest("button[data-action]");
  const row = button?.closest("tr[data-id]");
  if (!row) return;
  if (button.dataset.action === "save") saveVoiceDictionaryRow(row);
  else deleteVoiceDictionaryRow(row);
}

/**
 * 入力欄でEnterを押したら、その行の保存（追加欄なら追加）を行う
 *
 * 日本語変換の確定のEnterは除く。
 */
function onKeydownVoiceDictionaryDialog(event) {
  if (event.key !== "Enter" || event.isComposing || event.target.tagName !== "INPUT") return;
  event.preventDefault();
  const row = event.target.closest("tr[data-id]");
  if (row) saveVoiceDictionaryRow(row);
  else onAddVoiceDictionaryEntry();
}

async function onAddVoiceDictionaryEntry() {
  const wrong = document.getElementById(VOICE_DICTIONARY_IDS.newWrong);
  const correct = document.getElementById(VOICE_DICTIONARY_IDS.newCorrect);
  const ok = await runVoiceDictionaryChange(
    "POST",
    VOICE_DICTIONARY_API_URL,
    { wrong: wrong.value, correct: correct.value },
    VOICE_DICTIONARY_MESSAGES.added,
  );
  if (!ok) return;
  wrong.value = "";
  correct.value = "";
  wrong.focus();
}

function saveVoiceDictionaryRow(row) {
  const value = (field) => row.querySelector(`input[data-field="${field}"]`).value;
  const payload = { wrong: value("wrong"), correct: value("correct") };
  return runVoiceDictionaryChange("PUT", voiceDictionaryEntryUrl(row), payload, VOICE_DICTIONARY_MESSAGES.saved);
}

function deleteVoiceDictionaryRow(row) {
  const wrong = row.querySelector('input[data-field="wrong"]').value;
  if (!confirm(VOICE_DICTIONARY_MESSAGES.confirmDelete(wrong))) return;
  return runVoiceDictionaryChange("DELETE", voiceDictionaryEntryUrl(row), null, VOICE_DICTIONARY_MESSAGES.deleted);
}

function voiceDictionaryEntryUrl(row) {
  return `${VOICE_DICTIONARY_API_URL}/${row.dataset.id}`;
}

/**
 * 辞書を変更し、成功したら辞書を取り直して一覧を表示し直す
 *
 * 失敗した場合は一覧を表示し直さず、入力中の内容を残して失敗内容を表示する。
 */
async function runVoiceDictionaryChange(method, url, payload, doneText) {
  const { error } = await requestVoiceDictionary(method, url, payload);
  if (error) {
    setVoiceDictionaryStatus(VOICE_DICTIONARY_MESSAGES.failed(error));
    return false;
  }
  await refreshVoiceDictionaryList();
  setVoiceDictionaryStatus(doneText);
  return true;
}

async function requestVoiceDictionary(method, url, payload) {
  const init = { method };
  if (payload) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(payload);
  }
  const response = await fetch(url, init).catch(() => null);
  if (!response) return { error: VOICE_DICTIONARY_MESSAGES.connectFailed };
  const body = await response.json().catch(() => ({}));
  return response.ok ? { body } : { error: formatVoiceDictionaryError(body.detail) || response.statusText };
}

/**
 * エラーの詳細を文言にする（入力チェックの失敗は詳細が一覧で返る）
 */
function formatVoiceDictionaryError(detail) {
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join("\n");
  return detail;
}

function setVoiceDictionaryStatus(text) {
  document.getElementById(VOICE_DICTIONARY_IDS.status).textContent = text;
}
