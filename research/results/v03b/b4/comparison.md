# B4　使用資格の仮説と調査案

## 証拠の区分

3A由来の対には意味確認と適用範囲の裏付けが揃わず、条件推定を開始しなかった。

- S01（S01-1, S01-2）　同版での注記位置、凡例と観測の対応、対応を示す根拠を確認する
- S04（S04-1, S04-2）　各観測に対応する行名・注記とその参照元を取得する
- S09（S09-1, S09-2）　各観測に対応する行名・注記とその参照元を取得する
- S10（S10-2, S10-3）　各観測に対応する行名・注記とその参照元を取得する

B3固定応答は全軸既知が 2 観測（u01, u16）。比較対象は 0 観測。意味の独立確認、適用範囲、集計母集団・範囲、使用可否の独立記録がない。

| 観測 | 保留理由 |
|---|---|
| u01 | axis_context_unverified, meaning_unverified, missing_aggregation_population, missing_aggregation_window, missing_scope |
| u05 | axis_context_unverified, meaning_unverified, missing_aggregation_population, missing_aggregation_window, missing_scope, unknown |
| u08 | axis_context_unverified, meaning_unverified, missing_aggregation_population, missing_aggregation_window, missing_scope, novel |
| u11 | axis_context_unverified, meaning_unverified, missing_aggregation_population, missing_aggregation_window, missing_scope, unknown |
| u13 | axis_context_unverified, meaning_unverified, missing_aggregation_population, missing_aggregation_window, missing_scope, unknown |
| u15 | axis_context_unverified, meaning_unverified, missing_aggregation_population, missing_aggregation_window, missing_scope, unknown |
| u16 | axis_context_unverified, meaning_unverified, missing_aggregation_population, missing_aggregation_window, missing_scope |
| u17 | axis_context_unverified, meaning_unverified, missing_aggregation_population, missing_aggregation_window, missing_scope, unknown |

別の合成結合試験ではB3を通した 3 観測に対し、可否確認 2 件、残存 4 候補。次の確認先は verify-other。

## 独立合成実験

この実験では配布資料の属性、集計条件、確認票を信頼済みの合成入力として扱う。ビットは以下の状態順で、1は使用可、0は使用禁止。

1. 底部 / 最小値
2. 上部 / 平均値
3. 底部 / 平均値
4. 上部 / 最小値

| 試験 | 残数の推移 | 残存表 | 状態 | 第一候補 | 全識別費用 |
|---|---|---|---|---|---:|
| T01 | 4 | 1000, 1001, 1010, 1011 | inspect_disagreement | c | 5 |
| T02 | 4 → 2 | 1010, 1011 | inspect_disagreement | d | 3 |
| T03 | 4 → 2 | 1000, 1001 | inspect_disagreement | d | 3 |
| T04 | 4 → 2 → 1 | 1010 | candidate_only | — | 0 |
| T05 | 4 → 2 → 1 | 1001 | candidate_only | — | 0 |
| T06 | 4 → 2 → 1 | 1000 | candidate_only | — | 0 |
| T07 | 4 → 2 → 1 | 1011 | candidate_only | — | 0 |
| T08 | 4 → 2 → 2 | 1010, 1011 | inspect_disagreement | d | 3 |
| T09 | 4 → 4 → 4 | 1000, 1001, 1010, 1011 | inspect_disagreement | c | 5 |
| T10 | 4 | 1000, 1001, 1010, 1011 | inspect_disagreement | cd | 4 |
| T11 | 4 | 1000, 1001, 1010, 1011 | inspect_disagreement | d | 4 |
| T12 | 4 | 1000, 1001, 1010, 1011 | seek_new_source | — | — |
| T13 | 4 → 0 | — | evidence_conflict | — | — |
| T14 | 4 → 0 | — | missing_dimension_or_conflict | — | — |
| T15 | 4 → 4 → 4 | 1000, 1001, 1010, 1011 | inspect_disagreement | c | 5 |
| T16 | 4 → 2 → 1 → 0 | — | missing_dimension_or_conflict | — | — |
| T17 | 4 → 4 → 4 | 1000, 1001, 1010, 1011 | inspect_disagreement | c | 5 |
| T18 | 4 → 2 | 1001, 1011 | inspect_disagreement | c | 3 |

## 初期条件での調査

| 確認先 | 分離対 | 費用 | 分離対 / 費用 | 最大残数 |
|---|---:|---:|---:|---:|
| c | 4/6 | 3 | 4/3 | 2 |
| d | 4/6 | 3 | 4/3 | 2 |
| cd | 6/6 | 5 | 6/5 | 1 |

次の1回の効率を優先すると c。全識別の最小費用は 5（cd、2 判断）。全二値関数、確定的な完全回答、加算可能な固定費用を仮定した。

- 規定R 第1版で当該用途の明文を探す
- 同一適用範囲の独立した確認記録を照合する
- 「底部 / 平均値」に対応する原資料と引用元を探す
- 「上部 / 最小値」に対応する原資料と引用元を探す
- 資料で解決できなければ未回答者を避けて確認する

### 資料で解決できない場合の質問案

- c　規定R 第1版の「規定Rでの実測値の使用資格」について、同じ適用範囲でc（底部 / 平均値）は使用できますか。可・不可・条件付き・不明から選び、条件と根拠箇所を添えてください。
- cd　規定R 第1版の「規定Rでの実測値の使用資格」について、同じ適用範囲でc（底部 / 平均値）、d（上部 / 最小値）はそれぞれ使用できますか。可・不可・条件付き・不明から選び、条件と根拠箇所を添えてください。

## 反例の検討

- T13　同一観測の相反する確認を隔離し、確認者・引用・対象を再照合する。
- T14　反例を含め適用範囲・集計条件・不足属性・誤記を再確認する。
- T16　候補 1010 を撤回。反例を含め適用範囲・集計条件・不足属性・誤記を再確認する。

規定検索・問い合わせは未実施。外部照会0回、質問送信0回。候補の公開・承認は行わない。
確認ID別の棄却理由、未確認の状態と回答別の残数は[分析JSON](investigation.json)を参照。
