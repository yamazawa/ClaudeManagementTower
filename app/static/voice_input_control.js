/**
 * 指示入力欄の音声入力の操作（CLIタブ・MR内容で共通）
 *
 * 聞き取りの部品（voice_input.js）を、マイクボタン・状態表示・入力欄に繋ぐ。
 * マイクボタンを押すと聞き取りを始め、もう一度押すと止める。
 * 確定した文は入力欄のカーソル位置（未操作なら末尾）に追記し、自動では送信しない。
 * 確定した文・途中結果は、置き換え辞書（voice_dictionary.js）で直してから表示する。
 * マイクボタンの隣の「辞書」ボタンで、置き換え辞書の管理ダイアログを開く。
 *
 * 追記した文は追記位置とともに記録し、送信・実行時などに手で直されているかを比べる（voice_correction.js）。
 * 直した箇所があれば、送信・実行は止めずに、入力欄の近くに辞書への追加を提案する。
 */

const VOICE_INPUT_CONTROL_MESSAGES = {
  mic: "音声入力",
  micListening: "聞き取り停止",
  micTitle: "音声で指示を入力する（もう一度押すと停止。自動では送信しません）",
  listening: "聞き取り中...（話した内容は入力欄に追記されます）",
  interim: (text) => `聞き取り中: ${text}`,
  suggest: (wrong, correct) => `『${wrong}』→『${correct}』を辞書に追加しますか`,
  suggestAdd: "追加",
  suggestIgnore: "無視",
  suggestIgnoreTitle: "この組は今後提案しません",
  suggestAdded: (wrong, correct) => `『${wrong}』→『${correct}』を辞書に追加しました`,
  suggestFailed: (error) => `追加できませんでした: ${error}`,
};

// 聞き取り中のマイクボタンのクラス
const VOICE_INPUT_CONTROL_LISTENING_CLASS = "listening";
// 辞書ボタンの要素IDの接尾辞（マイクボタンの要素IDに付ける）
const VOICE_INPUT_CONTROL_DICTIONARY_ID_SUFFIX = "-dictionary";
// 辞書への追加の提案の表示先の要素IDの接尾辞（状態表示の要素IDに付ける）
const VOICE_INPUT_CONTROL_SUGGESTIONS_ID_SUFFIX = "-corrections";
// 同時に表示する提案の最大数（超えたら古い提案から消す）
const VOICE_INPUT_CONTROL_MAX_SUGGESTIONS = 3;
// 「無視」した組の保存先と、保存する最大数（超えたら古い組から忘れる）
const VOICE_INPUT_CONTROL_IGNORED_STORAGE_KEY = "claudeTower.voice.ignoredCorrections";
const VOICE_INPUT_CONTROL_IGNORED_MAX = 200;

/**
 * 操作ボタンの並びに置くマイクボタンと、その隣の辞書ボタン
 */
function renderVoiceMicButtonHtml(id) {
  return (
    `<button type="button" id="${id}" class="subtask-action-button voice-mic" aria-pressed="false">${VOICE_INPUT_CONTROL_MESSAGES.mic}</button>` +
    renderVoiceDictionaryButtonHtml(voiceDictionaryButtonId(id))
  );
}

function voiceDictionaryButtonId(micId) {
  return `${micId}${VOICE_INPUT_CONTROL_DICTIONARY_ID_SUFFIX}`;
}

/**
 * 聞き取り中の文言・エラーを出す状態表示
 */
function renderVoiceStatusHtml(id) {
  return (
    `<p id="${id}" class="title-status voice-status empty" role="status"></p>` +
    `<div id="${voiceSuggestionsId(id)}" class="voice-corrections" hidden></div>`
  );
}

function voiceSuggestionsId(statusId) {
  return `${statusId}${VOICE_INPUT_CONTROL_SUGGESTIONS_ID_SUFFIX}`;
}

/**
 * 音声入力の操作を作る
 *
 * optionsで以下を受け取る。
 * - ids：マイクボタン（mic）・状態表示（status）の要素ID
 * - onBeforeStart()：聞き取りを始める直前の処理（省略可）
 * - pausedText：一時停止中の状態表示の文言（省略可）
 * - proposeOnBlur：入力欄から離れた時（下書きの保存時）にも手直しを確認するか（省略時はしない）
 * 表示し直すたびにsetupVoiceInputControlで入力欄・マイクボタンを繋ぎ直す。
 */
