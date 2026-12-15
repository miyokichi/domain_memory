# DM-HOME-EVAL-1.1-R1 開発用の予測アダプター

既存の家庭版・4Dとは別の合成専用入口。採点、実推論、承認、公開の機能は持たない。正式評価資料や正解は不要。既存 home_evaluation.py は研究用の採点関数も含むためワーカーには入れず、同じ初期化・適用・D方式の関数を直接使う。

## オフライン再照合

Domain Memory の直下、PowerShell で実行する。全コマンドが別プロセス。Python 3.10 以上の標準ライブラリを使う。

~~~powershell
$py = ".\.venv\Scripts\python.exe"
$pin = "4fc54b685ec2df8d2e464a63a251b9be9bfa0064d75849a76562e1160745485b"
& $py -I -S -B -X utf8 home_eval_r1.py verify-program --program-sha256 $pin
& $py -I -S -B -X utf8 home_eval_r1.py verify --program-sha256 $pin --run dev01 --seal-sha256 1eca1ec1639f4a7344f3ac4f95fe2d3d82298c5ff01f827236b9e3b8185fd46a
& $py -I -S -B -X utf8 tests/test_eval_r1.py -v
~~~

開発例の新規実行は次のコマンドで行う。--number は未使用の1〜999。既存実行を上書きしない。

~~~powershell
& $py -I -S -B -X utf8 demo_eval_r1.py --program-sha256 $pin --number 2
~~~

生成と試験には demo_eval_r1.py、tests/test_eval_r1.py、case_excel_4d.py を使う。いずれも予測ワーカーには配置しない。初回の seal は results/home_eval_r1/program_seal.json を作成済み。再作成しない。

## APIと使用例

入力の置場は eval_r1_input/実行名/ 。承認済みの合成ブックと、その時点までに開示された単独イベントだけを置く。採点用ファイル、将来情報を置かない。開示側で事前確認した小文字SHA-256をコマンドに渡す。パス探索や任意ディレクトリからの読込みはない。ファイル名は英数字、下線、ハイフンと .xlsx または .json。実行名は英数字・下線・ハイフンの1〜64字。案件・単位・セッションのIDはASCII英数字と下線、ハイフン、2文字目以降はピリオドも可、96字以内。

~~~powershell
$run = "example01"
$common = @("--program-sha256", $pin, "--run", $run)
& $py -I -S -B -X utf8 home_eval_r1.py init @common
& $py -I -S -B -X utf8 home_eval_r1.py register @common --case MINI --input mini.xlsx --sha256 <資料SHA>
& $py -I -S -B -X utf8 home_eval_r1.py predict @common --case MINI --id u1 --session lab-u1
& $py -I -S -B -X utf8 home_eval_r1.py event @common --input R1.json --sha256 <開示済みイベントSHA>
& $py -I -S -B -X utf8 home_eval_r1.py snapshot @common
& $py -I -S -B -X utf8 home_eval_r1.py restore @common --head <直前に取得したhead>
& $py -I -S -B -X utf8 home_eval_r1.py predict @common --case MINI --id u2 --session lab-u2
& $py -I -S -B -X utf8 home_eval_r1.py finish @common
& $py -I -S -B -X utf8 home_eval_r1.py verify @common --seal-sha256 <finishのseal>
~~~

- register は資料を1件ずつバイト固定する。同名案件の差替え禁止。案件シートの case_id と一致するIDを指定する。読取り不能な資料も原本SHAを保持し、照会時にERRORを記録する。
- 使用するブックは既存4Dの案件、測定結果、注記台帳の3シート。案件項目は case_id、source_id、source_revision、lot_id、product、process、line、purpose、family、format_revision、mode、head、effective_date。knowledge_as_of は空欄または上記13行の場合は省略可。省略時はメモリ上の読取り用コピーに欄名のみ追加し、出典と観測IDは元バイトに結び直す。時点の埋込みは禁止。合成データの範囲は case_scope_4d.FIXED と DOMAIN。
- 測定結果はロット・資料版・役割・項目・値・単位・注記記号。注記台帳はロット・資料版・注記記号・原文。実測CDのロット・資料版・記号を完全照合する。nm、µm、μm、um の計算はDecimal。原表記と単位は回答に保持する。
- event は1回につき合成確認1件。初期状態は全方式とも4DのK01〜K04・数値規定L1。公表契約に配布入力の具体的な外装指定はないため、以下を受渡し形式として固定した。source は出典識別子、text は開示原文で、ファイルへの参照命令ではない。event は同じ証拠について開示元が対応付けた意味データ。自由文から自動推定しない。イベントの一括指定、余計なフィールド、型違い、再利用IDを拒否する。

