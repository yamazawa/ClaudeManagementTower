import logging
import os
import time
from datetime import datetime
from functools import partial

from claude_agent_sdk import RateLimitEvent

from core.attachments import build_instruction_prompt, list_attachments
from core.claude_client import run_claude
from core.config import settings
from core.db import SessionLocal, init_db
from core.execution_events import record_event
from core.git_client import append_instruction_history, push_branch
from core.github_client import GitHubClientError, mark_pr_ready
from core.lifecycle import LifecycleState
from core.logging_config import configure_logging
from core.job_queue import (
    ExecutionJobStatus,
    WorkerState,
    claim_next_job,
    cleanup_stale_workers,
    finish_job,
    heartbeat_job,
    make_process_identifier,
    recover_stale_jobs,
    register_worker,
    requeue_rate_limited_jobs,
    set_worker_state,
)
from core.models import ExecutionJob, Project, Subtask
from core.rate_limits import blocked_until, is_rate_limit_error, record_rate_limit
from core.reports import save_report
from core.issue_close_checks import (
    apply_close_check_changes,
    build_close_checks_prompt,
    close_checks_file_stamp,
    list_close_checks,
    load_close_check_changes,
)
from worker.heartbeat import run_with_heartbeat
from worker.time_limit import ClaudeTimeoutError, run_with_time_limit

# python -m worker.main で起動すると__name__が__main__になるため、名前を固定する
logger = logging.getLogger("worker.main")


def _previous_session_id(subtask_id: int, current_job_id: int) -> str | None:
    with SessionLocal() as session:
        previous = (
            session.query(ExecutionJob)
            .filter(
                ExecutionJob.subtask_id == subtask_id,
                ExecutionJob.id != current_job_id,
                ExecutionJob.claude_session_id.isnot(None),
            )
            .order_by(ExecutionJob.id.desc())
            .first()
        )
        return previous.claude_session_id if previous else None


def _run_claude_for_job(
    job_id: int,
    worktree_path: str,
    instruction: str,
    resume: str | None,
) -> tuple[str | None, str | None]:
    def on_message(message: object) -> None:
        record_event(job_id, event_type=type(message).__name__, content=repr(message)[:4000])
        if isinstance(message, RateLimitEvent):
            record_rate_limit(message.rate_limit_info)

    return run_with_time_limit(
        run_claude(instruction, worktree_path, resume=resume, on_message=on_message),
        settings.job_max_runtime_seconds,
    )


def _build_job_prompt(subtask: Subtask, worktree_path: str) -> str:
    """実装指示に添付ファイルの対応表とIssueのクローズ確認項目を付け加える"""
    prompt = build_instruction_prompt(subtask.instruction, list_attachments(worktree_path))
    with SessionLocal() as session:
        checks = list_close_checks(session, subtask.project_id, subtask.github_issue_number)
    return f"{prompt}\n\n{build_close_checks_prompt(checks)}"


def _save_close_checks(job_id: int, subtask: Subtask, worktree_path: str, stamp_before: int | None) -> None:
    """今回の実行で出力された確認項目の変更をIssueに反映する

    ファイルが更新されていない場合は、前回の実行の出力とみなして反映しない。
    """
    if close_checks_file_stamp(worktree_path) in (None, stamp_before):
        return
    changes = load_close_check_changes(worktree_path)
    apply_close_check_changes(subtask.project_id, subtask.github_issue_number, job_id, changes)


def _finalize_success(
    job_id: int, subtask: Subtask, project: Project, worktree_path: str, result_text: str
) -> tuple[str, str | None]:
    """Claude実行後の後処理を行い、ジョブの終了状態と失敗理由を返す

    Draft解除に失敗した場合、Claudeの作業結果は残っているためneeds_attentionとする。
    """
    html_path = save_report(job_id, worktree_path, summary=result_text or "")
    if html_path is None:
        record_event(job_id, event_type="warning", content=".claude-tower/report.htmlが見つからない")

    if not subtask.github_pr_number:
        return ExecutionJobStatus.SUCCEEDED, None
    try:
        mark_pr_ready(project.github_repo, subtask.github_pr_number)
    except GitHubClientError as exc:
        message = f"PRのDraft解除に失敗: {exc}"
        record_event(job_id, event_type="error", content=message)
        return ExecutionJobStatus.NEEDS_ATTENTION, message
    with SessionLocal() as session:
        db_subtask = session.get(Subtask, subtask.id)
        db_subtask.lifecycle_state = LifecycleState.RESOLVED
        session.commit()
    return ExecutionJobStatus.SUCCEEDED, None


def _execute_job(job_id: int, subtask: Subtask, project: Project) -> None:
    worktree_path = f"{settings.worktree_base_dir}/{subtask.branch_name}"
    resume = _previous_session_id(subtask.id, job_id)
    append_instruction_history(worktree_path, subtask.instruction)
    push_branch(worktree_path, subtask.branch_name)

    prompt = _build_job_prompt(subtask, worktree_path)
    close_checks_stamp = close_checks_file_stamp(worktree_path)
    session_id, result_text = _run_claude_for_job(job_id, worktree_path, prompt, resume)
    with SessionLocal() as session:
        db_job = session.get(ExecutionJob, job_id)
        db_job.claude_session_id = session_id
        session.commit()
    _save_close_checks(job_id, subtask, worktree_path, close_checks_stamp)
    status, error_message = _finalize_success(job_id, subtask, project, worktree_path, result_text or "")
    finish_job(job_id, status=status, exit_code=0, error_message=error_message)
    logger.info("job %s 完了(%s): %s", job_id, status, result_text)


