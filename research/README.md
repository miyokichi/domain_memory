# 業務記憶ハーネス v0.2

little_agent の外で動く、実測下限判定の小さな実装です。プログラムはPython 3.10以上の標準ライブラリだけで動きます。図解と操作例は同梱の Memory_Guide.html をブラウザで開いてください。HTMLはデモの計算結果を使い、作業DBには接続しません。

訂正1件による学習効果は `python demo_learning.py` で再現できます。[比較レポート](results/v02/comparison.md) と [評価結果JSON](results/v02/evaluation.json) を同梱しています。実験条件と採点方法は第4節にあります。

Phase 3A の読み取り専用分析は `python demo_conflicts.py` で再現できます。[検出結果](results/v03a/conflicts.md) と [観測・根拠・比較対のJSON](results/v03a/conflicts.json) を同梱しています。

Phase 3B の B1・B2 は `python demo_context.py` で3Aの候補対に結び付く原文を比較します。独立した合成帳票の試験と採点手順は第6節にあります。

Phase 3B の B3 は `python demo_semantics.py` で意味の提案と別資料での再抽出を試し、終了後に `python report_semantics.py` で独立採点します。[比較レポート](results/v03b/b3/comparison.md)と第7節を参照してください。

Phase 3B の B4 は `python demo_eligibility.py` で使用可否の仮説と次の調査案を比較します。[調査結果](results/v03b/b4/comparison.md)と第8節を参照してください。

Phase 3B の B5 は `python demo_handoff.py` で証拠と候補の履歴を固定します。[根拠レポート](results/v03b/b5/report.md)と第9節に、過去の再生と現在の利用可否を分けて確認する手順があります。

Phase 3C の C1〜C3 は B5 の候補を再照合し、合成20観測の使用資格を入力別に評価します。[比較レポート](results/v03c/comparison.md)と第10節を参照してください。

Phase 3D の D1〜D3 は合成Excelの注記復元、意味抽出、little_agent の資料再調査を個別に測定します。[比較レポート](results/v03d/comparison.md)と第11節を参照してください。

Phase 3E の[初回実測](results/v03e-live-01/comparison.md)と、Phase 3E.1 の[出力検証・保留・原文再利用の比較](results/v03e1/comparison.md)は第12節に確認手順があります。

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

## 5　Phase 3A　現行の知識で区別できない観測を探す

```sh
python demo_conflicts.py
python -m unittest discover -s tests -p test_conflict_analysis.py
```

実験は [v0.2の保存結果](results/v02/evaluation.json) から知識版v3・v4の定義だけを抽出した [models.json](examples/v03a/models.json) を使います。作業DBやMCPサーバーの起動は不要です。生成先は `results/v03a/` です。別の場所に保存する場合は `--output 出力先` を指定します。

1. [観測入力](examples/v03a/observations.json) の各照会を指定版で再診断します。版を解決できない場合は情報不足として記録します。規定の識別子には当該版の `rule.finding_id` を使い、適用日から解決した規定版と併せて照合します。
2. [分析器](conflict_analysis.py) の純粋関数 `analyze(observations, records)` に、まず診断だけを渡し、次に[独立した合成確認記録](examples/v03a/confirmations.json)を加えます。資料名・資料版・位置で確認対象を特定し、確認者、引用、根拠ID、規定、目的、明示された可否を照合します。同一観測の重複は統合し、照会時の採否は `occurrences` に残します。矛盾した確認はその観測だけ隔離します。
3. 同一の調査組内で、用途・規定・製品・工程・項目・ライン・帳票・書式版・知識版が一致する観測を比較します。役割と親を含む見出しが同じ実測欄で、一方が使用可、他方が明示的に使用禁止の場合に限って調査候補を返します。見出しの正規化は登録済みの意味を比較するために使います。値の大小、ファイル名、位置、順番、採否、合否は意味を分ける条件にしません。単位と値の形式は入力検証に用います。
4. 全分析後に[採点用の正解](examples/v03a/gold.json)を読みます。適合率は正しく検出した対数を検出対数で、再現率は正しく検出した対数を期待対数で割ります。分母0は評価不能です。追加確認の件数は情報不足の対と根拠が矛盾する観測の合計です。複数の使用可能な実測値については集約規定の確認を提案します。

合成12組のうち、診断だけでは候補0対、確認記録を加えると期待4対をすべて検出しました。S02では使用禁止の根拠、S08では単位、S06・S10では相反する確認の解消が必要です。既知のP01〜P03は入力項目だけを取り出した回帰確認です。採点用の `usage` や `candidate_context` を与えず、候補0対、全3件とも保留となります。

Phase 3B では `confirmed.cases[].findings` の `candidate_for_refinement` を起点に、`pair` の各IDを同じ組の `observations` に照合できます。原資料、旧版の欄対応、引用、確認の対象、観測時の注記を確認してください。合成の確認元は信頼済み入力という前提で、本人認証や原資料の真偽判定は行いません。現行条件で説明できない差が、属性不足、規定の記載不足、確認誤りのどれに由来するかは追加調査が必要です。

