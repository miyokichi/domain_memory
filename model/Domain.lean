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

-- Q2 版1 回答2・3。第1版の全期間について、Q1 の適用区分を訂正する。
inductive Rule where
  | section2
  | section3
  | supplement
  deriving DecidableEq

def Rule.minimumNm : Rule → Nat
  | .section2 => 207
  | .section3 => 215
  | .supplement => 218

def Rule.reference : Rule → String
  | .section2 => "LAB-7 第1版 §2"
  | .section3 => "LAB-7 第1版 §3"
  | .supplement => "LAB-7 第1版 追補1 §3"

inductive Assessment where
  | ok (rule : Rule) (measuredNm : Nat)
  | ng (rule : Rule) (measuredNm : Nat)
  | hold (reason : String)
  deriving DecidableEq

def judge (rule : Rule) (measuredNm : Nat) : Assessment :=
  if measuredNm = 0 then .hold "nonpositive_measurement"
  else if measuredNm ≥ rule.minimumNm then .ok rule measuredNm
  else .ng rule measuredNm

-- Q2 版1 回答2。対象区分ごとに条項を選び、Q1 回答3の測定条件は共通とする。
def assess (i : Inspection) : Assessment :=
  let applyRule (rule : Rule) :=
    match i.measured with
    | .nm n => judge rule n
    | .unavailable reason => .hold reason
  match i.category with
  | none | some "" => .hold "missing_category"
  | some "V-A" => applyRule .section2
  | some "V-B" => applyRule .section3
  | _ => .hold "out_of_scope"

-- Q3 版1。合成試験の2年はいずれも平年。期間外の年は受け付けない。
def inspectionDay (text : String) : Option Nat := do
  let [y, m, d] := text.splitOn "-" | none
  guard (y.length == 4 && m.length == 2 && d.length == 2)
  let year ← y.toNat?
  let month ← m.toNat?
  let day ← d.toNat?
  guard (year == 2026 || year == 2027)
  let lengths := #[0,31,28,31,30,31,30,31,31,30,31,30,31]
  let limit ← lengths[month]?
  guard (day > 0 && day ≤ limit)
  return year * 10000 + month * 100 + day

def assessOn (i : Inspection) (day : Nat) : Assessment :=
  if day < 20270101 then assess i
  else match i.category with
    | some "V-B" =>
      -- Q4 版1。根拠撤回中は旧条項に戻さず、再確認の遡及適用もしない。
      if 20270201 ≤ day ∧ day < 20270215 then .hold "rule_withdrawn"
      else match i.measured with
        | .nm n => judge .supplement n
        | .unavailable reason => .hold reason
    | _ => assess i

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
    "measured_diameter_nm", "measured_diameter", "unit", "status", "inspection_date"]
  return {
    via := (input.getObjValD "via").getStr?.toOption
    diameterNm := (input.getObjValD "diameter_nm").getNum?.toOption
    designDiameterNm := (input.getObjValD "design_diameter_nm").getNum?.toOption
    category := (input.getObjValD "category").getStr?.toOption
    measured := if obj.all (fun key _ => known.contains key)
      then readMeasurement input else .unavailable "unsupported_field"
  }

private def decisionJson (status : String) (rule : Rule) (nm : Nat) : Json :=
  Json.mkObj [("status", status), ("rule", rule.reference), ("measured_diameter_nm", toJson nm)]

def Assessment.toJson : Assessment → Json
  | .ok rule n => decisionJson "OK" rule n
  | .ng rule n => decisionJson "NG" rule n
  | .hold reason => Json.mkObj [("status", "hold"), ("reason", reason)]

def run (input : Json) : Except String Json := do
  let i ← readInspection input
  let decision := match input.getObjVal? "inspection_date" with
    | .error _ => assess i
    | .ok date => match date.getStr?.toOption.bind inspectionDay with
      | some day => assessOn i day
      | none => .hold "unconfirmed_inspection_date"
  return decision.toJson

end Domain
