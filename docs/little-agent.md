# little_agent から Domain Memory を呼ぶ

対象は合成規定 LAB-7 第1版の Via 検査。Domain Memory は独立したプロセスで、little_agent と改行区切りの JSON-RPC を標準入出力でやり取りする。サーバーの依存は Python 3.10 以上の標準ライブラリと Lean 4.19.0。little_agent のインストールや API キーが必要になるのは利用側だけ。旧 `server.py` と `examples/mcp.json` は旧 Python 版用。

## この PC で使う

[Lean の準備](../START_HERE.md)後、Domain Memory のルートで実行する。最初の行は外部 LLM を使わない接続試験、次の行は対話の起動。

```powershell
.\.venv\Scripts\python.exe scripts/little_agent_chat.py --check
.\.venv\Scripts\python.exe scripts/little_agent_chat.py
```

隣の `..\little_agent\.venv` を使う。別の場所にある場合は `--agent-python` に little_agent をインストールした Python のパスを指定する。自然文からツールを選ぶには little_agent 側にツール呼び出し対応の LLM 設定が必要。対話ではその設定先に入力やツール結果が送られ得るため、合成資料だけを使う。

1. チャットで `/mcp` を入力し、`domain_model`、`connected`、`2 tool(s)` を確認する。
2. 次の例を入力し、ツールの実行確認で引数を確認する。判定規則を変更する機能は公開していない。
3. 応答にモデル版、行ごとの結果、条項または保留理由があるかを見る。終了は `/exit`。

> 合成の LAB-7 第1版です。Domain Memory の版を確認し、同じ版で次の3行を判定してください。1行目は V-A で加工後実測径 209 nm、2行目は V-B で加工後実測径 209 nm、3行目は V-A で設計径 240 nm のみです。根拠と保留理由も教えてください。

| 行 | S5 の期待結果 | 根拠 |
| --- | --- | --- |
| 1 | OK | LAB-7 第1版 §2 |
| 2 | NG | LAB-7 第1版 §3 |
| 3 | 保留 | `missing_measurement`。設計径しかない |

起動スクリプトは専用作業場所 `local_data/little-agent/` と一時的な MCP 設定を使う。既存の設定ファイルは変更しない。この起動では他の MCP サーバーを読み込まず、永続メモリ、作業ログ、work-review を無効にする。作業場所に置いたファイルは終了後も残る。モデルと根拠の更新は開発側で別途行う。

## 普段の little_agent や他のクライアントに登録する

```powershell
.\.venv\Scripts\python.exe scripts/model_mcp.py --config
```

出力された `mcpServers` の下の `domain_model` を使う。常設する場合は little_agent の作業場所にある `mcp.json` に既存のサーバーを残して追加し、再起動する。サーバーを制限するプロファイルでは `mcp_servers` に `domain_model` を含める。他の stdio 対応クライアントでは出力の `command` と `args` を使い、必要に応じて `cwd` と `env` を設定する。Lean が起動プロセスの PATH から使えることを確認する。設定には端末固有のパスが含まれる。

| ツール | 引数と戻り値 |
| --- | --- |
| `describe_model` | 引数なし。採用版 ID、モデルの SHA-256、適用範囲、変更根拠とハッシュ、未解決事項を返す |
| `judge_vias` | `rows` に [入力欄](../README.md#合成デモを直接動かす) を1〜50行指定。`expected_model_sha256` に照会時のハッシュを渡すと版違いで停止する。行番号は1から、順序は入力順。結果は `results` に入る |

```json
{"rows":[{"via":"試験1","category":"V-A","measured_diameter_nm":209},{"via":"試験2","category":"V-B","measured_diameter_nm":209},{"via":"試験3","category":"V-A","design_diameter_nm":240}]}
```

little_agent 内の名前には `mcp__domain_model__` が付く。モデルと記録した根拠の整合を呼び出しごとに検査し、判定は同じモデルのバイト列を一時フォルダでコンパイルして実行する。`hold` はモデルが保留した結果。`isError` が真なら判定は成立していない。版違いでは版を再確認し、根拠不整合では採用記録を照合し、Lean 実行エラーでは開発側で `scripts/validate.py` を確認する。

## 開発環境から切り離す

```powershell
.\.venv\Scripts\python.exe scripts/model_mcp.py --export dist/domain-model-S5
.\.venv\Scripts\python.exe dist/domain-model-S5/scripts/model_mcp.py --config
```

新規フォルダに採用済みのモデル、実行入口、ツールチェーン指定、採用履歴、参照された合成根拠、Python サーバーと共通処理を書き出す。既存フォルダは上書きしない。別の場所に移したら、その場所の Python で同じ `--config` を実行する。書き出した版は固定され、開発側で訂正しても自動更新されない。配布先にも Python と Lean が必要。信頼できるファイルだけを使う。ハッシュ照合では資料の正しさや配布者の身元までは確認できない。

## 接続試験の記録

2026-12-17 に [起動スクリプト](../scripts/little_agent_chat.py) と [サーバー](../scripts/model_mcp.py) を追加。little_agent 本体と旧サーバーは変更していない。

- 実際の CLI で `/mcp` から2ツールの接続を確認。[会話試験](../tests/integration/check_little_agent.py) は LLM の呼び出し内容だけを固定し、ChatSession、実行確認、MCP 往復、Lean で上表の3行が一致。終了時に little_agent 側の標準出力・標準エラーのパイプについて ResourceWarning が出る。サーバープロセスは終了した。
- [単体試験](../tests/unit/test_model_mcp.py) で独立フォルダからの起動、根拠改変、版違い、入力エラー、保留、実行失敗を検査。新方式14件、合成回帰39件、旧版の対象回帰47件が成功。
- Excel 添付の自動解析、実際の LLM によるツール選択、会話をまたぐ反例の管理は未検証。次の仮説は、別書式では同名欄の対応付けが誤判定の主因になること。[次の試験と完了条件](next-steps.md) に沿って確かめる。