## 6　Phase 3B　B1・B2で観測別の原文を比較する

プロジェクト直下から実行します。配布ZIPの `v03b_start/` は同名のフォルダーとして展開しておきます。3Aの保存結果がない場合は先に `python demo_conflicts.py` を実行します。

```sh
python demo_context.py
python demo_context.py --pairs v03b_start/inputs/context_pairs.json
python v03b_start/score.py results/v03b/predictions.json
python -m unittest discover -s tests -p "test_context*.py"
```

最初のコマンドは[3Aの4対](results/v03b/confirmed.json)、次のコマンドは[独立した合成帳票14組](results/v03b/predictions.json)を出力します。いずれも `--output 出力先` で保存先を変更できます。3番目のコマンドで抽出終了後に別プロセスで採点します。採点用の正解ファイルを開くのは採点器だけです。DB、MCP、外部LLMは使いません。

### 3Aから復元できた文脈

[B1](context_sources.py) は3Aの確認後の分化候補に限定し、規定・目的・適用範囲・知識版を照合します。確認記録の対象と根拠IDを確認し、観測ID、資料、版、シート、番地と `source_context` を[元の観測入力](examples/v03a/observations.json)と照合します。3Aが検証した確認記録を前提とし、確認文や可否から文脈を補いません。

| 組 | 照合した観測（各資料 r7、評価シート） | 結果と不足点 |
|---|---|---|
| S01 | sheet-S01.xlsx の G8・H8 | 「欄外注記 α」と「欄外注記 β」の文字位置 [5, 6) が異なる。注記自体の番地は未記録 |
| S04 | sheet-S04.xlsx の G8・H8 | 同じ測定値。個別注記がなく、行名や注記の参照が必要 |
| S09 | sheet-S09.xlsx と another.xlsx の G8 | 同じ番地を別資料として照合。両資料で対応する原文が必要 |
| S10 | sheet-S10.xlsx の H8・I8 | 個別注記が欠落。確認が矛盾した S10-1 は引き続き隔離 |

観測に結び付く原文差は **1/4対** で復元できました。S01 の出典は観測の添付フィールドで、`cell` は観測先、`source_cell: null` は注記元の番地が不明であることを表します。α・βの意味や使用可否との因果関係は未確認です。P01〜P03は追加資料がなく、元入力の保留を維持します。

### 独立した合成帳票と抽出方法

帳票は読取り済みのJSONです。資料・版・シート・観測セルを照合し、`edges` で個別に結び付いた同じ種類の注記、行名、見出しを比較します。セルの近さ、共通注記、表示色、採否記録は根拠にしません。片側しかない記述や対応が曖昧な引用は除外し、比較できる根拠が残らない場合は `insufficient_context` と理由・次の調査先を返します。

[B2](context_diff.py) に渡すのは構造の種類、原文順に仮IDを振った2つの引用と差分の採番開始位置です。定型文の共通部分を残し、両側の置換部分に対内だけで有効な X1、X2 等を振ります。構造化された行名などは全体が異なる場合も比較します。結果には観測IDを戻し、`kind` と観測IDで引用全文と差分を照合できます。`spans` の各値は Python の原文スライスと同じ [開始, 終了, 原文の部分文字列] です。開始は0起点、終了は含みません。

同梱の採点器で状態、出典、引用、差分位置が **14/14組** 一致しました。[採点結果](results/v03b/score.json) は抽出結果と分けて保存しています。

- 差分あり8組。K02〜K04・K10・K12 は「上／底」、K05 は「底／上」と「最小／平均」、K06 は「乾燥／湿潤」、K09 は「端部／中央」。
- 保留6組。K01 は共通見出しのみ、K07 は注記を共有、K08 は近くの文字へのリンクなし、K11 は表示情報のみ、K13 は採否記録のみ、K14 は参照版が不一致。

この試験は構造のリンクを与えた合成例です。Excelからのリンク復元や未見資料での意味理解は未評価です。文字の対応には標準ライブラリの `SequenceMatcher` を使います。繰り返しや自由な言い換えでは文字の境界が意味の境界とずれる場合があります。採否が混じる原文は既知の採否表記を検出して除外しますが、自由文の全表現を検出する保証はありません。B3では原文の意味と対象を別資料で確認する必要があります。今回の差分は判定・承認・公開知識に反映しません。

## 7　Phase 3B　B3で意味を提案し、定義を固定して再抽出する

プロジェクト直下の `v03b_b3/` と第6節の出力を使います。標準ライブラリのみで実行できます。

```sh
python v03b_b3/selfcheck.py
python -m unittest discover -s tests -p test_semantics.py
python demo_semantics.py
python report_semantics.py
```

