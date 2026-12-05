/**
 * CLIタブの音声入力と応答の読み上げ
 *
 * 音声入力の操作（voice_input_control.js）・読み上げ（voice_output.js）の部品を、CLIタブの画面に繋ぐ。
 * 確定した文は入力欄のカーソル位置に追記し、自動では送信しない。
 * 読み上げのON/OFFは項目をまたいで維持し、ONの時は新しく受け取ったClaudeの応答文のみを読み上げる。
 * 読み上げ中は、読み上げの音を拾わないよう聞き取りを一時停止する。
 */

const CLI_VOICE_MESSAGES = {
  paused: "読み上げ中のため聞き取りを一時停止しています",
  speak: "読み上げ",
  speakTitle: "Claudeの新しい応答を読み上げる",
};

// 要素ID
const CLI_VOICE_IDS = { mic: "cli-view-mic", speak: "cli-view-speak", status: "cli-view-voice-status" };
// 読み上げのON/OFFの保存先
const CLI_VOICE_OUTPUT_STORAGE_KEY = "claudeTower.cli.voiceOutput";
// 読み上げ終了から聞き取りを再開するまでの待ち時間（読み上げの音の余韻を拾わないため）
const CLI_VOICE_RESUME_DELAY_MS = 300;

// 音声入力の操作・読み上げの部品（項目をまたいで使い回す）
let cliVoice = null;

/**
 * 送信・中断ボタンの並びに置く、マイクボタンと読み上げの切り替え
 */
function renderCliVoiceControlsHtml() {
  return `
    ${renderVoiceMicButtonHtml(CLI_VOICE_IDS.mic)}
    <label class="cli-voice-speak" title="${CLI_VOICE_MESSAGES.speakTitle}"><input type="checkbox" id="${CLI_VOICE_IDS.speak}" />${CLI_VOICE_MESSAGES.speak}</label>
  `;
}

function renderCliVoiceStatusHtml() {
  return renderVoiceStatusHtml(CLI_VOICE_IDS.status);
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
  setupVoiceInputControl(voice.control, input);
  const speak = document.getElementById(CLI_VOICE_IDS.speak);
  speak.checked = voice.output.supported && loadCliVoiceOutputEnabled();
  speak.disabled = !voice.output.supported;
  if (!voice.output.supported) speak.parentElement.title = voice.output.unsupportedReason;
  speak.addEventListener("change", onChangeCliVoiceSpeak);
}

function getCliVoice() {
  if (cliVoice) return cliVoice;
  cliVoice = { resumeTimer: null };
  cliVoice.control = createVoiceInputControl({
    ids: CLI_VOICE_IDS,
    // 聞き取りを始める時は、読み上げを止める
    onBeforeStart: () => cliVoice.output.stop(),
    pausedText: CLI_VOICE_MESSAGES.paused,
  });
  cliVoice.output = createVoiceOutput({ onSpeakingChange: onCliVoiceSpeakingChange });
  return cliVoice;
}

/**
 * 聞き取り・読み上げを止める（項目の切り替え・非表示時）
 */
function stopCliVoice() {
  if (!cliVoice) return;
  stopVoiceInputControl(cliVoice.control);
  cliVoice.output.stop();
  clearTimeout(cliVoice.resumeTimer);
}

/**
 * 送信できるかに合わせてマイクボタンの可否を切り替える
 *
 * Closeの項目では聞き取りを止める。
 */
function setCliVoiceEnabled(open) {
  setVoiceInputControlEnabled(cliVoice?.control, open);
}

/**
 * 送信時に、音声入力の文が手で直されていれば辞書への追加を提案する（送信は止めない）
 */
function proposeCliVoiceCorrections() {
  proposeVoiceInputCorrections(cliVoice?.control);
}

/**
 * 送信して入力欄を空にした時に、手直しの確認のための記録を捨てる
 */
function resetCliVoiceCorrections() {
  resetVoiceInputCorrections(cliVoice?.control);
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

function onChangeCliVoiceSpeak(event) {
  saveCliVoiceOutputEnabled(event.target.checked);
  if (!event.target.checked) cliVoice?.output.stop();
}

/**
 * 読み上げ中は聞き取りを一時停止し、読み上げ終了後に少し待って再開する
 */
function onCliVoiceSpeakingChange(speaking) {
  const voice = cliVoice;
  const input = voice.control.input;
  clearTimeout(voice.resumeTimer);
  if (speaking) {
    input.pause();
    if (input.listening) setVoiceInputControlStatus(voice.control, CLI_VOICE_MESSAGES.paused);
    return;
  }
  voice.resumeTimer = setTimeout(() => {
    input.resume();
    if (input.listening) setVoiceInputControlStatus(voice.control, VOICE_INPUT_CONTROL_MESSAGES.listening);
  }, CLI_VOICE_RESUME_DELAY_MS);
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
