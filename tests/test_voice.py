"""音声入力・読み上げの部品（app/static/voice_input.js・voice_output.js）のテスト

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

# 偽のブラウザAPIを用意してスクリプトを読み込み、標準入力のコードの結果を返す
RUNNER = """
const fs = require("fs");
const vm = require("vm");
const context = { console };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), context);
const result = vm.runInContext(fs.readFileSync(0, "utf8"), context);
process.stdout.write(JSON.stringify(result === undefined ? null : result));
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


def run(script_name: str, setup: str, code: str):
    """部品を読み込み、偽のAPIの用意（setup）の後にcodeを実行した結果を返す"""
    result = subprocess.run(
        [NODE, "-e", RUNNER, str(STATIC_DIR / script_name)],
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
