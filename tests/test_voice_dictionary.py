"""音声入力の置き換え辞書の保存・APIのテスト

初期値の投入、一覧取得・追加・更新・削除と、空・重複・存在しない組のエラーを確認する。
"""

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.routes import voice_dictionary as routes
from core import voice_dictionary
from core.db import init_db, make_engine
from core.voice_dictionary import VOICE_DICTIONARY_DEFAULTS, VOICE_DICTIONARY_TEXT_MAX_LENGTH


@pytest.fixture
def engine(tmp_path):
    engine = make_engine(str(tmp_path / "test.db"))
    init_db(bind=engine)
    return engine


@pytest.fixture
def session_factory(engine, monkeypatch):
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(routes, "SessionLocal", factory)
    return factory


def _pairs() -> list[tuple[str, str]]:
    return [(e["wrong"], e["correct"]) for e in routes.list_voice_dictionary()["entries"]]


def _add(wrong: str, correct: str = "") -> dict:
    return routes.add_voice_dictionary_entry(routes.VoiceDictionaryEntryRequest(wrong=wrong, correct=correct))


def _update(entry_id: int, wrong: str, correct: str = "") -> dict:
    request = routes.VoiceDictionaryEntryRequest(wrong=wrong, correct=correct)
    return routes.update_voice_dictionary_entry(entry_id, request)


def _status(action) -> int:
    with pytest.raises(HTTPException) as exc_info:
        action()
    return exc_info.value.status_code


def test_defaults_are_seeded_on_table_creation(session_factory):
    assert _pairs() == [("異臭", "Issue"), ("Mr", "MR")]
    assert VOICE_DICTIONARY_DEFAULTS == [("異臭", "Issue"), ("Mr", "MR")]


def test_deleted_defaults_are_not_seeded_again(engine, session_factory):
    for entry in routes.list_voice_dictionary()["entries"]:
        routes.delete_voice_dictionary_entry(entry["id"])

    init_db(bind=engine)

    assert _pairs() == []


def test_defaults_are_seeded_when_table_is_added_to_existing_db(engine, session_factory):
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE voice_dictionary_entries")

    init_db(bind=engine)

    assert _pairs() == [("異臭", "Issue"), ("Mr", "MR")]


def test_add_update_delete_entry(session_factory):
    entry = _add(" ぷるりく ", "プルリク")
    assert entry["wrong"] == "ぷるりく" and entry["correct"] == "プルリク"

    updated = _update(entry["id"], "ぷるりくえすと", "プルリクエスト")
    assert updated == {"id": entry["id"], "wrong": "ぷるりくえすと", "correct": "プルリクエスト"}
    assert _pairs()[-1] == ("ぷるりくえすと", "プルリクエスト")

    assert routes.delete_voice_dictionary_entry(entry["id"]) == {"deleted": True}
    assert _pairs() == [("異臭", "Issue"), ("Mr", "MR")]


def test_correct_text_may_be_empty(session_factory):
    assert _add("えーと")["correct"] == ""


def test_empty_wrong_is_rejected_with_400(session_factory):
    entry_id = _add("x", "y")["id"]

    assert _status(lambda: _add("  ", "z")) == 400
    assert _status(lambda: _update(entry_id, "", "z")) == 400


def test_duplicate_wrong_is_rejected_with_409_ignoring_case(session_factory):
    entry_id = _add("ぷるりく", "プルリク")["id"]

    assert _status(lambda: _add("mr", "MR")) == 409
    assert _status(lambda: _add("ぷるりく", "x")) == 409
    assert _status(lambda: _update(entry_id, "MR", "x")) == 409
    assert len(_pairs()) == 3


def test_update_keeping_same_wrong_is_allowed(session_factory):
    entry = routes.list_voice_dictionary()["entries"][1]

    assert _update(entry["id"], "MR", "MR")["wrong"] == "MR"


def test_missing_entry_is_rejected_with_404(session_factory):
    assert _status(lambda: _update(999, "a", "b")) == 404
    assert _status(lambda: routes.delete_voice_dictionary_entry(999)) == 404


def test_too_long_text_is_rejected():
    with pytest.raises(ValidationError):
        routes.VoiceDictionaryEntryRequest(wrong="x" * (VOICE_DICTIONARY_TEXT_MAX_LENGTH + 1))


def test_service_functions_report_errors(engine):
    with sessionmaker(bind=engine)() as session:
        with pytest.raises(voice_dictionary.VoiceDictionaryWrongEmpty):
            voice_dictionary.add_entry(session, "", "x")
        with pytest.raises(voice_dictionary.VoiceDictionaryDuplicate):
            voice_dictionary.add_entry(session, "異臭", "x")
        with pytest.raises(voice_dictionary.VoiceDictionaryNotFound):
            voice_dictionary.delete_entry(session, 999)


def test_router_is_registered():
    paths = set(app.openapi()["paths"])

    assert {"/api/voice-dictionary", "/api/voice-dictionary/{entry_id}"} <= paths
