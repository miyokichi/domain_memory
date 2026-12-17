# Domain Memory

手順書と担当者との対話から、**次の案件で計算や判定に使える業務モデル** を作ります。用途、入力項目、意味、条件、式、検査例を業務ごとに記録します。現場と結果が違えばその案件を保留し、根拠を確かめてから改訂します。元の判断と採用版は履歴に残ります。

[操作手順](docs/business.md) ｜ [14業務の形成と再利用](experiments/continuity/results.md) ｜ [優先順位と課題](docs/next-steps.md) ｜ [開発指示書](docs/development-directive.md) ｜ [開発基準](AGENTS.md) ｜ [移行記録](docs/migration.md)

## 資料を渡して新しい業務を始める

**Windows では [DomainMemory.cmd](DomainMemory.cmd) を開きます。** チャットには little_agent が必要です。新しい候補の生成には LLM を使います。設定先の持ち出し条件を確認するまでは合成資料で試してください。

1. 新しい業務名を選び、**資料を追加** で[教室の手順書](examples/discovery/folio-1.md)を登録します。「追加の袋数を求めたい。曖昧な点は質問して」と入力します。
2. **送信内容** で送信先と最初の依頼内容を確認して送信します。合成例では「棚から別教室の札付きを引いた枚数が使えます。足りれば追加0袋。札が棚を超えたら保留」と答えます。入力欄の取り違えがあれば **項目から作る** で定義を先に修正できます。
3. **候補を確認** で出典・単位・適用範囲・検査例と式を読みます。**別の例で検査** で手元で先に求めた答えと比較します。不一致や未確認事項を解消してから **確認した版を採用** を選びます。
4. [次の教室の表](examples/discovery/incoming/folio.csv)を追加し、**表から試算** で見出しと原票を確認します。確認済みの版と同じ書式なら、次から推論なしで処理できます。食い違いは **結果を指摘** で履歴に結び付けます。

