import asyncio
import threading

import pytest
from claude_agent_sdk import (
    AssistantMessage,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)
from sqlalchemy.orm import sessionmaker

from core import cli_attachments as cli_attachments
from core import cli_permission_requests
from core import cli_session
from core.attachments import AttachmentError
from core.cli_session import CliMessageRole, CliSessionStatus
from core.cli_created_mrs import record_created_mr
from core.db import init_db, make_engine
from core.models import CliMessage, CliSession, Project, Subtask
from core.repo_items import ItemState, RepoItemClosed, RepoItemInvalid, RepoItemNotFound


@pytest.fixture
def session_factory(tmp_path):
    engine = make_engine(str(tmp_path / "test.db"))
    init_db(bind=engine)
    factory = sessionmaker(bind=engine)
    with factory() as session:
        session.add(Project(id=1, name="p", github_repo="owner/repo", repo_path="C:/repo", default_branch="master"))
        session.commit()
    return factory


@pytest.fixture(autouse=True)
def clear_cancellers():
    """テストごとに対話のIDが重なるため、中断の目印を残さない"""
    cli_session._turn_cancellers.clear()
    cli_permission_requests._requests.clear()
    yield
    cli_session._turn_cancellers.clear()
    cli_permission_requests._requests.clear()


def _assistant(*blocks):
    return AssistantMessage(content=list(blocks), model="m")


def _result(is_error, result="r"):
    return ResultMessage(
        subtype="success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=is_error,
        num_turns=1,
        session_id="s",
        result=result,
    )


def test_message_entries_extracts_text_and_tool_use():
    message = _assistant(
        TextBlock(text="調べます"),
        TextBlock(text="  "),
        ToolUseBlock(id="t", name="Bash", input={"command": "git status"}),
    )

    assert cli_session.message_entries(message) == [
        (CliMessageRole.ASSISTANT, "調べます"),
        (CliMessageRole.TOOL, "Bash: git status"),
    ]


def test_message_entries_extracts_tool_results_from_user_message():
    message = UserMessage(
        content=[
            ToolResultBlock(tool_use_id="a", content="出力", is_error=False),
            ToolResultBlock(tool_use_id="b", content=[{"type": "text", "text": "拒否しました"}], is_error=True),
            ToolResultBlock(tool_use_id="c", content=None, is_error=True),
            ToolResultBlock(tool_use_id="d", content=[{"type": "image"}], is_error=False),
        ]
    )

    assert cli_session.message_entries(message) == [
        (CliMessageRole.TOOL_RESULT, "出力"),
        (CliMessageRole.TOOL_ERROR, "拒否しました"),
        (CliMessageRole.TOOL_ERROR, cli_session.TOOL_ERROR_MESSAGE),
    ]


def test_message_entries_ignores_user_text_message():
    assert cli_session.message_entries(UserMessage(content="質問")) == []


def test_truncate_tool_result_keeps_short_text():
    assert cli_session.truncate_tool_result("a\nb\n") == "a\nb"


def test_truncate_tool_result_limits_lines_and_length():
    lines = "\n".join(f"line{i}" for i in range(cli_session.TOOL_RESULT_MAX_LINES + 5))
    kept = "\n".join(lines.splitlines()[: cli_session.TOOL_RESULT_MAX_LINES])
    omitted = cli_session.TOOL_RESULT_OMITTED_MESSAGE.format(count=len(lines) - len(kept))
    assert cli_session.truncate_tool_result(lines) == f"{kept}\n{omitted}"

    long_text = "x" * (cli_session.TOOL_RESULT_MAX_LENGTH + 10)
    assert cli_session.truncate_tool_result(long_text) == (
        "x" * cli_session.TOOL_RESULT_MAX_LENGTH + "\n" + cli_session.TOOL_RESULT_OMITTED_MESSAGE.format(count=10)
    )


def test_message_entries_shows_result_only_on_error():
    assert cli_session.message_entries(_result(False)) == []
    assert cli_session.message_entries(_result(True, "失敗")) == [(CliMessageRole.ERROR, "失敗")]


