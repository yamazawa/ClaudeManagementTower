"""音声入力の置き換え辞書の保存

聞き取りの誤変換の文字列と、正しい文字列の組を保存する（全リポジトリ共通）。
置き換え自体は画面側（app/static/voice_dictionary.js）で行う。
誤変換の文字列は空不可とし、英字の大文字小文字を区別せずに重複不可とする。
"""

from sqlalchemy.orm import Session

from core.models import VoiceDictionaryEntry

# 辞書のテーブル作成時に投入する初期値（誤変換の文字列, 正しい文字列）
VOICE_DICTIONARY_DEFAULTS = [
    ("異臭", "Issue"),
    ("Mr", "MR"),
]

# 誤変換・正しい文字列の最大文字数
VOICE_DICTIONARY_TEXT_MAX_LENGTH = 200


class VoiceDictionaryError(Exception):
    """辞書の組の追加・更新・削除の失敗"""


class VoiceDictionaryWrongEmpty(VoiceDictionaryError):
    """誤変換の文字列が空"""


class VoiceDictionaryDuplicate(VoiceDictionaryError):
    """誤変換の文字列が登録済み"""


class VoiceDictionaryNotFound(VoiceDictionaryError):
    """対象の組が無い"""


def entry_to_dict(entry: VoiceDictionaryEntry) -> dict:
    return {"id": entry.id, "wrong": entry.wrong, "correct": entry.correct}


def list_entries(session: Session) -> list[VoiceDictionaryEntry]:
    """辞書の組を登録順に返す"""
    return session.query(VoiceDictionaryEntry).order_by(VoiceDictionaryEntry.id).all()


def add_entry(session: Session, wrong: str, correct: str) -> VoiceDictionaryEntry:
    """組を追加する（確定は呼び出し側で行う）"""
    wrong = _normalize_wrong(wrong)
    _ensure_not_duplicate(session, wrong)
    entry = VoiceDictionaryEntry(wrong=wrong, correct=correct)
    session.add(entry)
    session.flush()
    return entry


def update_entry(session: Session, entry_id: int, wrong: str, correct: str) -> VoiceDictionaryEntry:
    """組を更新する（確定は呼び出し側で行う）"""
    entry = _get_entry(session, entry_id)
    wrong = _normalize_wrong(wrong)
    _ensure_not_duplicate(session, wrong, exclude_id=entry_id)
    entry.wrong = wrong
    entry.correct = correct
    session.flush()
    return entry


def delete_entry(session: Session, entry_id: int) -> None:
    """組を削除する（確定は呼び出し側で行う）"""
    session.delete(_get_entry(session, entry_id))


def seed_defaults(session: Session) -> None:
    """初期値を投入する（テーブル作成時のみ呼ぶ。確定は呼び出し側で行う）"""
    for wrong, correct in VOICE_DICTIONARY_DEFAULTS:
        session.add(VoiceDictionaryEntry(wrong=wrong, correct=correct))


def _normalize_wrong(wrong: str) -> str:
    """前後の空白を除く（空なら失敗）"""
    wrong = wrong.strip()
    if not wrong:
        raise VoiceDictionaryWrongEmpty
    return wrong


def _ensure_not_duplicate(session: Session, wrong: str, exclude_id: int | None = None) -> None:
    """大文字小文字を区別せずに重複を確認する

    SQLiteのlower()は非ASCII文字を変換しないため、Python側で比較する（辞書は小規模）。
    """
    key = wrong.casefold()
    for entry in list_entries(session):
        if entry.id != exclude_id and entry.wrong.casefold() == key:
            raise VoiceDictionaryDuplicate


def _get_entry(session: Session, entry_id: int) -> VoiceDictionaryEntry:
    entry = session.get(VoiceDictionaryEntry, entry_id)
    if entry is None:
        raise VoiceDictionaryNotFound
    return entry
