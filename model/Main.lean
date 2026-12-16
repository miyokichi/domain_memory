import Domain

open Lean

/-- One JSON value per input line. Execution errors never become business decisions. -/
def main : IO UInt32 := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    match Json.parse line >>= Domain.run with
    | .ok answer => IO.println answer.compress
    | .error message =>
      IO.eprintln message
      return 1
  return 0