def test_run_claude_for_dialog_passes_dialog_denied_tools_and_ask_user(monkeypatch):
    captured = {}

    async def fake_run_claude(prompt, worktree, **kwargs):
        captured.update(kwargs)
        return "s", "done"

    async def ask_user(tool_name, tool_input, reason):
        return None

    monkeypatch.setattr(cli_session, "run_claude", fake_run_claude)
    target = {"project_id": 1, "repo_path": "repo", "resume": None}
    asyncio.run(cli_session._run_claude_for_dialog("hi", target, None, ask_user))
    assert captured["denied_tools"] == cli_session.CLI_DIALOG_DENIED_TOOLS
    assert "AskUserQuestion" in captured["denied_tools"]
    assert captured["ask_user"] is ask_user
    assert list(captured["mcp_servers"]) == [cli_session.TOWER_SERVER_NAME]


def test_run_claude_for_dialog_binds_tower_tools_to_dialog(monkeypatch):
    built = []

    async def fake_run_claude(prompt, worktree, **kwargs):
        return "s", "done"

    monkeypatch.setattr(cli_session, "run_claude", fake_run_claude)
    monkeypatch.setattr(cli_session, "build_tower_server", lambda *args: built.append(args) or {})
    target = {"cli_session_id": 5, "project_id": 1, "repo_path": "repo", "resume": None}
    asyncio.run(cli_session._run_claude_for_dialog("hi", target, None, None))
    assert built == [(1, 5)]


def test_get_session_returns_created_mrs_in_created_order(session_factory):
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]
    other_id = cli_session.create_session(1, "別件", session_factory=session_factory)["id"]
    with session_factory() as session:
        session.add_all(
            [
                Subtask(id=10, project_id=1, github_issue_number=7, title="題名ー①", instruction="",
                        branch_name="b1", github_pr_number=21, lifecycle_state="draft"),
                Subtask(id=11, project_id=1, github_issue_number=8, title="別ー①", instruction="",
                        branch_name="b2", github_pr_number=22, lifecycle_state="draft"),
            ]
        )
        session.commit()
    record_created_mr(session_id, 11, session_factory)
    record_created_mr(other_id, 10, session_factory)
    record_created_mr(session_id, 10, session_factory)

    state = cli_session.get_session(session_id, session_factory=session_factory)

    assert state["created_mrs"] == [
        {"id": 11, "title": "別ー①", "github_issue_number": 8, "github_pr_number": 22, "after_message_id": None},
        {"id": 10, "title": "題名ー①", "github_issue_number": 7, "github_pr_number": 21, "after_message_id": None},
    ]


def _add_cli_message(session_factory, cli_session_id: int, content: str) -> int:
    with session_factory() as session:
        message = CliMessage(cli_session_id=cli_session_id, role=CliMessageRole.USER, content=content)
        session.add(message)
        session.commit()
        return message.id


def test_created_mr_is_placed_after_last_message_of_its_dialog(session_factory):
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]
    other_id = cli_session.create_session(1, "別件", session_factory=session_factory)["id"]
    with session_factory() as session:
        session.add(Subtask(id=10, project_id=1, github_issue_number=7, title="題名ー①", instruction="",
                            branch_name="b1", github_pr_number=21, lifecycle_state="draft"))
        session.commit()
    first_id = _add_cli_message(session_factory, session_id, "MRを作って")
    _add_cli_message(session_factory, other_id, "別の対話の発言")
    record_created_mr(session_id, 10, session_factory)
    _add_cli_message(session_factory, session_id, "作成後の発言")

    state = cli_session.get_session(session_id, after_id=first_id, session_factory=session_factory)

    assert state["created_mrs"][0]["after_message_id"] == first_id
    assert [m["content"] for m in state["messages"]] == ["作成後の発言"]


def test_create_session_rejects_unknown_project(session_factory):
    with pytest.raises(RepoItemNotFound):
        cli_session.create_session(99, "調査", session_factory=session_factory)


def test_create_session_rejects_empty_title(session_factory):
    with pytest.raises(RepoItemInvalid):
        cli_session.create_session(1, "  ", session_factory=session_factory)


