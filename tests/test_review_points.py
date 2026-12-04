import json

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import sessionmaker

from app.routes import jobs, projects
from core import review_points
from core.claude_prompts import AGENT_POLICY_PROMPT
from core.db import init_db, make_engine
from core.models import ExecutionJob, Project, Subtask
from core.reports import NARROW_HIDE_CLASS, REPORT_COMMON_STYLE, add_report_common_style


@pytest.fixture
def session_factory(tmp_path, monkeypatch):
    engine = make_engine(str(tmp_path / "test.db"))
    init_db(bind=engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(jobs, "SessionLocal", factory)
    monkeypatch.setattr(projects, "SessionLocal", factory)
    with factory() as session:
        session.add(
            Project(name="p", github_repo="owner/repo", repo_path="x", default_branch="master")
        )
        session.commit()
    return factory


def _add_subtask_with_job(factory, state="resolved", issue_number=5) -> int:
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


def _write_points(tmp_path, data):
    path = tmp_path / review_points.REVIEW_POINTS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_load_review_points_reads_strings_only(tmp_path):
    _write_points(tmp_path, ["  画面を確認  ", "", 3, "テストを確認"])

    assert review_points.load_review_points(str(tmp_path)) == ["画面を確認", "テストを確認"]


@pytest.mark.parametrize("content", [None, "{broken", '{"a": 1}'])
def test_load_review_points_returns_empty_when_missing_or_invalid(tmp_path, content):
    if content is not None:
        path = tmp_path / review_points.REVIEW_POINTS_FILE
        path.parent.mkdir(parents=True)
        path.write_text(content, encoding="utf-8")

    assert review_points.load_review_points(str(tmp_path)) == []


def test_load_review_points_limits_count_and_length(tmp_path):
    _write_points(tmp_path, ["x" * 1000] * 100)

    points = review_points.load_review_points(str(tmp_path))

    assert len(points) == review_points.MAX_REVIEW_POINTS
    assert len(points[0]) == review_points.MAX_REVIEW_POINT_LENGTH


def test_review_points_route_lists_and_updates_check(session_factory):
    job_id = _add_subtask_with_job(session_factory)
    review_points.save_review_points(job_id, ["A", "B"], session_factory)

    points = jobs.get_job_review_points(job_id)
    updated = jobs.put_job_review_point(
        job_id, points[1]["id"], jobs.ReviewPointCheckRequest(checked=True)
    )

    assert [p["text"] for p in points] == ["A", "B"]
    assert updated["checked"] is True
    assert [p["checked"] for p in jobs.get_job_review_points(job_id)] == [False, True]


def test_review_point_update_rejects_other_job(session_factory):
    job_id = _add_subtask_with_job(session_factory)
    other_job_id = _add_subtask_with_job(session_factory)
    review_points.save_review_points(job_id, ["A"], session_factory)
    point_id = jobs.get_job_review_points(job_id)[0]["id"]

    with pytest.raises(HTTPException) as exc:
        jobs.put_job_review_point(other_job_id, point_id, jobs.ReviewPointCheckRequest(checked=True))

    assert exc.value.status_code == 404


def test_unchecked_count_targets_latest_job_and_skips_canceled(session_factory):
    old_job_id = _add_subtask_with_job(session_factory)
    review_points.save_review_points(old_job_id, ["古い項目"], session_factory)
    with session_factory() as session:
        session.add(ExecutionJob(subtask_id=1, status="succeeded"))
        session.commit()
    latest_job_id = old_job_id + 1
    review_points.save_review_points(latest_job_id, ["A", "B"], session_factory)
    jobs.put_job_review_point(
        latest_job_id,
        jobs.get_job_review_points(latest_job_id)[0]["id"],
        jobs.ReviewPointCheckRequest(checked=True),
    )
    canceled_job_id = _add_subtask_with_job(session_factory, state="canceled")
    review_points.save_review_points(canceled_job_id, ["取消"], session_factory)
    other_issue_job_id = _add_subtask_with_job(session_factory, issue_number=6)
    review_points.save_review_points(other_issue_job_id, ["別Issue"], session_factory)

    assert projects.get_issue_unchecked_review_points(1, 5) == {"count": 1}


def test_unchecked_count_is_zero_without_subtasks(session_factory):
    assert projects.get_issue_unchecked_review_points(1, 99) == {"count": 0}


def test_add_report_common_style_inserts_before_head_end():
    html = "<html><head><style>x</style></HEAD><body></body></html>"

    result = add_report_common_style(html)

    assert result == f"<html><head><style>x</style>{REPORT_COMMON_STYLE}</HEAD><body></body></html>"


def test_add_report_common_style_prepends_without_head():
    assert add_report_common_style("<p>a</p>") == f"{REPORT_COMMON_STYLE}<p>a</p>"


def test_agent_prompt_puts_risks_first_and_separates_review_points():
    sections = AGENT_POLICY_PROMPT.split("この順に含む")[1]

    assert sections.index("1. 残課題、リスク") < sections.index("2. 対象Issue")
    assert f'class="{NARROW_HIDE_CLASS}"' in AGENT_POLICY_PROMPT
    assert str(review_points.REVIEW_POINTS_FILE.as_posix()) in AGENT_POLICY_PROMPT
