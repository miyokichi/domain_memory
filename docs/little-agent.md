# little_agent で合成 Excel 検査票を判定する

対象は **合成規定 LAB-7 第1版と追補1、モデル S7**。社内資料、個人情報、認証情報は入力しない。実業務への適用は未検証。

## 最初の1票

Windows の PowerShell で、プロジェクトまたは展開した配布物の直下から実行する。Python 3.10 以上と [Lean 4.19.0](../START_HERE.md) を用意し、`lean` を PATH から起動できるようにする。

~~~powershell
$py = if (Test-Path .\.venv\Scripts\python.exe) { ".\.venv\Scripts\python.exe" } else { "python" }
& $py scripts/little_agent_chat.py --offline --date 2026-12-31 examples/inspection/inspection-A.xlsx
~~~

`--offline` は little_agent や LLM を使わず、原票から判定し、端末にセル、値、結果、根拠、案件 ID を表示する。初回の A-103 は `検査票A!E9` の 215 nm を採用し、V-B、OK、`LAB-7 第1版 §3` となる。D9 の 210 nm は設計径。

## チャットで依頼する

隣の `..\little_agent\.venv` を自動で使う。別の場所なら各コマンドに `--agent-python` と little_agent をインストールした Python のパスを追加する。次のいずれかで起動する。

~~~powershell
& $py scripts/little_agent_chat.py examples/inspection/inspection-A.xlsx
& $py scripts/little_agent_chat.py --gui --pick
~~~

`--pick` は起動前にファイル選択画面を開く。`--gui` は little_agent のチャット画面を開く。ファイルは複数指定できる。指定を省くと受取済みの票を使い、受取フォルダが空なら付属の2票を取り込む。対応範囲は [Excel の書式と制限](inspection-format.md) を参照。

自然文での依頼には little_agent 側でツール呼び出しに対応した LLM と必要な認証情報を設定する。**依頼、ファイル名、抽出したセル値、照合メモなどが設定先の LLM に送られ得る。** 送信を避けたい場合は `--offline` を使う。

1. `/mcp` で `domain_model` が `connected`、`7 tool(s)` と表示されることを確認する。
2. 「2026-12-31 の検査です。inspection-A.xlsx を原票から判定し、各行のセルと実測値、モデル版、条項か保留理由、案件 ID を示してください」と依頼する。
3. 「同じ票で 2026-12-31 と 2027-01-01 の判定を比較し、A-103 の変化を説明してください」と依頼する。訂正や照合待ちがなければ、実測 215 nm のまま V-B の下限が 215 nm から 218 nm に変わり、**OK から NG** になる。比較は判定履歴に追加されない。

little_agent の実行確認は同じ依頼内の後続ツールまで許可する場合がある。判定履歴や照合依頼の登録も含むので依頼の範囲を確認する。専用起動時は `inspection` プロファイルと一時的な作業場所を使い、チャットの永続メモリ、作業ログ、work-review を無効にする。

## 検査日と保留の見方

- 検査日は 2026〜2027 年の `YYYY-MM-DD`。チャットでは依頼に含める。`--date` は `--offline` 専用。**日付省略は追補前の試算**。MCP で日付不明を明示するときは `inspection_date` を空文字にする。範囲外や無効な日付も `unconfirmed_inspection_date` で保留する。
- V-A は全期間で 207 nm 以上。V-B は 2026 年が 215 nm 以上、2027 年が 218 nm 以上。ただし 2027-02-01 から 02-14 までは根拠撤回中のため `rule_withdrawn` で保留する。02-15 から再開する。
- `hold` は保留。照合待ち等で併記される `calculation` は参考値で、結論には `status` を使う。`isError` が真なら処理失敗。原票の形式、モデルと根拠の整合、Lean の起動を確認する。

## 指摘を次の会話に引き継ぐ

チャットで「inspection-A.xlsx の A-103 は実測値に疑義があります。照合待ちにして」と依頼する。別の会話で同じ票を再判定すると、その行が `pending_review` になる。手入力の試算では照合状態を参照できない。

原票のコピーは `local_data/inspection/inbox/`、判定と照合履歴は `local_data/inspection/inspections.sqlite3` に残る。`--data-dir` を使う場合は起動・照合・MCP のすべてで同じ保存先を指定する。同名で内容が違う票は別名で取り込む。

