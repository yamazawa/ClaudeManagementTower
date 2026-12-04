from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import sessionmaker

from core.db import SessionLocal
from core.models import Report

REPORTS_DIR = Path("reports")

# 横幅が狭い時に非表示にする要素のクラス（core/claude_prompts.pyでClaudeに指定する）
NARROW_HIDE_CLASS = "narrow-hide"
# 横幅が狭いとみなすレポート表示幅の上限(px)
NARROW_MAX_WIDTH_PX = 600
REPORT_COMMON_STYLE = (
    f"<style>@media (max-width: {NARROW_MAX_WIDTH_PX}px) "
    f"{{ .{NARROW_HIDE_CLASS} {{ display: none !important; }} }}</style>"
)
HEAD_END_TAG = "</head>"


def add_report_common_style(html: str) -> str:
    """レポートHTMLに管理塔共通のスタイルを差し込む

    Claudeのスタイルより優先させるため、head終了の直前（headが無ければ先頭）に入れる。
    """
    index = html.lower().find(HEAD_END_TAG)
    if index < 0:
        return REPORT_COMMON_STYLE + html
    return html[:index] + REPORT_COMMON_STYLE + html[index:]


def save_report(
    job_id: int,
    worktree_path: str,
    summary: str,
    session_factory: sessionmaker = SessionLocal,
) -> str | None:
    source = Path(worktree_path) / ".claude-tower" / "report.html"
    if not source.exists():
        return None

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    html_path = REPORTS_DIR / f"job-{job_id}.html"
    html_path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")

    with session_factory() as session:
        session.add(
            Report(
                job_id=job_id,
                html_path=str(html_path),
                summary=summary[:2000],
                created_at=datetime.now(timezone.utc),
            )
        )
        session.commit()

    return str(html_path)
