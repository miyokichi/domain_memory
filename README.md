# 業務記憶ハーネス v0.2

little_agent の外で動く、実測下限判定の小さな実装です。プログラムはPython 3.10以上の標準ライブラリだけで動きます。図解と操作例は同梱の Memory_Guide.html をブラウザで開いてください。HTMLはデモの計算結果を使い、作業DBには接続しません。

訂正1件による学習効果は `python demo_learning.py` で再現できます。[比較レポート](results/v02/comparison.md) と [評価結果JSON](results/v02/evaluation.json) を同梱しています。実験条件と採点方法は第4節にあります。

## 1　最初に動かす

展開した domain_memory フォルダーで実行します。Windowsでは環境に合わせて python を py -3 に置き換えられます。

```sh
python demo.py
python -m unittest discover -s tests
```

引数がないデモではメモリ上にDBを作り、終了時に破棄します。LLMもネットワークも不要です。指定した新しいファイルにデモを残す場合は次のように実行します。

```sh
python demo.py demo.sqlite3
python server.py --db demo.sqlite3 check examples/query.json
python server.py --db demo.sqlite3 impact
python server.py --db demo.sqlite3 contrast examples/contrast.json
```

| 状態 | 実測205 nm、基準日2026-07-01での出力 | 更新内容 |
|---|---|---|
| v1 | UNKNOWN | 規定Aを登録。実測の入力欄は未確定 |
| v2 | OK、余裕 +5 nm | 確認した欄を実測に対応。まだ規定Bは未登録 |
| v3 | NG、余裕 −5 nm | 2026-06-01以降の下限を210 nmに改訂 |

デモで使う3回の承認は模擬です。デモのDBを実業務のDBに流用しないでください。保存する履歴は平文で、1つのDBは互いに閲覧を許可した利用者・資料の範囲に限定します。

## 2　構成と責任分担

| ファイル | 入力と出力 |
|---|---|
| server.py | little_agent用のstdio MCPと担当者用のCLI。同じMemoryを使用 |
| memory.py | 根拠照合、版管理、適用範囲の解決、判定、テスト比較、変更影響 |
| learn.py | 確認した実測セルを条件付きの見出し対応に変換。仮説を絞る事例提案 |
| demo.py | 3世代のモデルを作り、同じ入力を再評価 |
| examples/ | 訂正記録、変更、期待値付きテスト、MCP設定の各JSON |
| tests/ | 判定、保留、承認拒否、履歴、見出し学習、MCPの試験 |

LLMは資料から欄の候補を探し、必要な前提を質問します。資料読取りと判断を分けるため、入力は見出し、値、単位、資料名、版、位置を含むJSONです。ExcelやPPTのファイル自体を解釈する処理は含みません。

### 接続の手順

1. 展開した domain_memory ディレクトリを対象ワークスペース直下に置きます。本体ソースの編集は不要です。
2. examples/mcp.json の mcpServers.domain をワークスペース直下の mcp.json に追加します。既存サーバーは残します。command の python は必要に応じて実行ファイルの絶対パスに変更します。設定はワークスペースを作業ディレクトリとする想定です。
3. 名前付きの作業エージェントのプロファイルでは、既存の mcp_servers に domain を追加します。通常の default は全サーバーを対象にします。設定を反映するためプロセスを再起動します。
4. 接続試験だけをする場合は、設定例の末尾付近のDB名を domain_memory/demo.sqlite3 に変え、まず手順1のデモDBを生成してから試します。実運用に切り替える際は新しいDBに戻します。
5. チャットで /mcp を確認します。作業開始時の指示は下の例を使います。ツール選択はエージェント側の判断です。強制的に全回答を検査するフックは含みません。

> Via径の合否を求められたら、製品・工程・項目・ライン・帳票・書式版・基準日を確認し、mcp__domain__context で規定と既知の入力欄を照会する。元の資料からセル候補を調べ、mcp__domain__check に渡す。結果には規定版と採用セルを添える。UNKNOWNなら不足点を原資料で調べ、解決できない点だけ質問する。設計値を実測の代用にしない。規定を自己判断で採用しない。

試験用の依頼例は「P1、etch、via_diameter、STD、寸法評価、L1、2026-07-01の案件です。examples/query.json の入力で判定し、根拠と余裕を返して」です。JSONの値は文字列で渡します。MCPツールは context、check、diagnose、contrast、suggest_header の5個です。check は履歴を記録し、suggest_header は候補だけを保存します。

