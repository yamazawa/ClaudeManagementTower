"""音声入力の置き換え辞書のAPI

辞書の組（誤変換の文字列→正しい文字列）の一覧取得・追加・更新・削除を扱う。
誤変換の文字列が空なら400、登録済みなら409を返す。
"""

from collections.abc import Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.routes import error_messages as messages
from core import voice_dictionary
from core.db import SessionLocal
from core.voice_dictionary import VOICE_DICTIONARY_TEXT_MAX_LENGTH

router = APIRouter(prefix="/api/voice-dictionary")

# 失敗の種類ごとのHTTPステータス・文言
ERROR_RESPONSES = {
    voice_dictionary.VoiceDictionaryWrongEmpty: (400, messages.VOICE_DICTIONARY_WRONG_EMPTY),
    voice_dictionary.VoiceDictionaryDuplicate: (409, messages.VOICE_DICTIONARY_DUPLICATE),
    voice_dictionary.VoiceDictionaryNotFound: (404, messages.VOICE_DICTIONARY_NOT_FOUND),
}


class VoiceDictionaryEntryRequest(BaseModel):
    wrong: str = Field(max_length=VOICE_DICTIONARY_TEXT_MAX_LENGTH)
    correct: str = Field(default="", max_length=VOICE_DICTIONARY_TEXT_MAX_LENGTH)


def _run(action: Callable) -> dict | None:
    """辞書の操作を確定し、失敗はHTTPエラーにする"""
    with SessionLocal() as session:
        try:
            result = action(session)
        except voice_dictionary.VoiceDictionaryError as exc:
            status, detail = ERROR_RESPONSES[type(exc)]
            raise HTTPException(status_code=status, detail=detail) from exc
        session.commit()
        return voice_dictionary.entry_to_dict(result) if result is not None else None


@router.get("")
def list_voice_dictionary() -> dict:
    """辞書の組を登録順に返す"""
    with SessionLocal() as session:
        return {"entries": [voice_dictionary.entry_to_dict(e) for e in voice_dictionary.list_entries(session)]}


@router.post("")
def add_voice_dictionary_entry(payload: VoiceDictionaryEntryRequest) -> dict:
    return _run(lambda session: voice_dictionary.add_entry(session, payload.wrong, payload.correct))


@router.put("/{entry_id}")
def update_voice_dictionary_entry(entry_id: int, payload: VoiceDictionaryEntryRequest) -> dict:
    return _run(lambda session: voice_dictionary.update_entry(session, entry_id, payload.wrong, payload.correct))


@router.delete("/{entry_id}")
def delete_voice_dictionary_entry(entry_id: int) -> dict:
    _run(lambda session: voice_dictionary.delete_entry(session, entry_id))
    return {"deleted": True}
