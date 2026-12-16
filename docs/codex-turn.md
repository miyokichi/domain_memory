# Codex と little_agent による合成の会話試験

[接続試験](little-agent.md)の次に、Codex が利用できるツールを見て呼び出し方と最終回答を選ぶ。little_agent の実体が会話、ツールの登録、MCP の往復を担当する。回答を選ぶ役だけを [ローカルの中継](../tests/integration/codex_turn.py) に接続する。外部 LLM の API キーは使わない。

## 準備

実験ごとに新しい合成用の作業場所を用意し、許可した入力だけを置く。対象の入力を参照できるように生成した信頼済みの stdio 設定を使う。採点資料、予測、他条件の出力は作業場所から分離する。設定ファイルはプロセスを起動できるため、資料として受け取った設定は使わない。

以下はプロジェクト直下の PowerShell で、入力を local_data/trial/workspace に用意し、指示を UTF-8 の prompt.txt に保存した場合の例。run-01 は新規に作る。

~~~powershell
..\little_agent\.venv\Scripts\python.exe -I -B -X utf8 tests/integration/codex_turn.py --config local_data/trial/mcp.json --workspace local_data/trial/workspace --prompt local_data/trial/prompt.txt --run-dir local_data/trial/run-01 --files
~~~

## 進め方

1. Codex が request-1.json の依頼、MCP サーバーの説明、ツール仕様を読む。利用可能なツールは domain_model のものに限る。
2. その時点で必要な呼び出しを選び、reply-1.json に保存する。別名で書き終えてから同じフォルダ内で改名する。例えば版を照会したいときは次の形式を使う。

~~~json
{"name":"mcp__domain_model__describe_model","arguments":{}}
~~~

3. request-2.json 以降には little_agent が返したツール応答が入る。応答を確認し、同じ番号の reply ファイルで必要な呼び出しを続ける。最終回答を返すときは次の形式を使う。

~~~json
{"answer":"ここに回答を入れる"}
~~~

4. final.json の回答と transcript_sha256 を固定し、transcript.jsonl のハッシュを照合してから採点する。失敗して final.json がない試行は未完了として記録する。作業ログはコミットしない。

各返信の待ち時間は最大600秒。1試行につき最終回答を含め12回まで返信できる。標準入出力で対話するときは末尾の --files を外し、同じ JSON を1行ずつ交換する。

## 結果の解釈

この試験では通常のチャットで利用できる他のツール、技能、長期記憶を無効にする。利用するツールの実行確認は試験内で自動許可する。経過時間には Codex とのやり取りや待ち時間も含む。通常の little_agent の LLM 設定での自動選択、API の消費量、正式評価での性能は別途測る。