### 診断と再確認

`diagnose` は `check` と同じ入力を受ける読み取り専用の操作です。版と適用条件、使用した規定と欄対応、各セルの採否理由（`candidates`）、別書式の参考情報（`hints`）を返します。判定時の値と位置は `cell`、見出しの意味を教えた資料は `binding` にあります。各 `finding_id` は担当者がCLIの `finding` で照会できます。

保留時は `missing` と `next_action` を確認し、原資料でも解決しない場合だけ `question_if_unresolved` を使います。診断は質問の送信や履歴の保存を行いません。後日、同じ入力と保存済みの知識版で再計算できます。再計算には実行時点の診断コードが使われます。

```sh
python server.py --db demo.sqlite3 diagnose examples/query.json --version 1
python server.py --db demo.sqlite3 diagnose examples/query.json
```

### 訂正を取り込む

little_agent 側で作業前に LITTLE_AGENT_WORK_REVIEW=true を設定し、作業後に /work-review を実行します。WikiへのA2A送信は既存機能が担当します。以下はワークスペース直下からの例です。REVIEW_ID と FINDING_ID は実際の識別子、corrected.json は訂正対象の構造化入力、最後の引数は実測と確認した位置に置き換えます。

```sh
python domain_memory/server.py --db domain_memory/workspace.sqlite3 import-db .little_agent/work-review.sqlite3 REVIEW_ID
python domain_memory/server.py --db domain_memory/workspace.sqlite3 finding FINDING_ID
python domain_memory/server.py --db domain_memory/workspace.sqlite3 suggest FINDING_ID corrected.json "評価!G8"
```

import-db は指定したレビューだけを読み取り専用で開きます。取り込みは明示実行です。ready のうち引用と新しいユーザー発言または成功したツール記録を確認できたものが根拠となります。hold は除外します。資料名・版・位置が揃っていないと対応付けはできません。MCPの suggest_header はCLIの suggest と同じ処理です。

- 資料の `log_ids` から構造化されたツール引数にある対象セルと適用範囲を一意に照合できれば、`suggest FINDING_ID` だけで提案できます。自由記述の scope から適用範囲は推測しません。情報が不足する場合は上記の corrected.json を添えます。
- 同じ位置が複数ある場合は `suggest FINDING_ID corrected.json "評価!G8" --source new.xlsx --revision L2` のように絞ります。MCPでは `source` と `revision` を併用します。親見出しのない CD や設計・目標・下限の欄を実測として登録する操作は拒否します。
- 担当者は `review-binding DRAFT` で候補、既存の対応、訂正の引用、資料とログIDを照合します。確認後に `confirm-binding DRAFT REVIEWER --accept-candidate HASH` を実行します。HASH は表示された `candidate_hash` です。Domain Memory のDBに候補単位で確認者、日時、根拠、`confirmed_binding` が残ります。公開には別途 `approve` が必要です。
- 既存のユーザーログに検証可能な `confirmed_binding` がある場合は引き続き利用できます。旧DBでログとの対応情報が足りない場合は同じレビューを再度取り込みます。公開済みの知識と履歴はそのまま読めます。

## 3　新しいDBで承認操作を追う

以下は domain_memory ディレクトリ内で上から順に実行する一連の例です。初回は learning.sqlite3 がない状態で始めてください。候補番号は実行のたびに採番されます。下の HASH は直前の review-binding で内容を確認してから candidate_hash の値に置き換えます。

```sh
python server.py --db learning.sqlite3 import-review examples/1_review.json
python server.py --db learning.sqlite3 propose examples/1_patch.json
python server.py --db learning.sqlite3 evaluate 1 examples/1_suite.json
python server.py --db learning.sqlite3 approve 1 examples/1_suite.json demo
python server.py --db learning.sqlite3 check examples/query.json

python server.py --db learning.sqlite3 import-review examples/2_review.json
python server.py --db learning.sqlite3 suggest demo2:1 examples/query.json "評価!G8"
python server.py --db learning.sqlite3 review-binding 2
python server.py --db learning.sqlite3 confirm-binding 2 demo --accept-candidate HASH
python server.py --db learning.sqlite3 evaluate 2 examples/2_suite.json
python server.py --db learning.sqlite3 approve 2 examples/2_suite.json demo
python server.py --db learning.sqlite3 check examples/query.json

python server.py --db learning.sqlite3 import-review examples/3_review.json
python server.py --db learning.sqlite3 propose examples/3_patch.json
python server.py --db learning.sqlite3 evaluate 3 examples/3_suite.json
python server.py --db learning.sqlite3 approve 3 examples/3_suite.json demo
python server.py --db learning.sqlite3 check examples/query.json
python server.py --db learning.sqlite3 impact
```

