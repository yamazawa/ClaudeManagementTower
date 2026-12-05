# サブタスク: クローズ済みのIssueにはMRを作成できないようにするー①

クローズ済みのIssueに対するMR作成をブロックする。

- 共通のMR作成処理 `core/issue_mr_creation.py` の `create_mr` で、ブランチ・Draft PR作成の前にIssueの状態をGitHubから確認する。CLOSEDなら専用の例外を送出する。
  - 既存の `get_issue` で state が取れるか確認し、取れなければ取得項目に追加する。
  - 現状はissue_titleを渡すとGitHubへの問い合わせを省略している。状態確認のため問い合わせは必須とする。ただし、同じ処理の中で直前にIssueを作成した場合（Issue+MRの同時作成）は、Openであることが明らかなので確認を省略してよい。
- 画面のMR作成API（`app/routes/subtasks.py` の `create_subtask` 等）で、この例外を400系エラーと分かりやすいメッセージ（「Issue #N はクローズ済みのため、MRを作成できません。新しいIssueを作成してください。」等）に変換し、画面に表示する。
- CLIタブの管理塔ツール（`core/cli_tower_tools.py` の `create_mr_tool`）でも、同じメッセージをエラーとしてClaudeへ返す。
- 画面側でクローズ済みIssueを選択中の場合は、MR追加の操作を無効化するか、押下時に上記エラーを表示する（既存UIに合わせて判断する）。
- テストを追加する（クローズ済みIssueでの拒否・Open Issueでの作成成功・Issue+MR同時作成への影響が無いこと）。
## 実行指示（2026-12-05 01:18:47 UTC）

クローズ済みのIssueに対するMR作成をブロックする。

- 共通のMR作成処理 `core/issue_mr_creation.py` の `create_mr` で、ブランチ・Draft PR作成の前にIssueの状態をGitHubから確認する。CLOSEDなら専用の例外を送出する。
  - 既存の `get_issue` で state が取れるか確認し、取れなければ取得項目に追加する。
  - 現状はissue_titleを渡すとGitHubへの問い合わせを省略している。状態確認のため問い合わせは必須とする。ただし、同じ処理の中で直前にIssueを作成した場合（Issue+MRの同時作成）は、Openであることが明らかなので確認を省略してよい。
- 画面のMR作成API（`app/routes/subtasks.py` の `create_subtask` 等）で、この例外を400系エラーと分かりやすいメッセージ（「Issue #N はクローズ済みのため、MRを作成できません。新しいIssueを作成してください。」等）に変換し、画面に表示する。
- CLIタブの管理塔ツール（`core/cli_tower_tools.py` の `create_mr_tool`）でも、同じメッセージをエラーとしてClaudeへ返す。
- 画面側でクローズ済みIssueを選択中の場合は、MR追加の操作を無効化するか、押下時に上記エラーを表示する（既存UIに合わせて判断する）。
- テストを追加する（クローズ済みIssueでの拒否・Open Issueでの作成成功・Issue+MR同時作成への影響が無いこと）。

