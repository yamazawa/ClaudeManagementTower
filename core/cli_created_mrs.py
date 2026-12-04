"""CLIタブの対話の中で作成したMR

管理塔ツールで作成したMRを対話に紐づけて記録し、作成順の一覧を返す。
画面は一覧をリンクとして表示し、Issueタブの該当MRへ移動させる。
発言一覧の中にもカードとして表示するため、作成時点の最後の発言IDを記録する。
MR内容からは、記録をもとに作成元の対話へ移動させる。
"""

from sqlalchemy import func
from sqlalchemy.orm import Session, sessionmaker

from core.db import SessionLocal
from core.models import CliCreatedMr, CliMessage, CliSession, Subtask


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


def created_from_cli_sessions(session: Session, subtask_ids: list[int]) -> dict[int, dict]:
    """MRごとの作成元の対話（MR内容から作成元の対話へ移動するために使う）

    対話の名前は作成後の変更を反映するため対話の行から取る。
    同じMRの記録が複数ある場合は、最初に記録した対話とする。
    作成元の対話が無いMRは含めない。
    """
    if not subtask_ids:
        return {}
    rows = (
        session.query(CliCreatedMr.subtask_id, CliSession.id, CliSession.title)
        .join(CliSession, CliSession.id == CliCreatedMr.cli_session_id)
        .filter(CliCreatedMr.subtask_id.in_(subtask_ids))
        .order_by(CliCreatedMr.id)
        .all()
    )
    origins: dict[int, dict] = {}
    for subtask_id, cli_session_id, title in rows:
        origins.setdefault(subtask_id, {"id": cli_session_id, "title": title})
    return origins