- propose は既存の根拠と同じ資料名・版・位置を持つ変更案を登録します。規定値と発効日は担当者が構造化して指定します。
- suggest は確認済みの実測欄を一般化します。照合のキーは製品、工程、対象、ライン、帳票、書式版、親見出し込みの欄名。確認時のセル位置は証拠として残ります。列が移動しても同じ見出しを使えます。
- evaluate は現行版と候補版で同じ入力を判定します。期待する合否に加えて採用セル位置と規定版、または保留理由まで比較します。変更対象の未検査、過去入力の削除、重複入力、領域外の正解変更があれば採用できません。規定の改訂では、提案した規定が実際に選ばれる入力に限り期待値を変更できます。実測欄が登録済みの範囲では、その規定による数値判定を最低1件含めます。
- approve はトランザクション内で再検証し、親の版が変わっていたら停止します。承認者名は監査メモであり、本人認証ではありません。pending は未処理の一覧、reject 2 "理由" は棄却です。やり直しは新しい候補で行います。version は現行の全定義を表示します。
- impact は過去入力を元の基準日のまま現行版で再計算します。判定が同じでも根拠などが変われば返します。元の業務判断を上書きしません。

### 承認済みの保留を解消する場合

実測欄を新しく追加するとき、以前の期待値と再判定がともに UNKNOWN / missing_measurement で、有効な実測候補が一意なら、根拠を確認して OK または NG へ更新できます。既存の欄対応の置換は拒否します。保留時は従来の `reason` に加えて `diagnosis` に細分類を返します。

1. 上記の候補確認で `product, stage, item, line, report, layout, header, role, source, revision, location` を照合し、役割が `measured` であることを確認します。
2. 直近の承認済み試験をコピーし、対象の `query` を保って `expect` に合否・規定版・採用位置を指定します。同じ試験の最上位に `"expect_change": {"kind":"resolved_mapping","finding_id":"demo4:1","reason":"L2の測定結果 / CD を実測と確認"}` を加えます。根拠IDと理由は実際の訂正に合わせます。
3. `evaluate` で `changed_expectations` の変更前後、根拠、許可判定、理由コードを読み、`passed` が真なら表示された `diff_hash` を `approve` の末尾に `--accept-diff <diff_hashの値>` として渡します。確認後に試験を編集した場合は再評価します。

### 学習の境界

この試作で扱う概念は設計、目標、実測、規定下限の4種です。計算は実測1件と下限1件の比較に限定しています。単位はnm、µm、μm、umです。適用日以前の規定のうち直近の開始日を採用します。同一範囲・同一開始日の変更は明示的な置換です。終了日だけを指定する失効、複数規定間の優先順位、帳票間の自動同義語推定は含みません。

contrast は3通りの下限と設計との差という有限個の仮説を扱います。examples/contrast.json の samples に確認済みの回答を追加すると候補が絞られます。仮想例は次の質問を選ぶために使い、唯一残った仮説も規定として自動採用しません。

承認時に比較する期待値は人が用意します。誤った期待値や不十分な試験による誤採用は防ぎきれません。実業務への導入前には、承認者と作業エージェントのOS権限分離、独立した未見案件での評価、機密情報の保管と削除の設計を加えてください。DBを直接書けるプロセスに対する保護はありません。

## 4　継続学習の評価実験

```sh
python dev.py
python demo_learning.py
```

Windowsでは `.\.venv\Scripts\python.exe -X utf8 demo_learning.py` も使えます。実験ごとに新しい一時DBを作り、結果を `results/v02/` に上書きします。別の実験結果を残す場合は `--output 出力先` を指定します。外部LLMやネットワークは不要です。

