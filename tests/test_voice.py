"""音声入力・読み上げの部品（app/static/voice_input.js・voice_output.js・voice_input_control.js・voice_dictionary.js）のテスト

手直しの検出（voice_correction.js）と辞書への追加の提案はtest_voice_correction.pyで確認する。

Node.jsで部品を実行し、ブラウザのAPIは偽物に置き換えて確認する。
Node.jsが無い環境ではスキップする。
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC_DIR = Path(__file__).resolve().parent.parent / "app" / "static"
NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.jsが無い")

# 偽のブラウザAPIを用意してスクリプトを読み込み、標準入力のコードの結果を返す（Promiseは解決を待つ）
RUNNER = """
const fs = require("fs");
const vm = require("vm");
const context = { console };
context.window = context;
vm.createContext(context);
for (const path of process.argv.slice(1)) vm.runInContext(fs.readFileSync(path, "utf8"), context);
const result = vm.runInContext(fs.readFileSync(0, "utf8"), context);
Promise.resolve(result).then((r) => process.stdout.write(JSON.stringify(r === undefined ? null : r)));
"""

FAKE_RECOGNITION = """
var created = [];
class FakeRecognition {
  constructor() { this.started = false; this.aborted = false; this.stopped = false; created.push(this); }
  start() { this.started = true; }
  stop() { this.stopped = true; }
  abort() { this.aborted = true; }
}
var webkitSpeechRecognition = FakeRecognition;
var events = [];
var voiceInput = createVoiceInput({
  onFinal: (t) => events.push(["final", t]),
  onInterim: (t) => events.push(["interim", t]),
  onListeningChange: (l) => events.push(["listening", l]),
  onError: (m) => events.push(["error", m]),
});
function result(transcript, isFinal) {
  const r = [{ transcript }];
  r.isFinal = isFinal;
  return r;
}
"""

FAKE_SYNTHESIS = """
var spoken = [];
var canceled = 0;
var speechSynthesis = {
  speak: (u) => spoken.push(u),
  cancel: () => { canceled += 1; },
  getVoices: () => [{ lang: "en-US", name: "en" }, { lang: "ja-JP", name: "ja" }],
};
var SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
var speaking = [];
var voiceOutput = createVoiceOutput({ onSpeakingChange: (s) => speaking.push(s) });
"""


def run(script_names: str | list[str], setup: str, code: str):
    """部品を読み込み、偽のAPIの用意（setup）の後にcodeを実行した結果を返す"""
    names = [script_names] if isinstance(script_names, str) else script_names
    result = subprocess.run(
        [NODE, "-e", RUNNER, *(str(STATIC_DIR / name) for name in names)],
        input=setup + "\n" + code,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(result.stdout)


def speech_text(markdown: str) -> str:
    return run("voice_output.js", "", f"toVoiceSpeechText({json.dumps(markdown)})")


def test_speech_text_removes_markdown_symbols():
    text = speech_text("# 見出し\n- **太字**の項目\n1. `code`を確認\n> 引用\n---\n| a | b |\n|---|---|")
    assert text == "見出し\n太字の項目\ncodeを確認\n引用\na b"


def test_speech_text_replaces_code_block():
    text = speech_text("前の文。\n```python\nprint('x')\n```\n後の文。")
    assert text == "前の文。\nコードは画面を参照してください。\n後の文。"


def test_speech_text_replaces_unclosed_code_block():
    assert speech_text("説明\n```\ncode") == "説明\nコードは画面を参照してください。"


def test_speech_text_skips_urls():
    text = speech_text("[PR](https://github.com/a/b/pull/1)を作成。詳細は https://example.com/x?y=1 を参照")
    assert text == "PRを作成。詳細は を参照"


def test_split_speech_text_by_sentence_and_length():
    chunks = run("voice_output.js", "", 'splitVoiceSpeechText("一文目。二文目！\\n" + "あ".repeat(250))')
    assert chunks == ["一文目。", "二文目！", "あ" * 200, "あ" * 50]


def test_voice_output_speaks_in_japanese_and_reports_speaking():
    code = """
    voiceOutput.speak("こんにちは。元気です。");
    const first = spoken.map((u) => [u.text, u.lang, u.voice.name]);
    spoken.forEach((u) => u.onend());
    ({ first, speaking })
    """
    result = run("voice_output.js", FAKE_SYNTHESIS, code)
    assert result["first"] == [["こんにちは。", "ja-JP", "ja"], ["元気です。", "ja-JP", "ja"]]
    assert result["speaking"] == [True, False]


def test_voice_output_stop_ignores_late_end_events():
    code = """
    voiceOutput.speak("一。二。");
    voiceOutput.stop();
    spoken.forEach((u) => u.onend());
    voiceOutput.speak("三。");
    ({ canceled, speaking, pending: voiceOutput.pending })
    """
    result = run("voice_output.js", FAKE_SYNTHESIS, code)
    assert result == {"canceled": 1, "speaking": [True, False, True], "pending": 1}


def test_voice_input_unsupported_without_api():
    code = "const v = createVoiceInput({}); [v.supported, Boolean(v.unsupportedReason)]"
    assert run("voice_input.js", "", code) == [False, True]


def test_voice_input_reports_final_and_interim_results():
    code = """
    voiceInput.start();
    const r = created[0];
    r.onresult({ resultIndex: 0, results: [result("こんに", false)] });
    r.onresult({ resultIndex: 0, results: [result("こんにちは ", true), result("次", false)] });
    ({ lang: r.lang, continuous: r.continuous, interim: r.interimResults, events })
    """
    result = run("voice_input.js", FAKE_RECOGNITION, code)
    assert result["lang"] == "ja-JP"
    assert result["continuous"] is True and result["interim"] is True
    assert result["events"] == [
        ["listening", True],
        ["interim", "こんに"],
        ["final", "こんにちは"],
        ["interim", "次"],
    ]


def test_voice_input_restarts_after_silence_until_stopped():
    code = """
    voiceInput.start();
    created[0].onerror({ error: "no-speech" });
    created[0].onend();
    voiceInput.stop();
    created[1].onend();
    ({ count: created.length, stopped: created[1].stopped, listening: voiceInput.listening })
    """
    assert run("voice_input.js", FAKE_RECOGNITION, code) == {"count": 2, "stopped": True, "listening": False}


def test_voice_input_pause_discards_and_resume_reopens():
    code = """
    voiceInput.start();
    voiceInput.pause();
    created[0].onend();
    const pausedCount = created.length;
    voiceInput.resume();
    ({ pausedCount, aborted: created[0].aborted, onresult: created[0].onresult, count: created.length, started: created[1].started })
    """
    result = run("voice_input.js", FAKE_RECOGNITION, code)
    assert result == {"pausedCount": 1, "aborted": True, "onresult": None, "count": 2, "started": True}


def test_voice_input_permission_error_stops_listening():
    code = """
    voiceInput.start();
    created[0].onerror({ error: "not-allowed" });
    created[0].onend();
    ({ count: created.length, listening: voiceInput.listening, last: events[events.length - 1] })
    """
    result = run("voice_input.js", FAKE_RECOGNITION, code)
    assert result["count"] == 1
    assert result["listening"] is False
    assert result["last"][0] == "error" and "マイク" in result["last"][1]


# 偽の画面（マイクボタン・状態表示・入力欄）と、音声入力の操作
FAKE_CONTROL_DOM = """
class FakeElement {
  constructor() {
    this.listeners = {}; this.dataset = {}; this.attrs = {}; this.classes = new Set();
    this.classList = { toggle: (c, on) => (on ? this.classes.add(c) : this.classes.delete(c)) };
    this.disabled = false; this.title = ""; this.textContent = "";
  }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  setAttribute(name, value) { this.attrs[name] = value; }
  fire(type) { (this.listeners[type] || []).forEach((fn) => fn({ type })); }
}
class FakeTextarea extends FakeElement {
  constructor(value) {
    super(); this.value = value; this.isConnected = true; this.readOnly = false;
    this.selectionStart = 0; this.selectionEnd = 0; this.inputEvents = 0;
  }
  setRangeText(text, start, end) {
    this.value = this.value.slice(0, start) + text + this.value.slice(end);
    this.selectionStart = this.selectionEnd = start + text.length;
  }
  dispatchEvent(event) { if (event.type === "input" && event.bubbles) this.inputEvents += 1; }
}
var fetchCalls = [];
var dictionaryEntries = [{ id: 1, wrong: "異臭", correct: "Issue" }, { id: 2, wrong: "Mr", correct: "MR" }];
var fetch = async (url, init) => {
  fetchCalls.push([url, init?.method ?? "GET"]);
  return { ok: true, json: async () => ({ entries: dictionaryEntries }) };
};
var Event = class { constructor(type, init) { this.type = type; this.bubbles = Boolean(init?.bubbles); } };
var elements = {
  mic: new FakeElement(), "mic-dictionary": new FakeElement(), status: new FakeElement(), "status-corrections": new FakeElement(),
};
var document = { getElementById: (id) => elements[id] || null };
var beforeStart = 0;
var control = createVoiceInputControl({ ids: { mic: "mic", status: "status" }, onBeforeStart: () => (beforeStart += 1) });
var textarea = new FakeTextarea("abc");
setupVoiceInputControl(control, textarea);
"""

CONTROL_SCRIPTS = ["voice_input.js", "voice_dictionary.js", "voice_correction.js", "voice_input_control.js"]


def test_voice_input_control_toggles_mic_and_status():
    code = """
    elements.mic.fire("click");
    const listening = { text: elements.mic.textContent, pressed: elements.mic.attrs["aria-pressed"],
      cls: elements.mic.classes.has("listening"), status: elements.status.textContent };
    created[0].onresult({ resultIndex: 0, results: [result("途中", false)] });
    const interim = elements.status.textContent;
    elements.mic.fire("click");
    ({ beforeStart, listening, interim, stopped: created[0].stopped, text: elements.mic.textContent,
      cls: elements.mic.classes.has("listening"), status: elements.status.textContent })
    """
    result = run(CONTROL_SCRIPTS, FAKE_RECOGNITION + FAKE_CONTROL_DOM, code)
    assert result["beforeStart"] == 1
    assert result["listening"]["text"] == "聞き取り停止"
    assert result["listening"]["pressed"] == "true" and result["listening"]["cls"] is True
    assert result["listening"]["status"].startswith("聞き取り中")
    assert result["interim"] == "聞き取り中: 途中"
    assert result["stopped"] is True
    assert result["text"] == "音声入力" and result["cls"] is False and result["status"] == ""


def test_voice_input_control_appends_to_end_then_caret():
    code = """
    elements.mic.fire("click");
    created[0].onresult({ resultIndex: 0, results: [result("末尾", true)] });
    const appended = textarea.value;
    textarea.selectionStart = textarea.selectionEnd = 1;
    created[0].onresult({ resultIndex: 1, results: [null, result("途中", true)] });
    ({ appended, caret: textarea.value, inputEvents: textarea.inputEvents })
    """
    result = run(CONTROL_SCRIPTS, FAKE_RECOGNITION + FAKE_CONTROL_DOM, code)
    assert result == {"appended": "abc末尾", "caret": "a途中bc末尾", "inputEvents": 2}


def test_voice_input_control_ignores_read_only_and_disconnected_inputs():
    code = """
    elements.mic.fire("click");
    textarea.readOnly = true;
    created[0].onresult({ resultIndex: 0, results: [result("読み取り専用", true)] });
    textarea.readOnly = false;
    textarea.isConnected = false;
    created[0].onresult({ resultIndex: 0, results: [result("非表示", true)] });
    ({ value: textarea.value, inputEvents: textarea.inputEvents })
    """
    result = run(CONTROL_SCRIPTS, FAKE_RECOGNITION + FAKE_CONTROL_DOM, code)
    assert result == {"value": "abc", "inputEvents": 0}


def test_voice_input_control_disable_stops_listening():
    code = """
    elements.mic.fire("click");
    setVoiceInputControlEnabled(control, false);
    const disabled = { mic: elements.mic.disabled, listening: control.input.listening, aborted: created[0].aborted };
    setVoiceInputControlEnabled(control, true);
    ({ disabled, enabled: !elements.mic.disabled })
    """
    result = run(CONTROL_SCRIPTS, FAKE_RECOGNITION + FAKE_CONTROL_DOM, code)
    assert result == {"disabled": {"mic": True, "listening": False, "aborted": True}, "enabled": True}


def test_voice_input_control_stop_discards_and_keeps_textarea():
    code = """
    elements.mic.fire("click");
    stopVoiceInputControl(control);
    stopVoiceInputControl(null);
    elements.mic.fire("click");
    created[1].onresult({ resultIndex: 0, results: [result("再開", true)] });
    ({ aborted: created[0].aborted, listening: control.input.listening, value: textarea.value })
    """
    result = run(CONTROL_SCRIPTS, FAKE_RECOGNITION + FAKE_CONTROL_DOM, code)
    assert result == {"aborted": True, "listening": True, "value": "abc再開"}


def test_voice_input_control_unsupported_disables_mic():
    code = "[elements.mic.disabled, elements.mic.title.includes('対応していません')]"
    assert run(CONTROL_SCRIPTS, FAKE_CONTROL_DOM, code) == [True, True]


def apply_dictionary(text: str, entries: list[dict]) -> str:
    code = f"applyVoiceDictionary({json.dumps(text)}, buildVoiceDictionary({json.dumps(entries)}))"
    return run("voice_dictionary.js", "", code)


def test_dictionary_replaces_ignoring_case():
    entries = [{"wrong": "異臭", "correct": "Issue"}, {"wrong": "Mr", "correct": "MR"}]
    assert apply_dictionary("異臭のmrとMRとMr", entries) == "IssueのMRとMRとMR"


def test_dictionary_prefers_longer_wrong_text():
    entries = [{"wrong": "あい", "correct": "X"}, {"wrong": "あいう", "correct": "Y"}]
    assert apply_dictionary("あいうえお、あいえ", entries) == "Yえお、Xえ"


def test_dictionary_does_not_replace_replaced_text_again():
    entries = [{"wrong": "a", "correct": "b"}, {"wrong": "b", "correct": "c"}]
    assert apply_dictionary("ab", entries) == "bc"


def test_dictionary_treats_wrong_text_literally():
    entries = [{"wrong": "a.b(", "correct": "X"}, {"wrong": "", "correct": "空"}]
    assert apply_dictionary("a.b( axb(", entries) == "X axb("


def test_dictionary_without_entries_keeps_text():
    assert apply_dictionary("そのまま", []) == "そのまま"


def test_dictionary_is_loaded_once_and_reloaded_on_force():
    code = """
    (async () => {
      await Promise.all([loadVoiceDictionary(), loadVoiceDictionary()]);
      const first = applyVoiceDictionary("異臭");
      dictionaryEntries = [{ id: 3, wrong: "異臭", correct: "イシュー" }];
      await loadVoiceDictionary();
      const cached = applyVoiceDictionary("異臭");
      await loadVoiceDictionary({ force: true });
      return { first, cached, reloaded: applyVoiceDictionary("異臭"), calls: fetchCalls.length };
    })()
    """
    result = run(CONTROL_SCRIPTS, FAKE_CONTROL_DOM, code)
    assert result == {"first": "Issue", "cached": "Issue", "reloaded": "イシュー", "calls": 2}


def test_dictionary_keeps_previous_entries_when_loading_fails():
    code = """
    (async () => {
      await loadVoiceDictionary();
      fetch = async () => { throw new Error("offline"); };
      const loaded = await loadVoiceDictionary({ force: true });
      return { loaded, text: applyVoiceDictionary("Mr") };
    })()
    """
    assert run(CONTROL_SCRIPTS, FAKE_CONTROL_DOM, code) == {"loaded": False, "text": "MR"}


def test_voice_input_control_applies_dictionary_to_final_and_interim():
    code = """
    (async () => {
      await loadVoiceDictionary();
      elements.mic.fire("click");
      created[0].onresult({ resultIndex: 0, results: [result("異臭を", false)] });
      const interim = elements.status.textContent;
      created[0].onresult({ resultIndex: 0, results: [result("異臭をmrで", true)] });
      return { interim, value: textarea.value };
    })()
    """
    result = run(CONTROL_SCRIPTS, FAKE_RECOGNITION + FAKE_CONTROL_DOM, code)
    assert result == {"interim": "聞き取り中: Issueを", "value": "abcIssueをMRで"}


def test_voice_input_control_dictionary_button_stops_listening_and_opens_dialog():
    code = """
    var opened = 0;
    openVoiceDictionaryDialog = () => { opened += 1; };
    elements.mic.fire("click");
    elements["mic-dictionary"].fire("click");
    ({ opened, listening: control.input.listening, aborted: created[0].aborted })
    """
    result = run(CONTROL_SCRIPTS, FAKE_RECOGNITION + FAKE_CONTROL_DOM, code)
    assert result == {"opened": 1, "listening": False, "aborted": True}


def test_voice_mic_button_html_includes_dictionary_button():
    code = 'renderVoiceMicButtonHtml("cli-view-mic")'
    html = run(CONTROL_SCRIPTS, "", code)
    assert 'id="cli-view-mic"' in html
    assert 'id="cli-view-mic-dictionary"' in html and ">辞書</button>" in html
