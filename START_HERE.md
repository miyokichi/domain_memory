# Windows と VS Code で始める

[現在の開発手順](README.md)と[開発基準](AGENTS.md)を確認してください。新しい業務では Python 3.11 以上を使います。旧実験の配布物や評価結果を準備する必要はありません。

## little_agent で使う

この PC では [DomainMemory.cmd](DomainMemory.cmd) を開きます。新しい業務名を選び、**資料を追加** で[教室の合成資料](examples/discovery/folio-1.md)を登録します。**送信内容** で宛先と最初の依頼を確認します。通常のメッセージと学習依頼では、登録資料や対話などが設定先の LLM に送られます。

1. **学習を依頼** で必要な点に答えます。まず入力の意味を確かめる場合は **項目から作る** を選びます。
2. **候補を確認** で原文と照合し、**別の例で検査** で自分で用意した答えと比べます。手元で採用した版を **表から試算** で使えます。相違は **結果を指摘** に記録できます。
3. [具体的な回答例、表の操作、制約](docs/business.md)と[合成実験の結果](experiments/continuity/results.md)を確認してください。

以下は外部 LLM を使いません。デモと独立 MCP 設定の出力は Domain Memory だけで動きます。実ホストでの接続試験と画面の操作には little_agent が必要です。オフラインの画面では新規の推論を行いません。

```powershell
.\.venv\Scripts\python.exe scripts/business.py --demo
.\.venv\Scripts\python.exe scripts/business.py --project 教室 --config
.\.venv\Scripts\python.exe scripts/business.py --check
.\.venv\Scripts\python.exe scripts/business.py --gui --offline
```

## 従来の合成検査票

[Inspection.cmd](Inspection.cmd) から付属の合成 Excel を選ぶと検査票専用チャットが開きます。PowerShell では `.\.venv\Scripts\python.exe scripts/little_agent_chat.py --gui --pick` を実行します。末尾の2つのオプションを `--offline` に替えると外部 LLM を使わずに原票を判定できます。[前提と操作例](docs/little-agent.md)

## 合成の業務モデル

Lean 4.19.0 と Lake を使える PowerShell で、プロジェクト直下から実行します。elan を利用する場合、`elan toolchain list` に `leanprover/lean4:v4.19.0` がなければ `elan toolchain install leanprover/lean4:v4.19.0` で用意します。既に `$HOME\.elan` にインストールしてあるのに認識されないときは、現在の端末だけで `$env:ELAN_HOME = Join-Path $HOME '.elan'` を設定します。

```powershell
lake build
@(
  '{"category":"V-A","measured_diameter_nm":209}'
  '{"category":"V-B","measured_diameter_nm":209}'
  '{"category":"V-A","design_diameter_nm":240}'
) | lake env lean --run model/Main.lean
```

順に OK、NG、hold（実測不足）を返します。検証には Python 3.10 以上を使います。既存の `.venv` でも実行できます。

```powershell
py -3 -X utf8 scripts/validate.py
py -3 -X utf8 -m unittest discover -s tests/unit
py -3 -X utf8 scripts/evaluate.py
py -3 -X utf8 scripts/replay.py
```

最後のコマンドには実験時の Git 履歴が必要です。旧版の `dev.py` と研究側の一括テストはこの手順に含めません。

## 旧 Python 版の合成試験だけを確認する場合

Python 3.10 以上の標準ライブラリで実行できます。プロジェクト直下で次を実行します。作成済みの仮想環境を使う場合は `py -3` を `.\.venv\Scripts\python.exe` に置き換えます。

```powershell
$env:PYTHONUTF8 = '1'
py -3 -B -m unittest tests.test_memory tests.test_binding_learning tests.test_mcp_learning
py -3 -B demo.py
```

実測 205 nm のデモは `UNKNOWN → OK (+5 nm) → NG (−5 nm)` と進みます。[旧版の手順](README.legacy.md)には当時の評価実験を含みます。新方式の検証には使用しません。
