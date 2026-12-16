# Domain Memory S7 の起動方法

合成の LAB-7 検査票で使う開発版です。業務資料や実際の検査の合否判定には使えません。Python 3.10 以上と Lean 4.19.0 が必要です。展開先で `lean --version` を確認してください。

## すぐに試す

```powershell
py -3 -B -X utf8 scripts/little_agent_chat.py --offline
```

付属の検査票2冊を初回に読み込み、原票セル・実測値・合否・規定・案件IDを表示します。外部 LLM は使いません。既定では LAB-7 第1版の追補前を試算します。末尾に `--date 2027-01-01` を付けると追補の影響を確認できます。

## little_agent で使う

隣に `little_agent/.venv` があれば Windows で `DomainMemory.cmd` を起動し、`examples/inspection` にある合成票を選びます。little_agent の LLM 設定先に入力や判定結果が送られ得ます。別の場所にインストールした場合は、次のコマンドの Python の場所を合わせてください。

```powershell
py -3 -B -X utf8 scripts/little_agent_chat.py --gui --pick --agent-python C:\path\to\little_agent\.venv\Scripts\python.exe
```

「inspection-A.xlsx の各行を判定し、根拠を教えて」「2026-12-31 と 2027-01-01 の規定で比較して」と依頼できます。`/mcp` で接続を確認できます。`--gui --pick` を `--check` に置き換えると、固定した呼び出しで一時フォルダ内の接続試験を行います。

## MCP サーバーとして登録する

```powershell
py -3 -B -X utf8 scripts/model_mcp.py --config
```

展開先の絶対パスを使った設定を出力します。表示された `domain_model` をクライアントに登録してください。合成の原票を `local_data/inspection/inbox` に置くと判定できます。サーバーへ任意のファイルパスを渡す機能はありません。

## 保管と照合

原票のコピーと履歴は `local_data/inspection` に残ります。新規の展開先は別の保存場所になるため、更新後も同じ保存場所を使うにはサーバー、起動スクリプト、照合コマンドに共通の `--data-dir` を指定してください。指摘が付いた行は保留されます。原票のバイト列が変わると別の案件になります。再保存した票への引き継ぎは自動では行いません。

```powershell
py -3 -B -X utf8 scripts/inspection.py pending
py -3 -B -X utf8 scripts/inspection.py --help
```

合成票の照合方法と操作例は [little_agent の手順](little-agent.md)、対応書式は [検査票の作り方](inspection-format.md) にあります。開発リポジトリの Git 履歴、評価記録、モデル更新用の試験はこの配布版に含まれません。実行には信頼できる配布物を使ってください。
