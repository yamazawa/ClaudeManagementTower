/**
 * 指示入力欄の音声入力の操作（CLIタブ・MR内容で共通）
 *
 * 聞き取りの部品（voice_input.js）を、マイクボタン・状態表示・入力欄に繋ぐ。
 * マイクボタンを押すと聞き取りを始め、もう一度押すと止める。
 * 確定した文は入力欄のカーソル位置（未操作なら末尾）に追記し、自動では送信しない。
 * 確定した文・途中結果は、置き換え辞書（voice_dictionary.js）で直してから表示する。
 * マイクボタンの隣の「辞書」ボタンで、置き換え辞書の管理ダイアログを開く。
 */

const VOICE_INPUT_CONTROL_MESSAGES = {
  mic: "音声入力",
  micListening: "聞き取り停止",
  micTitle: "音声で指示を入力する（もう一度押すと停止。自動では送信しません）",
  listening: "聞き取り中...（話した内容は入力欄に追記されます）",
  interim: (text) => `聞き取り中: ${text}`,
};

// 聞き取り中のマイクボタンのクラス
const VOICE_INPUT_CONTROL_LISTENING_CLASS = "listening";
// 辞書ボタンの要素IDの接尾辞（マイクボタンの要素IDに付ける）
const VOICE_INPUT_CONTROL_DICTIONARY_ID_SUFFIX = "-dictionary";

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
  return `<p id="${id}" class="title-status voice-status empty" role="status"></p>`;
}

/**
 * 音声入力の操作を作る
 *
 * optionsで以下を受け取る。
 * - ids：マイクボタン（mic）・状態表示（status）の要素ID
 * - onBeforeStart()：聞き取りを始める直前の処理（省略可）
 * - pausedText：一時停止中の状態表示の文言（省略可）
 * 表示し直すたびにsetupVoiceInputControlで入力欄・マイクボタンを繋ぎ直す。
 */
function createVoiceInputControl(options) {
  const control = { ids: options.ids, options, textarea: null };
  control.input = createVoiceInput({
    onFinal: (text) => insertVoiceInputText(control.textarea, applyVoiceDictionary(text)),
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
 */
function setupVoiceInputControl(control, textarea) {
  stopVoiceInputControl(control);
  control.textarea = textarea;
  textarea.addEventListener("focus", () => (textarea.dataset.voiceCaret = "true"));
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
 */
function insertVoiceInputText(input, text) {
  if (!input || !input.isConnected || input.readOnly) return;
  const useCaret = input.dataset.voiceCaret === "true";
  const start = useCaret ? input.selectionStart : input.value.length;
  const end = useCaret ? input.selectionEnd : input.value.length;
  input.setRangeText(text, start, end, "end");
  input.dataset.voiceCaret = "true";
  input.dispatchEvent(new Event("input", { bubbles: true }));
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
