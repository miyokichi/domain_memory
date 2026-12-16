import Domain

open Domain Lean

-- Inspect typed inputs separately from the JSON boundary.
theorem at_or_above (n : Nat) (h : n ≥ 207) : judge n = .ok n := by
  have nz : n ≠ 0 := by omega
  simp [judge, nz, h]

theorem below (n : Nat) (hp : n > 0) (h : n < 207) : judge n = .ng n := by
  simp [judge, Nat.ne_of_gt hp, Nat.not_le_of_lt h]

theorem zero_held : judge 0 = .hold "nonpositive_measurement" := rfl

theorem fields_irrelevant (i : Inspection) (id : Option String) (d u : Option JsonNumber) :
    assess { i with via := id, designDiameterNm := d, diameterNm := u } = assess i := rfl

theorem category_a (i : Inspection) (n : Nat) :
    assess { i with category := some "V-A", measured := .nm n } = judge n := rfl

theorem category_b (i : Inspection) (n : Nat) :
    assess { i with category := some "V-B", measured := .nm n } = judge n := rfl

theorem no_measurement (i : Inspection) (reason : String) :
    assess { i with category := some "V-A", measured := .unavailable reason } = .hold reason := rfl

theorem no_category (i : Inspection) :
    assess { i with category := none } = .hold "missing_category" := rfl

-- A single diameter in the source is not automatically a measurement.
#guard match readInspection (Json.mkObj [("diameter_nm", 100), ("design_diameter_nm", 180),
                                        ("measured_diameter_nm", 240)]) with
  | .ok i => i.diameterNm == some 100 && i.designDiameterNm == some 180 &&
             decide (i.measured = .nm 240)
  | .error _ => false

#guard match readInspection (Json.mkObj [("diameter_nm", 240)]) with
  | .ok i => i.designDiameterNm.isNone && decide (i.measured = .unavailable "missing_measurement")
  | .error _ => false
