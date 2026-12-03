# サブタスク: CLIタブで作成したMRを対話の中にカードで表示し、MRの実装実行ボタンへ移動できるようにするー①

CLIタブで管理塔ツールによりMRを作成した時、対話の中（発言一覧の該当位置）にアイデアマンの提案カードと同様のMRカードを表示する。カードのボタンを押したら、Issueタブで該当MRを開き（openCreatedSubtaskを利用）、MR内容の実装実行ボタンまでスクロールしてフォーカスする。
- 作成記録（core/cli_created_mrs.py・cli_created_mrsテーブル）と発言の対応付け（どの発言の後に表示するか）を設計し、再読込時も同じ位置に表示されるようにする。必要なら作成時点の発言IDなどを記録する。
- 既存の「この対話で作成したMR」一覧ボタン（cli_view.js renderCliCreatedMrs / openCliCreatedMr）も実装実行ボタンへ移動する動作に揃える。
- 見た目はidea_view.jsのカード・ボタン（subtask-action-button 等）のスタイルに揃える。
- バックエンドの変更にはpytestのテストを追加する。
## 実行指示（2026-12-03 23:10:07 UTC）

CLIタブで管理塔ツールによりMRを作成した時、対話の中（発言一覧の該当位置）にアイデアマンの提案カードと同様のMRカードを表示する。カードのボタンを押したら、Issueタブで該当MRを開き（openCreatedSubtaskを利用）、MR内容の実装実行ボタンまでスクロールしてフォーカスする。
- 作成記録（core/cli_created_mrs.py・cli_created_mrsテーブル）と発言の対応付け（どの発言の後に表示するか）を設計し、再読込時も同じ位置に表示されるようにする。必要なら作成時点の発言IDなどを記録する。
- 既存の「この対話で作成したMR」一覧ボタン（cli_view.js renderCliCreatedMrs / openCliCreatedMr）も実装実行ボタンへ移動する動作に揃える。
- 見た目はidea_view.jsのカード・ボタン（subtask-action-button 等）のスタイルに揃える。
- バックエンドの変更にはpytestのテストを追加する。

