"""CLIタブの対話の中で作成したMR

管理塔ツールで作成したMRを対話に紐づけて記録し、作成順の一覧を返す。
画面は一覧をリンクとして表示し、Issueタブの該当MRへ移動させる。
"""

from sqlalchemy.orm import Session, sessionmaker

from core.db import SessionLocal
from core.models import CliCreatedMr, Subtask


def record_created_mr(cli_session_id: int, subtask_id: int, session_factory: sessionmaker = SessionLocal) -> None:
    """対話の中で作成したMRを記録する"""
    with session_factory() as session:
        session.add(CliCreatedMr(cli_session_id=cli_session_id, subtask_id=subtask_id))
        session.commit()


def list_created_mrs(session: Session, cli_session_id: int) -> list[dict]:
    """対話の中で作成したMR（作成順）

    MRの名前・Issue番号は、作成後の変更を反映するためMRの行から取る。
    """
    rows = (
        session.query(Subtask)
        .join(CliCreatedMr, CliCreatedMr.subtask_id == Subtask.id)
        .filter(CliCreatedMr.cli_session_id == cli_session_id)
        .order_by(CliCreatedMr.id)
        .all()
    )
    return [
        {
            "id": s.id,
            "title": s.title,
            "github_issue_number": s.github_issue_number,
            "github_pr_number": s.github_pr_number,
        }
        for s in rows
    ]
