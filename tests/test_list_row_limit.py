"""一覧の行数制限（app/static/list_row_limit.js）のテスト

Node.jsで偽の一覧要素を用意して実行し、上限行までの高さへの制限と解除を確認する。
Node.jsが無い環境ではスキップする。
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "app" / "static" / "list_row_limit.js"
NODE = shutil.which("node")

# 一覧の上端をlistTop、行の高さをrowHeight・行の下余白をrowMarginとして行を縦に並べる
RUNNER = r"""
const fs = require("fs");
const vm = require("vm");
const scenario = JSON.parse(fs.readFileSync(0, "utf8"));

function makeClassList(initial) {
  const tokens = new Set(initial);
  return {
    contains: (t) => tokens.has(t),
    add: (t) => tokens.add(t),
    remove: (t) => tokens.delete(t),
    has: (t) => tokens.has(t),
  };
}

const listTop = 100;
const rows = Array.from({ length: scenario.rowCount }, (_, i) => ({
  getBoundingClientRect: () => ({
    bottom: listTop - scenario.scrollTop + (i + 1) * scenario.rowHeight + i * scenario.rowMargin,
  }),
  marginBottom: `${scenario.rowMargin}px`,
}));
const list = {
  children: rows,
  classList: makeClassList(scenario.limitedBefore ? ["list-row-limited"] : []),
  style: { maxHeight: scenario.limitedBefore ? "999px" : "" },
  offsetParent: scenario.hidden ? null : {},
  scrollTop: scenario.scrollTop,
  getBoundingClientRect: () => ({ top: listTop }),
};

const context = {
  document: {
    documentElement: {},
    getElementById: () => null,
    querySelectorAll: () => [list],
  },
  window: { addEventListener: () => {} },
  getComputedStyle: (el) =>
    el === context.document.documentElement
      ? { getPropertyValue: () => ` ${scenario.limit}` }
      : { marginBottom: el.marginBottom },
  requestAnimationFrame: (fn) => fn(),
  MutationObserver: class { observe() {} },
  Number,
  Math,
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), context);
vm.runInContext("applyAllListRowLimits()", context);
process.stdout.write(
  JSON.stringify({ limited: list.classList.has("list-row-limited"), maxHeight: list.style.maxHeight }),
);
"""


def run_limit(**overrides) -> dict:
    scenario = {
        "limit": 8,
        "rowCount": 8,
        "rowHeight": 40,
        "rowMargin": 8,
        "scrollTop": 0,
        "hidden": False,
        "limitedBefore": False,
        **overrides,
    }
    result = subprocess.run(
        [NODE, "-e", RUNNER, str(SCRIPT_PATH)],
        input=json.dumps(scenario),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(result.stdout)


pytestmark = pytest.mark.skipif(NODE is None, reason="Node.jsが無い")


def test_rows_within_limit_are_not_limited():
    assert run_limit(rowCount=8) == {"limited": False, "maxHeight": ""}


def test_rows_over_limit_are_limited_to_limit_rows():
    # 8行分の高さ＋8行目の下余白まで
    assert run_limit(rowCount=9) == {"limited": True, "maxHeight": f"{8 * 40 + 8 * 8}px"}


def test_scrolled_list_keeps_same_height():
    assert run_limit(rowCount=20, scrollTop=150)["maxHeight"] == f"{8 * 40 + 8 * 8}px"


def test_limit_is_released_when_rows_decrease():
    assert run_limit(rowCount=3, limitedBefore=True) == {"limited": False, "maxHeight": ""}


def test_hidden_list_is_left_for_remeasure():
    assert run_limit(rowCount=20, hidden=True) == {"limited": False, "maxHeight": ""}


def test_limit_follows_css_variable():
    assert run_limit(limit=3, rowCount=5)["maxHeight"] == f"{3 * 40 + 3 * 8}px"
