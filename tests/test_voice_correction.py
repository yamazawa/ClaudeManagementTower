"""音声入力の手直しの検出（app/static/voice_correction.js）と、辞書への追加の提案（voice_input_control.js）のテスト

Node.jsで部品を実行し、ブラウザのAPIは偽物に置き換えて確認する。
Node.jsが無い環境ではスキップする。
"""

import json

import pytest

from tests.test_voice import CONTROL_SCRIPTS, FAKE_CONTROL_DOM, FAKE_RECOGNITION, NODE, run

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.jsが無い")


def corrections(before: str, after: str, segments: list[dict] | None = None, max_length: int | None = None):
    """beforeの音声入力の範囲（省略時は全体）で、afterへの手直しから取り出した候補を返す"""
    segments = segments if segments is not None else [{"start": 0, "end": len(before)}]
    args = f"{json.dumps(before)}, {json.dumps(after)}, diffVoiceText({json.dumps(before)}, {json.dumps(after)}), {json.dumps(segments)}"
    if max_length is not None:
        args += f", {max_length}"
    return run("voice_correction.js", "", f"findVoiceCorrections({args})")


def pair(wrong: str, correct: str) -> dict:
    return {"wrong": wrong, "correct": correct}


def test_replaced_part_becomes_candidate():
    assert corrections("異臭を確認する", "Issueを確認する") == [pair("異臭", "Issue")]


def test_multiple_replacements_are_separate_candidates():
    assert corrections("異臭の回発を進める", "Issueの開発を進める") == [pair("異臭", "Issue"), pair("回発", "開発")]


def test_replacement_inside_word_is_expanded_to_word():
    assert corrections("Mrを作る", "MRを作る") == [pair("Mr", "MR")]


def test_replacement_inside_kanji_or_katakana_word_is_expanded_to_word():
    assert corrections("回発を進める", "開発を進める") == [pair("回発", "開発")]
    assert corrections("課題の確認", "議題の確認") == [pair("課題", "議題")]
    assert corrections("マーズを確認", "マージを確認") == [pair("マーズ", "マージ")]


def test_expansion_does_not_include_hiragana_or_leave_voice_segment():
    assert corrections("これは課題です", "これは議題です") == [pair("課題", "議題")]
    before = "前課題"
    assert corrections(before, "前議題", [{"start": 1, "end": 3}]) == [pair("課題", "議題")]
    assert corrections(before, "前議題", [{"start": 0, "end": 3}]) == [pair("前課題", "前議題")]


def test_replacements_with_small_gap_are_merged():
    assert corrections("まーじする", "マージする") == [pair("まーじ", "マージ")]


def test_insertion_only_and_deletion_only_are_not_candidates():
    assert corrections("テスト通す", "テストを通す") == []
    assert corrections("不要な文です", "文です") == []


def test_whitespace_only_change_is_not_candidate():
    assert corrections("a b", "a\tb") == []


def test_too_long_change_is_not_candidate():
    assert corrections("あいうえお", "かきくけこ", max_length=4) == []
    assert corrections("あいうえお", "かきくけこ", max_length=5) == [pair("あいうえお", "かきくけこ")]
    long_before = "あ" * 21
    assert corrections(long_before, "い" * 21) == []


def test_change_outside_voice_segment_is_not_candidate():
    before = "手入力の文、音声の異臭"
    after = "手入力の分、音声のIssue"
    assert corrections(before, after, [{"start": 6, "end": len(before)}]) == [pair("異臭", "Issue")]


def test_identical_candidates_are_deduplicated():
    assert corrections("異臭と異臭", "IssueとIssue") == [pair("異臭", "Issue")]


def test_map_position_treats_insertion_at_segment_edges_as_outside():
    code = """
    const before = "abcdef";
    const after = "Xabcdef";
    const hunks = diffVoiceText(before, after);
    [remapVoiceSegments(hunks, [{ start: 0, end: 3 }]), remapVoiceSegments(diffVoiceText("abc", "abcY"), [{ start: 0, end: 3 }])]
    """
    assert run("voice_correction.js", "", code) == [[{"start": 1, "end": 4}], [{"start": 0, "end": 3}]]


def test_remap_segments_follows_replacement_inside_and_drops_deleted():
    code = """
    [
      remapVoiceSegments(diffVoiceText("前異臭後", "前Issue後"), [{ start: 1, end: 3 }]),
      remapVoiceSegments(diffVoiceText("前消す後", "前後"), [{ start: 1, end: 3 }]),
      normalizeVoiceSegments([{ start: 3, end: 5 }, { start: 0, end: 3 }, { start: 7, end: 7 }]),
    ]
    """
    assert run("voice_correction.js", "", code) == [[{"start": 1, "end": 6}], [], [{"start": 0, "end": 5}]]


