"""CLIタブの対話の中で作成したMR

管理塔ツールで作成したMRを対話に紐づけて記録し、作成順の一覧を返す。
画面は一覧をリンクとして表示し、Issueタブの該当MRへ移動させる。
発言一覧の中にもカードとして表示するため、作成時点の最後の発言IDを記録する。
"""

from sqlalchemy import func
from sqlalchemy.orm import Session, sessionmaker

from core.db import SessionLocal
from core.models import CliCreatedMr, CliMessage, Subtask


def _last_message_id(session: Session, cli_session_id: int) -> int | None:
    return (
        session.query(func.max(CliMessage.id)).filter(CliMessage.cli_session_id == cli_session_id).scalar()
    )


def record_created_mr(cli_session_id: int, subtask_id: int, session_factory: sessionmaker = SessionLocal) -> None:
    """対話の中で作成したMRを記録する

    カードを表示する位置として、作成時点の対話の最後の発言IDを合わせて記録する。
    """
    with session_factory() as session:
        session.add(
            CliCreatedMr(
                cli_session_id=cli_session_id,
                subtask_id=subtask_id,
                after_message_id=_last_message_id(session, cli_session_id),
            )
        )
        session.commit()


def list_created_mrs(session: Session, cli_session_id: int) -> list[dict]:
    """対話の中で作成したMR（作成順）

    MRの名前・Issue番号は、作成後の変更を反映するためMRの行から取る。
    after_message_idは、カードを表示する直前の発言ID（記録が無ければNone）。
    """
    rows = (
        session.query(Subtask, CliCreatedMr.after_message_id)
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
            "after_message_id": after_message_id,
        }
        for s, after_message_id in rows
    ]