def _load_subtask_and_project(subtask_id: int) -> tuple[Subtask, Project]:
    """ジョブ対象のサブタスクとプロジェクトを読み込む

    削除済みの場合は、原因が分かるメッセージでRuntimeErrorを送出する。
    """
    with SessionLocal() as session:
        subtask = session.get(Subtask, subtask_id)
        if subtask is None:
            raise RuntimeError(f"サブタスク(id={subtask_id})が見つかりません")
        project = session.get(Project, subtask.project_id)
        if project is None:
            raise RuntimeError(f"プロジェクト(id={subtask.project_id})が見つかりません")
        session.expunge(subtask)
        session.expunge(project)
    return subtask, project


def _start_job(job_id: int, subtask_id: int, worker_id: int) -> None:
    set_worker_state(worker_id, state=WorkerState.BUSY, current_job_id=job_id)
    subtask, project = _load_subtask_and_project(subtask_id)
    record_event(job_id, event_type="instruction", content=subtask.instruction)
    run_with_heartbeat(partial(heartbeat_job, job_id, worker_id), lambda: _execute_job(job_id, subtask, project))


def process_job(job: dict, worker_id: int) -> None:
    """実装ジョブを1件実行する

    前処理を含む失敗は、実際のエラー内容をジョブに記録する。
    Claudeの利用上限による失敗は、failedと区別してrate_limitedにする。
    最大実行時間を超えた場合は、作業途中の結果が残るためneeds_attentionにする。
    """
    job_id = job["job_id"]
    logger.info("job %s (subtask %s) を実行開始", job_id, job["subtask_id"])
    try:
        _start_job(job_id, job["subtask_id"], worker_id)
    except ClaudeTimeoutError as exc:
        record_event(job_id, event_type="error", content=str(exc))
        finish_job(job_id, status=ExecutionJobStatus.NEEDS_ATTENTION, exit_code=1, error_message=str(exc))
        logger.warning("job %s 要確認（最大実行時間超過）: %s", job_id, exc)
    except Exception as exc:  # noqa: BLE001
        record_event(job_id, event_type="error", content=str(exc))
        status = (
            ExecutionJobStatus.RATE_LIMITED
            if is_rate_limit_error(str(exc))
            else ExecutionJobStatus.FAILED
        )
        finish_job(job_id, status=status, exit_code=1, error_message=str(exc))
        logger.warning("job %s 失敗（%s）: %s", job_id, status, exc)


def _cleanup_stale_records() -> None:
    recovered = recover_stale_jobs(settings.job_stale_timeout_seconds)
    if recovered:
        logger.warning("要確認にしたジョブ: %s", recovered)

    removed_workers = cleanup_stale_workers(settings.worker_offline_timeout_seconds)
    if removed_workers:
        logger.info("削除したオフラインワーカー行: %s", removed_workers)


def _requeue_rate_limited() -> None:
    requeued = requeue_rate_limited_jobs(settings.rate_limit_retry_delay_seconds)
    if requeued:
        logger.info("利用上限から再投入したジョブ: %s", requeued)


_notified_resets_at: int | None = None


def _is_rate_limited() -> bool:
    """利用上限中ならTrueを返す

    上限中でなければ、利用上限で中断したジョブを再投入する。
    待機のログはリセット時刻が変わった時のみ出す。
    """
    global _notified_resets_at
    resets_at = blocked_until()
    if resets_at is None:
        _notified_resets_at = None
        _requeue_rate_limited()
        return False
    if resets_at != _notified_resets_at:
        _notified_resets_at = resets_at
        reset_text = datetime.fromtimestamp(resets_at).strftime("%m/%d %H:%M")
        logger.info("利用上限中のためジョブを取得しません（%sにリセット）", reset_text)
    return True


def run_loop(worker_id: int) -> None:
    """ジョブの取得・実行を繰り返す

    自分のワーカー行が削除された場合は、管理対象外になったとみなして終了する。
    再登録はしないため、停止されたワーカーが設定数を超えて残ることはない。
    1周分の想定外の例外はログを出して次の周回へ進む。
    """
    while True:
        try:
            if not _run_iteration(worker_id):
                return
        except Exception as exc:  # noqa: BLE001
            # DBの一時的な失敗等でワーカーを止めない
            logger.warning("ジョブ処理の周回で例外が発生しました: %r", exc)
            time.sleep(settings.worker_poll_interval_seconds)


def _run_iteration(worker_id: int) -> bool:
    """ジョブの取得・実行を1周分行う

    自分のワーカー行が削除されていた場合はFalseを返す。
    """
    if not set_worker_state(worker_id, state=WorkerState.IDLE, current_job_id=None):
        logger.info("自分のワーカー行が削除されたため終了します")
        return False
    _cleanup_stale_records()

    if not _process_next_job(worker_id):
        time.sleep(settings.worker_poll_interval_seconds)
    return True


def _process_next_job(worker_id: int) -> bool:
    """待機中のジョブを1件実行する

    実行するジョブが無い場合・利用上限中の場合はFalseを返す。
    """
    if _is_rate_limited():
        return False
    job = claim_next_job(worker_id)
    if job is None:
        return False
    process_job(job, worker_id)
    return True


def main() -> None:
    configure_logging()
    init_db()
    process_identifier = make_process_identifier(os.getpid())
    worker_id = register_worker(process_identifier)
    logger.info("起動しました: %s (id=%s)", process_identifier, worker_id)
    run_loop(worker_id)


if __name__ == "__main__":
    main()