デモと採点は別プロセスで実行します。保存先は `results/v03b/b3/` です。両コマンドに同じ `--output 出力先` を指定すれば別の実験として保存できます。保存応答を検証し直す場合は次のコマンドを使います。

```sh
python demo_semantics.py --replay results/v03b/b3/fixed/responses.json
```

### 根拠の調査と意味の提案

- [3A由来の4対](results/v03b/b3/confirmed.json)はすべて保留です。S01 は「欄外注記 α／β」の記号差のみで、注記の番地と意味を説明する凡例が不足しています。観測セルで注記位置を代用しません。派生入力の試験では同版・同資料の明示された対応と引用がある場合に限り、その観測に限定した解釈候補を返します。S04・S09・S10 は第6節の不足を引き継ぎます。これらの記録はモデルに送信しません。
- [意味提案](semantic_proposal.py)の合成試験では、元の合成帳票からB2を再実行し、保存結果と匿名入力の一致を確認します。提案側が受け取るのはバッチ内の仮ID、原文、差分と文字範囲です。[固定応答の検証結果](results/v03b/b3/fixed/discovery.json)には「底」から「底部」への拡張などを記録します。元差分の包含、別差分との重なり、観測と引用の対応、対象・定義・除外例・再抽出条件を検査します。集計の母集団と範囲は未確認です。同じ X1 でも別バッチでは別の差分です。
- [再抽出](semantic_transfer.py)では提案応答と独立した[試験用定義](results/v03b/b3/definitions/lab-D.1.json)を使います。転移入力を開く前に、キー順を揃えた空白なしのUTF-8 JSONのSHA-256と版を保存します。同一版での差替えは拒否します。[実験条件](examples/v03b/b3/manifest.json)は定義・引用台帳・各入力のハッシュを固定します。新しい試験定義は新しい版と対応する実験条件で管理します。実験用の固定に承認の効力はありません。

### 再抽出と独立採点

1回の呼出しには固定定義と匿名化した1観測だけを渡します。資料版・シート・注記セル・対象との関係はハーネス側の合成参照台帳で照合します。直接引用した既知語を `known`、未登録語を `novel` とし、未登録語は既存語彙に追加しません。対象違い、否定のみ、曖昧さ、欠落は `unknown` として値を空にして理由を残します。誤引用やタイムアウトは処理エラーです。各観測1回、再試行0回で、失敗を保留の正解に数えません。

手書きの[固定応答](examples/v03b/b3/fixed_transfer.json)は8観測16属性の契約例です。[再抽出結果](results/v03b/b3/fixed/predictions.json)は16/16一致しました。18観測に対する単語一致は26/36属性、10/18観測で一致しました。引用が正しくても別対象や否定を取り違える場合があります。採点器は意味提案の品質や保留理由の妥当性までは判定しません。全件の結果には同梱採点器、部分試験と失敗を含む試験には[比較処理](report_semantics.py)で同じ照合項目を使います。

### 任意のローカルLLM実験

OpenAI互換のローカルサーバーを利用できる場合だけ、次の MODEL_ID とポートを起動済みモデルに合わせます。接続先は `127.0.0.1` のみです。外部サービスへ転送しないローカルモデルを使用してください。

```sh
python demo_semantics.py --model MODEL_ID --port 1234
python report_semantics.py
```

合成入力での提案1回と、独立した固定定義による再抽出18回を行います。モデルID、推論条件、プロンプト版、応答、エラーは `local/` に保存します。接続失敗時に固定応答で代替しません。今回の環境では実LLMは未評価です。B3の出力には使用可否や合否を付けず、公開知識、DB、MCP、承認処理を変更しません。

## 8　Phase 3B　B4で使用条件の仮説を比較する

```sh
python -m unittest discover -s tests -p "test_eligibility*.py"
python demo_eligibility.py
python v03b_b4/score.py results/v03b/b4/predictions.json
```

プロジェクト直下で、同梱の `v03b_b4/` と第7節の固定応答の保存結果を使います。出力先は `--output 出力先` で変更できます。[デモ](demo_eligibility.py)は読み取り専用の分析を行い、[調査記録](results/v03b/b4/investigation.json)、[比較表](results/v03b/b4/comparison.md)、[採点用の予測](results/v03b/b4/predictions.json)を書き出します。同梱の参考実装と採点器は本体から読み込みません。採点は抽出後に別プロセスで実施します。

### 3種類の入力を分ける

