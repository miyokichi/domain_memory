# Phase 4D run01 読取り専用の再照合

プロジェクト直下のPowerShellで実行する。先頭の変数は仲介保管の gate_phase4d.json のSHA-256に置き換える。照合先のゲート自身から期待値を生成しない。

~~~powershell
$gatePin = '<最終報告のゲートSHA-256>'
@'
from pathlib import Path
from hashlib import sha256
import json
import sys
root = Path.cwd().resolve()
run = root / "results/v04d/run01"
def verify(base, name, expected):
    p = base / name
    if p.resolve() != p or not p.is_relative_to(base) or not p.is_file():
        raise SystemExit("invalid path")
    data = p.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise SystemExit("digest mismatch")
    return data

gate = json.loads(verify(run, "gate_phase4d.json", sys.argv[1]))
for name, pin in gate["files"].items():
    verify(run, name, pin)
audit = json.loads(verify(run, "audit_phase4d.json", gate["files"]["audit_phase4d.json"]))
for name, pin in audit["verified_sha256"].items():
    verify(root, name, pin)
print("verified", len(gate["files"]), len(audit["verified_sha256"]), gate["acceptance"])
'@ | .\.venv\Scripts\python.exe -I -S -B -X utf8 - $gatePin
~~~

正常時は verified 6 766 partial を表示する。最初の6はゲートに含めた新規報告、766は直接照合した既存ファイルの件数。partial は受入証拠の範囲を示す。照合成功によって受入区分を変更しない。随時、変更があれば停止し、旧記録を上書きしない。

この手順は保存バイトの検査だけを行う。T1・S1配布正本、正規化本文、正解、S2、正式入力ブックと対応台帳を開かない。予測、採点、テスト、イベント適用を再実行しない。過去の保護対象全件の現物検査やOS全体の監査は含まない。
