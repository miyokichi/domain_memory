# Windows と VS Code で始める

1. VS Codeで `README.md`、`dev.py`、`src/` が見えるプロジェクトフォルダーを開きます。
2. VS CodeのPowerShellターミナルで `py -3 dev.py` を実行します。`py` がなければ `python dev.py` を使います。Python 3.10以上が必要です。
3. `OK` と表示され、デモの判定が `UNKNOWN` → `OK` → `NG` と進むことを確認します。初回に `.venv` が作成されます。仮想環境の有効化やAPIキーの設定は不要です。

作成済みの環境でデモやCLIを直接動かす場合は、次のように実行します。

```powershell
.\.venv\Scripts\python.exe demo.py
.\.venv\Scripts\python.exe server.py --help
```

VS CodeのPython拡張を使う場合は、インタープリターに `.venv\Scripts\python.exe` を選びます。

次に、READMEの手順でデモDBを保存し、判定結果と根拠を確認できます。[判定結果と根拠を読む](README.md#2-判定結果と根拠を読む)
