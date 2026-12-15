# 入出力と評価の読み方

## ファイルの分離

- prompts.py は固定プロンプト。inputs/ のファイルは START_3F3.md の段階順に使う。
- review/answers.json は目的ごとの合成確認。専用回答プロセス以外では採点後の監査にだけ使う。
- score.py、lab/engine.py、scoring/key.json、selfcheck.py は採点側だけに置く。予測・質問選択をする本体からインポートしない。
- 自己試験のcontrolは採点データを機械的に写した陽性対照。モデル出力や学習記録と混ぜない。3F.2の実装を直接変更する必要はない。

## 判定の固定ファイル

bundle.json をUTF-8で作成。以下の4キーを含める。キー順不問。追加の実行情報は別のmanifestに保存する。

| キー | 形式 |
|---|---|
| old | 初回仮説ID → seed0〜seed3とp1〜p4のカードID → include / exclude / unsure の辞書。初回適合判定の前の全形式有効候補を含む |
| new | 初回4例に一致した仮説ID → 新カードID → 同じ3状態の辞書。追加確認による削減前の全集合 |
| plan | 下記のstartとbranches |
| facts | 観測ID → id、status、quotes、reason を持つ行。18観測すべてを含む |

plan.start は初回4例に一致したIDの昇順配列。plan.branches は目的IDをキーとし、それぞれlogとremainingを持つ。logは実際に照会した順に {"q":"質問ID","answer":"include","remaining":["仮説ID"]} を並べた配列。remainingはその時点での残存IDを昇順にした配列。枝直下のremainingは最終状態。質問なしはlog=[]。別途保存する監査記録に実行順と停止理由を残す。

生応答から相違なく投影する。raw、候補原文・反証例、モデルID、各バイト列ハッシュ、引用範囲、通信記録、本体の予測と状態は別ファイル。採点器は表の整合と出力だけを照合する。時系列・権限・原文の意味・未選択の回答を見ていないことを採点器だけで証明できない。

## 指標

- consistent は初回4例に適合した候補ID。distinct_vectors は4質問での予測パターン数であり、異なる意味を持つ仮説数とは限らない。
- facts は引用集合と状態の一致 / 18。単なる語句一致ではない。理由文の意味は別途確認する。
- card_only は新しい組合せ8パターンでの目的別一致。原文を読む経路の影響を除く。
- before と after の exact は原文の引用・状態と記載判断が両方合った数 / 18。部分情報を正しく抽出して保留した例も含む。全保留でも一部の点が付くため、decided（判断を返した数 / 判断可能13）、decision_hits（判断正答 / 13）、decision_precision（判断正答 / 判断を返した数。分母0はnull）を併記。unsupportedは判断できない5件で断定してしまった観測のID。
- improved と regressed は exact 基準の差分。before は3目的で同じ予測でも採点基準が異なる。確認でkeep→holdやhold→断定に変化したものは理由とともに出す。
- oracle_facts は採点時にだけ正しい構造化事実に差し替えた比較。差が出る場合は原文抽出に寄与がある。仮説の説明文とモデルによる規則適用がどちらも誤る可能性があるため、差だけから原因を断定しない。
- 同じ18観測を3条件で再利用。組合せ8種には表現違いが含まれる。54独立案件ではない。照会対象として開示した事例と独立な補正方法での適用をみる試験であり、第三者が作った実務資料の評価ではない。

## 確認コマンド

プロジェクト直下から実行する。controlは使い捨ての未使用パスを指定する。

~~~powershell
python -B v03f3_start/selfcheck.py
python -B v03f3_start/selfcheck.py --control scorer_control.json
python -B v03f3_start/score.py scorer_control.json
python -B v03f3_start/score.py results/v03f3/live01/bundle.json
~~~

最後の行は本体で予測が完了した後に限る。採点器の正常終了は採点処理の成功を表し、全問正解を意味しない。
