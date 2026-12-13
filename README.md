# 業務記憶ハーネス v0.1

little_agent の外で動く、実測下限判定の小さな実装です。プログラムはPython 3.10以上の標準ライブラリだけで動きます。図解と操作例は同梱の Memory_Guide.html をブラウザで開いてください。HTMLはデモの計算結果を使い、作業DBには接続しません。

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
| tests/test_memory.py | 判定、保留、承認拒否、履歴、MCPの試験 |

LLMは資料から欄の候補を探し、必要な前提を質問します。資料読取りと判断を分けるため、入力は見出し、値、単位、資料名、版、位置を含むJSONです。ExcelやPPTのファイル自体を解釈する処理は含みません。

### 接続の手順

1. 展開した domain_memory ディレクトリを対象ワークスペース直下に置きます。本体ソースの編集は不要です。
2. examples/mcp.json の mcpServers.domain をワークスペース直下の mcp.json に追加します。既存サーバーは残します。command の python は必要に応じて実行ファイルの絶対パスに変更します。設定はワークスペースを作業ディレクトリとする想定です。
3. 名前付きの作業エージェントのプロファイルでは、既存の mcp_servers に domain を追加します。通常の default は全サーバーを対象にします。設定を反映するためプロセスを再起動します。
4. 接続試験だけをする場合は、設定例の末尾付近のDB名を domain_memory/demo.sqlite3 に変え、まず手順1のデモDBを生成してから試します。実運用に切り替える際は新しいDBに戻します。
5. チャットで /mcp を確認します。作業開始時の指示は下の例を使います。ツール選択はエージェント側の判断です。強制的に全回答を検査するフックは含みません。

> Via径の合否を求められたら、製品・工程・項目・ライン・帳票・書式版・基準日を確認し、mcp__domain__context で規定と既知の入力欄を照会する。元の資料からセル候補を調べ、mcp__domain__check に渡す。結果には規定版と採用セルを添える。UNKNOWNなら不足点を原資料で調べ、解決できない点だけ質問する。設計値を実測の代用にしない。規定を自己判断で採用しない。

試験用の依頼例は「P1、etch、via_diameter、STD、寸法評価、L1、2026-07-01の案件です。examples/query.json の入力で判定し、根拠と余裕を返して」です。JSONの値は文字列で渡します。MCPツールは context、check、contrast、suggest_header の4個です。check は履歴を記録し、suggest_header は候補だけを保存します。

### 訂正を取り込む

little_agent 側で作業前に LITTLE_AGENT_WORK_REVIEW=true を設定し、作業後に /work-review を実行します。WikiへのA2A送信は既存機能が担当します。以下はワークスペース直下からの例です。REVIEW_ID と FINDING_ID は実際の識別子、corrected.json は訂正対象の構造化入力、最後の引数は実測と確認した位置に置き換えます。

```sh
python domain_memory/server.py --db domain_memory/workspace.sqlite3 import-db .little_agent/work-review.sqlite3 REVIEW_ID
python domain_memory/server.py --db domain_memory/workspace.sqlite3 finding FINDING_ID
python domain_memory/server.py --db domain_memory/workspace.sqlite3 suggest FINDING_ID corrected.json "評価!G8"
```

import-db は指定したレビューだけを読み取り専用で開きます。取り込みは明示実行です。ready のうち引用と新しいユーザー発言または成功したツール記録を確認できたものが根拠となります。hold は除外します。資料名・版・位置が揃っていないと対応付けはできません。引用の存在は、解釈の正しさまで保証しません。承認者が原資料を確認してください。MCPの suggest_header はCLIの suggest と同じ処理です。

## 3　新しいDBで承認操作を追う

以下は domain_memory ディレクトリ内で上から順に実行する一連の例です。初回は learning.sqlite3 がない状態で始めてください。候補番号は実行のたびに採番されます。

```sh
python server.py --db learning.sqlite3 import-review examples/1_review.json
python server.py --db learning.sqlite3 propose examples/1_patch.json
python server.py --db learning.sqlite3 evaluate 1 examples/1_suite.json
python server.py --db learning.sqlite3 approve 1 examples/1_suite.json demo
python server.py --db learning.sqlite3 check examples/query.json

python server.py --db learning.sqlite3 import-review examples/2_review.json
python server.py --db learning.sqlite3 suggest demo2:1 examples/query.json "評価!G8"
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
- evaluate は現行版と候補版で同じ入力を判定します。期待する合否に加えて採用セル位置と規定版、または保留理由まで比較します。変更対象の未検査、過去入力の削除、重複入力、領域外の正解変更があれば採用できません。規定を更新するときだけ、適用範囲と開始日以降の期待値変更を許します。changed_expectations を確認してください。
- approve はトランザクション内で再検証し、親の版が変わっていたら停止します。承認者名は監査メモであり、本人認証ではありません。pending は未処理の一覧、reject 2 "理由" は棄却です。やり直しは新しい候補で行います。version は現行の全定義を表示します。
- impact は過去入力を元の基準日のまま現行版で再計算します。判定が同じでも根拠などが変われば返します。元の業務判断を上書きしません。

### 学習の境界

この試作で扱う概念は設計、目標、実測、規定下限の4種です。計算は実測1件と下限1件の比較に限定しています。単位はnm、µm、μm、umです。適用日以前の規定のうち直近の開始日を採用します。同一範囲・同一開始日の変更は明示的な置換です。終了日だけを指定する失効、複数規定間の優先順位、帳票間の自動同義語推定は含みません。

contrast は3通りの下限と設計との差という有限個の仮説を扱います。examples/contrast.json の samples に確認済みの回答を追加すると候補が絞られます。仮想例は次の質問を選ぶために使い、唯一残った仮説も規定として自動採用しません。

承認時に比較する期待値は人が用意します。誤った期待値や不十分な試験による誤採用は防ぎきれません。実業務への導入前には、承認者と作業エージェントのOS権限分離、独立した未見案件での評価、機密情報の保管と削除の設計を加えてください。DBを直接書けるプロセスに対する保護はありません。
