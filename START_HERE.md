# Windows と VS Code で始める

[現在の開発手順](README.md)と[開発基準](AGENTS.md)を確認してください。新しい業務では Python 3.11 以上を使います。旧実験の配布物や評価結果を準備する必要はありません。

## little_agent で使う

このPCでは [DomainMemory.cmd](DomainMemory.cmd) を開き、業務名を入力します。チャットの「資料を追加」で [教室の合成資料](examples/discovery/folio-1.md) を選び、「学習を依頼」で質問に答えます。メッセージや学習依頼は登録資料とともに設定先の LLM に送られます。[詳しい操作と制約](docs/business.md)

送信せずに確認する場合、PowerShell で `.\.venv\Scripts\python.exe scripts/business.py --demo` を実行します。`--check` なら little_agent とも接続します。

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