1. 3Aの4対は意味未確認のため推定対象外です。S01 は注記位置、凡例、適用先を調べます。S04・S09・S10 は観測別の注記を探します。S09 は資料ごとに照合し、S10-1 は隔離したままです。
2. [B3の照合処理](eligibility_evidence.py)は保存済みの8観測を固定定義の版・ハッシュ、参照台帳、原文、引用範囲に照らして再検証します。全軸既知は u01 と u16 の2観測です。対象・単位・座標系、規定と適用範囲、集計母集団と範囲、意味と可否の独立確認が揃わず、比較に進む観測は0件です。別に[新しい合成3観測](examples/v03b/b4/bridge.json)をB3の再抽出処理に通し、[意味確認3件と使用可否確認2件](examples/v03b/b4/bridge_reviews.json)を照合します。比較対象3件、未回答1件、残存4候補です。残りの状態を調べるには追加資料が必要です。
3. 独立18シナリオは配布資料の集計条件、属性の意味、確認記録を合成試験の前提とします。各回とも初期証拠に戻して追加確認を順に反映します。この前提や可否をB3の既存観測に転記しません。採点対象は行動、残存真理値表、最初の調査先です。総費用、根拠照合、反例の到着前後は別途単体試験で確認します。

### 比較と調査計画

[比較器](eligibility.py)は照合済みの1範囲を受け取り、任意の二値1〜3軸について明示された状態上の全二値関数を調べます。最大8状態・256表です。使用可と使用禁止の両方の根拠が必要です。各ビットは状態順の使用可否で、1は可、0は禁止です。候補IDは定義版とハッシュ、適用範囲、軸・状態順を含む比較領域と真理値表に紐づきます。棄却した各表には矛盾する確認IDを残します。

- `novel` は値域を再検討し、`unknown` は文脈を追加取得し、処理エラーは再抽出します。条件付き回答と未確認回答は制約に使いません。同じ確認者への再質問を避けます。
- 同一観測で回答が逆なら確認記録を再調査します。併存する候補の組が違う場合は集合への依存を疑います。異なる観測で同じ属性の可否が逆なら、適用範囲、集計条件、追加軸、誤記を点検します。同じ案件で複数の候補が使用可能なら選択・集約方法を別に確認します。
- [調査計画](eligibility_plan.py)は回答パターンごとの残数を数え、分離できる仮説対数を正の整数費用で割って順位を付けます。同点なら最大残数、次に質問IDの順です。別途、未確定の全状態を覆う最小費用の確認集合を動的計画法で求めます。全状態を覆えない場合は `full_plan: null` と不足状態を返します。費用は合成例の相対値で、全二値関数・確定的な完全回答・固定加算費用を仮定しています。

初期4候補では、1回の効率は c の単独確認が 4/3、全識別の最小費用は c・d の一括確認で5です。1候補に絞っても `candidate_only` に留めます。T16 では別ロットの反例により一度残った 1010 を撤回します。ハッシュは記録の対応を検査するもので、本人確認や資料の真正性を保証しません。規定の検索、質問送信、DB操作、承認や公開は行いません。

## 9　Phase 3B　B5で履歴を再生し、最新の証拠で再確認する

第8節までの保存結果を使用します。実LLMと作業DBは不要です。

```sh
python -m unittest discover -s tests -p "test_handoff*.py"
python demo_handoff.py
python v03b_b5/score.py results/v03b/b5/predictions.json
```

[デモ](demo_handoff.py)は一時ディレクトリで各経路・分岐を再計算し、保存済みのB4結果と照合します。生成したJSONを別のPythonプロセスで再読込し、[根拠レポート](results/v03b/b5/report.md)と[時点別の判定](results/v03b/b5/checks.json)を残します。同じ内容は再出力できます。内容が変わったら `--output 新しい出力先` を指定してください。別内容の既存ファイルは上書きしません。配布された24シナリオの[予測](results/v03b/b5/predictions.json)は別の[実験用変換処理](handoff_experiment.py)から本体を呼んで生成します。採点器と参考実装を本体から読み込みません。

### T16の再生

```sh
python replay_handoff.py results/v03b/b5/b4/T16/s2.json
python replay_handoff.py results/v03b/b5/b4/T16/s2.json --current results/v03b/b5/b4/T16/current.json --runtime results/v03b/b5/b4/T16/runtime.json
python replay_handoff.py results/v03b/b5/b4/T04/s2.json --current results/v03b/b5/b4/T04/current.json --runtime results/v03b/b5/b4/T04/runtime.json
```

1. 履歴再生は `history_only` です。T16のS2時点の表1010とB4候補IDを復元できます。利用権限はありません。
2. 同じS2をS3の証拠で照合すると `withdrawn` になり、反例の確認ID `L-e-T16` を返します。S3自体は `blocked` です。停止時は終了コード1、履歴再生成功と `shadow_only` は0です。利用側は必ず `can_shadow_eligibility` と状態を確認します。
3. T04は別の仮想回答の分岐です。同じ候補IDでもT16の撤回は波及しません。T04〜T07だけがそれぞれの合成条件内で `shadow_only` です。観測の使用資格の並行比較に向けた入力準備に限ります。評価の実行、セル選択、合否判定、承認、公開は行いません。

