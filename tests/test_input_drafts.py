"""入力中の内容（下書き）のサーバー保存のテスト

保存・取得・削除と、開始・送信の受け付け時に下書きを消すことを確認する。
"""

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker

from app.routes import drafts, subtasks
from core import cli_session, idea_sessions
from core.db import init_db, make_engine
from core.input_drafts import DRAFT_MAX_LENGTH, DraftKind, get_draft, save_draft
from core.models import Project, Subtask


@pytest.fixture
def session_factory(tmp_path, monkeypatch):
    engine = make_engine(str(tmp_path / "test.db"))
    init_db(bind=engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(drafts, "SessionLocal", factory)
    monkeypatch.setattr(subtasks, "SessionLocal", factory)
    with factory() as session:
        session.add(Project(id=1, name="p", github_repo="owner/repo", repo_path="C:/repo", default_branch="master"))
        session.commit()
    return factory


def _put(kind, target_id, content):
    return drafts.put_input_draft(kind, target_id, drafts.SaveDraftRequest(content=content))


def _stored(factory, kind, target_id):
    with factory() as session:
        return get_draft(session, kind, target_id)


def test_draft_is_saved_and_returned_per_item(session_factory):
    _put(DraftKind.MR, 5, "下書き")
    _put(DraftKind.MR, 5, "下書き2")
    _put(DraftKind.CLI, 5, "別の欄")

    assert drafts.get_input_draft(DraftKind.MR, 5) == {"content": "下書き2"}
    assert drafts.get_input_draft(DraftKind.CLI, 5) == {"content": "別の欄"}
    assert drafts.get_input_draft(DraftKind.IDEA, 5) == {"content": None}


def test_empty_draft_removes_saved_draft(session_factory):
    _put(DraftKind.IDEA, 2, "観点")
    _put(DraftKind.IDEA, 2, "")

    assert drafts.get_input_draft(DraftKind.IDEA, 2) == {"content": None}


def test_too_long_draft_is_rejected():
    with pytest.raises(ValidationError):
        drafts.SaveDraftRequest(content="x" * (DRAFT_MAX_LENGTH + 1))


def _add_subtask(factory) -> int:
    with factory() as session:
        subtask = Subtask(
            project_id=1,
            github_issue_number=5,
            title="t",
            instruction="前回の指示",
            branch_name="issue-5-x",
            lifecycle_state="draft",
        )
        session.add(subtask)
        session.commit()
        return subtask.id


def test_execute_with_instruction_removes_draft(session_factory):
    subtask_id = _add_subtask(session_factory)
    _put(DraftKind.MR, subtask_id, "入力中の指示")

    subtasks.execute_subtask(subtask_id, subtasks.ExecuteSubtaskRequest(instruction="実行する指示"))

    assert _stored(session_factory, DraftKind.MR, subtask_id) is None
    with session_factory() as session:
        assert session.get(Subtask, subtask_id).instruction == "実行する指示"


def test_rejected_execute_keeps_draft(session_factory):
    subtask_id = _add_subtask(session_factory)
    subtasks.execute_subtask(subtask_id, subtasks.ExecuteSubtaskRequest(instruction="1回目"))
    _put(DraftKind.MR, subtask_id, "入力中の指示")

    with pytest.raises(HTTPException):
        subtasks.execute_subtask(subtask_id, subtasks.ExecuteSubtaskRequest(instruction="2回目"))

    assert _stored(session_factory, DraftKind.MR, subtask_id) == "入力中の指示"


def test_cli_message_removes_draft(session_factory):
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]
    with session_factory() as session:
        save_draft(session, DraftKind.CLI, session_id, "入力中")
        session.commit()

    cli_session._claim_turn(session_id, "送る内容", session_factory)

    assert _stored(session_factory, DraftKind.CLI, session_id) is None


def test_idea_run_removes_draft(session_factory):
    item_id = idea_sessions.create_session(1, "観点", session_factory=session_factory)["id"]
    with session_factory() as session:
        save_draft(session, DraftKind.IDEA, item_id, "入力中")
        session.commit()

    idea_sessions.run_session(item_id, "観点A", session_factory=session_factory)

    assert _stored(session_factory, DraftKind.IDEA, item_id) is None