def test_large_texts_fall_back_to_single_replacement():
    code = """
    const before = "x" + "あ".repeat(1100) + "y";
    const after = "x" + "い".repeat(1100) + "y";
    diffVoiceText(before, after)
    """
    assert run("voice_correction.js", "", code) == [{"oldStart": 1, "oldEnd": 1101, "newStart": 1, "newEnd": 1101}]


def test_filter_excludes_registered_wrong_ignoring_case_and_ignored_pairs():
    code = """
    const found = [{ wrong: "mr", correct: "MR" }, { wrong: "異臭", correct: "Issue" }, { wrong: "回発", correct: "開発" }];
    filterVoiceCorrections(found, [{ wrong: "Mr", correct: "MR" }], [voiceCorrectionKey({ wrong: "異臭", correct: "Issue" })])
    """
    assert run("voice_correction.js", "", code) == [pair("回発", "開発")]


def test_merge_suggestions_puts_new_first_and_drops_oldest():
    code = """
    const current = [{ wrong: "a", correct: "A" }, { wrong: "b", correct: "B" }, { wrong: "c", correct: "C" }];
    mergeVoiceCorrectionSuggestions(current, [{ wrong: "d", correct: "D" }, { wrong: "B", correct: "B" }], 3)
    """
    assert run("voice_correction.js", "", code) == [pair("d", "D"), pair("B", "B"), pair("a", "A")]


# 提案の表示先・localStorage・escapeHtmlの偽物（音声入力の操作の偽の画面に加える）
FAKE_SUGGESTION_DOM = """
var escapeHtml = (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
var stored = {};
var localStorage = { getItem: (k) => stored[k] ?? null, setItem: (k, v) => { stored[k] = v; } };
var postBodies = [];
var originalFetch = fetch;
fetch = async (url, init) => {
  if (init?.method === "POST") postBodies.push(JSON.parse(init.body));
  return originalFetch(url, init);
};
function speak(text) {
  if (!control.input.listening) elements.mic.fire("click");
  const r = created[created.length - 1];
  r.onresult({ resultIndex: 0, results: [result(text, true)] });
}
function shown() { return control.suggestions.map((s) => [s.wrong, s.correct]); }
"""


def run_control(code: str):
    return run(CONTROL_SCRIPTS, FAKE_RECOGNITION + FAKE_CONTROL_DOM + FAKE_SUGGESTION_DOM, code)


def test_status_html_includes_suggestions_container():
    html = run(CONTROL_SCRIPTS, "", 'renderVoiceStatusHtml("mr-voice-status")')
    assert 'id="mr-voice-status"' in html and 'id="mr-voice-status-corrections"' in html


def test_manual_fix_of_voice_text_is_proposed_once():
    code = """
    speak("回発を進める");
    textarea.value = "abc開発を進める";
    proposeVoiceInputCorrections(control);
    const first = shown();
    const html = elements["status-corrections"].innerHTML;
    const hidden = elements["status-corrections"].hidden;
    control.suggestions = [];
    proposeVoiceInputCorrections(control);
    ({ first, html, hidden, again: shown() })
    """
    result = run_control(code)
    assert result["first"] == [["回発", "開発"]]
    assert "『回発』→『開発』を辞書に追加しますか" in result["html"]
    assert ">追加</button>" in result["html"] and ">無視</button>" in result["html"]
    assert result["hidden"] is False
    assert result["again"] == []


def test_manual_edit_outside_voice_text_is_not_proposed():
    code = """
    speak("開発を進める");
    textarea.value = "xyz開発を進める";
    proposeVoiceInputCorrections(control);
    shown()
    """
    assert run_control(code) == []


def test_fix_between_voice_inputs_is_kept_until_proposal():
    code = """
    speak("回発を");
    textarea.value = "abc開発を";
    textarea.selectionStart = textarea.selectionEnd = textarea.value.length;
    speak("異臭で進める");
    const before = shown();
    textarea.value = "abc開発をIssueで進める";
    proposeVoiceInputCorrections(control);
    ({ before, after: shown() })
    """
    assert run_control(code) == {"before": [], "after": [["異臭", "Issue"], ["回発", "開発"]]}


