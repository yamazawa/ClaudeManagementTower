"""Issueのクローズ確認項目

MRの実行時にClaudeが.claude-tower/review_points.jsonへ出力した変更を、Issueの確認項目に反映する。
全項目をチェックするまでIssueをクローズできない。
マージせずクローズしたMRで追加された項目は対象外とする。
"""

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import func
from sqlalchemy.orm import Query, Session, sessionmaker

from core.db import SessionLocal
from core.lifecycle import LifecycleState
from core.models import ExecutionJob, IssueCloseCheck, Subtask

logger = logging.getLogger(__name__)

CLOSE_CHECKS_FILE = Path(".claude-tower") / "review_points.json"
# Claudeの出力は信頼できない入力として扱い、件数と文字数を制限する
MAX_ADDED_CHECKS = 30
MAX_CHECK_TEXT_LENGTH = 500


@dataclass
class CloseCheckChanges:
    """1回の実行で出力された確認項目の変更（追加する文言・未チェックに戻すID・削除するID）"""

    add: list[str] = field(default_factory=list)
    uncheck: list[int] = field(default_factory=list)
    remove: list[int] = field(default_factory=list)


def close_checks_file_stamp(worktree_path: str) -> int | None:
    """確認項目ファイルの更新時刻を返す（無ければNone）

    前回の実行で出力したファイルを、今回の出力と取り違えないために使う。
    """
    source = Path(worktree_path) / CLOSE_CHECKS_FILE
    return source.stat().st_mtime_ns if source.exists() else None


def load_close_check_changes(worktree_path: str) -> CloseCheckChanges:
    """worktreeの確認項目ファイルを読み、変更内容を返す

    文字列の配列は追加のみとみなす。
    ファイルが無い・形式が不正な場合は変更なしとする。
    """
    source = Path(worktree_path) / CLOSE_CHECKS_FILE
    if not source.exists():
        return CloseCheckChanges()
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("確認項目ファイルを読めません: %s", exc)
        return CloseCheckChanges()
    if isinstance(data, list):
        data = {"add": data}
    if not isinstance(data, dict):
        return CloseCheckChanges()
    return CloseCheckChanges(
        add=_texts(data.get("add")), uncheck=_ids(data.get("uncheck")), remove=_ids(data.get("remove"))
    )


def _texts(value) -> list[str]:
    if not isinstance(value, list):
        return []
    texts = [item.strip() for item in value if isinstance(item, str) and item.strip()]
    return [text[:MAX_CHECK_TEXT_LENGTH] for text in texts[:MAX_ADDED_CHECKS]]


def _ids(value) -> list[int]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, int) and not isinstance(item, bool)]


def apply_close_check_changes(
    project_id: int,
    issue_number: int,
    job_id: int,
    changes: CloseCheckChanges,
    session_factory: sessionmaker = SessionLocal,
) -> None:
    """確認項目の変更をIssueの項目に反映する

    未チェックへの戻し・削除は、同じIssueの対象項目のIDに限る。
    既存項目と同じ文言の追加は行わない。
    """
    with session_factory() as session:
        checks = {c.id: c for c in _active_checks(session, project_id, issue_number)}
        for check_id in changes.uncheck:
            if check_id in checks:
                checks[check_id].checked = False
        for check_id in changes.remove:
            if check_id in checks:
                session.delete(checks.pop(check_id))
        existing = {c.text for c in checks.values()}
        for text in dict.fromkeys(changes.add):
            if text not in existing:
                session.add(
                    IssueCloseCheck(project_id=project_id, issue_number=issue_number, job_id=job_id, text=text)
                )
        session.commit()


def _active_checks_query(session: Session, project_id: int) -> Query:
    """マージせずクローズしたMRの項目を除いた、確認項目の検索条件"""
    return (
        session.query(IssueCloseCheck)
        .join(ExecutionJob, ExecutionJob.id == IssueCloseCheck.job_id)
        .join(Subtask, Subtask.id == ExecutionJob.subtask_id)
        .filter(IssueCloseCheck.project_id == project_id)
        .filter(Subtask.lifecycle_state != LifecycleState.CANCELED)
    )


def _active_checks(session: Session, project_id: int, issue_number: int) -> list[IssueCloseCheck]:
    return (
        _active_checks_query(session, project_id)
        .filter(IssueCloseCheck.issue_number == issue_number)
        .order_by(IssueCloseCheck.id)
        .all()
    )


def _to_dict(check: IssueCloseCheck) -> dict:
    return {"id": check.id, "text": check.text, "checked": check.checked}


def list_close_checks(session: Session, project_id: int, issue_number: int) -> list[dict]:
    return [_to_dict(c) for c in _active_checks(session, project_id, issue_number)]


def set_close_check_checked(
    session: Session, project_id: int, issue_number: int, check_id: int, checked: bool
) -> dict | None:
    """確認項目のチェック状態を更新する（該当項目が無い場合はNoneを返す）"""
    check = session.get(IssueCloseCheck, check_id)
    if check is None or (check.project_id, check.issue_number) != (project_id, issue_number):
        return None
    check.checked = checked
    session.commit()
    return _to_dict(check)


def unchecked_counts_by_issue(session: Session, project_id: int) -> dict[int, int]:
    """Issueごとの未チェックの確認項目数（未チェックが無いIssueは含めない）"""
    rows = (
        _active_checks_query(session, project_id)
        .filter(IssueCloseCheck.checked.is_(False))
        .with_entities(IssueCloseCheck.issue_number, func.count())
        .group_by(IssueCloseCheck.issue_number)
        .all()
    )
    return dict(rows)


def count_unchecked_close_checks(session: Session, project_id: int, issue_number: int) -> int:
    return unchecked_counts_by_issue(session, project_id).get(issue_number, 0)


def build_close_checks_prompt(checks: list[dict]) -> str:
    """実行指示に付け加える、Issueの既存の確認項目の一覧"""
    if not checks:
        return "## Issueのクローズ確認項目\n\nこのIssueには、まだクローズ確認項目がない。\n"
    rows = "\n".join(
        f"| {c['id']} | {'済' if c['checked'] else '未'} | {_one_line(c['text'])} |" for c in checks
    )
    return (
        "## Issueのクローズ確認項目\n\n"
        "このIssueの既存のクローズ確認項目を示す。\n"
        "今回の変更に合わせて、review_points.jsonで追加・未チェックへの戻し・削除を指定する。\n"
        "| ID | チェック | 内容 |\n"
        "| --- | --- | --- |\n"
        f"{rows}\n"
    )


def _one_line(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")
