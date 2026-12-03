/**
 * 読み上げの部品
 *
 * ブラウザのspeechSynthesisで、Markdownの文章を読み上げ用の文に直して読み上げる。
 * 画面側はcreateVoiceOutputの返す操作（speak・stop）のみを使う。
 * サーバー側の音声合成に差し替える場合は、同じ操作と通知を持つ部品を作って置き換える。
 */

// 読み上げる言語
const VOICE_OUTPUT_LANG = "ja-JP";
// 1回に読み上げる最大文字数（長い文は途中で止まるブラウザがあるため分割する）
const VOICE_OUTPUT_MAX_CHUNK = 200;
// 読み上げの速さ・高さ
const VOICE_OUTPUT_RATE = 1.0;
const VOICE_OUTPUT_PITCH = 1.0;

const VOICE_OUTPUT_MESSAGES = {
  unsupported: "このブラウザは読み上げに対応していません",
  codeBlock: "コードは画面を参照してください。",
};

/**
 * Markdownの文章を読み上げ用の文に直す
 *
 * コードブロックは定型文に置き換え、URLは読まない。
 * 見出し・リスト・強調・表などの記号は除く。
 */
function toVoiceSpeechText(markdown) {
  return String(markdown || "")
    .replace(/^ {0,3}(```|~~~)[^\n]*\n[\s\S]*?(?:^ {0,3}\1[^\n]*$|(?![\s\S]))/gm, `\n${VOICE_OUTPUT_MESSAGES.codeBlock}\n`)
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/<?\b(?:https?|ftp):\/\/[^\s<>)]*>?/g, "")
    .replace(/<\/?[a-zA-Z][^>\n]*>/g, "")
    .replace(/`+([^`\n]*)`+/g, "$1")
    .split("\n")
    .map(toVoiceSpeechLine)
    .filter((line) => line)
    .join("\n");
}

// 行頭の記号（見出し・引用・リスト・区切り線・表）と強調の記号を除く
function toVoiceSpeechLine(line) {
  return line
    .replace(/^\s*(?:[-*_]\s*){3,}$/, "")
    .replace(/^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-*:?\s*$/, "")
    .replace(/^\s*(?:>\s*)+/, "")
    .replace(/^\s*#{1,6}\s+/, "")
    .replace(/^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?/, "")
    .replace(/\*\*|__|~~|\*/g, "")
    .replace(/\|/g, " ")
    .replace(/\\$/, "")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * 読み上げ用の文を、読み上げ単位の長さに分ける
 *
 * 行・句点で区切り、最大文字数を超える文はその長さで切る。
 */
function splitVoiceSpeechText(text) {
  const sentences = text.split(/(?<=[。！？!?])|\n/).map((s) => s.trim()).filter((s) => s);
  const chunks = [];
  sentences.forEach((sentence) => {
    for (let i = 0; i < sentence.length; i += VOICE_OUTPUT_MAX_CHUNK) {
      chunks.push(sentence.slice(i, i + VOICE_OUTPUT_MAX_CHUNK));
    }
  });
  return chunks;
}

/**
 * 読み上げの部品を作る
 *
 * handlers.onSpeakingChange(speaking)で、読み上げ中かどうかの変化を受け取る。
 * speakは読み上げ中の文の後に続けて読み上げ、stopは読み上げ待ちの文も含めて止める。
 */
function createVoiceOutput(handlers) {
  const synth = window.speechSynthesis || null;
  const self = {
    supported: Boolean(synth && window.SpeechSynthesisUtterance),
    unsupportedReason: synth ? "" : VOICE_OUTPUT_MESSAGES.unsupported,
    pending: 0,
    generation: 0,
  };
  self.speak = (markdown) => speakVoiceOutput(self, synth, handlers, markdown);
  self.stop = () => stopVoiceOutput(self, synth, handlers);
  return self;
}

function speakVoiceOutput(self, synth, handlers, markdown) {
  if (!self.supported) return;
  const chunks = splitVoiceSpeechText(toVoiceSpeechText(markdown));
  if (!chunks.length) return;
  const voice = findVoiceOutputVoice(synth);
  if (self.pending === 0) handlers.onSpeakingChange(true);
  self.pending += chunks.length;
  chunks.forEach((chunk) => synth.speak(createVoiceUtterance(self, handlers, chunk, voice)));
}

/**
 * 1単位の読み上げ
 *
 * 止めた後に届いた古い終了通知は数えない。
 */
function createVoiceUtterance(self, handlers, text, voice) {
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = VOICE_OUTPUT_LANG;
  utterance.rate = VOICE_OUTPUT_RATE;
  utterance.pitch = VOICE_OUTPUT_PITCH;
  if (voice) utterance.voice = voice;
  const generation = self.generation;
  let done = false;
  const finish = () => {
    if (done || generation !== self.generation) return;
    done = true;
    self.pending -= 1;
    if (self.pending === 0) handlers.onSpeakingChange(false);
  };
  utterance.onend = finish;
  utterance.onerror = finish;
  return utterance;
}

function stopVoiceOutput(self, synth, handlers) {
  if (!self.supported) return;
  self.generation += 1;
  const speaking = self.pending > 0;
  self.pending = 0;
  synth.cancel();
  if (speaking) handlers.onSpeakingChange(false);
}

// 言語が一致する音声を優先し、無ければ言語の指定のみで読み上げる
function findVoiceOutputVoice(synth) {
  const voices = synth.getVoices();
  const lang = VOICE_OUTPUT_LANG.toLowerCase();
  return (
    voices.find((v) => v.lang.toLowerCase().replace("_", "-") === lang) ||
    voices.find((v) => v.lang.toLowerCase().startsWith(lang.split("-")[0])) ||
    null
  );
}
