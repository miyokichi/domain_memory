# 家庭用 Domain Memory の起動

合成資料専用のローカル版。Domain Memory ディレクトリで次の操作を行う。初期状態ではネットワーク通信なし。初回は専用SQLiteを作成する。既存の4D実験のゲートは変更しない。

~~~powershell
python domain_memory_home.py
python domain_memory_home.py compare "A01とU01の根拠と判定は？" --agent mock
python domain_memory_home.py confirm PBN1 B
python domain_memory_home.py ask "別ロットA02の実測と合否は？" --agent mock
python domain_memory_home.py revise PBN1 202
python domain_memory_home.py impact
python domain_memory_home.py history
python domain_memory_home.py restore 1
~~~

- [登録・訂正・撤回・別セッション復元](home/README_HOME.md)
- [little_agent の接続条件、オフライン実行、失敗時の見方](home/AGENT.md)
- [最初の単独スモークの説明](README_home.md)にある実推論コマンドは今回の予算を消費済みなので実行しない。
- [実測3回目の保存出力](results/home_trial03/measurement.json)と[段階別の結果](results/dm_home/)

初回はA01が保留、U01がOK。確認の内容を端末で読んで「確認」と入力するとPBN1の底部規定を記録する。別プロセスでもA02に適用され、実測199 nmでNGになる。下限改訂後の impact でA01とA02の変更を確認できる。別の実験を始める場合は全コマンドで --profile に同じ未使用の名前を指定する。過去のDBを削除する必要はない。

## 業務モデルの取り出し

~~~powershell
python home_research.py snapshot A01
python home_research.py trace <出力されたsnapshotの64桁ID>
python home_research.py diff <変更前のID> <変更後のID>
python home_research.py verify
~~~

snapshot は登録済み合成案件から10種類の型付き要素を生成し、元のD方式と判断が一致した場合だけ results/dm_home/snapshots に別ファイルで保存する。別プロファイルには snapshot A01 --profile lab2 の形式を使う。trace は依存IDと当時の判定を出力し、現行知識を更新しない。diff は追加・削除・内容版の変化を表示する。

## 検証と限界

~~~powershell
python -B -X utf8 -m unittest discover -s tests -p "test_home*.py"
~~~

家庭版の試験だけを実行する。実推論を行わない。little_agent本体と依存パッケージが隣にあるPCを想定する。試験用の合成確認は一時プロファイル内だけで行う。対話端末を本人認証やOS権限の代わりにはできない。

各段階の results/dm_home/段階名/run01 には manifest.json、tests.json、audit.json、comparison.md、gate.json がある。verify は各段階のゲートが記録したファイルとコードのSHAを照合する。既存の4D run01はpartialのまま。4D-supplement は独立の追加監査。家庭版は業務利用不可、合成のshadow専用。

|段階|今回の到達範囲|
|---|---|
|4E-1|専用DBへの登録・変更履歴・訂正・撤回・局所改訂と再計算。自動試験では変更入力を模擬|
|4E-2|実Qwenが合成2案件の資料取得を選択。最終応答はハーネス。確認後の別セッション利用は実Agent.run＋mockで検証|
|4E-3|3方式で既知の開発例を比較。独立入力未開示、正式転移成績なし|
|5A|既存D判断からの型付き変換、逆引き、再演、差分|
|5B|7種の変更を決定論的な別枝として扱う。変更対象は実験入力。承認・自動適用なし|
|5C|手設計の縮小例で位置、対象関係、目的別分割、2観測間の差を検査。自律的な構造発見は未検証|
|6A|実ツール照会の2件と3Eの代表的障害をオフラインで再生|
|6B|合成の隔離コピーで6種類の改善スイッチを検証。本体への変更なし|
|6C|既知5例と開発用追加7例を区別。独立未知評価と実モデルでの改善は未測定。採用は保留|

研究用の追加実装は独立して試験したもので、前段の正式な全受入や後段への適用を意味しない。
