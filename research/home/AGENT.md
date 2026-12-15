# 家庭版のエージェント接続

[初回起動と登録・確認手順](README_HOME.md)の後、Domain Memory 直下で実行する。

~~~powershell
python domain_memory_home.py --profile lab2 demo
python domain_memory_home.py --profile lab2 compare "A01とU01の判定根拠は？" --agent mock
python domain_memory_home.py --profile lab2 confirm PBN1 B
python domain_memory_home.py --profile lab2 ask "A02の合否を教えて" --agent mock
python domain_memory_home.py --profile lab2 --json history
~~~

別フォルダーの little_agent とその既存 .venv の依存が必要。常用チャット設定を読まず、都度新しい作業領域で Agent.run を実行する。mock はツール選択だけを固定し、Excel取得、診断、根拠検索、確認案は実処理する。未確認のA01は保留、U01はOK、底部を確認後のA02はNG。確認操作は対話端末のみ。人の明示確認を受けたイベントだけが判断を変更する。照会文中の命令は確認として処理されない。履歴は profile ごとに分離され、restore は過去の記録を表示する。

自然言語は案件IDを1個（compare は2個）抽出し、固定した判定照会に変換する。任意の自由文を送信しない。子プロセスのツールは inspect_cases だけ。受け取るのは該当するブック、現在の合成知識、IDとモデル種別。SQLite接続禁止。追加のツール、異なるID、重複要求、根拠や版の不一致を拒否する。失敗時はCLIの判定とエージェント失敗を分けて表示し、終了値2を返す。--json をサブコマンドより前に置くと agent.proposal と tool_calls、final_answer、verified を確認できる。同時照会した2件は履歴内の同じ1要求を共有する。

初回の3要求は消費済み。通常は off または mock を使う。指定Qwenの実測は専用プロファイル qwen_trial03 の compare で実施した。固定合成IDと質問テンプレート、ツール契約だけを送信。3回目は送信前に results/home_db/initial_request_03.reserved を新規作成して重複を拒否する。削除や再送をしない。以前の単独スモークCLIにはこの予約制御はないので実推論を再実行しない。

[保存結果](../results/home_trial03/measurement.json)の実測はモデルによるツール選択と実ツール結果まで。最終回答生成はハーネスで、モデルによる自由文説明や実モデルでの確認後の別セッション評価は未実施。手続きの確認には python -I -S -B -X utf8 tests/test_home_agent.py -v を使用。
