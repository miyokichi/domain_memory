import Lean.Data.Json

namespace Domain

open Lean

-- Stage 0. The input/output boundary exists, but no business model has been formed.
def run (_ : Json) : Except String Json :=
  .error "no model"

end Domain
