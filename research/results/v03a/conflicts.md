# Phase 3A　確認済みの使用可否の比較

知識版 v4 で独立した合成12組を再診断した。同じ組の中で比較し、同一観測の確認が矛盾した場合は他の対から隔離した。

## 診断のみ

| 分類 | 件数 |
|---|---:|
| candidate_for_refinement | 0 |
| existing_distinction | 1 |
| different_scope | 3 |
| insufficient_evidence | 10 |
| evidence_conflict | 0 |
| no_contrast | 0 |

期待 4 対、検出 0 対、誤検出 0 対、見逃し 4 対。適合率 評価不能、再現率 0.0%。

追加確認は 10 件（情報不足と根拠の矛盾）。正解と分類の内訳が異なる組は 6 組。

## 確認記録を追加

| 分類 | 件数 |
|---|---:|
| candidate_for_refinement | 4 |
| existing_distinction | 1 |
| different_scope | 3 |
| insufficient_evidence | 2 |
| evidence_conflict | 2 |
| no_contrast | 1 |

期待 4 対、検出 4 対、誤検出 0 対、見逃し 0 対。適合率 100.0%、再現率 100.0%。

追加確認は 4 件（情報不足と根拠の矛盾）。正解と分類の内訳が異なる組は 0 組。

両条件で同じ正解対を使用。診断だけでは可否が未確認のため、候補を出さず保留する。分類は比較した対と隔離した観測をそれぞれ1件と数える。

## 確認後の内訳

| 組 | 観測 | 分類 | 理由 | 根拠ID | 次の行動 |
|---|---|---|---|---|---|
| S01 | S01-1, S01-2 | candidate_for_refinement | same_representation_opposite_eligibility | e-S01-1, e-S01-2 | inspect_source_context |
| S02 | S02-1, S02-2 | insufficient_evidence | unconfirmed_eligibility | e-S02-1 | verify_eligibility |
| S03 | S03-1, S03-2 | no_contrast | both_allowed | e-S03-1, e-S03-2 | inspect_aggregation |
| S04 | S04-1, S04-2 | candidate_for_refinement | same_representation_opposite_eligibility | e-S04-1, e-S04-2 | inspect_source_context |
| S05 | S05-1, S05-2 | existing_distinction | different_role_or_header | e-S05-1, e-S05-2 | review_existing_mapping |
| S06 | S06-1 | evidence_conflict | contradictory_confirmations | e-S06-1, e-S06-1-second | reconcile_evidence |
| S07a | S07a-1, S07a-2 | different_scope | different_rule_ref | e-S07a-1, e-S07a-2 | compare_within_scope |
| S07b | S07b-1, S07b-2 | different_scope | different_stage | e-S07b-1 | compare_within_scope |
| S07c | S07c-1, S07c-2 | different_scope | different_purpose | e-S07c-1, e-S07c-2 | compare_within_scope |
| S08 | S08-1, S08-2 | insufficient_evidence | incomplete_observation | e-S08-1, e-S08-2 | repair_input_or_mapping |
| S09 | S09-1, S09-2 | candidate_for_refinement | same_representation_opposite_eligibility | e-S09-1, e-S09-2 | inspect_source_context |
| S10 | S10-1 | evidence_conflict | contradictory_confirmations | e-S10-1, e-S10-1-second | reconcile_evidence |
| S10 | S10-2, S10-3 | candidate_for_refinement | same_representation_opposite_eligibility | e-S10-2, e-S10-3 | inspect_source_context |

## 既知の難問の再診断

採点欄は入力から除外した。独立した可否の確認記録は0件。

| 案件 | 元の判定 | 診断 | 追加確認する対 | 測定位置・統計量の手掛かり |
|---|---|---|---:|---|
| P01 | UNKNOWN | ambiguous_input | 1 | 入力から復元不能 |
| P02 | UNKNOWN | ambiguous_input | 1 | 入力から復元不能 |
| P03 | UNKNOWN | ambiguous_input | 3 | 入力から復元不能 |

## Phase 3Bへの引き継ぎ

各候補について、先に原資料の注記と規定を照合する。解決しない場合の質問案を以下に示す。

- S01　この規定でsheet-S01.xlsx r7 評価!G8を使い、sheet-S01.xlsx r7 評価!H8を除外する条件はどこに記載されていますか？
- S04　この規定でsheet-S04.xlsx r7 評価!H8を使い、sheet-S04.xlsx r7 評価!G8を除外する条件はどこに記載されていますか？
- S09　この規定でanother.xlsx r7 評価!G8を使い、sheet-S09.xlsx r7 評価!G8を除外する条件はどこに記載されていますか？
- S10　この規定でsheet-S10.xlsx r7 評価!I8を使い、sheet-S10.xlsx r7 評価!H8を除外する条件はどこに記載されていますか？

原資料の参照、入力時点の役割、引用、比較対象は[分析JSON](conflicts.json)に収録した。合成事例の検出率は実案件での精度を示すものではない。