def test_create_session_is_open_with_stripped_title(session_factory):
    created = cli_session.create_session(1, " 調査 ", session_factory=session_factory)

    assert (created["title"], created["state"], created["status"]) == ("調査", ItemState.OPEN, CliSessionStatus.IDLE)


def test_list_sessions_filters_by_state_newest_first(session_factory):
    first = cli_session.create_session(1, "1件目", session_factory=session_factory)["id"]
    second = cli_session.create_session(1, "2件目", session_factory=session_factory)["id"]
    closed = cli_session.create_session(1, "閉じる", session_factory=session_factory)["id"]
    cli_session.update_session(closed, state=ItemState.CLOSED, session_factory=session_factory)

    opened = cli_session.list_sessions(1, ItemState.OPEN, session_factory=session_factory)
    closed_list = cli_session.list_sessions(1, ItemState.CLOSED, session_factory=session_factory)

    assert [s["id"] for s in opened] == [second, first]
    assert [s["id"] for s in closed_list] == [closed]


def test_update_session_changes_only_given_values(session_factory):
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]

    renamed = cli_session.update_session(session_id, title="再調査", session_factory=session_factory)

    assert (renamed["title"], renamed["state"]) == ("再調査", ItemState.OPEN)


def test_claim_turn_rejects_closed_session(session_factory):
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]
    cli_session.update_session(session_id, state=ItemState.CLOSED, session_factory=session_factory)

    with pytest.raises(RepoItemClosed):
        cli_session._claim_turn(session_id, "質問", session_factory)


def _claim(session_factory, text="こんにちは"):
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]
    target = cli_session._claim_turn(session_id, text, session_factory)
    return session_id, target


def test_claim_turn_records_user_message_and_rejects_while_running(session_factory):
    session_id, target = _claim(session_factory)

    assert target == {"cli_session_id": session_id, "project_id": 1, "repo_path": "C:/repo", "resume": None}
    state = cli_session.get_session(session_id, session_factory=session_factory)
    assert state["status"] == CliSessionStatus.RUNNING
    assert [(m["role"], m["content"]) for m in state["messages"]] == [(CliMessageRole.USER, "こんにちは")]
    with pytest.raises(cli_session.CliSessionBusy):
        cli_session._claim_turn(session_id, "続き", session_factory)


def test_claim_turn_records_attachment_names_without_paths(session_factory):
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]
    attachment = {"id": "S1", "filename": "画面.png", "path": "C:/x/S1/画面.png", "is_image": True}

    cli_session._claim_turn(session_id, "S1を見て", session_factory, [attachment])

    state = cli_session.get_session(session_id, session_factory=session_factory)
    assert state["messages"][0]["attachments"] == [{"id": "S1", "filename": "画面.png", "is_image": True}]


def test_send_message_rejects_unknown_attachment_without_recording(session_factory, tmp_path, monkeypatch):
    monkeypatch.setattr(cli_attachments.settings, "worktree_base_dir", str(tmp_path))
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]

    with pytest.raises(AttachmentError):
        cli_session.send_message(session_id, "S1を見て", ["S1"], session_factory=session_factory)

    state = cli_session.get_session(session_id, session_factory=session_factory)
    assert (state["status"], state["messages"]) == (CliSessionStatus.IDLE, [])


def test_send_message_passes_prompt_with_attachment_table(session_factory, tmp_path, monkeypatch):
    monkeypatch.setattr(cli_attachments.settings, "worktree_base_dir", str(tmp_path))
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]
    cli_attachments.save_cli_attachment(session_id, "a.png", b"1")
    started = []

    class FakeThread:
        def __init__(self, target, args, daemon):
            started.append(args)

        def start(self):
            pass

    monkeypatch.setattr(cli_session.threading, "Thread", FakeThread)

    cli_session.send_message(session_id, "S1を見て", ["S1"], session_factory=session_factory)

    prompt = started[0][1]
    assert prompt.startswith("S1を見て\n")
    assert str(tmp_path / "cli-attachments" / str(session_id) / "S1" / "a.png") in prompt
    state = cli_session.get_session(session_id, session_factory=session_factory)
    assert state["messages"][0]["content"] == "S1を見て"