資料の追加、独立した検査、列の確認、指摘は手元で行います。通常の発言や学習依頼では、その業務の資料・発言・公開試験・指摘などが little_agent の LLM 設定先に送られます。保存用 DB は平文です。[送信範囲と実務利用前の確認](docs/business.md#保存と送信を分ける)を参照してください。

### 独立した MCP とオフラインのデモ

Python 3.11 以上で動きます。次の操作は外部 LLM を呼びません。実ホストの接続試験と GUI には little_agent の環境が必要です。

```powershell
python scripts/business.py --demo
python scripts/business.py --check
python scripts/business.py --gui --offline
python scripts/business.py --project 台紙 --config
python scripts/business.py --export dist/business-0.4.zip
```

`--config` は stdio MCP **domain_learning** の設定例、`--export` は未使用の出力先に配布物を作ります。little_agent や LLM は同梱しません。1業務に1つの採用版を使い、案件だけを入れた一時 SQLite の制限付き SELECT で試算します。採用、独立検査、列の承認は MCP の外で利用者が行います。

### どこまで動いたか

[今回の合成実験](experiments/continuity/results.md)では、14業務中8業務で担当者役の補助を含めて試算版を作れました。定義などが足りない6業務は未採用です。採用後の別表96件は計算・分類75件、保留21件が独立採点と一致し、うち62件が採用時の検査入力と異なりました。初回6業務で小型 LLM の候補が自己試験を通過したのは0件です。項目の確認、式の修正、列の選択が結果に影響します。

[以前の外部 LLM 比較](experiments/discovery/results.md)では原文と回答を読み直す方法も採用版も48件中48件で同点でした。これらは合成の開発結果です。実務精度や自動決裁の可否、一般的な精度優位は確認していません。

[初期実験](experiments/via/README.md) ｜ [検査票の Excel 18件](experiments/inspection/results.md) ｜ [規定改訂と撤回](experiments/inspection/dates.md)

## 従来の合成検査票を little_agent から使う

**Windows では [Inspection.cmd](Inspection.cmd) をダブルクリックし、合成票 [inspection-A.xlsx](examples/inspection/inspection-A.xlsx) を選びます。** little_agent のチャットが開いたら、次のように依頼できます。

> inspection-A.xlsx を原票から判定して。2026-12-31 と 2027-01-01 で合否が変わる行と、その根拠も教えて。

A-103 は検査票Aの E9 が実測 215 nm。規定の下限が変わり、OK から NG になります。D9 は設計値です。指摘を記録した行は同じ原票の再照会で保留し、[別の照合手順](docs/little-agent.md) で確かめます。

前提は Python 3.10 以上、Lean 4.19.0、隣の `little_agent/.venv` とツールを使える LLM の設定です。**チャットの設定先に入力や抽出内容が送られ得ます。合成資料だけを使ってください。** 最初のコマンドは Python と Lean だけで動きます。

```powershell
.\.venv\Scripts\python.exe -B -X utf8 scripts/little_agent_chat.py --offline
.\.venv\Scripts\python.exe -B -X utf8 scripts/little_agent_chat.py --check
.\.venv\Scripts\python.exe -B -X utf8 scripts/little_agent_chat.py --gui --pick
```

チャットで `/mcp` を入力して `domain_model` の接続を確認できます。[対応する Excel 書式](docs/inspection-format.md) ｜ [登録する7ツールと訂正方法](docs/little-agent.md) ｜ [独立配布版の起動](docs/runtime.md)

## 合成デモを直接動かす

Lean 4.19.0 と Lake を使います。バージョンは [lean-toolchain](lean-toolchain) に固定しています。プロジェクト直下でモデルをビルドしてから、1行に1件の JSON オブジェクトを標準入力へ渡します。[Windows の準備と実行例](START_HERE.md)

```sh
lake build
printf '%s\n' '{"category":"V-B","measured_diameter_nm":209}' | lake env lean --run model/Main.lean
```

```json
{"status":"NG","rule":"LAB-7 第1版 §3","measured_diameter_nm":209}
```

これは[合成の対話](evidence/dialogues/Q2.md)から作った追補前の例です。V-A は 207 nm 以上、V-B は 215 nm 以上で OK。同じ 209 nm でも V-A は OK になります。実務の規定としては使えません。

| 入力 | 扱い |
| --- | --- |
| `category` | 検査区分。未記入・未確認の区分は保留 |
| `inspection_date` | 省略時は追補前の試算。YYYY-MM-DD、2026〜2027年。2027年は V-B のみ [218 nm に改訂](evidence/dialogues/Q3.md)。[2月1〜14日は根拠撤回のため保留](evidence/dialogues/Q4.md)。不正な日付は保留 |
| `measured_diameter_nm` | 加工後の実測径。正の整数 nm を1件。代わりに `measured_diameter` と `unit: "nm"` の組も可 |
| `via`、`design_diameter_nm`、`diameter_nm` | 識別名、設計径、意味が未確定の径。実測径を補うためには使わない |

実測欠損、複数の実測候補、単位の矛盾などは `{"status":"hold","reason":"…"}` を返します。例えば区分 V-A と設計径だけなら `missing_measurement` です。重複キーや不正な JSON は入力エラーで処理を停止します。直接実行は計算のみです。照合状態を含めた判定には `judge_workbook` または `--offline` を使います。

## 検査と再現

Python 3.10 以上の標準ライブラリで実行できます。Windows では `py -3`、Linux では `python3` も使えます。

```sh
python scripts/validate.py
python -m unittest discover -s tests/unit
python scripts/evaluate.py
python scripts/replay.py
python experiments/inspection/score.py
python experiments/inspection/check_dates.py
```

- `validate.py` は現行モデルと根拠のハッシュ、Lean の型・性質・公理依存、合成の回帰事例を検査します。単体試験は採用拒否と採点の失敗経路も扱います。
- `evaluate.py` は開発用に固定した3条件の予測を採点します。Lean や LLM を呼ばず、旧評価データも読みません。
- `replay.py` は最初の実験の Git 履歴が必要です。採用時の Lean ファイルを再実行し、同じ入力での版間の変化を比較します。学習の再実行は含みません。

初回の別書式12件では、採用欄・値・規定・保留理由までの一致は現在資料だけで4件、自然言語の記録を加えて12件、実行可能モデルで12件でした。**自然言語方式に対する優位は未確認**です。これは訂正前の版に対する合成の比較であり、正式な転移成績には含めません。

## 技術選択と検査票の初期実証

未知業務の形成では、業務ごとに専用の入力ツールを実装せずに試せる方法を優先しています。以下は検査票で初期仮説を検証した Lean 版の構成です。採用済みの版、根拠、試験は保存しています。

| 役割 | 初期の方法 |
| --- | --- |
| Model Learner | Codex が資料と現行モデルを比較し、仮説・確認質問・Lean の変更候補を作る |
| Domain Model | 対象、属性、関係、制約、処理、目的を必要な範囲で表す。根拠は別に保存する |
| Model Runtime | Lean 4 で実行し、入力・適用範囲・根拠とともに判断または保留を返す |

型検査と証明で分かるのはモデル内部の性質です。資料への適合、新しい事例、従来の判断への影響を別に検証します。技術選択は実験結果に応じて見直します。

[Learn](skills/learn/SKILL.md) → [Validate](skills/validate/SKILL.md) → [Execute](skills/execute/SKILL.md) の手順で進めます。空のモデルから [資料 A](evidence/documents/A.md)、[資料 B](evidence/documents/B.md)、[確認](evidence/dialogues/Q1.md)、[実行時の反例](evidence/observations/O1.md)、[訂正](evidence/dialogues/Q2.md) の順に開示しました。[モデル本体](model/Domain.lean)と[変更理由・未解決事項](hypotheses/changes.json)は分離しています。指示書の Via 例は開発デモに限定します。

## 旧版の保存

旧開発計画は停止しました。Python の実装、試験、研究記録は従来の場所に維持しています。合成デモは Python 3.10 以上で `python demo.py` を実行します。旧評価資産を読み込む手順は新方式の開発には使いません。

[旧版の操作方法](README.legacy.md) ｜ [旧研究の位置付け](docs/research.md) ｜ [Windows の入口](START_HERE.md)