案件 ID はファイル全体の SHA-256、シート名、行番号から決まる。同じバイト列なら改名しても同一案件。再保存で内容が変わると別案件になり、以前の指摘は自動移行しない。検査日を変えても同じ原票の同じ行には最新の照合状態が適用される。履歴の記録時刻は UTC。

### 手元で照合する

MCP からは指摘だけを登録できる。照合担当者は端末で `pending` の `case_id` と `id` を確認し、`history` で原票・過去の判定・指摘を照合する。

~~~powershell
& $py scripts/inspection.py pending
$caseId = Read-Host "対象の case_id"
& $py scripts/inspection.py history $caseId
~~~

以下は架空の照合例。根拠を確認できた場合だけ実行する。各操作の前に最新イベントの `id` を入力する。成功時に返る `event_id` が次の操作の対象になる。古い番号は拒否される。

~~~powershell
& $py scripts/inspection.py correct $caseId --event (Read-Host "最新の id") --nm 219 --evidence "合成再測定票 R1 第1版 E9" --note "加工後実測径を再確認"
& $py scripts/inspection.py withdraw $caseId --event (Read-Host "最新の id") --evidence "合成撤回通知 W1 第1版 2行目" --note "再測定票の対象違い"
& $py scripts/inspection.py confirm_original $caseId --event (Read-Host "最新の id") --evidence "合成照合票 R2 第1版 E9" --note "原票の実測値を再確認"
~~~

`correct` は当該行の実測値だけを正の整数 nm で訂正する。`withdraw` は訂正または原票確認を撤回し、照合待ちに戻す。照合待ちからは `correct` または `confirm_original` を選べる。**操作後は同じ原票を再判定する。** 過去の判定や原票は上書きしない。根拠の真偽や担当者の権限は自動検証しない。全案件に適用する規定の変更は別途モデルの検証と採用を要する。

## 他のクライアントへの登録・配布

~~~powershell
& $py scripts/model_mcp.py --config
~~~

出力の `mcpServers.domain_model` を既存の `mcp.json` に追加して再起動する。他の stdio クライアントには `command`、`args`、`cwd`、必要な `env` を設定する。little_agent で利用サーバーを制限している場合は `mcp_servers` に `domain_model` を追加する。

| MCP ツール | 用途 |
| --- | --- |
| `describe_model` | 採用版、適用範囲、根拠、ハッシュを確認 |
| `list_workbooks` | 受取済みの Excel 名を一覧表示 |
| `judge_workbook` | `filename` の原票を読み、照合状態を反映して各行の判定を記録 |
| `compare_workbook` | 同一票で `before_date` と `after_date` の差を試算。古い日を先に指定 |
| `report_discrepancy` | `case_id` と `note` で照合待ちを登録 |
| `case_history` | 案件の判定と照合履歴をそれぞれ直近20件まで取得 |
| `judge_vias` | `rows` に手入力した1〜50行を試算。案件履歴は参照・更新しない |

判定・比較時に `expected_model_sha256` へ照会時の `model_sha256` を渡すと、モデルが変わっていれば処理を止める。

配布用 ZIP は全体を展開して使う。開発用チェックアウトは不要。Python、Lean、チャット用の little_agent は別途用意する。開発側から固定版を新規フォルダに書き出すには `& $py scripts/model_mcp.py --export dist/domain-model-S7` を使う。採用モデルと根拠、実行スクリプト、接続試験、合成票を含み、受取済みファイルや DB は含めない。移動先で `--config` を再実行する。開発側の変更は自動配信されない。

## 確認範囲

`& $py scripts/little_agent_chat.py --check` は一時環境で付属の合成票を使う。外部 API は呼ばず、ツール選択を固定して little_agent との接続、判定、指摘後の再照会を検査する。GUI の起動と `/mcp` での7ツール接続は確認した。ファイル選択画面での手操作と利用者の LLM 設定での自動選択は未確認。

開発リポジトリの記録は [Codex がツールを選ぶ試験](codex-turn.md)、[合成 Excel の比較結果](../experiments/inspection/results.md)、[検査日と撤回の検証](../experiments/inspection/dates.md) を参照。
