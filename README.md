# Domain Memory

資料の版・適用範囲と帳票上の実測欄を根拠に、実測値が規定の下限を満たすか判定します。判定は `OK`、`NG`、`UNKNOWN` のいずれかです。担当者が訂正を確認し、試験を通して承認すると、次の案件に使う知識版が更新されます。

訂正の取込から、承認済み知識の保存と次の案件での利用までを図で確認できます。[記憶のアーキテクチャ](docs/Memory_Guide.html#memory-architecture)

## 1. まずデモを動かす

Python 3.10以上を用意し、`README.md` と `dev.py` が見えるフォルダーで実行します。デモとCLIは標準ライブラリだけで動きます。

```sh
python demo.py
```

Windowsで `python` が見つからない場合は `py -3 demo.py`、Linuxなどで `python3` を使う環境では `python3 demo.py` を実行します。引数なしのデモは、実測205 nmの合成案件をメモリ上のDBで順に判定します。

| 知識版 | 判定 | 採用した知識 |
| --- | --- | --- |
| v1 | `UNKNOWN` | 下限200 nm。実測欄が未確定 |
| v2 | `OK`、余裕 +5 nm | 実測欄を確認。下限200 nm |
| v3 | `NG`、余裕 −5 nm | 基準日に適用される改訂で下限210 nm |

## 2. 判定結果と根拠を読む

初回はまだ存在しない `demo.sqlite3` を指定します。デモは3つの知識版を作成して保存します。

```sh
python demo.py demo.sqlite3
python server.py --db demo.sqlite3 check examples/query.json
python server.py --db demo.sqlite3 diagnose examples/query.json
python server.py --db demo.sqlite3 impact
```

- `check` は現行の知識版で判定し、履歴を記録します。サンプルの結果は `NG` で、`margin_nm` は `-5` です。
- `diagnose` は候補セルごとの採否と根拠を表示します。`UNKNOWN` のときは `missing` と `next_action` を読み、原資料を確認します。`--version 1` を付けると当時の知識版で再計算できます。
- `impact` は保存した判定を元の基準日のまま現行版で再計算し、結果や根拠が変わるものを表示します。

手元の案件を入力する場合は、[query.json](examples/query.json) をコピーして製品、工程、項目、ライン、帳票、書式版、基準日とセル候補を入力します。各セルには資料名、版、位置、親見出しを含む欄名、値、単位を記載します。値は `"205"` のような十進文字列です。業務用には専用のDBを用意し、確認した規定と欄対応を登録してください。デモの規定と承認は合成データです。

## 3. 訂正の反映と little_agent 接続

- 訂正を反映するには、根拠を取り込み、変更を提案し、試験結果を担当者が確認して承認します。合成ファイルを使った一連のCLI操作を実行できます。[承認操作を追う](docs/usage.md#新しいdbで承認操作を追う)
- little_agent は stdio MCP で規定を参照し、判定や候補作成を依頼できます。担当者による承認はCLIで行います。[接続手順](docs/usage.md#接続の手順)、[MCP設定例](examples/mcp.json)
- 訂正1件の効果を再現するには `python demo_learning.py` を実行します。結果は `results/v02/` に出力され、`--output` で変更できます。[評価方法](docs/usage.md#継続学習の評価実験)、[保存済みの比較レポート](research/results/v02/comparison.md)

## 開発とフォルダー構成

`python dev.py` はプロジェクト内に `.venv` を作成または再利用し、本体テストとデモを実行します。Windowsでは `py -3 dev.py` も使えます。[Windows と VS Code で始める](START_HERE.md)

| 場所 | 内容 |
| --- | --- |
| `src/domain_memory/` | 判定・承認・学習候補の生成、CLIとMCP |
| `examples/` | 本体操作に使う合成JSONとMCP設定例 |
| `tests/` | 本体の回帰テスト |
| `docs/` | 操作手順と図解 |
| `research/` | 過去の実験コード、試験、報告書、保存済み結果 |

ルートの `server.py` と `demo.py` は、チェックアウトから起動するための入口です。パッケージとして使う場合は、pipのあるPython環境で `python -m pip install .` を実行します。その環境では `domain-memory --help` または `python -m domain_memory --help` でCLIを起動できます。`dev.py` が作る `.venv` は標準ライブラリでの実行用なので、pipは含まれていません。

図で処理を追うには、ブラウザーでガイドを開いてください。[図解ガイド](docs/Memory_Guide.html)

Phase 3以降と家庭版の手順は、実験用の作業ディレクトリとあわせて案内しています。[研究・実験の入口](docs/research.md)
