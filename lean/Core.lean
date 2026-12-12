import Lean

namespace EnglishScriptCore

abbrev Name := String
abbrev State := Name → Int

def State.empty : State := fun _ => 0

def State.write (state : State) (name : Name) (value : Int) : State :=
  fun key => if key == name then value else state key

inductive Arithmetic where
  | integer : Int → Arithmetic
  | variable : Name → Arithmetic
  | add : Arithmetic → Arithmetic → Arithmetic
  | subtract : Arithmetic → Arithmetic → Arithmetic
  | multiply : Arithmetic → Arithmetic → Arithmetic
  deriving Repr

inductive Comparison where
  | equal : Arithmetic → Arithmetic → Comparison
  | lessEqual : Arithmetic → Arithmetic → Comparison
  | less : Arithmetic → Arithmetic → Comparison
  | not : Comparison → Comparison
  | and : Comparison → Comparison → Comparison
  | or : Comparison → Comparison → Comparison
  deriving Repr

inductive Command where
  | skip : Command
  | assign : Name → Arithmetic → Command
  | sequence : Command → Command → Command
  | conditional : Comparison → Command → Command → Command
  | promise : Comparison → Command
  deriving Repr

def evaluateArithmetic (expression : Arithmetic) (state : State) : Int :=
  match expression with
  | .integer value => value
  | .variable name => state name
  | .add left right => evaluateArithmetic left state + evaluateArithmetic right state
  | .subtract left right => evaluateArithmetic left state - evaluateArithmetic right state
  | .multiply left right => evaluateArithmetic left state * evaluateArithmetic right state

def evaluateComparison (condition : Comparison) (state : State) : Bool :=
  match condition with
  | .equal left right => evaluateArithmetic left state == evaluateArithmetic right state
  | .lessEqual left right => decide (evaluateArithmetic left state ≤ evaluateArithmetic right state)
  | .less left right => decide (evaluateArithmetic left state < evaluateArithmetic right state)
  | .not inner => !(evaluateComparison inner state)
  | .and left right => evaluateComparison left state && evaluateComparison right state
  | .or left right => evaluateComparison left state || evaluateComparison right state

structure Obligation where
  condition : Comparison
  stateAt : State

def Obligation.satisfied (obligation : Obligation) : Bool :=
  evaluateComparison obligation.condition obligation.stateAt

structure Execution where
  state : State
  obligations : List Obligation

def finalState (command : Command) (initial : State) : State :=
  match command with
  | .skip => initial
  | .assign name expression => initial.write name (evaluateArithmetic expression initial)
  | .sequence first second => finalState second (finalState first initial)
  | .conditional condition yesBranch noBranch =>
      if evaluateComparison condition initial then finalState yesBranch initial else finalState noBranch initial
  | .promise _ => initial

def promiseTrace (command : Command) (initial : State) : List Obligation :=
  match command with
  | .skip => []
  | .assign _ _ => []
  | .sequence first second =>
      promiseTrace first initial ++ promiseTrace second (finalState first initial)
  | .conditional condition yesBranch noBranch =>
      if evaluateComparison condition initial then promiseTrace yesBranch initial else promiseTrace noBranch initial
  | .promise condition => [{ condition := condition, stateAt := initial }]

def execute (command : Command) (initial : State) : Execution :=
  ⟨finalState command initial, promiseTrace command initial⟩

def verify (command : Command) (initial : State) : Bool :=
  match command with
  | .skip => true
  | .assign _ _ => true
  | .sequence first second =>
      verify first initial && verify second (finalState first initial)
  | .conditional condition yesBranch noBranch =>
      if evaluateComparison condition initial then verify yesBranch initial else verify noBranch initial
  | .promise condition => evaluateComparison condition initial

theorem verifier_sound (command : Command) (initial : State)
    (verified : verify command initial = true) :
    (execute command initial).obligations.all Obligation.satisfied = true := by
  induction command generalizing initial with
  | skip =>
      simp [execute, promiseTrace]
  | assign name expression =>
      simp [execute, promiseTrace]
  | sequence first second inductionFirst inductionSecond =>
      simp only [verify, Bool.and_eq_true] at verified
      have firstSound := inductionFirst initial verified.1
      have secondSound := inductionSecond (finalState first initial) verified.2
      simpa [execute, promiseTrace, List.all_append] using And.intro firstSound secondSound
  | conditional condition yesBranch noBranch inductionYes inductionNo =>
      cases selected : evaluateComparison condition initial with
      | false =>
          have branchVerified : verify noBranch initial = true := by
            simpa [verify, selected] using verified
          have branchSound := inductionNo initial branchVerified
          simpa [execute, promiseTrace, selected] using branchSound
      | true =>
          have branchVerified : verify yesBranch initial = true := by
            simpa [verify, selected] using verified
          have branchSound := inductionYes initial branchVerified
          simpa [execute, promiseTrace, selected] using branchSound
  | promise condition =>
      simpa [verify, execute, promiseTrace, Obligation.satisfied] using verified

end EnglishScriptCore