def test_voice_text_after_moving_caret_is_tracked():
    code = """
    speak("末尾");
    textarea.selectionStart = textarea.selectionEnd = 1;
    speak("回発");
    textarea.value = "a開発bc末尾";
    proposeVoiceInputCorrections(control);
    shown()
    """
    assert run_control(code) == [["回発", "開発"]]


def test_registered_and_ignored_pairs_are_not_proposed():
    code = """
    (async () => {
      await loadVoiceDictionary();
      stored["claudeTower.voice.ignoredCorrections"] = JSON.stringify([voiceCorrectionKey({ wrong: "回発", correct: "開発" })]);
      speak("回発の異臭と課題");
      textarea.value = "abc開発のIssueと議題";
      proposeVoiceInputCorrections(control);
      return shown();
    })()
    """
    # 「異臭」は辞書の置き換えで「Issue」になるため、手で直した「課題」→「議題」と無視していない組のみが残る
    assert run_control(code) == [["課題", "議題"]]


def test_reset_discards_tracking():
    code = """
    speak("回発");
    resetVoiceInputCorrections(control);
    textarea.value = "abc開発";
    proposeVoiceInputCorrections(control);
    resetVoiceInputCorrections(null);
    shown()
    """
    assert run_control(code) == []


def test_suggestions_are_limited_and_new_ones_replace_old_ones():
    code = """
    speak("あxxい");
    textarea.value = "abcアxxイ";
    proposeVoiceInputCorrections(control);
    const first = shown();
    textarea.selectionStart = textarea.selectionEnd = textarea.value.length;
    speak("zうxxえ");
    textarea.value = "abcアxxイzウxxエ";
    proposeVoiceInputCorrections(control);
    ({ first, second: shown() })
    """
    assert run_control(code) == {
        "first": [["あ", "ア"], ["い", "イ"]],
        "second": [["う", "ウ"], ["え", "エ"], ["あ", "ア"]],
    }


def test_add_registers_pair_and_reloads_dictionary():
    code = """
    (async () => {
      speak("回発");
      textarea.value = "abc開発";
      proposeVoiceInputCorrections(control);
      const gets = fetchCalls.filter((c) => c[1] === "GET").length;
      await addVoiceSuggestion(control, control.suggestions[0]);
      return { postBodies, shown: shown(), reloaded: fetchCalls.filter((c) => c[1] === "GET").length - gets,
        html: elements["status-corrections"].innerHTML };
    })()
    """
    result = run_control(code)
    assert result["postBodies"] == [{"wrong": "回発", "correct": "開発"}]
    assert result["shown"] == []
    assert result["reloaded"] == 1
    assert "『回発』→『開発』を辞書に追加しました" in result["html"]


def test_add_failure_keeps_suggestion_with_reason():
    code = """
    (async () => {
      speak("回発");
      textarea.value = "abc開発";
      proposeVoiceInputCorrections(control);
      fetch = async () => ({ ok: false, statusText: "Conflict", json: async () => ({ detail: "登録済みです" }) });
      await addVoiceSuggestion(control, control.suggestions[0]);
      return { shown: shown(), error: control.suggestions[0].error, busy: control.suggestions[0].busy };
    })()
    """
    result = run_control(code)
    assert result["shown"] == [["回発", "開発"]]
    assert result["error"] == "追加できませんでした: 登録済みです"
    assert result["busy"] is False


def test_ignore_removes_suggestion_and_is_not_proposed_again():
    code = """
    speak("回発");
    textarea.value = "abc開発";
    proposeVoiceInputCorrections(control);
    ignoreVoiceSuggestion(control, control.suggestions[0]);
    const afterIgnore = shown();
    speak("、回発");
    textarea.value = "abc開発、開発";
    proposeVoiceInputCorrections(control);
    ({ afterIgnore, again: shown(), stored: JSON.parse(stored["claudeTower.voice.ignoredCorrections"]) })
    """
    result = run_control(code)
    assert result["afterIgnore"] == [] and result["again"] == []
    assert result["stored"] == [json.dumps(["回発", "開発"], ensure_ascii=False, separators=(",", ":"))]


def test_click_on_suggestion_buttons_dispatches_by_index():
    code = """
    var added = [];
    addVoiceSuggestion = (c, s) => added.push(s.wrong);
    speak("回発");
    textarea.value = "abc開発";
    proposeVoiceInputCorrections(control);
    const item = { dataset: { index: "0" } };
    const button = { dataset: { action: "add" }, closest: () => item };
    elements["status-corrections"].listeners.click[0]({ target: { closest: () => button } });
    added
    """
    assert run_control(code) == ["回発"]
