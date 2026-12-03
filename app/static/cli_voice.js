/**
 * CLIタブの音声入力と応答の読み上げ
 *
 * 聞き取り（voice_input.js）・読み上げ（voice_output.js）の部品を、CLIタブの画面に繋ぐ。
 * 確定した文は入力欄のカーソル位置に追記し、自動では送信しない。
 * 読み上げのON/OFFは項目をまたいで維持し、ONの時は新しく受け取ったClaudeの応答文のみを読み上げる。
 * 読み上げ中は、読み上げの音を拾わないよう聞き取りを一時停止する。
 */

const CLI_VOICE_MESSAGES = {
  mic: "音声入力",
  micListening: "聞き取り停止",
  micTitle: "音声で指示を入力する（もう一度押すと停止。自動では送信しません）",
  listening: "聞き取り中...（話した内容は入力欄に追記されます）",
  interim: (text) => `聞き取り中: ${text}`,
  paused: "読み上げ中のため聞き取りを一時停止しています",
  speak: "読み上げ",
  speakTitle: "Claudeの新しい応答を読み上げる",
};

// 要素ID
const CLI_VOICE_IDS = { mic: "cli-view-mic", speak: "cli-view-speak", status: "cli-view-voice-status" };
// 聞き取り中のマイクボタンのクラス
const CLI_VOICE_LISTENING_CLASS = "listening";
// 読み上げのON/OFFの保存先
const CLI_VOICE_OUTPUT_STORAGE_KEY = "claudeTower.cli.voiceOutput";
// 読み上げ終了から聞き取りを再開するまでの待ち時間（読み上げの音の余韻を拾わないため）
const CLI_VOICE_RESUME_DELAY_MS = 300;

// 聞き取り・読み上げの部品（項目をまたいで使い回す）
let cliVoice = null;

/**
 * 送信・中断ボタンの並びに置く、マイクボタンと読み上げの切り替え
 */
function renderCliVoiceControlsHtml() {
  return `
    <button type="button" id="${CLI_VOICE_IDS.mic}" class="subtask-action-button cli-voice-mic" aria-pressed="false">${CLI_VOICE_MESSAGES.mic}</button>
    <label class="cli-voice-speak" title="${CLI_VOICE_MESSAGES.speakTitle}"><input type="checkbox" id="${CLI_VOICE_IDS.speak}" />${CLI_VOICE_MESSAGES.speak}</label>
  `;
}

function renderCliVoiceStatusHtml() {
  return `<p id="${CLI_VOICE_IDS.status}" class="title-status cli-voice-status empty" role="status"></p>`;
}

/**
 * 表示した項目のマイクボタン・読み上げの切り替えを初期化する
 *
 * 前の項目の聞き取り・読み上げは止める。
 * 使えないブラウザでは操作を無効にし、理由をtitleで示す。
 */
function setupCliVoice(input) {
  const voice = getCliVoice();
  stopCliVoice();
  voice.textarea = input;
  input.addEventListener("focus", () => (input.dataset.voiceCaret = "true"));
  const mic = document.getElementById(CLI_VOICE_IDS.mic);
  mic.title = voice.input.supported ? CLI_VOICE_MESSAGES.micTitle : voice.input.unsupportedReason;
  mic.disabled = !voice.input.supported;
  mic.addEventListener("click", onClickCliVoiceMic);
  const speak = document.getElementById(CLI_VOICE_IDS.speak);
  speak.checked = voice.output.supported && loadCliVoiceOutputEnabled();
  speak.disabled = !voice.output.supported;
  if (!voice.output.supported) speak.parentElement.title = voice.output.unsupportedReason;
  speak.addEventListener("change", onChangeCliVoiceSpeak);
}

function getCliVoice() {
  if (cliVoice) return cliVoice;
  cliVoice = { textarea: null, resumeTimer: null };
  cliVoice.input = createVoiceInput({
    onFinal: insertCliVoiceText,
    onInterim: (text) => setCliVoiceStatus(text ? CLI_VOICE_MESSAGES.interim(text) : cliVoiceListeningText()),
    onListeningChange: renderCliVoiceMic,
    onError: (message) => setCliVoiceStatus(message),
  });
  cliVoice.output = createVoiceOutput({ onSpeakingChange: onCliVoiceSpeakingChange });
  return cliVoice;
}