### 検証の境界

[履歴JSON](results/v03b/b5/b4/T16/s2.json)には再計算に必要な入力を埋め込みます。[生成処理](handoff.py)は軸・状態の順序を保持し、IDで参照する記録を安定順に並べます。B4の `candidate_id` は結論を識別し、`snapshot_id` は当時の証拠と前時点への連鎖を、`digest` は本体全体を照合します。追加確認で結論が同じでも旧版は `stale` となります。証拠の削除による巻き戻しは拒否し、訂正履歴なしで撤回を解除しません。

[再検証処理](replay_handoff.py)は外側のハッシュに加えてB4を再計算し、型を含む全内容を照合します。新規利用には呼出側が渡す現在の証拠一式と、親版・比較範囲・系列・分岐・最新の証拠ID・撤回情報を固定した独立の照合情報が必要です。片方が取得できなければ `current_unavailable` です。デモでは合成の親版に `examples/v03a/models.json` のv4を指定し、各分岐の最終入力を現在の証拠としています。配布24シナリオの親ハッシュは試験用です。

この実験は呼出側が最新の証拠と撤回履歴を正しく指定する前提です。旧ファイルと照合情報を一緒に巻き戻した場合の検出、本人認証、原資料の真正性は保証しません。将来の実行直前にも再照合が必要です。

## 10　Phase 3C　C1〜C3で観測の使用資格を並行評価する

第9節で保存したB5の実データを使います。以下の例では新しい出力先を `results/v03c-run1` としています。再実行時は未使用の名前に変更してください。予測が正常に終了してから、別プロセスで採点します。

```sh
python -m unittest discover -s tests -p "test_shadow*.py"
python demo_shadow.py --current-root results/v03b/b5 --output results/v03c-run1
python report_shadow.py --output results/v03c-run1
python v03c_start/score.py results/v03c-run1/predictions.json
```

1. [照合処理](shadow_context.py)は各分岐の `s2.json` と、呼出側が指定した現在の `current.json`・`runtime.json` をB5の再生・照合処理に通します。合成親版v4の内容、定義、範囲、表の順序を含む候補を[合成設定](examples/v03c/synthetic.json)と照合します。T04〜T07は独立した分岐で、T16の撤回済み候補は対象外です。入力を開く前、実行直前、確定直前の照合が一致しなければ実験一式を停止し、[照合記録](results/v03c/gate_results.json)だけを残します。各確認時点の間だけ発生した変更や、現在の証拠と照合情報の同時巻き戻しは検出できません。
2. [予測処理](demo_shadow.py)では [合成入力](v03c_start/inputs/paired.json) のQ0を許可項目に限定します。Q1は親ハッシュを照合して個別注記と意味確認を追加します。[使用資格の評価](shadow_eligibility.py)は出典、引用、定義、B4の状態位置を検証し、該当行の可否を返します。B5にない単位・座標系は合成実験に限った仮定です。注記の照合値は配布入力から資料別に固定した `digest([axes, measurement_unit, note, text])` です。資料の真正性や確認者の身元は検証していません。
3. [採点処理](report_shadow.py)は[実行条件](results/v03c/manifest.json)と[予測](results/v03c/predictions.json)・[監査記録](results/v03c/audit.json)・照合記録のハッシュと行の一意性を確認後、配布された期待値と別条件の反例を開きます。採点式は合成試験専用です。同梱の採点器でも独立に照合できます。実行失敗は `error`、分母ゼロは `null` です。[指標と反例](results/v03c/scores.json)に分子・分母と照会先を残します。

現行版は観測別の使用資格を出力しないため、Q0・Q1とも `available=false`、`unsupported_metric` です。改善・退行は評価不能です。同じ候補内で確認済み属性を追加した効果だけを測ります。既知4状態での合成試験であり、新規ロットへの一般化と自律抽出は未評価です。セル選択、合否判定、承認、公開を行いません。

## 11　Phase 3D　合成Excelから測定の根拠を再調査する

この実験には第7節で保存したB3定義と、同じ親ディレクトリにある既存の `little_agent` とその `.venv` が必要です。Domain Memory側への追加インストールはありません。プロジェクト直下で実行し、出力先は回ごとに未使用の名前を指定します。

```sh
python -m unittest discover -s tests -p "test_source*.py"
python demo_source.py --output results/d-fixed
python report_source.py --output results/d-fixed
python demo_source.py --replay results/v03d/fixed.responses.json --output results/d-replay
python report_source.py --output results/d-replay
```

[実験起動処理](demo_source.py)は予測に必要なファイルだけをプロジェクト内の一時領域に複製し、採点用正解と参考実装を置かずに子プロセスで実行します。終了後に[集計処理](report_source.py)が[保存時のハッシュ](results/v03d/manifest.json)を照合してから、同梱の採点器を方式ごとに別プロセスで実行します。単語一致の採点には4属性の不一致があります。再生時は元のプロンプトと保存応答のハッシュも照合します。

