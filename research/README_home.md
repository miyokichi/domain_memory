# Domain Memory 家庭用の合成試運転

Domain Memory のプロジェクト直下で PowerShell を開く。Python 3.10 以上、既存の .venv を使用する。実資料・運用DB・4Dの配布ファイルは不要。すべて合成の shadow で、承認と公開の権限はない。

## ネットワークなしで試す

~~~powershell
.\.venv\Scripts\python.exe -I -S -B -X utf8 home_cli.py demo
.\.venv\Scripts\python.exe -I -S -B -X utf8 home_cli.py demo --runtime little-agent --model mock
.\.venv\Scripts\python.exe -I -S -B -X utf8 home_cli.py check moved --stage revised --model off --json
~~~

先頭のコマンドは標準ライブラリだけで動く。2番目は同じ親フォルダーにある little_agent の Agent.run を1回呼び、固定応答で接続を試す。3番目はモデルを使わず、改訂後の判定だけを表示する。

## 家庭内Qwenで試す

~~~powershell
.\.venv\Scripts\python.exe -I -S -B -X utf8 home_cli.py check moved --stage revised --runtime little-agent --model qwen3.8-flash-next
~~~

このコマンドは1回の実推論を伴う。家庭の指定サーバーが稼働し、指定IDで OpenAI 互換の /v1/chat/completions を提供しているときに使う。HTTPの宛先は 192.168.11.12:8080 に限定。温度0、通信待ち115秒、候補処理の子プロセスを120秒で停止する。プロキシ、リダイレクト、自動再試行、認証、別モデルへの切替はない。実行回数の上限はコマンド1回につき推論1回。複数回の手動実行にまたがる累計制限は設けていない。

- `--model off` は候補提案なし。`mock` は固定応答で既定値。`qwen3.8-flash-next` は実推論。任意のURLやプロンプトを受け付けない。
- `--runtime direct` は既定の単独実行。`little-agent` は隣接する little_agent のソースと .venv の既存依存を参照する。Domain Memoryと互換のPythonが必要。常用のチャットプロファイルは起動しない。
- 一時作業領域で AgentConfig を組み立て、記憶は NullMemoryStore、履歴・スキル・ツール・MCP・フックは空、ログ・自動学習・作業レビューは無効にする。モデルには固定の合成注記2件と引用依頼だけを送る。システム文、ローカルパス、測定値、規定、正解、判定結果は送らない。
- モデルの役割は底部の注記記号と引用の提案だけ。demoでは移動後の主寸法1件だけを照合する。上部評価や根拠のない保留案件では照会しない。結果の `verified_candidate` は採用セルに対応する注記との一致を示す。知識の承認を意味しない。
- 候補処理失敗は `failed` と終了コード2で示す。確定済みの合成判定はそのまま表示する。入力不足の保留は UNKNOWN、正常終了は0。接続不能でも off または mock で独立に利用できる。

## 1件ずつ確認する

~~~powershell
.\.venv\Scripts\python.exe -I -S -B -X utf8 home_cli.py check before
.\.venv\Scripts\python.exe -I -S -B -X utf8 home_cli.py check moved
.\.venv\Scripts\python.exe -I -S -B -X utf8 home_cli.py check unknown-version
.\.venv\Scripts\python.exe -I -S -B -X utf8 home_cli.py check moved --stage withdrawn
.\.venv\Scripts\python.exe -I -S -B -X utf8 home_cli.py check moved --stage revised --purpose U
~~~

|入力と条件|予想結果|
|---|---|
|before → moved、P|底部201 nmがE3からE4へ移動。両方OK、余裕+1 nm。旧E3は上部218 nmなので除外|
|unknown-version、new-version|空欄版・未確認版2は UNKNOWN、revision_mismatch|
|wrong-lot、missing、stale|別ロット・注記なし・旧版注記だけならそれぞれ UNKNOWN|
|unconfirmed|対象系列の規定未確認で UNKNOWN|
|moved、withdrawn、P|K01撤回で UNKNOWN、withdrawn|
|moved、revised、P|PAN1だけ下限202 nm、E4の201 nmでNG、余裕−1 nm|
|head2、revised、P|対象外のPAN2は下限200 nmを維持、OK|
|moved、withdrawn または revised、U|K02とL1が残るためE3の218 nmでOK、余裕+18 nm|

`--stage initial` が初期状態。withdrawn と revised は初期状態から独立した二つの分岐で、変更は次回起動へ持ち越さない。`--purpose P` は主寸法、Uは上部評価。ロット・資料版・注記記号で実際に生成したExcelのセルと注記を対応させる。製品、工程、ライン、目的、系列、モード、ヘッド、様式版、資料版、有効日を既存の4D処理で照合する。対応する根拠が一意に成立したときだけD方式で数値判定する。既知版の移動例は同一様式・同一資料版内の行移動であり、未承認の新版への自動転用はしない。

`--json` で資料SHA、根拠集合、規定ID、知識スナップショット、候補別の採否、引用箇所、イベント、照会回数を確認できる。CLIは生成したExcelをメモリ内で扱い、試運転データや設定を常用環境に保存しない。

## 検証

~~~powershell
.\.venv\Scripts\python.exe -I -S -B -X utf8 tests/test_home_cli.py -v
~~~

試験はオフラインで実行する。初回の[実測記録](results/home_trial01/measurement.json)では2要求を使用した。1回目はJSONコードブロックのため読取りに失敗。原文と記号の検証を維持したまま単一のJSONコードブロックを受理し、2回目は同じ応答SHAで成功した。これは固定した一組の合成注記に対する接続確認で、一般的な文書理解や自律調査の性能は未評価。
