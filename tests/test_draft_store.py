"""入力中の内容の保存（app/static/draft_store.js）のテスト

Node.jsで偽のサーバー（fetch）・タイマー・入力欄を用意して実行し、
サーバーへの保存・読み直し・送信前の確定を確認する。
Node.jsが無い環境ではスキップする。
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "app" / "static" / "draft_store.js"
NODE = shutil.which("node")

RUNNER = r"""
const fs = require("fs");
const vm = require("vm");
const scenario = JSON.parse(fs.readFileSync(0, "utf8"));
let serverDraft = scenario.serverDraft ?? null;
const requests = [];
const heldGets = [];
const timers = new Map();
let nextTimer = 1;

function respond() {
  const content = serverDraft;
  return { ok: true, json: async () => ({ content }) };
}
async function fetch(url, options = {}) {
  const method = options.method || "GET";
  requests.push({ method, url, body: options.body ? JSON.parse(options.body).content : null });
  if (method === "PUT") {
    serverDraft = JSON.parse(options.body).content || null;
    return { ok: true, json: async () => ({ saved: true }) };
  }
  if (scenario.holdGet) return new Promise((resolve) => heldGets.push(() => resolve(respond())));
  return respond();
}

function makeTarget() {
  const listeners = {};
  return {
    listeners,
    addEventListener: (type, fn) => (listeners[type] ||= []).push(fn),
    fire: (type) => (listeners[type] || []).forEach((fn) => fn()),
  };
}
const windowTarget = makeTarget();
const documentTarget = makeTarget();
documentTarget.activeElement = null;
documentTarget.visibilityState = "visible";
const input = { ...makeTarget(), value: scenario.initial || "", isConnected: true };

const context = {
  fetch,
  window: windowTarget,
  document: documentTarget,
  setTimeout: (fn) => { const id = nextTimer++; timers.set(id, fn); return id; },
  clearTimeout: (id) => timers.delete(id),
  input,
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), context);

const settle = () => new Promise((resolve) => setImmediate(resolve));
const values = [];
(async () => {
  for (const step of scenario.steps) {
    if (step.op === "bind") vm.runInContext(`bindDraft(input, DRAFT_KINDS.${scenario.kind}, ${scenario.id})`, context);
    if (step.op === "type") { input.value = step.value; input.fire("input"); }
    if (step.op === "tick") { const fns = [...timers.values()]; timers.clear(); fns.forEach((fn) => fn()); }
    if (step.op === "blur") input.fire("blur");
    if (step.op === "focus") documentTarget.activeElement = input;
    if (step.op === "settle") await vm.runInContext(`settleDraft(DRAFT_KINDS.${scenario.kind}, ${scenario.id})`, context);
    if (step.op === "markSent") vm.runInContext(`markDraftSent(DRAFT_KINDS.${scenario.kind}, ${scenario.id}, ${JSON.stringify(step.value)})`, context);
    if (step.op === "serverSet") serverDraft = step.content;
    if (step.op === "visible") documentTarget.fire("visibilitychange");
    if (step.op === "releaseGet") heldGets.splice(0).forEach((fn) => fn());
    await settle();
    values.push(input.value);
  }
  process.stdout.write(JSON.stringify({ values, requests, serverDraft, pendingTimers: timers.size }));
})();
"""

pytestmark = pytest.mark.skipif(NODE is None, reason="Node.jsが無い")


def run(steps: list, **scenario) -> dict:
    scenario = {"kind": "mr", "id": 5, "steps": steps, **scenario}
    result = subprocess.run(
        [NODE, "-e", RUNNER, str(SCRIPT_PATH)],
        input=json.dumps(scenario),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(result.stdout)


def _bind():
    return {"op": "bind"}


def test_server_draft_overrides_initial_value():
    result = run([_bind()], initial="前回の指示", serverDraft="下書き")

    assert result["values"] == ["下書き"]
    assert result["requests"] == [{"method": "GET", "url": "/api/drafts/mr/5", "body": None}]


def test_initial_value_is_kept_without_draft():
    result = run([_bind()], kind="idea", id=7, initial="前回の観点")

    assert result["values"] == ["前回の観点"]
    assert result["requests"][0]["url"] == "/api/drafts/idea/7"


def test_typing_is_saved_once_after_pause():
    steps = [_bind(), {"op": "type", "value": "あ"}, {"op": "type", "value": "あい"}, {"op": "tick"}]
    result = run(steps, kind="cli", id=3)

    puts = [r for r in result["requests"] if r["method"] == "PUT"]
    assert puts == [{"method": "PUT", "url": "/api/drafts/cli/3", "body": "あい"}]
    assert result["serverDraft"] == "あい"


def test_blur_saves_without_waiting():
    result = run([_bind(), {"op": "type", "value": "途中"}, {"op": "blur"}])

    assert result["serverDraft"] == "途中"
    assert result["pendingTimers"] == 0


def test_settle_saves_pending_input_before_send():
    result = run([_bind(), {"op": "type", "value": "送る内容"}, {"op": "settle"}])

    assert result["serverDraft"] == "送る内容"
    assert result["pendingTimers"] == 0


def test_returning_to_page_shows_sent_value_after_other_device_sent():
    steps = [
        _bind(),
        {"op": "markSent", "value": "別端末で実行した指示"},
        {"op": "serverSet", "content": None},
        {"op": "visible"},
    ]
    result = run(steps, initial="前回の指示", serverDraft="古い下書き")

    assert result["values"][0] == "古い下書き"
    assert result["values"][-1] == "別端末で実行した指示"


def test_returning_to_page_shows_draft_typed_on_other_device():
    steps = [_bind(), {"op": "serverSet", "content": "別端末の入力"}, {"op": "visible"}]
    result = run(steps, initial="前回の指示")

    assert result["values"][-1] == "別端末の入力"


def test_focused_input_is_not_reloaded():
    steps = [_bind(), {"op": "focus"}, {"op": "serverSet", "content": "別端末の入力"}, {"op": "visible"}]
    result = run(steps, initial="入力中")

    assert result["values"][-1] == "入力中"


def test_typing_during_load_keeps_typed_value():
    steps = [_bind(), {"op": "type", "value": "先に入力"}, {"op": "releaseGet"}]
    result = run(steps, serverDraft="古い下書き", holdGet=True)

    assert result["values"][-1] == "先に入力"