- **D1**　[読取り処理](source_reader.py)の対象はSHA-256で固定した合成ファイル `v03d_start/inputs/CD_Records.xlsx` だけです。[初期入力](results/v03d/before.json)には個別注記を入れません。実測列を見出しで特定し、ロット・資料版・注記記号が完全一致する一意な注記を復元します。[根拠](results/v03d/evidence.json)には両側のキーの位置、規約、候補の原文を残します。固定書式用であり、数式・図・結合セルや別書式への適用は未検証です。
- **D2**　[意味の再抽出](source_meaning.py)はB3の定義版とハッシュを確認し、注記が一意のときだけ凍結定義と1件の原文を渡します。引用を一意に位置付けられないときは保留し、形式違反や処理失敗は別記します。[手書きの固定応答](examples/v03d/fixed.json)は配線試験専用です。[採点結果](results/v03d/scores.json)の未実行方式は `null` です。
- **D3**　[接続処理](source_agent.py)はlittle_agentの既存Python環境を使い、`Agent.run` に対象を1観測に限定した `read_measurement` だけを登録します。配布XLSXの絶対参照 `/xl/...` を解決して元のセル番地を保持し、既存Excelツールの `read_shared_strings` と `cell_text` を使います。`read_excel` の表テキスト出力には依存しません。既存の設定・スキル・記憶・MCP・作業DBは読み込みません。`capture_work_trace` の[記録](results/v03d/agent_scripted.trace.json)は合成試験内に保存し、work-reviewの記録・公開は呼びません。最大3応答、同じ要求の反復時は停止します。ScriptedLLMは呼出しを指定するため自律調査は未評価です。

### 実モデルで再実行する場合

外部転送のないローカル推論サーバーに、JSON応答とツール呼出に対応するモデルが既にロードされている場合に限ります。下記の `MODEL_ID` は `127.0.0.1` 上の `/v1/models` に載るモデルIDに置き換えます。推論先は同じポートの `/v1/chat/completions`、温度は0です。プロキシ・リダイレクト・APIキー・モデル取得は使いません。

```sh
python demo_source.py --model MODEL_ID --port 1234 --output results/d-local
python report_source.py --output results/d-local
```

実モデルでは `local_llm` がD2の直接抽出、`agent_local` がD3の自律調査と取得後の再抽出です。取得成功と回答での引用一致を別集計します。今回の環境ではループバックの1234・11434・8080番に待受がなく、既存の別ホスト設定には送信していません。[設定例](results/v03d/run_example.json)も参照してください。

独立した意味確認、規定の適用範囲、使用可否確認、有効な知識候補が不足しています。[3Cの利用条件](results/v03d/requirements.json)を確認するだけに留め、過去の合成規定を流用しません。12観測は開発用であり、未知の資料系列への一般化は次の課題です。

## 12　Phase 3E.1　JSONの受理・保留理由・資料の再利用を測る

既存の合成Excel、凍結定義、3E初回記録を使います。次の操作はオフラインです。3E.1の成果物と初回記録のハッシュを確認し、一時領域で送信監査と独立採点をやり直します。質問案には保存した分類を使用します。

```sh
python -m unittest discover -s tests -p "test_investigation*.py"
python v03e1_start/selfcheck.py
python investigation_summary.py --verify
python v03e1_start/score.py results/v03e1/agent_actions.json
python v03e1_start/score.py results/v03e1/controlled_actions.json
```

- **R1**　[応答処理](review_response.py)は最終本文のJSONオブジェクトと、全体を囲む単一の無印または小文字jsonのコードフェンスだけを扱います。外枠の有無を記録し、そのまま既存のB3検証を通します。[保存応答3試行の再生](results/v03e1/r1/manifest.json)にモデル呼出しはありません。
- **R2**　[調査処理](investigation.py)は観測ごとに取得根拠と要求イベントを分けます。追加の対象外要求や反復を止めても、既に照合できた保留理由を維持します。根拠のない通信障害はエラーです。[M30とM31の再現](results/v03e1/r2.json)には矛盾する両方の引用も残します。
- **R3**　[実測処理](demo_investigation.py)は初回と同じLAN推論先とモデルに限定された専用実験です。既存little_agentのPython環境で、試行ごとに新規の Agent.run に合成資料の読取りだけを登録しました。通常と制御の2経路で同じ28件を実行し、[モデルの要求](results/v03e1/r3/manifest.json)と実際の読取りを分けます。初期資料は3Dで保存した対応記録から用意し、照合先の文書・用途・版・対象・キー・引用・照合根拠を検査します。試験用スナップショットは実在する印字版とは別です。再利用対象は原文だけです。
- **制御と監査**　現行資料への要求は照合済み原文で応答します。モデルが照会せず未検証の回答を完了した場合、[後段](evidence_guard.py)で実際に現在版を読み、モデルの原回答を検証します。これはモデルの自律的な調査には加点しません。[監査](audit_investigation.py)は原資料、実際のツール出力、使用した根拠、送信本文のハッシュを照合します。[集計](report_investigation.py)は別プロセスの採点器を使います。質問案は測定終了後に内容別に分類し、未回答理由・必要な資料・照会先でまとめます。実際の送信はありません。

