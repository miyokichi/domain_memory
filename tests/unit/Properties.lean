import Domain

open Domain
open Lean

theorem unresolved (i : Inspection) : assess i = .hold "unconfirmed_rule" := rfl

-- Equal hold outcomes alone would not reveal if the old model ignored the new columns.
#guard match readInspection (Json.mkObj [("diameter_nm", 100), ("design_diameter_nm", 180),
                                        ("measured_diameter_nm", 240)]) with
  | .ok i => i.diameterNm == some 100 && i.designDiameterNm == some 180 &&
             i.measuredDiameterNm == some 240
  | .error _ => false

#guard match readInspection (Json.mkObj [("diameter_nm", 240)]) with
  | .ok i => i.designDiameterNm.isNone && i.measuredDiameterNm.isNone
  | .error _ => false
