"""入力中の内容（下書き）のAPI

入力欄の下書きの取得・保存を扱う。
下書きは開始・送信を受け付けた各APIの側で消す。
"""

from fastapi import APIRouter
from pydantic import BaseModel, Field

from core.db import SessionLocal
from core.input_drafts import DRAFT_MAX_LENGTH, DraftKind, get_draft, save_draft

router = APIRouter(prefix="/api/drafts")


class SaveDraftRequest(BaseModel):
    content: str = Field(default="", max_length=DRAFT_MAX_LENGTH)


@router.get("/{kind}/{target_id}")
def get_input_draft(kind: DraftKind, target_id: int) -> dict:
    """下書きを返す（無ければcontentはnull）"""
    with SessionLocal() as session:
        return {"content": get_draft(session, kind, target_id)}


@router.put("/{kind}/{target_id}")
def put_input_draft(kind: DraftKind, target_id: int, payload: SaveDraftRequest) -> dict:
    """下書きを保存する（空欄なら消す）"""
    with SessionLocal() as session:
        save_draft(session, kind, target_id, payload.content)
        session.commit()
    return {"saved": True}