実験成果物は追記・上書きしません。ハッシュは記録の対応を検査するもので、原資料の真正性や操作者の認証は保証しません。測定中は原ファイルを固定し、開始・終了時のハッシュと試行前後のファイル属性を照合します。個々の試行内だけで差し替えて戻す変更は検出できない場合があります。独立した業務確認はないため、3Cへの引き渡し、承認、公開は行いません。

## 13　Phase 3E.2　保存応答の属性IDと改訂資料を検証する

[比較レポート](results/v03e2/comparison.md)と[採点結果](results/v03e2/scores.json)を、追加推論なしで再検証できます。次の操作は既存結果を上書きしません。

```sh
python -m unittest discover -s tests -p "test_regression_replay.py"
python investigation_summary.py --verify
python report_regression.py --verify
python v03e2_start/score.py results/v03e2/scenarios.json
```

[保存再生](replay_regression.py)は3Eの直接抽出24応答と3E.1の2経路各28試行を、当時の原文・定義・取得履歴で再検証します。[変換と改訂確認](replay_policy.py)は実験専用です。全属性の固定名称が一意かつ完全に一致した場合だけIDに変換し、既存検証を通します。資料の注記、照合条件、依存する規約などが変わった場合は旧抽出を流用しません。合成改訂14例では次に必要な処理までを検査します。

[独立採点](report_regression.py)の --verify はプロジェクト内の一時領域で再生し、処理時間を除く予測ハッシュと採点結果を照合します。質問案は[保存応答の事後レビュー](examples/v03e2/question_scope.json)と照合済みの根拠から分類し、判定不能なものを残します。質問の送信、判定や公開処理への適用はありません。

## 14　Phase 3F　属性の発見と転移のオフライン準備

[今回の結果](results/v03f/mock01/README.md)は模擬応答による入出力と隔離の確認です。実測は `null` です。以下はすべてオフラインで実行できます。

```sh
python -m unittest discover -s tests -p "test_discovery_trial.py"
python demo_discovery.py mock01 --verify
python report_discovery.py mock01 --verify
python v03f_start/selfcheck.py
```

別の模擬実験は未使用の名前で `python demo_discovery.py mock02` を実行し、終了後に `python report_discovery.py mock02` で採点します。既存の実験先への上書きは拒否します。実モデルへの接続機能はありません。

- [実験制御](demo_discovery.py)は実行前にコード・設定・配布プロンプトのハッシュを記録します。[予測処理](discovery_trial.py)と配布プロンプトだけを一時領域に置き、1要求ごとに独立したPythonプロセスを起動します。発見時は6観測、転移時は固定定義の限定した項目と1観測だけを渡します。プロセスごとの入力制限であり、OSによるファイルアクセスの完全な隔離までは保証しません。
- 定義の原文を保持し、引用位置と検証した語彙を付けて実験用に固定します。ゼロ提案・全候補隔離・不正応答・処理障害を区別します。固定候補がなければ転移要求はありません。brief はID・名前・語彙、full はさらに対象・定義・除外例・抽出条件を使います。
- [事後採点](report_discovery.py)は記録のハッシュと保存応答の再生を検査し、別プロセスで配布採点器を実行します。採点器や正解、過去の定義は予測プロセスに配置しません。未発見、未登録値、誤断定、エラー、条件間の変化を分けます。業務上の採否、承認、公開には使用しません。

## 15　Phase 3F.1　保存応答の理由欄と概念の境界

[3Fの正式結果](results/v03f/live01/README.md)を保全し、[事後解析](results/v03f1/replay01/README.md)で同じ32応答を4方式で比較しました。[再生処理](reason_replay.py)はAで既存の検証を直接呼び、Bで既知値・未登録値の明示的な null、Cで理由欄の欠落を許容します。Dは個別の属性だけが不正な場合の隔離効果を測る実験です。unknown の理由はどの方式でも必須です。

[独立採点](report_reasons.py)は予測固定後に配布採点器を別プロセスで実行します。[全64行の遷移](results/v03f1/replay01/rows.md)と[未登録値4項目の検討](results/v03f1/replay01/boundaries.md)を参照してください。以下は新規推論や外部通信を行わず、一時領域での再生と既存結果の比較を行います。

```sh
python -B -m unittest discover -s tests -p "test_reason_replay.py"
python -B report_reasons.py --verify
python -B v03f1_start/score.py results/v03f1/replay01/contracts.json
```

