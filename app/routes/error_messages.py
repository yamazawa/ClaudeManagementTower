"""APIのエラーメッセージ定義

HTTPExceptionのdetailに設定する画面表示用の文言を集約する。
"""

PROJECT_NOT_FOUND = "プロジェクトが見つかりません"
SUBTASK_NOT_FOUND = "MRが見つかりません"
JOB_NOT_FOUND = "ジョブが見つかりません"
REPORT_NOT_FOUND = "レポートが見つかりません"
CLOSE_CHECK_NOT_FOUND = "クローズ確認項目が見つかりません"
ATTACHMENT_NOT_FOUND = "添付ファイルが見つかりません"
ATTACHMENT_SENT = "送信済みの添付ファイルは削除できません"
DEPLOY_RESULT_NOT_FOUND = "デプロイの実行結果がありません"
SELF_SYNC_RESULT_NOT_FOUND = "マージして最新化の実行結果がありません"

TITLE_EMPTY = "タイトルが空です"
TEXT_EMPTY = "入力内容が空です"

NOT_SUPERVISED = "run_all.py経由で起動していないため実行できません"
UNRESOLVED_MR_REMAINS = "未解決のMRが残っています"
UNCHECKED_CLOSE_CHECKS_REMAIN = "未チェックのクローズ確認項目が残っています"
NOT_UNRESOLVED_MR = "未解決のMRではありません"
NOT_CLOSED_MR = "クローズ済のMRではありません"
NOT_RESOLVED_MR = "ResolvedのMRではありません"
PR_NOT_CREATED = "PRが作成されていません"
MERGE_BLOCKED_BY_ACTIVE_JOB = "実装の実行中はマージできません"
ALREADY_IN_MERGE_QUEUE = "マージ待ちに登録済です"
EXECUTE_BLOCKED_BY_MERGE_QUEUE = "マージ待ちのMRは実装できません"
JOB_ACTIVE = "実装の実行中・実行待ちです"
WORKTREE_MISSING = "worktreeがありません"

ISSUE_CREATE_FAILED = "Issue作成に失敗しました: {reason}"
SUBTASK_CREATE_FAILED = "サブタスク作成に失敗しました: {reason}"

VOICE_DICTIONARY_WRONG_EMPTY = "誤変換の文字列が空です"
VOICE_DICTIONARY_DUPLICATE = "同じ誤変換の文字列が登録済みです"
VOICE_DICTIONARY_NOT_FOUND = "辞書の項目が見つかりません"
