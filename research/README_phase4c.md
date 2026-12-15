# Domain Memory 4C 公開プロトコルの固定

## 現在の範囲

I0・I1 のみ。Windows、既存の Python 3.15.2、合成データ、オフライン。推論と外部照会は0件。全処理は shadow で、判定・公開の権限を持たない。other_eq(1) は実験設計者が事前に指定した述語。

[run01](results/v04c/run01/) は [4A run02](results/v04a/run02/gate.json) と [4B run01](results/v04b/run01/gate.json) に結び付けている。[original.json](results/v04c/run01/original.json) に開始時点の995ファイルの相対パス、サイズ、SHA-256とGit差分のハッシュを保存した。[preservation.json](results/v04c/run01/preservation.json) は再照合結果。既存実験は一時コピーで次の3コマンドを実行した。コピー作成時の補助処理で発生したインポート漏れを setup.json に残し、検査開始前に一時コピーを作り直した。

~~~powershell
python -B dev.py
python -B report_recovery.py --run run02 --verify
python -B report_synthesis.py --run run01 --verify
~~~

[precheck.json](results/v04c/run01/precheck.json) に実行記録がある。旧検証専用コピーは旧実験に必要なデータとコードのみを持つ。隣接プロジェクトの設定や業務DBは置かない。既存テスト用のPythonコードと既存yamlのPythonファイルだけを別コピーに配置した。既存の検証器が行うGit差分の読み取りには元リポジトリとコピー先の作業ツリーを指定した。

## 公開入力と検査

- [protocol.json](v04c_start/inputs/protocol.json)、[diagnostic.json](v04c_start/inputs/diagnostic.json)、[questions.json](v04c_start/inputs/questions.json) は受領順のキー、インデント2、UTF-8、末尾LF一つ。配布ハッシュを保存前後に検証した。
- demo_representation.py は各目的の既知12件に、4Bの split/4 保存履歴から取得した4確認を加える。回答表は制御側の照合専用。履歴欠損時は停止する。
- representation_space.py はG0・G1・W4の全文法を各領域で再生成する。f04を含む項の最小被覆と負例を一つずつ除いた場合の被覆を調べ、全証拠に整合する規則群と区別する。
- representation_trial.py は一目的・一表現の公開確認だけを扱う。質問前に選択肢別の棄却予定と識別力を算出する関数は単体試験に限定。I1でc01・c02への回答を読み込む経路はない。
- report_representation.py は別プロセスで明示的な集合演算による検算を行う。I1の検査は、指導を必要としないN0とMの3文法について、探索の網羅性、正規形の代表、D32からD24への制限、診断被覆を照合する。公開確認による検査であり、転移成績は未測定。
- [public_checks.json](results/v04c/run01/public_checks.json) にワーカーごとの配置・読取一覧、実際の公開入力、入出力ハッシュ、[preflight_audit.json](results/v04c/run01/preflight_audit.json) に独立検算を記録。プロセス分離とファイル監査を使用し、OSレベルの完全な隔離は保証しない。

## 固定と再検証

初回の固定コマンドは `.\.venv\Scripts\python.exe -B demo_representation.py --run run01 --freeze`。開始前の台帳と旧実験の検証記録が必要で、既存の固定記録には書き込まない。

プロジェクト直下から次のコマンドで追加試験と固定内容を再検証できる。後者は旧検証記録のハッシュと親版を確認し、公開事前検査を再計算する。既存358件の試験と旧デモは I0 で実行済みで、このコマンドでは再実行しない。

~~~powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p test_representation.py -v
.\.venv\Scripts\python.exe -B demo_representation.py --run run01 --verify
~~~

[manifest.json](results/v04c/run01/manifest.json) は公開入力・旧証拠・コード版と開示スケジュールを記録する。[protocol_seal.json](results/v04c/run01/protocol_seal.json) が I1 の終点。全系列の適合結果、撤回結果、転移予測、採点、最終合否は未確定。次の受領対象は仲介側の R1 ブロックのみ。撤回検証の枝名 R1 とは区別する。
