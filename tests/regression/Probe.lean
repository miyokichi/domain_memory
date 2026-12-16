import Domain

-- Synthetic, normalized inputs only. Keep a parser failure as a separate outcome
-- so that older models can be compared on the rest of the same batch.
def main : IO Unit := do
  let input ← IO.getStdin
  repeat
    let line ← input.getLine
    if line.isEmpty then break
    match Lean.Json.parse line >>= Domain.run with
    | .ok answer => IO.println answer.compress
    | .error message => IO.println (Lean.Json.mkObj [("error", .str message)]).compress