def test_run_turn_records_reply_and_keeps_claude_session(session_factory):
    session_id, target = _claim(session_factory)

    async def fake_runner(text, target, on_message, ask_user):
        on_message(_assistant(TextBlock(text=f"{text}への応答")))
        return "claude-1"

    cli_session.run_turn(session_id, "こんにちは", target, session_factory, fake_runner)

    state = cli_session.get_session(session_id, after_id=1, session_factory=session_factory)
    assert state["status"] == CliSessionStatus.IDLE
    assert [m["content"] for m in state["messages"]] == ["こんにちはへの応答"]
    assert cli_session._claim_turn(session_id, "続き", session_factory)["resume"] == "claude-1"


def test_run_turn_records_error_and_returns_to_idle(session_factory):
    session_id, target = _claim(session_factory)

    async def failing_runner(text, target, on_message, ask_user):
        raise RuntimeError("CLIが見つからない")

    cli_session.run_turn(session_id, "こんにちは", target, session_factory, failing_runner)

    state = cli_session.get_session(session_id, after_id=1, session_factory=session_factory)
    assert state["status"] == CliSessionStatus.IDLE
    assert [(m["role"], m["content"]) for m in state["messages"]] == [(CliMessageRole.ERROR, "CLIが見つからない")]


def _blocking_runner(started: threading.Event, claude_session_id="claude-1"):
    """開始を通知し、中断されるまで応答を続けるClaude実行"""

    async def runner(text, target, on_message, ask_user):
        on_message(SystemMessage(subtype="init", data={"session_id": claude_session_id}))
        started.set()
        await asyncio.sleep(60)
        return claude_session_id

    return runner


def test_interrupt_turn_returns_to_idle_and_accepts_next_message(session_factory):
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]
    started = threading.Event()
    thread = cli_session.send_message(
        session_id, "調べて", session_factory=session_factory, claude_runner=_blocking_runner(started)
    )
    assert started.wait(5)

    cli_session.interrupt_turn(session_id, session_factory)
    thread.join(5)

    assert not thread.is_alive()
    state = cli_session.get_session(session_id, after_id=1, session_factory=session_factory)
    assert state["status"] == CliSessionStatus.IDLE
    assert [m["content"] for m in state["messages"]] == [cli_session.INTERRUPTED_BY_USER_MESSAGE]
    assert cli_session._claim_turn(session_id, "続き", session_factory)["resume"] == "claude-1"


def test_interrupt_before_claude_starts_cancels_on_start(session_factory):
    session_id, target = _claim(session_factory)
    canceller = cli_session._register_canceller(session_id)
    cli_session.interrupt_turn(session_id, session_factory)

    cli_session.run_turn(session_id, "こんにちは", target, session_factory, _blocking_runner(threading.Event()), canceller)

    state = cli_session.get_session(session_id, after_id=1, session_factory=session_factory)
    assert state["status"] == CliSessionStatus.IDLE
    assert [m["content"] for m in state["messages"]] == [cli_session.INTERRUPTED_BY_USER_MESSAGE]
    assert cli_session._find_canceller(session_id) is None


def test_interrupt_turn_rejects_idle_session(session_factory):
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]

    with pytest.raises(cli_session.CliSessionNotRunning):
        cli_session.interrupt_turn(session_id, session_factory)


def test_interrupt_turn_without_running_thread_returns_to_idle(session_factory):
    session_id, _ = _claim(session_factory)

    cli_session.interrupt_turn(session_id, session_factory)

    state = cli_session.get_session(session_id, after_id=1, session_factory=session_factory)
    assert state["status"] == CliSessionStatus.IDLE
    assert [m["content"] for m in state["messages"]] == [cli_session.INTERRUPTED_BY_USER_MESSAGE]


def _asking_runner(asked: threading.Event, result: dict):
    """範囲外の操作を問い合わせ、回答をresultに残すClaude実行"""

    async def runner(text, target, on_message, ask_user):
        task = asyncio.ensure_future(ask_user("Bash", {"command": "git reset --hard"}, "危険な操作"))
        await asyncio.sleep(0)
        asked.set()
        result["denial"] = await task
        return "claude-1"

    return runner