1. `demo.run` で規定A・BとL1の見出し対応を含む知識版v3を作ります。検証用のL2案件が保留になることを確認します。
2. [学習用レビュー](examples/v02/training/review.json) を取り込みます。new.xlsx の評価!G8から実測欄を提案し、担当者の確認を模擬します。
3. 既存の `demo.suite(True)` 11件に [検証用の期待値変更と追加事例](examples/v02/validation/suite_changes.json) を適用します。L2の期待値1件を根拠付きで更新し、下限割れ・設計のみ・別書式の3件を加えます。14件を検証し、差分を照合して模擬承認します。
4. DBを閉じ、読み取り専用で再度開きます。ここで初めて [最終評価10件](examples/v02/final/cases.json) を読み、保存されたv3とv4を同一入力・同一正解で比較します。学習、検証、最終評価の間で資料名が重複すれば停止します。
5. [Phase 3用の3件](examples/v02/phase3/cases.json) を別集計します。TopとBottom、平均値と最小値、測定位置と統計量の組合せは、両版とも候補が一意に定まらず未解決です。各候補の実際の条件と業務上の要件は採点側に保存しています。

### データ形式と採点

[評価モジュール](evaluation.py) の `compare_cases(cases, predict, before_version, after_version)` は、診断関数に `query` のコピーと知識版だけを渡します。正解は各事例の `expect` に手作業で固定しています。JSONには両モデルの定義、データのSHA-256、候補別の採否、採点結果、失敗ID、各指標の定義と分子・分母・比率を保存します。分母0の比率はJSONで `null`、レポートで「評価不能」です。

- `expect.selected` は採用すべきセルの0始まりの添字です。合否に加えて余裕、規定の出典・版・閾値、欄対応の根拠、実際の資料のセル全体を照合します。保留では原因、次に取る行動、規定と採用セルの有無を確認します。
- 任意の `usage` 配列は入力セルと同じ順序です。業務上使用できる候補を `allowed`、禁止を `forbidden`、未確認を `unknown` とします。省略時は全件未確認です。実際の採否は `candidates[].selected` に記録します。不採用から使用禁止を推定しません。
- `transfer` は今回の訂正が適用できる別ロットを事前に指定する印です。保留解消率は合否を期待する初期保留だけを対象にします。不要な質問提案率では、資料と正解知識から合否を確定できる案件への提案を不要と定義します。実験中のユーザーへの実際の質問は0件です。
- 案件分類は誤適用を優先し、適切な保留、改善、維持（正解）、退行、維持（未解決）を判別します。誤適用で既存の正解を失った場合は退行率にも含みます。各率の分子・分母は[比較表](results/v02/comparison.md)に記載しています。

### 結果と限界

未見10件では正答7件から10件、根拠一致2件から5件（合否対象5件）、転移3/3、保留解消3/3、退行0/7、誤適用0/10でした。不要な質問提案は3/5から0/5、適切な保留は両版とも5/5です。学習前に未解決だった H01・H02・H10 は学習後に解決しました。少数の合成事例で、開発者は評価データを閲覧できます。一般化性能の推定には独立した追加データが必要です。

既存47件と評価用の追加11件を合わせて58件です。別途、ローカルの little_agent 本体の `Agent.run` と stdio MCP で H01〜H03 を確認しました。ツール選択には little_agent のテスト用 `ScriptedLLM` を使いました。外部LLMによるツール選択の精度は未評価です。

### 受入試験との対応

| ID | 主な自動試験 |
|---|---|
| T01・T02・T07 | `test_t01_t02_t07_only_confirmed_layout_changes_on_approval` |
| T03 | `test_resolved_ng_and_rule_update_keep_old_decisions`、`test_t11_t12_work_review_through_stdio_and_restart` |
| T04・T05 | `test_t04_t05_parent_order_missing_and_ambiguous`、`test_t05_design_and_bare_cd_refused_in_both_proposal_paths` |
| T06 | `test_t11_t12_work_review_through_stdio_and_restart` の別製品・工程・項目・ライン・書式試験 |
| T08 | `test_wrong_evidence`、`test_hold`、`test_t08_same_address_requires_unique_document_and_revision`、`test_t08_missing_or_unrelated_change_metadata` |
| T09 | `test_t09_omit_duplicate_or_change_input`、`test_t09_cli_reviewed_hash_is_required_and_rechecked`、`test_t09_diff_cannot_authorize_sibling_or_stale_draft` |
| T10 | `test_t10_effective_dates_and_immutable_history`、`test_units_dates` |
| T11・T12 | `test_t11_t12_work_review_through_stdio_and_restart`、`test_stdio` |
| H01・H02・H03 | `test_h01_to_h03_same_inputs_and_provenance` |