## 16　Phase 3F.2　観測事実と目的別の概念仮説

[実験報告](results/v03f2/run01/README.md)では、[3F由来の引用と事後注釈](results/v03f2/run01/observations.json)と、[独立した合成28シナリオ](results/v03f2/run01/predictions.json)を分けています。発見済み語彙を許容値の全体とみなさず、確認がない業務目的・規定は未確定のままです。

[調査処理](scope_observations.py)は凍結版に変更を加えません。[仮説比較](concept_scope.py)は確認の有効範囲、回答の矛盾、候補の不足、撤回を区別します。[実験制御](demo_scope.py)は採点情報を含まない一時領域で候補ごとの予測を先に固定し、[履歴](results/v03f2/run01/histories.json)を別プロセスで復元・再計算します。1候補になっても業務使用や公開の権限は生じません。

以下の確認はすべてオフラインです。再検証で以前の結果を上書きすることはありません。

```sh
python -B -m unittest discover -s tests -p "test_concept_scope.py"
python -B demo_scope.py --verify
python -B v03f2_start/score.py results/v03f2/run01/predictions.json
```

## 17　Phase 3F.3　仮説不足からの提案と目的別の転移

[実測報告](results/v03f3/live01/README.md)と[提案原文・観測別の比較](results/v03f3/live01/tables.md)を参照してください。S13の仮説不足を起点に合成記録欄への記載可否だけを扱います。S14の証拠矛盾では提案を停止します。実測では提案3件のIDにすべて英数字以外の文字が含まれ、全件を隔離しました。質問による絞り込みと新しい方法への転移の効果は未確認です。

[分析処理](expansion.py)は仮説と確認履歴を分離し、確認撤回時には候補を再計算します。[実験制御](expansion_run.py)と[隔離処理](expansion_worker.py)は段階ごとに入力を限定し、追加確認前の全候補を再起動後に復元します。別テーマの[模擬結果](results/v03f3/mock01/bundle.json)は実測の成績に含めていません。

次のコマンドはオフラインで実行でき、既存の結果を上書きしません。再生検証では要求本文・回答・確認履歴・観測別の出力を再構成し、独立採点と照合します。

```sh
python -B -m unittest discover -s tests -p "test_expansion*.py"
python -I -S -B -X utf8 expansion_run.py --verify
python -B v03f3_start/score.py results/v03f3/live01/bundle.json
```

### 3F.3 追試　内部IDで保存仮説を再利用

[追試報告](results/v03f3/followup01/README.md)では、初回の規則と反証例を保存したまま、ハーネスが内部IDを発行して未実行の予測2段階を計測しました。初回の正式成績は変更していません。3目的すべてで候補は1件に絞れましたが、[未照会の回答との事後照合](results/v03f3/followup01/postcheck.json)ではM4とN9に反例がありました。

`python -I -B -S -X utf8 audit_followup.py` で追試の要求本文、仮説と履歴の復元、保存された18件の事実、[独立採点](results/v03f3/followup01/scores.json)をオフラインで再検証できます。

## 18　Phase 3G　知識候補の検証と模擬規定の並行評価

[実験報告](results/v03g/run01/README.md)と[条件別比較表](results/v03g/run01/tables.md)では、3F.3追試の保存行列・18観測と、独立した合成規定BR1・20件の試験を分けています。[分析処理](verification.py)は split・challenge・reserve の質問上限を0〜4回で比較します。回答16通りと優先順位24通りを全列挙し、保留から誤断定への変化と、反証により失われた正しい判断を記録しました。実業務の判定や公開には使いません。

次の確認はすべてオフラインです。[実験制御](demo_verification.py)は予測プロセスから採点情報を隔離し、[採点処理](report_verification.py)は固定した結果を照合します。

```sh
python -B -m unittest discover -s tests -p "test_verification*.py"
python -B demo_verification.py --verify
python -B report_verification.py --verify
python -B v03g_start/score.py results/v03g/run01/predictions.json
```

## 19　Phase 3H　反例後の仮説再提案と判断回復

[実測報告](results/v03h/live01/README.md)に生成文・論理式・反証例と各段階の結果を記録しました。M4/minusの4案は形式有効でしたが、すべて初期証拠に反し、回復は0/7件でした。他の3条件は応答タイムアウトで評価不能です。L7は固定対照で4件を維持しました。[模擬結果](results/v03h/mock01/scores.json)は別に保存しています。

以下は保存記録のみを使うオフライン再検証です。新規推論を行いません。履歴と撤回、転移、本体予測の独立採点を別々のプロセスで照合できます。

```sh
python -B -m unittest discover -s tests -p "test_reform*.py"
python -I -B -S -X utf8 reform_memory.py --verify
python -I -B -S -X utf8 reform_transfer.py --verify
python -I -B -S -X utf8 report_reformation.py --verify
```
