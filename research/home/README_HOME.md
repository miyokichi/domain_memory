# Domain Memory 家庭版

## まず試す

Domain Memory 直下で Python 3.10 以上を使用する。初回は新規の合成専用DBにサンプルを登録し、確認がない状態を表示する。

~~~powershell
python domain_memory_home.py
python domain_memory_home.py ask "A01 の底部寸法を調べて"
python domain_memory_home.py source A01
python domain_memory_home.py knowledge
python domain_memory_home.py confirm PBN1 B
python domain_memory_home.py ask "A02 の根拠と合否を教えて" --agent mock
python domain_memory_home.py history
python domain_memory_home.py restore 1
~~~

変更時は表示された内容を確認して端末で指定語を入力する。最初の確認で未使用のID E1 が発行される。A01 は確認前 UNKNOWN、底部確認で201 nm、下限200 nm、OK。A02 は別ロットの199 nm、NG。確認を何度も繰り返す必要はない。

~~~powershell
python domain_memory_home.py revise PBN1 202
python domain_memory_home.py impact
python domain_memory_home.py correct E1 T
python domain_memory_home.py knowledge
python domain_memory_home.py revoke E4
python domain_memory_home.py ask "A01 の判定は？"
~~~

上記は空のDBから順番どおりに実行した場合。訂正は旧確認の撤回と新確認の追加をまとめて行う。この例ではE2が規定改訂、E3が撤回、E4が訂正後の確認。実際のIDは knowledge で確認する。履歴IDは別に採番される。restore は判断当時の復元だけを行い、現在の版は戻さない。

## 合成試験の範囲

- 別の実験には全コマンドの先頭で `python domain_memory_home.py --profile lab2` のように別名を指定する。保存先は results/home_db/ の専用SQLiteのみ。既存業務DBの指定や実資料の登録はできない。
- `register A01 A02` で用意した合成資料を個別登録できる。登録済みの同一資料は保持する。資料名と規定の入力候補は --help で確認する。
- PBN1 は主寸法、系列B、通常処理、ヘッド1。B は底部、T は上部。確認は指定範囲だけに適用する。合否は既存のD方式で再計算する。すべて shadow で業務判断・公開不可。
- `--json` はサブコマンドより前に指定する。根拠の照合キー、版、引用箇所、セルと採否を確認できる。端末利用者以外には変更操作を提供しない。ローカルユーザー間の認証や敵対的なDB改変を防ぐ仕組みは含まない。
