import Domain

open Domain Lean

-- Inspect typed inputs separately from the JSON boundary.
theorem confirmed_limits :
    Rule.section2.minimumNm = 207 ∧ Rule.section3.minimumNm = 215 := by decide

theorem at_or_above (r : Rule) (n : Nat) (h : n ≥ r.minimumNm) :
    judge r n = .ok r n := by
  have pos : r.minimumNm > 0 := by cases r <;> decide
  have nz : n ≠ 0 := by omega
  simp [judge, nz, h]

theorem below (r : Rule) (n : Nat) (hp : n > 0) (h : n < r.minimumNm) :
    judge r n = .ng r n := by
  simp [judge, Nat.ne_of_gt hp, Nat.not_le_of_lt h]

theorem zero_held (r : Rule) : judge r 0 = .hold "nonpositive_measurement" := rfl

theorem fields_irrelevant (i : Inspection) (id : Option String) (d u : Option JsonNumber) :
    assess { i with via := id, designDiameterNm := d, diameterNm := u } = assess i := rfl

theorem category_a (i : Inspection) (n : Nat) :
    assess { i with category := some "V-A", measured := .nm n } = judge .section2 n := rfl

theorem category_b (i : Inspection) (n : Nat) :
    assess { i with category := some "V-B", measured := .nm n } = judge .section3 n := rfl

theorem no_measurement (i : Inspection) (reason : String) :
    assess { i with category := some "V-A", measured := .unavailable reason } = .hold reason ∧
    assess { i with category := some "V-B", measured := .unavailable reason } = .hold reason :=
  ⟨rfl, rfl⟩

theorem no_category (i : Inspection) :
    assess { i with category := none } = .hold "missing_category" := rfl

theorem outside (i : Inspection) (c : String) (ne : c ≠ "") (na : c ≠ "V-A") (nb : c ≠ "V-B") :
    assess { i with category := some c } = .hold "out_of_scope" := by
  simp [assess]
  split <;> simp_all

-- Contrast the two scopes for every measurement between the lower limits.
theorem split_interval (n : Nat) (lo : 207 ≤ n) (hi : n < 215) :
    judge .section2 n = .ok .section2 n ∧ judge .section3 n = .ng .section3 n :=
  ⟨at_or_above _ _ lo, below _ _ (by omega) hi⟩

theorem prior_assessment (i : Inspection) (d : Nat) (h : d < 20270101) :
    assessOn i d = assess i := by simp [assessOn, h]

theorem a_not_revised (i : Inspection) (d : Nat) :
    assessOn { i with category := some "V-A" } d =
    assess { i with category := some "V-A" } := by simp [assessOn]

theorem supplement_boundary (i : Inspection) (n : Nat) (lo : 215 ≤ n) (hi : n < 218) :
    assessOn { i with category := some "V-B", measured := .nm n } 20261231 = .ok .section3 n ∧
    assessOn { i with category := some "V-B", measured := .nm n } 20270101 = .ng .supplement n :=
  ⟨at_or_above _ _ lo, below _ _ (by omega) hi⟩

#guard inspectionDay "2027-02-29" == none
#guard inspectionDay "2026-12-31" == some 20261231

theorem withdrawn (i : Inspection) (d : Nat) (lo : 20270201 ≤ d) (hi : d < 20270215) :
    assessOn { i with category := some "V-B" } d = .hold "rule_withdrawn" := by
  have prior : ¬ d < 20270101 := by omega
  simp [assessOn, prior, lo, hi]

theorem reconfirmed (i : Inspection) (d n : Nat) (lo : 20270215 ≤ d) :
    assessOn { i with category := some "V-B", measured := .nm n } d = judge .supplement n := by
  have prior : ¬ d < 20270101 := by omega
  simp [assessOn, prior, Nat.not_lt_of_ge lo]

theorem dated_fields_irrelevant (i : Inspection) (id : Option String) (x y : Option JsonNumber) (d : Nat) :
    assessOn { i with via := id, designDiameterNm := x, diameterNm := y } d = assessOn i d := rfl

-- A single diameter in the source is not automatically a measurement.
#guard match readInspection (Json.mkObj [("diameter_nm", 100), ("design_diameter_nm", 180),
                                        ("measured_diameter_nm", 240)]) with
  | .ok i => i.diameterNm == some 100 && i.designDiameterNm == some 180 &&
             decide (i.measured = .nm 240)
  | .error _ => false

#guard match readInspection (Json.mkObj [("diameter_nm", 240)]) with
  | .ok i => i.designDiameterNm.isNone && decide (i.measured = .unavailable "missing_measurement")
  | .error _ => false