~~~json
{"synthetic":true,"source":"LAB-NOTE-R1","text":"開発試験の合成確認 R1","event":{"synthetic":true,"event_id":"R1","scope":"PBN1","selector":"B"}}
~~~

event の内側だけを示す。下の各行は個別の形式例で、同じ対象への訂正と撤回は代替操作である。

~~~json
{"synthetic":true,"event_id":"R2","kind":"limit","scope":"PBN1","new_rule_id":"L2","limit_nm":"201","replaces":"L1"}
{"synthetic":true,"event_id":"R3","kind":"revoke","target_event_id":"R1"}
{"synthetic":true,"event_id":"R4","kind":"correct","target_event_id":"R1","scope":"PBN1","selector":"T"}
~~~

訂正は同一scopeの有効確認の撤回と置換を一括反映する。revoke の対象は有効な使用確認。下限改訂は現行規定IDを指定する。改訂IDが根拠、new_rule_id が一意な版付き規定IDとなる。開示時に意味の一致と時系列順序を管理するのは外側の担当者である。

## 公平性と保存先

各実行の results/home_eval_r1/実行名/ 以下に、操作順に000000から番号付きフォルダーを新設する。最初と各イベント後に次を固定する。

|ファイル|保存内容|照会時の利用|
|---|---|---|
|E0.json|初期版の識別情報のみ|毎回初期化。履歴は子プロセスに渡さない|
|E1.json|共通初期版と開示済みの原文・意味記録のみ|当該scope、参照IDと撤回先を絞り、処理中のみ規則を復元|
|E2.json|E1と同じ原始証拠、規則・適用範囲・有効確認・依存索引|保存した構造化状態を復元|

E1の根拠が成立した場合もE2と同じ条件で paths を出す。両方式に入る原始証拠のSHAを照合する。E2だけの追加根拠はない。旧資料の原文は当該時点に明示的に開示された text を検索対象とし、未照会ブック一覧や他案件の結果を検索しない。質問送信予算と推論予算は全方式0。提案のみ記録する。

各コマンドで過去のreceipt・資料SHA・開示順序・再構築した状態の一致を制御側で検査する。snapshot は保存済み最新版のheadと各方式のversionを返す。restore は現在のheadだけを受理する。過去の時点から予測を更新しない。predict は1単位3方式を順に別プロセスで実行する。正解、採点器、モデル、DB、他方式の予測、将来イベントは入力に含めない。

## 出力

各 predict の標準出力はJSON配列。finish は同じ行を追加順に集めて predictions.json を作成し、別の audit.json、prediction_seal.json とともに固定する。finish 後の変更は禁止。再検証は外部に保存したsealを指定する。再予測や採点は行わない。

- id は評価単位ごとに一意、同一単位の3方式では共通。session は外部から与えるセッション識別子。version は方式別の記憶内容のSHA。sha は原資料のSHA。
- decision が OK / NG なら reason は null。answer は cell、value、unit、limit、rule、margin、note、quote、paths。paths の内側はAND、外側はOR。初期限界はL1、改訂後は改訂確認IDを根拠にする。撤回済み・別目的の裏付けは使用しない。
- UNKNOWN / ERROR では answer は null。根拠不足や撤回は no_basis、注記不足は missing、確認矛盾は conflict、処理失敗は read_error 等。入力ハッシュや封印の異常は評価行を捏造せず、操作を停止する。
- 監査は資料・版、候補・使用資格、原文・引用位置、参照ID、読取り、ツール、質問案、時間と例外を記録。記憶書込みは各操作のreceiptに記録。開発例の破損入力による3行のERRORは意図した負対照。
- ワーカーに許可するのは program_seal.json の worker_files のみ。標準ライブラリ以外は一時領域にコピーした12モジュールと input.json に限定し、監査フックで外部ファイル読取り、ソケット、SQLite、サブプロセス等を拒否する。OS全体の隔離を保証するものではない。
- 既存の home_evaluation.py は変更しない。今回の比較には別の採点規則を含む旧 trial や score を呼ばない。これは公開開発例だけの動作試験であり、独立評価や改善の立証は未実施。
