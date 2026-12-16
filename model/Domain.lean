import Lean.Data.Json

namespace Domain

open Lean

-- Q1 版1 回答3。判定に使える実測値を特定できない場合も、その理由を残す。
inductive Measurement where
  | nm (value : Nat)
  | unavailable (reason : String)
  deriving DecidableEq

structure Inspection where
  via : Option String
  -- A 版1 の「径」は意味が未確認。B 版1 の設計径とも実測径とも区別する。
  diameterNm : Option JsonNumber
  designDiameterNm : Option JsonNumber
  category : Option String
  measured : Measurement

inductive Assessment where
  | ok (measuredNm : Nat)
  | ng (measuredNm : Nat)
  | hold (reason : String)
  deriving DecidableEq

-- Q1 版1 回答2・3。合成検査票での加工後の実測径だけを比較する。
def judge (measuredNm : Nat) : Assessment :=
  if measuredNm = 0 then .hold "nonpositive_measurement"
  else if measuredNm ≥ 207 then .ok measuredNm
  else .ng measuredNm

-- Q1 版1 回答1・4。識別名から区分を補わない。
def assess (i : Inspection) : Assessment :=
  match i.category with
  | none | some "" => .hold "missing_category"
  | some "V-A" | some "V-B" =>
    match i.measured with
    | .nm n => judge n
    | .unavailable reason => .hold reason
  | _ => .hold "out_of_scope"

private def readValue : Json → Measurement
  | .null => .unavailable "missing_measurement"
  | .arr xs =>
    if xs.isEmpty then .unavailable "missing_measurement"
    else if xs.size > 1 then .unavailable "multiple_measurements"
    else .unavailable "unsupported_measurement"
  | .num n =>
    if n.exponent ≠ 0 then .unavailable "noninteger_measurement"
    else if n.mantissa ≤ 0 then .unavailable "nonpositive_measurement"
    else .nm n.mantissa.toNat
  | _ => .unavailable "unsupported_measurement"

-- 旧形式の _nm は単位を明示する。単位を別記する形式でも換算や値の補完はしない。
private def readMeasurement (input : Json) : Measurement :=
  let nm := input.getObjValD "measured_diameter_nm"
  let other := input.getObjValD "measured_diameter"
  let unit := input.getObjVal? "unit"
  match nm, other with
  | .null, .null => .unavailable "missing_measurement"
  | .null, value =>
    match unit with
    | .ok (.str "nm") => readValue value
    | .ok (.str _) => .unavailable "unsupported_unit"
    | _ => .unavailable "unknown_unit"
  | value, .null =>
    match unit with
    | .error _ | .ok (.str "nm") => readValue value
    | _ => .unavailable "conflicting_unit"
  | _, _ => .unavailable "conflicting_measurements"

def readInspection (input : Json) : Except String Inspection := do
  let obj ← input.getObj?
  -- 未対応の欄に別の測定値がある可能性を除外できない。判定列は読み取らない。
  let known := ["via", "category", "diameter_nm", "design_diameter_nm",
    "measured_diameter_nm", "measured_diameter", "unit", "status"]
  return {
    via := (input.getObjValD "via").getStr?.toOption
    diameterNm := (input.getObjValD "diameter_nm").getNum?.toOption
    designDiameterNm := (input.getObjValD "design_diameter_nm").getNum?.toOption
    category := (input.getObjValD "category").getStr?.toOption
    measured := if obj.all (fun key _ => known.contains key)
      then readMeasurement input else .unavailable "unsupported_field"
  }

private def decisionJson (status : String) (nm : Nat) : Json :=
  Json.mkObj [("status", status), ("rule", "LAB-7 第1版 §2"), ("measured_diameter_nm", toJson nm)]

def Assessment.toJson : Assessment → Json
  | .ok n => decisionJson "OK" n
  | .ng n => decisionJson "NG" n
  | .hold reason => Json.mkObj [("status", "hold"), ("reason", reason)]

def run (input : Json) : Except String Json := do
  return (assess (← readInspection input)).toJson

end Domain
