# Phase 4A・4B オフライン実験

対象は配布された合成確認と、旧合成実験の保存応答。すべて synthetic / shadow、can_decide=false、can_publish=false。4Aの数値は合成案件の再計算。4Bは未承認の記載可否予測で止まる。

## 読み取り専用で再検証する

Windows、既存の CPython 3.15.2 で実施。プロジェクト直下で実行する。配布物、元の記録、作業前の差分、実行コード、Python版、固定済みの結果が揃った同じ環境を想定する。以下は一時コピーを使い、既存の結果に追記しない。

~~~powershell
.\.venv\Scripts\python.exe -B report_recovery.py --run run02 --verify
.\.venv\Scripts\python.exe -B -c "from review_phase4a import validate,location;print(validate(location('v04a','run02')))"
.\.venv\Scripts\python.exe -B report_synthesis.py --run run01 --verify
~~~

4Aの合格記録のSHA-256は `276dfb5d873c42303f6982fa800c13517abe6ec506b414f2bec6d4436645d50e`。4B開始時と再生時にこの親版を指定して照合する。原本の差分、ファイル、実行版の変更や予測・採点の不一致があれば停止する。ハッシュは照合用で、第三者の署名ではない。

全回帰を再確認する場合は次を実行する。隔離コピー内で unittest discover、旧デモ、保存再生を行う。3Dの固定応答テスト用に隣接する既存little_agentのPythonコードと同じ環境にあるyamlのPythonファイルだけを一時複製する。設定・プロファイル・運用DBは複製しない。新規インストール不要。

~~~powershell
@'
from phase4_guard import regression
from review_phase4a import EXTRA, validate, location, read
a=location('v04a','run02')
validate(a)
b=read(location('v04b','run01')/'gate.json')
extra=(*EXTRA,*b['code'],'v04ab_start/inputs/4b/search.json','v04ab_start/inputs/4b/questions.json')
print(regression(a,extra)['tests'])
'@ | .\.venv\Scripts\python.exe -B -
~~~

## 実行履歴

- phase4_guard.py で開始前の868ファイルのサイズ・SHA-256とGitの差分ハッシュを保存。配布17ファイルの構成と指定16件のチェックサムを照合。旧332試験を隔離コピーで確認した。最初の一時環境では3D試験の既存依存が不足し、既存yamlを一時複製して解消した。
- 旧デモの UNKNOWN → OK（+5 nm）→ NG（−5 nm）、3F.3初回19件・追試2件、3F.2とS14、3Gの45条件と24順序、3Hの保存済み実測・模擬応答の復元と再採点、T16、P01〜P03を確認。他の保存物は原本照合のみ。3Hの確認24件と旧カード8件は内容一致、案件20件はバイトも一致。旧カードは元ファイルのlegacy部分だけとの比較で、ファイル全体は異なる。
- 4A run01 は独立採点後の回帰用コピーで同じ確認ファイルを二度配置しようとして停止。失敗記録を残し、コピー対象の重複を除いた後に run02 を実行。結果生成およびレビュー時のコマンドは下記。生成は排他作成のため同じIDで再実行しない。
- 4Aのレビュー合格後に4Bを開始。各段階の入力とハッシュは manifest、質問前の固定記録と履歴は pool_seal、最終予測は prediction_seal、再生と回帰は verification、合格判定は gate に記録する。

~~~powershell
.\.venv\Scripts\python.exe -B demo_recovery.py --run run02
.\.venv\Scripts\python.exe -B report_recovery.py --run run02
.\.venv\Scripts\python.exe -B review_phase4a.py run02
.\.venv\Scripts\python.exe -B demo_synthesis.py --run run01 --from-4a run02
.\.venv\Scripts\python.exe -B report_synthesis.py --run run01
.\.venv\Scripts\python.exe -B review_phase4b.py run01
~~~

## 実装と境界

- phase4_io.py は一時領域、許可されたファイル、縮小した環境、読取監査、正規化JSONと確定処理を担当。各予測は作業ツリーを検索せず、新規Pythonで動く。隔離は協調的なコードの入力混入を防ぐもので、OSによる完全なアクセス制御はない。
- evidence_paths.py、resume_case.py が4Aの根拠経路と再計算を担当。demo_recovery.py の制御側だけが旧結果と将来イベントを扱う。report_recovery.py が独立採点、review_phase4a.py が保全・復元・回帰を照合する。
- rule_space.py が24状態のビット列で規則を同値類にまとめる。項の長さを最小化した後も深さ別に代表を保持する。question_plan.py は同じ試行で取得済みの回答だけから再計算する。候補IDは意味と範囲、スナップショットIDは枝・親・証拠・候補群に対応する。
- demo_synthesis.py は選択と事前投票を質問ごとに固定する。synthetic_responder.py だけが照会時に回答表のバイト列をデコードする。全候補固定・プロセス終了後に、project_synthesis.py が無ラベルの8入力へ投影する。
- report_synthesis.py、audit_space.py、audit_questions.py が全予測固定後に、独立した集合演算で代表・質問・棄却・撤回・予測を検査する。review_phase4b.py は別工程で結果を固定する。
- [4A比較](results/v04a/run02/comparison.md) と [4B全30試行](results/v04b/run01/comparison.md) を参照。上限0からの案件別遷移と未照会で誤る群のIDは [4B採点](results/v04b/run01/scores.json) にある。未実施や処理失敗を保留に加点しない。

## 試験対応

4Aは tests/test_recovery.py。4BのB02〜B07は tests/test_rule_space.py、ほかは tests/test_question_plan.py。下記の単体試験に加えて、レビュー工程で実ファイルによる再生、全試行の照合、保全を検査する。

|4A試験名|4B試験名|
|---|---|
|test_A01_original|test_B01_review|
|test_A02_direct|test_B02_features|
|test_A03_separate|test_B03_rules|
|test_A04_recovery|test_B04_representatives|
|test_A05_impact|test_B05_exhaustive|
|test_A06_direction_scope|test_B06_split|
|test_A07_conflict_and_exclusion|test_B07_stop|
|test_A08_alternative|test_B08_trials|
|test_A09_versions|test_B09_challenge|
|test_A10_fail_closed|test_B10_answers|
|test_A11_gates|test_B11_withdrawal|
|test_A12_invariance|test_B12_isolated|
| |test_B13_projection|
| |test_B14_seal|

4Aは限定置換そのものを合成確認として付与している。4Bは既知3記号の有無と他の方法の個数で表現できる範囲だけの探索。同じ8入力を繰り返すため、方式間の比較や反実仮想を独立の実務事例数に換算できない。外部通信、LLM推論、人への質問、承認、公開は行わない。