/**
 * 聞き取り・読み上げを止める（項目の切り替え・非表示時）
 */
function stopCliVoice() {
  if (!cliVoice) return;
  cliVoice.input.stop(true);
  cliVoice.output.stop();
  clearTimeout(cliVoice.resumeTimer);
  cliVoice.textarea = null;
}

/**
 * 送信できるかに合わせてマイクボタンの可否を切り替える
 *
 * Closeの項目では聞き取りを止める。
 */
function setCliVoiceEnabled(open) {
  const mic = document.getElementById(CLI_VOICE_IDS.mic);
  if (!cliVoice || !mic) return;
  if (!open) cliVoice.input.stop(true);
  mic.disabled = !open || !cliVoice.input.supported;
}

/**
 * 新しく受け取った発言を読み上げる
 *
 * 読み上げがONの時、Claudeの応答文のみを読み上げる。
 */
function speakCliMessage(message) {
  if (!cliVoice || message.role !== CLI_MESSAGE_ROLES.assistant) return;
  if (!document.getElementById(CLI_VOICE_IDS.speak)?.checked) return;
  cliVoice.output.speak(message.content);
}

// 聞き取りを始める時は、読み上げを止める
function onClickCliVoiceMic() {
  const voice = cliVoice;
  if (!voice) return;
  if (voice.input.listening) {
    voice.input.stop();
    return;
  }
  voice.output.stop();
  voice.input.start();
}

function onChangeCliVoiceSpeak(event) {
  saveCliVoiceOutputEnabled(event.target.checked);
  if (!event.target.checked) cliVoice?.output.stop();
}

/**
 * 読み上げ中は聞き取りを一時停止し、読み上げ終了後に少し待って再開する
 */
function onCliVoiceSpeakingChange(speaking) {
  const voice = cliVoice;
  clearTimeout(voice.resumeTimer);
  if (speaking) {
    voice.input.pause();
    if (voice.input.listening) setCliVoiceStatus(CLI_VOICE_MESSAGES.paused);
    return;
  }
  voice.resumeTimer = setTimeout(() => {
    voice.input.resume();
    if (voice.input.listening) setCliVoiceStatus(CLI_VOICE_MESSAGES.listening);
  }, CLI_VOICE_RESUME_DELAY_MS);
}

/**
 * 確定した文を入力欄に追記する
 *
 * 入力欄を操作済みならカーソル位置に、未操作なら末尾に追記する。
 * 下書きの保存はinputイベントで行われるため、イベントを発火する。
 */
function insertCliVoiceText(text) {
  const input = cliVoice?.textarea;
  if (!input || !input.isConnected || input.readOnly) return;
  const useCaret = input.dataset.voiceCaret === "true";
  const start = useCaret ? input.selectionStart : input.value.length;
  const end = useCaret ? input.selectionEnd : input.value.length;
  input.setRangeText(text, start, end, "end");
  input.dataset.voiceCaret = "true";
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

function renderCliVoiceMic(listening) {
  const mic = document.getElementById(CLI_VOICE_IDS.mic);
  if (mic) {
    mic.classList.toggle(CLI_VOICE_LISTENING_CLASS, listening);
    mic.setAttribute("aria-pressed", String(listening));
    mic.textContent = listening ? CLI_VOICE_MESSAGES.micListening : CLI_VOICE_MESSAGES.mic;
  }
  setCliVoiceStatus(listening ? CLI_VOICE_MESSAGES.listening : "");
}

function cliVoiceListeningText() {
  if (!cliVoice?.input.listening) return "";
  return cliVoice.input.paused ? CLI_VOICE_MESSAGES.paused : CLI_VOICE_MESSAGES.listening;
}

function setCliVoiceStatus(text) {
  const status = document.getElementById(CLI_VOICE_IDS.status);
  if (status) status.textContent = text;
}

// 保存できない環境（プライベートモード等）では、OFFとして扱い保存しない
function loadCliVoiceOutputEnabled() {
  try {
    return localStorage.getItem(CLI_VOICE_OUTPUT_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

function saveCliVoiceOutputEnabled(enabled) {
  try {
    localStorage.setItem(CLI_VOICE_OUTPUT_STORAGE_KEY, String(enabled));
  } catch {
    // 保存できなくても、表示中の項目ではON/OFFが効くため無視する
  }
}
