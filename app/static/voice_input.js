/**
 * 音声入力（聞き取り）の部品
 *
 * ブラウザのWeb Speech API（SpeechRecognition）で聞き取り、確定した文と途中結果を通知する。
 * 画面側はcreateVoiceInputの返す操作（start・stop・pause・resume）のみを使う。
 * サーバー側の音声認識に差し替える場合は、同じ操作と通知を持つ部品を作って置き換える。
 */

// 聞き取る言語
const VOICE_INPUT_LANG = "ja-JP";

const VOICE_INPUT_MESSAGES = {
  unsupported: "このブラウザは音声入力に対応していません（Chrome・Edge等で利用できます）",
  errors: {
    "not-allowed": "マイクの使用が許可されていません（ブラウザの設定でマイクを許可してください）",
    "service-not-allowed": "音声認識の利用が許可されていません",
    "audio-capture": "マイクが見つかりません",
    network: "音声認識の通信に失敗しました",
    "language-not-supported": "日本語の音声認識に対応していません",
  },
  unknownError: (code) => `音声入力でエラーが発生しました（${code}）`,
  startFailed: "音声入力を開始できませんでした",
};

// 聞き取りを続けたまま無視するエラー（無音・自分で止めた場合）
const VOICE_INPUT_IGNORED_ERRORS = ["no-speech", "aborted"];

function voiceRecognitionClass() {
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

/**
 * 聞き取りの部品を作る
 *
 * handlersで以下を受け取る。
 * - onFinal(text)：確定した文
 * - onInterim(text)：途中結果（確定・停止時は空文字）
 * - onListeningChange(listening)：聞き取り中かどうか（一時停止中も聞き取り中とする）
 * - onError(message)：エラーの文言（エラー時は聞き取りを止める）
 * 無音で認識が終わった場合は、止める操作をするまで聞き取りを再開する。
 */
function createVoiceInput(handlers) {
  const Recognition = voiceRecognitionClass();
  const self = {
    supported: Boolean(Recognition),
    unsupportedReason: Recognition ? "" : VOICE_INPUT_MESSAGES.unsupported,
    listening: false,
    paused: false,
    recognition: null,
  };
  self.start = () => startVoiceInput(self, Recognition, handlers);
  self.stop = (discard = false) => stopVoiceInput(self, handlers, discard);
  self.pause = () => pauseVoiceInput(self, handlers);
  self.resume = () => resumeVoiceInput(self, Recognition, handlers);
  return self;
}

function startVoiceInput(self, Recognition, handlers) {
  if (!self.supported || self.listening) return;
  self.listening = true;
  self.paused = false;
  handlers.onListeningChange(true);
  openVoiceRecognition(self, Recognition, handlers);
}

/**
 * 聞き取りを止める
 *
 * discardの場合は認識中の文を捨てる（項目の切り替え時など）。
 * 捨てない場合、止める直前に話した文は止めた後に確定として通知される。
 */
function stopVoiceInput(self, handlers, discard) {
  if (!self.listening) return;
  self.listening = false;
  self.paused = false;
  closeVoiceRecognition(self, discard);
  handlers.onInterim("");
  handlers.onListeningChange(false);
}

/**
 * 聞き取りを一時停止する（読み上げの音を拾わないため）
 *
 * 一時停止中の途中結果は捨てる。
 */
function pauseVoiceInput(self, handlers) {
  if (!self.listening || self.paused) return;
  self.paused = true;
  closeVoiceRecognition(self, true);
  handlers.onInterim("");
}

function resumeVoiceInput(self, Recognition, handlers) {
  if (!self.listening || !self.paused) return;
  self.paused = false;
  openVoiceRecognition(self, Recognition, handlers);
}

/**
 * 認識を開始する
 *
 * 認識の終了時、聞き取り中のままなら認識を開き直す。
 */
function openVoiceRecognition(self, Recognition, handlers) {
  const recognition = new Recognition();
  recognition.lang = VOICE_INPUT_LANG;
  recognition.continuous = true;
  recognition.interimResults = true;
  recognition.onresult = (event) => onVoiceRecognitionResult(event, handlers);
  recognition.onerror = (event) => onVoiceRecognitionError(self, event, handlers);
  recognition.onend = () => {
    if (self.recognition !== recognition) return;
    self.recognition = null;
    if (self.listening && !self.paused) openVoiceRecognition(self, Recognition, handlers);
  };
  self.recognition = recognition;
  try {
    recognition.start();
  } catch (error) {
    self.recognition = null;
    failVoiceInput(self, handlers, VOICE_INPUT_MESSAGES.startFailed);
  }
}

// 古い認識の終了通知で開き直さないよう、先に参照を外してから止める
function closeVoiceRecognition(self, discard) {
  const recognition = self.recognition;
  self.recognition = null;
  if (!recognition) return;
  if (!discard) {
    recognition.stop();
    return;
  }
  recognition.onresult = null;
  recognition.abort();
}

/**
 * 認識結果を確定した文と途中結果に分けて通知する
 */
function onVoiceRecognitionResult(event, handlers) {
  let interim = "";
  for (let i = event.resultIndex; i < event.results.length; i += 1) {
    const result = event.results[i];
    const text = result[0].transcript;
    if (result.isFinal) {
      if (text.trim()) handlers.onFinal(text.trim());
    } else {
      interim += text;
    }
  }
  handlers.onInterim(interim);
}

function onVoiceRecognitionError(self, event, handlers) {
  if (VOICE_INPUT_IGNORED_ERRORS.includes(event.error)) return;
  const message = VOICE_INPUT_MESSAGES.errors[event.error] || VOICE_INPUT_MESSAGES.unknownError(event.error);
  failVoiceInput(self, handlers, message);
}

function failVoiceInput(self, handlers, message) {
  stopVoiceInput(self, handlers, true);
  handlers.onError(message);
}
