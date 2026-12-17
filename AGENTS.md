# Domain Memory 開発基準

[方針変更・実装指示書](docs/development-directive.md)を優先する。旧ロードマップを停止し、資料・対話・業務経験から **継続的に更新される実行可能な業務モデル** を形成・検証して次の仕事に使う。設計、実装、実験、評価、改善を Codex 内で行い、ChatGPT との往復レビューを前提にしない。

## 作業の入口

- 利用者の追加方針は **未知の業務を資料や利用者とのやり取りからモデル化すること**。Lean の採否は目的に含めない。空の業務からの形成、必要な質問、反例を使った修正、次の仕事での再利用を優先する。
- 新しい入口は `scripts/business.py`、独立 MCP は `domain_learning`。手順は [業務の学習と利用](docs/business.md)。Python 3.11 以上で `python scripts/business.py --demo`、`python scripts/business.py --check`、`python -m unittest discover -s tests/unit` を実行する。GUI は [DomainMemory.cmd](DomainMemory.cmd) から little_agent の既存画面を利用する。
- [形成実験](experiments/discovery/results.md) は合成の開発データ。再現は `python experiments/discovery/reproduce.py` と `python experiments/discovery/score.py`。再生と独立採点で外部 API を呼ばない。2026-12-17 の外部試験は合成のみ・最大20回の限定許可で既に使用済み。別の実験に許可を転用しない。実際の発言・資料・試験用送信記録・DB・認証情報をコミットしない。
- [継続利用と比較実験](experiments/continuity/results.md) はすべて開示済みの合成課題。再生は `python experiments/continuity/reproduce.py` と `python experiments/continuity/fields.py`、独立採点は `python experiments/continuity/score.py`、検査入力との重複は `python experiments/continuity/overlap.py`。同書の追試もオフラインで実行できる。初回失敗、開示後の修正、担当者の補助、再生を区別する。
- LLM は項目、意味、条件、SQL、根拠の引用、検査例を提案する。処理は案件だけを入れた一時 SQLite の制限された SELECT とし、資料やモデルから任意プログラムを実行しない。有限例の一致を形式証明や業務上の正しさと解釈しない。MCP の外で利用者が確認した版だけを試算に使う。
- 手元の独立検査の正解や入力を学習者に渡さない。候補と試験を固定し、手元で照合する。未検査や不一致での採用、未確認の列による試算を許さない。正式な規則の改訂、案件の訂正、未確認の指摘を区別し、過去の判断を保存する。表示する詳細が100件でも、採用条件の影響検査は全対象を含める。

## 維持する検査票の初期実証

- [優先順位と完了条件](docs/next-steps.md) に従う。little_agent が利用する独立した [stdio MCP](docs/little-agent.md)、合成 Excel からの判定、照合履歴、規定の適用期間と変更の影響分析を維持する。手入力の試算と原票の照合を含む結論を区別する。
- [合成比較](experiments/inspection/results.md) は開示済み。追加採点は `python experiments/inspection/score.py` と `python experiments/inspection/check_dates.py`。新規予測時には採点用のファイルを読まない。過去の採用記録は保持し、追加時に以前の根拠辞書を書き換えない。
- S7 の実行入口は `scripts/model_mcp.py` と `Inspection.cmd`。旧 `server.py` は旧 Python 版専用。接続を変更したら `python scripts/little_agent_chat.py --check` で実際の little_agent と疎通を確認する。LLM の呼び出しを固定した試験と実際の資料読取試験を区別する。
- [README](README.md) と [移行記録](docs/migration.md)、[合成実験の記録](experiments/via/README.md) で対象と現状を確認する。フェーズ開始時に具体的な計画を立て、終了時に実装、判断、変更ファイル、試験・実験結果、未解決点、次の仮説を日本語で残す。
- 検査票の既存モデル変更では LLM が Lean 4 のモデルを直接編集する。根拠は資料・版・場所・範囲とともに別に保持し、観測・仮説・確認済み規則を区別する。適用日と記録日時を分け、古い判断を上書きしない。
- [Learn](skills/learn/SKILL.md) は候補と識別に必要な質問を作り、[Validate](skills/validate/SKILL.md) は証明と事例検証を別々に報告する。[Execute](skills/execute/SKILL.md) は採用済みの版を読み、不足を次の経験として返す。操作分類の専用エンジンや独自 DSL は導入しない。技術変更には問題と比較結果を記録する。
- `model/Domain.lean` が採用モデル。`lake build`、`python scripts/validate.py`、`python -m unittest discover -s tests/unit` が基本確認。Lean は実行可能コードなので信頼できる合成開発用のファイルだけを検査する。テスト用の一時ディレクトリは OS 上の完全隔離ではない。
- 変更理由、操作、対象、根拠 ID、未解決点、状態、入力、変更前モデル、生成差分、検証結果を追跡できるようにする。Git と重複する内容は参照でよい。小さな変更ごとに試験し、README の手順も実行する。
- 規則を推測で確定しない。根拠不足、曖昧、矛盾、範囲外は保留し、処理失敗と区別する。判定に影響する正式変更には信頼できる資料または権限者の確認が必要。合成実験から実務への承認・公開はできない。
- 根拠、範囲、新規事例、既存回帰、型検査・証明を確認して採否を決める。未完の証明や根拠のない公理を通さない。失敗・未確認は成功と区別する。有限例の一致、形式的な性質、実務妥当性を混同しない。

## 評価の隔離

- 新方式は合成の開発資料だけで進める。指示書の完成例を初期モデルにしない。同書の例、開発者が見た事例・正解、自己作成の試験は正式な未見評価に数えない。
- `research/` は旧実験の保存領域。`research/eval_r1_input/`、`research/results/`、旧配布物、正解・採点資産、`examples/v02/final/` を新方式から探索・読取・復元・複製しない。Git 履歴経由の参照、ACL 変更、一括ステージも避け、成否はディレクトリ単位の Git ツリー ID で照合する。権限に起因する削除表示に手を加えない。
- 学習者に未開示の入力・正解・他方式の出力を渡さない。予測時には現在の入力とその時点までの許可済み情報だけを渡す。予測を固定してから独立採点する。`tests/transfer/` と `experiments/via/predictions/` は既に開示済みの合成比較専用。`python scripts/evaluate.py` で採点、`python scripts/replay.py` で過去のモデルを再生できる。正式評価の再開は本移行に含まれない。
- DB、作業ログ、認証情報、社内資料をコミットしない。旧 work-review の取り込みは読み取り専用、MCP に承認操作を追加しない。旧手順は [旧 README](README.legacy.md) に保存した。
