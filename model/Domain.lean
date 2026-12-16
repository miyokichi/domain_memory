import Lean.Data.Json

namespace Domain

open Lean

-- A 版1・B 版1「検査記録」表。判定列は観測された出力であり、入力には含めない。
structure Inspection where
  via : Option String
  -- A の「径」は設計値・実測値のどちらか未確認。旧入力もこの欄にだけ保持する。
  diameterNm : Option JsonNumber
  -- B の「設計径」「実測径」は同じ Via でも異なる値を取る。
  designDiameterNm : Option JsonNumber := none
  measuredDiameterNm : Option JsonNumber := none

inductive Assessment where
  | ok
  | ng
  | hold (reason : String)
  deriving DecidableEq

-- B の2行には実測径の下限、設計径との差の上限など複数の説明がある。
def assess (_ : Inspection) : Assessment :=
  .hold "unconfirmed_rule"

private def readDiameter (input : Json) (key : String) : Except String (Option JsonNumber) :=
  match input.getObjValD key with
  | .null => .ok none
  | value => some <$> value.getNum?

def readInspection (input : Json) : Except String Inspection := do
  let _ ← input.getObj?
  let via ← match input.getObjValD "via" with
    | .null => pure none
    | value => some <$> value.getStr?
  return {
    via
    diameterNm := ← readDiameter input "diameter_nm"
    designDiameterNm := ← readDiameter input "design_diameter_nm"
    measuredDiameterNm := ← readDiameter input "measured_diameter_nm"
  }

def Assessment.toJson : Assessment → Json
  | .ok => Json.mkObj [("status", "OK")]
  | .ng => Json.mkObj [("status", "NG")]
  | .hold reason => Json.mkObj [("status", "hold"), ("reason", reason)]

def run (input : Json) : Except String Json := do
  return (assess (← readInspection input)).toJson

end Domain
