import json
import os
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import sessionmaker

import worker.main as worker_main
from app.routes import projects
from core import issue_close_checks as close_checks
from core.claude_prompts import AGENT_POLICY_PROMPT
from core.db import init_db, make_engine
from core.models import ExecutionJob, Project, Subtask
from core.reports import NARROW_HIDE_CLASS, REPORT_COMMON_STYLE, add_report_common_style


@pytest.fixture
def session_factory(tmp_path, monkeypatch):
    engine = make_engine(str(tmp_path / "test.db"))
    init_db(bind=engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(projects, "SessionLocal", factory)
    with factory() as session:
        session.add(
            Project(name="p", github_repo="owner/repo", repo_path="x", default_branch="master")
        )
        session.commit()
    return factory


def _add_job(factory, state="resolved", issue_number=5) -> int:
    with factory() as session:
        subtask = Subtask(
            project_id=1,
            github_issue_number=issue_number,
            title="t",
            instruction="",
            branch_name=f"b-{issue_number}-{state}-{session.query(Subtask).count()}",
            lifecycle_state=state,
        )
        session.add(subtask)
        session.flush()
        job = ExecutionJob(subtask_id=subtask.id, status="succeeded")
        session.add(job)
        session.commit()
        return job.id


def _apply(factory, job_id, issue_number=5, **changes):
    close_checks.apply_close_check_changes(
        1, issue_number, job_id, close_checks.CloseCheckChanges(**changes), factory
    )


def _list(issue_number=5):
    return projects.get_issue_close_checks(1, issue_number)


def _check(check_id, checked=True, issue_number=5):
    return projects.put_issue_close_check(
        1, issue_number, check_id, projects.CloseCheckRequest(checked=checked)
    )


def _write_file(tmp_path, data):
    path = tmp_path / close_checks.CLOSE_CHECKS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_load_changes_reads_add_uncheck_remove(tmp_path):
    _write_file(tmp_path, {"add": ["  画面を確認  ", "", 3], "uncheck": [1, "2", True], "remove": [4]})

    changes = close_checks.load_close_check_changes(str(tmp_path))

    assert changes == close_checks.CloseCheckChanges(add=["画面を確認"], uncheck=[1], remove=[4])


def test_load_changes_treats_string_array_as_add(tmp_path):
    _write_file(tmp_path, ["A", "B"])

    assert close_checks.load_close_check_changes(str(tmp_path)).add == ["A", "B"]


@pytest.mark.parametrize("content", [None, "{broken", "3"])
def test_load_changes_is_empty_when_missing_or_invalid(tmp_path, content):
    if content is not None:
        path = tmp_path / close_checks.CLOSE_CHECKS_FILE
        path.parent.mkdir(parents=True)
        path.write_text(content, encoding="utf-8")

    assert close_checks.load_close_check_changes(str(tmp_path)) == close_checks.CloseCheckChanges()


def test_load_changes_limits_count_and_length(tmp_path):
    _write_file(tmp_path, {"add": ["x" * 1000] * 100})

    added = close_checks.load_close_check_changes(str(tmp_path)).add

    assert len(added) == close_checks.MAX_ADDED_CHECKS
    assert len(added[0]) == close_checks.MAX_CHECK_TEXT_LENGTH


def test_checks_accumulate_on_issue_across_mrs(session_factory):
    _apply(session_factory, _add_job(session_factory), add=["A", "B"])
    _apply(session_factory, _add_job(session_factory), add=["B", "C", "C"])

    assert [(c["text"], c["checked"]) for c in _list()] == [("A", False), ("B", False), ("C", False)]


def test_later_mr_unchecks_and_removes_existing_checks(session_factory):
    _apply(session_factory, _add_job(session_factory), add=["A", "B", "C"])
    a, b, c = (x["id"] for x in _list())
    _check(a)
    _check(b)

    _apply(session_factory, _add_job(session_factory), uncheck=[a], remove=[c])

    assert [(x["text"], x["checked"]) for x in _list()] == [("A", False), ("B", True)]


def test_changes_ignore_checks_of_other_issue(session_factory):
    _apply(session_factory, _add_job(session_factory, issue_number=6), issue_number=6, add=["別Issue"])
    other_id = _list(6)[0]["id"]
    _check(other_id, issue_number=6)

    _apply(session_factory, _add_job(session_factory), uncheck=[other_id], remove=[other_id])

    assert _list(6) == [{"id": other_id, "text": "別Issue", "checked": True}]


def test_check_update_rejects_other_issue(session_factory):
    _apply(session_factory, _add_job(session_factory), add=["A"])

    with pytest.raises(HTTPException) as exc:
        _check(_list()[0]["id"], issue_number=6)

    assert exc.value.status_code == 404


def test_checks_of_canceled_mr_are_excluded(session_factory):
    _apply(session_factory, _add_job(session_factory, state="canceled"), add=["取消"])
    _apply(session_factory, _add_job(session_factory), add=["A"])

    assert [c["text"] for c in _list()] == ["A"]
    assert projects.get_mr_counts(1)[5]["unchecked_close_checks"] == 1


def test_close_issue_rejected_until_all_checks_checked(session_factory, monkeypatch):
    closed = []
    monkeypatch.setattr(projects, "close_issue", lambda *args: closed.append(args))
    _apply(session_factory, _add_job(session_factory, state="merged"), add=["A", "B"])
    a, b = (x["id"] for x in _list())
    _check(a)

    with pytest.raises(HTTPException) as exc:
        projects.close_project_issue(1, 5)
    _check(b)
    projects.close_project_issue(1, 5)

    assert exc.value.status_code == 409
    assert closed == [("owner/repo", 5)]


def test_build_prompt_lists_existing_checks():
    prompt = close_checks.build_close_checks_prompt(
        [{"id": 3, "text": "画面|確認\n2行目", "checked": True}, {"id": 4, "text": "B", "checked": False}]
    )

    assert "| 3 | 済 | 画面\\|確認 2行目 |" in prompt
    assert "| 4 | 未 | B |" in prompt


def test_build_prompt_without_checks():
    assert "まだクローズ確認項目がない" in close_checks.build_close_checks_prompt([])


def test_worker_applies_changes_only_when_file_updated(tmp_path, monkeypatch):
    applied = []
    monkeypatch.setattr(worker_main, "apply_close_check_changes", lambda *args: applied.append(args))
    subtask = SimpleNamespace(project_id=1, github_issue_number=5)
    _write_file(tmp_path, {"add": ["前回"]})
    stamp = close_checks.close_checks_file_stamp(str(tmp_path))

    worker_main._save_close_checks(1, subtask, str(tmp_path), stamp)
    _write_file(tmp_path, {"add": ["今回"]})
    os.utime(tmp_path / close_checks.CLOSE_CHECKS_FILE, ns=(stamp + 10**9, stamp + 10**9))
    worker_main._save_close_checks(2, subtask, str(tmp_path), stamp)

    assert [(a[2], a[3].add) for a in applied] == [(2, ["今回"])]


def test_worker_skips_when_file_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(worker_main, "apply_close_check_changes", lambda *args: pytest.fail("not expected"))

    worker_main._save_close_checks(1, SimpleNamespace(project_id=1, github_issue_number=5), str(tmp_path), None)


def test_add_report_common_style_inserts_before_head_end():
    html = "<html><head><style>x</style></HEAD><body></body></html>"

    result = add_report_common_style(html)

    assert result == f"<html><head><style>x</style>{REPORT_COMMON_STYLE}</HEAD><body></body></html>"


def test_add_report_common_style_prepends_without_head():
    assert add_report_common_style("<p>a</p>") == f"{REPORT_COMMON_STYLE}<p>a</p>"


def test_agent_prompt_puts_risks_first_and_separates_close_checks():
    sections = AGENT_POLICY_PROMPT.split("この順に含む")[1]

    assert sections.index("1. 残課題、リスク") < sections.index("2. 対象Issue")
    assert f'class="{NARROW_HIDE_CLASS}"' in AGENT_POLICY_PROMPT
    assert close_checks.CLOSE_CHECKS_FILE.as_posix() in AGENT_POLICY_PROMPT
    for key in ("add", "uncheck", "remove"):
        assert f"- {key}：" in AGENT_POLICY_PROMPT
