import Lean.Elab.BuiltinCommand
import Lean.Util.CollectAxioms
import Properties

open Lean

-- Check compiled declarations, including unused axioms and indirect dependencies.
run_cmd do
  let env ← getEnv
  let allowed := [`propext, `Classical.choice, `Quot.sound]
  let mut count := 0
  for mod in [`Domain, `Properties] do
    let some idx := env.getModuleIdx? mod | throwError "missing module {mod}"
    for name in env.header.moduleData[idx]!.constNames do
      let some decl := env.find? name | throwError "missing declaration {name}"
      -- Compiled specializations have no source declaration and can use lcProof.
      if decl.isUnsafe && (← findDeclarationRanges? name).isNone then continue
      if decl.isAxiom then throwError "axiom introduced in {mod}: {name}"
      if decl.isUnsafe then throwError "unsafe source declaration: {name}"
      if mod == `Properties && decl.isTheorem then count := count + 1
      for ax in ← collectAxioms name do
        unless allowed.contains ax do throwError "{name} depends on {ax}"
  if count == 0 then throwError "no properties checked"