function createVoiceInputControl(options) {
  const control = { ids: options.ids, options, textarea: null, tracking: null, suggestions: [], suggestionNote: "" };
  control.input = createVoiceInput({
    onFinal: (text) => insertVoiceInputTextTracked(control, applyVoiceDictionary(text)),
    onInterim: (text) => showVoiceInputControlInterim(control, applyVoiceDictionary(text)),
    onListeningChange: (listening) => renderVoiceInputControlMic(control, listening),
    onError: (message) => setVoiceInputControlStatus(control, message),
  });
  return control;
}

/**
 * 表示した入力欄・マイクボタンを繋ぐ
 *
 * 前の入力欄の聞き取りは止める。
 * 使えないブラウザではマイクボタンを無効にし、理由をtitleで示す。
 * 置き換え辞書は未取得なら取得する。
 * 入力欄が変わったら、手直しの確認のための記録を捨てる（表示中の提案は残して表示し直す）。
 */
function setupVoiceInputControl(control, textarea) {
  stopVoiceInputControl(control);
  if (control.textarea !== textarea) control.tracking = null;
  control.textarea = textarea;
  textarea.addEventListener("focus", () => (textarea.dataset.voiceCaret = "true"));
  if (control.options.proposeOnBlur) textarea.addEventListener("blur", () => proposeVoiceInputCorrections(control));
  document.getElementById(voiceSuggestionsId(control.ids.status))?.addEventListener("click", (event) =>
    onClickVoiceSuggestions(control, event),
  );
  renderVoiceSuggestions(control);
  const mic = document.getElementById(control.ids.mic);
  mic.title = control.input.supported ? VOICE_INPUT_CONTROL_MESSAGES.micTitle : control.input.unsupportedReason;
  mic.disabled = !control.input.supported;
  mic.addEventListener("click", () => toggleVoiceInputControl(control));
  document
    .getElementById(voiceDictionaryButtonId(control.ids.mic))
    ?.addEventListener("click", () => onClickVoiceInputControlDictionary(control));
  loadVoiceDictionary();
}

/**
 * 辞書ボタンで管理ダイアログを開く
 *
 * ダイアログの操作中に入力欄へ追記しないよう、聞き取りは止める。
 */
function onClickVoiceInputControlDictionary(control) {
  stopVoiceInputControl(control);
  openVoiceDictionaryDialog();
}

/**
 * 聞き取りを止める（表示の切り替え・非表示時）
 *
 * 認識中の文は捨てる。
 * 入力欄との繋がりは残し、同じ入力欄を表示し直した時にそのままマイクボタンで再開できるようにする。
 */
function stopVoiceInputControl(control) {
  control?.input.stop(true);
}

/**
 * 入力できるかに合わせてマイクボタンの可否を切り替える
 *
 * 入力できない時は聞き取りを止める。
 */
function setVoiceInputControlEnabled(control, enabled) {
  const mic = document.getElementById(control?.ids.mic);
  if (!control || !mic) return;
  if (!enabled) control.input.stop(true);
  mic.disabled = !enabled || !control.input.supported;
}

function toggleVoiceInputControl(control) {
  if (control.input.listening) {
    control.input.stop();
    return;
  }
  control.options.onBeforeStart?.();
  control.input.start();
}

/**
 * 確定した文を入力欄に追記する
 *
 * 入力欄を操作済みならカーソル位置に、未操作なら末尾に追記する。
 * 下書きの保存はinputイベントで行われるため、イベントを発火する。
 * 追記した場合は、置き換えた範囲（追記前のstart〜end）を返す。追記しなかった場合はnullを返す。
 */
function insertVoiceInputText(input, text) {
  if (!input || !input.isConnected || input.readOnly) return null;
  const useCaret = input.dataset.voiceCaret === "true";
  const start = useCaret ? input.selectionStart : input.value.length;
  const end = useCaret ? input.selectionEnd : input.value.length;
  input.setRangeText(text, start, end, "end");
  input.dataset.voiceCaret = "true";
  input.dispatchEvent(new Event("input", { bubbles: true }));
  return { start, end };
}

