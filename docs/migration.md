# 移行記録　2026-12-17（日本時間）

## Phase 0 の計画

1. [新指示書](development-directive.md)を原文のまま保存し、既存の実装・仕様・試験・評価境界を調べる。
2. 旧版のコミットと保存済み研究履歴を Git で固定する。作業ツリーのアクセス制限を変更しない。
3. 旧版の合成回帰とデモを確認し、新方式で引き継ぐ原則と保留する機構を区分する。
4. 入口と開発指針を更新し、復元方法、検証範囲、次の実験と中止条件を記録する。
5. 指示書の一致、リンク、保護対象の Git ツリー、旧版の動作を照合する。正式評価は実施しない。

## 保存点と復元

- 旧ブランチ `master-v2` の HEAD は `42f29ebac18aa03440afda40e401abad9e03bd39`。移行前に注釈付きローカルタグ `archive/pre-executable-model-20261217` で固定し、同じコミットから `executable-model` を作った。リモートへの送信は行わない。
- 調査開始時にステージ済み差分はなく、通常の開発ファイルに未保存の Git 差分はなかった。`research/results/home_eval_r1/dev01/` 配下の追跡ファイル48件が削除扱いで、同時にアクセス拒否を観測した。実在・内容・削除の有無は未確認。タグが保全するのはコミット済み状態であり、読めない作業ファイルや未追跡物を含むバックアップではない。権限変更、再配置、復元、ステージはしていない。
- 旧 `research` ツリーは `f17415834cbce19edc5f215500cb96c8b8013135`、その `results` は `2c13f27f0825604bd29d58a67537fb012e2a4d85`。内容を開かず、`git rev-parse HEAD:research HEAD:research/results` で Git 上の同一性を確認できる。
- 旧ソースだけを別の空フォルダー向けに復元するには、次のように対象を列挙して書き出す。既存ツリー全体を切り替えない。旧評価記録の取得・展開は含めない。

```sh
git rev-list -n 1 archive/pre-executable-model-20261217
git archive --format=zip --output=../domain-memory-legacy-source.zip archive/pre-executable-model-20261217 -- src demo.py server.py pyproject.toml README.md AGENTS.md docs
```

## 旧資産の判断

| 旧資産・観測 | 判断 | 新方式への対応と理由 |
| --- | --- | --- |
| `src/domain_memory/memory.py` の出典・版・場所、明示的な適用範囲、判定履歴 | 再利用する設計 | 根拠とモデルを別に置き、判断時点のモデルと採用入力を追えるようにする。属性名だけでは根拠にならない |
| `learn.py` の候補、相反する仮説を区別する例、`Memory.evaluate/approve` | 再利用する設計 | 概念分化の契機、質問、検証、承認を分ける。仮説を判定に使わない |
| `tests/test_memory.py`、`test_binding_learning.py`、`test_mcp_learning.py` | 維持 | 数値境界、誤った欄の採用、曖昧性、退行、履歴、承認境界を確認する旧版の合成試験。新モデルには独立の事例を作る |
| `evaluation.py` と [旧評価報告](usage.md#継続学習の評価実験) | 指標の設計を再利用 | 同一入力の前後比較、根拠一致、誤適用、退行を分母付きで区別する。旧報告の合成10件の正答7→10は旧版のみの記録。今回は再採点していない |
| [旧4D予測手順](../research/README_t1_4d.md)、[独立採点](../research/README_s0_4d.md)、家庭版のコントローラーとワーカー | 隔離方針を維持 | 時点別の入力制限、予測の固定、正解の分離を継承。旧採点器は旧契約専用。開発例で正式な成績を埋めない |
| Python 判定サーバー、SQLite、MCP、little_agent、家庭版、旧研究の実行系 | 保留 | 接続や履歴管理の再導入は実験上の必要が生じた時に判断。旧実装・記録・相対配置は残す |
| 固定した閾値候補の探索、書式別の専用学習処理、旧計画の機能追加・外部レビュー前提 | 新方式では廃止候補、旧計画は停止 | 既知の業務構造をコードに先置きすると形成能力を測れない。旧コードは削除しない |

## Phase 0 の結果

- 原文の SHA-256 は `af5a13ec38225f8681b66002c24c749ac623a5cd0fd66d657d6ea32423716ed1`。添付と一致。旧 README の Git blob は `4524669ff48d968dfb07f3a1e71c1256abbf0619` で、[保存版](../README.legacy.md)と同じ。
- 変更は `README.md`、`README.legacy.md`、`AGENTS.md`、`START_HERE.md`、`.gitattributes`、`docs/{development-directive,migration,research,usage}.md`。旧ソース、実験ディレクトリ、既存試験を改変しない。
- Windows / Python 3.15.2。合成の3モジュールで **47件成功**、205 nm のデモは UNKNOWN → OK（+5 nm）→ NG（−5 nm）。コマンドは [Windows の手順](../START_HERE.md)。旧 `test_evaluation` は旧最終事例を読むため対象外。全探索する `dev.py`、`dev.py --research`、旧評価の再実行は行わない。
- ローカルの Lean 4.19.0 と Lake 5.0.0 を確認。Phase 0 では新方式の精度を測っていない。次の仮説は「空のモデルに資料を順に与えると、処理を暫定的に表し、確定していない判断を保留しつつ、確認後に実行できる」。技術的な障害が実測されるまでは Lean の直接編集で試す。

## 移行後の再確認

タグから上記の対象だけを一時フォルダーへ展開し、`research/` と `examples/` を含めずに旧デモの3判定を再現できた。旧版の合成47件も再度成功。移行前と移行後で `src`、`examples`、`research`、`research/results` の各 Git ツリー ID は同じ。正式評価の再採点や作業ツリー上の保護ファイルの内容確認はしていない。

移行後の合成実験、技術選択と次の課題は [モデル形成実験](../experiments/via/README.md) にまとめた。
