set_option linter.unusedVariables false
set_option maxHeartbeats 1000000

namespace EnglishScript

structure Stopped where
  message : String

abbrev Run := ExceptT Stopped IO

syntax "prove_check " num : tactic
macro_rules
  | `(tactic| prove_check $_) => `(tactic| first | assumption | decide | grind (splits := 5) (ematch := 4))

def scaled (value : Rat) (places : Nat) : Int :=
  let moved := value * ((10 ^ places : Nat) : Rat)
  let whole : Int := ((moved.num.natAbs * 2 + moved.den) / (2 * moved.den) : Nat)
  if moved.num < 0 then -whole else whole

def grouped (value : Nat) : String :=
  let digits := (toString value).toList.reverse
  let rec go : List Char → Nat → List Char
    | [], _ => []
    | digit :: rest, at_ => (if at_ != 0 && at_ % 3 == 0 then [',', digit] else [digit]) ++ go rest (at_ + 1)
  String.ofList (go digits 0).reverse

def padded (value places : Nat) : String :=
  let digits := toString value
  String.ofList (List.replicate (places - digits.length) '0') ++ digits

def withoutZeros (digits : String) : String :=
  String.ofList (digits.toList.reverse.dropWhile (· == '0')).reverse

def showNumber (value : Rat) : String :=
  let parts := scaled value 4
  let sign := if parts < 0 then "-" else ""
  let decimals := withoutZeros (padded (parts.natAbs % 10000) 4)
  sign ++ grouped (parts.natAbs / 10000) ++ (if decimals.isEmpty then "" else "." ++ decimals)

def showMoney (value : Rat) : String :=
  let cents := scaled value 2
  let sign := if cents < 0 then "-" else ""
  let rest := cents.natAbs % 100
  sign ++ "$" ++ grouped (cents.natAbs / 100) ++ (if rest == 0 then "" else "." ++ padded rest 2)

def showPercent (value : Rat) : String :=
  showNumber (value * 100) ++ "%"

def look {α : Type} {size : Nat} (table : Vector α size) (place : Fin size) : α :=
  table[place.val]'place.isLt

def store {α : Type} {size : Nat} (table : Vector α size) (place : Fin size) (thing : α) : Vector α size :=
  table.set place.val thing place.isLt

@[grind =] theorem look_store {α : Type} {size : Nat} (table : Vector α size) (place other : Fin size) (thing : α) :
    look (store table place thing) other = if place = other then thing else look table other := by
  simp [look, store, Vector.getElem_set, Fin.ext_iff]

def absolute (value : Rat) : Rat := if value < 0 then -value else value

def smaller (left right : Rat) : Rat := if left ≤ right then left else right

def larger (left right : Rat) : Rat := if right ≤ left then left else right

attribute [grind =] absolute smaller larger

def stopped (file : String) (line : Nat) (sentence message hint : String) : String :=
  s!"\nWhile running ({file}, line {line}):\n\n    {sentence}\n\n  {message}" ++
    (if hint.isEmpty then "" else s!"\n  {hint}")

def stop {α : Type} (message : String) : Run α := throw ⟨message⟩

def must_hold (needed : Prop) [Decidable needed] (message : Unit → String) : Run (PLift needed) :=
  if held : needed then return ⟨held⟩ else throw ⟨message ()⟩

def whole_times (count : Rat) (message : Unit → String) : Run Nat :=
  if count.den = 1 ∧ 0 ≤ count.num then return count.num.toNat else throw ⟨message ()⟩

def repeat_rounds {σ : Type} (times : Nat) (round : σ → Run σ) (state : σ) : Run σ :=
  match times with
  | 0 => return state
  | left + 1 => do repeat_rounds left round (← round state)

def each_round {ι σ : Type} (items : List ι) (round : ι → σ → Run σ) (state : σ) : Run σ :=
  match items with
  | [] => return state
  | item :: rest => do each_round rest round (← round item state)

partial def while_rounds {σ : Type} (going : σ → Bool) (round : (state : σ) → going state = true → Run σ)
    (state : σ) : Run σ := do
  if held : going state = true then while_rounds going round (← round state held) else return state

def start (program : Run Unit) : IO UInt32 := do
  match ← program.run with
  | .ok _ => return 0
  | .error problem =>
    IO.eprintln problem.message
    return 1

end EnglishScript