def _start_asking(session_factory):
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]
    asked, result = threading.Event(), {}
    thread = cli_session.send_message(
        session_id, "戻して", session_factory=session_factory, claude_runner=_asking_runner(asked, result)
    )
    assert asked.wait(5)
    return session_id, thread, result


@pytest.mark.parametrize(
    ("allow", "reason", "expected"),
    [
        (True, "", None),
        (False, "", cli_permission_requests.PERMISSION_DENIED_MESSAGE),
        (False, "不要", "利用者が操作を拒否しました。理由: 不要"),
    ],
)
def test_permission_request_is_listed_and_answered(session_factory, allow, reason, expected):
    session_id, thread, result = _start_asking(session_factory)

    requests = cli_session.get_session(session_id, session_factory=session_factory)["permission_requests"]
    assert [(r["tool"], r["reason"]) for r in requests] == [("Bash: git reset --hard", "危険な操作")]
    cli_session.answer_permission(session_id, requests[0]["id"], allow, reason)
    thread.join(5)

    assert result["denial"] == expected
    assert cli_session.get_session(session_id, session_factory=session_factory)["permission_requests"] == []


def test_answer_permission_rejects_unknown_request(session_factory):
    with pytest.raises(cli_permission_requests.PermissionRequestNotFound):
        cli_session.answer_permission(1, 999, True)


def test_interrupt_turn_discards_permission_request(session_factory):
    session_id, thread, result = _start_asking(session_factory)

    cli_session.interrupt_turn(session_id, session_factory)
    thread.join(5)

    assert not thread.is_alive()
    state = cli_session.get_session(session_id, after_id=1, session_factory=session_factory)
    assert state["status"] == CliSessionStatus.IDLE
    assert state["permission_requests"] == []
    assert [m["content"] for m in state["messages"]] == [cli_session.INTERRUPTED_BY_USER_MESSAGE]


def test_recover_interrupted_sessions_returns_running_to_idle(session_factory):
    session_id, _ = _claim(session_factory)

    cli_session.recover_interrupted_sessions(session_factory)

    with session_factory() as session:
        assert session.get(CliSession, session_id).status == CliSessionStatus.IDLE
    state = cli_session.get_session(session_id, after_id=1, session_factory=session_factory)
    assert [m["content"] for m in state["messages"]] == [cli_session.INTERRUPTED_MESSAGE]


def test_list_session_attachments_marks_sent_by_message_attachment_ids(session_factory, tmp_path, monkeypatch):
    monkeypatch.setattr(cli_attachments.settings, "worktree_base_dir", str(tmp_path))
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]
    cli_attachments.save_cli_attachment(session_id, "a.png", b"1")
    cli_attachments.save_cli_attachment(session_id, "b.txt", b"2")
    sent = cli_attachments.resolve_cli_attachments(session_id, ["S1"])
    cli_session._claim_turn(session_id, "S1を見て", session_factory, sent)

    attachments = cli_session.list_session_attachments(session_id, session_factory=session_factory)

    assert attachments == [
        {"id": "S1", "filename": "a.png", "is_image": True, "sent": True},
        {"id": "S2", "filename": "b.txt", "is_image": False, "sent": False},
    ]


def test_list_session_attachments_unknown_session_is_not_found(session_factory):
    with pytest.raises(RepoItemNotFound):
        cli_session.list_session_attachments(999, session_factory=session_factory)


def test_is_attachment_sent_only_for_ids_attached_to_messages(session_factory):
    session_id = cli_session.create_session(1, "調査", session_factory=session_factory)["id"]
    attachment = {"id": "S1", "filename": "a.png", "path": "S1/a.png", "is_image": True}
    cli_session._claim_turn(session_id, "S1を見て", session_factory, [attachment])

    assert cli_session.is_attachment_sent(session_id, "S1", session_factory=session_factory) is True
    assert cli_session.is_attachment_sent(session_id, "S2", session_factory=session_factory) is False
