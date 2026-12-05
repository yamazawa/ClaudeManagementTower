from datetime import datetime, timezone

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    """リポジトリ一覧の項目

    display_nameは画面の表示名（日本語名）、descriptionは何をするPJかの説明。
    いずれも空の場合は、表示名をcore/repo_catalog.pyの辞書または登録名で補う。
    removedは一覧から削除済みかを表す。
    履歴（MR・CLI等）を残すため、行は消さずに一覧・同期の対象から外す。
    """

    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    github_repo: Mapped[str]
    repo_path: Mapped[str]
    default_branch: Mapped[str]
    display_name: Mapped[str] = mapped_column(default="")
    description: Mapped[str] = mapped_column(default="")
    removed: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=_now)


class TaskCache(Base):
    __tablename__ = "tasks_cache"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    github_issue_number: Mapped[int]
    title: Mapped[str]
    state_label: Mapped[str]
    synced_at: Mapped[datetime] = mapped_column(default=_now)


class Subtask(Base):
    __tablename__ = "subtasks"
    __table_args__ = (
        UniqueConstraint("project_id", "github_issue_number", "branch_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    github_issue_number: Mapped[int]
    title: Mapped[str]
    instruction: Mapped[str]
    branch_name: Mapped[str]
    github_pr_number: Mapped[int | None] = mapped_column(default=None)
    lifecycle_state: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)


class ExecutionJob(Base):
    __tablename__ = "execution_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    subtask_id: Mapped[int] = mapped_column(ForeignKey("subtasks.id"))
    status: Mapped[str]
    queued_at: Mapped[datetime] = mapped_column(default=_now)
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    ended_at: Mapped[datetime | None] = mapped_column(default=None)
    exit_code: Mapped[int | None] = mapped_column(default=None)
    claude_session_id: Mapped[str | None] = mapped_column(default=None)
    error_message: Mapped[str | None] = mapped_column(default=None)
    worker_id: Mapped[int | None] = mapped_column(default=None)
    claimed_at: Mapped[datetime | None] = mapped_column(default=None)
    heartbeat_at: Mapped[datetime | None] = mapped_column(default=None)


class MergeJob(Base):
    """MRのマージ待ち行列

    マージは1件ずつ順に処理する。
    """

    __tablename__ = "merge_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    subtask_id: Mapped[int] = mapped_column(ForeignKey("subtasks.id"))
    status: Mapped[str]
    queued_at: Mapped[datetime] = mapped_column(default=_now)
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    ended_at: Mapped[datetime | None] = mapped_column(default=None)
    error_message: Mapped[str | None] = mapped_column(default=None)


class ExecutionEvent(Base):
    __tablename__ = "execution_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("execution_jobs.id"))
    sequence_no: Mapped[int]
    event_type: Mapped[str]
    content: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=_now)


class CliSession(Base):
    """リポジトリ表示のCLIタブの項目（対話）

    1対話を1行とし、Claudeのセッションを引き継いで続けて会話する。
    statusは応答中か、stateは一覧のOpen・Closeを表す。
    """

    __tablename__ = "cli_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    title: Mapped[str] = mapped_column(default="")
    state: Mapped[str] = mapped_column(default="open")
    status: Mapped[str]
    claude_session_id: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)


class CliMessage(Base):
    """CLIタブの項目に表示する発言"""

    __tablename__ = "cli_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    cli_session_id: Mapped[int] = mapped_column(ForeignKey("cli_sessions.id"))
    role: Mapped[str]
    content: Mapped[str]
    # 利用者の発言に添付したファイル（ID・ファイル名・画像かどうかのJSON配列）
    attachments: Mapped[str] = mapped_column(default="[]")
    created_at: Mapped[datetime] = mapped_column(default=_now)


class CliCreatedMr(Base):
    """CLIタブの対話の中で、管理塔ツールで作成したMR

    対話の画面に、作成したMRへのリンクの一覧と、発言一覧の中のカードを表示するために使う。
    """

    __tablename__ = "cli_created_mrs"

    id: Mapped[int] = mapped_column(primary_key=True)
    cli_session_id: Mapped[int] = mapped_column(ForeignKey("cli_sessions.id"))
    subtask_id: Mapped[int] = mapped_column(ForeignKey("subtasks.id"))
    # 作成時点の対話の最後の発言ID（カードはこの発言の後に表示する）
    after_message_id: Mapped[int | None] = mapped_column(ForeignKey("cli_messages.id"), default=None)
    created_at: Mapped[datetime] = mapped_column(default=_now)


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("execution_jobs.id"))
    html_path: Mapped[str]
    summary: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=_now)


class IssueCloseCheck(Base):
    """Issueのクローズ確認項目

    MRの実行時にClaudeが出力した確認項目を、Issueに紐づけて保存する。
    全項目をチェックするまでIssueをクローズできない。
    job_idは項目を追加したジョブ、checkedは利用者が確認済みにしたかを表す。
    """

    __tablename__ = "issue_close_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    issue_number: Mapped[int]
    job_id: Mapped[int] = mapped_column(ForeignKey("execution_jobs.id"))
    text: Mapped[str]
    checked: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=_now)


class InputDraft(Base):
    """入力欄の入力中の内容（下書き）

    指示内容などを開始・送信の前でもサーバーに保存し、端末間で共有する。
    kindは入力欄の種類（mr・cli）、target_idは対象の項目のID。
    開始・送信を受け付けたら行を消す。
    """

    __tablename__ = "input_drafts"

    kind: Mapped[str] = mapped_column(primary_key=True)
    target_id: Mapped[int] = mapped_column(primary_key=True)
    content: Mapped[str]
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)


class VoiceDictionaryEntry(Base):
    """音声入力の置き換え辞書の組（全リポジトリ共通）

    wrongは聞き取りの誤変換の文字列、correctは置き換え後の正しい文字列。
    wrongは英字の大文字小文字を区別せずに重複不可とする（core/voice_dictionary.pyで確認）。
    """

    __tablename__ = "voice_dictionary_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    wrong: Mapped[str] = mapped_column(unique=True)
    correct: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)


class RateLimitSnapshot(Base):
    """Claudeのレート制限の最新状況

    レート制限の枠（5時間・7日など）ごとに1行を持ち、受信のたびに上書きする。
    """

    __tablename__ = "rate_limit_snapshots"

    rate_limit_type: Mapped[str] = mapped_column(primary_key=True)
    status: Mapped[str]
    utilization: Mapped[float | None] = mapped_column(default=None)
    resets_at: Mapped[int | None] = mapped_column(default=None)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)


class Worker(Base):
    __tablename__ = "workers"

    id: Mapped[int] = mapped_column(primary_key=True)
    process_identifier: Mapped[str]
    state: Mapped[str]
    heartbeat_at: Mapped[datetime] = mapped_column(default=_now)
    current_job_id: Mapped[int | None] = mapped_column(default=None)
