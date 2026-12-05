from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from core.config import settings
from core.models import Base, Project


def _apply_sqlite_pragma(dbapi_connection, connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def make_engine(database_path: str):
    engine = create_engine(f"sqlite:///{database_path}")
    event.listen(engine, "connect", _apply_sqlite_pragma)
    return engine


engine = make_engine(settings.database_path)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


# create_allで追加されない既存テーブルへの後付け列（テーブル名, 列名, 列定義）
#
# 追記してよいのは既存データを消さない列追加のみ（IMPLEMENTATION_PLAN.md 3章No.3）。
# NOT NULLの列は既定値(DEFAULT)を必須とし、既定値なしの列はNULL許容とする。
# 列定義はcore/models.pyのモデル定義（型・NULL可否・既定値・外部キー）と一致させる。
# 列の削除・型変更・テーブルの作り直し・データ移行はここで行わず、人間に事前確認する。
ADDED_COLUMNS = [
    ("cli_sessions", "title", "VARCHAR NOT NULL DEFAULT ''"),
    ("cli_sessions", "state", "VARCHAR NOT NULL DEFAULT 'open'"),
    ("cli_created_mrs", "after_message_id", "INTEGER REFERENCES cli_messages(id)"),
    ("cli_messages", "attachments", "VARCHAR NOT NULL DEFAULT '[]'"),
    ("projects", "display_name", "VARCHAR NOT NULL DEFAULT ''"),
    ("projects", "description", "VARCHAR NOT NULL DEFAULT ''"),
    ("projects", "removed", "BOOLEAN NOT NULL DEFAULT 0"),
]


def _add_missing_columns(bind) -> None:
    """既存テーブルに後付けの列が無ければ追加する

    稼働中の管理塔のDBを作り直さずに起動できるようにする。
    """
    with bind.begin() as conn:
        for table, column, definition in ADDED_COLUMNS:
            existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            if column not in existing:
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


# 削除済み機能のテーブル（参照する側から順に並べる）
#
# 追記は人間の事前確認を得た場合のみ行う（IMPLEMENTATION_PLAN.md 3章No.3）。
DROPPED_TABLES = [
    "ideas",
    "idea_jobs",
    "idea_sessions",
]

# 削除済み機能の下書きの種類（input_drafts.kind）
DROPPED_DRAFT_KINDS = ["idea"]


def _drop_removed_feature_data(bind) -> None:
    """削除済み機能のテーブル・下書きが残っていれば削除する"""
    with bind.begin() as conn:
        for table in DROPPED_TABLES:
            conn.exec_driver_sql(f"DROP TABLE IF EXISTS {table}")
        for kind in DROPPED_DRAFT_KINDS:
            conn.exec_driver_sql("DELETE FROM input_drafts WHERE kind = ?", (kind,))


def init_db(bind=engine) -> None:
    Base.metadata.create_all(bind=bind)
    _add_missing_columns(bind)
    _drop_removed_feature_data(bind)


def ensure_default_project() -> None:
    with SessionLocal() as session:
        existing = (
            session.query(Project)
            .filter_by(github_repo=settings.github_target_repo)
            .first()
        )
        if existing is not None:
            return
        session.add(
            Project(
                name=settings.github_target_repo,
                github_repo=settings.github_target_repo,
                repo_path=settings.github_target_repo_path,
                default_branch=settings.github_default_branch,
            )
        )
        session.commit()
