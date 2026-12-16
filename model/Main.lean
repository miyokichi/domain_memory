import Domain

open Lean
open Std.Internal.Parsec Std.Internal.Parsec.String

-- Json.parse stores only the last occurrence of a key. Check the flat request
-- before building its map, using the standard parser for strings and values.
private def request : Parser Json := do
  ws
  skipChar '{'
  ws
  let mut fields : List (String × Json) := []
  if (← peek!) != '}' then
    repeat
      skipChar '"'
      let key ← Json.Parser.str
      if fields.any (fun field => field.1 == key) then fail "duplicate input field"
      ws
      skipChar ':'
      ws
      fields := (key, ← Json.Parser.anyCore) :: fields
      if (← peek!) == '}' then break
      skipChar ','
      ws
  skipChar '}'
  ws
  eof
  return Json.mkObj fields

/-- One JSON object per input line. Execution errors never become business decisions. -/
def main : IO UInt32 := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    match request.run line >>= Domain.run with
    | .ok answer => IO.println answer.compress
    | .error message =>
      IO.eprintln message
      return 1
  return 0
