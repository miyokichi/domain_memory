# Domain Memory 4D　DM-4D-1.0

## 初期固定の境界

合成オフライン実験のI0・I1のみ。正式記録は [run01](results/v04d/run01/) の V0 と Q1 開示前で停止する。全時点で synthetic と shadow は true、can_decide と can_publish は false。実運用の規定更新、MCP、実質問、推論は扱わない。元のP01〜P03は旧試験のまま保留。開発用の例と分岐はすべて転移集計から除く。

### 再現

Windows のプロジェクト直下で実行する。記録用の初回コマンドは `python -B demo_cases_4d.py --freeze`。未使用の初期固定先と事前検証記録を必要とする。固定済みの run01 には再実行しない。

~~~powershell
.\.venv\Scripts\python.exe -B -X utf8 demo_cases_4d.py --test
.\.venv\Scripts\python.exe -B -X utf8 demo_cases_4d.py --verify <仲介側で照合したinitial_seal.jsonのSHA-256>
~~~

`--test` は4Dのコードと開発試験のみを一時ディレクトリへ複製して実行する。`--verify` は固定済みのコード、親、旧資産のハッシュを照合し、V0、Q1事前記録、開発用Excelと判断履歴を別プロセスで再現する。旧試験はその実行記録を検証する。旧試験を再実行する場合は [4Cの手順](README_phase4c.md) に沿い、既存の合成試験用コピーに限って行う。4Cの正式再採点は旧実験専用の外側で行う。

### 分離と固定

- [original.json](results/v04d/run01/original.json) は変更前のコード、試験、合成資産、保存結果、Gitの既存差分を保護する。旧入力の保全照合は外側だけで行う。
- [protocol_seal.json](results/v04d/run01/protocol_seal.json) は前段、実装、依存ファイル、試験、比較条件、スキーマ、開発結果を固定する。[initial_seal.json](results/v04d/run01/initial_seal.json) はそのSHA-256とV0、事前質問、復元監査を固定する。
- `case_excel_4d.py` は標準OOXMLの生成専用。測定結果と注記台帳の先頭行が見出し。文字列・数値ともセルの文字表現で読み、合成生成器では文字列を使う。案件のキーは [protocol.json](results/v04d/run01/protocol.json) に記載する。head の空欄や欠落は適用外。本文は対象Via・位置・統計量を指定した標準文の全文一致に限定し、引用範囲はUnicode文字単位の半開区間で保存する。推測や再集計は行わない。
- `case_control_4d.py` の batch は同一バイト列と固定時点で方式を一つずつ隔離実行する。ワーカーには許可コード、現時点の記録、単一案件の依頼、Excelの実バイト列をBase64化したものだけを配置する。転移一覧、生成仕様、旧採点器、他方式の出力を含めない。標準ライブラリ以外の読取ファイルとハッシュを記録する。Python監査と一時ディレクトリによる分離でありOSレベルの完全隔離は未検証。
- JSONはUTF-8、キー昇順、空白なし、ファイル末尾にLFを一つ。ファイルSHAはLFを含み、意味IDはLFを除く。外部からのファイルは原バイトのSHA照合後に重複キーを拒否して読み、transition へは単一イベントの正規化ダイジェストを渡す。commit は判定直前に現在の永続化済み先頭IDを再読する呼出し側の関数を必要とする。履歴再現用の過去IDを現在の先頭として扱わない。
- 数値は非負の十進文字列で整数部、小数部とも最大64桁。単位は nm または µm。表示下限と適用規定を別に保存する。元帳票の knowledge_as_of を document_knowledge_as_of に保持し、再評価では依頼のV時点を使う。取得不能・破損は error、根拠不足は hold。両方とも numeric は null。判断時の margin_nm は符号付き十進文字列。仮適用では grounded が false で support_sets は空になる。

### 比較とイベント

H は保留、K は初期規定の有効範囲、U は未確認のPに限る初期仮説の仮適用、C は両ヘッドを被覆する同一規定、D はヘッド別の明示確認。支持集合は内側が全件必須、外側が代替関係。確認件数、追加被覆数、矛盾のない確認済み全状態数を別に記録する。

質問順は Q1、Q2、Q3。ステージV1〜V3は確認、V4は撤回、V5は数値規定の部分改訂。固定された現在の状態と質問記録からのみ進める。外側で受領形式を次の内部契約に対応させ、すべてのIDとスコープを文字列で保持する。

- 共通項目は synthetic=true と event_id。
- 確認は scope と selector、撤回は kind=revoke と target_event_id。
- 改訂は kind=limit、scope、new_rule_id、limit_nm、replaces。4文字目の * は1と2に限る。
- 記録順、質問、事前記録のID、固定条件は取込み時に結び付ける。誤った親、ID再利用、未知フィールド、未開示の回答を含む入力は認めない。

[development.json](results/v04d/run01/development.json) の dev_history は正式質問と異なる開発専用分岐。開発試験の6時点と正式なV0〜V5を混ぜない。正式な確認後の復元、未見事例の重複検査、独立採点、二つの評価世界、最終受入は初期固定の対象外。
