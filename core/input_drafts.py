"""入力欄の入力中の内容（下書き）の保存

指示内容などの入力欄の内容を、開始・送信の前でもサーバーに保存する。
同じ項目を開いた端末間で、入力中の内容を共有する。
開始・送信を受け付けたら下書きを消し、以降は実際に送った内容を表示させる。
"""

from enum import StrEnum

from sqlalchemy.orm import Session

from core.models import InputDraft


class DraftKind(StrEnum):
    """下書きを持つ入力欄の種類"""

    MR = "mr"
    CLI = "cli"
    IDEA = "idea"


# 下書きの最大文字数
DRAFT_MAX_LENGTH = 100_000


def get_draft(session: Session, kind: str, target_id: int) -> str | None:
    """保存した下書きを返す（無ければNone）"""
    draft = session.get(InputDraft, (kind, target_id))
    return draft.content if draft is not None else None


def save_draft(session: Session, kind: str, target_id: int, content: str) -> None:
    """下書きを保存する

    空欄は保存せず、保存済みの下書きを消す。
    確定は呼び出し側で行う。
    """
    if not content:
        delete_draft(session, kind, target_id)
        return
    draft = session.get(InputDraft, (kind, target_id))
    if draft is None:
        session.add(InputDraft(kind=kind, target_id=target_id, content=content))
    else:
        draft.content = content


def delete_draft(session: Session, kind: str, target_id: int) -> None:
    """下書きを消す（確定は呼び出し側で行う）"""
    draft = session.get(InputDraft, (kind, target_id))
    if draft is not None:
        session.delete(draft)