/**
 * 確定した文を入力欄に追記し、追記した位置を記録する
 *
 * 前回の記録以降に手で直した内容は、追記の前に候補として取り出して保留し（送信・実行時に提案する）、
 * 直した後の文を以降の比較の基準にする。
 */
function insertVoiceInputTextTracked(control, text) {
  const input = control.textarea;
  if (!text || !input || !input.isConnected || input.readOnly) return;
  const tracking = control.tracking ?? { base: input.value, segments: [], pending: [] };
  tracking.pending = mergeVoiceCorrectionSuggestions(tracking.pending, advanceVoiceInputTracking(tracking, input.value), Infinity);
  const range = insertVoiceInputText(input, text);
  const end = range.start + text.length;
  const inserted = [{ oldStart: range.start, oldEnd: range.end, newStart: range.start, newEnd: end }];
  tracking.segments = normalizeVoiceSegments([...remapVoiceSegments(inserted, tracking.segments), { start: range.start, end }]);
  tracking.base = input.value;
  control.tracking = tracking;
}

/**
 * 記録の基準から現在の内容までに手で直された箇所を取り出し、基準を現在の内容に進める
 *
 * 音声入力の範囲は現在の位置に写す。基準を進めるため、同じ手直しを再び取り出さない。
 */
function advanceVoiceInputTracking(tracking, current) {
  const hunks = diffVoiceText(tracking.base, current);
  const found = findVoiceCorrections(tracking.base, current, hunks, tracking.segments);
  tracking.segments = remapVoiceSegments(hunks, tracking.segments);
  tracking.base = current;
  return found;
}

/**
 * 音声入力で追記した文のうち、手で直された箇所を候補として取り出す
 *
 * 音声入力の合間に直して保留していた候補も合わせて返す。
 */
function collectVoiceInputCorrections(control) {
  const tracking = control.tracking;
  const input = control.textarea;
  if (!tracking || !input) return [];
  const found = mergeVoiceCorrectionSuggestions(tracking.pending, advanceVoiceInputTracking(tracking, input.value), Infinity);
  tracking.pending = [];
  return found;
}

/**
 * 手で直された箇所を確認し、辞書への追加を提案する（送信・実行・保存の時に呼ぶ）
 *
 * 辞書に登録済み・無視した組は提案しない。送信・実行の処理は止めない（同期的に表示だけ行う）。
 */
function proposeVoiceInputCorrections(control) {
  if (!control) return;
  const found = filterVoiceCorrections(
    collectVoiceInputCorrections(control),
    voiceDictionary.entries,
    loadVoiceIgnoredCorrections(),
  );
  if (!found.length) return;
  control.suggestions = mergeVoiceCorrectionSuggestions(control.suggestions, found, VOICE_INPUT_CONTROL_MAX_SUGGESTIONS);
  control.suggestionNote = "";
  renderVoiceSuggestions(control);
}

/**
 * 手直しの確認のための記録を捨てる（送信して入力欄を空にした時など）
 */
function resetVoiceInputCorrections(control) {
  if (control) control.tracking = null;
}

function renderVoiceSuggestions(control) {
  const container = document.getElementById(voiceSuggestionsId(control.ids.status));
  if (!container) return;
  const items = control.suggestions.map((s, index) => renderVoiceSuggestionHtml(s, index));
  if (control.suggestionNote) items.push(`<p class="voice-correction-note">${escapeHtml(control.suggestionNote)}</p>`);
  container.innerHTML = items.join("");
  container.hidden = items.length === 0;
}

function renderVoiceSuggestionHtml(suggestion, index) {
  const m = VOICE_INPUT_CONTROL_MESSAGES;
  const disabled = suggestion.busy ? " disabled" : "";
  const error = suggestion.error ? `<span class="voice-correction-error">${escapeHtml(suggestion.error)}</span>` : "";
  return `<div class="voice-correction" data-index="${index}">
    <span class="voice-correction-text">${escapeHtml(m.suggest(suggestion.wrong, suggestion.correct))}</span>
    <button type="button" class="subtask-action-button" data-action="add"${disabled}>${m.suggestAdd}</button>
    <button type="button" class="subtask-action-button" data-action="ignore" title="${m.suggestIgnoreTitle}"${disabled}>${m.suggestIgnore}</button>
    ${error}
  </div>`;
}

