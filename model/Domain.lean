import Lean.Data.Json

namespace Domain

open Lean

-- A 版1「検査記録」表。Via は表記のまま保持し、径の単位は nm とする。
-- 判定列は観測された出力であり、入力には含めない。
structure Inspection where
  via : Option String
  diameterNm : Option JsonNumber

inductive Assessment where
  | ok
  | ng
  | hold (reason : String)
  deriving DecidableEq

-- A の2行だけでは、径による判定と Via 別の判定を識別できない。
def assess (_ : Inspection) : Assessment :=
  .hold "unconfirmed_rule"

def readInspection (input : Json) : Except String Inspection := do
  let _ ← input.getObj?
  let via ← match input.getObjValD "via" with
    | .null => pure none
    | value => some <$> value.getStr?
  let diameterNm ← match input.getObjValD "diameter_nm" with
    | .null => pure none
    | value => some <$> value.getNum?
  return { via, diameterNm }

def Assessment.toJson : Assessment → Json
  | .ok => Json.mkObj [("status", "OK")]
  | .ng => Json.mkObj [("status", "NG")]
  | .hold reason => Json.mkObj [("status", "hold"), ("reason", reason)]

def run (input : Json) : Except String Json := do
  return (assess (← readInspection input)).toJson

end Domain
