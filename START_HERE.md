# Windows と VS Code で始める

[現在の開発手順](README.md)と[開発基準](AGENTS.md)を確認してください。最初の対象は Lean 4 で直接記述した合成の業務モデルです。旧実験の配布物や評価結果を準備する必要はありません。

## 旧 Python 版の合成試験だけを確認する場合

Python 3.10 以上の標準ライブラリで実行できます。プロジェクト直下で次を実行します。作成済みの仮想環境を使う場合は `py -3` を `.\.venv\Scripts\python.exe` に置き換えます。

```powershell
$env:PYTHONUTF8 = '1'
py -3 -B -m unittest tests.test_memory tests.test_binding_learning tests.test_mcp_learning
py -3 -B demo.py
```

実測 205 nm のデモは `UNKNOWN → OK (+5 nm) → NG (−5 nm)` と進みます。[旧版の手順](README.legacy.md)には当時の評価実験を含みます。新方式の検証には使用しません。