function onClickVoiceSuggestions(control, event) {
  const button = event.target.closest("button[data-action]");
  const item = button?.closest(".voice-correction[data-index]");
  const suggestion = item && control.suggestions[Number(item.dataset.index)];
  if (!suggestion) return;
  if (button.dataset.action === "add") addVoiceSuggestion(control, suggestion);
  else ignoreVoiceSuggestion(control, suggestion);
}

/**
 * 提案の組を辞書に追加する
 *
 * 成功したら提案を消して辞書を取り直す。失敗したら提案を残し、理由を表示する。
 */
async function addVoiceSuggestion(control, suggestion) {
  if (suggestion.busy) return;
  suggestion.busy = true;
  suggestion.error = "";
  renderVoiceSuggestions(control);
  const payload = { wrong: suggestion.wrong, correct: suggestion.correct };
  const { error } = await requestVoiceDictionary("POST", VOICE_DICTIONARY_API_URL, payload);
  suggestion.busy = false;
  if (error) {
    suggestion.error = VOICE_INPUT_CONTROL_MESSAGES.suggestFailed(error);
  } else {
    removeVoiceSuggestion(control, suggestion);
    control.suggestionNote = VOICE_INPUT_CONTROL_MESSAGES.suggestAdded(suggestion.wrong, suggestion.correct);
    loadVoiceDictionary({ force: true });
  }
  renderVoiceSuggestions(control);
}

/**
 * 提案の組を無視する（次回以降は提案しない）
 */
function ignoreVoiceSuggestion(control, suggestion) {
  saveVoiceIgnoredCorrection(suggestion);
  removeVoiceSuggestion(control, suggestion);
  control.suggestionNote = "";
  renderVoiceSuggestions(control);
}

function removeVoiceSuggestion(control, suggestion) {
  control.suggestions = control.suggestions.filter((s) => s !== suggestion);
}

// 保存できない環境（プライベートモード等）では、無視した組は無いものとして扱う
function loadVoiceIgnoredCorrections() {
  try {
    const keys = JSON.parse(localStorage.getItem(VOICE_INPUT_CONTROL_IGNORED_STORAGE_KEY) || "[]");
    return Array.isArray(keys) ? keys : [];
  } catch {
    return [];
  }
}

function saveVoiceIgnoredCorrection(correction) {
  const key = voiceCorrectionKey(correction);
  const keys = [...loadVoiceIgnoredCorrections().filter((k) => k !== key), key].slice(-VOICE_INPUT_CONTROL_IGNORED_MAX);
  try {
    localStorage.setItem(VOICE_INPUT_CONTROL_IGNORED_STORAGE_KEY, JSON.stringify(keys));
  } catch {
    // 保存できなくても、表示中の提案は消すため無視する
  }
}

function renderVoiceInputControlMic(control, listening) {
  const mic = document.getElementById(control.ids.mic);
  if (mic) {
    mic.classList.toggle(VOICE_INPUT_CONTROL_LISTENING_CLASS, listening);
    mic.setAttribute("aria-pressed", String(listening));
    mic.textContent = listening ? VOICE_INPUT_CONTROL_MESSAGES.micListening : VOICE_INPUT_CONTROL_MESSAGES.mic;
  }
  setVoiceInputControlStatus(control, listening ? VOICE_INPUT_CONTROL_MESSAGES.listening : "");
}

function showVoiceInputControlInterim(control, text) {
  setVoiceInputControlStatus(control, text ? VOICE_INPUT_CONTROL_MESSAGES.interim(text) : voiceInputControlListeningText(control));
}

/**
 * 途中結果が無い時の状態表示の文言
 */
function voiceInputControlListeningText(control) {
  if (!control.input.listening) return "";
  if (control.input.paused && control.options.pausedText) return control.options.pausedText;
  return VOICE_INPUT_CONTROL_MESSAGES.listening;
}

function setVoiceInputControlStatus(control, text) {
  const status = document.getElementById(control.ids.status);
  if (status) status.textContent = text;
}
