"""実行レポートのレビュー時の確認項目

Claudeが.claude-tower/review_points.jsonに出力した項目をジョブごとに保存する。
レポートHTMLはスクリプト不可のiframeで表示するため、チェック状態は管理塔側で持つ。
"""

import json
import logging
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from core.db import SessionLocal
from core.lifecycle import LifecycleState
from core.models import ExecutionJob, ReviewPoint, Subtask

logger = logging.getLogger(__name__)

REVIEW_POINTS_FILE = Path(".claude-tower") / "review_points.json"
# Claudeの出力は信頼できない入力として扱い、件数と文字数を制限する
MAX_REVIEW_POINTS = 30
MAX_REVIEW_POINT_LENGTH = 500


def load_review_points(worktree_path: str) -> list[str]:
    """worktreeの確認項目ファイルを読み、項目の文言の一覧を返す

    ファイルが無い・形式が不正な場合は空の一覧を返す。
    """
    source = Path(worktree_path) / REVIEW_POINTS_FILE
    if not source.exists():
        return []
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("確認項目ファイルを読めません: %s", exc)
        return []
    if not isinstance(data, list):
        return []
    texts = [item.strip() for item in data if isinstance(item, str) and item.strip()]
    return [text[:MAX_REVIEW_POINT_LENGTH] for text in texts[:MAX_REVIEW_POINTS]]


def save_review_points(
    job_id: int, texts: list[str], session_factory: sessionmaker = SessionLocal
) -> None:
    with session_factory() as session:
        for position, text in enumerate(texts):
            session.add(ReviewPoint(job_id=job_id, position=position, text=text))
        session.commit()


def _to_dict(point: ReviewPoint) -> dict:
    return {"id": point.id, "text": point.text, "checked": point.checked}


def list_review_points(session: Session, job_id: int) -> list[dict]:
    points = (
        session.query(ReviewPoint).filter_by(job_id=job_id).order_by(ReviewPoint.position).all()
    )
    return [_to_dict(p) for p in points]


def set_review_point_checked(
    session: Session, job_id: int, point_id: int, checked: bool
) -> dict | None:
    """確認項目のチェック状態を更新する（該当項目が無い場合はNoneを返す）"""
    point = session.get(ReviewPoint, point_id)
    if point is None or point.job_id != job_id:
        return None
    point.checked = checked
    session.commit()
    return _to_dict(point)


def _latest_job_id(session: Session, subtask_id: int) -> int | None:
    job = (
        session.query(ExecutionJob)
        .filter_by(subtask_id=subtask_id)
        .order_by(ExecutionJob.id.desc())
        .first()
    )
    return job.id if job else None


def count_unchecked_review_points(session: Session, project_id: int, issue_number: int) -> int:
    """Issueに紐づくMRの、未チェックの確認項目数を返す

    各MRの最新ジョブの項目を対象とし、マージせずクローズしたMRは除く。
    """
    subtasks = (
        session.query(Subtask)
        .filter_by(project_id=project_id, github_issue_number=issue_number)
        .filter(Subtask.lifecycle_state != LifecycleState.CANCELED)
        .all()
    )
    job_ids = [j for j in (_latest_job_id(session, s.id) for s in subtasks) if j is not None]
    if not job_ids:
        return 0
    return (
        session.query(ReviewPoint)
        .filter(ReviewPoint.job_id.in_(job_ids), ReviewPoint.checked.is_(False))
        .count()
    )
