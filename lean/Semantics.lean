namespace EnglishScriptSemantics

abbrev Name := String
abbrev ThingId := String

inductive Val where
  | num : Rat → Val
  | bool : Bool → Val
  | text : String → Val
  | thing : ThingId → Val
  deriving BEq, DecidableEq, Repr

inductive BinOp where
  | add
  | sub
  | mul
  | div
  deriving BEq, DecidableEq, Repr

inductive CmpOp where
  | eq
  | ne
  | lt
  | le
  | gt
  | ge
  deriving BEq, DecidableEq, Repr

inductive Expr where
  | const : Val → Expr
  | var : Name → Expr
  | oldVar : Name → Expr
  | field : Expr → Name → Expr
  | oldField : Expr → Name → Expr
  | answer : Expr
  | neg : Expr → Expr
  | abs : Expr → Expr
  | bin : BinOp → Expr → Expr → Expr
  | cmp : CmpOp → Expr → Expr → Expr
  | not : Expr → Expr
  | and : Expr → Expr → Expr
  | or : Expr → Expr → Expr
  | workout : Name → List Expr → Expr
  deriving Repr

inductive Stmt where
  | skip : Stmt
  | assignVar : Name → Expr → Bool → Stmt
  | assignField : Expr → Name → Expr → Stmt
  | createThing : ThingId → List (Name × Expr) → Stmt
  | seq : Stmt → Stmt → Stmt
  | ifElse : Expr → Stmt → Stmt → Stmt
  | repeatN : Expr → Option Expr → Stmt → Stmt
  | whileLoop : Expr → Expr → Expr → Stmt → Stmt
  | callVerb : Name → List Expr → Option Name → Bool → Stmt
  | returnVal : Option Expr → Stmt
  | tryCatch : Stmt → Stmt → Stmt
  | fail : Stmt
  | promise : Expr → Stmt
  deriving Repr

structure VerbDef where
  name : Name
  params : List Name
  pre : Expr
  post : Expr
  body : Stmt
  returnsValue : Bool
  deriving Repr

structure WorkoutDef where
  name : Name
  params : List Name
  pre : Expr
  post : Expr
  body : Stmt
  deriving Repr

structure Env where
  verbs : List VerbDef
  workouts : List WorkoutDef
  deriving Repr

def Env.empty : Env := ⟨[], []⟩

def Env.findVerb (env : Env) (name : Name) : Option VerbDef :=
  env.verbs.find? (fun v => v.name == name)

def Env.findWorkout (env : Env) (name : Name) : Option WorkoutDef :=
  env.workouts.find? (fun w => w.name == name)

structure State where
  globals : List (Name × Val)
  locals : List (Name × Val)
  heap : List (ThingId × List (Name × Val))
  answer : Option Val
  oldGlobals : List (Name × Val)
  oldHeap : List (ThingId × List (Name × Val))
  deriving BEq, DecidableEq, Repr

def State.empty : State := ⟨[], [], [], none, [], []⟩

def assocGet {α β : Type} [BEq α] (xs : List (α × β)) (k : α) : Option β :=
  match xs with
  | [] => none
  | (k', v) :: rest => if k' == k then some v else assocGet rest k

def assocSet {α β : Type} [BEq α] (xs : List (α × β)) (k : α) (v : β) : List (α × β) :=
  match xs with
  | [] => [(k, v)]
  | (k', v') :: rest => if k' == k then (k, v) :: rest else (k', v') :: assocSet rest k v

def assocHas {α β : Type} [BEq α] (xs : List (α × β)) (k : α) : Bool :=
  (assocGet xs k).isSome

def State.getVar (s : State) (x : Name) : Option Val :=
  match assocGet s.locals x with
  | some v => some v
  | none => assocGet s.globals x

def State.setVar (s : State) (x : Name) (v : Val) (isLet : Bool) (inCall : Bool) : State :=
  if inCall then
    if isLet || assocHas s.locals x then
      { s with locals := assocSet s.locals x v }
    else
      { s with globals := assocSet s.globals x v }
  else
    { s with globals := assocSet s.globals x v }

def State.createThing (s : State) (tid : ThingId) (fields : List (Name × Val)) : State :=
  { s with heap := assocSet s.heap tid fields }

def State.getField (s : State) (tid : ThingId) (f : Name) : Option Val :=
  match assocGet s.heap tid with
  | some fields => assocGet fields f
  | none => none

def State.getOldField (s : State) (tid : ThingId) (f : Name) : Option Val :=
  match assocGet s.oldHeap tid with
  | some fields => assocGet fields f
  | none => none

def State.setField (s : State) (tid : ThingId) (f : Name) (v : Val) : Option State :=
  match assocGet s.heap tid with
  | some fields => some { s with heap := assocSet s.heap tid (assocSet fields f v) }
  | none => none

structure Obligation where
  condition : Expr
  stateAt : State
  deriving Repr

inductive StmtStatus where
  | normal
  | returned (val : Option Val)
  | runtimeFail
  | preFailed
  deriving BEq, DecidableEq, Repr

structure ExecResult where
  status : StmtStatus
  state : State
  obls : List Obligation
  deriving Repr

inductive ExprResult where
  | ok (val : Val) (obls : List Obligation)
  | runtimeFail (obls : List Obligation)
  | preFailed (obls : List Obligation)
  | outOfFuel
  deriving Repr

inductive ExprListResult where
  | ok (vals : List Val) (obls : List Obligation)
  | runtimeFail (obls : List Obligation)
  | preFailed (obls : List Obligation)
  | outOfFuel
  deriving Repr

inductive FieldsResult where
  | ok (fields : List (Name × Val)) (obls : List Obligation)
  | runtimeFail (obls : List Obligation)
  | preFailed (obls : List Obligation)
  | outOfFuel
  deriving Repr

def evalBinOp (op : BinOp) (l r : Val) : Option Val :=
  match op, l, r with
  | .add, .num a, .num b => some (.num (a + b))
  | .sub, .num a, .num b => some (.num (a - b))
  | .mul, .num a, .num b => some (.num (a * b))
  | .div, .num a, .num b => if b == 0 then none else some (.num (a / b))
  | _, _, _ => none

def evalCmpOp (op : CmpOp) (l r : Val) : Option Bool :=
  match op, l, r with
  | .eq, a, b => some (a == b)
  | .ne, a, b => some (a != b)
  | .lt, .num a, .num b => some (decide (a < b))
  | .le, .num a, .num b => some (decide (a ≤ b))
  | .gt, .num a, .num b => some (decide (b < a))
  | .ge, .num a, .num b => some (decide (b ≤ a))
  | _, _, _ => none

def bindParams (params : List Name) (vals : List Val) : Option (List (Name × Val)) :=
  if params.length == vals.length then some (params.zip vals) else none

def measureRank (r : Rat) : Nat :=
  if r < 0 then 0 else r.floor.toNat + 1

theorem rat_floor_lt_of_add_one_le {m m' : Rat} (h : m' + 1 ≤ m) : m'.floor < m.floor := by
  have h1 : (m'.floor : Rat) ≤ m' := Rat.floor_le m'
  have h2 : m < ((m.floor + 1 : Int) : Rat) := Rat.lt_floor_add_one m
  have h3 : ((m'.floor + 1 : Int) : Rat) < ((m.floor + 1 : Int) : Rat) := by
    have hcast : ((m'.floor + 1 : Int) : Rat) = (m'.floor : Rat) + 1 := by simp [Rat.intCast_add]
    rw [hcast]
    have h4 : (m'.floor : Rat) + 1 ≤ m' + 1 := Rat.add_le_add_right.mpr h1
    exact Std.lt_of_le_of_lt (Std.le_trans h4 h) h2
  have h5 : m'.floor + 1 < m.floor + 1 := Rat.intCast_lt_intCast.mp h3
  omega

theorem rat_floor_nonneg {m : Rat} (h : (0 : Rat) ≤ m) : 0 ≤ m.floor := by
  have h1 : m < ((m.floor + 1 : Int) : Rat) := Rat.lt_floor_add_one m
  have h2 : ((0 : Int) : Rat) < ((m.floor + 1 : Int) : Rat) := by
    change ((0 : Int) : Rat) ≤ m at h
    exact Std.lt_of_le_of_lt h h1
  have h3 : (0 : Int) < m.floor + 1 := Rat.intCast_lt_intCast.mp h2
  omega

theorem measureRank_lt {m m' : Rat} (hm : ¬ (m < 0)) (hdrop : m' + 1 ≤ m) :
    measureRank m' < measureRank m := by
  unfold measureRank
  simp only [hm, ↓reduceIte]
  split
  · omega
  · rename_i hm'
    have hge' : (0 : Rat) ≤ m' := Rat.not_lt.mp hm'
    have hfl' : 0 ≤ m'.floor := rat_floor_nonneg hge'
    have hlt : m'.floor < m.floor := rat_floor_lt_of_add_one_le hdrop
    omega

mutual
def evalExpr (env : Env) (fuel : Nat) (e : Expr) (s : State) : ExprResult :=
  match fuel with
  | 0 => .outOfFuel
  | fuel + 1 =>
    match e with
    | .const v => .ok v []
    | .var x =>
      match s.getVar x with
      | some v => .ok v []
      | none => .runtimeFail []
    | .oldVar x =>
      match assocGet s.oldGlobals x with
      | some v => .ok v []
      | none => .runtimeFail []
    | .field target f =>
      match evalExpr env fuel target s with
      | .ok (.thing tid) obls =>
        match s.getField tid f with
        | some v => .ok v obls
        | none => .runtimeFail obls
      | .ok _ obls => .runtimeFail obls
      | .runtimeFail obls => .runtimeFail obls
      | .preFailed obls => .preFailed obls
      | .outOfFuel => .outOfFuel
    | .oldField target f =>
      match evalExpr env fuel target s with
      | .ok (.thing tid) obls =>
        match s.getOldField tid f with
        | some v => .ok v obls
        | none => .runtimeFail obls
      | .ok _ obls => .runtimeFail obls
      | .runtimeFail obls => .runtimeFail obls
      | .preFailed obls => .preFailed obls
      | .outOfFuel => .outOfFuel
    | .answer =>
      match s.answer with
      | some v => .ok v []
      | none => .runtimeFail []
    | .neg inner =>
      match evalExpr env fuel inner s with
      | .ok (.num a) obls => .ok (.num (-a)) obls
      | .ok _ obls => .runtimeFail obls
      | .runtimeFail obls => .runtimeFail obls
      | .preFailed obls => .preFailed obls
      | .outOfFuel => .outOfFuel
    | .abs inner =>
      match evalExpr env fuel inner s with
      | .ok (.num a) obls => .ok (.num (if a < 0 then -a else a)) obls
      | .ok _ obls => .runtimeFail obls
      | .runtimeFail obls => .runtimeFail obls
      | .preFailed obls => .preFailed obls
      | .outOfFuel => .outOfFuel
    | .bin op l r =>
      match evalExpr env fuel l s with
      | .ok lv obls1 =>
        match evalExpr env fuel r s with
        | .ok rv obls2 =>
          match evalBinOp op lv rv with
          | some res => .ok res (obls1 ++ obls2)
          | none => .runtimeFail (obls1 ++ obls2)
        | .runtimeFail obls2 => .runtimeFail (obls1 ++ obls2)
        | .preFailed obls2 => .preFailed (obls1 ++ obls2)
        | .outOfFuel => .outOfFuel
      | .runtimeFail obls1 => .runtimeFail obls1
      | .preFailed obls1 => .preFailed obls1
      | .outOfFuel => .outOfFuel
    | .cmp op l r =>
      match evalExpr env fuel l s with
      | .ok lv obls1 =>
        match evalExpr env fuel r s with
        | .ok rv obls2 =>
          match evalCmpOp op lv rv with
          | some b => .ok (.bool b) (obls1 ++ obls2)
          | none => .runtimeFail (obls1 ++ obls2)
        | .runtimeFail obls2 => .runtimeFail (obls1 ++ obls2)
        | .preFailed obls2 => .preFailed (obls1 ++ obls2)
        | .outOfFuel => .outOfFuel
      | .runtimeFail obls1 => .runtimeFail obls1
      | .preFailed obls1 => .preFailed obls1
      | .outOfFuel => .outOfFuel
    | .not inner =>
      match evalExpr env fuel inner s with
      | .ok (.bool b) obls => .ok (.bool (!b)) obls
      | .ok _ obls => .runtimeFail obls
      | .runtimeFail obls => .runtimeFail obls
      | .preFailed obls => .preFailed obls
      | .outOfFuel => .outOfFuel
    | .and l r =>
      match evalExpr env fuel l s with
      | .ok (.bool false) obls1 => .ok (.bool false) obls1
      | .ok (.bool true) obls1 =>
        match evalExpr env fuel r s with
        | .ok (.bool b) obls2 => .ok (.bool b) (obls1 ++ obls2)
        | .ok _ obls2 => .runtimeFail (obls1 ++ obls2)
        | .runtimeFail obls2 => .runtimeFail (obls1 ++ obls2)
        | .preFailed obls2 => .preFailed (obls1 ++ obls2)
        | .outOfFuel => .outOfFuel
      | .ok _ obls1 => .runtimeFail obls1
      | .runtimeFail obls1 => .runtimeFail obls1
      | .preFailed obls1 => .preFailed obls1
      | .outOfFuel => .outOfFuel
    | .or l r =>
      match evalExpr env fuel l s with
      | .ok (.bool true) obls1 => .ok (.bool true) obls1
      | .ok (.bool false) obls1 =>
        match evalExpr env fuel r s with
        | .ok (.bool b) obls2 => .ok (.bool b) (obls1 ++ obls2)
        | .ok _ obls2 => .runtimeFail (obls1 ++ obls2)
        | .runtimeFail obls2 => .runtimeFail (obls1 ++ obls2)
        | .preFailed obls2 => .preFailed (obls1 ++ obls2)
        | .outOfFuel => .outOfFuel
      | .ok _ obls1 => .runtimeFail obls1
      | .runtimeFail obls1 => .runtimeFail obls1
      | .preFailed obls1 => .preFailed obls1
      | .outOfFuel => .outOfFuel
    | .workout name args =>
      match env.findWorkout name with
      | none => .runtimeFail []
      | some w =>
        match evalExprList env fuel args s with
        | .outOfFuel => .outOfFuel
        | .preFailed oblsA => .preFailed oblsA
        | .runtimeFail oblsA => .runtimeFail oblsA
        | .ok argVals oblsA =>
          match bindParams w.params argVals with
          | none => .runtimeFail oblsA
          | some bound =>
            let sCallee : State := { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
            match evalExpr env fuel w.pre sCallee with
            | .outOfFuel => .outOfFuel
            | .preFailed oblsP => .preFailed (oblsA ++ oblsP)
            | .runtimeFail oblsP => .preFailed (oblsA ++ oblsP)
            | .ok (.bool false) oblsP => .preFailed (oblsA ++ oblsP)
            | .ok (.bool true) oblsP =>
              match evalStmt env fuel true w.body sCallee with
              | none => .outOfFuel
              | some res =>
                let oblsSoFar := oblsA ++ oblsP ++ res.obls
                match res.status with
                | .preFailed => .preFailed oblsSoFar
                | .runtimeFail => .runtimeFail oblsSoFar
                | .returned (some v) =>
                  let sEnd : State := { res.state with answer := some v }
                  .ok v (oblsSoFar ++ [⟨w.post, sEnd⟩])
                | _ => .runtimeFail oblsSoFar
            | .ok _ oblsP => .preFailed (oblsA ++ oblsP)

def evalExprList (env : Env) (fuel : Nat) (es : List Expr) (s : State) : ExprListResult :=
  match fuel with
  | 0 => .outOfFuel
  | fuel + 1 =>
    match es with
    | [] => .ok [] []
    | e :: rest =>
      match evalExpr env fuel e s with
      | .outOfFuel => .outOfFuel
      | .preFailed obls1 => .preFailed obls1
      | .runtimeFail obls1 => .runtimeFail obls1
      | .ok v obls1 =>
        match evalExprList env fuel rest s with
        | .outOfFuel => .outOfFuel
        | .preFailed obls2 => .preFailed (obls1 ++ obls2)
        | .runtimeFail obls2 => .runtimeFail (obls1 ++ obls2)
        | .ok vs obls2 => .ok (v :: vs) (obls1 ++ obls2)

def evalFields (env : Env) (fuel : Nat) (fs : List (Name × Expr)) (s : State) : FieldsResult :=
  match fuel with
  | 0 => .outOfFuel
  | fuel + 1 =>
    match fs with
    | [] => .ok [] []
    | (k, e) :: rest =>
      match evalExpr env fuel e s with
      | .outOfFuel => .outOfFuel
      | .preFailed obls1 => .preFailed obls1
      | .runtimeFail obls1 => .runtimeFail obls1
      | .ok v obls1 =>
        match evalFields env fuel rest s with
        | .outOfFuel => .outOfFuel
        | .preFailed obls2 => .preFailed (obls1 ++ obls2)
        | .runtimeFail obls2 => .runtimeFail (obls1 ++ obls2)
        | .ok kvs obls2 => .ok ((k, v) :: kvs) (obls1 ++ obls2)

def evalRepeat (env : Env) (fuel : Nat) (inCall : Bool) (n : Nat) (invOpt : Option Expr)
    (body : Stmt) (s : State) : Option ExecResult :=
  match fuel with
  | 0 => none
  | fuel + 1 =>
    match n with
    | 0 => some ⟨.normal, s, []⟩
    | n + 1 =>
      match evalStmt env fuel inCall body s with
      | none => none
      | some res1 =>
        match res1.status with
        | .normal =>
          let invObl := match invOpt with | some inv => [⟨inv, res1.state⟩] | none => []
          match evalRepeat env fuel inCall n invOpt body res1.state with
          | none => none
          | some res2 => some ⟨res2.status, res2.state, res1.obls ++ invObl ++ res2.obls⟩
        | _ => some res1

def evalWhile (env : Env) (fuel : Nat) (inCall : Bool) (cond inv measure : Expr)
    (body : Stmt) (s : State) : Option ExecResult :=
  match fuel with
  | 0 => none
  | fuel + 1 =>
    match evalExpr env fuel cond s with
    | .outOfFuel => none
    | .preFailed oblsC => some ⟨.preFailed, s, oblsC⟩
    | .runtimeFail oblsC => some ⟨.runtimeFail, s, oblsC⟩
    | .ok (.bool false) oblsC => some ⟨.normal, s, oblsC⟩
    | .ok (.bool true) oblsC =>
      match evalStmt env fuel inCall body s with
      | none => none
      | some res1 =>
        match res1.status with
        | .normal =>
          let invObl : List Obligation := [⟨inv, res1.state⟩]
          match evalWhile env fuel inCall cond inv measure body res1.state with
          | none => none
          | some res2 => some ⟨res2.status, res2.state, oblsC ++ res1.obls ++ invObl ++ res2.obls⟩
        | _ => some ⟨res1.status, res1.state, oblsC ++ res1.obls⟩
    | .ok _ oblsC => some ⟨.runtimeFail, s, oblsC⟩

def evalStmt (env : Env) (fuel : Nat) (inCall : Bool) (st : Stmt) (s : State) : Option ExecResult :=
  match fuel with
  | 0 => none
  | fuel + 1 =>
    match st with
    | .skip => some ⟨.normal, s, []⟩
    | .assignVar x e isLet =>
      match evalExpr env fuel e s with
      | .outOfFuel => none
      | .preFailed obls => some ⟨.preFailed, s, obls⟩
      | .runtimeFail obls => some ⟨.runtimeFail, s, obls⟩
      | .ok v obls => some ⟨.normal, s.setVar x v isLet inCall, obls⟩
    | .assignField target f e =>
      match evalExpr env fuel target s with
      | .outOfFuel => none
      | .preFailed obls1 => some ⟨.preFailed, s, obls1⟩
      | .runtimeFail obls1 => some ⟨.runtimeFail, s, obls1⟩
      | .ok (.thing tid) obls1 =>
        match evalExpr env fuel e s with
        | .outOfFuel => none
        | .preFailed obls2 => some ⟨.preFailed, s, obls1 ++ obls2⟩
        | .runtimeFail obls2 => some ⟨.runtimeFail, s, obls1 ++ obls2⟩
        | .ok v obls2 =>
          match s.setField tid f v with
          | some s' => some ⟨.normal, s', obls1 ++ obls2⟩
          | none => some ⟨.runtimeFail, s, obls1 ++ obls2⟩
      | .ok _ obls1 => some ⟨.runtimeFail, s, obls1⟩
    | .createThing tid fs =>
      match evalFields env fuel fs s with
      | .outOfFuel => none
      | .preFailed obls => some ⟨.preFailed, s, obls⟩
      | .runtimeFail obls => some ⟨.runtimeFail, s, obls⟩
      | .ok kvs obls => some ⟨.normal, s.createThing tid kvs, obls⟩
    | .seq s1 s2 =>
      match evalStmt env fuel inCall s1 s with
      | none => none
      | some res1 =>
        match res1.status with
        | .normal =>
          match evalStmt env fuel inCall s2 res1.state with
          | none => none
          | some res2 => some ⟨res2.status, res2.state, res1.obls ++ res2.obls⟩
        | _ => some res1
    | .ifElse cond yesB noB =>
      match evalExpr env fuel cond s with
      | .outOfFuel => none
      | .preFailed oblsC => some ⟨.preFailed, s, oblsC⟩
      | .runtimeFail oblsC => some ⟨.runtimeFail, s, oblsC⟩
      | .ok (.bool true) oblsC =>
        match evalStmt env fuel inCall yesB s with
        | none => none
        | some res => some ⟨res.status, res.state, oblsC ++ res.obls⟩
      | .ok (.bool false) oblsC =>
        match evalStmt env fuel inCall noB s with
        | none => none
        | some res => some ⟨res.status, res.state, oblsC ++ res.obls⟩
      | .ok _ oblsC => some ⟨.runtimeFail, s, oblsC⟩
    | .repeatN countExpr invOpt body =>
      match evalExpr env fuel countExpr s with
      | .outOfFuel => none
      | .preFailed oblsC => some ⟨.preFailed, s, oblsC⟩
      | .runtimeFail oblsC => some ⟨.runtimeFail, s, oblsC⟩
      | .ok (.num r) oblsC =>
        if r.den == 1 && decide (0 ≤ r.num) then
          let invObl := match invOpt with | some inv => [⟨inv, s⟩] | none => []
          match evalRepeat env fuel inCall r.num.toNat invOpt body s with
          | none => none
          | some res => some ⟨res.status, res.state, oblsC ++ invObl ++ res.obls⟩
        else
          some ⟨.runtimeFail, s, oblsC⟩
      | .ok _ oblsC => some ⟨.runtimeFail, s, oblsC⟩
    | .whileLoop cond inv measure body =>
      let initObl : List Obligation := [⟨inv, s⟩]
      match evalWhile env fuel inCall cond inv measure body s with
      | none => none
      | some res => some ⟨res.status, res.state, initObl ++ res.obls⟩
    | .callVerb name args retVarOpt isLet =>
      match env.findVerb name with
      | none => some ⟨.runtimeFail, s, []⟩
      | some vdef =>
        match evalExprList env fuel args s with
        | .outOfFuel => none
        | .preFailed oblsA => some ⟨.preFailed, s, oblsA⟩
        | .runtimeFail oblsA => some ⟨.runtimeFail, s, oblsA⟩
        | .ok argVals oblsA =>
          match bindParams vdef.params argVals with
          | none => some ⟨.runtimeFail, s, oblsA⟩
          | some bound =>
            let sCallee : State := { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
            match evalExpr env fuel vdef.pre sCallee with
            | .outOfFuel => none
            | .preFailed oblsP => some ⟨.preFailed, s, oblsA ++ oblsP⟩
            | .runtimeFail oblsP => some ⟨.preFailed, s, oblsA ++ oblsP⟩
            | .ok (.bool false) oblsP => some ⟨.preFailed, s, oblsA ++ oblsP⟩
            | .ok (.bool true) oblsP =>
              match evalStmt env fuel true vdef.body sCallee with
              | none => none
              | some res =>
                let oblsSoFar := oblsA ++ oblsP ++ res.obls
                match res.status with
                | .preFailed => some ⟨.preFailed, s, oblsSoFar⟩
                | .runtimeFail =>
                  let sFail : State := { res.state with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap }
                  some ⟨.runtimeFail, sFail, oblsSoFar⟩
                | .normal =>
                  if vdef.returnsValue then
                    some ⟨.runtimeFail, { res.state with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap }, oblsSoFar⟩
                  else
                    let sEnd : State := { res.state with answer := none }
                    let sBack : State := { res.state with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap }
                    some ⟨.normal, sBack, oblsSoFar ++ [⟨vdef.post, sEnd⟩]⟩
                | .returned retVal =>
                  if vdef.returnsValue && retVal.isNone then
                    some ⟨.runtimeFail, { res.state with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap }, oblsSoFar⟩
                  else
                    let sEnd : State := { res.state with answer := retVal }
                    let sBack0 : State := { res.state with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap }
                    let sBack := match retVarOpt, retVal with
                      | some x, some v => sBack0.setVar x v isLet inCall
                      | _, _ => sBack0
                    some ⟨.normal, sBack, oblsSoFar ++ [⟨vdef.post, sEnd⟩]⟩
            | .ok _ oblsP => some ⟨.preFailed, s, oblsA ++ oblsP⟩
    | .returnVal eOpt =>
      match eOpt with
      | none => some ⟨.returned none, s, []⟩
      | some e =>
        match evalExpr env fuel e s with
        | .outOfFuel => none
        | .preFailed obls => some ⟨.preFailed, s, obls⟩
        | .runtimeFail obls => some ⟨.runtimeFail, s, obls⟩
        | .ok v obls => some ⟨.returned (some v), s, obls⟩
    | .tryCatch body handler =>
      match evalStmt env fuel inCall body s with
      | none => none
      | some res1 =>
        match res1.status with
        | .runtimeFail =>
          match evalStmt env fuel inCall handler s with
          | none => none
          | some res2 => some ⟨res2.status, res2.state, res1.obls ++ res2.obls⟩
        | _ => some res1
    | .fail => some ⟨.runtimeFail, s, []⟩
    | .promise cond => some ⟨.normal, s, [⟨cond, s⟩]⟩
end

structure Program where
  env : Env
  main : Stmt
  deriving Repr

def runProgram (prog : Program) (fuel : Nat) (initial : State) : Option ExecResult :=
  evalStmt prog.env fuel false prog.main initial

def Obligation.holdsAt (env : Env) (fuel : Nat) (o : Obligation) : Bool :=
  match evalExpr env fuel o.condition o.stateAt with
  | .ok (.bool true) _ => true
  | _ => false

theorem eval_mono_all (env : Env) (fuel : Nat) :
    (∀ fuel' e s, fuel ≤ fuel' → evalExpr env fuel e s ≠ .outOfFuel →
      evalExpr env fuel' e s = evalExpr env fuel e s) ∧
    (∀ fuel' es s, fuel ≤ fuel' → evalExprList env fuel es s ≠ .outOfFuel →
      evalExprList env fuel' es s = evalExprList env fuel es s) ∧
    (∀ fuel' fs s, fuel ≤ fuel' → evalFields env fuel fs s ≠ .outOfFuel →
      evalFields env fuel' fs s = evalFields env fuel fs s) ∧
    (∀ fuel' inCall n invOpt body s res, fuel ≤ fuel' →
      evalRepeat env fuel inCall n invOpt body s = some res →
      evalRepeat env fuel' inCall n invOpt body s = some res) ∧
    (∀ fuel' inCall cond inv measure body s res, fuel ≤ fuel' →
      evalWhile env fuel inCall cond inv measure body s = some res →
      evalWhile env fuel' inCall cond inv measure body s = some res) ∧
    (∀ fuel' inCall st s res, fuel ≤ fuel' →
      evalStmt env fuel inCall st s = some res →
      evalStmt env fuel' inCall st s = some res) := by
  induction fuel with
  | zero =>
    refine ⟨?_, ?_, ?_, ?_, ?_, ?_⟩
    · intro _ _ _ _ h; simp [evalExpr] at h
    · intro _ _ _ _ h; simp [evalExprList] at h
    · intro _ _ _ _ h; simp [evalFields] at h
    · intro _ _ _ _ _ _ _ _ h; simp [evalRepeat] at h
    · intro _ _ _ _ _ _ _ _ _ h; simp [evalWhile] at h
    · intro _ _ _ _ _ _ h; simp [evalStmt] at h
  | succ k ih =>
    obtain ⟨ihE, ihEL, ihF, ihR, ihW, ihS⟩ := ih
    refine ⟨?_, ?_, ?_, ?_, ?_, ?_⟩
    · intro fuel' e s hle hne
      cases fuel' with
      | zero => omega
      | succ k' =>
        have hk : k ≤ k' := Nat.le_of_succ_le_succ hle
        cases e with
        | const v => rfl
        | var x => rfl
        | oldVar x => rfl
        | answer => rfl
        | field target f =>
          simp only [evalExpr] at hne ⊢
          cases h1 : evalExpr env k target s with
          | outOfFuel => simp [h1] at hne
          | _ =>
            have eq1 := ihE k' target s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
        | oldField target f =>
          simp only [evalExpr] at hne ⊢
          cases h1 : evalExpr env k target s with
          | outOfFuel => simp [h1] at hne
          | _ =>
            have eq1 := ihE k' target s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
        | neg inner =>
          simp only [evalExpr] at hne ⊢
          cases h1 : evalExpr env k inner s with
          | outOfFuel => simp [h1] at hne
          | _ =>
            have eq1 := ihE k' inner s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
        | abs inner =>
          simp only [evalExpr] at hne ⊢
          cases h1 : evalExpr env k inner s with
          | outOfFuel => simp [h1] at hne
          | _ =>
            have eq1 := ihE k' inner s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
        | not inner =>
          simp only [evalExpr] at hne ⊢
          cases h1 : evalExpr env k inner s with
          | outOfFuel => simp [h1] at hne
          | _ =>
            have eq1 := ihE k' inner s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
        | bin op l r =>
          simp only [evalExpr] at hne ⊢
          cases h1 : evalExpr env k l s with
          | outOfFuel => simp [h1] at hne
          | runtimeFail obls1 =>
            have eq1 := ihE k' l s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
          | preFailed obls1 =>
            have eq1 := ihE k' l s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
          | ok lv obls1 =>
            have eq1 := ihE k' l s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
            cases h2 : evalExpr env k r s with
            | outOfFuel => simp [h1, h2] at hne
            | _ =>
              have eq2 := ihE k' r s hk (by rw [h2]; intro hc; cases hc)
              rw [eq2, h2]
        | cmp op l r =>
          simp only [evalExpr] at hne ⊢
          cases h1 : evalExpr env k l s with
          | outOfFuel => simp [h1] at hne
          | runtimeFail obls1 =>
            have eq1 := ihE k' l s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
          | preFailed obls1 =>
            have eq1 := ihE k' l s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
          | ok lv obls1 =>
            have eq1 := ihE k' l s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
            cases h2 : evalExpr env k r s with
            | outOfFuel => simp [h1, h2] at hne
            | _ =>
              have eq2 := ihE k' r s hk (by rw [h2]; intro hc; cases hc)
              rw [eq2, h2]
        | and l r =>
          simp only [evalExpr] at hne ⊢
          cases h1 : evalExpr env k l s with
          | outOfFuel => simp [h1] at hne
          | ok lv obls1 =>
            have eq1 := ihE k' l s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
            cases lv with
            | bool b =>
              cases b with
              | false => rfl
              | true =>
                cases h2 : evalExpr env k r s with
                | outOfFuel => simp [h1, h2] at hne
                | _ =>
                  have eq2 := ihE k' r s hk (by rw [h2]; intro hc; cases hc)
                  rw [eq2, h2]
            | _ => rfl
          | _ =>
            have eq1 := ihE k' l s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
        | or l r =>
          simp only [evalExpr] at hne ⊢
          cases h1 : evalExpr env k l s with
          | outOfFuel => simp [h1] at hne
          | ok lv obls1 =>
            have eq1 := ihE k' l s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
            cases lv with
            | bool b =>
              cases b with
              | true => rfl
              | false =>
                cases h2 : evalExpr env k r s with
                | outOfFuel => simp [h1, h2] at hne
                | _ =>
                  have eq2 := ihE k' r s hk (by rw [h2]; intro hc; cases hc)
                  rw [eq2, h2]
            | _ => rfl
          | _ =>
            have eq1 := ihE k' l s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
        | workout name args =>
          simp only [evalExpr] at hne ⊢
          cases hw : env.findWorkout name with
          | none => rfl
          | some w =>
            simp only [hw] at hne ⊢
            cases ha : evalExprList env k args s with
            | outOfFuel => simp [ha] at hne
            | preFailed oblsA =>
              have eqA := ihEL k' args s hk (by rw [ha]; intro hc; cases hc)
              simp only [eqA, ha]
            | runtimeFail oblsA =>
              have eqA := ihEL k' args s hk (by rw [ha]; intro hc; cases hc)
              simp only [eqA, ha]
            | ok argVals oblsA =>
              have eqA := ihEL k' args s hk (by rw [ha]; intro hc; cases hc)
              simp only [eqA, ha] at hne ⊢
              cases hb : bindParams w.params argVals with
              | none => rfl
              | some bound =>
                simp only [hb] at hne ⊢
                let sCallee : State := { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
                cases hp : evalExpr env k w.pre sCallee with
                | outOfFuel => simp [sCallee, hp] at hne
                | ok pv oblsP =>
                  have eqP := ihE k' w.pre sCallee hk (by rw [hp]; intro hc; cases hc)
                  simp only [sCallee] at eqP hp hne ⊢
                  simp only [eqP, hp] at hne ⊢
                  cases pv with
                  | bool b =>
                    cases b with
                    | false => rfl
                    | true =>
                      cases hs : evalStmt env k true w.body sCallee with
                      | none => simp [sCallee, hs] at hne
                      | some res =>
                        have eqS := ihS k' true w.body sCallee res hk hs
                        simp only [sCallee] at eqS hs ⊢
                        simp only [eqS]
                  | _ => rfl
                | _ =>
                  have eqP := ihE k' w.pre sCallee hk (by rw [hp]; intro hc; cases hc)
                  simp only [sCallee] at eqP hp ⊢
                  simp only [eqP, hp]
    · intro fuel' es s hle hne
      cases fuel' with
      | zero => omega
      | succ k' =>
        have hk : k ≤ k' := Nat.le_of_succ_le_succ hle
        cases es with
        | nil => rfl
        | cons e rest =>
          simp only [evalExprList] at hne ⊢
          cases h1 : evalExpr env k e s with
          | outOfFuel => simp [h1] at hne
          | ok v obls1 =>
            have eq1 := ihE k' e s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
            cases h2 : evalExprList env k rest s with
            | outOfFuel => simp [h1, h2] at hne
            | _ =>
              have eq2 := ihEL k' rest s hk (by rw [h2]; intro hc; cases hc)
              rw [eq2, h2]
          | _ =>
            have eq1 := ihE k' e s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
    · intro fuel' fs s hle hne
      cases fuel' with
      | zero => omega
      | succ k' =>
        have hk : k ≤ k' := Nat.le_of_succ_le_succ hle
        cases fs with
        | nil => rfl
        | cons pair rest =>
          cases pair with
          | mk name e =>
            simp only [evalFields] at hne ⊢
            cases h1 : evalExpr env k e s with
            | outOfFuel => simp [h1] at hne
            | ok v obls1 =>
              have eq1 := ihE k' e s hk (by rw [h1]; intro hc; cases hc)
              rw [eq1, h1]
              cases h2 : evalFields env k rest s with
              | outOfFuel => simp [h1, h2] at hne
              | _ =>
                have eq2 := ihF k' rest s hk (by rw [h2]; intro hc; cases hc)
                rw [eq2, h2]
            | _ =>
              have eq1 := ihE k' e s hk (by rw [h1]; intro hc; cases hc)
              rw [eq1, h1]
    · intro fuel' inCall n invOpt body s res hle hrun
      cases fuel' with
      | zero => omega
      | succ k' =>
        have hk : k ≤ k' := Nat.le_of_succ_le_succ hle
        cases n with
        | zero => simpa [evalRepeat] using hrun
        | succ n' =>
          simp only [evalRepeat] at hrun ⊢
          cases h1 : evalStmt env k inCall body s with
          | none => simp [h1] at hrun
          | some res1 =>
            have eq1 := ihS k' inCall body s res1 hk h1
            rw [eq1]
            simp only [h1] at hrun
            cases hst : res1.status with
            | normal =>
              simp only [hst] at hrun ⊢
              cases h2 : evalRepeat env k inCall n' invOpt body res1.state with
              | none => simp [h2] at hrun
              | some res2 =>
                have eq2 := ihR k' inCall n' invOpt body res1.state res2 hk h2
                rw [eq2]
                simpa [h2] using hrun
            | _ => simpa [hst] using hrun
    · intro fuel' inCall cond inv measure body s res hle hrun
      cases fuel' with
      | zero => omega
      | succ k' =>
        have hk : k ≤ k' := Nat.le_of_succ_le_succ hle
        simp only [evalWhile] at hrun ⊢
        cases hc : evalExpr env k cond s with
        | outOfFuel => simp [hc] at hrun
        | ok cv oblsC =>
          have eqC := ihE k' cond s hk (by rw [hc]; intro h; cases h)
          rw [eqC, hc]
          simp only [hc] at hrun
          cases cv with
          | bool b =>
            cases b with
            | false => exact hrun
            | true =>
              cases hb : evalStmt env k inCall body s with
              | none => simp [hb] at hrun
              | some res1 =>
                have eqB := ihS k' inCall body s res1 hk hb
                rw [eqB]
                simp only [hb] at hrun
                cases hst : res1.status with
                | normal =>
                  simp only [hst] at hrun ⊢
                  cases hw : evalWhile env k inCall cond inv measure body res1.state with
                  | none => simp [hw] at hrun
                  | some res2 =>
                    have eqW := ihW k' inCall cond inv measure body res1.state res2 hk hw
                    rw [eqW]
                    simpa [hw] using hrun
                | _ => simpa [hst] using hrun
          | _ => exact hrun
        | _ =>
          have eqC := ihE k' cond s hk (by rw [hc]; intro h; cases h)
          rw [eqC, hc]
          simpa [hc] using hrun
    · intro fuel' inCall st s res hle hrun
      cases fuel' with
      | zero => omega
      | succ k' =>
        have hk : k ≤ k' := Nat.le_of_succ_le_succ hle
        cases st with
        | skip => simpa [evalStmt] using hrun
        | fail => simpa [evalStmt] using hrun
        | promise cond => simpa [evalStmt] using hrun
        | assignVar x e isLet =>
          simp only [evalStmt] at hrun ⊢
          cases h1 : evalExpr env k e s with
          | outOfFuel => simp [h1] at hrun
          | _ =>
            have eq1 := ihE k' e s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
            simpa [h1] using hrun
        | assignField target f e =>
          simp only [evalStmt] at hrun ⊢
          cases h1 : evalExpr env k target s with
          | outOfFuel => simp [h1] at hrun
          | ok tv obls1 =>
            have eq1 := ihE k' target s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
            simp only [h1] at hrun
            cases tv with
            | thing tid =>
              cases h2 : evalExpr env k e s with
              | outOfFuel => simp [h2] at hrun
              | _ =>
                have eq2 := ihE k' e s hk (by rw [h2]; intro hc; cases hc)
                rw [eq2, h2]
                simpa [h2] using hrun
            | _ => exact hrun
          | _ =>
            have eq1 := ihE k' target s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
            simpa [h1] using hrun
        | createThing tid fs =>
          simp only [evalStmt] at hrun ⊢
          cases h1 : evalFields env k fs s with
          | outOfFuel => simp [h1] at hrun
          | _ =>
            have eq1 := ihF k' fs s hk (by rw [h1]; intro hc; cases hc)
            rw [eq1, h1]
            simpa [h1] using hrun
        | seq s1 s2 =>
          simp only [evalStmt] at hrun ⊢
          cases h1 : evalStmt env k inCall s1 s with
          | none => simp [h1] at hrun
          | some res1 =>
            have eq1 := ihS k' inCall s1 s res1 hk h1
            rw [eq1]
            simp only [h1] at hrun
            cases hst : res1.status with
            | normal =>
              simp only [hst] at hrun ⊢
              cases h2 : evalStmt env k inCall s2 res1.state with
              | none => simp [h2] at hrun
              | some res2 =>
                have eq2 := ihS k' inCall s2 res1.state res2 hk h2
                rw [eq2]
                simpa [h2] using hrun
            | _ => simpa [hst] using hrun
        | ifElse cond yesB noB =>
          simp only [evalStmt] at hrun ⊢
          cases hc : evalExpr env k cond s with
          | outOfFuel => simp [hc] at hrun
          | ok cv oblsC =>
            have eqC := ihE k' cond s hk (by rw [hc]; intro h; cases h)
            rw [eqC, hc]
            simp only [hc] at hrun
            cases cv with
            | bool b =>
              cases b with
              | true =>
                cases hb : evalStmt env k inCall yesB s with
                | none => simp [hb] at hrun
                | some resB =>
                  have eqB := ihS k' inCall yesB s resB hk hb
                  rw [eqB]
                  simpa [hb] using hrun
              | false =>
                cases hb : evalStmt env k inCall noB s with
                | none => simp [hb] at hrun
                | some resB =>
                  have eqB := ihS k' inCall noB s resB hk hb
                  rw [eqB]
                  simpa [hb] using hrun
            | _ => exact hrun
          | _ =>
            have eqC := ihE k' cond s hk (by rw [hc]; intro h; cases h)
            rw [eqC, hc]
            simpa [hc] using hrun
        | repeatN countExpr invOpt body =>
          simp only [evalStmt] at hrun ⊢
          cases hc : evalExpr env k countExpr s with
          | outOfFuel => simp [hc] at hrun
          | ok cv oblsC =>
            have eqC := ihE k' countExpr s hk (by rw [hc]; intro h; cases h)
            rw [eqC, hc]
            simp only [hc] at hrun
            cases cv with
            | num r =>
              by_cases hr : r.den == 1 && decide (0 ≤ r.num)
              · simp only [hr, ↓reduceIte] at hrun ⊢
                cases hrep : evalRepeat env k inCall r.num.toNat invOpt body s with
                | none => simp [hrep] at hrun
                | some resR =>
                  have eqR := ihR k' inCall r.num.toNat invOpt body s resR hk hrep
                  rw [eqR]
                  simpa [hrep] using hrun
              · simp only [hr, Bool.false_eq_true, ↓reduceIte] at hrun ⊢
                exact hrun
            | _ => exact hrun
          | _ =>
            have eqC := ihE k' countExpr s hk (by rw [hc]; intro h; cases h)
            rw [eqC, hc]
            simpa [hc] using hrun
        | whileLoop cond inv measure body =>
          simp only [evalStmt] at hrun ⊢
          cases hw : evalWhile env k inCall cond inv measure body s with
          | none => simp [hw] at hrun
          | some resW =>
            have eqW := ihW k' inCall cond inv measure body s resW hk hw
            rw [eqW]
            simpa [hw] using hrun
        | callVerb name args retVarOpt isLet =>
          simp only [evalStmt] at hrun ⊢
          cases hv : env.findVerb name with
          | none => simpa [hv] using hrun
          | some vdef =>
            simp only [hv] at hrun ⊢
            cases ha : evalExprList env k args s with
            | outOfFuel => simp [ha] at hrun
            | ok argVals oblsA =>
              have eqA := ihEL k' args s hk (by rw [ha]; intro h; cases h)
              simp only [eqA, ha] at hrun ⊢
              cases hb : bindParams vdef.params argVals with
              | none => simpa [hb] using hrun
              | some bound =>
                simp only [hb] at hrun ⊢
                let sCallee : State := { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
                cases hp : evalExpr env k vdef.pre sCallee with
                | outOfFuel => simp [sCallee, hp] at hrun
                | ok pv oblsP =>
                  have eqP := ihE k' vdef.pre sCallee hk (by rw [hp]; intro h; cases h)
                  simp only [sCallee] at eqP hp hrun ⊢
                  simp only [eqP, hp] at hrun ⊢
                  cases pv with
                  | bool b =>
                    cases b with
                    | false => exact hrun
                    | true =>
                      cases hs : evalStmt env k true vdef.body sCallee with
                      | none => simp [sCallee, hs] at hrun
                      | some resB =>
                        have eqS := ihS k' true vdef.body sCallee resB hk hs
                        simp only [sCallee] at eqS hs hrun ⊢
                        simp only [eqS, hs] at hrun ⊢
                        exact hrun
                  | _ => exact hrun
                | _ =>
                  have eqP := ihE k' vdef.pre sCallee hk (by rw [hp]; intro h; cases h)
                  simp only [sCallee] at eqP hp hrun ⊢
                  simp only [eqP, hp] at hrun ⊢
                  exact hrun
            | _ =>
              have eqA := ihEL k' args s hk (by rw [ha]; intro h; cases h)
              simp only [eqA, ha] at hrun ⊢
              exact hrun
        | returnVal eOpt =>
          cases eOpt with
          | none => simpa [evalStmt] using hrun
          | some e =>
            simp only [evalStmt] at hrun ⊢
            cases h1 : evalExpr env k e s with
            | outOfFuel => simp [h1] at hrun
            | _ =>
              have eq1 := ihE k' e s hk (by rw [h1]; intro h; cases h)
              simp only [eq1, h1] at hrun ⊢
              exact hrun
        | tryCatch body handler =>
          simp only [evalStmt] at hrun ⊢
          cases h1 : evalStmt env k inCall body s with
          | none => simp [h1] at hrun
          | some res1 =>
            have eq1 := ihS k' inCall body s res1 hk h1
            rw [eq1]
            simp only [h1] at hrun
            cases hst : res1.status with
            | runtimeFail =>
              simp only [hst] at hrun ⊢
              cases h2 : evalStmt env k inCall handler s with
              | none => simp [h2] at hrun
              | some res2 =>
                have eq2 := ihS k' inCall handler s res2 hk h2
                rw [eq2]
                simpa [h2] using hrun
            | _ => simpa [hst] using hrun

theorem evalExpr_mono {env : Env} {f1 f2 : Nat} {e : Expr} {s : State}
    (hle : f1 ≤ f2) (hne : evalExpr env f1 e s ≠ .outOfFuel) :
    evalExpr env f2 e s = evalExpr env f1 e s :=
  (eval_mono_all env f1).1 f2 e s hle hne

theorem evalExprList_mono {env : Env} {f1 f2 : Nat} {es : List Expr} {s : State}
    (hle : f1 ≤ f2) (hne : evalExprList env f1 es s ≠ .outOfFuel) :
    evalExprList env f2 es s = evalExprList env f1 es s :=
  (eval_mono_all env f1).2.1 f2 es s hle hne

theorem evalFields_mono {env : Env} {f1 f2 : Nat} {fs : List (Name × Expr)} {s : State}
    (hle : f1 ≤ f2) (hne : evalFields env f1 fs s ≠ .outOfFuel) :
    evalFields env f2 fs s = evalFields env f1 fs s :=
  (eval_mono_all env f1).2.2.1 f2 fs s hle hne

theorem evalRepeat_mono {env : Env} {f1 f2 : Nat} {inCall : Bool} {n : Nat}
    {invOpt : Option Expr} {body : Stmt} {s : State} {res : ExecResult}
    (hle : f1 ≤ f2) (h : evalRepeat env f1 inCall n invOpt body s = some res) :
    evalRepeat env f2 inCall n invOpt body s = some res :=
  (eval_mono_all env f1).2.2.2.1 f2 inCall n invOpt body s res hle h

theorem evalWhile_mono {env : Env} {f1 f2 : Nat} {inCall : Bool} {cond inv measure : Expr}
    {body : Stmt} {s : State} {res : ExecResult}
    (hle : f1 ≤ f2) (h : evalWhile env f1 inCall cond inv measure body s = some res) :
    evalWhile env f2 inCall cond inv measure body s = some res :=
  (eval_mono_all env f1).2.2.2.2.1 f2 inCall cond inv measure body s res hle h

theorem evalStmt_mono {env : Env} {f1 f2 : Nat} {inCall : Bool} {st : Stmt}
    {s : State} {res : ExecResult}
    (hle : f1 ≤ f2) (h : evalStmt env f1 inCall st s = some res) :
    evalStmt env f2 inCall st s = some res :=
  (eval_mono_all env f1).2.2.2.2.2 f2 inCall st s res hle h

theorem obligation_holdsAt_mono {env : Env} {f1 f2 : Nat} {o : Obligation}
    (hle : f1 ≤ f2) (h : o.holdsAt env f1 = true) : o.holdsAt env f2 = true := by
  unfold Obligation.holdsAt at h ⊢
  cases he : evalExpr env f1 o.condition o.stateAt with
  | ok v obls =>
    cases v with
    | bool b =>
      cases b with
      | true =>
        have eq1 := evalExpr_mono hle (by rw [he]; intro hc; cases hc)
        rw [eq1, he]
      | false => simp [he] at h
    | _ => simp [he] at h
  | _ => simp [he] at h

theorem obls_all_mono {env : Env} {f1 f2 : Nat} {obls : List Obligation}
    (hle : f1 ≤ f2) (h : obls.all (Obligation.holdsAt env f1) = true) :
    obls.all (Obligation.holdsAt env f2) = true := by
  induction obls with
  | nil => rfl
  | cons o rest ih =>
    simp only [List.all_cons, Bool.and_eq_true] at h ⊢
    exact ⟨obligation_holdsAt_mono hle h.1, ih h.2⟩

theorem obls_append_all {env : Env} {f1 f2 : Nat} {xs ys : List Obligation}
    (hx : xs.all (Obligation.holdsAt env f1) = true)
    (hy : ys.all (Obligation.holdsAt env f2) = true) :
    (xs ++ ys).all (Obligation.holdsAt env (max f1 f2)) = true := by
  rw [List.all_append, Bool.and_eq_true]
  exact ⟨obls_all_mono (Nat.le_max_left f1 f2) hx, obls_all_mono (Nat.le_max_right f1 f2) hy⟩

def checkRepeatAux (evalInv : Option (State → Option (Option Val)))
    (runBody : State → Option (StmtStatus × State)) :
    Nat → State → Option (StmtStatus × State)
  | 0, s => some (.normal, s)
  | n + 1, s =>
    match runBody s with
    | none => none
    | some (.normal, s1) =>
      match evalInv with
      | none => checkRepeatAux evalInv runBody n s1
      | some fInv =>
        match fInv s1 with
        | some (some (.bool true)) => checkRepeatAux evalInv runBody n s1
        | _ => none
    | some (st, s1) => some (st, s1)

def checkWhileAux (evalCond evalInv evalMeasure : State → Option (Option Val))
    (runBody : State → Option (StmtStatus × State)) :
    Nat → State → Option (StmtStatus × State)
  | 0, s =>
    match evalCond s with
    | some (some (.bool false)) => some (.normal, s)
    | some none => some (.runtimeFail, s)
    | _ => none
  | rank + 1, s =>
    match evalCond s with
    | some (some (.bool false)) => some (.normal, s)
    | some none => some (.runtimeFail, s)
    | some (some (.bool true)) =>
      match evalMeasure s with
      | some (some (.num m)) =>
        if ¬ (m < 0) then
          if measureRank m ≤ rank + 1 then
            match runBody s with
            | none => none
            | some (.normal, s1) =>
              match evalInv s1 with
              | some (some (.bool true)) =>
                match evalMeasure s1 with
                | some (some (.num m')) =>
                  if decide (m' + 1 ≤ m) then
                    checkWhileAux evalCond evalInv evalMeasure runBody rank s1
                  else none
                | _ => none
              | _ => none
            | some (st, s1) => some (st, s1)
          else none
        else none
      | _ => none
    | _ => none

mutual
def checkExpr (env : Env) (callDepth : Nat) (e : Expr) (s : State) : Option (Option Val) :=
  match e with
  | .const v => some (some v)
  | .var x =>
    match s.getVar x with
    | some v => some (some v)
    | none => some none
  | .oldVar x =>
    match assocGet s.oldGlobals x with
    | some v => some (some v)
    | none => some none
  | .field target f =>
    match checkExpr env callDepth target s with
    | none => none
    | some none => some none
    | some (some (.thing tid)) =>
      match s.getField tid f with
      | some v => some (some v)
      | none => some none
    | some (some _) => some none
  | .oldField target f =>
    match checkExpr env callDepth target s with
    | none => none
    | some none => some none
    | some (some (.thing tid)) =>
      match s.getOldField tid f with
      | some v => some (some v)
      | none => some none
    | some (some _) => some none
  | .answer =>
    match s.answer with
    | some v => some (some v)
    | none => some none
  | .neg inner =>
    match checkExpr env callDepth inner s with
    | none => none
    | some none => some none
    | some (some (.num a)) => some (some (.num (-a)))
    | some (some _) => some none
  | .abs inner =>
    match checkExpr env callDepth inner s with
    | none => none
    | some none => some none
    | some (some (.num a)) => some (some (.num (if a < 0 then -a else a)))
    | some (some _) => some none
  | .bin op l r =>
    match checkExpr env callDepth l s with
    | none => none
    | some none => some none
    | some (some lv) =>
      match checkExpr env callDepth r s with
      | none => none
      | some none => some none
      | some (some rv) => some (evalBinOp op lv rv)
  | .cmp op l r =>
    match checkExpr env callDepth l s with
    | none => none
    | some none => some none
    | some (some lv) =>
      match checkExpr env callDepth r s with
      | none => none
      | some none => some none
      | some (some rv) => some ((evalCmpOp op lv rv).map Val.bool)
  | .not inner =>
    match checkExpr env callDepth inner s with
    | none => none
    | some none => some none
    | some (some (.bool b)) => some (some (.bool (!b)))
    | some (some _) => some none
  | .and l r =>
    match checkExpr env callDepth l s with
    | none => none
    | some none => some none
    | some (some (.bool false)) => some (some (.bool false))
    | some (some (.bool true)) =>
      match checkExpr env callDepth r s with
      | none => none
      | some none => some none
      | some (some (.bool b)) => some (some (.bool b))
      | some (some _) => some none
    | some (some _) => some none
  | .or l r =>
    match checkExpr env callDepth l s with
    | none => none
    | some none => some none
    | some (some (.bool true)) => some (some (.bool true))
    | some (some (.bool false)) =>
      match checkExpr env callDepth r s with
      | none => none
      | some none => some none
      | some (some (.bool b)) => some (some (.bool b))
      | some (some _) => some none
    | some (some _) => some none
  | .workout name args =>
    match callDepth with
    | 0 => none
    | d + 1 =>
      match env.findWorkout name with
      | none => some none
      | some w =>
        match checkExprList env (d + 1) args s with
        | none => none
        | some none => some none
        | some (some argVals) =>
          match bindParams w.params argVals with
          | none => some none
          | some bound =>
            let sCallee : State := { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
            match checkExpr env d w.pre sCallee with
            | some (some (.bool true)) =>
              match checkStmt env d true w.body sCallee with
              | none => none
              | some (.runtimeFail, _) => some none
              | some (.returned (some v), sAfter) =>
                let sEnd : State := { sAfter with answer := some v }
                match checkExpr env d w.post sEnd with
                | some (some (.bool true)) => some (some v)
                | _ => none
              | some (.preFailed, _) => none
              | some (_, _) => some none
            | _ => none
termination_by (callDepth, sizeOf e)

def checkExprList (env : Env) (callDepth : Nat) (es : List Expr) (s : State) : Option (Option (List Val)) :=
  match es with
  | [] => some (some [])
  | e :: rest =>
    match checkExpr env callDepth e s with
    | none => none
    | some none => some none
    | some (some v) =>
      match checkExprList env callDepth rest s with
      | none => none
      | some none => some none
      | some (some vs) => some (some (v :: vs))
termination_by (callDepth, sizeOf es)

def checkFields (env : Env) (callDepth : Nat) (fs : List (Name × Expr)) (s : State) : Option (Option (List (Name × Val))) :=
  match fs with
  | [] => some (some [])
  | (k, e) :: rest =>
    match checkExpr env callDepth e s with
    | none => none
    | some none => some none
    | some (some v) =>
      match checkFields env callDepth rest s with
      | none => none
      | some none => some none
      | some (some kvs) => some (some ((k, v) :: kvs))
termination_by (callDepth, sizeOf fs)

def checkStmt (env : Env) (callDepth : Nat) (inCall : Bool) (st : Stmt) (s : State) : Option (StmtStatus × State) :=
  match st with
  | .skip => some (.normal, s)
  | .assignVar x e isLet =>
    match checkExpr env callDepth e s with
    | none => none
    | some none => some (.runtimeFail, s)
    | some (some v) => some (.normal, s.setVar x v isLet inCall)
  | .assignField target f e =>
    match checkExpr env callDepth target s with
    | none => none
    | some none => some (.runtimeFail, s)
    | some (some (.thing tid)) =>
      match checkExpr env callDepth e s with
      | none => none
      | some none => some (.runtimeFail, s)
      | some (some v) =>
        match s.setField tid f v with
        | some s' => some (.normal, s')
        | none => some (.runtimeFail, s)
    | some (some _) => some (.runtimeFail, s)
  | .createThing tid fs =>
    match checkFields env callDepth fs s with
    | none => none
    | some none => some (.runtimeFail, s)
    | some (some kvs) => some (.normal, s.createThing tid kvs)
  | .seq s1 s2 =>
    match checkStmt env callDepth inCall s1 s with
    | none => none
    | some (.normal, s1') => checkStmt env callDepth inCall s2 s1'
    | some (st1, s1') => some (st1, s1')
  | .ifElse cond yesB noB =>
    match checkExpr env callDepth cond s with
    | none => none
    | some none => some (.runtimeFail, s)
    | some (some (.bool true)) => checkStmt env callDepth inCall yesB s
    | some (some (.bool false)) => checkStmt env callDepth inCall noB s
    | some (some _) => some (.runtimeFail, s)
  | .repeatN countExpr invOpt body =>
    match checkExpr env callDepth countExpr s with
    | none => none
    | some none => some (.runtimeFail, s)
    | some (some (.num r)) =>
      if r.den == 1 && decide (0 ≤ r.num) then
        match invOpt with
        | none =>
          checkRepeatAux none (fun st' => checkStmt env callDepth inCall body st') r.num.toNat s
        | some inv =>
          match checkExpr env callDepth inv s with
          | some (some (.bool true)) =>
            checkRepeatAux (some (fun st' => checkExpr env callDepth inv st'))
              (fun st' => checkStmt env callDepth inCall body st') r.num.toNat s
          | _ => none
      else
        some (.runtimeFail, s)
    | some (some _) => some (.runtimeFail, s)
  | .whileLoop cond inv measure body =>
    match checkExpr env callDepth inv s with
    | some (some (.bool true)) =>
      match checkExpr env callDepth cond s with
      | some (some (.bool false)) => some (.normal, s)
      | some none => some (.runtimeFail, s)
      | some (some (.bool true)) =>
        match checkExpr env callDepth measure s with
        | some (some (.num m)) =>
          if ¬ (m < 0) then
            checkWhileAux
              (fun st' => checkExpr env callDepth cond st')
              (fun st' => checkExpr env callDepth inv st')
              (fun st' => checkExpr env callDepth measure st')
              (fun st' => checkStmt env callDepth inCall body st')
              (measureRank m) s
          else none
        | _ => none
      | _ => none
    | _ => none
  | .callVerb name args retVarOpt isLet =>
    match callDepth with
    | 0 => none
    | d + 1 =>
      match env.findVerb name with
      | none => some (.runtimeFail, s)
      | some vdef =>
        match checkExprList env (d + 1) args s with
        | none => none
        | some none => some (.runtimeFail, s)
        | some (some argVals) =>
          match bindParams vdef.params argVals with
          | none => some (.runtimeFail, s)
          | some bound =>
            let sCallee : State := { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
            match checkExpr env d vdef.pre sCallee with
            | some (some (.bool true)) =>
              match checkStmt env d true vdef.body sCallee with
              | none => none
              | some (.preFailed, _) => none
              | some (.runtimeFail, sAfter) =>
                let sFail : State := { sAfter with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap }
                some (.runtimeFail, sFail)
              | some (.normal, sAfter) =>
                if vdef.returnsValue then
                  some (.runtimeFail, { sAfter with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap })
                else
                  let sEnd : State := { sAfter with answer := none }
                  match checkExpr env d vdef.post sEnd with
                  | some (some (.bool true)) =>
                    let sBack : State := { sAfter with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap }
                    some (.normal, sBack)
                  | _ => none
              | some (.returned retVal, sAfter) =>
                if vdef.returnsValue && retVal.isNone then
                  some (.runtimeFail, { sAfter with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap })
                else
                  let sEnd : State := { sAfter with answer := retVal }
                  match checkExpr env d vdef.post sEnd with
                  | some (some (.bool true)) =>
                    let sBack0 : State := { sAfter with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap }
                    let sBack := match retVarOpt, retVal with
                      | some x, some v => sBack0.setVar x v isLet inCall
                      | _, _ => sBack0
                    some (.normal, sBack)
                  | _ => none
            | _ => none
  | .returnVal eOpt =>
    match eOpt with
    | none => some (.returned none, s)
    | some e =>
      match checkExpr env callDepth e s with
      | none => none
      | some none => some (.runtimeFail, s)
      | some (some v) => some (.returned (some v), s)
  | .tryCatch body handler =>
    match checkStmt env callDepth inCall body s with
    | none => none
    | some (.runtimeFail, _) => checkStmt env callDepth inCall handler s
    | some (st1, s1') => some (st1, s1')
  | .fail => some (.runtimeFail, s)
  | .promise cond =>
    match checkExpr env callDepth cond s with
    | some (some (.bool true)) => some (.normal, s)
    | _ => none
termination_by (callDepth, sizeOf st)
end

def checkProgram (prog : Program) (initial : State) : Bool :=
  (checkStmt prog.env (prog.env.verbs.length + prog.env.workouts.length + 2) false prog.main initial).isSome

def ExprSound (env : Env) (e : Expr) (s : State) (r : Option Val) : Prop :=
  match r with
  | some v =>
    ∃ fuel obls,
      evalExpr env fuel e s = .ok v obls ∧
      obls.all (Obligation.holdsAt env fuel) = true
  | none =>
    ∃ fuel obls,
      evalExpr env fuel e s = .runtimeFail obls ∧
      obls.all (Obligation.holdsAt env fuel) = true

def ExprListSound (env : Env) (es : List Expr) (s : State) (r : Option (List Val)) : Prop :=
  match r with
  | some vs =>
    ∃ fuel obls,
      evalExprList env fuel es s = .ok vs obls ∧
      obls.all (Obligation.holdsAt env fuel) = true
  | none =>
    ∃ fuel obls,
      evalExprList env fuel es s = .runtimeFail obls ∧
      obls.all (Obligation.holdsAt env fuel) = true

def FieldsSound (env : Env) (fs : List (Name × Expr)) (s : State) (r : Option (List (Name × Val))) : Prop :=
  match r with
  | some kvs =>
    ∃ fuel obls,
      evalFields env fuel fs s = .ok kvs obls ∧
      obls.all (Obligation.holdsAt env fuel) = true
  | none =>
    ∃ fuel obls,
      evalFields env fuel fs s = .runtimeFail obls ∧
      obls.all (Obligation.holdsAt env fuel) = true

def StmtSound (env : Env) (inCall : Bool) (st : Stmt) (s : State) (status : StmtStatus) (s' : State) : Prop :=
  status ≠ .preFailed ∧
  ∃ fuel obls,
    evalStmt env fuel inCall st s = some ⟨status, s', obls⟩ ∧
    obls.all (Obligation.holdsAt env fuel) = true

theorem checkRepeatAux_sound (env : Env) (inCall : Bool) (invOpt : Option Expr) (body : Stmt)
    (evalInv : Option (State → Option (Option Val)))
    (runBody : State → Option (StmtStatus × State))
    (hInvMatch : match invOpt, evalInv with
      | none, none => True
      | some inv, some fInv => ∀ s r, fInv s = some r → ExprSound env inv s r
      | _, _ => False)
    (hBody : ∀ s st s', runBody s = some (st, s') → StmtSound env inCall body s st s') :
    ∀ n s st s', checkRepeatAux evalInv runBody n s = some (st, s') →
      st ≠ .preFailed ∧
      ∃ fuel obls,
        evalRepeat env fuel inCall n invOpt body s = some ⟨st, s', obls⟩ ∧
        obls.all (Obligation.holdsAt env fuel) = true := by
  intro n
  induction n with
  | zero =>
    intro s st s' h
    simp only [checkRepeatAux, Option.some.injEq, Prod.mk.injEq] at h
    rcases h with ⟨rfl, rfl⟩
    refine ⟨(by intro hc; cases hc), 1, [], ?_, rfl⟩
    rfl
  | succ k ih =>
    intro s st s' h
    simp only [checkRepeatAux] at h
    cases hb : runBody s with
    | none => simp [hb] at h
    | some pair =>
      rcases pair with ⟨st1, s1⟩
      simp only [hb] at h
      have hSound1 := hBody s st1 s1 hb
      rcases hSound1 with ⟨hne1, f1, obls1, hev1, hobls1⟩
      cases st1 with
      | normal =>
        cases invOpt with
        | none =>
          cases evalInv with
          | some _ => cases hInvMatch
          | none =>
            simp only at h
            rcases ih s1 st s' h with ⟨hne2, f2, obls2, hev2, hobls2⟩
            refine ⟨hne2, max f1 f2 + 1, obls1 ++ [] ++ obls2, ?_, ?_⟩
            · simp only [evalRepeat]
              simp only [evalStmt_mono (Nat.le_max_left f1 f2) hev1, evalRepeat_mono (Nat.le_max_right f1 f2) hev2]
            · simp only [List.append_nil]
              exact obls_all_mono (Nat.le_succ _) (obls_append_all hobls1 hobls2)
        | some inv =>
          cases evalInv with
          | none => cases hInvMatch
          | some fInv =>
            simp only at h
            cases hi : fInv s1 with
            | none => simp [hi] at h
            | some rv =>
              simp only [hi] at h
              cases rv with
              | none => simp at h
              | some v =>
                cases v with
                | bool b =>
                  cases b with
                  | false => simp at h
                  | true =>
                    simp only at h
                    rcases hInvMatch s1 (some (.bool true)) hi with ⟨fi, oblsI, hevI, _⟩
                    rcases ih s1 st s' h with ⟨hne2, f2, obls2, hev2, hobls2⟩
                    let fm := max (max f1 fi) f2
                    refine ⟨hne2, fm + 1, obls1 ++ [⟨inv, s1⟩] ++ obls2, ?_, ?_⟩
                    · simp only [evalRepeat]
                      have hle1 : f1 ≤ fm := Nat.le_trans (Nat.le_max_left f1 fi) (Nat.le_max_left _ f2)
                      have hle2 : f2 ≤ fm := Nat.le_max_right _ f2
                      simp only [evalStmt_mono hle1 hev1, evalRepeat_mono hle2 hev2]
                    · have hle1 : f1 ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left f1 fi) (Nat.le_max_left _ f2)) (Nat.le_succ _)
                      have hlei : fi ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right f1 fi) (Nat.le_max_left _ f2)) (Nat.le_succ _)
                      have hle2 : f2 ≤ fm + 1 := Nat.le_trans (Nat.le_max_right _ f2) (Nat.le_succ _)
                      have ho1 := obls_all_mono hle1 hobls1
                      have ho2 := obls_all_mono hle2 hobls2
                      have hoi : Obligation.holdsAt env (fm + 1) ⟨inv, s1⟩ = true := by
                        unfold Obligation.holdsAt
                        rw [evalExpr_mono hlei (by rw [hevI]; intro hc; cases hc), hevI]
                      simp [List.all_append, ho1, hoi, ho2]
                | _ => simp at h
      | _ =>
        simp only [Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        refine ⟨hne1, f1 + 1, obls1, ?_, obls_all_mono (Nat.le_succ f1) hobls1⟩
        simp only [evalRepeat]
        rw [hev1]

theorem checkWhileAux_sound (env : Env) (inCall : Bool) (cond inv measure : Expr) (body : Stmt)
    (evalCond evalInv evalMeasure : State → Option (Option Val))
    (runBody : State → Option (StmtStatus × State))
    (hCond : ∀ s r, evalCond s = some r → ExprSound env cond s r)
    (hInv : ∀ s r, evalInv s = some r → ExprSound env inv s r)
    (hBody : ∀ s st s', runBody s = some (st, s') → StmtSound env inCall body s st s') :
    ∀ rank s st s', checkWhileAux evalCond evalInv evalMeasure runBody rank s = some (st, s') →
      st ≠ .preFailed ∧
      ∃ fuel obls,
        evalWhile env fuel inCall cond inv measure body s = some ⟨st, s', obls⟩ ∧
        obls.all (Obligation.holdsAt env fuel) = true := by
  intro rank
  induction rank with
  | zero =>
    intro s st s' h
    simp only [checkWhileAux] at h
    cases hc : evalCond s with
    | none => simp [hc] at h
    | some rv =>
      simp only [hc] at h
      cases rv with
      | none =>
        simp only [Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        rcases hCond s none hc with ⟨fc, oblsC, hevC, hoblsC⟩
        refine ⟨(by intro hx; cases hx), fc + 1, oblsC, ?_, obls_all_mono (Nat.le_succ fc) hoblsC⟩
        simp only [evalWhile, hevC]
      | some v =>
        cases v with
        | bool b =>
          cases b with
          | false =>
            simp only [Option.some.injEq, Prod.mk.injEq] at h
            rcases h with ⟨rfl, rfl⟩
            rcases hCond s (some (.bool false)) hc with ⟨fc, oblsC, hevC, hoblsC⟩
            refine ⟨(by intro hx; cases hx), fc + 1, oblsC, ?_, obls_all_mono (Nat.le_succ fc) hoblsC⟩
            simp only [evalWhile, hevC]
          | true => simp at h
        | _ => simp at h
  | succ k ih =>
    intro s st s' h
    simp only [checkWhileAux] at h
    cases hc : evalCond s with
    | none => simp [hc] at h
    | some rv =>
      simp only [hc] at h
      cases rv with
      | none =>
        simp only [Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        rcases hCond s none hc with ⟨fc, oblsC, hevC, hoblsC⟩
        refine ⟨(by intro hx; cases hx), fc + 1, oblsC, ?_, obls_all_mono (Nat.le_succ fc) hoblsC⟩
        simp only [evalWhile, hevC]
      | some v =>
        cases v with
        | bool b =>
          cases b with
          | false =>
            simp only [Option.some.injEq, Prod.mk.injEq] at h
            rcases h with ⟨rfl, rfl⟩
            rcases hCond s (some (.bool false)) hc with ⟨fc, oblsC, hevC, hoblsC⟩
            refine ⟨(by intro hx; cases hx), fc + 1, oblsC, ?_, obls_all_mono (Nat.le_succ fc) hoblsC⟩
            simp only [evalWhile, hevC]
          | true =>
            rcases hCond s (some (.bool true)) hc with ⟨fc, oblsC, hevC, hoblsC⟩
            simp only at h
            cases hm : evalMeasure s with
            | none => simp [hm] at h
            | some mv =>
              simp only [hm] at h
              cases mv with
              | none => simp at h
              | some vM =>
                cases vM with
                | num m =>
                  simp only at h
                  split at h
                  · split at h
                    · cases hb : runBody s with
                      | none => simp [hb] at h
                      | some pair =>
                        rcases pair with ⟨st1, s1⟩
                        simp only [hb] at h
                        rcases hBody s st1 s1 hb with ⟨hne1, fb, oblsB, hevB, hoblsB⟩
                        cases st1 with
                        | normal =>
                          simp only at h
                          cases hi : evalInv s1 with
                          | none => simp [hi] at h
                          | some iv =>
                            simp only [hi] at h
                            cases iv with
                            | none => simp at h
                            | some vI =>
                              cases vI with
                              | bool bI =>
                                cases bI with
                                | false => simp at h
                                | true =>
                                  simp only at h
                                  rcases hInv s1 (some (.bool true)) hi with ⟨fi, _, hevI, _⟩
                                  cases hm' : evalMeasure s1 with
                                  | none => simp [hm'] at h
                                  | some mv' =>
                                    simp only [hm'] at h
                                    cases mv' with
                                    | none => simp at h
                                    | some vM' =>
                                      cases vM' with
                                      | num m' =>
                                        simp only at h
                                        split at h
                                        · rcases ih s1 st s' h with ⟨hne2, fw, oblsW, hevW, hoblsW⟩
                                          let fm := max (max fc fb) (max fi fw)
                                          refine ⟨hne2, fm + 1, oblsC ++ oblsB ++ [⟨inv, s1⟩] ++ oblsW, ?_, ?_⟩
                                          · have hlc : fc ≤ fm := Nat.le_trans (Nat.le_max_left fc fb) (Nat.le_max_left _ _)
                                            have hlb : fb ≤ fm := Nat.le_trans (Nat.le_max_right fc fb) (Nat.le_max_left _ _)
                                            have hlw : fw ≤ fm := Nat.le_trans (Nat.le_max_right fi fw) (Nat.le_max_right _ _)
                                            simp only [evalWhile]
                                            simp only [evalExpr_mono hlc (by rw [hevC]; intro hx; cases hx), hevC, evalStmt_mono hlb hevB, evalWhile_mono hlw hevW]
                                          · have hlc : fc ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fc fb) (Nat.le_max_left _ _)) (Nat.le_succ _)
                                            have hlb : fb ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fc fb) (Nat.le_max_left _ _)) (Nat.le_succ _)
                                            have hli : fi ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fi fw) (Nat.le_max_right _ _)) (Nat.le_succ _)
                                            have hlw : fw ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fi fw) (Nat.le_max_right _ _)) (Nat.le_succ _)
                                            have hoc := obls_all_mono hlc hoblsC
                                            have hob := obls_all_mono hlb hoblsB
                                            have how := obls_all_mono hlw hoblsW
                                            have hoi : Obligation.holdsAt env (fm + 1) ⟨inv, s1⟩ = true := by
                                              unfold Obligation.holdsAt
                                              rw [evalExpr_mono hli (by rw [hevI]; intro hx; cases hx), hevI]
                                            simp [List.all_append, hoc, hob, hoi, how]
                                        · simp at h
                                      | _ => simp at h
                              | _ => simp at h
                        | _ =>
                          simp only [Option.some.injEq, Prod.mk.injEq] at h
                          rcases h with ⟨rfl, rfl⟩
                          let fm := max fc fb
                          refine ⟨hne1, fm + 1, oblsC ++ oblsB, ?_, ?_⟩
                          · simp only [evalWhile]
                            dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fc fb) (by rw [hevC]; intro hx; cases hx), hevC, evalStmt_mono (Nat.le_max_right fc fb) hevB]
                          · exact obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsC hoblsB)
                    · simp at h
                  · simp at h
                | _ => simp at h
        | _ => simp at h

theorem checkExpr_sound_step (env : Env) (callDepth : Nat)
    (ihPrevE : ∀ e s r, callDepth > 0 → checkExpr env (callDepth - 1) e s = some r → ExprSound env e s r)
    (ihPrevS : ∀ inCall st s status s', callDepth > 0 →
      checkStmt env (callDepth - 1) inCall st s = some (status, s') →
      StmtSound env inCall st s status s') :
    (∀ e s r, checkExpr env callDepth e s = some r → ExprSound env e s r) ∧
    (∀ es s r, checkExprList env callDepth es s = some r → ExprListSound env es s r) ∧
    (∀ fs s r, checkFields env callDepth fs s = some r → FieldsSound env fs s r) := by
  have hEBound : ∀ sz e, sizeOf e ≤ sz → ∀ s r, checkExpr env callDepth e s = some r → ExprSound env e s r := by
    intro sz
    induction sz with
    | zero =>
      intro e hsz
      cases e <;> simp at hsz
    | succ n ihSz =>
      intro e hsz
      cases e with
    | const v =>
      intro s r h
      simp only [checkExpr, Option.some.injEq] at h
      subst h
      exact ⟨1, [], rfl, rfl⟩
    | var x =>
      intro s r h
      simp only [checkExpr] at h
      cases hg : s.getVar x with
      | some v =>
        simp only [hg, Option.some.injEq] at h; subst h
        exact ⟨1, [], by simp [evalExpr, hg], rfl⟩
      | none =>
        simp only [hg, Option.some.injEq] at h; subst h
        exact ⟨1, [], by simp [evalExpr, hg], rfl⟩
    | oldVar x =>
      intro s r h
      simp only [checkExpr] at h
      cases hg : assocGet s.oldGlobals x with
      | some v =>
        simp only [hg, Option.some.injEq] at h; subst h
        exact ⟨1, [], by simp [evalExpr, hg], rfl⟩
      | none =>
        simp only [hg, Option.some.injEq] at h; subst h
        exact ⟨1, [], by simp [evalExpr, hg], rfl⟩
    | answer =>
      intro s r h
      simp only [checkExpr] at h
      cases hg : s.answer with
      | some v =>
        simp only [hg, Option.some.injEq] at h; subst h
        exact ⟨1, [], by simp [evalExpr, hg], rfl⟩
      | none =>
        simp only [hg, Option.some.injEq] at h; subst h
        exact ⟨1, [], by simp [evalExpr, hg], rfl⟩
    | field target f =>
      have ihT : ∀ s r, checkExpr env callDepth target s = some r → ExprSound env target s r :=
        ihSz target (by simp at hsz; omega)
      intro s r h
      simp only [checkExpr] at h
      cases ht : checkExpr env callDepth target s with
      | none => simp [ht] at h
      | some tv =>
        simp only [ht] at h
        cases tv with
        | none =>
          simp only [Option.some.injEq] at h; subst h
          rcases ihT s none ht with ⟨ft, oblsT, hevT, hoblsT⟩
          exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
        | some v =>
          rcases ihT s (some v) ht with ⟨ft, oblsT, hevT, hoblsT⟩
          cases v with
          | thing tid =>
            simp only at h
            cases hf : s.getField tid f with
            | some fv =>
              simp only [hf, Option.some.injEq] at h; subst h
              exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT, hf], obls_all_mono (Nat.le_succ _) hoblsT⟩
            | none =>
              simp only [hf, Option.some.injEq] at h; subst h
              exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT, hf], obls_all_mono (Nat.le_succ _) hoblsT⟩
          | _ =>
            simp only [Option.some.injEq] at h; subst h
            exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
    | oldField target f =>
      have ihT : ∀ s r, checkExpr env callDepth target s = some r → ExprSound env target s r :=
        ihSz target (by simp at hsz; omega)
      intro s r h
      simp only [checkExpr] at h
      cases ht : checkExpr env callDepth target s with
      | none => simp [ht] at h
      | some tv =>
        simp only [ht] at h
        cases tv with
        | none =>
          simp only [Option.some.injEq] at h; subst h
          rcases ihT s none ht with ⟨ft, oblsT, hevT, hoblsT⟩
          exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
        | some v =>
          rcases ihT s (some v) ht with ⟨ft, oblsT, hevT, hoblsT⟩
          cases v with
          | thing tid =>
            simp only at h
            cases hf : s.getOldField tid f with
            | some fv =>
              simp only [hf, Option.some.injEq] at h; subst h
              exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT, hf], obls_all_mono (Nat.le_succ _) hoblsT⟩
            | none =>
              simp only [hf, Option.some.injEq] at h; subst h
              exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT, hf], obls_all_mono (Nat.le_succ _) hoblsT⟩
          | _ =>
            simp only [Option.some.injEq] at h; subst h
            exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
    | neg inner =>
      have ihI : ∀ s r, checkExpr env callDepth inner s = some r → ExprSound env inner s r :=
        ihSz inner (by simp at hsz; omega)
      intro s r h
      simp only [checkExpr] at h
      cases ht : checkExpr env callDepth inner s with
      | none => simp [ht] at h
      | some tv =>
        simp only [ht] at h
        cases tv with
        | none =>
          simp only [Option.some.injEq] at h; subst h
          rcases ihI s none ht with ⟨ft, oblsT, hevT, hoblsT⟩
          exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
        | some v =>
          rcases ihI s (some v) ht with ⟨ft, oblsT, hevT, hoblsT⟩
          cases v with
          | num a =>
            simp only [Option.some.injEq] at h; subst h
            exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
          | _ =>
            simp only [Option.some.injEq] at h; subst h
            exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
    | abs inner =>
      have ihI : ∀ s r, checkExpr env callDepth inner s = some r → ExprSound env inner s r :=
        ihSz inner (by simp at hsz; omega)
      intro s r h
      simp only [checkExpr] at h
      cases ht : checkExpr env callDepth inner s with
      | none => simp [ht] at h
      | some tv =>
        simp only [ht] at h
        cases tv with
        | none =>
          simp only [Option.some.injEq] at h; subst h
          rcases ihI s none ht with ⟨ft, oblsT, hevT, hoblsT⟩
          exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
        | some v =>
          rcases ihI s (some v) ht with ⟨ft, oblsT, hevT, hoblsT⟩
          cases v with
          | num a =>
            simp only [Option.some.injEq] at h; subst h
            exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
          | _ =>
            simp only [Option.some.injEq] at h; subst h
            exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
    | not inner =>
      have ihI : ∀ s r, checkExpr env callDepth inner s = some r → ExprSound env inner s r :=
        ihSz inner (by simp at hsz; omega)
      intro s r h
      simp only [checkExpr] at h
      cases ht : checkExpr env callDepth inner s with
      | none => simp [ht] at h
      | some tv =>
        simp only [ht] at h
        cases tv with
        | none =>
          simp only [Option.some.injEq] at h; subst h
          rcases ihI s none ht with ⟨ft, oblsT, hevT, hoblsT⟩
          exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
        | some v =>
          rcases ihI s (some v) ht with ⟨ft, oblsT, hevT, hoblsT⟩
          cases v with
          | bool b =>
            simp only [Option.some.injEq] at h; subst h
            exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
          | _ =>
            simp only [Option.some.injEq] at h; subst h
            exact ⟨ft + 1, oblsT, by simp [evalExpr, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
    | bin op l r =>
      have ihL : ∀ s r, checkExpr env callDepth l s = some r → ExprSound env l s r :=
        ihSz l (by simp at hsz; omega)
      have ihR : ∀ s r', checkExpr env callDepth r s = some r' → ExprSound env r s r' :=
        ihSz r (by simp at hsz; omega)
      intro s res h
      simp only [checkExpr] at h
      cases hl : checkExpr env callDepth l s with
      | none => simp [hl] at h
      | some lvOpt =>
        simp only [hl] at h
        cases lvOpt with
        | none =>
          simp only [Option.some.injEq] at h; subst h
          rcases ihL s none hl with ⟨fl, oblsL, hevL, hoblsL⟩
          exact ⟨fl + 1, oblsL, by simp [evalExpr, hevL], obls_all_mono (Nat.le_succ _) hoblsL⟩
        | some lv =>
          rcases ihL s (some lv) hl with ⟨fl, oblsL, hevL, hoblsL⟩
          cases hr : checkExpr env callDepth r s with
          | none => simp [hr] at h
          | some rvOpt =>
            simp only [hr] at h
            cases rvOpt with
            | none =>
              simp only [Option.some.injEq] at h; subst h
              rcases ihR s none hr with ⟨fr, oblsR, hevR, hoblsR⟩
              let fm := max fl fr
              refine ⟨fm + 1, oblsL ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsL hoblsR)⟩
              simp only [evalExpr]
              dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fl fr) (by rw [hevL]; intro hx; cases hx), hevL, evalExpr_mono (Nat.le_max_right fl fr) (by rw [hevR]; intro hx; cases hx), hevR]
            | some rv =>
              simp only [Option.some.injEq] at h; subst h
              rcases ihR s (some rv) hr with ⟨fr, oblsR, hevR, hoblsR⟩
              let fm := max fl fr
              cases hop : evalBinOp op lv rv with
              | some out =>
                refine ⟨fm + 1, oblsL ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsL hoblsR)⟩
                simp only [evalExpr]
                dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fl fr) (by rw [hevL]; intro hx; cases hx), hevL, evalExpr_mono (Nat.le_max_right fl fr) (by rw [hevR]; intro hx; cases hx), hevR]
                simp [hop]
              | none =>
                refine ⟨fm + 1, oblsL ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsL hoblsR)⟩
                simp only [evalExpr]
                dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fl fr) (by rw [hevL]; intro hx; cases hx), hevL, evalExpr_mono (Nat.le_max_right fl fr) (by rw [hevR]; intro hx; cases hx), hevR]
                simp [hop]
    | cmp op l r =>
      have ihL : ∀ s r, checkExpr env callDepth l s = some r → ExprSound env l s r :=
        ihSz l (by simp at hsz; omega)
      have ihR : ∀ s r', checkExpr env callDepth r s = some r' → ExprSound env r s r' :=
        ihSz r (by simp at hsz; omega)
      intro s res h
      simp only [checkExpr] at h
      cases hl : checkExpr env callDepth l s with
      | none => simp [hl] at h
      | some lvOpt =>
        simp only [hl] at h
        cases lvOpt with
        | none =>
          simp only [Option.some.injEq] at h; subst h
          rcases ihL s none hl with ⟨fl, oblsL, hevL, hoblsL⟩
          exact ⟨fl + 1, oblsL, by simp [evalExpr, hevL], obls_all_mono (Nat.le_succ _) hoblsL⟩
        | some lv =>
          rcases ihL s (some lv) hl with ⟨fl, oblsL, hevL, hoblsL⟩
          cases hr : checkExpr env callDepth r s with
          | none => simp [hr] at h
          | some rvOpt =>
            simp only [hr] at h
            cases rvOpt with
            | none =>
              simp only [Option.some.injEq] at h; subst h
              rcases ihR s none hr with ⟨fr, oblsR, hevR, hoblsR⟩
              let fm := max fl fr
              refine ⟨fm + 1, oblsL ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsL hoblsR)⟩
              simp only [evalExpr]
              dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fl fr) (by rw [hevL]; intro hx; cases hx), hevL, evalExpr_mono (Nat.le_max_right fl fr) (by rw [hevR]; intro hx; cases hx), hevR]
            | some rv =>
              simp only [Option.some.injEq] at h; subst h
              rcases ihR s (some rv) hr with ⟨fr, oblsR, hevR, hoblsR⟩
              let fm := max fl fr
              cases hop : evalCmpOp op lv rv with
              | some b =>
                refine ⟨fm + 1, oblsL ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsL hoblsR)⟩
                simp only [evalExpr]
                dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fl fr) (by rw [hevL]; intro hx; cases hx), hevL, evalExpr_mono (Nat.le_max_right fl fr) (by rw [hevR]; intro hx; cases hx), hevR]
                simp [hop]
              | none =>
                refine ⟨fm + 1, oblsL ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsL hoblsR)⟩
                simp only [evalExpr]
                dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fl fr) (by rw [hevL]; intro hx; cases hx), hevL, evalExpr_mono (Nat.le_max_right fl fr) (by rw [hevR]; intro hx; cases hx), hevR]
                simp [hop]
    | and l r =>
      have ihL : ∀ s r, checkExpr env callDepth l s = some r → ExprSound env l s r :=
        ihSz l (by simp at hsz; omega)
      have ihR : ∀ s r', checkExpr env callDepth r s = some r' → ExprSound env r s r' :=
        ihSz r (by simp at hsz; omega)
      intro s res h
      simp only [checkExpr] at h
      cases hl : checkExpr env callDepth l s with
      | none => simp [hl] at h
      | some lvOpt =>
        simp only [hl] at h
        cases lvOpt with
        | none =>
          simp only [Option.some.injEq] at h; subst h
          rcases ihL s none hl with ⟨fl, oblsL, hevL, hoblsL⟩
          exact ⟨fl + 1, oblsL, by simp [evalExpr, hevL], obls_all_mono (Nat.le_succ _) hoblsL⟩
        | some lv =>
          rcases ihL s (some lv) hl with ⟨fl, oblsL, hevL, hoblsL⟩
          cases lv with
          | bool bL =>
            cases bL with
            | false =>
              simp only [Option.some.injEq] at h; subst h
              exact ⟨fl + 1, oblsL, by simp [evalExpr, hevL], obls_all_mono (Nat.le_succ _) hoblsL⟩
            | true =>
              simp only at h
              cases hr : checkExpr env callDepth r s with
              | none => simp [hr] at h
              | some rvOpt =>
                simp only [hr] at h
                cases rvOpt with
                | none =>
                  simp only [Option.some.injEq] at h; subst h
                  rcases ihR s none hr with ⟨fr, oblsR, hevR, hoblsR⟩
                  let fm := max fl fr
                  refine ⟨fm + 1, oblsL ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsL hoblsR)⟩
                  simp only [evalExpr]
                  dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fl fr) (by rw [hevL]; intro hx; cases hx), hevL, evalExpr_mono (Nat.le_max_right fl fr) (by rw [hevR]; intro hx; cases hx), hevR]
                | some rv =>
                  rcases ihR s (some rv) hr with ⟨fr, oblsR, hevR, hoblsR⟩
                  let fm := max fl fr
                  cases rv with
                  | bool bR =>
                    simp only [Option.some.injEq] at h; subst h
                    refine ⟨fm + 1, oblsL ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsL hoblsR)⟩
                    simp only [evalExpr]
                    dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fl fr) (by rw [hevL]; intro hx; cases hx), hevL, evalExpr_mono (Nat.le_max_right fl fr) (by rw [hevR]; intro hx; cases hx), hevR]
                  | _ =>
                    simp only [Option.some.injEq] at h; subst h
                    refine ⟨fm + 1, oblsL ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsL hoblsR)⟩
                    simp only [evalExpr]
                    dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fl fr) (by rw [hevL]; intro hx; cases hx), hevL, evalExpr_mono (Nat.le_max_right fl fr) (by rw [hevR]; intro hx; cases hx), hevR]
          | _ =>
            simp only [Option.some.injEq] at h; subst h
            exact ⟨fl + 1, oblsL, by simp [evalExpr, hevL], obls_all_mono (Nat.le_succ _) hoblsL⟩
    | or l r =>
      have ihL : ∀ s r, checkExpr env callDepth l s = some r → ExprSound env l s r :=
        ihSz l (by simp at hsz; omega)
      have ihR : ∀ s r', checkExpr env callDepth r s = some r' → ExprSound env r s r' :=
        ihSz r (by simp at hsz; omega)
      intro s res h
      simp only [checkExpr] at h
      cases hl : checkExpr env callDepth l s with
      | none => simp [hl] at h
      | some lvOpt =>
        simp only [hl] at h
        cases lvOpt with
        | none =>
          simp only [Option.some.injEq] at h; subst h
          rcases ihL s none hl with ⟨fl, oblsL, hevL, hoblsL⟩
          exact ⟨fl + 1, oblsL, by simp [evalExpr, hevL], obls_all_mono (Nat.le_succ _) hoblsL⟩
        | some lv =>
          rcases ihL s (some lv) hl with ⟨fl, oblsL, hevL, hoblsL⟩
          cases lv with
          | bool bL =>
            cases bL with
            | true =>
              simp only [Option.some.injEq] at h; subst h
              exact ⟨fl + 1, oblsL, by simp [evalExpr, hevL], obls_all_mono (Nat.le_succ _) hoblsL⟩
            | false =>
              simp only at h
              cases hr : checkExpr env callDepth r s with
              | none => simp [hr] at h
              | some rvOpt =>
                simp only [hr] at h
                cases rvOpt with
                | none =>
                  simp only [Option.some.injEq] at h; subst h
                  rcases ihR s none hr with ⟨fr, oblsR, hevR, hoblsR⟩
                  let fm := max fl fr
                  refine ⟨fm + 1, oblsL ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsL hoblsR)⟩
                  simp only [evalExpr]
                  dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fl fr) (by rw [hevL]; intro hx; cases hx), hevL, evalExpr_mono (Nat.le_max_right fl fr) (by rw [hevR]; intro hx; cases hx), hevR]
                | some rv =>
                  rcases ihR s (some rv) hr with ⟨fr, oblsR, hevR, hoblsR⟩
                  let fm := max fl fr
                  cases rv with
                  | bool bR =>
                    simp only [Option.some.injEq] at h; subst h
                    refine ⟨fm + 1, oblsL ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsL hoblsR)⟩
                    simp only [evalExpr]
                    dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fl fr) (by rw [hevL]; intro hx; cases hx), hevL, evalExpr_mono (Nat.le_max_right fl fr) (by rw [hevR]; intro hx; cases hx), hevR]
                  | _ =>
                    simp only [Option.some.injEq] at h; subst h
                    refine ⟨fm + 1, oblsL ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsL hoblsR)⟩
                    simp only [evalExpr]
                    dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fl fr) (by rw [hevL]; intro hx; cases hx), hevL, evalExpr_mono (Nat.le_max_right fl fr) (by rw [hevR]; intro hx; cases hx), hevR]
          | _ =>
            simp only [Option.some.injEq] at h; subst h
            exact ⟨fl + 1, oblsL, by simp [evalExpr, hevL], obls_all_mono (Nat.le_succ _) hoblsL⟩
    | workout name args =>
      have ihArgs : ∀ a ∈ args, ∀ s r, checkExpr env callDepth a s = some r → ExprSound env a s r := by
        intro a ha
        have hlt : sizeOf a < sizeOf args := List.sizeOf_lt_of_mem ha
        exact ihSz a (by simp at hsz; omega)
      intro s res h
      cases callDepth with
      | zero => simp [checkExpr] at h
      | succ d =>
        have hListLocal : ∀ es, (∀ a ∈ es, ∀ s' r', checkExpr env (d + 1) a s' = some r' → ExprSound env a s' r') →
            ∀ s' r', checkExprList env (d + 1) es s' = some r' → ExprListSound env es s' r' := by
          intro es
          induction es with
          | nil =>
            intro _ s' r' hl
            simp only [checkExprList, Option.some.injEq] at hl; subst hl
            exact ⟨1, [], rfl, rfl⟩
          | cons a rest ihRest =>
            intro hmem s' r' hl
            simp only [checkExprList] at hl
            cases ha : checkExpr env (d + 1) a s' with
            | none => simp [ha] at hl
            | some av =>
              simp only [ha] at hl
              cases av with
              | none =>
                simp only [Option.some.injEq] at hl; subst hl
                rcases hmem a (List.mem_cons_self ..) s' none ha with ⟨fa, oblsA, hevA, hoblsA⟩
                exact ⟨fa + 1, oblsA, by simp [evalExprList, hevA], obls_all_mono (Nat.le_succ _) hoblsA⟩
              | some v =>
                rcases hmem a (List.mem_cons_self ..) s' (some v) ha with ⟨fa, oblsA, hevA, hoblsA⟩
                cases hr : checkExprList env (d + 1) rest s' with
                | none => simp [hr] at hl
                | some rv =>
                  simp only [hr] at hl
                  cases rv with
                  | none =>
                    simp only [Option.some.injEq] at hl; subst hl
                    rcases ihRest (fun x hx => hmem x (List.mem_cons_of_mem _ hx)) s' none hr with ⟨fr, oblsR, hevR, hoblsR⟩
                    let fm := max fa fr
                    refine ⟨fm + 1, oblsA ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsA hoblsR)⟩
                    simp only [evalExprList]
                    dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fa fr) (by rw [hevA]; intro hx; cases hx), hevA, evalExprList_mono (Nat.le_max_right fa fr) (by rw [hevR]; intro hx; cases hx), hevR]
                  | some vs =>
                    simp only [Option.some.injEq] at hl; subst hl
                    rcases ihRest (fun x hx => hmem x (List.mem_cons_of_mem _ hx)) s' (some vs) hr with ⟨fr, oblsR, hevR, hoblsR⟩
                    let fm := max fa fr
                    refine ⟨fm + 1, oblsA ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsA hoblsR)⟩
                    simp only [evalExprList]
                    dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fa fr) (by rw [hevA]; intro hx; cases hx), hevA, evalExprList_mono (Nat.le_max_right fa fr) (by rw [hevR]; intro hx; cases hx), hevR]
        simp only [checkExpr] at h
        cases hw : env.findWorkout name with
        | none =>
          simp only [hw, Option.some.injEq] at h; subst h
          exact ⟨1, [], by simp [evalExpr, hw], rfl⟩
        | some w =>
          simp only [hw] at h
          cases ha : checkExprList env (d + 1) args s with
          | none => simp [ha] at h
          | some av =>
            simp only [ha] at h
            cases av with
            | none =>
              simp only [Option.some.injEq] at h; subst h
              rcases hListLocal args ihArgs s none ha with ⟨fa, oblsA, hevA, hoblsA⟩
              exact ⟨fa + 1, oblsA, by simp [evalExpr, hw, hevA], obls_all_mono (Nat.le_succ _) hoblsA⟩
            | some argVals =>
              rcases hListLocal args ihArgs s (some argVals) ha with ⟨fa, oblsA, hevA, hoblsA⟩
              cases hb : bindParams w.params argVals with
              | none =>
                simp only [hb, Option.some.injEq] at h; subst h
                exact ⟨fa + 1, oblsA, by simp [evalExpr, hw, hevA, hb], obls_all_mono (Nat.le_succ _) hoblsA⟩
              | some bound =>
                simp only [hb] at h
                let sCallee : State := { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
                cases hp : checkExpr env d w.pre sCallee with
                | none => simp [sCallee, hp] at h
                | some pvOpt =>
                  simp only [sCallee, hp] at h
                  cases pvOpt with
                  | none => simp at h
                  | some pv =>
                    cases pv with
                    | bool bp =>
                      cases bp with
                      | false => simp at h
                      | true =>
                        simp only at h
                        rcases ihPrevE w.pre sCallee (some (.bool true)) (Nat.succ_pos d) hp with ⟨fp, oblsP, hevP, hoblsP⟩
                        cases hs : checkStmt env d true w.body sCallee with
                        | none => simp [sCallee, hs] at h
                        | some pair =>
                          rcases pair with ⟨stB, sAfter⟩
                          simp only [sCallee, hs] at h
                          rcases ihPrevS true w.body sCallee stB sAfter (Nat.succ_pos d) hs with ⟨_, fb, oblsB, hevB, hoblsB⟩
                          cases stB with
                          | preFailed => simp at h
                          | runtimeFail =>
                            simp only [Option.some.injEq] at h; subst h
                            let fm := max (max fa fp) fb
                            refine ⟨fm + 1, oblsA ++ oblsP ++ oblsB, ?_, ?_⟩
                            · have hla : fa ≤ fm := Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)
                              have hlp : fp ≤ fm := Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)
                              have hlb : fb ≤ fm := Nat.le_max_right _ _
                              simp only [evalExpr, hw]
                              simp only [evalExprList_mono hla (by rw [hevA]; intro hx; cases hx), hevA, hb]
                              have hevP' := evalExpr_mono hlp (by rw [hevP]; intro hx; cases hx); rw [hevP] at hevP'; have hevB' := evalStmt_mono hlb hevB; dsimp only [sCallee] at hevP' hevB'; simp only [hevP', hevB']
                            · have hla : fa ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                              have hlp : fp ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                              have hlb : fb ≤ fm + 1 := Nat.le_trans (Nat.le_max_right _ _) (Nat.le_succ _)
                              simp [List.all_append, obls_all_mono hla hoblsA, obls_all_mono hlp hoblsP, obls_all_mono hlb hoblsB]
                          | normal =>
                            simp only [Option.some.injEq] at h; subst h
                            let fm := max (max fa fp) fb
                            refine ⟨fm + 1, oblsA ++ oblsP ++ oblsB, ?_, ?_⟩
                            · have hla : fa ≤ fm := Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)
                              have hlp : fp ≤ fm := Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)
                              have hlb : fb ≤ fm := Nat.le_max_right _ _
                              simp only [evalExpr, hw]
                              simp only [evalExprList_mono hla (by rw [hevA]; intro hx; cases hx), hevA, hb]
                              have hevP' := evalExpr_mono hlp (by rw [hevP]; intro hx; cases hx); rw [hevP] at hevP'; have hevB' := evalStmt_mono hlb hevB; dsimp only [sCallee] at hevP' hevB'; simp only [hevP', hevB']
                            · have hla : fa ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                              have hlp : fp ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                              have hlb : fb ≤ fm + 1 := Nat.le_trans (Nat.le_max_right _ _) (Nat.le_succ _)
                              simp [List.all_append, obls_all_mono hla hoblsA, obls_all_mono hlp hoblsP, obls_all_mono hlb hoblsB]
                          | returned rv =>
                            cases rv with
                            | none =>
                              simp only [Option.some.injEq] at h; subst h
                              let fm := max (max fa fp) fb
                              refine ⟨fm + 1, oblsA ++ oblsP ++ oblsB, ?_, ?_⟩
                              · have hla : fa ≤ fm := Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)
                                have hlp : fp ≤ fm := Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)
                                have hlb : fb ≤ fm := Nat.le_max_right _ _
                                simp only [evalExpr, hw]
                                simp only [evalExprList_mono hla (by rw [hevA]; intro hx; cases hx), hevA, hb]
                                have hevP' := evalExpr_mono hlp (by rw [hevP]; intro hx; cases hx); rw [hevP] at hevP'; have hevB' := evalStmt_mono hlb hevB; dsimp only [sCallee] at hevP' hevB'; simp only [hevP', hevB']
                              · have hla : fa ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                                have hlp : fp ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                                have hlb : fb ≤ fm + 1 := Nat.le_trans (Nat.le_max_right _ _) (Nat.le_succ _)
                                simp [List.all_append, obls_all_mono hla hoblsA, obls_all_mono hlp hoblsP, obls_all_mono hlb hoblsB]
                            | some retV =>
                              let sEnd : State := { sAfter with answer := some retV }
                              cases hpost : checkExpr env d w.post sEnd with
                              | none => simp [sEnd, hpost] at h
                              | some qvOpt =>
                                simp only [sEnd, hpost] at h
                                cases qvOpt with
                                | none => simp at h
                                | some qv =>
                                  cases qv with
                                  | bool bq =>
                                    cases bq with
                                    | false => simp at h
                                    | true =>
                                      simp only [Option.some.injEq] at h; subst h
                                      rcases ihPrevE w.post sEnd (some (.bool true)) (Nat.succ_pos d) hpost with ⟨fq, _, hevQ, _⟩
                                      let fm := max (max fa fp) (max fb fq)
                                      refine ⟨fm + 1, oblsA ++ oblsP ++ oblsB ++ [⟨w.post, sEnd⟩], ?_, ?_⟩
                                      · have hla : fa ≤ fm := Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)
                                        have hlp : fp ≤ fm := Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)
                                        have hlb : fb ≤ fm := Nat.le_trans (Nat.le_max_left fb fq) (Nat.le_max_right _ _)
                                        simp only [evalExpr, hw]
                                        simp only [evalExprList_mono hla (by rw [hevA]; intro hx; cases hx), hevA, hb]
                                        have hevP' := evalExpr_mono hlp (by rw [hevP]; intro hx; cases hx); rw [hevP] at hevP'; have hevB' := evalStmt_mono hlb hevB; dsimp only [sCallee] at hevP' hevB'; simp only [hevP', hevB']; rfl
                                      · have hla : fa ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                                        have hlp : fp ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                                        have hlb : fb ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fb fq) (Nat.le_max_right _ _)) (Nat.le_succ _)
                                        have hlq : fq ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fb fq) (Nat.le_max_right _ _)) (Nat.le_succ _)
                                        have hoq : Obligation.holdsAt env (fm + 1) ⟨w.post, sEnd⟩ = true := by
                                          unfold Obligation.holdsAt
                                          rw [evalExpr_mono hlq (by rw [hevQ]; intro hx; cases hx), hevQ]
                                        simp [List.all_append, obls_all_mono hla hoblsA, obls_all_mono hlp hoblsP, obls_all_mono hlb hoblsB, hoq]
                                  | _ => simp at h
                    | _ => simp at h
  have hE : ∀ e s r, checkExpr env callDepth e s = some r → ExprSound env e s r := fun e => hEBound (sizeOf e) e (Nat.le_refl _)
  have hEL : ∀ es s r, checkExprList env callDepth es s = some r → ExprListSound env es s r := by
    intro es
    induction es with
    | nil =>
      intro s r h; simp only [checkExprList, Option.some.injEq] at h; subst h
      exact ⟨1, [], rfl, rfl⟩
    | cons a rest ihR =>
      intro s r h
      simp only [checkExprList] at h
      cases ha : checkExpr env callDepth a s with
      | none => simp [ha] at h
      | some av =>
        simp only [ha] at h
        cases av with
        | none =>
          simp only [Option.some.injEq] at h; subst h
          rcases hE a s none ha with ⟨fa, oblsA, hevA, hoblsA⟩
          exact ⟨fa + 1, oblsA, by simp [evalExprList, hevA], obls_all_mono (Nat.le_succ _) hoblsA⟩
        | some v =>
          rcases hE a s (some v) ha with ⟨fa, oblsA, hevA, hoblsA⟩
          cases hr : checkExprList env callDepth rest s with
          | none => simp [hr] at h
          | some rv =>
            simp only [hr] at h
            cases rv with
            | none =>
              simp only [Option.some.injEq] at h; subst h
              rcases ihR s none hr with ⟨fr, oblsR, hevR, hoblsR⟩
              let fm := max fa fr
              refine ⟨fm + 1, oblsA ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsA hoblsR)⟩
              simp only [evalExprList]
              dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fa fr) (by rw [hevA]; intro hx; cases hx), hevA, evalExprList_mono (Nat.le_max_right fa fr) (by rw [hevR]; intro hx; cases hx), hevR]
            | some vs =>
              simp only [Option.some.injEq] at h; subst h
              rcases ihR s (some vs) hr with ⟨fr, oblsR, hevR, hoblsR⟩
              let fm := max fa fr
              refine ⟨fm + 1, oblsA ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsA hoblsR)⟩
              simp only [evalExprList]
              dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fa fr) (by rw [hevA]; intro hx; cases hx), hevA, evalExprList_mono (Nat.le_max_right fa fr) (by rw [hevR]; intro hx; cases hx), hevR]
  have hF : ∀ fs s r, checkFields env callDepth fs s = some r → FieldsSound env fs s r := by
    intro fs
    induction fs with
    | nil =>
      intro s r h; simp only [checkFields, Option.some.injEq] at h; subst h
      exact ⟨1, [], rfl, rfl⟩
    | cons pair rest ihR =>
      rcases pair with ⟨k, a⟩
      intro s r h
      simp only [checkFields] at h
      cases ha : checkExpr env callDepth a s with
      | none => simp [ha] at h
      | some av =>
        simp only [ha] at h
        cases av with
        | none =>
          simp only [Option.some.injEq] at h; subst h
          rcases hE a s none ha with ⟨fa, oblsA, hevA, hoblsA⟩
          exact ⟨fa + 1, oblsA, by simp [evalFields, hevA], obls_all_mono (Nat.le_succ _) hoblsA⟩
        | some v =>
          rcases hE a s (some v) ha with ⟨fa, oblsA, hevA, hoblsA⟩
          cases hr : checkFields env callDepth rest s with
          | none => simp [hr] at h
          | some rv =>
            simp only [hr] at h
            cases rv with
            | none =>
              simp only [Option.some.injEq] at h; subst h
              rcases ihR s none hr with ⟨fr, oblsR, hevR, hoblsR⟩
              let fm := max fa fr
              refine ⟨fm + 1, oblsA ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsA hoblsR)⟩
              simp only [evalFields]
              dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fa fr) (by rw [hevA]; intro hx; cases hx), hevA, evalFields_mono (Nat.le_max_right fa fr) (by rw [hevR]; intro hx; cases hx), hevR]
            | some kvs =>
              simp only [Option.some.injEq] at h; subst h
              rcases ihR s (some kvs) hr with ⟨fr, oblsR, hevR, hoblsR⟩
              let fm := max fa fr
              refine ⟨fm + 1, oblsA ++ oblsR, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsA hoblsR)⟩
              simp only [evalFields]
              dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fa fr) (by rw [hevA]; intro hx; cases hx), hevA, evalFields_mono (Nat.le_max_right fa fr) (by rw [hevR]; intro hx; cases hx), hevR]
  exact ⟨hE, hEL, hF⟩

theorem checkStmt_sound_step (env : Env) (callDepth : Nat)
    (ihPrevE : ∀ e s r, callDepth > 0 → checkExpr env (callDepth - 1) e s = some r → ExprSound env e s r)
    (ihPrevS : ∀ inCall st s status s', callDepth > 0 →
      checkStmt env (callDepth - 1) inCall st s = some (status, s') →
      StmtSound env inCall st s status s') :
    ∀ inCall st s status s',
      checkStmt env callDepth inCall st s = some (status, s') →
      StmtSound env inCall st s status s' := by
  have ⟨hE, hEL, hF⟩ := checkExpr_sound_step env callDepth ihPrevE ihPrevS
  intro inCall st
  induction st with
  | skip =>
    intro s status s' h
    simp only [checkStmt, Option.some.injEq, Prod.mk.injEq] at h
    rcases h with ⟨rfl, rfl⟩
    exact ⟨(by intro hx; cases hx), 1, [], rfl, rfl⟩
  | fail =>
    intro s status s' h
    simp only [checkStmt, Option.some.injEq, Prod.mk.injEq] at h
    rcases h with ⟨rfl, rfl⟩
    exact ⟨(by intro hx; cases hx), 1, [], rfl, rfl⟩
  | promise cond =>
    intro s status s' h
    simp only [checkStmt] at h
    cases hc : checkExpr env callDepth cond s with
    | none => simp [hc] at h
    | some rv =>
      simp only [hc] at h
      cases rv with
      | none => simp at h
      | some v =>
        cases v with
        | bool b =>
          cases b with
          | false => simp at h
          | true =>
            simp only [Option.some.injEq, Prod.mk.injEq] at h
            rcases h with ⟨rfl, rfl⟩
            rcases hE cond s (some (.bool true)) hc with ⟨fc, _, hevC, _⟩
            refine ⟨(by intro hx; cases hx), fc + 1, [⟨cond, s⟩], rfl, ?_⟩
            simp only [List.all_cons, List.all_nil, Bool.and_true]
            unfold Obligation.holdsAt
            rw [evalExpr_mono (Nat.le_succ fc) (by rw [hevC]; intro hx; cases hx), hevC]
        | _ => simp at h
  | assignVar x e isLet =>
    intro s status s' h
    simp only [checkStmt] at h
    cases he : checkExpr env callDepth e s with
    | none => simp [he] at h
    | some rv =>
      simp only [he] at h
      cases rv with
      | none =>
        simp only [Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        rcases hE e s none he with ⟨fe, oblsE, hevE, hoblsE⟩
        exact ⟨(by intro hx; cases hx), fe + 1, oblsE, by simp [evalStmt, hevE], obls_all_mono (Nat.le_succ _) hoblsE⟩
      | some v =>
        simp only [Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        rcases hE e s (some v) he with ⟨fe, oblsE, hevE, hoblsE⟩
        exact ⟨(by intro hx; cases hx), fe + 1, oblsE, by simp [evalStmt, hevE], obls_all_mono (Nat.le_succ _) hoblsE⟩
  | assignField target f e =>
    intro s status s' h
    simp only [checkStmt] at h
    cases ht : checkExpr env callDepth target s with
    | none => simp [ht] at h
    | some tv =>
      simp only [ht] at h
      cases tv with
      | none =>
        simp only [Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        rcases hE target s none ht with ⟨ft, oblsT, hevT, hoblsT⟩
        exact ⟨(by intro hx; cases hx), ft + 1, oblsT, by simp [evalStmt, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
      | some vT =>
        rcases hE target s (some vT) ht with ⟨ft, oblsT, hevT, hoblsT⟩
        cases vT with
        | thing tid =>
          simp only at h
          cases he : checkExpr env callDepth e s with
          | none => simp [he] at h
          | some ev =>
            simp only [he] at h
            cases ev with
            | none =>
              simp only [Option.some.injEq, Prod.mk.injEq] at h
              rcases h with ⟨rfl, rfl⟩
              rcases hE e s none he with ⟨fe, oblsE, hevE, hoblsE⟩
              let fm := max ft fe
              refine ⟨(by intro hx; cases hx), fm + 1, oblsT ++ oblsE, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsT hoblsE)⟩
              simp only [evalStmt]
              dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left ft fe) (by rw [hevT]; intro hx; cases hx), hevT, evalExpr_mono (Nat.le_max_right ft fe) (by rw [hevE]; intro hx; cases hx), hevE]
            | some v =>
              rcases hE e s (some v) he with ⟨fe, oblsE, hevE, hoblsE⟩
              let fm := max ft fe
              cases hsf : s.setField tid f v with
              | some sNew =>
                simp only [hsf, Option.some.injEq, Prod.mk.injEq] at h
                rcases h with ⟨rfl, rfl⟩
                refine ⟨(by intro hx; cases hx), fm + 1, oblsT ++ oblsE, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsT hoblsE)⟩
                simp only [evalStmt]
                dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left ft fe) (by rw [hevT]; intro hx; cases hx), hevT, evalExpr_mono (Nat.le_max_right ft fe) (by rw [hevE]; intro hx; cases hx), hevE]
                simp [hsf]
              | none =>
                simp only [hsf, Option.some.injEq, Prod.mk.injEq] at h
                rcases h with ⟨rfl, rfl⟩
                refine ⟨(by intro hx; cases hx), fm + 1, oblsT ++ oblsE, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsT hoblsE)⟩
                simp only [evalStmt]
                dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left ft fe) (by rw [hevT]; intro hx; cases hx), hevT, evalExpr_mono (Nat.le_max_right ft fe) (by rw [hevE]; intro hx; cases hx), hevE]
                simp [hsf]
        | _ =>
          simp only [Option.some.injEq, Prod.mk.injEq] at h
          rcases h with ⟨rfl, rfl⟩
          exact ⟨(by intro hx; cases hx), ft + 1, oblsT, by simp [evalStmt, hevT], obls_all_mono (Nat.le_succ _) hoblsT⟩
  | createThing tid fs =>
    intro s status s' h
    simp only [checkStmt] at h
    cases hf : checkFields env callDepth fs s with
    | none => simp [hf] at h
    | some fv =>
      simp only [hf] at h
      cases fv with
      | none =>
        simp only [Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        rcases hF fs s none hf with ⟨ff, oblsF, hevF, hoblsF⟩
        exact ⟨(by intro hx; cases hx), ff + 1, oblsF, by simp [evalStmt, hevF], obls_all_mono (Nat.le_succ _) hoblsF⟩
      | some kvs =>
        simp only [Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        rcases hF fs s (some kvs) hf with ⟨ff, oblsF, hevF, hoblsF⟩
        exact ⟨(by intro hx; cases hx), ff + 1, oblsF, by simp [evalStmt, hevF], obls_all_mono (Nat.le_succ _) hoblsF⟩
  | seq s1 s2 ih1 ih2 =>
    intro s status s' h
    simp only [checkStmt] at h
    cases h1 : checkStmt env callDepth inCall s1 s with
    | none => simp [h1] at h
    | some pair1 =>
      rcases pair1 with ⟨st1, s1'⟩
      simp only [h1] at h
      rcases ih1 s st1 s1' h1 with ⟨hne1, f1, obls1, hev1, hobls1⟩
      cases st1 with
      | normal =>
        rcases ih2 s1' status s' h with ⟨hne2, f2, obls2, hev2, hobls2⟩
        let fm := max f1 f2
        refine ⟨hne2, fm + 1, obls1 ++ obls2, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hobls1 hobls2)⟩
        simp only [evalStmt]
        dsimp only [fm]; simp only [evalStmt_mono (Nat.le_max_left f1 f2) hev1, evalStmt_mono (Nat.le_max_right f1 f2) hev2]
      | _ =>
        simp only [Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        refine ⟨hne1, f1 + 1, obls1, ?_, obls_all_mono (Nat.le_succ _) hobls1⟩
        simp only [evalStmt, hev1]
  | ifElse cond yesB noB ihY ihN =>
    intro s status s' h
    simp only [checkStmt] at h
    cases hc : checkExpr env callDepth cond s with
    | none => simp [hc] at h
    | some cv =>
      simp only [hc] at h
      cases cv with
      | none =>
        simp only [Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        rcases hE cond s none hc with ⟨fc, oblsC, hevC, hoblsC⟩
        exact ⟨(by intro hx; cases hx), fc + 1, oblsC, by simp [evalStmt, hevC], obls_all_mono (Nat.le_succ _) hoblsC⟩
      | some v =>
        rcases hE cond s (some v) hc with ⟨fc, oblsC, hevC, hoblsC⟩
        cases v with
        | bool b =>
          cases b with
          | true =>
            rcases ihY s status s' h with ⟨hne, fb, oblsB, hevB, hoblsB⟩
            let fm := max fc fb
            refine ⟨hne, fm + 1, oblsC ++ oblsB, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsC hoblsB)⟩
            simp only [evalStmt]
            dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fc fb) (by rw [hevC]; intro hx; cases hx), hevC, evalStmt_mono (Nat.le_max_right fc fb) hevB]
          | false =>
            rcases ihN s status s' h with ⟨hne, fb, oblsB, hevB, hoblsB⟩
            let fm := max fc fb
            refine ⟨hne, fm + 1, oblsC ++ oblsB, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsC hoblsB)⟩
            simp only [evalStmt]
            dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fc fb) (by rw [hevC]; intro hx; cases hx), hevC, evalStmt_mono (Nat.le_max_right fc fb) hevB]
        | _ =>
          simp only [Option.some.injEq, Prod.mk.injEq] at h
          rcases h with ⟨rfl, rfl⟩
          exact ⟨(by intro hx; cases hx), fc + 1, oblsC, by simp [evalStmt, hevC], obls_all_mono (Nat.le_succ _) hoblsC⟩
  | repeatN countExpr invOpt body ihB =>
    intro s status s' h
    simp only [checkStmt] at h
    cases hc : checkExpr env callDepth countExpr s with
    | none => simp [hc] at h
    | some cv =>
      simp only [hc] at h
      cases cv with
      | none =>
        simp only [Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        rcases hE countExpr s none hc with ⟨fc, oblsC, hevC, hoblsC⟩
        exact ⟨(by intro hx; cases hx), fc + 1, oblsC, by simp [evalStmt, hevC], obls_all_mono (Nat.le_succ _) hoblsC⟩
      | some v =>
        rcases hE countExpr s (some v) hc with ⟨fc, oblsC, hevC, hoblsC⟩
        cases v with
        | num r =>
          simp only at h
          by_cases hr : r.den == 1 && decide (0 ≤ r.num)
          · simp only [hr, ↓reduceIte] at h
            cases invOpt with
            | none =>
              have hrep := checkRepeatAux_sound env inCall none body none
                (fun st' => checkStmt env callDepth inCall body st') trivial ihB r.num.toNat s status s' h
              rcases hrep with ⟨hne, fr, oblsR, hevR, hoblsR⟩
              let fm := max fc fr
              refine ⟨hne, fm + 1, oblsC ++ [] ++ oblsR, ?_, ?_⟩
              · simp only [evalStmt]
                dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fc fr) (by rw [hevC]; intro hx; cases hx), hevC, hr, ↓reduceIte, evalRepeat_mono (Nat.le_max_right fc fr) hevR]
              · simp only [List.append_nil]
                exact obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsC hoblsR)
            | some inv =>
              simp only at h
              cases hi : checkExpr env callDepth inv s with
              | none => simp [hi] at h
              | some iv =>
                simp only [hi] at h
                cases iv with
                | none => simp at h
                | some vI =>
                  cases vI with
                  | bool bI =>
                    cases bI with
                    | false => simp at h
                    | true =>
                      simp only at h
                      rcases hE inv s (some (.bool true)) hi with ⟨fi, _, hevI, _⟩
                      have hrep := checkRepeatAux_sound env inCall (some inv) body
                        (some (fun st' => checkExpr env callDepth inv st'))
                        (fun st' => checkStmt env callDepth inCall body st')
                        (fun st' rv hrv => hE inv st' rv hrv) ihB r.num.toNat s status s' h
                      rcases hrep with ⟨hne, fr, oblsR, hevR, hoblsR⟩
                      let fm := max (max fc fi) fr
                      refine ⟨hne, fm + 1, oblsC ++ [⟨inv, s⟩] ++ oblsR, ?_, ?_⟩
                      · have hlc : fc ≤ fm := Nat.le_trans (Nat.le_max_left fc fi) (Nat.le_max_left _ _)
                        have hlr : fr ≤ fm := Nat.le_max_right _ _
                        simp only [evalStmt]
                        simp only [evalExpr_mono hlc (by rw [hevC]; intro hx; cases hx), hevC, hr, ↓reduceIte, evalRepeat_mono hlr hevR]
                      · have hlc : fc ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fc fi) (Nat.le_max_left _ _)) (Nat.le_succ _)
                        have hli : fi ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fc fi) (Nat.le_max_left _ _)) (Nat.le_succ _)
                        have hlr : fr ≤ fm + 1 := Nat.le_trans (Nat.le_max_right _ _) (Nat.le_succ _)
                        have hoi : Obligation.holdsAt env (fm + 1) ⟨inv, s⟩ = true := by
                          unfold Obligation.holdsAt
                          rw [evalExpr_mono hli (by rw [hevI]; intro hx; cases hx), hevI]
                        simp [List.all_append, obls_all_mono hlc hoblsC, hoi, obls_all_mono hlr hoblsR]
                  | _ => simp at h
          · simp only [hr, Bool.false_eq_true, ↓reduceIte, Option.some.injEq, Prod.mk.injEq] at h
            rcases h with ⟨rfl, rfl⟩
            refine ⟨(by intro hx; cases hx), fc + 1, oblsC, ?_, obls_all_mono (Nat.le_succ _) hoblsC⟩
            simp only [evalStmt, hevC, hr, Bool.false_eq_true, ↓reduceIte]
        | _ =>
          simp only [Option.some.injEq, Prod.mk.injEq] at h
          rcases h with ⟨rfl, rfl⟩
          exact ⟨(by intro hx; cases hx), fc + 1, oblsC, by simp [evalStmt, hevC], obls_all_mono (Nat.le_succ _) hoblsC⟩
  | whileLoop cond inv measure body ihB =>
    intro s status s' h
    simp only [checkStmt] at h
    cases hi : checkExpr env callDepth inv s with
    | none => simp [hi] at h
    | some iv =>
      simp only [hi] at h
      cases iv with
      | none => simp at h
      | some vI =>
        cases vI with
        | bool bI =>
          cases bI with
          | false => simp at h
          | true =>
            simp only at h
            rcases hE inv s (some (.bool true)) hi with ⟨fi, _, hevI, _⟩
            cases hc : checkExpr env callDepth cond s with
            | none => simp [hc] at h
            | some cv =>
              simp only [hc] at h
              cases cv with
              | none =>
                simp only [Option.some.injEq, Prod.mk.injEq] at h
                rcases h with ⟨rfl, rfl⟩
                rcases hE cond s none hc with ⟨fc, oblsC, hevC, hoblsC⟩
                let fm := max fi fc
                refine ⟨(by intro hx; cases hx), fm + 2, [⟨inv, s⟩] ++ oblsC, ?_, ?_⟩
                · simp only [evalStmt, evalWhile]
                  rw [evalExpr_mono (Nat.le_max_right fi fc) (by rw [hevC]; intro hx; cases hx), hevC]
                · have hli : fi ≤ fm + 2 := Nat.le_trans (Nat.le_max_left fi fc) (Nat.le_add_right fm 2)
                  have hlc : fc ≤ fm + 2 := Nat.le_trans (Nat.le_max_right fi fc) (Nat.le_add_right fm 2)
                  have hoi : Obligation.holdsAt env (fm + 2) ⟨inv, s⟩ = true := by
                    unfold Obligation.holdsAt
                    rw [evalExpr_mono hli (by rw [hevI]; intro hx; cases hx), hevI]
                  simp [hoi, obls_all_mono hlc hoblsC]
              | some vC =>
                cases vC with
                | bool bC =>
                  cases bC with
                  | false =>
                    simp only [Option.some.injEq, Prod.mk.injEq] at h
                    rcases h with ⟨rfl, rfl⟩
                    rcases hE cond s (some (.bool false)) hc with ⟨fc, oblsC, hevC, hoblsC⟩
                    let fm := max fi fc
                    refine ⟨(by intro hx; cases hx), fm + 2, [⟨inv, s⟩] ++ oblsC, ?_, ?_⟩
                    · simp only [evalStmt, evalWhile]
                      rw [evalExpr_mono (Nat.le_max_right fi fc) (by rw [hevC]; intro hx; cases hx), hevC]
                    · have hli : fi ≤ fm + 2 := Nat.le_trans (Nat.le_max_left fi fc) (Nat.le_add_right fm 2)
                      have hlc : fc ≤ fm + 2 := Nat.le_trans (Nat.le_max_right fi fc) (Nat.le_add_right fm 2)
                      have hoi : Obligation.holdsAt env (fm + 2) ⟨inv, s⟩ = true := by
                        unfold Obligation.holdsAt
                        rw [evalExpr_mono hli (by rw [hevI]; intro hx; cases hx), hevI]
                      simp [hoi, obls_all_mono hlc hoblsC]
                  | true =>
                    simp only at h
                    cases hm : checkExpr env callDepth measure s with
                    | none => simp [hm] at h
                    | some mv =>
                      simp only [hm] at h
                      cases mv with
                      | none => simp at h
                      | some vM =>
                        cases vM with
                        | num m =>
                          simp only at h
                          split at h
                          · have hw := checkWhileAux_sound env inCall cond inv measure body
                              (fun st' => checkExpr env callDepth cond st')
                              (fun st' => checkExpr env callDepth inv st')
                              (fun st' => checkExpr env callDepth measure st')
                              (fun st' => checkStmt env callDepth inCall body st')
                              (fun st' rv hrv => hE cond st' rv hrv)
                              (fun st' rv hrv => hE inv st' rv hrv)
                              ihB (measureRank m) s status s' h
                            rcases hw with ⟨hne, fw, oblsW, hevW, hoblsW⟩
                            let fm := max fi fw
                            refine ⟨hne, fm + 1, [⟨inv, s⟩] ++ oblsW, ?_, ?_⟩
                            · simp only [evalStmt]
                              rw [evalWhile_mono (Nat.le_max_right fi fw) hevW]
                            · have hli : fi ≤ fm + 1 := Nat.le_trans (Nat.le_max_left fi fw) (Nat.le_succ _)
                              have hlw : fw ≤ fm + 1 := Nat.le_trans (Nat.le_max_right fi fw) (Nat.le_succ _)
                              have hoi : Obligation.holdsAt env (fm + 1) ⟨inv, s⟩ = true := by
                                unfold Obligation.holdsAt
                                rw [evalExpr_mono hli (by rw [hevI]; intro hx; cases hx), hevI]
                              simp [hoi, obls_all_mono hlw hoblsW]
                          · simp at h
                        | _ => simp at h
                | _ => simp at h
        | _ => simp at h
  | callVerb name args retVarOpt isLet =>
    intro s status s' h
    cases callDepth with
    | zero => simp [checkStmt] at h
    | succ d =>
      simp only [checkStmt] at h
      cases hv : env.findVerb name with
      | none =>
        simp only [hv, Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        exact ⟨(by intro hx; cases hx), 1, [], by simp [evalStmt, hv], rfl⟩
      | some vdef =>
        simp only [hv] at h
        cases ha : checkExprList env (d + 1) args s with
        | none => simp [ha] at h
        | some av =>
          simp only [ha] at h
          cases av with
          | none =>
            simp only [Option.some.injEq, Prod.mk.injEq] at h
            rcases h with ⟨rfl, rfl⟩
            rcases hEL args s none ha with ⟨fa, oblsA, hevA, hoblsA⟩
            exact ⟨(by intro hx; cases hx), fa + 1, oblsA, by simp [evalStmt, hv, hevA], obls_all_mono (Nat.le_succ _) hoblsA⟩
          | some argVals =>
            rcases hEL args s (some argVals) ha with ⟨fa, oblsA, hevA, hoblsA⟩
            cases hb : bindParams vdef.params argVals with
            | none =>
              simp only [hb, Option.some.injEq, Prod.mk.injEq] at h
              rcases h with ⟨rfl, rfl⟩
              exact ⟨(by intro hx; cases hx), fa + 1, oblsA, by simp [evalStmt, hv, hevA, hb], obls_all_mono (Nat.le_succ _) hoblsA⟩
            | some bound =>
              simp only [hb] at h
              let sCallee : State := { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
              cases hp : checkExpr env d vdef.pre sCallee with
              | none => simp [sCallee, hp] at h
              | some pvOpt =>
                simp only [sCallee, hp] at h
                cases pvOpt with
                | none => simp at h
                | some pv =>
                  cases pv with
                  | bool bp =>
                    cases bp with
                    | false => simp at h
                    | true =>
                      simp only at h
                      rcases ihPrevE vdef.pre sCallee (some (.bool true)) (Nat.succ_pos d) hp with ⟨fp, oblsP, hevP, hoblsP⟩
                      cases hs : checkStmt env d true vdef.body sCallee with
                      | none => simp [sCallee, hs] at h
                      | some pair =>
                        rcases pair with ⟨stB, sAfter⟩
                        simp only [sCallee, hs] at h
                        rcases ihPrevS true vdef.body sCallee stB sAfter (Nat.succ_pos d) hs with ⟨_, fb, oblsB, hevB, hoblsB⟩
                        cases stB with
                        | preFailed => simp at h
                        | runtimeFail =>
                          simp only [Option.some.injEq, Prod.mk.injEq] at h
                          rcases h with ⟨rfl, rfl⟩
                          let fm := max (max fa fp) fb
                          refine ⟨(by intro hx; cases hx), fm + 1, oblsA ++ oblsP ++ oblsB, ?_, ?_⟩
                          · have hla : fa ≤ fm := Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)
                            have hlp : fp ≤ fm := Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)
                            have hlb : fb ≤ fm := Nat.le_max_right _ _
                            simp only [evalStmt, hv]
                            simp only [evalExprList_mono hla (by rw [hevA]; intro hx; cases hx), hevA, hb]
                            have hevP' := evalExpr_mono hlp (by rw [hevP]; intro hx; cases hx); rw [hevP] at hevP'; have hevB' := evalStmt_mono hlb hevB; dsimp only [sCallee] at hevP' hevB'; simp only [hevP', hevB']
                          · have hla : fa ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                            have hlp : fp ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                            have hlb : fb ≤ fm + 1 := Nat.le_trans (Nat.le_max_right _ _) (Nat.le_succ _)
                            simp [List.all_append, obls_all_mono hla hoblsA, obls_all_mono hlp hoblsP, obls_all_mono hlb hoblsB]
                        | normal =>
                          by_cases hret : vdef.returnsValue
                          · simp only [hret, ↓reduceIte, Option.some.injEq, Prod.mk.injEq] at h
                            rcases h with ⟨rfl, rfl⟩
                            let fm := max (max fa fp) fb
                            refine ⟨(by intro hx; cases hx), fm + 1, oblsA ++ oblsP ++ oblsB, ?_, ?_⟩
                            · have hla : fa ≤ fm := Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)
                              have hlp : fp ≤ fm := Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)
                              have hlb : fb ≤ fm := Nat.le_max_right _ _
                              simp only [evalStmt, hv]
                              rw [evalExprList_mono hla (by rw [hevA]; intro hx; cases hx), hevA]
                              simp only [hb]
                              change match evalExpr env fm vdef.pre sCallee with | _ => _ = _
                              rw [evalExpr_mono hlp (by rw [hevP]; intro hx; cases hx), hevP]
                              rw [evalStmt_mono hlb hevB]
                              simp [hret]
                            · have hla : fa ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                              have hlp : fp ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                              have hlb : fb ≤ fm + 1 := Nat.le_trans (Nat.le_max_right _ _) (Nat.le_succ _)
                              simp [List.all_append, obls_all_mono hla hoblsA, obls_all_mono hlp hoblsP, obls_all_mono hlb hoblsB]
                          · simp only [hret, Bool.false_eq_true, ↓reduceIte] at h
                            let sEnd : State := { sAfter with answer := none }
                            cases hpost : checkExpr env d vdef.post sEnd with
                            | none => simp [sEnd, hpost] at h
                            | some qvOpt =>
                              simp only [sEnd, hpost] at h
                              cases qvOpt with
                              | none => simp at h
                              | some qv =>
                                cases qv with
                                | bool bq =>
                                  cases bq with
                                  | false => simp at h
                                  | true =>
                                    simp only [Option.some.injEq, Prod.mk.injEq] at h
                                    rcases h with ⟨rfl, rfl⟩
                                    rcases ihPrevE vdef.post sEnd (some (.bool true)) (Nat.succ_pos d) hpost with ⟨fq, _, hevQ, _⟩
                                    let fm := max (max fa fp) (max fb fq)
                                    refine ⟨(by intro hx; cases hx), fm + 1, oblsA ++ oblsP ++ oblsB ++ [⟨vdef.post, sEnd⟩], ?_, ?_⟩
                                    · have hla : fa ≤ fm := Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)
                                      have hlp : fp ≤ fm := Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)
                                      have hlb : fb ≤ fm := Nat.le_trans (Nat.le_max_left fb fq) (Nat.le_max_right _ _)
                                      simp only [evalStmt, hv]
                                      simp only [evalExprList_mono hla (by rw [hevA]; intro hx; cases hx), hevA, hb]
                                      have hevP' := evalExpr_mono hlp (by rw [hevP]; intro hx; cases hx); rw [hevP] at hevP'; have hevB' := evalStmt_mono hlb hevB; dsimp only [sCallee] at hevP' hevB'; simp only [hevP', hevB']
                                      simp [hret, sEnd]
                                    · have hla : fa ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                                      have hlp : fp ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                                      have hlb : fb ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fb fq) (Nat.le_max_right _ _)) (Nat.le_succ _)
                                      have hlq : fq ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fb fq) (Nat.le_max_right _ _)) (Nat.le_succ _)
                                      have hoq : Obligation.holdsAt env (fm + 1) ⟨vdef.post, sEnd⟩ = true := by
                                        unfold Obligation.holdsAt
                                        rw [evalExpr_mono hlq (by rw [hevQ]; intro hx; cases hx), hevQ]
                                      simp [List.all_append, obls_all_mono hla hoblsA, obls_all_mono hlp hoblsP, obls_all_mono hlb hoblsB, hoq]
                                | _ => simp at h
                        | returned retVal =>
                          by_cases hbad : vdef.returnsValue && retVal.isNone
                          · simp only [hbad, ↓reduceIte, Option.some.injEq, Prod.mk.injEq] at h
                            rcases h with ⟨rfl, rfl⟩
                            let fm := max (max fa fp) fb
                            refine ⟨(by intro hx; cases hx), fm + 1, oblsA ++ oblsP ++ oblsB, ?_, ?_⟩
                            · have hla : fa ≤ fm := Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)
                              have hlp : fp ≤ fm := Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)
                              have hlb : fb ≤ fm := Nat.le_max_right _ _
                              simp only [evalStmt, hv]
                              rw [evalExprList_mono hla (by rw [hevA]; intro hx; cases hx), hevA]
                              simp only [hb]
                              change match evalExpr env fm vdef.pre sCallee with | _ => _ = _
                              rw [evalExpr_mono hlp (by rw [hevP]; intro hx; cases hx), hevP]
                              rw [evalStmt_mono hlb hevB]
                              simp [hbad]
                            · have hla : fa ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                              have hlp : fp ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                              have hlb : fb ≤ fm + 1 := Nat.le_trans (Nat.le_max_right _ _) (Nat.le_succ _)
                              simp [List.all_append, obls_all_mono hla hoblsA, obls_all_mono hlp hoblsP, obls_all_mono hlb hoblsB]
                          · simp only [hbad, Bool.false_eq_true, ↓reduceIte] at h
                            let sEnd : State := { sAfter with answer := retVal }
                            cases hpost : checkExpr env d vdef.post sEnd with
                            | none => simp [sEnd, hpost] at h
                            | some qvOpt =>
                              simp only [sEnd, hpost] at h
                              cases qvOpt with
                              | none => simp at h
                              | some qv =>
                                cases qv with
                                | bool bq =>
                                  cases bq with
                                  | false => simp at h
                                  | true =>
                                    simp only [Option.some.injEq, Prod.mk.injEq] at h
                                    rcases h with ⟨rfl, rfl⟩
                                    rcases ihPrevE vdef.post sEnd (some (.bool true)) (Nat.succ_pos d) hpost with ⟨fq, _, hevQ, _⟩
                                    let fm := max (max fa fp) (max fb fq)
                                    refine ⟨(by intro hx; cases hx), fm + 1, oblsA ++ oblsP ++ oblsB ++ [⟨vdef.post, sEnd⟩], ?_, ?_⟩
                                    · have hla : fa ≤ fm := Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)
                                      have hlp : fp ≤ fm := Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)
                                      have hlb : fb ≤ fm := Nat.le_trans (Nat.le_max_left fb fq) (Nat.le_max_right _ _)
                                      simp only [evalStmt, hv]
                                      simp only [evalExprList_mono hla (by rw [hevA]; intro hx; cases hx), hevA, hb]
                                      have hevP' := evalExpr_mono hlp (by rw [hevP]; intro hx; cases hx); rw [hevP] at hevP'; have hevB' := evalStmt_mono hlb hevB; dsimp only [sCallee] at hevP' hevB'; simp only [hevP', hevB']
                                      simp [hbad, sEnd]
                                    · have hla : fa ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                                      have hlp : fp ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fa fp) (Nat.le_max_left _ _)) (Nat.le_succ _)
                                      have hlb : fb ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fb fq) (Nat.le_max_right _ _)) (Nat.le_succ _)
                                      have hlq : fq ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fb fq) (Nat.le_max_right _ _)) (Nat.le_succ _)
                                      have hoq : Obligation.holdsAt env (fm + 1) ⟨vdef.post, sEnd⟩ = true := by
                                        unfold Obligation.holdsAt
                                        rw [evalExpr_mono hlq (by rw [hevQ]; intro hx; cases hx), hevQ]
                                      simp [List.all_append, obls_all_mono hla hoblsA, obls_all_mono hlp hoblsP, obls_all_mono hlb hoblsB, hoq]
                                | _ => simp at h
                  | _ => simp at h
  | returnVal eOpt =>
    intro s status s' h
    cases eOpt with
    | none =>
      simp only [checkStmt, Option.some.injEq, Prod.mk.injEq] at h
      rcases h with ⟨rfl, rfl⟩
      exact ⟨(by intro hx; cases hx), 1, [], rfl, rfl⟩
    | some e =>
      simp only [checkStmt] at h
      cases he : checkExpr env callDepth e s with
      | none => simp [he] at h
      | some rv =>
        simp only [he] at h
        cases rv with
        | none =>
          simp only [Option.some.injEq, Prod.mk.injEq] at h
          rcases h with ⟨rfl, rfl⟩
          rcases hE e s none he with ⟨fe, oblsE, hevE, hoblsE⟩
          exact ⟨(by intro hx; cases hx), fe + 1, oblsE, by simp [evalStmt, hevE], obls_all_mono (Nat.le_succ _) hoblsE⟩
        | some v =>
          simp only [Option.some.injEq, Prod.mk.injEq] at h
          rcases h with ⟨rfl, rfl⟩
          rcases hE e s (some v) he with ⟨fe, oblsE, hevE, hoblsE⟩
          exact ⟨(by intro hx; cases hx), fe + 1, oblsE, by simp [evalStmt, hevE], obls_all_mono (Nat.le_succ _) hoblsE⟩
  | tryCatch body handler ihB ihH =>
    intro s status s' h
    simp only [checkStmt] at h
    cases hb : checkStmt env callDepth inCall body s with
    | none => simp [hb] at h
    | some pair =>
      rcases pair with ⟨st1, s1'⟩
      simp only [hb] at h
      rcases ihB s st1 s1' hb with ⟨hne1, f1, obls1, hev1, hobls1⟩
      cases st1 with
      | runtimeFail =>
        rcases ihH s status s' h with ⟨hne2, f2, obls2, hev2, hobls2⟩
        let fm := max f1 f2
        refine ⟨hne2, fm + 1, obls1 ++ obls2, ?_, obls_all_mono (Nat.le_succ fm) (obls_append_all hobls1 hobls2)⟩
        simp only [evalStmt]
        dsimp only [fm]; simp only [evalStmt_mono (Nat.le_max_left f1 f2) hev1, evalStmt_mono (Nat.le_max_right f1 f2) hev2]
      | _ =>
        simp only [Option.some.injEq, Prod.mk.injEq] at h
        rcases h with ⟨rfl, rfl⟩
        refine ⟨hne1, f1 + 1, obls1, ?_, obls_all_mono (Nat.le_succ _) hobls1⟩
        simp only [evalStmt, hev1]

theorem checkAll_sound (env : Env) (callDepth : Nat) :
    (∀ e s r, checkExpr env callDepth e s = some r → ExprSound env e s r) ∧
    (∀ inCall st s status s', checkStmt env callDepth inCall st s = some (status, s') →
      StmtSound env inCall st s status s') := by
  induction callDepth with
  | zero =>
    have hE := (checkExpr_sound_step env 0 (fun _ _ _ h => by omega) (fun _ _ _ _ _ h => by omega)).1
    have hS := checkStmt_sound_step env 0 (fun _ _ _ h => by omega) (fun _ _ _ _ _ h => by omega)
    exact ⟨hE, hS⟩
  | succ d ih =>
    have hE := (checkExpr_sound_step env (d + 1) (fun e s r _ => ih.1 e s r) (fun ic st s st' s' _ => ih.2 ic st s st' s')).1
    have hS := checkStmt_sound_step env (d + 1) (fun e s r _ => ih.1 e s r) (fun ic st s st' s' _ => ih.2 ic st s st' s')
    exact ⟨hE, hS⟩

theorem checker_sound_and_terminating (prog : Program) (initial : State)
    (hCheck : checkProgram prog initial = true) :
    ∃ minFuel result,
      (∀ fuel, minFuel ≤ fuel → runProgram prog fuel initial = some result) ∧
      result.status ≠ .preFailed ∧
      (∀ fuel, minFuel ≤ fuel →
        result.obls.all (Obligation.holdsAt prog.env fuel) = true) := by
  unfold checkProgram at hCheck
  cases hc : checkStmt prog.env (prog.env.verbs.length + prog.env.workouts.length + 2) false prog.main initial with
  | none => simp [hc] at hCheck
  | some pair =>
    rcases pair with ⟨status, s'⟩
    have hSound := (checkAll_sound prog.env _).2 false prog.main initial status s' hc
    rcases hSound with ⟨hne, fuel0, obls, hev, hobls⟩
    refine ⟨fuel0, ⟨status, s', obls⟩, ?_, hne, ?_⟩
    · intro fuel hle
      exact evalStmt_mono hle hev
    · intro fuel hle
      exact obls_all_mono hle hobls

theorem every_run_sound (prog : Program) (initial : State)
    (hCheck : checkProgram prog initial = true)
    (fuel : Nat) (result : ExecResult)
    (hRun : runProgram prog fuel initial = some result) :
    result.status ≠ .preFailed ∧
    ∃ minFuel, ∀ f, minFuel ≤ f →
      result.obls.all (Obligation.holdsAt prog.env f) = true := by
  rcases checker_sound_and_terminating prog initial hCheck with ⟨minFuel, expected, hTerm, hne, hObls⟩
  have hSame : result = expected := by
    have h1 : runProgram prog (max fuel minFuel) initial = some result :=
      evalStmt_mono (Nat.le_max_left fuel minFuel) hRun
    have h2 : runProgram prog (max fuel minFuel) initial = some expected :=
      hTerm (max fuel minFuel) (Nat.le_max_right fuel minFuel)
    rw [h1] at h2
    exact Option.some.inj h2
  subst hSame
  exact ⟨hne, minFuel, hObls⟩

theorem while_inductive_sound (env : Env) (inCall : Bool)
    (cond inv measure : Expr) (body : Stmt)
    (hCondDet : ∀ s, (∃ f obls, evalExpr env f inv s = .ok (.bool true) obls) →
      ∃ f obls b, evalExpr env f cond s = .ok (.bool b) obls ∧ obls.all (Obligation.holdsAt env f) = true)
    (hStep : ∀ s,
      (∃ f obls, evalExpr env f inv s = .ok (.bool true) obls) →
      (∃ f obls, evalExpr env f cond s = .ok (.bool true) obls) →
      ∃ m fM,
        evalExpr env fM measure s = .ok (.num m) [] ∧
        ¬ (m < 0) ∧
        ∃ fB st1 s1 oblsB,
          evalStmt env fB inCall body s = some ⟨st1, s1, oblsB⟩ ∧
          st1 ≠ .preFailed ∧
          oblsB.all (Obligation.holdsAt env fB) = true ∧
          (st1 = .normal →
            (∃ fI oblsI, evalExpr env fI inv s1 = .ok (.bool true) oblsI) ∧
            ∃ m' fM', evalExpr env fM' measure s1 = .ok (.num m') [] ∧ m' + 1 ≤ m)) :
    ∀ s, (∃ f obls, evalExpr env f inv s = .ok (.bool true) obls) →
      ∃ fuel res,
        evalStmt env fuel inCall (.whileLoop cond inv measure body) s = some res ∧
        res.status ≠ .preFailed ∧
        res.obls.all (Obligation.holdsAt env fuel) = true := by
  have hAux : ∀ rank s,
      (∃ f obls, evalExpr env f inv s = .ok (.bool true) obls) →
      (∀ fM m, evalExpr env fM measure s = .ok (.num m) [] → measureRank m ≤ rank) →
      ∃ fuel res,
        evalWhile env fuel inCall cond inv measure body s = some res ∧
        res.status ≠ .preFailed ∧
        res.obls.all (Obligation.holdsAt env fuel) = true := by
    intro rank
    induction rank with
    | zero =>
      intro s hInvS hRank
      rcases hCondDet s hInvS with ⟨fc, oblsC, b, hevC, hoblsC⟩
      cases b with
      | false =>
        refine ⟨fc + 1, ⟨.normal, s, oblsC⟩, ?_, (by intro hx; cases hx), obls_all_mono (Nat.le_succ _) hoblsC⟩
        simp only [evalWhile, hevC]
      | true =>
        rcases hStep s hInvS ⟨fc, oblsC, hevC⟩ with ⟨m, fM, hevM, hmNonneg, _⟩
        have hle := hRank fM m hevM
        unfold measureRank at hle
        simp only [hmNonneg, ↓reduceIte] at hle
        omega
    | succ k ih =>
      intro s hInvS hRank
      rcases hCondDet s hInvS with ⟨fc, oblsC, b, hevC, hoblsC⟩
      cases b with
      | false =>
        refine ⟨fc + 1, ⟨.normal, s, oblsC⟩, ?_, (by intro hx; cases hx), obls_all_mono (Nat.le_succ _) hoblsC⟩
        simp only [evalWhile, hevC]
      | true =>
        rcases hStep s hInvS ⟨fc, oblsC, hevC⟩ with ⟨m, fM, hevM, hmNonneg, fb, st1, s1, oblsB, hevB, hneB, hoblsB, hNorm⟩
        cases st1 with
        | normal =>
          rcases hNorm rfl with ⟨hInvS1, m', fM', hevM', hDrop⟩
          have hRank1 : ∀ f2 m2, evalExpr env f2 measure s1 = .ok (.num m2) [] → measureRank m2 ≤ k := by
            intro f2 m2 hev2
            have heq : m2 = m' := by
              have h1 := evalExpr_mono (Nat.le_max_left f2 fM') (by rw [hev2]; intro hx; cases hx)
              have h2 := evalExpr_mono (Nat.le_max_right f2 fM') (by rw [hevM']; intro hx; cases hx)
              rw [hev2] at h1
              rw [hevM'] at h2
              rw [h1] at h2
              injection h2 with hval _
              injection hval
            rw [heq]
            have hlt : measureRank m' < measureRank m := measureRank_lt hmNonneg hDrop
            have hle : measureRank m ≤ k + 1 := hRank fM m hevM
            omega
          rcases ih s1 hInvS1 hRank1 with ⟨fw, resW, hevW, hneW, hoblsW⟩
          rcases hInvS1 with ⟨fi, oblsI, hevI⟩
          let fm := max (max fc fb) (max fi fw)
          refine ⟨fm + 1, ⟨resW.status, resW.state, oblsC ++ oblsB ++ [⟨inv, s1⟩] ++ resW.obls⟩, ?_, hneW, ?_⟩
          · have hlc : fc ≤ fm := Nat.le_trans (Nat.le_max_left fc fb) (Nat.le_max_left _ _)
            have hlb : fb ≤ fm := Nat.le_trans (Nat.le_max_right fc fb) (Nat.le_max_left _ _)
            have hlw : fw ≤ fm := Nat.le_trans (Nat.le_max_right fi fw) (Nat.le_max_right _ _)
            simp only [evalWhile]
            simp only [evalExpr_mono hlc (by rw [hevC]; intro hx; cases hx), hevC, evalStmt_mono hlb hevB, evalWhile_mono hlw hevW]
          · have hlc : fc ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fc fb) (Nat.le_max_left _ _)) (Nat.le_succ _)
            have hlb : fb ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fc fb) (Nat.le_max_left _ _)) (Nat.le_succ _)
            have hli : fi ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_left fi fw) (Nat.le_max_right _ _)) (Nat.le_succ _)
            have hlw : fw ≤ fm + 1 := Nat.le_trans (Nat.le_trans (Nat.le_max_right fi fw) (Nat.le_max_right _ _)) (Nat.le_succ _)
            have hoi : Obligation.holdsAt env (fm + 1) ⟨inv, s1⟩ = true := by
              unfold Obligation.holdsAt
              rw [evalExpr_mono hli (by rw [hevI]; intro hx; cases hx), hevI]
            simp [List.all_append, obls_all_mono hlc hoblsC, obls_all_mono hlb hoblsB, hoi, obls_all_mono hlw hoblsW]
        | returned rv =>
          let fm := max fc fb
          refine ⟨fm + 1, ⟨.returned rv, s1, oblsC ++ oblsB⟩, ?_, hneB, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsC hoblsB)⟩
          simp only [evalWhile]
          dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fc fb) (by rw [hevC]; intro hx; cases hx), hevC, evalStmt_mono (Nat.le_max_right fc fb) hevB]
        | runtimeFail =>
          let fm := max fc fb
          refine ⟨fm + 1, ⟨.runtimeFail, s1, oblsC ++ oblsB⟩, ?_, hneB, obls_all_mono (Nat.le_succ fm) (obls_append_all hoblsC hoblsB)⟩
          simp only [evalWhile]
          dsimp only [fm]; simp only [evalExpr_mono (Nat.le_max_left fc fb) (by rw [hevC]; intro hx; cases hx), hevC, evalStmt_mono (Nat.le_max_right fc fb) hevB]
        | preFailed =>
          exact False.elim (hneB rfl)
  intro s hInvS
  rcases hCondDet s hInvS with ⟨fc, oblsC, b, hevC, hoblsC⟩
  rcases hInvS with ⟨fi, oblsI, hevI⟩
  cases b with
  | false =>
    let fm := max fi fc
    refine ⟨fm + 2, ⟨.normal, s, [⟨inv, s⟩] ++ oblsC⟩, ?_, (by intro hx; cases hx), ?_⟩
    · simp only [evalStmt, evalWhile]
      rw [evalExpr_mono (Nat.le_max_right fi fc) (by rw [hevC]; intro hx; cases hx), hevC]
    · have hli : fi ≤ fm + 2 := Nat.le_trans (Nat.le_max_left fi fc) (Nat.le_add_right fm 2)
      have hlc : fc ≤ fm + 2 := Nat.le_trans (Nat.le_max_right fi fc) (Nat.le_add_right fm 2)
      have hoi : Obligation.holdsAt env (fm + 2) ⟨inv, s⟩ = true := by
        unfold Obligation.holdsAt
        rw [evalExpr_mono hli (by rw [hevI]; intro hx; cases hx), hevI]
      simp [hoi, obls_all_mono hlc hoblsC]
  | true =>
    rcases hStep s ⟨fi, oblsI, hevI⟩ ⟨fc, oblsC, hevC⟩ with ⟨m, fM, hevM, _, _⟩
    have hRank : ∀ f2 m2, evalExpr env f2 measure s = .ok (.num m2) [] → measureRank m2 ≤ measureRank m := by
      intro f2 m2 hev2
      have heq : m2 = m := by
        have h1 := evalExpr_mono (Nat.le_max_left f2 fM) (by rw [hev2]; intro hx; cases hx)
        have h2 := evalExpr_mono (Nat.le_max_right f2 fM) (by rw [hevM]; intro hx; cases hx)
        rw [hev2] at h1
        rw [hevM] at h2
        rw [h1] at h2
        injection h2 with hval _
        injection hval
      subst heq
      exact Nat.le_refl _
    rcases hAux (measureRank m) s ⟨fi, oblsI, hevI⟩ hRank with ⟨fw, resW, hevW, hneW, hoblsW⟩
    let fm := max fi fw
    refine ⟨fm + 1, ⟨resW.status, resW.state, [⟨inv, s⟩] ++ resW.obls⟩, ?_, hneW, ?_⟩
    · simp only [evalStmt]
      rw [evalWhile_mono (Nat.le_max_right fi fw) hevW]
    · have hli : fi ≤ fm + 1 := Nat.le_trans (Nat.le_max_left fi fw) (Nat.le_succ _)
      have hlw : fw ≤ fm + 1 := Nat.le_trans (Nat.le_max_right fi fw) (Nat.le_succ _)
      have hoi : Obligation.holdsAt env (fm + 1) ⟨inv, s⟩ = true := by
        unfold Obligation.holdsAt
        rw [evalExpr_mono hli (by rw [hevI]; intro hx; cases hx), hevI]
      simp [hoi, obls_all_mono hlw hoblsW]

end EnglishScriptSemantics

namespace EnglishScriptSymbolic

open EnglishScriptSemantics

abbrev SymId := Nat

structure LinExpr where
  const : Rat
  terms : List (SymId × Rat)
  deriving BEq, DecidableEq, Repr

def evalTerms (ρ : SymId → Rat) : List (SymId × Rat) → Rat
  | [] => 0
  | (x, c) :: rest => c * ρ x + evalTerms ρ rest

def LinExpr.eval (ρ : SymId → Rat) (e : LinExpr) : Rat :=
  e.const + evalTerms ρ e.terms

def addTerm (x : SymId) (c : Rat) : List (SymId × Rat) → List (SymId × Rat)
  | [] => if c == 0 then [] else [(x, c)]
  | (y, d) :: rest =>
    if x == y then
      if c + d == 0 then rest else (y, c + d) :: rest
    else
      (y, d) :: addTerm x c rest

def mergeTerms : List (SymId × Rat) → List (SymId × Rat) → List (SymId × Rat)
  | [], acc => acc
  | (x, c) :: rest, acc => mergeTerms rest (addTerm x c acc)

def scaleTerms (k : Rat) : List (SymId × Rat) → List (SymId × Rat)
  | [] => []
  | (x, c) :: rest => addTerm x (k * c) (scaleTerms k rest)

def LinExpr.zero : LinExpr := ⟨0, []⟩
def LinExpr.ofRat (r : Rat) : LinExpr := ⟨r, []⟩
def LinExpr.ofVar (x : SymId) : LinExpr := ⟨0, [(x, 1)]⟩
def LinExpr.add (a b : LinExpr) : LinExpr := ⟨a.const + b.const, mergeTerms a.terms b.terms⟩
def LinExpr.scale (k : Rat) (a : LinExpr) : LinExpr := ⟨k * a.const, scaleTerms k a.terms⟩
def LinExpr.neg (a : LinExpr) : LinExpr := a.scale (-1)
def LinExpr.sub (a b : LinExpr) : LinExpr := a.add b.neg

structure LinFact where
  expr : LinExpr
  strict : Bool
  deriving BEq, DecidableEq, Repr

def LinFact.holds (ρ : SymId → Rat) (f : LinFact) : Prop :=
  if f.strict then 0 < f.expr.eval ρ else 0 ≤ f.expr.eval ρ

def LinFact.negate (f : LinFact) : LinFact :=
  ⟨f.expr.neg, !f.strict⟩

abbrev FarkasCert := List (Nat × Rat)
abbrev CertPool := List FarkasCert

def evalCert (facts : List LinFact) : FarkasCert → Option (LinExpr × Bool)
  | [] => some (LinExpr.zero, false)
  | (idx, c) :: rest =>
    match facts[idx]? with
    | none => none
    | some f =>
      if decide (0 ≤ c) then
        match evalCert facts rest with
        | none => none
        | some (acc, anyStrict) =>
          let nextStrict := anyStrict || (decide (0 < c) && f.strict)
          some (acc.add (f.expr.scale c), nextStrict)
      else none

def checkFarkasUnsat (facts : List LinFact) (cert : FarkasCert) : Bool :=
  match evalCert facts cert with
  | none => false
  | some (comb, anyStrict) =>
    comb.terms.isEmpty && (decide (comb.const < 0) || (anyStrict && comb.const == 0))

def trivialCerts (n : Nat) : List FarkasCert :=
  let singles := (List.range n).map (fun i => [(i, 1)])
  let pairs := (List.range n).flatMap (fun i => (List.range n).map (fun j => [(i, 1), (j, 1)]))
  singles ++ pairs

def checkLinUnsat (facts : List LinFact) (pool : CertPool) : Bool :=
  (trivialCerts facts.length).any (checkFarkasUnsat facts) ||
  pool.any (checkFarkasUnsat facts)

theorem evalTerms_addTerm (ρ : SymId → Rat) (x : SymId) (c : Rat) (ts : List (SymId × Rat)) :
    evalTerms ρ (addTerm x c ts) = c * ρ x + evalTerms ρ ts := by
  induction ts with
  | nil =>
    unfold addTerm
    by_cases hc : c == 0
    · have h0 : c = 0 := beq_iff_eq.mp hc
      simp [h0, evalTerms, Rat.add_zero]
    · simp [hc, evalTerms]
  | cons p rest ih =>
    rcases p with ⟨y, d⟩
    unfold addTerm
    by_cases hxy : x == y
    · have heq : x = y := beq_iff_eq.mp hxy
      subst heq
      simp only [hxy, ↓reduceIte]
      by_cases hcd : c + d == 0
      · have h0 : c + d = 0 := beq_iff_eq.mp hcd
        simp only [hcd, ↓reduceIte, evalTerms]
        have : c * ρ x + (d * ρ x + evalTerms ρ rest) = (c + d) * ρ x + evalTerms ρ rest := by
          rw [Rat.add_mul, Rat.add_assoc]
        rw [this, h0, Rat.zero_mul, Rat.zero_add]
      · simp only [hcd, Bool.false_eq_true, ↓reduceIte, evalTerms]
        rw [Rat.add_mul, Rat.add_assoc]
    · simp only [hxy, Bool.false_eq_true, ↓reduceIte, evalTerms, ih]
      rw [← Rat.add_assoc, ← Rat.add_assoc, Rat.add_comm (d * ρ y) (c * ρ x)]

theorem evalTerms_mergeTerms (ρ : SymId → Rat) (a b : List (SymId × Rat)) :
    evalTerms ρ (mergeTerms a b) = evalTerms ρ a + evalTerms ρ b := by
  induction a generalizing b with
  | nil => simp [mergeTerms, evalTerms, Rat.zero_add]
  | cons p rest ih =>
    rcases p with ⟨x, c⟩
    simp only [mergeTerms, evalTerms, ih, evalTerms_addTerm]
    rw [Rat.add_left_comm, ← Rat.add_assoc]

theorem evalTerms_scaleTerms (ρ : SymId → Rat) (k : Rat) (ts : List (SymId × Rat)) :
    evalTerms ρ (scaleTerms k ts) = k * evalTerms ρ ts := by
  induction ts with
  | nil => simp [scaleTerms, evalTerms]
  | cons p rest ih =>
    rcases p with ⟨x, c⟩
    simp only [scaleTerms, evalTerms, evalTerms_addTerm, ih]
    rw [Rat.mul_add, Rat.mul_assoc]

theorem linExpr_eval_add (ρ : SymId → Rat) (a b : LinExpr) :
    (a.add b).eval ρ = a.eval ρ + b.eval ρ := by
  simp only [LinExpr.eval, LinExpr.add, evalTerms_mergeTerms]
  rw [Rat.add_assoc, Rat.add_assoc, Rat.add_left_comm b.const (evalTerms ρ a.terms)]

theorem linExpr_eval_scale (ρ : SymId → Rat) (k : Rat) (a : LinExpr) :
    (a.scale k).eval ρ = k * a.eval ρ := by
  simp only [LinExpr.eval, LinExpr.scale, evalTerms_scaleTerms, Rat.mul_add]

theorem linExpr_eval_neg (ρ : SymId → Rat) (a : LinExpr) :
    a.neg.eval ρ = -(a.eval ρ) := by
  simp only [LinExpr.neg, linExpr_eval_scale, Rat.neg_mul, Rat.one_mul]

theorem linExpr_eval_sub (ρ : SymId → Rat) (a b : LinExpr) :
    (a.sub b).eval ρ = a.eval ρ - b.eval ρ := by
  simp only [LinExpr.sub, linExpr_eval_add, linExpr_eval_neg, Rat.sub_eq_add_neg]

theorem rat_mul_nonneg {a b : Rat} (ha : 0 ≤ a) (hb : 0 ≤ b) : 0 ≤ a * b := by
  have := Rat.mul_le_mul_of_nonneg_left hb ha
  simpa using this

theorem rat_mul_pos {a b : Rat} (ha : 0 < a) (hb : 0 < b) : 0 < a * b := by
  have := Rat.mul_lt_mul_of_pos_left hb ha
  simpa using this

theorem rat_add_nonneg {a b : Rat} (ha : 0 ≤ a) (hb : 0 ≤ b) : 0 ≤ a + b := by
  have h1 := Rat.add_le_add_left (c := a).mpr hb
  rw [Rat.add_zero] at h1
  exact Std.le_trans ha h1

theorem rat_add_pos_of_pos_of_nonneg {a b : Rat} (ha : 0 < a) (hb : 0 ≤ b) : 0 < a + b := by
  have h1 := Rat.add_le_add_left (c := a).mpr hb
  rw [Rat.add_zero] at h1
  exact Std.lt_of_lt_of_le ha h1

theorem rat_add_pos_of_nonneg_of_pos {a b : Rat} (ha : 0 ≤ a) (hb : 0 < b) : 0 < a + b := by
  rw [Rat.add_comm]
  exact rat_add_pos_of_pos_of_nonneg hb ha

theorem evalCert_sound (ρ : SymId → Rat) (facts : List LinFact)
    (hFacts : ∀ f ∈ facts, f.holds ρ) :
    ∀ cert comb anyStrict,
      evalCert facts cert = some (comb, anyStrict) →
      (0 ≤ comb.eval ρ) ∧ (anyStrict = true → 0 < comb.eval ρ) := by
  intro cert
  induction cert with
  | nil =>
    intro comb anyStrict h
    simp only [evalCert, Option.some.injEq, Prod.mk.injEq] at h
    rcases h with ⟨rfl, rfl⟩
    exact ⟨by simp [LinExpr.eval, LinExpr.zero, evalTerms, Rat.add_zero], by intro hc; cases hc⟩
  | cons entry rest ih =>
    rcases entry with ⟨idx, c⟩
    intro comb anyStrict h
    simp only [evalCert] at h
    cases hf : facts[idx]? with
    | none => simp [hf] at h
    | some f =>
      simp only [hf] at h
      by_cases hc : decide (0 ≤ c)
      · simp only [hc, ↓reduceIte] at h
        cases hr : evalCert facts rest with
        | none => simp [hr] at h
        | some pair =>
          rcases pair with ⟨acc, sRest⟩
          simp only [hr, Option.some.injEq, Prod.mk.injEq] at h
          rcases h with ⟨rfl, rfl⟩
          have hcNonneg : 0 ≤ c := of_decide_eq_true hc
          have hfMem : f ∈ facts := List.mem_of_getElem? hf
          have hfHolds : f.holds ρ := hFacts f hfMem
          have hfNonneg : 0 ≤ f.expr.eval ρ := by
            unfold LinFact.holds at hfHolds
            cases hst : f.strict <;> simp [hst] at hfHolds
            · exact hfHolds
            · exact Rat.le_of_lt hfHolds
          rcases ih acc sRest hr with ⟨hAccGe, hAccGt⟩
          rw [linExpr_eval_add, linExpr_eval_scale]
          refine ⟨rat_add_nonneg hAccGe (rat_mul_nonneg hcNonneg hfNonneg), ?_⟩
          intro hStrict
          simp only [Bool.or_eq_true, Bool.and_eq_true, decide_eq_true_eq] at hStrict
          cases hStrict with
          | inl hs => exact rat_add_pos_of_pos_of_nonneg (hAccGt hs) (rat_mul_nonneg hcNonneg hfNonneg)
          | inr hs =>
            have hfPos : 0 < f.expr.eval ρ := by
              unfold LinFact.holds at hfHolds
              simpa [hs.2] using hfHolds
            exact rat_add_pos_of_nonneg_of_pos hAccGe (rat_mul_pos hs.1 hfPos)
      · simp [hc] at h

theorem checkFarkasUnsat_sound (ρ : SymId → Rat) (facts : List LinFact) (cert : FarkasCert)
    (hCheck : checkFarkasUnsat facts cert = true)
    (hFacts : ∀ f ∈ facts, f.holds ρ) : False := by
  unfold checkFarkasUnsat at hCheck
  cases he : evalCert facts cert with
  | none => simp [he] at hCheck
  | some pair =>
    rcases pair with ⟨comb, anyStrict⟩
    simp only [he, Bool.and_eq_true, Bool.or_eq_true, decide_eq_true_eq] at hCheck
    rcases hCheck with ⟨hEmpty, hNeg⟩
    have hTerms : comb.terms = [] := List.isEmpty_iff.mp hEmpty
    have hEval : comb.eval ρ = comb.const := by simp [LinExpr.eval, hTerms, evalTerms, Rat.add_zero]
    rcases evalCert_sound ρ facts hFacts cert comb anyStrict he with ⟨hGe, hGt⟩
    rw [hEval] at hGe hGt
    cases hNeg with
    | inl hLt => exact Rat.not_lt.mpr hGe hLt
    | inr hEq =>
      have h0 : comb.const = 0 := beq_iff_eq.mp hEq.2
      have hPos : 0 < comb.const := hGt hEq.1
      rw [h0] at hPos
      exact Rat.lt_irrefl hPos

theorem checkLinUnsat_sound (ρ : SymId → Rat) (facts : List LinFact) (pool : CertPool)
    (hCheck : checkLinUnsat facts pool = true)
    (hFacts : ∀ f ∈ facts, f.holds ρ) : False := by
  unfold checkLinUnsat at hCheck
  simp only [Bool.or_eq_true, List.any_eq_true] at hCheck
  cases hCheck with
  | inl h =>
    rcases h with ⟨cert, _, hCert⟩
    exact checkFarkasUnsat_sound ρ facts cert hCert hFacts
  | inr h =>
    rcases h with ⟨cert, _, hCert⟩
    exact checkFarkasUnsat_sound ρ facts cert hCert hFacts

theorem linFact_negate_iff (ρ : SymId → Rat) (f : LinFact) :
    f.negate.holds ρ ↔ ¬ f.holds ρ := by
  unfold LinFact.holds LinFact.negate
  cases f.strict with
  | false =>
    simp only [Bool.not_false, ↓reduceIte, linExpr_eval_neg]
    constructor
    · intro hPos hGe
      have := rat_add_pos_of_pos_of_nonneg hPos hGe
      simp [Rat.neg_add_cancel] at this
    · intro hNotGe
      have hLt : f.expr.eval ρ < 0 := Rat.not_le.mp hNotGe
      have := Rat.add_lt_add_right (c := -f.expr.eval ρ).mpr hLt
      simpa [Rat.add_neg_cancel, Rat.zero_add] using this
  | true =>
    simp only [Bool.not_true, ↓reduceIte, linExpr_eval_neg]
    constructor
    · intro hGe hPos
      have := rat_add_pos_of_nonneg_of_pos hGe hPos
      simp [Rat.neg_add_cancel] at this
    · intro hNotPos
      have hLe : f.expr.eval ρ ≤ 0 := Rat.not_lt.mp hNotPos
      have := Rat.add_le_add_right (c := -f.expr.eval ρ).mpr hLe
      simpa [Rat.add_neg_cancel, Rat.zero_add] using this

inductive SymBool where
  | lit : Bool → SymBool
  | var : SymId → SymBool
  | lin : LinFact → SymBool
  | eqThing : SymId → SymId → SymBool
  | not : SymBool → SymBool
  | and : SymBool → SymBool → SymBool
  | or : SymBool → SymBool → SymBool
  deriving BEq, DecidableEq, Repr

inductive SymVal where
  | num : LinExpr → SymVal
  | bool : SymBool → SymVal
  | text : String → SymVal
  | thing : SymId → SymVal
  deriving BEq, DecidableEq, Repr

structure Valuation where
  num : SymId → Rat
  bool : SymId → Bool
  thing : SymId → ThingId

def Valuation.setNum (ρ : Valuation) (id : SymId) (r : Rat) : Valuation :=
  { ρ with num := fun k => if k == id then r else ρ.num k }

def Valuation.setBool (ρ : Valuation) (id : SymId) (b : Bool) : Valuation :=
  { ρ with bool := fun k => if k == id then b else ρ.bool k }

def Valuation.setThing (ρ : Valuation) (id : SymId) (t : ThingId) : Valuation :=
  { ρ with thing := fun k => if k == id then t else ρ.thing k }

def SymBool.eval (ρ : Valuation) : SymBool → Bool
  | .lit b => b
  | .var x => ρ.bool x
  | .lin f => if f.strict then decide (0 < f.expr.eval ρ.num) else decide (0 ≤ f.expr.eval ρ.num)
  | .eqThing t1 t2 => ρ.thing t1 == ρ.thing t2
  | .not inner => !(inner.eval ρ)
  | .and l r => l.eval ρ && r.eval ρ
  | .or l r => l.eval ρ || r.eval ρ

def SymVal.eval (ρ : Valuation) : SymVal → Val
  | .num e => .num (e.eval ρ.num)
  | .bool b => .bool (b.eval ρ)
  | .text s => .text s
  | .thing t => .thing (ρ.thing t)

def SymVal.sameKind : SymVal → SymVal → Bool
  | .num _, .num _ => true
  | .bool _, .bool _ => true
  | .text _, .text _ => true
  | .thing _, .thing _ => true
  | _, _ => false

theorem symBool_lin_eval_true (ρ : Valuation) (f : LinFact) :
    (SymBool.lin f).eval ρ = true ↔ f.holds ρ.num := by
  unfold SymBool.eval LinFact.holds
  cases f.strict <;> simp

theorem symBool_lin_eval_false (ρ : Valuation) (f : LinFact) :
    (SymBool.lin f).eval ρ = false ↔ f.negate.holds ρ.num := by
  rw [linFact_negate_iff, ← symBool_lin_eval_true]
  cases (SymBool.lin f).eval ρ <;> simp

inductive ValKind where
  | num
  | bool
  | text
  | thing
  deriving BEq, DecidableEq, Repr

def valKind : Val → ValKind
  | .num _ => .num
  | .bool _ => .bool
  | .text _ => .text
  | .thing _ => .thing

def SymVal.kind : SymVal → ValKind
  | .num _ => .num
  | .bool _ => .bool
  | .text _ => .text
  | .thing _ => .thing

theorem symVal_eval_kind (ρ : Valuation) (sv : SymVal) : valKind (sv.eval ρ) = sv.kind := by
  cases sv <;> rfl

theorem val_beq_iff (a b : Val) : (a == b) = true ↔ a = b := by
  cases a <;> cases b <;> simp [BEq.beq, instBEqVal.beq]

theorem val_beq_self (a : Val) : (a == a) = true :=
  (val_beq_iff a a).mpr rfl

theorem val_beq_false_of_ne {a b : Val} (h : a ≠ b) : (a == b) = false := by
  cases hb : (a == b) with
  | false => rfl
  | true => exact False.elim (h ((val_beq_iff a b).mp hb))

structure SymState where
  globals : List (Name × SymVal)
  locals : List (Name × Option SymVal)
  maybeLocals : List Name
  heap : List ((SymId × Name) × SymVal)
  oldGlobals : List (Name × SymVal)
  oldHeap : List ((SymId × Name) × SymVal)
  answer : Option SymVal
  linFacts : List LinFact
  boolFacts : List (SymId × Bool)
  thingEqs : List (SymId × SymId)
  thingNeqs : List (SymId × SymId)
  namedThings : List (ThingId × SymId)
  nextId : SymId
  deriving Repr

def SymState.empty : SymState :=
  ⟨[], [], [], [], [], [], none, [], [], [], [], [], 0⟩

def assocRemove {α β : Type} [BEq α] (xs : List (α × β)) (k : α) : List (α × β) :=
  xs.filter (fun p => !(p.1 == k))

def SymState.getVar (sym : SymState) (x : Name) : Option SymVal :=
  match assocGet sym.locals x with
  | some (some sv) => some sv
  | some none => none
  | none => if sym.maybeLocals.contains x then none else assocGet sym.globals x

def SymState.setVar (sym : SymState) (x : Name) (v : SymVal) (isLet : Bool) (inCall : Bool) : SymState :=
  if inCall then
    if isLet || assocHas sym.locals x then
      { sym with locals := assocSet sym.locals x (some v) }
    else if sym.maybeLocals.contains x then
      { sym with globals := assocRemove sym.globals x }
    else
      { sym with globals := assocSet sym.globals x v }
  else
    { sym with globals := assocSet sym.globals x v }

def SymState.knownEq (sym : SymState) (t1 t2 : SymId) : Bool :=
  t1 == t2 || sym.thingEqs.any (fun (a, b) => (a == t1 && b == t2) || (a == t2 && b == t1))

def SymState.knownNeq (sym : SymState) (t1 t2 : SymId) : Bool :=
  sym.thingNeqs.any (fun (a, b) => (a == t1 && b == t2) || (a == t2 && b == t1))

def SymState.getField (sym : SymState) (tid : SymId) (f : Name) : Option SymVal :=
  match sym.heap.find? (fun ((t, fn), _) => fn == f && sym.knownEq t tid) with
  | some (_, v) => some v
  | none => none

def SymState.getOldField (sym : SymState) (tid : SymId) (f : Name) : Option SymVal :=
  match sym.oldHeap.find? (fun ((t, fn), _) => fn == f && sym.knownEq t tid) with
  | some (_, v) => some v
  | none => none

def SymState.matches (ρ : Valuation) (sym : SymState) (s : State) : Prop :=
  (∀ f ∈ sym.linFacts, f.holds ρ.num) ∧
  (∀ p ∈ sym.boolFacts, ρ.bool p.1 = p.2) ∧
  (∀ p ∈ sym.thingEqs, ρ.thing p.1 = ρ.thing p.2) ∧
  (∀ p ∈ sym.thingNeqs, ρ.thing p.1 ≠ ρ.thing p.2) ∧
  (∀ p ∈ sym.namedThings, ρ.thing p.2 = p.1) ∧
  (∀ x sv, assocGet sym.globals x = some sv → assocGet s.globals x = some (sv.eval ρ)) ∧
  (∀ x opt, assocGet sym.locals x = some opt →
    match opt with
    | some sv => assocGet s.locals x = some (sv.eval ρ)
    | none => assocHas s.locals x = true) ∧
  (∀ x, assocHas sym.locals x = false → ¬ (x ∈ sym.maybeLocals) → assocHas s.locals x = false) ∧
  (∀ p ∈ sym.heap, s.getField (ρ.thing p.1.1) p.1.2 = some (p.2.eval ρ)) ∧
  (∀ x sv, assocGet sym.oldGlobals x = some sv → assocGet s.oldGlobals x = some (sv.eval ρ)) ∧
  (∀ p ∈ sym.oldHeap, s.getOldField (ρ.thing p.1.1) p.1.2 = some (p.2.eval ρ)) ∧
  (∀ sv, sym.answer = some sv → s.answer = some (sv.eval ρ))

def symTermsLt (n : SymId) (ts : List (SymId × Rat)) : Prop :=
  ∀ p ∈ ts, p.1 < n

def symLinLt (n : SymId) (e : LinExpr) : Prop :=
  symTermsLt n e.terms

def symBoolLt (n : SymId) : SymBool → Prop
  | .lit _ => True
  | .var x => x < n
  | .lin f => symLinLt n f.expr
  | .eqThing a b => a < n ∧ b < n
  | .not inner => symBoolLt n inner
  | .and l r => symBoolLt n l ∧ symBoolLt n r
  | .or l r => symBoolLt n l ∧ symBoolLt n r

def symValLt (n : SymId) : SymVal → Prop
  | .num e => symLinLt n e
  | .bool b => symBoolLt n b
  | .text _ => True
  | .thing t => t < n

def SymState.bounded (sym : SymState) : Prop :=
  (∀ f ∈ sym.linFacts, symLinLt sym.nextId f.expr) ∧
  (∀ p ∈ sym.boolFacts, p.1 < sym.nextId) ∧
  (∀ p ∈ sym.thingEqs, p.1 < sym.nextId ∧ p.2 < sym.nextId) ∧
  (∀ p ∈ sym.thingNeqs, p.1 < sym.nextId ∧ p.2 < sym.nextId) ∧
  (∀ p ∈ sym.namedThings, p.2 < sym.nextId) ∧
  (∀ p ∈ sym.globals, symValLt sym.nextId p.2) ∧
  (∀ p ∈ sym.locals, ∀ sv, p.2 = some sv → symValLt sym.nextId sv) ∧
  (∀ p ∈ sym.heap, p.1.1 < sym.nextId ∧ symValLt sym.nextId p.2) ∧
  (∀ p ∈ sym.oldGlobals, symValLt sym.nextId p.2) ∧
  (∀ p ∈ sym.oldHeap, p.1.1 < sym.nextId ∧ symValLt sym.nextId p.2) ∧
  (∀ sv, sym.answer = some sv → symValLt sym.nextId sv)

def SymState.addLinFact (pool : CertPool) (sym : SymState) (f : LinFact) : List SymState :=
  let facts' := f :: sym.linFacts
  if checkLinUnsat facts' pool then [] else [{ sym with linFacts := facts' }]

def SymState.addBoolFact (sym : SymState) (x : SymId) (b : Bool) : List SymState :=
  if sym.boolFacts.any (fun (k, v) => k == x && v != b) then []
  else [{ sym with boolFacts := (x, b) :: sym.boolFacts }]

def SymState.addThingEq (sym : SymState) (t1 t2 : SymId) : List SymState :=
  if sym.knownNeq t1 t2 then []
  else if t1 == t2 then [sym]
  else [{ sym with thingEqs := (t1, t2) :: sym.thingEqs }]

def SymState.addThingNeq (sym : SymState) (t1 t2 : SymId) : List SymState :=
  if sym.knownEq t1 t2 then []
  else [{ sym with thingNeqs := (t1, t2) :: sym.thingNeqs }]

def symAssumeBool (pool : CertPool) (pos : Bool) : SymBool → SymState → List SymState
  | .lit b, sym => if b == pos then [sym] else []
  | .var x, sym => sym.addBoolFact x pos
  | .lin f, sym => sym.addLinFact pool (if pos then f else f.negate)
  | .eqThing t1 t2, sym => if pos then sym.addThingEq t1 t2 else sym.addThingNeq t1 t2
  | .not inner, sym => symAssumeBool pool (!pos) inner sym
  | .and l r, sym =>
    if pos then
      (symAssumeBool pool true l sym).flatMap (symAssumeBool pool true r)
    else
      symAssumeBool pool false l sym ++ symAssumeBool pool false r sym
  | .or l r, sym =>
    if pos then
      symAssumeBool pool true l sym ++ symAssumeBool pool true r sym
    else
      (symAssumeBool pool false l sym).flatMap (symAssumeBool pool false r)

def symEntails (pool : CertPool) (sym : SymState) (b : SymBool) : Bool :=
  (symAssumeBool pool false b sym).isEmpty

theorem knownEq_sound {ρ : Valuation} {sym : SymState} {s : State}
    (hm : sym.matches ρ s) {t1 t2 : SymId} (h : sym.knownEq t1 t2 = true) :
    ρ.thing t1 = ρ.thing t2 := by
  unfold SymState.knownEq at h
  simp only [Bool.or_eq_true, beq_iff_eq, List.any_eq_true] at h
  cases h with
  | inl heq => rw [heq]
  | inr hmem =>
    rcases hmem with ⟨⟨a, b⟩, hIn, hMatch⟩
    have hab := hm.2.2.1 (a, b) hIn
    simp only [Bool.and_eq_true, beq_iff_eq] at hMatch
    cases hMatch with
    | inl h1 => rw [← h1.1, ← h1.2]; exact hab
    | inr h2 => rw [← h2.1, ← h2.2]; exact hab.symm

theorem knownNeq_sound {ρ : Valuation} {sym : SymState} {s : State}
    (hm : sym.matches ρ s) {t1 t2 : SymId} (h : sym.knownNeq t1 t2 = true) :
    ρ.thing t1 ≠ ρ.thing t2 := by
  unfold SymState.knownNeq at h
  simp only [List.any_eq_true] at h
  rcases h with ⟨⟨a, b⟩, hIn, hMatch⟩
  have hab := hm.2.2.2.1 (a, b) hIn
  simp only [Bool.or_eq_true, Bool.and_eq_true, beq_iff_eq] at hMatch
  cases hMatch with
  | inl h1 => rw [← h1.1, ← h1.2]; exact hab
  | inr h2 => rw [← h2.1, ← h2.2]; exact Ne.symm hab

theorem symAssumeBool_sound (pool : CertPool) (ρ : Valuation) (s : State) :
    ∀ b pos sym, sym.matches ρ s → b.eval ρ = pos →
      ∃ sym' ∈ symAssumeBool pool pos b sym, sym'.matches ρ s := by
  intro b
  induction b with
  | lit v =>
    intro pos sym hm hev
    simp only [SymBool.eval] at hev
    subst hev
    exact ⟨sym, by simp [symAssumeBool], hm⟩
  | var x =>
    intro pos sym hm hev
    simp only [SymBool.eval] at hev
    simp only [symAssumeBool, SymState.addBoolFact]
    by_cases hcontra : sym.boolFacts.any (fun p => p.1 == x && p.2 != pos)
    · exfalso
      simp only [List.any_eq_true, Bool.and_eq_true, beq_iff_eq, bne_iff_ne] at hcontra
      rcases hcontra with ⟨⟨k, v⟩, hIn, rfl, hne⟩
      exact hne ((hm.2.1 (k, v) hIn).symm.trans hev)
    · refine ⟨{ sym with boolFacts := (x, pos) :: sym.boolFacts }, by simp [hcontra], ?_⟩
      refine ⟨hm.1, ?_, hm.2.2⟩
      intro p hp
      cases hp with
      | head => exact hev
      | tail _ hIn => exact hm.2.1 p hIn
  | lin f =>
    intro pos sym hm hev
    simp only [symAssumeBool, SymState.addLinFact]
    have hfHolds : (if pos then f else f.negate).holds ρ.num := by
      cases pos with
      | true => exact (symBool_lin_eval_true ρ f).mp hev
      | false => exact (symBool_lin_eval_false ρ f).mp hev
    have hAll : ∀ g ∈ ((if pos then f else f.negate) :: sym.linFacts), g.holds ρ.num := by
      intro g hg
      cases hg with
      | head => exact hfHolds
      | tail _ hIn => exact hm.1 g hIn
    by_cases hunsat : checkLinUnsat ((if pos then f else f.negate) :: sym.linFacts) pool
    · exact False.elim (checkLinUnsat_sound ρ.num _ pool hunsat hAll)
    · refine ⟨{ sym with linFacts := (if pos then f else f.negate) :: sym.linFacts }, by simp [hunsat], ?_⟩
      exact ⟨hAll, hm.2⟩
  | eqThing t1 t2 =>
    intro pos sym hm hev
    simp only [SymBool.eval] at hev
    cases pos with
    | true =>
      have hEq : ρ.thing t1 = ρ.thing t2 := beq_iff_eq.mp hev
      simp only [symAssumeBool, SymState.addThingEq]
      by_cases hneq : sym.knownNeq t1 t2
      · exact False.elim (knownNeq_sound hm hneq hEq)
      · simp only [hneq, Bool.false_eq_true, ↓reduceIte]
        by_cases hsame : t1 == t2
        · exact ⟨sym, by simp [hsame], hm⟩
        · refine ⟨{ sym with thingEqs := (t1, t2) :: sym.thingEqs }, by simp [hsame], ?_⟩
          refine ⟨hm.1, hm.2.1, ?_, hm.2.2.2⟩
          intro p hp
          cases hp with
          | head => exact hEq
          | tail _ hIn => exact hm.2.2.1 p hIn
    | false =>
      have hNeq : ρ.thing t1 ≠ ρ.thing t2 := by
        intro hc
        have : (ρ.thing t1 == ρ.thing t2) = true := beq_iff_eq.mpr hc
        rw [this] at hev
        cases hev
      simp only [symAssumeBool, SymState.addThingNeq]
      by_cases heq : sym.knownEq t1 t2
      · exact False.elim (hNeq (knownEq_sound hm heq))
      · refine ⟨{ sym with thingNeqs := (t1, t2) :: sym.thingNeqs }, by simp [heq], ?_⟩
        refine ⟨hm.1, hm.2.1, hm.2.2.1, ?_, hm.2.2.2.2⟩
        intro p hp
        cases hp with
        | head => exact hNeq
        | tail _ hIn => exact hm.2.2.2.1 p hIn
  | not inner ih =>
    intro pos sym hm hev
    simp only [SymBool.eval] at hev
    have hev' : inner.eval ρ = !pos := by cases pos <;> cases h : inner.eval ρ <;> simp [h] at hev ⊢
    exact ih (!pos) sym hm hev'
  | and l r ihL ihR =>
    intro pos sym hm hev
    simp only [SymBool.eval] at hev
    cases pos with
    | true =>
      simp only [Bool.and_eq_true] at hev
      rcases ihL true sym hm hev.1 with ⟨sym1, hMem1, hm1⟩
      rcases ihR true sym1 hm1 hev.2 with ⟨sym2, hMem2, hm2⟩
      refine ⟨sym2, ?_, hm2⟩
      simp only [symAssumeBool, ↓reduceIte, List.mem_flatMap]
      exact ⟨sym1, hMem1, hMem2⟩
    | false =>
      simp only [Bool.and_eq_false_iff] at hev
      simp only [symAssumeBool, Bool.false_eq_true, ↓reduceIte, List.mem_append]
      cases hev with
      | inl hl =>
        rcases ihL false sym hm hl with ⟨sym1, hMem1, hm1⟩
        exact ⟨sym1, Or.inl hMem1, hm1⟩
      | inr hr =>
        rcases ihR false sym hm hr with ⟨sym1, hMem1, hm1⟩
        exact ⟨sym1, Or.inr hMem1, hm1⟩
  | or l r ihL ihR =>
    intro pos sym hm hev
    simp only [SymBool.eval] at hev
    cases pos with
    | true =>
      simp only [Bool.or_eq_true] at hev
      simp only [symAssumeBool, ↓reduceIte, List.mem_append]
      cases hev with
      | inl hl =>
        rcases ihL true sym hm hl with ⟨sym1, hMem1, hm1⟩
        exact ⟨sym1, Or.inl hMem1, hm1⟩
      | inr hr =>
        rcases ihR true sym hm hr with ⟨sym1, hMem1, hm1⟩
        exact ⟨sym1, Or.inr hMem1, hm1⟩
    | false =>
      simp only [Bool.or_eq_false_iff] at hev
      rcases ihL false sym hm hev.1 with ⟨sym1, hMem1, hm1⟩
      rcases ihR false sym1 hm1 hev.2 with ⟨sym2, hMem2, hm2⟩
      refine ⟨sym2, ?_, hm2⟩
      simp only [symAssumeBool, Bool.false_eq_true, ↓reduceIte, List.mem_flatMap]
      exact ⟨sym1, hMem1, hMem2⟩

theorem symEntails_sound {pool : CertPool} {ρ : Valuation} {sym : SymState} {s : State} {b : SymBool}
    (hm : sym.matches ρ s) (he : symEntails pool sym b = true) :
    b.eval ρ = true := by
  unfold symEntails at he
  have hEmpty : symAssumeBool pool false b sym = [] := List.isEmpty_iff.mp he
  cases hb : b.eval ρ with
  | true => rfl
  | false =>
    rcases symAssumeBool_sound pool ρ s b false sym hm hb with ⟨sym', hMem, _⟩
    rw [hEmpty] at hMem
    cases hMem

theorem assocGet_set_eq {α β : Type} [BEq α] [LawfulBEq α]
    (xs : List (α × β)) (k : α) (v : β) :
    assocGet (assocSet xs k v) k = some v := by
  induction xs with
  | nil => simp [assocSet, assocGet]
  | cons p rest ih =>
    rcases p with ⟨k', v'⟩
    by_cases h : k' == k
    · simp [assocSet, assocGet, h]
    · simp [assocSet, assocGet, h, ih]

theorem assocGet_set_ne {α β : Type} [BEq α] [LawfulBEq α]
    (xs : List (α × β)) {k k2 : α} (v : β) (hne : k ≠ k2) :
    assocGet (assocSet xs k v) k2 = assocGet xs k2 := by
  induction xs with
  | nil =>
    have hfalse : (k == k2) = false := beq_false_of_ne hne
    simp [assocSet, assocGet, hfalse]
  | cons p rest ih =>
    rcases p with ⟨k', v'⟩
    by_cases h1 : k' == k
    · have hk' : k' = k := beq_iff_eq.mp h1
      subst hk'
      have hfalse : (k' == k2) = false := beq_false_of_ne hne
      simp [assocSet, assocGet, hfalse]
    · by_cases h2 : k' == k2
      · simp [assocSet, assocGet, h1, h2]
      · simp [assocSet, assocGet, h1, h2, ih]

theorem assocGet_mem {α β : Type} [BEq α] [LawfulBEq α]
    {xs : List (α × β)} {k : α} {v : β} (h : assocGet xs k = some v) :
    (k, v) ∈ xs := by
  induction xs with
  | nil => simp [assocGet] at h
  | cons p rest ih =>
    rcases p with ⟨k', v'⟩
    simp only [assocGet] at h
    by_cases heq : k' == k
    · simp only [heq, ↓reduceIte] at h
      injection h with hv
      have hk : k' = k := beq_iff_eq.mp heq
      subst hk; subst hv
      exact List.Mem.head _
    · simp only [heq, Bool.false_eq_true, ↓reduceIte] at h
      exact List.Mem.tail _ (ih h)

theorem assocSet_mem {α β : Type} [BEq α] [LawfulBEq α]
    {xs : List (α × β)} {k : α} {v : β} {p : α × β}
    (hp : p ∈ assocSet xs k v) : p = (k, v) ∨ p ∈ xs := by
  induction xs with
  | nil =>
    simp [assocSet] at hp
    exact Or.inl hp
  | cons q rest ih =>
    rcases q with ⟨k', v'⟩
    simp only [assocSet] at hp
    by_cases h : k' == k
    · simp only [h, ↓reduceIte] at hp
      cases hp with
      | head => exact Or.inl rfl
      | tail _ hIn => exact Or.inr (List.Mem.tail _ hIn)
    · simp only [h, Bool.false_eq_true, ↓reduceIte] at hp
      cases hp with
      | head => exact Or.inr (List.Mem.head _)
      | tail _ hIn =>
        cases ih hIn with
        | inl hEq => exact Or.inl hEq
        | inr hMem => exact Or.inr (List.Mem.tail _ hMem)

theorem assocGet_remove_eq {α β : Type} [BEq α] [LawfulBEq α]
    (xs : List (α × β)) (k : α) :
    assocGet (assocRemove xs k) k = none := by
  induction xs with
  | nil => rfl
  | cons p rest ih =>
    rcases p with ⟨k', v'⟩
    unfold assocRemove at ih ⊢
    by_cases h : k' == k
    · simp [List.filter, h, ih]
    · simp [List.filter, assocGet, h, ih]

theorem assocGet_remove_ne {α β : Type} [BEq α] [LawfulBEq α]
    (xs : List (α × β)) {k k2 : α} (hne : k ≠ k2) :
    assocGet (assocRemove xs k) k2 = assocGet xs k2 := by
  induction xs with
  | nil => rfl
  | cons p rest ih =>
    rcases p with ⟨k', v'⟩
    unfold assocRemove at ih ⊢
    by_cases h1 : k' == k
    · have hk' : k' = k := beq_iff_eq.mp h1
      subst hk'
      have h2 : (k' == k2) = false := beq_false_of_ne hne
      simp [List.filter, assocGet, h2, ih]
    · by_cases h2 : k' == k2
      · simp [List.filter, assocGet, h1, h2]
      · simp [List.filter, assocGet, h1, h2, ih]

theorem assocRemove_mem {α β : Type} [BEq α]
    {xs : List (α × β)} {k : α} {p : α × β} (hp : p ∈ assocRemove xs k) : p ∈ xs :=
  (List.mem_filter.mp hp).1

theorem assocHas_true_iff {α β : Type} [BEq α] (xs : List (α × β)) (k : α) :
    assocHas xs k = true ↔ ∃ v, assocGet xs k = some v := by
  unfold assocHas
  cases assocGet xs k with
  | none => simp
  | some v => simp

theorem assocHas_false_iff {α β : Type} [BEq α] (xs : List (α × β)) (k : α) :
    assocHas xs k = false ↔ assocGet xs k = none := by
  unfold assocHas
  cases assocGet xs k with
  | none => simp
  | some v => simp

def Valuation.agreeLt (n : SymId) (ρ₁ ρ₂ : Valuation) : Prop :=
  (∀ i < n, ρ₁.num i = ρ₂.num i) ∧
  (∀ i < n, ρ₁.bool i = ρ₂.bool i) ∧
  (∀ i < n, ρ₁.thing i = ρ₂.thing i)

theorem agreeLt_refl (n : SymId) (ρ : Valuation) : Valuation.agreeLt n ρ ρ :=
  ⟨fun _ _ => rfl, fun _ _ => rfl, fun _ _ => rfl⟩

theorem agreeLt_trans {n : SymId} {ρ₁ ρ₂ ρ₃ : Valuation}
    (h1 : Valuation.agreeLt n ρ₁ ρ₂) (h2 : Valuation.agreeLt n ρ₂ ρ₃) :
    Valuation.agreeLt n ρ₁ ρ₃ :=
  ⟨fun i hi => (h1.1 i hi).trans (h2.1 i hi),
   fun i hi => (h1.2.1 i hi).trans (h2.2.1 i hi),
   fun i hi => (h1.2.2 i hi).trans (h2.2.2 i hi)⟩

theorem agreeLt_mono {n m : SymId} {ρ₁ ρ₂ : Valuation} (hle : n ≤ m)
    (h : Valuation.agreeLt m ρ₁ ρ₂) : Valuation.agreeLt n ρ₁ ρ₂ :=
  ⟨fun i hi => h.1 i (Nat.lt_of_lt_of_le hi hle),
   fun i hi => h.2.1 i (Nat.lt_of_lt_of_le hi hle),
   fun i hi => h.2.2 i (Nat.lt_of_lt_of_le hi hle)⟩

theorem agreeLt_setNum {n id : SymId} {ρ : Valuation} {r : Rat} (hge : n ≤ id) :
    Valuation.agreeLt n ρ (ρ.setNum id r) := by
  refine ⟨fun i hi => ?_, fun _ _ => rfl, fun _ _ => rfl⟩
  have hne : i ≠ id := Nat.ne_of_lt (Nat.lt_of_lt_of_le hi hge)
  simp [Valuation.setNum, hne]

theorem agreeLt_setBool {n id : SymId} {ρ : Valuation} {b : Bool} (hge : n ≤ id) :
    Valuation.agreeLt n ρ (ρ.setBool id b) := by
  refine ⟨fun _ _ => rfl, fun i hi => ?_, fun _ _ => rfl⟩
  have hne : i ≠ id := Nat.ne_of_lt (Nat.lt_of_lt_of_le hi hge)
  simp [Valuation.setBool, hne]

theorem agreeLt_setThing {n id : SymId} {ρ : Valuation} {t : ThingId} (hge : n ≤ id) :
    Valuation.agreeLt n ρ (ρ.setThing id t) := by
  refine ⟨fun _ _ => rfl, fun _ _ => rfl, fun i hi => ?_⟩
  have hne : i ≠ id := Nat.ne_of_lt (Nat.lt_of_lt_of_le hi hge)
  simp [Valuation.setThing, hne]

theorem symTermsLt_mono {n m : SymId} {ts : List (SymId × Rat)} (hle : n ≤ m)
    (h : symTermsLt n ts) : symTermsLt m ts :=
  fun p hp => Nat.lt_of_lt_of_le (h p hp) hle

theorem symLinLt_mono {n m : SymId} {e : LinExpr} (hle : n ≤ m)
    (h : symLinLt n e) : symLinLt m e :=
  symTermsLt_mono hle h

theorem symBoolLt_mono {n m : SymId} {b : SymBool} (hle : n ≤ m)
    (h : symBoolLt n b) : symBoolLt m b := by
  induction b with
  | lit _ => trivial
  | var x => exact Nat.lt_of_lt_of_le h hle
  | lin f => exact symLinLt_mono hle h
  | eqThing a b => exact ⟨Nat.lt_of_lt_of_le h.1 hle, Nat.lt_of_lt_of_le h.2 hle⟩
  | not _ ih => exact ih h
  | and _ _ ihL ihR => exact ⟨ihL h.1, ihR h.2⟩
  | or _ _ ihL ihR => exact ⟨ihL h.1, ihR h.2⟩

theorem symValLt_mono {n m : SymId} {sv : SymVal} (hle : n ≤ m)
    (h : symValLt n sv) : symValLt m sv := by
  cases sv with
  | num e => exact symLinLt_mono hle h
  | bool b => exact symBoolLt_mono hle h
  | text _ => trivial
  | thing t => exact Nat.lt_of_lt_of_le h hle

theorem symTermsLt_addTerm {n : SymId} {x : SymId} {c : Rat} {ts : List (SymId × Rat)}
    (hx : x < n) (hts : symTermsLt n ts) : symTermsLt n (addTerm x c ts) := by
  induction ts with
  | nil =>
    intro p hp
    unfold addTerm at hp
    split at hp
    · cases hp
    · cases hp with
      | head => exact hx
      | tail _ h => cases h
  | cons q rest ih =>
    rcases q with ⟨y, d⟩
    intro p hp
    unfold addTerm at hp
    by_cases hxy : x == y
    · simp only [hxy, ↓reduceIte] at hp
      split at hp
      · exact hts p (List.Mem.tail _ hp)
      · cases hp with
        | head => exact hts (y, d) (List.Mem.head _)
        | tail _ hIn => exact hts p (List.Mem.tail _ hIn)
    · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hp
      cases hp with
      | head => exact hts (y, d) (List.Mem.head _)
      | tail _ hIn => exact ih (fun r hr => hts r (List.Mem.tail _ hr)) p hIn

theorem symTermsLt_mergeTerms {n : SymId} {a b : List (SymId × Rat)}
    (ha : symTermsLt n a) (hb : symTermsLt n b) : symTermsLt n (mergeTerms a b) := by
  induction a generalizing b with
  | nil => exact hb
  | cons q rest ih =>
    rcases q with ⟨x, c⟩
    exact ih (fun r hr => ha r (List.Mem.tail _ hr))
      (symTermsLt_addTerm (ha (x, c) (List.Mem.head _)) hb)

theorem symTermsLt_scaleTerms {n : SymId} {k : Rat} {ts : List (SymId × Rat)}
    (hts : symTermsLt n ts) : symTermsLt n (scaleTerms k ts) := by
  induction ts with
  | nil => intro p hp; cases hp
  | cons q rest ih =>
    rcases q with ⟨x, c⟩
    exact symTermsLt_addTerm (hts (x, c) (List.Mem.head _)) (ih (fun r hr => hts r (List.Mem.tail _ hr)))

theorem symLinLt_add {n : SymId} {a b : LinExpr}
    (ha : symLinLt n a) (hb : symLinLt n b) : symLinLt n (a.add b) :=
  symTermsLt_mergeTerms ha hb

theorem symLinLt_scale {n : SymId} {k : Rat} {e : LinExpr}
    (he : symLinLt n e) : symLinLt n (e.scale k) :=
  symTermsLt_scaleTerms he

theorem symLinLt_neg {n : SymId} {e : LinExpr}
    (he : symLinLt n e) : symLinLt n e.neg :=
  symLinLt_scale he

theorem symLinLt_sub {n : SymId} {a b : LinExpr}
    (ha : symLinLt n a) (hb : symLinLt n b) : symLinLt n (a.sub b) :=
  symLinLt_add ha (symLinLt_neg hb)

theorem evalTerms_agreeLt {n : SymId} {ρ₁ ρ₂ : SymId → Rat}
    (h : ∀ i < n, ρ₁ i = ρ₂ i) {ts : List (SymId × Rat)} (hlt : symTermsLt n ts) :
    evalTerms ρ₁ ts = evalTerms ρ₂ ts := by
  induction ts with
  | nil => rfl
  | cons p rest ih =>
    rcases p with ⟨x, c⟩
    have hx := h x (hlt (x, c) (List.Mem.head _))
    have hr := ih (fun q hq => hlt q (List.Mem.tail _ hq))
    simp [evalTerms, hx, hr]

theorem linExpr_eval_agreeLt {n : SymId} {ρ₁ ρ₂ : SymId → Rat}
    (h : ∀ i < n, ρ₁ i = ρ₂ i) {e : LinExpr} (hlt : symLinLt n e) :
    e.eval ρ₁ = e.eval ρ₂ := by
  unfold LinExpr.eval
  rw [evalTerms_agreeLt h hlt]

theorem symBool_eval_agreeLt {n : SymId} {ρ₁ ρ₂ : Valuation}
    (h : Valuation.agreeLt n ρ₁ ρ₂) {b : SymBool} (hlt : symBoolLt n b) :
    b.eval ρ₁ = b.eval ρ₂ := by
  induction b with
  | lit _ => rfl
  | var x => exact h.2.1 x hlt
  | lin f =>
    unfold SymBool.eval
    rw [linExpr_eval_agreeLt h.1 hlt]
  | eqThing a b =>
    unfold SymBool.eval
    rw [h.2.2 a hlt.1, h.2.2 b hlt.2]
  | not _ ih =>
    unfold SymBool.eval
    rw [ih hlt]
  | and _ _ ihL ihR =>
    unfold SymBool.eval
    rw [ihL hlt.1, ihR hlt.2]
  | or _ _ ihL ihR =>
    unfold SymBool.eval
    rw [ihL hlt.1, ihR hlt.2]

theorem symVal_eval_agreeLt {n : SymId} {ρ₁ ρ₂ : Valuation}
    (h : Valuation.agreeLt n ρ₁ ρ₂) {sv : SymVal} (hlt : symValLt n sv) :
    sv.eval ρ₁ = sv.eval ρ₂ := by
  cases sv with
  | num e => simp [SymVal.eval, linExpr_eval_agreeLt h.1 hlt]
  | bool b => simp [SymVal.eval, symBool_eval_agreeLt h hlt]
  | text _ => rfl
  | thing t => simp [SymVal.eval, h.2.2 t hlt]

theorem matches_of_agreeLt {ρ₁ ρ₂ : Valuation} {sym : SymState} {s : State}
    (hb : sym.bounded) (hm : sym.matches ρ₁ s) (hag : Valuation.agreeLt sym.nextId ρ₁ ρ₂) :
    sym.matches ρ₂ s := by
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · intro f hf
    have heq := linExpr_eval_agreeLt hag.1 (hb.1 f hf)
    have hh := hm.1 f hf
    unfold LinFact.holds at hh ⊢
    rw [← heq]; exact hh
  · intro p hp
    rw [← hag.2.1 p.1 (hb.2.1 p hp)]
    exact hm.2.1 p hp
  · intro p hp
    have hlt := hb.2.2.1 p hp
    rw [← hag.2.2 p.1 hlt.1, ← hag.2.2 p.2 hlt.2]
    exact hm.2.2.1 p hp
  · intro p hp
    have hlt := hb.2.2.2.1 p hp
    rw [← hag.2.2 p.1 hlt.1, ← hag.2.2 p.2 hlt.2]
    exact hm.2.2.2.1 p hp
  · intro p hp
    rw [← hag.2.2 p.2 (hb.2.2.2.2.1 p hp)]
    exact hm.2.2.2.2.1 p hp
  · intro x sv hget
    have hmem := assocGet_mem hget
    have hlt := hb.2.2.2.2.2.1 (x, sv) hmem
    rw [← symVal_eval_agreeLt hag hlt]
    exact hm.2.2.2.2.2.1 x sv hget
  · intro x opt hget
    cases opt with
    | none => exact hm.2.2.2.2.2.2.1 x none hget
    | some sv =>
      have hmem := assocGet_mem hget
      have hlt := hb.2.2.2.2.2.2.1 (x, some sv) hmem sv rfl
      dsimp only
      rw [← symVal_eval_agreeLt hag hlt]
      exact hm.2.2.2.2.2.2.1 x (some sv) hget
  · exact hm.2.2.2.2.2.2.2.1
  · intro p hp
    have hlt := hb.2.2.2.2.2.2.2.1 p hp
    rw [← hag.2.2 p.1.1 hlt.1, ← symVal_eval_agreeLt hag hlt.2]
    exact hm.2.2.2.2.2.2.2.2.1 p hp
  · intro x sv hget
    have hmem := assocGet_mem hget
    have hlt := hb.2.2.2.2.2.2.2.2.1 (x, sv) hmem
    rw [← symVal_eval_agreeLt hag hlt]
    exact hm.2.2.2.2.2.2.2.2.2.1 x sv hget
  · intro p hp
    have hlt := hb.2.2.2.2.2.2.2.2.2.1 p hp
    rw [← hag.2.2 p.1.1 hlt.1, ← symVal_eval_agreeLt hag hlt.2]
    exact hm.2.2.2.2.2.2.2.2.2.2.1 p hp
  · intro sv hans
    have hlt := hb.2.2.2.2.2.2.2.2.2.2 sv hans
    rw [← symVal_eval_agreeLt hag hlt]
    exact hm.2.2.2.2.2.2.2.2.2.2.2 sv hans

theorem symAssumeBool_bounded (pool : CertPool) :
    ∀ b pos sym sym', sym.bounded → symBoolLt sym.nextId b →
      sym' ∈ symAssumeBool pool pos b sym →
      sym'.bounded ∧ sym'.nextId = sym.nextId := by
  intro b
  induction b with
  | lit v =>
    intro pos sym sym' hb _ hmem
    simp only [symAssumeBool] at hmem
    split at hmem
    · simp at hmem; subst hmem; exact ⟨hb, rfl⟩
    · cases hmem
  | var x =>
    intro pos sym sym' hb hlt hmem
    simp only [symAssumeBool, SymState.addBoolFact] at hmem
    split at hmem
    · cases hmem
    · simp at hmem; subst hmem
      refine ⟨⟨hb.1, ?_, hb.2.2⟩, rfl⟩
      intro p hp
      cases hp with
      | head => exact hlt
      | tail _ hIn => exact hb.2.1 p hIn
  | lin f =>
    intro pos sym sym' hb hlt hmem
    simp only [symAssumeBool, SymState.addLinFact] at hmem
    by_cases hu : checkLinUnsat ((if pos then f else f.negate) :: sym.linFacts) pool
    · simp [hu] at hmem
    · simp only [hu, Bool.false_eq_true, ↓reduceIte, List.mem_singleton] at hmem
      subst hmem
      refine ⟨⟨?_, hb.2⟩, rfl⟩
      intro g hg
      cases hg with
      | head =>
        cases pos with
        | true => exact hlt
        | false => exact symLinLt_neg hlt
      | tail _ hIn => exact hb.1 g hIn
  | eqThing t1 t2 =>
    intro pos sym sym' hb hlt hmem
    simp only [symAssumeBool] at hmem
    cases pos with
    | true =>
      simp only [↓reduceIte, SymState.addThingEq] at hmem
      split at hmem
      · cases hmem
      · split at hmem
        · simp at hmem; subst hmem; exact ⟨hb, rfl⟩
        · simp at hmem; subst hmem
          refine ⟨⟨hb.1, hb.2.1, ?_, hb.2.2.2⟩, rfl⟩
          intro p hp
          cases hp with
          | head => exact hlt
          | tail _ hIn => exact hb.2.2.1 p hIn
    | false =>
      simp only [Bool.false_eq_true, ↓reduceIte, SymState.addThingNeq] at hmem
      split at hmem
      · cases hmem
      · simp at hmem; subst hmem
        refine ⟨⟨hb.1, hb.2.1, hb.2.2.1, ?_, hb.2.2.2.2⟩, rfl⟩
        intro p hp
        cases hp with
        | head => exact hlt
        | tail _ hIn => exact hb.2.2.2.1 p hIn
  | not inner ih =>
    intro pos sym sym' hb hlt hmem
    exact ih (!pos) sym sym' hb hlt hmem
  | and l r ihL ihR =>
    intro pos sym sym' hb hlt hmem
    simp only [symAssumeBool] at hmem
    cases pos with
    | true =>
      simp only [↓reduceIte, List.mem_flatMap] at hmem
      rcases hmem with ⟨sym1, h1, h2⟩
      rcases ihL true sym sym1 hb hlt.1 h1 with ⟨hb1, hn1⟩
      have hlt2 : symBoolLt sym1.nextId r := by rw [hn1]; exact hlt.2
      rcases ihR true sym1 sym' hb1 hlt2 h2 with ⟨hb2, hn2⟩
      exact ⟨hb2, hn2.trans hn1⟩
    | false =>
      simp only [Bool.false_eq_true, ↓reduceIte, List.mem_append] at hmem
      cases hmem with
      | inl h1 => exact ihL false sym sym' hb hlt.1 h1
      | inr h2 => exact ihR false sym sym' hb hlt.2 h2
  | or l r ihL ihR =>
    intro pos sym sym' hb hlt hmem
    simp only [symAssumeBool] at hmem
    cases pos with
    | true =>
      simp only [↓reduceIte, List.mem_append] at hmem
      cases hmem with
      | inl h1 => exact ihL true sym sym' hb hlt.1 h1
      | inr h2 => exact ihR true sym sym' hb hlt.2 h2
    | false =>
      simp only [Bool.false_eq_true, ↓reduceIte, List.mem_flatMap] at hmem
      rcases hmem with ⟨sym1, h1, h2⟩
      rcases ihL false sym sym1 hb hlt.1 h1 with ⟨hb1, hn1⟩
      have hlt2 : symBoolLt sym1.nextId r := by rw [hn1]; exact hlt.2
      rcases ihR false sym1 sym' hb1 hlt2 h2 with ⟨hb2, hn2⟩
      exact ⟨hb2, hn2.trans hn1⟩

theorem symGetVar_sound {ρ : Valuation} {sym : SymState} {s : State} {x : Name} {sv : SymVal}
    (hm : sym.matches ρ s) (hget : sym.getVar x = some sv) :
    s.getVar x = some (sv.eval ρ) := by
  unfold SymState.getVar at hget
  unfold State.getVar
  cases hloc : assocGet sym.locals x with
  | some opt =>
    rw [hloc] at hget
    cases opt with
    | none => cases hget
    | some v =>
      injection hget with hv
      subst hv
      have hs := hm.2.2.2.2.2.2.1 x (some v) hloc
      simp [hs]
  | none =>
    rw [hloc] at hget
    cases hmb : sym.maybeLocals.contains x with
    | true => simp only [hmb, ↓reduceIte] at hget; cases hget
    | false =>
      simp only [hmb, Bool.false_eq_true, ↓reduceIte] at hget
      have hnotMem : ¬ (x ∈ sym.maybeLocals) := by
        intro hc
        have : sym.maybeLocals.contains x = true := List.contains_iff_mem.mpr hc
        rw [this] at hmb
        cases hmb
      have hlocFalse : assocHas sym.locals x = false := (assocHas_false_iff sym.locals x).mpr hloc
      have hslocFalse := hm.2.2.2.2.2.2.2.1 x hlocFalse hnotMem
      have hslocNone := (assocHas_false_iff s.locals x).mp hslocFalse
      rw [hslocNone]
      exact hm.2.2.2.2.2.1 x sv hget

theorem symGetVar_bounded {sym : SymState} {x : Name} {sv : SymVal}
    (hb : sym.bounded) (hget : sym.getVar x = some sv) :
    symValLt sym.nextId sv := by
  unfold SymState.getVar at hget
  cases hloc : assocGet sym.locals x with
  | some opt =>
    rw [hloc] at hget
    cases opt with
    | none => cases hget
    | some v =>
      injection hget with hv; subst hv
      exact hb.2.2.2.2.2.2.1 (x, some v) (assocGet_mem hloc) v rfl
  | none =>
    rw [hloc] at hget
    cases hmb : sym.maybeLocals.contains x with
    | true => simp only [hmb, ↓reduceIte] at hget; cases hget
    | false =>
      simp only [hmb, Bool.false_eq_true, ↓reduceIte] at hget
      exact hb.2.2.2.2.2.1 (x, sv) (assocGet_mem hget)

theorem symGetField_sound {ρ : Valuation} {sym : SymState} {s : State} {tid : SymId} {f : Name} {sv : SymVal}
    (hm : sym.matches ρ s) (hget : sym.getField tid f = some sv) :
    s.getField (ρ.thing tid) f = some (sv.eval ρ) := by
  unfold SymState.getField at hget
  cases hfind : sym.heap.find? (fun p => p.1.2 == f && sym.knownEq p.1.1 tid) with
  | none => simp [hfind] at hget
  | some entry =>
    simp only [hfind] at hget
    injection hget with hv
    subst hv
    have hmem := List.mem_of_find?_eq_some hfind
    have hpred := List.find?_some hfind
    simp only [Bool.and_eq_true, beq_iff_eq] at hpred
    have hEq := knownEq_sound hm hpred.2
    have hsf := hm.2.2.2.2.2.2.2.2.1 entry hmem
    rw [hEq, hpred.1] at hsf
    exact hsf

theorem symGetField_bounded {sym : SymState} {tid : SymId} {f : Name} {sv : SymVal}
    (hb : sym.bounded) (hget : sym.getField tid f = some sv) :
    symValLt sym.nextId sv := by
  unfold SymState.getField at hget
  cases hfind : sym.heap.find? (fun p => p.1.2 == f && sym.knownEq p.1.1 tid) with
  | none => simp [hfind] at hget
  | some entry =>
    simp only [hfind] at hget
    injection hget with hv; subst hv
    exact (hb.2.2.2.2.2.2.2.1 entry (List.mem_of_find?_eq_some hfind)).2

theorem symGetOldField_sound {ρ : Valuation} {sym : SymState} {s : State} {tid : SymId} {f : Name} {sv : SymVal}
    (hm : sym.matches ρ s) (hget : sym.getOldField tid f = some sv) :
    s.getOldField (ρ.thing tid) f = some (sv.eval ρ) := by
  unfold SymState.getOldField at hget
  cases hfind : sym.oldHeap.find? (fun p => p.1.2 == f && sym.knownEq p.1.1 tid) with
  | none => simp [hfind] at hget
  | some entry =>
    simp only [hfind] at hget
    injection hget with hv; subst hv
    have hmem := List.mem_of_find?_eq_some hfind
    have hpred := List.find?_some hfind
    simp only [Bool.and_eq_true, beq_iff_eq] at hpred
    have hEq := knownEq_sound hm hpred.2
    have hsf := hm.2.2.2.2.2.2.2.2.2.2.1 entry hmem
    rw [hEq, hpred.1] at hsf
    exact hsf

theorem symGetOldField_bounded {sym : SymState} {tid : SymId} {f : Name} {sv : SymVal}
    (hb : sym.bounded) (hget : sym.getOldField tid f = some sv) :
    symValLt sym.nextId sv := by
  unfold SymState.getOldField at hget
  cases hfind : sym.oldHeap.find? (fun p => p.1.2 == f && sym.knownEq p.1.1 tid) with
  | none => simp [hfind] at hget
  | some entry =>
    simp only [hfind] at hget
    injection hget with hv; subst hv
    exact (hb.2.2.2.2.2.2.2.2.2.1 entry (List.mem_of_find?_eq_some hfind)).2

theorem symSetVar_sound {ρ : Valuation} {sym : SymState} {s : State}
    (hm : sym.matches ρ s) (x : Name) (sv : SymVal) (isLet inCall : Bool) :
    (sym.setVar x sv isLet inCall).matches ρ (s.setVar x (sv.eval ρ) isLet inCall) := by
  unfold SymState.setVar State.setVar
  cases inCall with
  | false =>
    simp only [Bool.false_eq_true, ↓reduceIte]
    refine ⟨hm.1, hm.2.1, hm.2.2.1, hm.2.2.2.1, hm.2.2.2.2.1, ?_, hm.2.2.2.2.2.2⟩
    intro y v hget
    by_cases hy : x = y
    · subst hy
      rw [assocGet_set_eq] at hget ⊢
      injection hget with hv; subst hv; rfl
    · rw [assocGet_set_ne _ _ hy] at hget ⊢
      exact hm.2.2.2.2.2.1 y v hget
  | true =>
    simp only [↓reduceIte]
    by_cases hloc : isLet || assocHas sym.locals x
    · have hsloc : (isLet || assocHas s.locals x) = true := by
        simp only [Bool.or_eq_true] at hloc ⊢
        cases hloc with
        | inl h => exact Or.inl h
        | inr h =>
          rcases (assocHas_true_iff sym.locals x).mp h with ⟨opt, hget⟩
          cases opt with
          | none => exact Or.inr (hm.2.2.2.2.2.2.1 x none hget)
          | some v => exact Or.inr ((assocHas_true_iff s.locals x).mpr ⟨v.eval ρ, hm.2.2.2.2.2.2.1 x (some v) hget⟩)
      simp only [hloc, hsloc, ↓reduceIte]
      refine ⟨hm.1, hm.2.1, hm.2.2.1, hm.2.2.2.1, hm.2.2.2.2.1, hm.2.2.2.2.2.1, ?_, ?_, hm.2.2.2.2.2.2.2.2⟩
      · intro y opt hget
        by_cases hy : x = y
        · subst hy
          rw [assocGet_set_eq] at hget ⊢
          injection hget with hopt; subst hopt; rfl
        · rw [assocGet_set_ne _ _ hy] at hget
          cases opt with
          | none =>
            have hh := hm.2.2.2.2.2.2.1 y none hget
            rcases (assocHas_true_iff s.locals y).mp hh with ⟨w, hw⟩
            exact (assocHas_true_iff _ y).mpr ⟨w, by rw [assocGet_set_ne _ _ hy]; exact hw⟩
          | some v =>
            rw [assocGet_set_ne _ _ hy]
            exact hm.2.2.2.2.2.2.1 y (some v) hget
      · intro y hyFalse hyNotMb
        by_cases hy : x = y
        · subst hy
          have := (assocHas_false_iff _ _).mp hyFalse
          rw [assocGet_set_eq] at this; cases this
        · have hy1 : assocHas sym.locals y = false := by
            rw [assocHas_false_iff] at hyFalse ⊢
            rw [assocGet_set_ne _ _ hy] at hyFalse
            exact hyFalse
          have hy2 := hm.2.2.2.2.2.2.2.1 y hy1 hyNotMb
          rw [assocHas_false_iff] at hy2 ⊢
          rw [assocGet_set_ne _ _ hy]; exact hy2
    · simp only [hloc, Bool.false_eq_true, ↓reduceIte]
      have hIsLetFalse : isLet = false := by
        cases isLet with
        | false => rfl
        | true => simp at hloc
      have hHasFalse : assocHas sym.locals x = false := by
        cases h : assocHas sym.locals x with
        | false => rfl
        | true => simp [h] at hloc
      by_cases hmb : sym.maybeLocals.contains x
      · simp only [hmb, ↓reduceIte]
        by_cases hsloc : isLet || assocHas s.locals x
        · simp only [hsloc, ↓reduceIte]
          refine ⟨hm.1, hm.2.1, hm.2.2.1, hm.2.2.2.1, hm.2.2.2.2.1, ?_, ?_, ?_, hm.2.2.2.2.2.2.2.2⟩
          · intro y v hget
            by_cases hy : x = y
            · subst hy; rw [assocGet_remove_eq] at hget; cases hget
            · rw [assocGet_remove_ne _ hy] at hget
              exact hm.2.2.2.2.2.1 y v hget
          · intro y opt hget
            by_cases hy : x = y
            · subst hy
              have := (assocHas_false_iff _ _).mp hHasFalse
              rw [this] at hget; cases hget
            · rw [assocGet_set_ne _ _ hy]
              cases opt with
              | none =>
                have hh := hm.2.2.2.2.2.2.1 y none hget
                rcases (assocHas_true_iff s.locals y).mp hh with ⟨w, hw⟩
                exact (assocHas_true_iff _ y).mpr ⟨w, by rw [assocGet_set_ne _ _ hy]; exact hw⟩
              | some v => exact hm.2.2.2.2.2.2.1 y (some v) hget
          · intro y hyF hyNotMb
            by_cases hy : x = y
            · subst hy
              exact False.elim (hyNotMb (List.contains_iff_mem.mp hmb))
            · have hy2 := hm.2.2.2.2.2.2.2.1 y hyF hyNotMb
              rw [assocHas_false_iff] at hy2 ⊢
              rw [assocGet_set_ne _ _ hy]; exact hy2
        · simp only [hsloc, Bool.false_eq_true, ↓reduceIte]
          refine ⟨hm.1, hm.2.1, hm.2.2.1, hm.2.2.2.1, hm.2.2.2.2.1, ?_, hm.2.2.2.2.2.2⟩
          intro y v hget
          by_cases hy : x = y
          · subst hy; rw [assocGet_remove_eq] at hget; cases hget
          · rw [assocGet_remove_ne _ hy] at hget
            rw [assocGet_set_ne _ _ hy]
            exact hm.2.2.2.2.2.1 y v hget
      · simp only [hmb, Bool.false_eq_true, ↓reduceIte]
        have hNotMb : ¬ (x ∈ sym.maybeLocals) := fun hc => hmb (List.contains_iff_mem.mpr hc)
        have hsHasFalse := hm.2.2.2.2.2.2.2.1 x hHasFalse hNotMb
        simp only [hIsLetFalse, hsHasFalse, Bool.or_false, Bool.false_eq_true, ↓reduceIte]
        refine ⟨hm.1, hm.2.1, hm.2.2.1, hm.2.2.2.1, hm.2.2.2.2.1, ?_, hm.2.2.2.2.2.2⟩
        intro y v hget
        by_cases hy : x = y
        · subst hy
          rw [assocGet_set_eq] at hget ⊢
          injection hget with hv; subst hv; rfl
        · rw [assocGet_set_ne _ _ hy] at hget ⊢
          exact hm.2.2.2.2.2.1 y v hget

theorem symSetVar_bounded {sym : SymState} {x : Name} {sv : SymVal} {isLet inCall : Bool}
    (hb : sym.bounded) (hsv : symValLt sym.nextId sv) :
    (sym.setVar x sv isLet inCall).bounded ∧ (sym.setVar x sv isLet inCall).nextId = sym.nextId := by
  unfold SymState.setVar
  split
  · split
    · refine ⟨⟨hb.1, hb.2.1, hb.2.2.1, hb.2.2.2.1, hb.2.2.2.2.1, hb.2.2.2.2.2.1, ?_, hb.2.2.2.2.2.2.2⟩, rfl⟩
      intro p hp w hw
      cases assocSet_mem hp with
      | inl heq => subst heq; injection hw with h; subst h; exact hsv
      | inr hIn => exact hb.2.2.2.2.2.2.1 p hIn w hw
    · split
      · refine ⟨⟨hb.1, hb.2.1, hb.2.2.1, hb.2.2.2.1, hb.2.2.2.2.1, ?_, hb.2.2.2.2.2.2⟩, rfl⟩
        intro p hp
        exact hb.2.2.2.2.2.1 p (assocRemove_mem hp)
      · refine ⟨⟨hb.1, hb.2.1, hb.2.2.1, hb.2.2.2.1, hb.2.2.2.2.1, ?_, hb.2.2.2.2.2.2⟩, rfl⟩
        intro p hp
        cases assocSet_mem hp with
        | inl heq => subst heq; exact hsv
        | inr hIn => exact hb.2.2.2.2.2.1 p hIn
  · refine ⟨⟨hb.1, hb.2.1, hb.2.2.1, hb.2.2.2.1, hb.2.2.2.2.1, ?_, hb.2.2.2.2.2.2⟩, rfl⟩
    intro p hp
    cases assocSet_mem hp with
    | inl heq => subst heq; exact hsv
    | inr hIn => exact hb.2.2.2.2.2.1 p hIn

def symValEq : SymVal → SymVal → SymBool
  | .num e1, .num e2 => .and (.lin ⟨e1.sub e2, false⟩) (.lin ⟨e2.sub e1, false⟩)
  | .bool b1, .bool b2 => .or (.and b1 b2) (.and (.not b1) (.not b2))
  | .text s1, .text s2 => .lit (s1 == s2)
  | .thing a, .thing b => .eqThing a b
  | _, _ => .lit false

theorem symValEq_eval_iff (ρ : Valuation) (v1 v2 : SymVal) :
    (symValEq v1 v2).eval ρ = (v1.eval ρ == v2.eval ρ) := by
  cases v1 with
  | num e1 =>
    cases v2 with
    | num e2 =>
      simp only [symValEq, SymVal.eval, SymBool.eval, linExpr_eval_sub, Bool.false_eq_true, ↓reduceIte]
      by_cases h : e1.eval ρ.num = e2.eval ρ.num
      · rw [h, val_beq_self]
        simp [Rat.sub_self]
      · have hbeq : (Val.num (e1.eval ρ.num) == Val.num (e2.eval ρ.num)) = false :=
          val_beq_false_of_ne (by intro hc; injection hc with he; exact h he)
        rw [hbeq]
        by_cases h1 : (0 : Rat) ≤ e1.eval ρ.num - e2.eval ρ.num
        · by_cases h2 : (0 : Rat) ≤ e2.eval ρ.num - e1.eval ρ.num
          · exfalso
            have ha : e2.eval ρ.num ≤ e1.eval ρ.num := by
              have := Rat.add_le_add_right (c := e2.eval ρ.num).mpr h1
              simpa [Rat.sub_add_cancel, Rat.zero_add] using this
            have hb : e1.eval ρ.num ≤ e2.eval ρ.num := by
              have := Rat.add_le_add_right (c := e1.eval ρ.num).mpr h2
              simpa [Rat.sub_add_cancel, Rat.zero_add] using this
            exact h (Rat.le_antisymm hb ha)
          · simp [h1, h2]
        · simp [h1]
    | bool _ => simp [symValEq, SymVal.eval, SymBool.eval, val_beq_false_of_ne]
    | text _ => simp [symValEq, SymVal.eval, SymBool.eval, val_beq_false_of_ne]
    | thing _ => simp [symValEq, SymVal.eval, SymBool.eval, val_beq_false_of_ne]
  | bool b1 =>
    cases v2 with
    | bool b2 =>
      simp only [symValEq, SymVal.eval, SymBool.eval]
      cases b1.eval ρ <;> cases b2.eval ρ <;> rfl
    | num _ => simp [symValEq, SymVal.eval, SymBool.eval, val_beq_false_of_ne]
    | text _ => simp [symValEq, SymVal.eval, SymBool.eval, val_beq_false_of_ne]
    | thing _ => simp [symValEq, SymVal.eval, SymBool.eval, val_beq_false_of_ne]
  | text s1 =>
    cases v2 with
    | text s2 =>
      simp only [symValEq, SymVal.eval, SymBool.eval]
      by_cases h : s1 = s2
      · subst h; rw [val_beq_self]; simp
      · have hb1 : (s1 == s2) = false := beq_false_of_ne h
        have hb2 : (Val.text s1 == Val.text s2) = false :=
          val_beq_false_of_ne (by intro hc; injection hc with hs; exact h hs)
        rw [hb1, hb2]
    | num _ => simp [symValEq, SymVal.eval, SymBool.eval, val_beq_false_of_ne]
    | bool _ => simp [symValEq, SymVal.eval, SymBool.eval, val_beq_false_of_ne]
    | thing _ => simp [symValEq, SymVal.eval, SymBool.eval, val_beq_false_of_ne]
  | thing a =>
    cases v2 with
    | thing b =>
      simp only [symValEq, SymVal.eval, SymBool.eval]
      by_cases h : ρ.thing a = ρ.thing b
      · rw [h, val_beq_self]; simp
      · have hb1 : (ρ.thing a == ρ.thing b) = false := beq_false_of_ne h
        have hb2 : (Val.thing (ρ.thing a) == Val.thing (ρ.thing b)) = false :=
          val_beq_false_of_ne (by intro hc; injection hc with ht; exact h ht)
        rw [hb1, hb2]
    | num _ => simp [symValEq, SymVal.eval, SymBool.eval, val_beq_false_of_ne]
    | bool _ => simp [symValEq, SymVal.eval, SymBool.eval, val_beq_false_of_ne]
    | text _ => simp [symValEq, SymVal.eval, SymBool.eval, val_beq_false_of_ne]

theorem symValEq_bounded {n : SymId} {v1 v2 : SymVal}
    (h1 : symValLt n v1) (h2 : symValLt n v2) : symBoolLt n (symValEq v1 v2) := by
  cases v1 <;> cases v2 <;> simp only [symValEq, symBoolLt]
  · exact ⟨symLinLt_sub h1 h2, symLinLt_sub h2 h1⟩
  · exact ⟨⟨h1, h2⟩, ⟨h1, h2⟩⟩
  · exact ⟨h1, h2⟩
  all_goals trivial

def symAssumeAll (pool : CertPool) (bs : List SymBool) (sym : SymState) : List SymState :=
  bs.foldl (fun acc b => acc.flatMap (symAssumeBool pool true b)) [sym]

theorem symAssumeAll_sound (pool : CertPool) (ρ : Valuation) (s : State) (bs : List SymBool) :
    ∀ (acc : List SymState), (∃ sym ∈ acc, sym.matches ρ s) → (∀ b ∈ bs, b.eval ρ = true) →
      ∃ sym' ∈ bs.foldl (fun a b => a.flatMap (symAssumeBool pool true b)) acc, sym'.matches ρ s := by
  induction bs with
  | nil =>
    intro acc hex _
    exact hex
  | cons b rest ih =>
    intro acc hex htrue
    rcases hex with ⟨sym, hmem, hm⟩
    rcases symAssumeBool_sound pool ρ s b true sym hm (htrue b (List.Mem.head _)) with ⟨sym1, hmem1, hm1⟩
    apply ih
    · exact ⟨sym1, List.mem_flatMap.mpr ⟨sym, hmem, hmem1⟩, hm1⟩
    · intro b' hb'
      exact htrue b' (List.Mem.tail _ hb')

theorem symAssumeAll_bounded (pool : CertPool) (n : SymId) (bs : List SymBool) :
    ∀ (acc : List SymState), (∀ sym ∈ acc, sym.bounded ∧ sym.nextId = n) → (∀ b ∈ bs, symBoolLt n b) →
      ∀ sym' ∈ bs.foldl (fun a b => a.flatMap (symAssumeBool pool true b)) acc,
        sym'.bounded ∧ sym'.nextId = n := by
  induction bs with
  | nil =>
    intro acc hacc _ sym' hmem
    exact hacc sym' hmem
  | cons b rest ih =>
    intro acc hacc hlt sym' hmem
    apply ih (acc.flatMap (symAssumeBool pool true b)) _ (fun b' hb' => hlt b' (List.Mem.tail _ hb')) sym' hmem
    intro sym1 hmem1
    rcases List.mem_flatMap.mp hmem1 with ⟨sym, hsym, h1⟩
    rcases hacc sym hsym with ⟨hb, hn⟩
    have hb1 := symAssumeBool_bounded pool b true sym sym1 hb (by rw [hn]; exact hlt b (List.Mem.head _)) h1
    exact ⟨hb1.1, hb1.2.trans hn⟩

def heapEqFacts (sym : SymState) (t1 t2 : SymId) : List SymBool :=
  sym.heap.flatMap fun ((a, fn), v1) =>
    if sym.knownEq a t1 then
      sym.heap.filterMap fun ((b, fn'), v2) =>
        if fn' == fn && sym.knownEq b t2 then some (symValEq v1 v2) else none
    else []

theorem heapEqFacts_sound {ρ : Valuation} {sym : SymState} {s : State} {t1 t2 : SymId}
    (hm : sym.matches ρ s) (heq : ρ.thing t1 = ρ.thing t2) :
    ∀ b ∈ heapEqFacts sym t1 t2, b.eval ρ = true := by
  intro b hb
  unfold heapEqFacts at hb
  rcases List.mem_flatMap.mp hb with ⟨⟨⟨a, fn⟩, v1⟩, hIn1, hIn2⟩
  by_cases ha : sym.knownEq a t1
  · simp only [ha, ↓reduceIte, List.mem_filterMap] at hIn2
    rcases hIn2 with ⟨⟨⟨c, fn'⟩, v2⟩, hIn3, hOpt⟩
    by_cases hcond : fn' == fn && sym.knownEq c t2
    · simp only [hcond, ↓reduceIte] at hOpt
      injection hOpt with hbEq; subst hbEq
      simp only [Bool.and_eq_true, beq_iff_eq] at hcond
      have h1 := hm.2.2.2.2.2.2.2.2.1 ((a, fn), v1) hIn1
      have h2 := hm.2.2.2.2.2.2.2.2.1 ((c, fn'), v2) hIn3
      have haEq := knownEq_sound hm ha
      have hcEq := knownEq_sound hm hcond.2
      rw [haEq, heq] at h1
      rw [hcEq, hcond.1] at h2
      rw [h1] at h2
      injection h2 with hvEq
      rw [symValEq_eval_iff, hvEq]
      exact val_beq_self _
    · simp [hcond] at hOpt
  · simp [ha] at hIn2

theorem heapEqFacts_bounded {sym : SymState} {t1 t2 : SymId} (hb : sym.bounded) :
    ∀ b ∈ heapEqFacts sym t1 t2, symBoolLt sym.nextId b := by
  intro b hmem
  unfold heapEqFacts at hmem
  rcases List.mem_flatMap.mp hmem with ⟨⟨⟨a, fn⟩, v1⟩, hIn1, hIn2⟩
  by_cases ha : sym.knownEq a t1
  · simp only [ha, ↓reduceIte] at hIn2
    rcases List.mem_filterMap.mp hIn2 with ⟨⟨⟨c, fn'⟩, v2⟩, hIn3, hOpt⟩
    by_cases hcond : fn' == fn && sym.knownEq c t2
    · simp only [hcond, ↓reduceIte] at hOpt
      injection hOpt with hbEq; subst hbEq
      exact symValEq_bounded (hb.2.2.2.2.2.2.2.1 _ hIn1).2 (hb.2.2.2.2.2.2.2.1 _ hIn3).2
    · simp [hcond] at hOpt
  · simp [ha] at hIn2

def symWriteFieldNoSplit (t1 : SymId) (f : Name) (sv : SymVal) (sym : SymState) : SymState :=
  let kept := sym.heap.filter (fun ((t, fn), _) => !(fn == f) || sym.knownNeq t t1)
  { sym with heap := ((t1, f), sv) :: kept }

def symWriteField (pool : CertPool) : Nat → SymId → Name → SymVal → SymState → List SymState
  | 0, t1, f, sv, sym => [symWriteFieldNoSplit t1 f sv sym]
  | fuel + 1, t1, f, sv, sym =>
    match sym.heap.find? (fun ((t, fn), _) => fn == f && !sym.knownEq t t1 && !sym.knownNeq t t1) with
    | none => [symWriteFieldNoSplit t1 f sv sym]
    | some ((tOther, _), _) =>
      let eqStates := (symAssumeAll pool (heapEqFacts sym t1 tOther) sym).flatMap
        (fun s1 => s1.addThingEq t1 tOther)
      let neqStates := sym.addThingNeq t1 tOther
      (eqStates ++ neqStates).flatMap (symWriteField pool fuel t1 f sv)

theorem state_setField_getField_same {s s' : State} {tid : ThingId} {f : Name} {v : Val}
    (hset : s.setField tid f v = some s') :
    s'.getField tid f = some v := by
  unfold State.setField at hset
  cases h : assocGet s.heap tid with
  | none => simp [h] at hset
  | some fields =>
    simp only [h] at hset
    injection hset with hs; subst hs
    simp [State.getField, assocGet_set_eq]

theorem state_setField_getField_other {s s' : State} {tid tid2 : ThingId} {f f2 : Name} {v : Val}
    (hset : s.setField tid f v = some s') (hdiff : f2 ≠ f ∨ tid2 ≠ tid) :
    s'.getField tid2 f2 = s.getField tid2 f2 := by
  unfold State.setField at hset
  cases h : assocGet s.heap tid with
  | none => simp [h] at hset
  | some fields =>
    simp only [h] at hset
    injection hset with hs; subst hs
    unfold State.getField
    by_cases htid : tid = tid2
    · subst htid
      have hf : f ≠ f2 := by
        cases hdiff with
        | inl h1 => exact Ne.symm h1
        | inr h2 => exact False.elim (h2 rfl)
      simp [h, assocGet_set_eq, assocGet_set_ne _ _ hf]
    · simp [assocGet_set_ne _ _ htid]

theorem symWriteFieldNoSplit_sound {ρ : Valuation} {sym : SymState} {s s' : State}
    {t1 : SymId} {f : Name} {sv : SymVal}
    (hm : sym.matches ρ s) (hset : s.setField (ρ.thing t1) f (sv.eval ρ) = some s') :
    (symWriteFieldNoSplit t1 f sv sym).matches ρ s' := by
  have hsEq : s'.globals = s.globals ∧ s'.locals = s.locals ∧ s'.oldGlobals = s.oldGlobals ∧
      s'.oldHeap = s.oldHeap ∧ s'.answer = s.answer := by
    unfold State.setField at hset
    cases h : assocGet s.heap (ρ.thing t1) with
    | none => simp [h] at hset
    | some fields => simp only [h] at hset; injection hset with hs; subst hs; exact ⟨rfl, rfl, rfl, rfl, rfl⟩
  rcases hsEq with ⟨hg, hl, hog, hoh, ha⟩
  refine ⟨hm.1, hm.2.1, hm.2.2.1, hm.2.2.2.1, hm.2.2.2.2.1, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · rw [hg]; exact hm.2.2.2.2.2.1
  · rw [hl]; exact hm.2.2.2.2.2.2.1
  · rw [hl]; exact hm.2.2.2.2.2.2.2.1
  · intro p hp
    cases hp with
    | head => exact state_setField_getField_same hset
    | tail _ hIn =>
      rcases List.mem_filter.mp hIn with ⟨hMem, hCond⟩
      have hOld := hm.2.2.2.2.2.2.2.2.1 p hMem
      simp only [Bool.or_eq_true, Bool.not_eq_true', beq_eq_false_iff_ne] at hCond
      have hdiff : p.1.2 ≠ f ∨ ρ.thing p.1.1 ≠ ρ.thing t1 := by
        cases hCond with
        | inl hne => exact Or.inl hne
        | inr hkn => exact Or.inr (knownNeq_sound hm hkn)
      rw [state_setField_getField_other hset hdiff]
      exact hOld
  · rw [hog]; exact hm.2.2.2.2.2.2.2.2.2.1
  · intro p hp
    have hOld := hm.2.2.2.2.2.2.2.2.2.2.1 p hp
    unfold State.getOldField at hOld ⊢
    rw [hoh]; exact hOld
  · rw [ha]; exact hm.2.2.2.2.2.2.2.2.2.2.2

theorem symWriteFieldNoSplit_bounded {sym : SymState} {t1 : SymId} {f : Name} {sv : SymVal}
    (hb : sym.bounded) (ht1 : t1 < sym.nextId) (hsv : symValLt sym.nextId sv) :
    (symWriteFieldNoSplit t1 f sv sym).bounded ∧ (symWriteFieldNoSplit t1 f sv sym).nextId = sym.nextId := by
  refine ⟨⟨hb.1, hb.2.1, hb.2.2.1, hb.2.2.2.1, hb.2.2.2.2.1, hb.2.2.2.2.2.1, hb.2.2.2.2.2.2.1, ?_,
    hb.2.2.2.2.2.2.2.2⟩, rfl⟩
  intro p hp
  cases hp with
  | head => exact ⟨ht1, hsv⟩
  | tail _ hIn => exact hb.2.2.2.2.2.2.2.1 p (List.mem_filter.mp hIn).1

theorem symWriteField_sound (pool : CertPool) (ρ : Valuation) (s s' : State)
    (t1 : SymId) (f : Name) (sv : SymVal)
    (hset : s.setField (ρ.thing t1) f (sv.eval ρ) = some s') :
    ∀ fuel sym, sym.matches ρ s →
      ∃ sym' ∈ symWriteField pool fuel t1 f sv sym, sym'.matches ρ s' := by
  intro fuel
  induction fuel with
  | zero =>
    intro sym hm
    exact ⟨symWriteFieldNoSplit t1 f sv sym, by simp [symWriteField], symWriteFieldNoSplit_sound hm hset⟩
  | succ k ih =>
    intro sym hm
    unfold symWriteField
    cases hfind : sym.heap.find? (fun p => p.1.2 == f && !sym.knownEq p.1.1 t1 && !sym.knownNeq p.1.1 t1) with
    | none =>
      exact ⟨symWriteFieldNoSplit t1 f sv sym, by simp, symWriteFieldNoSplit_sound hm hset⟩
    | some entry =>
      rcases entry with ⟨⟨tOther, fn⟩, oldV⟩
      by_cases heq : ρ.thing t1 = ρ.thing tOther
      · have hfacts := heapEqFacts_sound hm heq
        rcases symAssumeAll_sound pool ρ s (heapEqFacts sym t1 tOther) [sym] ⟨sym, List.Mem.head _, hm⟩ hfacts with ⟨s1, hs1Mem, hs1m⟩
        have hEqEval : (SymBool.eqThing t1 tOther).eval ρ = true := by simp [SymBool.eval, heq]
        rcases symAssumeBool_sound pool ρ s (.eqThing t1 tOther) true s1 hs1m hEqEval with ⟨s2, hs2Mem, hs2m⟩
        rcases ih s2 hs2m with ⟨sym', hsym'Mem, hsym'm⟩
        refine ⟨sym', ?_, hsym'm⟩
        simp only [List.mem_flatMap, List.mem_append]
        refine ⟨s2, Or.inl ?_, hsym'Mem⟩
        exact ⟨s1, hs1Mem, hs2Mem⟩
      · have hNeqEval : (SymBool.eqThing t1 tOther).eval ρ = false := by
          simp only [SymBool.eval]
          exact beq_false_of_ne heq
        rcases symAssumeBool_sound pool ρ s (.eqThing t1 tOther) false sym hm hNeqEval with ⟨s2, hs2Mem, hs2m⟩
        rcases ih s2 hs2m with ⟨sym', hsym'Mem, hsym'm⟩
        refine ⟨sym', ?_, hsym'm⟩
        simp only [List.mem_flatMap, List.mem_append]
        exact ⟨s2, Or.inr hs2Mem, hsym'Mem⟩

theorem symWriteField_bounded (pool : CertPool) (t1 : SymId) (f : Name) (sv : SymVal) :
    ∀ fuel sym sym', sym.bounded → t1 < sym.nextId → symValLt sym.nextId sv →
      sym' ∈ symWriteField pool fuel t1 f sv sym →
      sym'.bounded ∧ sym'.nextId = sym.nextId := by
  intro fuel
  induction fuel with
  | zero =>
    intro sym sym' hb ht1 hsv hmem
    simp [symWriteField] at hmem; subst hmem
    exact symWriteFieldNoSplit_bounded hb ht1 hsv
  | succ k ih =>
    intro sym sym' hb ht1 hsv hmem
    unfold symWriteField at hmem
    cases hfind : sym.heap.find? (fun p => p.1.2 == f && !sym.knownEq p.1.1 t1 && !sym.knownNeq p.1.1 t1) with
    | none =>
      simp only [hfind, List.mem_singleton] at hmem; subst hmem
      exact symWriteFieldNoSplit_bounded hb ht1 hsv
    | some entry =>
      rcases entry with ⟨⟨tOther, fn⟩, oldV⟩
      have htOther : tOther < sym.nextId := (hb.2.2.2.2.2.2.2.1 _ (List.mem_of_find?_eq_some hfind)).1
      simp only [hfind, List.mem_flatMap, List.mem_append] at hmem
      rcases hmem with ⟨s2, hs2, hfin⟩
      have hs2b : s2.bounded ∧ s2.nextId = sym.nextId := by
        cases hs2 with
        | inl hEq =>
          rcases hEq with ⟨s1, hs1, hAdd⟩
          have hs1b := symAssumeAll_bounded pool sym.nextId (heapEqFacts sym t1 tOther) [sym]
            (fun x hx => by simp at hx; subst hx; exact ⟨hb, rfl⟩)
            (heapEqFacts_bounded hb) s1 hs1
          have hAddB := symAssumeBool_bounded pool (.eqThing t1 tOther) true s1 s2 hs1b.1
            (by rw [hs1b.2]; exact ⟨ht1, htOther⟩) hAdd
          exact ⟨hAddB.1, hAddB.2.trans hs1b.2⟩
        | inr hNeq =>
          exact symAssumeBool_bounded pool (.eqThing t1 tOther) false sym s2 hb ⟨ht1, htOther⟩ hNeq
      have hfinB := ih s2 sym' hs2b.1 (by rw [hs2b.2]; exact ht1) (by rw [hs2b.2]; exact hsv) hfin
      exact ⟨hfinB.1, hfinB.2.trans hs2b.2⟩

def noDupKeys {α β : Type} [BEq α] : List (α × β) → Bool
  | [] => true
  | (k, _) :: rest => !(rest.any (fun p => p.1 == k)) && noDupKeys rest

def symCreateThing (tid : ThingId) (fs : List (Name × SymVal)) (sym : SymState) : Option SymState :=
  if noDupKeys fs then
    let tNew := sym.nextId
    let newNeqs := sym.namedThings.filterMap fun (tid', t) =>
      if tid' != tid then some (t, tNew) else none
    let sym1 : SymState := {
      sym with
      thingNeqs := newNeqs ++ sym.thingNeqs
      namedThings := (tid, tNew) :: sym.namedThings
      nextId := sym.nextId + 1
    }
    let keptHeap := sym1.heap.filter (fun ((t, _), _) => sym1.knownNeq t tNew)
    let addedHeap := fs.map (fun (fn, fv) => ((tNew, fn), fv))
    some { sym1 with heap := addedHeap ++ keptHeap }
  else
    none

theorem assocGet_of_noDupKeys {α β : Type} [BEq α] [LawfulBEq α] :
    ∀ (xs : List (α × β)) {k : α} {v : β}, noDupKeys xs = true → (k, v) ∈ xs →
      assocGet xs k = some v := by
  intro xs
  induction xs with
  | nil => intro _ _ _ h; cases h
  | cons p rest ih =>
    rcases p with ⟨k', v'⟩
    intro k v hnd hmem
    simp only [noDupKeys, Bool.and_eq_true, Bool.not_eq_true'] at hnd
    cases hmem with
    | head => simp [assocGet]
    | tail _ hIn =>
      have hne : (k' == k) = false := by
        cases heq : (k' == k) with
        | false => rfl
        | true =>
          have hk : k' = k := beq_iff_eq.mp heq
          subst hk
          have hany : rest.any (fun q => q.1 == k') = true :=
            List.any_eq_true.mpr ⟨(k', v), hIn, beq_self_eq_true k'⟩
          rw [hany] at hnd; cases hnd.1
      simp only [assocGet, hne, Bool.false_eq_true, ↓reduceIte]
      exact ih hnd.2 hIn

theorem symCreateThing_sound {ρ : Valuation} {sym sym' : SymState} {s : State}
    {tid : ThingId} {fs : List (Name × SymVal)}
    (hb : sym.bounded) (hm : sym.matches ρ s)
    (hfsLt : ∀ p ∈ fs, symValLt sym.nextId p.2)
    (hcr : symCreateThing tid fs sym = some sym') :
    let ρ' := ρ.setThing sym.nextId tid
    Valuation.agreeLt sym.nextId ρ ρ' ∧
    sym'.bounded ∧
    sym'.nextId = sym.nextId + 1 ∧
    sym'.matches ρ' (s.createThing tid (fs.map (fun (k, v) => (k, v.eval ρ)))) := by
  intro ρ'
  unfold symCreateThing at hcr
  cases hnd : noDupKeys fs with
  | false => simp [hnd] at hcr
  | true =>
    simp only [hnd, ↓reduceIte] at hcr
    injection hcr with hsym'
    subst hsym'
    have hag : Valuation.agreeLt sym.nextId ρ ρ' := agreeLt_setThing (Nat.le_refl _)
    have hm1 : sym.matches ρ' s := matches_of_agreeLt hb hm hag
    have hρNew : ρ'.thing sym.nextId = tid := by simp [ρ', Valuation.setThing]
    have hle : sym.nextId ≤ sym.nextId + 1 := Nat.le_succ _
    have hsym1Neq : ∀ p ∈ (sym.namedThings.filterMap (fun (tid', t) => if tid' != tid then some (t, sym.nextId) else none) ++ sym.thingNeqs),
        ρ'.thing p.1 ≠ ρ'.thing p.2 := by
      intro p hp
      cases List.mem_append.mp hp with
      | inl h1 =>
        rcases List.mem_filterMap.mp h1 with ⟨⟨tid', t⟩, hIn, hOpt⟩
        by_cases hne : tid' != tid
        · simp only [hne, ↓reduceIte] at hOpt
          injection hOpt with hpEq; subst hpEq
          have htEq := hm1.2.2.2.2.1 (tid', t) hIn
          rw [htEq, hρNew]
          exact bne_iff_ne.mp hne
        · simp [hne] at hOpt
      | inr h2 => exact hm1.2.2.2.1 p h2
    have hndMap : noDupKeys (fs.map (fun (k, v) => (k, v.eval ρ))) = true := by
      clear hfsLt hsym1Neq hm1 hm hb
      induction fs with
      | nil => rfl
      | cons q rest ih =>
        rcases q with ⟨k, v⟩
        simp only [List.map, noDupKeys, Bool.and_eq_true, Bool.not_eq_true'] at hnd ⊢
        refine ⟨?_, ih hnd.2⟩
        cases hany : (rest.map (fun x => (x.1, x.2.eval ρ))).any (fun p => p.1 == k) with
        | false => rfl
        | true =>
          rcases List.any_eq_true.mp hany with ⟨⟨k2, v2⟩, hIn, hk2⟩
          rcases List.mem_map.mp hIn with ⟨⟨k3, v3⟩, hIn3, heq3⟩
          injection heq3 with hk3 _
          subst hk3
          have hcontra : rest.any (fun p => p.1 == k) = true := List.any_eq_true.mpr ⟨(k3, v3), hIn3, hk2⟩
          rw [hcontra] at hnd; cases hnd.1
    refine ⟨hag, ?_, rfl, ?_⟩
    · refine ⟨fun f hf => symLinLt_mono hle (hb.1 f hf),
        fun p hp => Nat.lt_of_lt_of_le (hb.2.1 p hp) hle,
        fun p hp => ⟨Nat.lt_of_lt_of_le (hb.2.2.1 p hp).1 hle, Nat.lt_of_lt_of_le (hb.2.2.1 p hp).2 hle⟩,
        ?_, ?_,
        fun p hp => symValLt_mono hle (hb.2.2.2.2.2.1 p hp),
        fun p hp w hw => symValLt_mono hle (hb.2.2.2.2.2.2.1 p hp w hw),
        ?_,
        fun p hp => symValLt_mono hle (hb.2.2.2.2.2.2.2.2.1 p hp),
        fun p hp => ⟨Nat.lt_of_lt_of_le (hb.2.2.2.2.2.2.2.2.2.1 p hp).1 hle, symValLt_mono hle (hb.2.2.2.2.2.2.2.2.2.1 p hp).2⟩,
        fun sv hans => symValLt_mono hle (hb.2.2.2.2.2.2.2.2.2.2 sv hans)⟩
      · intro p hp
        cases List.mem_append.mp hp with
        | inl h1 =>
          rcases List.mem_filterMap.mp h1 with ⟨⟨tid', t⟩, hIn, hOpt⟩
          by_cases hne : tid' != tid
          · simp only [hne, ↓reduceIte] at hOpt
            injection hOpt with hpEq; subst hpEq
            exact ⟨Nat.lt_of_lt_of_le (hb.2.2.2.2.1 (tid', t) hIn) hle, Nat.lt_succ_self _⟩
          · simp [hne] at hOpt
        | inr h2 =>
          exact ⟨Nat.lt_of_lt_of_le (hb.2.2.2.1 p h2).1 hle, Nat.lt_of_lt_of_le (hb.2.2.2.1 p h2).2 hle⟩
      · intro p hp
        cases hp with
        | head => exact Nat.lt_succ_self _
        | tail _ hIn => exact Nat.lt_of_lt_of_le (hb.2.2.2.2.1 p hIn) hle
      · intro p hp
        cases List.mem_append.mp hp with
        | inl h1 =>
          rcases List.mem_map.mp h1 with ⟨⟨fn, fv⟩, hIn, rfl⟩
          exact ⟨Nat.lt_succ_self _, symValLt_mono hle (hfsLt (fn, fv) hIn)⟩
        | inr h2 =>
          have hIn := (List.mem_filter.mp h2).1
          exact ⟨Nat.lt_of_lt_of_le (hb.2.2.2.2.2.2.2.1 p hIn).1 hle, symValLt_mono hle (hb.2.2.2.2.2.2.2.1 p hIn).2⟩
    · refine ⟨hm1.1, hm1.2.1, hm1.2.2.1, hsym1Neq, ?_,
        hm1.2.2.2.2.2.1, hm1.2.2.2.2.2.2.1, hm1.2.2.2.2.2.2.2.1, ?_,
        hm1.2.2.2.2.2.2.2.2.2.1, hm1.2.2.2.2.2.2.2.2.2.2.1, hm1.2.2.2.2.2.2.2.2.2.2.2⟩
      · intro p hp
        cases hp with
        | head => exact hρNew
        | tail _ hIn => exact hm1.2.2.2.2.1 p hIn
      · intro p hp
        cases List.mem_append.mp hp with
        | inl h1 =>
          rcases List.mem_map.mp h1 with ⟨⟨fn, fv⟩, hIn, rfl⟩
          simp only [State.getField, State.createThing, hρNew, assocGet_set_eq]
          have hfvEq : fv.eval ρ = fv.eval ρ' := symVal_eval_agreeLt hag (hfsLt (fn, fv) hIn)
          rw [← hfvEq]
          exact assocGet_of_noDupKeys (fs.map (fun (k, v) => (k, v.eval ρ))) hndMap
            (List.mem_map.mpr ⟨(fn, fv), hIn, rfl⟩)
        | inr h2 =>
          rcases List.mem_filter.mp h2 with ⟨hIn, hNeq⟩
          have hOld := hm1.2.2.2.2.2.2.2.2.1 p hIn
          have hNeqP : ρ'.thing p.1.1 ≠ ρ'.thing sym.nextId := by
            unfold SymState.knownNeq at hNeq
            rcases List.any_eq_true.mp hNeq with ⟨⟨a, b⟩, hInN, hM⟩
            have hab := hsym1Neq (a, b) hInN
            simp only [Bool.or_eq_true, Bool.and_eq_true, beq_iff_eq] at hM
            cases hM with
            | inl h1 => rw [← h1.1, ← h1.2]; exact hab
            | inr h2 => rw [← h2.1, ← h2.2]; exact Ne.symm hab
          rw [hρNew] at hNeqP
          unfold State.getField State.createThing
          rw [assocGet_set_ne _ _ (Ne.symm hNeqP)]
          exact hOld

def exprDepth : Expr → Nat
  | .const _ => 1
  | .var _ => 1
  | .oldVar _ => 1
  | .answer => 1
  | .field t _ => exprDepth t + 1
  | .oldField t _ => exprDepth t + 1
  | .neg e => exprDepth e + 1
  | .abs e => exprDepth e + 1
  | .not e => exprDepth e + 1
  | .bin _ l r => max (exprDepth l) (exprDepth r) + 1
  | .cmp _ l r => max (exprDepth l) (exprDepth r) + 1
  | .and l r => max (exprDepth l) (exprDepth r) + 1
  | .or l r => max (exprDepth l) (exprDepth r) + 1
  | .workout _ args => args.foldl (fun acc a => max acc (exprDepth a)) 0 + 1

def exprWorkoutFree : Expr → Bool
  | .const _ => true
  | .var _ => true
  | .oldVar _ => true
  | .answer => true
  | .field t _ => exprWorkoutFree t
  | .oldField t _ => exprWorkoutFree t
  | .neg e => exprWorkoutFree e
  | .abs e => exprWorkoutFree e
  | .not e => exprWorkoutFree e
  | .bin _ l r => exprWorkoutFree l && exprWorkoutFree r
  | .cmp _ l r => exprWorkoutFree l && exprWorkoutFree r
  | .and l r => exprWorkoutFree l && exprWorkoutFree r
  | .or l r => exprWorkoutFree l && exprWorkoutFree r
  | .workout _ _ => false

def symEvalCmp (op : CmpOp) (l r : SymVal) : Option SymBool :=
  match op with
  | .eq => some (symValEq l r)
  | .ne => some (.not (symValEq l r))
  | .lt => match l, r with | .num a, .num b => some (.lin ⟨b.sub a, true⟩) | _, _ => none
  | .le => match l, r with | .num a, .num b => some (.lin ⟨b.sub a, false⟩) | _, _ => none
  | .gt => match l, r with | .num a, .num b => some (.lin ⟨a.sub b, true⟩) | _, _ => none
  | .ge => match l, r with | .num a, .num b => some (.lin ⟨a.sub b, false⟩) | _, _ => none

theorem symEvalCmp_sound (ρ : Valuation) (op : CmpOp) (l r : SymVal) (b : SymBool)
    (h : symEvalCmp op l r = some b) :
    evalCmpOp op (l.eval ρ) (r.eval ρ) = some (b.eval ρ) := by
  cases op with
  | eq =>
    simp only [symEvalCmp] at h; injection h with hb; subst hb
    simp [evalCmpOp, symValEq_eval_iff]
  | ne =>
    simp only [symEvalCmp] at h; injection h with hb; subst hb
    simp [evalCmpOp, SymBool.eval, symValEq_eval_iff, bne]
  | lt =>
    cases l with
    | num a =>
      cases r with
      | num b =>
        simp only [symEvalCmp] at h; injection h with hb; subst hb
        simp only [evalCmpOp, SymVal.eval, SymBool.eval, linExpr_eval_sub, ↓reduceIte]
        congr 1; simp only [decide_eq_decide]
        constructor
        · intro hlt
          have := Rat.add_lt_add_right (c := - a.eval ρ.num).mpr hlt
          simpa [Rat.add_neg_cancel, Rat.sub_eq_add_neg] using this
        · intro hpos
          have := Rat.add_lt_add_right (c := a.eval ρ.num).mpr hpos
          simpa [Rat.sub_add_cancel, Rat.zero_add] using this
      | _ => simp [symEvalCmp] at h
    | _ => simp [symEvalCmp] at h
  | le =>
    cases l with
    | num a =>
      cases r with
      | num b =>
        simp only [symEvalCmp] at h; injection h with hb; subst hb
        simp only [evalCmpOp, SymVal.eval, SymBool.eval, linExpr_eval_sub, Bool.false_eq_true, ↓reduceIte]
        congr 1; simp only [decide_eq_decide]
        constructor
        · intro hle
          have := Rat.add_le_add_right (c := - a.eval ρ.num).mpr hle
          simpa [Rat.add_neg_cancel, Rat.sub_eq_add_neg] using this
        · intro hnn
          have := Rat.add_le_add_right (c := a.eval ρ.num).mpr hnn
          simpa [Rat.sub_add_cancel, Rat.zero_add] using this
      | _ => simp [symEvalCmp] at h
    | _ => simp [symEvalCmp] at h
  | gt =>
    cases l with
    | num a =>
      cases r with
      | num b =>
        simp only [symEvalCmp] at h; injection h with hb; subst hb
        simp only [evalCmpOp, SymVal.eval, SymBool.eval, linExpr_eval_sub, ↓reduceIte]
        congr 1; simp only [decide_eq_decide]
        constructor
        · intro hlt
          have := Rat.add_lt_add_right (c := - b.eval ρ.num).mpr hlt
          simpa [Rat.add_neg_cancel, Rat.sub_eq_add_neg] using this
        · intro hpos
          have := Rat.add_lt_add_right (c := b.eval ρ.num).mpr hpos
          simpa [Rat.sub_add_cancel, Rat.zero_add] using this
      | _ => simp [symEvalCmp] at h
    | _ => simp [symEvalCmp] at h
  | ge =>
    cases l with
    | num a =>
      cases r with
      | num b =>
        simp only [symEvalCmp] at h; injection h with hb; subst hb
        simp only [evalCmpOp, SymVal.eval, SymBool.eval, linExpr_eval_sub, Bool.false_eq_true, ↓reduceIte]
        congr 1; simp only [decide_eq_decide]
        constructor
        · intro hle
          have := Rat.add_le_add_right (c := - b.eval ρ.num).mpr hle
          simpa [Rat.add_neg_cancel, Rat.sub_eq_add_neg] using this
        · intro hnn
          have := Rat.add_le_add_right (c := b.eval ρ.num).mpr hnn
          simpa [Rat.sub_add_cancel, Rat.zero_add] using this
      | _ => simp [symEvalCmp] at h
    | _ => simp [symEvalCmp] at h

theorem symEvalCmp_bounded {n : SymId} {op : CmpOp} {l r : SymVal} {b : SymBool}
    (hl : symValLt n l) (hr : symValLt n r) (h : symEvalCmp op l r = some b) :
    symBoolLt n b := by
  cases op with
  | eq => simp [symEvalCmp] at h; subst h; exact symValEq_bounded hl hr
  | ne => simp [symEvalCmp] at h; subst h; exact symValEq_bounded hl hr
  | lt => cases l <;> cases r <;> simp [symEvalCmp] at h; subst h; exact symLinLt_sub hr hl
  | le => cases l <;> cases r <;> simp [symEvalCmp] at h; subst h; exact symLinLt_sub hr hl
  | gt => cases l <;> cases r <;> simp [symEvalCmp] at h; subst h; exact symLinLt_sub hl hr
  | ge => cases l <;> cases r <;> simp [symEvalCmp] at h; subst h; exact symLinLt_sub hl hr

def symEvalPure (sym : SymState) : Expr → Option SymVal
  | .const (.num r) => some (.num (LinExpr.ofRat r))
  | .const (.bool b) => some (.bool (.lit b))
  | .const (.text s) => some (.text s)
  | .const (.thing tid) =>
    match sym.namedThings.find? (fun p => p.1 == tid) with
    | some (_, id) => some (.thing id)
    | none => none
  | .var x => sym.getVar x
  | .oldVar x => assocGet sym.oldGlobals x
  | .field target f =>
    match symEvalPure sym target with
    | some (.thing t) => sym.getField t f
    | _ => none
  | .oldField target f =>
    match symEvalPure sym target with
    | some (.thing t) => sym.getOldField t f
    | _ => none
  | .answer => sym.answer
  | .neg inner =>
    match symEvalPure sym inner with
    | some (.num e) => some (.num e.neg)
    | _ => none
  | .abs _ => none
  | .bin op l r =>
    match symEvalPure sym l, symEvalPure sym r with
    | some (.num a), some (.num b) =>
      match op with
      | .add => some (.num (a.add b))
      | .sub => some (.num (a.sub b))
      | .mul =>
        if a.terms.isEmpty then some (.num (b.scale a.const))
        else if b.terms.isEmpty then some (.num (a.scale b.const))
        else none
      | .div =>
        if b.terms.isEmpty && !(b.const == 0) then some (.num (a.scale ((1 : Rat) / b.const)))
        else none
    | _, _ => none
  | .cmp op l r =>
    match symEvalPure sym l, symEvalPure sym r with
    | some lv, some rv =>
      match symEvalCmp op lv rv with
      | some b => some (.bool b)
      | none => none
    | _, _ => none
  | .not inner =>
    match symEvalPure sym inner with
    | some (.bool b) => some (.bool (.not b))
    | _ => none
  | .and l r =>
    match symEvalPure sym l, symEvalPure sym r with
    | some (.bool b1), some (.bool b2) => some (.bool (.and b1 b2))
    | _, _ => none
  | .or l r =>
    match symEvalPure sym l, symEvalPure sym r with
    | some (.bool b1), some (.bool b2) => some (.bool (.or b1 b2))
    | _, _ => none
  | .workout _ _ => none

theorem rat_div_eq_inv_mul (a c : Rat) : a / c = ((1 : Rat) / c) * a := by
  rw [Rat.div_def, Rat.div_def, Rat.one_mul, Rat.mul_comm]

theorem symEvalPure_sound (env : Env) {ρ : Valuation} {sym : SymState} {s : State}
    (hm : sym.matches ρ s) :
    ∀ e sv, symEvalPure sym e = some sv →
      ∀ fuel, exprDepth e ≤ fuel → evalExpr env fuel e s = .ok (sv.eval ρ) []
  | .const v, sv, h, fuel, hle => by
    cases fuel with
    | zero => simp [exprDepth] at hle
    | succ k =>
      cases v with
      | num r => simp [symEvalPure] at h; subst h; simp [evalExpr, SymVal.eval, LinExpr.eval, LinExpr.ofRat, evalTerms, Rat.add_zero]
      | bool b => simp [symEvalPure] at h; subst h; simp [evalExpr, SymVal.eval, SymBool.eval]
      | text t => simp [symEvalPure] at h; subst h; simp [evalExpr, SymVal.eval]
      | thing tid =>
        simp only [symEvalPure] at h
        cases hf : sym.namedThings.find? (fun p => p.1 == tid) with
        | none => simp [hf] at h
        | some p =>
          simp only [hf] at h; injection h with hsv; subst hsv
          have hmem := List.mem_of_find?_eq_some hf
          have hpred0 := List.find?_some hf
          have hpred : p.1 = tid := beq_iff_eq.mp hpred0
          have ht := hm.2.2.2.2.1 p hmem
          rw [hpred] at ht
          simp [evalExpr, SymVal.eval, ht]
  | .var x, sv, h, fuel, hle => by
    cases fuel with
    | zero => simp [exprDepth] at hle
    | succ k =>
      simp only [symEvalPure] at h
      simp [evalExpr, symGetVar_sound hm h]
  | .oldVar x, sv, h, fuel, hle => by
    cases fuel with
    | zero => simp [exprDepth] at hle
    | succ k =>
      simp only [symEvalPure] at h
      simp [evalExpr, hm.2.2.2.2.2.2.2.2.2.1 x sv h]
  | .field target f, sv, h, fuel, hle => by
    cases fuel with
    | zero => simp [exprDepth] at hle
    | succ k =>
      simp only [exprDepth] at hle
      simp only [symEvalPure] at h
      cases ht : symEvalPure sym target with
      | none => simp [ht] at h
      | some tv =>
        rw [ht] at h
        cases tv with
        | thing tid =>
          have hev := symEvalPure_sound env hm target (.thing tid) ht k (by omega)
          simp only [evalExpr, hev, SymVal.eval, symGetField_sound hm h]
        | _ => simp at h
  | .oldField target f, sv, h, fuel, hle => by
    cases fuel with
    | zero => simp [exprDepth] at hle
    | succ k =>
      simp only [exprDepth] at hle
      simp only [symEvalPure] at h
      cases ht : symEvalPure sym target with
      | none => simp [ht] at h
      | some tv =>
        rw [ht] at h
        cases tv with
        | thing tid =>
          have hev := symEvalPure_sound env hm target (.thing tid) ht k (by omega)
          simp only [evalExpr, hev, SymVal.eval, symGetOldField_sound hm h]
        | _ => simp at h
  | .answer, sv, h, fuel, hle => by
    cases fuel with
    | zero => simp [exprDepth] at hle
    | succ k =>
      simp only [symEvalPure] at h
      simp [evalExpr, hm.2.2.2.2.2.2.2.2.2.2.2 sv h]
  | .neg inner, sv, h, fuel, hle => by
    cases fuel with
    | zero => simp [exprDepth] at hle
    | succ k =>
      simp only [exprDepth] at hle
      simp only [symEvalPure] at h
      cases hi : symEvalPure sym inner with
      | none => simp [hi] at h
      | some iv =>
        rw [hi] at h
        cases iv with
        | num e =>
          injection h with hsv; subst hsv
          have hev := symEvalPure_sound env hm inner (.num e) hi k (by omega)
          simp [evalExpr, hev, SymVal.eval, linExpr_eval_neg]
        | _ => simp at h
  | .abs _, _, h, _, _ => by simp [symEvalPure] at h
  | .bin op l r, sv, h, fuel, hle => by
    cases fuel with
    | zero => simp [exprDepth] at hle
    | succ k =>
      simp only [exprDepth] at hle
      simp only [symEvalPure] at h
      cases hl : symEvalPure sym l with
      | none => simp [hl] at h
      | some lv =>
        cases hr : symEvalPure sym r with
        | none => simp [hl, hr] at h
        | some rv =>
          rw [hl, hr] at h
          cases lv with
          | num a =>
            cases rv with
            | num b =>
              have hevL := symEvalPure_sound env hm l (.num a) hl k (by omega)
              have hevR := symEvalPure_sound env hm r (.num b) hr k (by omega)
              cases op with
              | add =>
                injection h with hsv; subst hsv
                simp [evalExpr, hevL, hevR, evalBinOp, SymVal.eval, linExpr_eval_add]
              | sub =>
                injection h with hsv; subst hsv
                simp [evalExpr, hevL, hevR, evalBinOp, SymVal.eval, linExpr_eval_sub]
              | mul =>
                by_cases ha : a.terms.isEmpty
                · simp only [ha, ↓reduceIte] at h; injection h with hsv; subst hsv
                  have haT : a.terms = [] := List.isEmpty_iff.mp ha
                  have haE : a.eval ρ.num = a.const := by simp [LinExpr.eval, haT, evalTerms, Rat.add_zero]
                  simp [evalExpr, hevL, hevR, evalBinOp, SymVal.eval, linExpr_eval_scale, haE]
                · simp only [ha, Bool.false_eq_true, ↓reduceIte] at h
                  by_cases hb : b.terms.isEmpty
                  · simp only [hb, ↓reduceIte] at h; injection h with hsv; subst hsv
                    have hbT : b.terms = [] := List.isEmpty_iff.mp hb
                    have hbE : b.eval ρ.num = b.const := by simp [LinExpr.eval, hbT, evalTerms, Rat.add_zero]
                    simp [evalExpr, hevL, hevR, evalBinOp, SymVal.eval, linExpr_eval_scale, hbE, Rat.mul_comm]
                  · simp [hb] at h
              | div =>
                by_cases hbd : b.terms.isEmpty && !(b.const == 0)
                · simp only [hbd, ↓reduceIte] at h; injection h with hsv; subst hsv
                  simp only [Bool.and_eq_true, Bool.not_eq_true'] at hbd
                  have hbT : b.terms = [] := List.isEmpty_iff.mp hbd.1
                  have hbE : b.eval ρ.num = b.const := by simp [LinExpr.eval, hbT, evalTerms, Rat.add_zero]
                  simp only [evalExpr, hevL, hevR, evalBinOp, SymVal.eval, linExpr_eval_scale, hbE, hbd.2, Bool.false_eq_true, ↓reduceIte, List.append_nil]
                  rw [rat_div_eq_inv_mul]
                · simp [hbd] at h
            | _ => simp at h
          | _ => simp at h
  | .cmp op l r, sv, h, fuel, hle => by
    cases fuel with
    | zero => simp [exprDepth] at hle
    | succ k =>
      simp only [exprDepth] at hle
      simp only [symEvalPure] at h
      cases hl : symEvalPure sym l with
      | none => simp [hl] at h
      | some lv =>
        cases hr : symEvalPure sym r with
        | none => simp [hl, hr] at h
        | some rv =>
          rw [hl, hr] at h
          cases hc : symEvalCmp op lv rv with
          | none => simp [hc] at h
          | some b =>
            simp only [hc] at h; injection h with hsv; subst hsv
            have hevL := symEvalPure_sound env hm l lv hl k (by omega)
            have hevR := symEvalPure_sound env hm r rv hr k (by omega)
            simp only [evalExpr, hevL, hevR, symEvalCmp_sound ρ op lv rv b hc, List.append_nil]
            rfl
  | .not inner, sv, h, fuel, hle => by
    cases fuel with
    | zero => simp [exprDepth] at hle
    | succ k =>
      simp only [exprDepth] at hle
      simp only [symEvalPure] at h
      cases hi : symEvalPure sym inner with
      | none => simp [hi] at h
      | some iv =>
        rw [hi] at h
        cases iv with
        | bool b =>
          injection h with hsv; subst hsv
          have hev := symEvalPure_sound env hm inner (.bool b) hi k (by omega)
          simp [evalExpr, hev, SymVal.eval, SymBool.eval]
        | _ => simp at h
  | .and l r, sv, h, fuel, hle => by
    cases fuel with
    | zero => simp [exprDepth] at hle
    | succ k =>
      simp only [exprDepth] at hle
      simp only [symEvalPure] at h
      cases hl : symEvalPure sym l with
      | none => simp [hl] at h
      | some lv =>
        cases hr : symEvalPure sym r with
        | none => simp [hl, hr] at h
        | some rv =>
          rw [hl, hr] at h
          cases lv with
          | bool b1 =>
            cases rv with
            | bool b2 =>
              injection h with hsv; subst hsv
              have hevL := symEvalPure_sound env hm l (.bool b1) hl k (by omega)
              have hevR := symEvalPure_sound env hm r (.bool b2) hr k (by omega)
              cases hb1 : b1.eval ρ with
              | false => simp [evalExpr, hevL, SymVal.eval, SymBool.eval, hb1]
              | true => simp [evalExpr, hevL, hevR, SymVal.eval, SymBool.eval, hb1]
            | _ => simp at h
          | _ => simp at h
  | .or l r, sv, h, fuel, hle => by
    cases fuel with
    | zero => simp [exprDepth] at hle
    | succ k =>
      simp only [exprDepth] at hle
      simp only [symEvalPure] at h
      cases hl : symEvalPure sym l with
      | none => simp [hl] at h
      | some lv =>
        cases hr : symEvalPure sym r with
        | none => simp [hl, hr] at h
        | some rv =>
          rw [hl, hr] at h
          cases lv with
          | bool b1 =>
            cases rv with
            | bool b2 =>
              injection h with hsv; subst hsv
              have hevL := symEvalPure_sound env hm l (.bool b1) hl k (by omega)
              have hevR := symEvalPure_sound env hm r (.bool b2) hr k (by omega)
              cases hb1 : b1.eval ρ with
              | true => simp [evalExpr, hevL, SymVal.eval, SymBool.eval, hb1]
              | false => simp [evalExpr, hevL, hevR, SymVal.eval, SymBool.eval, hb1]
            | _ => simp at h
          | _ => simp at h
  | .workout _ _, _, h, _, _ => by simp [symEvalPure] at h

theorem symEvalPure_bounded {sym : SymState} (hb : sym.bounded) :
    ∀ e sv, symEvalPure sym e = some sv → symValLt sym.nextId sv
  | .const v, sv, h => by
    cases v with
    | num r => simp [symEvalPure] at h; subst h; intro p hp; cases hp
    | bool b => simp [symEvalPure] at h; subst h; trivial
    | text s => simp [symEvalPure] at h; subst h; trivial
    | thing tid =>
      simp only [symEvalPure] at h
      cases hf : sym.namedThings.find? (fun p => p.1 == tid) with
      | none => simp [hf] at h
      | some p =>
        simp only [hf] at h; injection h with hsv; subst hsv
        exact hb.2.2.2.2.1 p (List.mem_of_find?_eq_some hf)
  | .var x, sv, h => symGetVar_bounded hb h
  | .oldVar x, sv, h => hb.2.2.2.2.2.2.2.2.1 (x, sv) (assocGet_mem h)
  | .field target f, sv, h => by
    simp only [symEvalPure] at h
    cases ht : symEvalPure sym target with
    | none => simp [ht] at h
    | some tv =>
      rw [ht] at h
      cases tv with
      | thing tid => exact symGetField_bounded hb h
      | _ => simp at h
  | .oldField target f, sv, h => by
    simp only [symEvalPure] at h
    cases ht : symEvalPure sym target with
    | none => simp [ht] at h
    | some tv =>
      rw [ht] at h
      cases tv with
      | thing tid => exact symGetOldField_bounded hb h
      | _ => simp at h
  | .answer, sv, h => hb.2.2.2.2.2.2.2.2.2.2 sv h
  | .neg inner, sv, h => by
    simp only [symEvalPure] at h
    cases hi : symEvalPure sym inner with
    | none => simp [hi] at h
    | some iv =>
      rw [hi] at h
      cases iv with
      | num e => injection h with hsv; subst hsv; exact symLinLt_neg (symEvalPure_bounded hb inner (.num e) hi)
      | _ => simp at h
  | .abs _, _, h => by simp [symEvalPure] at h
  | .bin op l r, sv, h => by
    simp only [symEvalPure] at h
    cases hl : symEvalPure sym l with
    | none => simp [hl] at h
    | some lv =>
      cases hr : symEvalPure sym r with
      | none => simp [hl, hr] at h
      | some rv =>
        rw [hl, hr] at h
        cases lv with
        | num a =>
          cases rv with
          | num b =>
            have hltA := symEvalPure_bounded hb l (.num a) hl
            have hltB := symEvalPure_bounded hb r (.num b) hr
            cases op with
            | add => injection h with hsv; subst hsv; exact symLinLt_add hltA hltB
            | sub => injection h with hsv; subst hsv; exact symLinLt_sub hltA hltB
            | mul =>
              by_cases ha : a.terms.isEmpty
              · simp only [ha, ↓reduceIte] at h; injection h with hsv; subst hsv; exact symLinLt_scale hltB
              · simp only [ha, Bool.false_eq_true, ↓reduceIte] at h
                by_cases hbe : b.terms.isEmpty
                · simp only [hbe, ↓reduceIte] at h; injection h with hsv; subst hsv; exact symLinLt_scale hltA
                · simp [hbe] at h
            | div =>
              by_cases hbd : b.terms.isEmpty && !(b.const == 0)
              · simp only [hbd, ↓reduceIte] at h; injection h with hsv; subst hsv; exact symLinLt_scale hltA
              · simp [hbd] at h
          | _ => simp at h
        | _ => simp at h
  | .cmp op l r, sv, h => by
    simp only [symEvalPure] at h
    cases hl : symEvalPure sym l with
    | none => simp [hl] at h
    | some lv =>
      cases hr : symEvalPure sym r with
      | none => simp [hl, hr] at h
      | some rv =>
        rw [hl, hr] at h
        cases hc : symEvalCmp op lv rv with
        | none => simp [hc] at h
        | some b =>
          simp only [hc] at h; injection h with hsv; subst hsv
          exact symEvalCmp_bounded (symEvalPure_bounded hb l lv hl) (symEvalPure_bounded hb r rv hr) hc
  | .not inner, sv, h => by
    simp only [symEvalPure] at h
    cases hi : symEvalPure sym inner with
    | none => simp [hi] at h
    | some iv =>
      rw [hi] at h
      cases iv with
      | bool b => injection h with hsv; subst hsv; exact symEvalPure_bounded hb inner (.bool b) hi
      | _ => simp at h
  | .and l r, sv, h => by
    simp only [symEvalPure] at h
    cases hl : symEvalPure sym l with
    | none => simp [hl] at h
    | some lv =>
      cases hr : symEvalPure sym r with
      | none => simp [hl, hr] at h
      | some rv =>
        rw [hl, hr] at h
        cases lv with
        | bool b1 =>
          cases rv with
          | bool b2 => injection h with hsv; subst hsv; exact ⟨symEvalPure_bounded hb l (.bool b1) hl, symEvalPure_bounded hb r (.bool b2) hr⟩
          | _ => simp at h
        | _ => simp at h
  | .or l r, sv, h => by
    simp only [symEvalPure] at h
    cases hl : symEvalPure sym l with
    | none => simp [hl] at h
    | some lv =>
      cases hr : symEvalPure sym r with
      | none => simp [hl, hr] at h
      | some rv =>
        rw [hl, hr] at h
        cases lv with
        | bool b1 =>
          cases rv with
          | bool b2 => injection h with hsv; subst hsv; exact ⟨symEvalPure_bounded hb l (.bool b1) hl, symEvalPure_bounded hb r (.bool b2) hr⟩
          | _ => simp at h
        | _ => simp at h
  | .workout _ _, _, h => by simp [symEvalPure] at h

structure ModSet where
  globals : List Name
  locals : List Name
  letLocals : List Name
  fields : List Name
  createsThing : Bool
  unknownCall : Bool
  deriving Repr

def ModSet.empty : ModSet := ⟨[], [], [], [], false, false⟩

def ModSet.union (a b : ModSet) : ModSet :=
  ⟨a.globals ++ b.globals, a.locals ++ b.locals, a.letLocals ++ b.letLocals,
   a.fields ++ b.fields, a.createsThing || b.createsThing, a.unknownCall || b.unknownCall⟩

def ModSet.allUnknown : ModSet := ⟨[], [], [], [], true, true⟩

def retModOf (retVarOpt : Option Name) (isLet inCall : Bool) : ModSet :=
  match retVarOpt with
  | none => ModSet.empty
  | some x => ⟨if inCall && isLet then [] else [x], if inCall then [x] else [], if inCall && isLet then [x] else [], [], false, false⟩

def modifiesStmt (env : Env) : Nat → Bool → Stmt → ModSet
  | 0, _, _ => ModSet.allUnknown
  | d + 1, inCall, st =>
    match st with
    | .skip => ModSet.empty
    | .assignVar x _ isLet =>
      ⟨if inCall && isLet then [] else [x], if inCall then [x] else [], if inCall && isLet then [x] else [], [], false, false⟩
    | .assignField _ f _ => ⟨[], [], [], [f], false, false⟩
    | .createThing _ _ => ⟨[], [], [], [], true, false⟩
    | .seq s1 s2 => (modifiesStmt env (d + 1) inCall s1).union (modifiesStmt env (d + 1) inCall s2)
    | .ifElse _ s1 s2 => (modifiesStmt env (d + 1) inCall s1).union (modifiesStmt env (d + 1) inCall s2)
    | .repeatN _ _ body => modifiesStmt env (d + 1) inCall body
    | .whileLoop _ _ _ body => modifiesStmt env (d + 1) inCall body
    | .callVerb name _ retVarOpt isLet =>
      let retMod := retModOf retVarOpt isLet inCall
      match env.findVerb name with
      | none => retMod
      | some vdef =>
        let cm := modifiesStmt env d true vdef.body
        retMod.union ⟨cm.globals, [], [], cm.fields, cm.createsThing, cm.unknownCall⟩
    | .returnVal _ => ModSet.empty
    | .tryCatch s1 s2 => (modifiesStmt env (d + 1) inCall s1).union (modifiesStmt env (d + 1) inCall s2)
    | .fail => ModSet.empty
    | .promise _ => ModSet.empty

def FramePreserved (m : ModSet) (s s' : State) : Prop :=
  m.unknownCall = false →
  s'.oldGlobals = s.oldGlobals ∧
  s'.oldHeap = s.oldHeap ∧
  s'.answer = s.answer ∧
  (∀ x, ¬ (x ∈ m.globals) → assocGet s'.globals x = assocGet s.globals x) ∧
  (∀ x, ¬ (x ∈ m.locals) → assocGet s'.locals x = assocGet s.locals x) ∧
  (∀ x, ¬ (x ∈ m.letLocals) → assocHas s.locals x = false → assocHas s'.locals x = false) ∧
  (m.createsThing = false → ∀ tid f, ¬ (f ∈ m.fields) → s'.getField tid f = s.getField tid f)

theorem framePreserved_refl (m : ModSet) (s : State) : FramePreserved m s s := by
  intro _
  refine ⟨rfl, rfl, rfl, fun _ _ => rfl, fun _ _ => rfl, fun _ _ h => h, fun _ _ _ _ => rfl⟩

theorem framePreserved_union_left {a b : ModSet} {s s' : State}
    (h : FramePreserved a s s') : FramePreserved (a.union b) s s' := by
  intro hu
  simp only [ModSet.union, Bool.or_eq_false_iff] at hu
  rcases h hu.1 with ⟨hog, hoh, ha, hg, hl, hll, hf⟩
  refine ⟨hog, hoh, ha, ?_, ?_, ?_, ?_⟩
  · intro x hx; exact hg x (fun hc => hx (List.mem_append.mpr (Or.inl hc)))
  · intro x hx; exact hl x (fun hc => hx (List.mem_append.mpr (Or.inl hc)))
  · intro x hx; exact hll x (fun hc => hx (List.mem_append.mpr (Or.inl hc)))
  · intro hcr tid f hnf
    simp only [ModSet.union, Bool.or_eq_false_iff] at hcr
    exact hf hcr.1 tid f (fun hc => hnf (List.mem_append.mpr (Or.inl hc)))

theorem framePreserved_union_right {a b : ModSet} {s s' : State}
    (h : FramePreserved b s s') : FramePreserved (a.union b) s s' := by
  intro hu
  simp only [ModSet.union, Bool.or_eq_false_iff] at hu
  rcases h hu.2 with ⟨hog, hoh, ha, hg, hl, hll, hf⟩
  refine ⟨hog, hoh, ha, ?_, ?_, ?_, ?_⟩
  · intro x hx; exact hg x (fun hc => hx (List.mem_append.mpr (Or.inr hc)))
  · intro x hx; exact hl x (fun hc => hx (List.mem_append.mpr (Or.inr hc)))
  · intro x hx; exact hll x (fun hc => hx (List.mem_append.mpr (Or.inr hc)))
  · intro hcr tid f hnf
    simp only [ModSet.union, Bool.or_eq_false_iff] at hcr
    exact hf hcr.2 tid f (fun hc => hnf (List.mem_append.mpr (Or.inr hc)))

theorem framePreserved_trans {m : ModSet} {s1 s2 s3 : State}
    (h1 : FramePreserved m s1 s2) (h2 : FramePreserved m s2 s3) : FramePreserved m s1 s3 := by
  intro hu
  rcases h1 hu with ⟨hog1, hoh1, ha1, hg1, hl1, hll1, hf1⟩
  rcases h2 hu with ⟨hog2, hoh2, ha2, hg2, hl2, hll2, hf2⟩
  refine ⟨hog2.trans hog1, hoh2.trans hoh1, ha2.trans ha1,
    fun x hx => (hg2 x hx).trans (hg1 x hx),
    fun x hx => (hl2 x hx).trans (hl1 x hx),
    fun x hx h => hll2 x hx (hll1 x hx h),
    fun hcr tid f hnf => (hf2 hcr tid f hnf).trans (hf1 hcr tid f hnf)⟩

theorem framePreserved_setVar (x : Name) (v : Val) (isLet inCall : Bool) (s : State) :
    FramePreserved
      ⟨if inCall && isLet then [] else [x], if inCall then [x] else [], if inCall && isLet then [x] else [], [], false, false⟩
      s (s.setVar x v isLet inCall) := by
  intro _
  cases inCall with
  | false =>
    have hs : s.setVar x v isLet false = { s with globals := assocSet s.globals x v } := by simp [State.setVar]
    rw [hs]
    refine ⟨rfl, rfl, rfl, ?_, fun _ _ => rfl, fun _ _ h => h, fun _ _ _ _ => rfl⟩
    intro y hy
    have hne : x ≠ y := fun h => hy (by rw [h]; exact List.Mem.head _)
    exact assocGet_set_ne _ _ hne
  | true =>
    cases isLet with
    | true =>
      have hs : s.setVar x v true true = { s with locals := assocSet s.locals x v } := by simp [State.setVar]
      rw [hs]
      refine ⟨rfl, rfl, rfl, fun _ _ => rfl, ?_, ?_, fun _ _ _ _ => rfl⟩
      · intro y hy
        have hne : x ≠ y := fun h => hy (by rw [h]; exact List.Mem.head _)
        exact assocGet_set_ne _ _ hne
      · intro y hy hhas
        have hne : x ≠ y := fun h => hy (by rw [h]; exact List.Mem.head _)
        rw [assocHas_false_iff] at hhas ⊢
        rw [assocGet_set_ne _ _ hne]; exact hhas
    | false =>
      by_cases hloc : assocHas s.locals x
      · have hs : s.setVar x v false true = { s with locals := assocSet s.locals x v } := by simp [State.setVar, hloc]
        rw [hs]
        refine ⟨rfl, rfl, rfl, fun _ _ => rfl, ?_, ?_, fun _ _ _ _ => rfl⟩
        · intro y hy
          have hne : x ≠ y := fun h => hy (by rw [h]; exact List.Mem.head _)
          exact assocGet_set_ne _ _ hne
        · intro y _ hhas
          by_cases hxy : x = y
          · subst hxy; rw [hloc] at hhas; cases hhas
          · rw [assocHas_false_iff] at hhas ⊢
            rw [assocGet_set_ne _ _ hxy]; exact hhas
      · have hs : s.setVar x v false true = { s with globals := assocSet s.globals x v } := by simp [State.setVar, hloc]
        rw [hs]
        refine ⟨rfl, rfl, rfl, ?_, fun _ _ => rfl, fun _ _ h => h, fun _ _ _ _ => rfl⟩
        intro y hy
        have hne : x ≠ y := fun h => hy (by rw [h]; exact List.Mem.head _)
        exact assocGet_set_ne _ _ hne

theorem evalStmt_frame_all (env : Env) (fuel : Nat) :
    (∀ d inCall n invOpt body s res,
      evalRepeat env fuel inCall n invOpt body s = some res →
      FramePreserved (modifiesStmt env d inCall body) s res.state) ∧
    (∀ d inCall cond inv measure body s res,
      evalWhile env fuel inCall cond inv measure body s = some res →
      FramePreserved (modifiesStmt env d inCall body) s res.state) ∧
    (∀ d inCall st s res,
      evalStmt env fuel inCall st s = some res →
      FramePreserved (modifiesStmt env d inCall st) s res.state) := by
  induction fuel with
  | zero =>
    refine ⟨?_, ?_, ?_⟩
    · intro _ _ _ _ _ _ _ h; simp [evalRepeat] at h
    · intro _ _ _ _ _ _ _ _ h; simp [evalWhile] at h
    · intro _ _ _ _ _ h; simp [evalStmt] at h
  | succ k ih =>
    obtain ⟨ihR, ihW, ihS⟩ := ih
    refine ⟨?_, ?_, ?_⟩
    · intro d inCall n invOpt body s res h
      cases n with
      | zero =>
        simp only [evalRepeat] at h; injection h with hr; subst hr
        exact framePreserved_refl _ _
      | succ m =>
        simp only [evalRepeat] at h
        cases h1 : evalStmt env k inCall body s with
        | none => simp [h1] at h
        | some res1 =>
          simp only [h1] at h
          have hf1 := ihS d inCall body s res1 h1
          cases hst : res1.status with
          | normal =>
            simp only [hst] at h
            cases h2 : evalRepeat env k inCall m invOpt body res1.state with
            | none => simp [h2] at h
            | some res2 =>
              simp only [h2] at h; injection h with hr; subst hr
              exact framePreserved_trans hf1 (ihR d inCall m invOpt body res1.state res2 h2)
          | _ =>
            simp only [hst] at h; injection h with hr; subst hr
            exact hf1
    · intro d inCall cond inv measure body s res h
      simp only [evalWhile] at h
      cases hc : evalExpr env k cond s with
      | outOfFuel => simp [hc] at h
      | preFailed _ => simp only [hc] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
      | runtimeFail _ => simp only [hc] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
      | ok cv _ =>
        simp only [hc] at h
        cases cv with
        | bool b =>
          cases b with
          | false => injection h with hr; subst hr; exact framePreserved_refl _ _
          | true =>
            cases h1 : evalStmt env k inCall body s with
            | none => simp [h1] at h
            | some res1 =>
              simp only [h1] at h
              have hf1 := ihS d inCall body s res1 h1
              cases hst : res1.status with
              | normal =>
                simp only [hst] at h
                cases h2 : evalWhile env k inCall cond inv measure body res1.state with
                | none => simp [h2] at h
                | some res2 =>
                  simp only [h2] at h; injection h with hr; subst hr
                  exact framePreserved_trans hf1 (ihW d inCall cond inv measure body res1.state res2 h2)
              | _ =>
                simp only [hst] at h; injection h with hr; subst hr
                exact hf1
        | _ => injection h with hr; subst hr; exact framePreserved_refl _ _
    · intro d inCall st s res h
      cases d with
      | zero =>
        intro hu; simp [modifiesStmt, ModSet.allUnknown] at hu
      | succ d' =>
        cases st with
        | skip =>
          simp only [evalStmt] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
        | assignVar x e isLet =>
          simp only [evalStmt] at h
          simp only [modifiesStmt]
          cases he : evalExpr env k e s with
          | outOfFuel => simp [he] at h
          | preFailed _ => simp only [he] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
          | runtimeFail _ => simp only [he] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
          | ok v _ =>
            simp only [he] at h; injection h with hr; subst hr
            exact framePreserved_setVar x v isLet inCall s
        | assignField target f e =>
          simp only [evalStmt] at h
          cases ht : evalExpr env k target s with
          | outOfFuel => simp [ht] at h
          | preFailed _ => simp only [ht] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
          | runtimeFail _ => simp only [ht] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
          | ok tv _ =>
            simp only [ht] at h
            cases tv with
            | thing tid =>
              cases he : evalExpr env k e s with
              | outOfFuel => simp [he] at h
              | preFailed _ => simp only [he] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
              | runtimeFail _ => simp only [he] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
              | ok v _ =>
                simp only [he] at h
                cases hs : s.setField tid f v with
                | none => simp only [hs] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
                | some s' =>
                  simp only [hs] at h; injection h with hr; subst hr
                  intro _
                  have hsEq : s'.globals = s.globals ∧ s'.locals = s.locals ∧ s'.oldGlobals = s.oldGlobals ∧
                      s'.oldHeap = s.oldHeap ∧ s'.answer = s.answer := by
                    unfold State.setField at hs
                    cases hg : assocGet s.heap tid with
                    | none => simp [hg] at hs
                    | some fs => simp only [hg] at hs; injection hs with heq; subst heq; exact ⟨rfl, rfl, rfl, rfl, rfl⟩
                  rcases hsEq with ⟨hg, hl, hog, hoh, ha⟩
                  refine ⟨hog, hoh, ha, fun _ _ => by rw [hg], fun _ _ => by rw [hl], fun _ _ hh => by rw [hl]; exact hh, ?_⟩
                  intro _ tid2 f2 hnf
                  have hne : f2 ≠ f := fun heq => hnf (by simp [modifiesStmt, heq])
                  exact state_setField_getField_other hs (Or.inl hne)
            | _ => injection h with hr; subst hr; exact framePreserved_refl _ _
        | createThing tid fs =>
          simp only [evalStmt] at h
          cases hf : evalFields env k fs s with
          | outOfFuel => simp [hf] at h
          | preFailed _ => simp only [hf] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
          | runtimeFail _ => simp only [hf] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
          | ok kvs _ =>
            simp only [hf] at h; injection h with hr; subst hr
            intro _
            refine ⟨rfl, rfl, rfl, fun _ _ => rfl, fun _ _ => rfl, fun _ _ hh => hh, ?_⟩
            intro hcr; simp [modifiesStmt] at hcr
        | seq s1 s2 =>
          simp only [evalStmt] at h
          simp only [modifiesStmt]
          cases h1 : evalStmt env k inCall s1 s with
          | none => simp [h1] at h
          | some res1 =>
            simp only [h1] at h
            have hf1 := framePreserved_union_left (b := modifiesStmt env (d' + 1) inCall s2) (ihS (d' + 1) inCall s1 s res1 h1)
            cases hst : res1.status with
            | normal =>
              simp only [hst] at h
              cases h2 : evalStmt env k inCall s2 res1.state with
              | none => simp [h2] at h
              | some res2 =>
                simp only [h2] at h; injection h with hr; subst hr
                have hf2 := framePreserved_union_right (a := modifiesStmt env (d' + 1) inCall s1) (ihS (d' + 1) inCall s2 res1.state res2 h2)
                exact framePreserved_trans hf1 hf2
            | _ =>
              simp only [hst] at h; injection h with hr; subst hr
              exact hf1
        | ifElse cond yesB noB =>
          simp only [evalStmt] at h
          simp only [modifiesStmt]
          cases hc : evalExpr env k cond s with
          | outOfFuel => simp [hc] at h
          | preFailed _ => simp only [hc] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
          | runtimeFail _ => simp only [hc] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
          | ok cv _ =>
            simp only [hc] at h
            cases cv with
            | bool b =>
              cases b with
              | true =>
                cases h1 : evalStmt env k inCall yesB s with
                | none => simp [h1] at h
                | some res1 =>
                  simp only [h1] at h; injection h with hr; subst hr
                  exact framePreserved_union_left (ihS (d' + 1) inCall yesB s res1 h1)
              | false =>
                cases h2 : evalStmt env k inCall noB s with
                | none => simp [h2] at h
                | some res2 =>
                  simp only [h2] at h; injection h with hr; subst hr
                  exact framePreserved_union_right (ihS (d' + 1) inCall noB s res2 h2)
            | _ => injection h with hr; subst hr; exact framePreserved_refl _ _
        | repeatN countExpr invOpt body =>
          simp only [evalStmt] at h
          simp only [modifiesStmt]
          cases hc : evalExpr env k countExpr s with
          | outOfFuel => simp [hc] at h
          | preFailed _ => simp only [hc] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
          | runtimeFail _ => simp only [hc] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
          | ok cv _ =>
            simp only [hc] at h
            cases cv with
            | num r =>
              by_cases hrn : r.den == 1 && decide (0 ≤ r.num)
              · simp only [hrn, ↓reduceIte] at h
                cases h1 : evalRepeat env k inCall r.num.toNat invOpt body s with
                | none => simp [h1] at h
                | some res1 =>
                  simp only [h1] at h; injection h with hr; subst hr
                  exact ihR (d' + 1) inCall r.num.toNat invOpt body s res1 h1
              · simp only [hrn, Bool.false_eq_true, ↓reduceIte] at h; injection h with hr; subst hr
                exact framePreserved_refl _ _
            | _ => injection h with hr; subst hr; exact framePreserved_refl _ _
        | whileLoop cond inv measure body =>
          simp only [evalStmt] at h
          simp only [modifiesStmt]
          cases h1 : evalWhile env k inCall cond inv measure body s with
          | none => simp [h1] at h
          | some res1 =>
            simp only [h1] at h; injection h with hr; subst hr
            exact ihW (d' + 1) inCall cond inv measure body s res1 h1
        | callVerb name args retVarOpt isLet =>
          simp only [evalStmt] at h
          cases hv : env.findVerb name with
          | none => simp only [hv] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
          | some vdef =>
            simp only [hv] at h
            cases ha : evalExprList env k args s with
            | outOfFuel => simp [ha] at h
            | preFailed _ => simp only [ha] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
            | runtimeFail _ => simp only [ha] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
            | ok argVals _ =>
              simp only [ha] at h
              cases hb : bindParams vdef.params argVals with
              | none => simp only [hb] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
              | some bound =>
                simp only [hb] at h
                let sCallee : State := { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
                cases hp : evalExpr env k vdef.pre sCallee with
                | outOfFuel => simp [sCallee, hp] at h
                | preFailed _ => simp only [sCallee, hp] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
                | runtimeFail _ => simp only [sCallee, hp] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
                | ok pv _ =>
                  simp only [sCallee, hp] at h
                  cases pv with
                  | bool pb =>
                    cases pb with
                    | false => injection h with hr; subst hr; exact framePreserved_refl _ _
                    | true =>
                      cases hbody : evalStmt env k true vdef.body sCallee with
                      | none => simp only [sCallee] at hbody; simp [hbody] at h
                      | some resB =>
                        have hbody' : evalStmt env k true vdef.body { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap } = some resB := hbody
                        simp only [hbody'] at h
                        have hfB := ihS d' true vdef.body sCallee resB hbody
                        have hRestored : FramePreserved
                            ⟨(modifiesStmt env d' true vdef.body).globals, [], [],
                             (modifiesStmt env d' true vdef.body).fields,
                             (modifiesStmt env d' true vdef.body).createsThing,
                             (modifiesStmt env d' true vdef.body).unknownCall⟩
                            s { resB.state with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap } := by
                          intro hu
                          rcases hfB hu with ⟨_, _, _, hg, _, _, hf⟩
                          refine ⟨rfl, rfl, rfl, hg, fun _ _ => rfl, fun _ _ hh => hh, hf⟩
                        have hRestoredU := framePreserved_union_right (a := retModOf retVarOpt isLet inCall) hRestored
                        unfold modifiesStmt
                        simp only [hv]
                        cases hst : resB.status with
                        | preFailed => simp only [hst] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
                        | runtimeFail => simp only [hst] at h; injection h with hr; subst hr; exact hRestoredU
                        | normal =>
                          simp only [hst] at h
                          cases hrv : vdef.returnsValue with
                          | true => simp only [hrv, ↓reduceIte] at h; injection h with hr; subst hr; exact hRestoredU
                          | false => simp only [hrv, Bool.false_eq_true, ↓reduceIte] at h; injection h with hr; subst hr; exact hRestoredU
                        | returned rv =>
                          simp only [hst] at h
                          cases hrv : (vdef.returnsValue && rv.isNone) with
                          | true =>
                            simp only [hrv, ↓reduceIte] at h
                            injection h with hr; subst hr; exact hRestoredU
                          | false =>
                            simp only [hrv, Bool.false_eq_true, ↓reduceIte] at h
                            injection h with hr; subst hr
                            cases retVarOpt with
                            | none => exact hRestoredU
                            | some x =>
                              cases rv with
                              | none => exact hRestoredU
                              | some val =>
                                exact framePreserved_trans hRestoredU (framePreserved_union_left (framePreserved_setVar x val isLet inCall _))
                  | _ => injection h with hr; subst hr; exact framePreserved_refl _ _
        | returnVal eOpt =>
          simp only [evalStmt] at h
          cases eOpt with
          | none => injection h with hr; subst hr; exact framePreserved_refl _ _
          | some e =>
            cases he : evalExpr env k e s with
            | outOfFuel => simp [he] at h
            | preFailed _ => simp only [he] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
            | runtimeFail _ => simp only [he] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
            | ok _ _ => simp only [he] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
        | tryCatch body handler =>
          simp only [evalStmt] at h
          simp only [modifiesStmt]
          cases h1 : evalStmt env k inCall body s with
          | none => simp [h1] at h
          | some res1 =>
            simp only [h1] at h
            cases hst : res1.status with
            | runtimeFail =>
              simp only [hst] at h
              cases h2 : evalStmt env k inCall handler s with
              | none => simp [h2] at h
              | some res2 =>
                simp only [h2] at h; injection h with hr; subst hr
                exact framePreserved_union_right (ihS (d' + 1) inCall handler s res2 h2)
            | _ =>
              simp only [hst] at h; injection h with hr; subst hr
              exact framePreserved_union_left (ihS (d' + 1) inCall body s res1 h1)
        | fail =>
          simp only [evalStmt] at h; injection h with hr; subst hr; exact framePreserved_refl _ _
        | promise _ =>
          simp only [evalStmt] at h; injection h with hr; subst hr; exact framePreserved_refl _ _

theorem evalStmt_frame {env : Env} {fuel d : Nat} {inCall : Bool} {st : Stmt} {s : State} {res : ExecResult}
    (h : evalStmt env fuel inCall st s = some res) :
    FramePreserved (modifiesStmt env d inCall st) s res.state :=
  (evalStmt_frame_all env fuel).2.2 d inCall st s res h

def freshSymVal : ValKind → SymId → Option (SymVal × SymId)
  | .num, n => some (.num (LinExpr.ofVar n), n + 1)
  | .bool, n => some (.bool (.var n), n + 1)
  | .thing, n => some (.thing n, n + 1)
  | .text, _ => none

def Valuation.assignFresh (ρ : Valuation) (n : SymId) : Val → Valuation
  | .num r => ρ.setNum n r
  | .bool b => ρ.setBool n b
  | .thing t => ρ.setThing n t
  | .text _ => ρ

theorem assignFresh_sound {ρ : Valuation} {n n' : SymId} {k : ValKind} {sv : SymVal} {v : Val}
    (hf : freshSymVal k n = some (sv, n')) (hk : valKind v = k) :
    n' = n + 1 ∧
    symValLt n' sv ∧
    Valuation.agreeLt n ρ (ρ.assignFresh n v) ∧
    sv.eval (ρ.assignFresh n v) = v := by
  cases v with
  | num r =>
    simp only [valKind] at hk; subst hk
    simp only [freshSymVal] at hf; injection hf with h1; injection h1 with hsv hn; subst hsv; subst hn
    refine ⟨rfl, ?_, agreeLt_setNum (Nat.le_refl _), ?_⟩
    · intro p hp; cases hp with | head => exact Nat.lt_succ_self _ | tail _ h => cases h
    · simp [SymVal.eval, LinExpr.eval, LinExpr.ofVar, evalTerms, Valuation.assignFresh, Valuation.setNum, Rat.one_mul, Rat.add_zero, Rat.zero_add]
  | bool b =>
    simp only [valKind] at hk; subst hk
    simp only [freshSymVal] at hf; injection hf with h1; injection h1 with hsv hn; subst hsv; subst hn
    refine ⟨rfl, Nat.lt_succ_self _, agreeLt_setBool (Nat.le_refl _), ?_⟩
    simp [SymVal.eval, SymBool.eval, Valuation.assignFresh, Valuation.setBool]
  | thing t =>
    simp only [valKind] at hk; subst hk
    simp only [freshSymVal] at hf; injection hf with h1; injection h1 with hsv hn; subst hsv; subst hn
    refine ⟨rfl, Nat.lt_succ_self _, agreeLt_setThing (Nat.le_refl _), ?_⟩
    simp [SymVal.eval, Valuation.assignFresh, Valuation.setThing]
  | text s =>
    simp only [valKind] at hk; subst hk
    simp [freshSymVal] at hf

def SymState.bumpNextId (sym : SymState) (n : SymId) : SymState :=
  { sym with nextId := max sym.nextId n }

theorem bumpNextId_bounded {sym : SymState} {n : SymId} (hb : sym.bounded) :
    (sym.bumpNextId n).bounded ∧ sym.nextId ≤ (sym.bumpNextId n).nextId := by
  have hle : sym.nextId ≤ max sym.nextId n := Nat.le_max_left _ _
  refine ⟨⟨fun f hf => symLinLt_mono hle (hb.1 f hf),
    fun p hp => Nat.lt_of_lt_of_le (hb.2.1 p hp) hle,
    fun p hp => ⟨Nat.lt_of_lt_of_le (hb.2.2.1 p hp).1 hle, Nat.lt_of_lt_of_le (hb.2.2.1 p hp).2 hle⟩,
    fun p hp => ⟨Nat.lt_of_lt_of_le (hb.2.2.2.1 p hp).1 hle, Nat.lt_of_lt_of_le (hb.2.2.2.1 p hp).2 hle⟩,
    fun p hp => Nat.lt_of_lt_of_le (hb.2.2.2.2.1 p hp) hle,
    fun p hp => symValLt_mono hle (hb.2.2.2.2.2.1 p hp),
    fun p hp w hw => symValLt_mono hle (hb.2.2.2.2.2.2.1 p hp w hw),
    fun p hp => ⟨Nat.lt_of_lt_of_le (hb.2.2.2.2.2.2.2.1 p hp).1 hle, symValLt_mono hle (hb.2.2.2.2.2.2.2.1 p hp).2⟩,
    fun p hp => symValLt_mono hle (hb.2.2.2.2.2.2.2.2.1 p hp),
    fun p hp => ⟨Nat.lt_of_lt_of_le (hb.2.2.2.2.2.2.2.2.2.1 p hp).1 hle, symValLt_mono hle (hb.2.2.2.2.2.2.2.2.2.1 p hp).2⟩,
    fun sv hans => symValLt_mono hle (hb.2.2.2.2.2.2.2.2.2.2 sv hans)⟩, hle⟩

def SymState.ensureNamedThing (sym : SymState) (tid : ThingId) : SymId × SymState :=
  match sym.namedThings.find? (fun p => p.1 == tid) with
  | some (_, id) => (id, sym)
  | none =>
    let tNew := sym.nextId
    let newNeqs := sym.namedThings.filterMap fun (tid', t) =>
      if tid' != tid then some (t, tNew) else none
    (tNew, {
      sym with
      thingNeqs := newNeqs ++ sym.thingNeqs
      namedThings := (tid, tNew) :: sym.namedThings
      nextId := sym.nextId + 1
    })

theorem ensureNamedThing_sound {ρ : Valuation} {sym : SymState} {s : State} {tid : ThingId}
    (hb : sym.bounded) (hm : sym.matches ρ s) :
    let res := sym.ensureNamedThing tid
    ∃ ρ', Valuation.agreeLt sym.nextId ρ ρ' ∧
      res.2.bounded ∧ sym.nextId ≤ res.2.nextId ∧
      res.1 < res.2.nextId ∧
      res.2.matches ρ' s ∧ ρ'.thing res.1 = tid := by
  unfold SymState.ensureNamedThing
  cases hf : sym.namedThings.find? (fun p => p.1 == tid) with
  | some p =>
    refine ⟨ρ, agreeLt_refl _ _, hb, Nat.le_refl _, hb.2.2.2.2.1 p (List.mem_of_find?_eq_some hf), hm, ?_⟩
    have hpred0 := List.find?_some hf
    have hpred : p.1 = tid := beq_iff_eq.mp hpred0
    have ht := hm.2.2.2.2.1 p (List.mem_of_find?_eq_some hf)
    rw [hpred] at ht; exact ht
  | none =>
    let ρ' := ρ.setThing sym.nextId tid
    have hag : Valuation.agreeLt sym.nextId ρ ρ' := agreeLt_setThing (Nat.le_refl _)
    have hm1 : sym.matches ρ' s := matches_of_agreeLt hb hm hag
    have hρNew : ρ'.thing sym.nextId = tid := by simp [ρ', Valuation.setThing]
    have hle : sym.nextId ≤ sym.nextId + 1 := Nat.le_succ _
    refine ⟨ρ', hag, ?_, hle, Nat.lt_succ_self _, ?_, hρNew⟩
    · refine ⟨fun f hf => symLinLt_mono hle (hb.1 f hf),
        fun p hp => Nat.lt_of_lt_of_le (hb.2.1 p hp) hle,
        fun p hp => ⟨Nat.lt_of_lt_of_le (hb.2.2.1 p hp).1 hle, Nat.lt_of_lt_of_le (hb.2.2.1 p hp).2 hle⟩,
        ?_, ?_,
        fun p hp => symValLt_mono hle (hb.2.2.2.2.2.1 p hp),
        fun p hp w hw => symValLt_mono hle (hb.2.2.2.2.2.2.1 p hp w hw),
        fun p hp => ⟨Nat.lt_of_lt_of_le (hb.2.2.2.2.2.2.2.1 p hp).1 hle, symValLt_mono hle (hb.2.2.2.2.2.2.2.1 p hp).2⟩,
        fun p hp => symValLt_mono hle (hb.2.2.2.2.2.2.2.2.1 p hp),
        fun p hp => ⟨Nat.lt_of_lt_of_le (hb.2.2.2.2.2.2.2.2.2.1 p hp).1 hle, symValLt_mono hle (hb.2.2.2.2.2.2.2.2.2.1 p hp).2⟩,
        fun sv hans => symValLt_mono hle (hb.2.2.2.2.2.2.2.2.2.2 sv hans)⟩
      · intro p hp
        cases List.mem_append.mp hp with
        | inl h1 =>
          rcases List.mem_filterMap.mp h1 with ⟨⟨tid', t⟩, hIn, hOpt⟩
          by_cases hne : tid' != tid
          · simp only [hne, ↓reduceIte] at hOpt; injection hOpt with hpEq; subst hpEq
            exact ⟨Nat.lt_of_lt_of_le (hb.2.2.2.2.1 (tid', t) hIn) hle, Nat.lt_succ_self _⟩
          · simp [hne] at hOpt
        | inr h2 =>
          exact ⟨Nat.lt_of_lt_of_le (hb.2.2.2.1 p h2).1 hle, Nat.lt_of_lt_of_le (hb.2.2.2.1 p h2).2 hle⟩
      · intro p hp
        cases hp with
        | head => exact Nat.lt_succ_self _
        | tail _ hIn => exact Nat.lt_of_lt_of_le (hb.2.2.2.2.1 p hIn) hle
    · refine ⟨hm1.1, hm1.2.1, hm1.2.2.1, ?_, ?_, hm1.2.2.2.2.2⟩
      · intro p hp
        cases List.mem_append.mp hp with
        | inl h1 =>
          rcases List.mem_filterMap.mp h1 with ⟨⟨tid', t⟩, hIn, hOpt⟩
          by_cases hne : tid' != tid
          · simp only [hne, ↓reduceIte] at hOpt; injection hOpt with hpEq; subst hpEq
            have ht := hm1.2.2.2.2.1 (tid', t) hIn
            rw [ht, hρNew]; exact bne_iff_ne.mp hne
          · simp [hne] at hOpt
        | inr h2 => exact hm1.2.2.2.1 p h2
      · intro p hp
        cases hp with
        | head => exact hρNew
        | tail _ hIn => exact hm1.2.2.2.2.1 p hIn

def optFlatMap {α β : Type} (f : α → Option (List β)) : List α → Option (List β)
  | [] => some []
  | a :: rest =>
    match f a, optFlatMap f rest with
    | some ys, some zs => some (ys ++ zs)
    | _, _ => none

theorem optFlatMap_mem {α β : Type} {f : α → Option (List β)} {xs : List α} {ys : List β}
    (h : optFlatMap f xs = some ys) {a : α} (ha : a ∈ xs) :
    ∃ zs, f a = some zs ∧ ∀ b ∈ zs, b ∈ ys := by
  induction xs generalizing ys with
  | nil => cases ha
  | cons x rest ih =>
    simp only [optFlatMap] at h
    cases hx : f x with
    | none => simp [hx] at h
    | some zs1 =>
      cases hr : optFlatMap f rest with
      | none => simp [hx, hr] at h
      | some zs2 =>
        simp only [hx, hr] at h; injection h with hy; subst hy
        cases ha with
        | head => exact ⟨zs1, hx, fun b hb => List.mem_append.mpr (Or.inl hb)⟩
        | tail _ hIn =>
          rcases ih hr hIn with ⟨zs, hfa, hsub⟩
          exact ⟨zs, hfa, fun b hb => List.mem_append.mpr (Or.inr (hsub b hb))⟩

theorem optFlatMap_inv {α β : Type} {f : α → Option (List β)} {xs : List α} {ys : List β}
    (h : optFlatMap f xs = some ys) {b : β} (hb : b ∈ ys) :
    ∃ a ∈ xs, ∃ zs, f a = some zs ∧ b ∈ zs := by
  induction xs generalizing ys with
  | nil => simp [optFlatMap] at h; subst h; cases hb
  | cons x rest ih =>
    simp only [optFlatMap] at h
    cases hx : f x with
    | none => simp [hx] at h
    | some zs1 =>
      cases hr : optFlatMap f rest with
      | none => simp [hx, hr] at h
      | some zs2 =>
        simp only [hx, hr] at h; injection h with hy; subst hy
        cases List.mem_append.mp hb with
        | inl h1 => exact ⟨x, List.Mem.head _, zs1, hx, h1⟩
        | inr h2 =>
          rcases ih hr h2 with ⟨a, ha, zs, hfa, hbz⟩
          exact ⟨a, List.Mem.tail _ ha, zs, hfa, hbz⟩

def symEvalPureList (pool : CertPool) (mustSucceed : Bool) (sym : SymState) (e : Expr) :
    Option (List (SymVal × SymState)) :=
  match symEvalPure sym e with
  | some sv => some [(sv, sym)]
  | none =>
    match e with
    | .const (.thing tid) =>
      let (tId, sym1) := sym.ensureNamedThing tid
      some [(.thing tId, sym1)]
    | .const _ => none
    | .var _ => none
    | .oldVar _ => none
    | .answer => none
    | .field target f =>
      match symEvalPureList pool mustSucceed sym target with
      | none => none
      | some ts =>
        optFlatMap (fun (tv, sym1) =>
          match tv with
          | .thing tid =>
            match sym1.getField tid f with
            | some v => some [(v, sym1)]
            | none => none
          | _ => if mustSucceed then none else some []) ts
    | .oldField target f =>
      match symEvalPureList pool mustSucceed sym target with
      | none => none
      | some ts =>
        optFlatMap (fun (tv, sym1) =>
          match tv with
          | .thing tid =>
            match sym1.getOldField tid f with
            | some v => some [(v, sym1)]
            | none => none
          | _ => if mustSucceed then none else some []) ts
    | .neg inner =>
      match symEvalPureList pool mustSucceed sym inner with
      | none => none
      | some is =>
        optFlatMap (fun (iv, sym1) =>
          match iv with
          | .num a => some [(.num a.neg, sym1)]
          | _ => if mustSucceed then none else some []) is
    | .abs inner =>
      match symEvalPureList pool mustSucceed sym inner with
      | none => none
      | some is =>
        optFlatMap (fun (iv, sym1) =>
          match iv with
          | .num a =>
            let pos := (symAssumeBool pool true (.lin ⟨a, false⟩) sym1).map (fun s' => (.num a, s'))
            let neg := (symAssumeBool pool true (.lin ⟨a.neg, true⟩) sym1).map (fun s' => (.num a.neg, s'))
            some (pos ++ neg)
          | _ => if mustSucceed then none else some []) is
    | .bin op l r =>
      match symEvalPureList pool mustSucceed sym l with
      | none => none
      | some ls =>
        optFlatMap (fun (lv, sym1) =>
          match symEvalPureList pool mustSucceed sym1 r with
          | none => none
          | some rs =>
            optFlatMap (fun (rv, sym2) =>
              match lv, rv with
              | .num a, .num b =>
                match op with
                | .add => some [(.num (a.add b), sym2)]
                | .sub => some [(.num (a.sub b), sym2)]
                | .mul =>
                  if a.terms.isEmpty then some [(.num (b.scale a.const), sym2)]
                  else if b.terms.isEmpty then some [(.num (a.scale b.const), sym2)]
                  else
                    let id := sym2.nextId
                    some [(.num (LinExpr.ofVar id), { sym2 with nextId := id + 1 })]
                | .div =>
                  if b.terms.isEmpty then
                    if b.const == 0 then
                      if mustSucceed then none else some []
                    else
                      some [(.num (a.scale ((1 : Rat) / b.const)), sym2)]
                  else if mustSucceed then
                    if symEntails pool sym2 (.lin ⟨b, true⟩) || symEntails pool sym2 (.lin ⟨b.neg, true⟩) then
                      let id := sym2.nextId
                      some [(.num (LinExpr.ofVar id), { sym2 with nextId := id + 1 })]
                    else none
                  else
                    let id := sym2.nextId
                    some [(.num (LinExpr.ofVar id), { sym2 with nextId := id + 1 })]
              | _, _ => if mustSucceed then none else some []) rs) ls
    | .cmp op l r =>
      match symEvalPureList pool mustSucceed sym l with
      | none => none
      | some ls =>
        optFlatMap (fun (lv, sym1) =>
          match symEvalPureList pool mustSucceed sym1 r with
          | none => none
          | some rs =>
            optFlatMap (fun (rv, sym2) =>
              match symEvalCmp op lv rv with
              | some b => some [(.bool b, sym2)]
              | none => if mustSucceed then none else some []) rs) ls
    | .not inner =>
      match symEvalPureList pool mustSucceed sym inner with
      | none => none
      | some is =>
        optFlatMap (fun (iv, sym1) =>
          match iv with
          | .bool b => some [(.bool (.not b), sym1)]
          | _ => if mustSucceed then none else some []) is
    | .and l r =>
      match symEvalPureList pool mustSucceed sym l with
      | none => none
      | some ls =>
        optFlatMap (fun (lv, sym1) =>
          match lv with
          | .bool b1 =>
            let falseOut := (symAssumeBool pool false b1 sym1).map (fun sF => (.bool (.lit false), sF))
            match optFlatMap (fun sT =>
              match symEvalPureList pool mustSucceed sT r with
              | none => none
              | some rs =>
                optFlatMap (fun (rv, sym2) =>
                  match rv with
                  | .bool b2 => some [(.bool b2, sym2)]
                  | _ => if mustSucceed then none else some []) rs) (symAssumeBool pool true b1 sym1) with
            | none => none
            | some trueOut => some (falseOut ++ trueOut)
          | _ => if mustSucceed then none else some []) ls
    | .or l r =>
      match symEvalPureList pool mustSucceed sym l with
      | none => none
      | some ls =>
        optFlatMap (fun (lv, sym1) =>
          match lv with
          | .bool b1 =>
            let trueOut := (symAssumeBool pool true b1 sym1).map (fun sT => (.bool (.lit true), sT))
            match optFlatMap (fun sF =>
              match symEvalPureList pool mustSucceed sF r with
              | none => none
              | some rs =>
                optFlatMap (fun (rv, sym2) =>
                  match rv with
                  | .bool b2 => some [(.bool b2, sym2)]
                  | _ => if mustSucceed then none else some []) rs) (symAssumeBool pool false b1 sym1) with
            | none => none
            | some falseOut => some (trueOut ++ falseOut)
          | _ => if mustSucceed then none else some []) ls
    | .workout _ _ => none

theorem symEvalPureList_sound (env : Env) (pool : CertPool) (mustSucceed : Bool) :
    ∀ e sym ρ s outs, sym.bounded → sym.matches ρ s →
      symEvalPureList pool mustSucceed sym e = some outs →
      (∀ fuel, exprDepth e ≤ fuel →
        (∃ v, evalExpr env fuel e s = .ok v [] ∧
          ∃ sv sym', (sv, sym') ∈ outs ∧ ∃ ρ',
            Valuation.agreeLt sym.nextId ρ ρ' ∧
            sym'.bounded ∧ sym.nextId ≤ sym'.nextId ∧
            symValLt sym'.nextId sv ∧
            sym'.matches ρ' s ∧ sv.eval ρ' = v) ∨
        (mustSucceed = false ∧ evalExpr env fuel e s = .runtimeFail [])) := by
  intro e
  exact symEvalPureList_sound_aux env pool mustSucceed e
where
  symEvalPureList_sound_aux (env : Env) (pool : CertPool) (mustSucceed : Bool) :
    ∀ e sym ρ s outs, sym.bounded → sym.matches ρ s →
      symEvalPureList pool mustSucceed sym e = some outs →
      (∀ fuel, exprDepth e ≤ fuel →
        (∃ v, evalExpr env fuel e s = .ok v [] ∧
          ∃ sv sym', (sv, sym') ∈ outs ∧ ∃ ρ',
            Valuation.agreeLt sym.nextId ρ ρ' ∧
            sym'.bounded ∧ sym.nextId ≤ sym'.nextId ∧
            symValLt sym'.nextId sv ∧
            sym'.matches ρ' s ∧ sv.eval ρ' = v) ∨
        (mustSucceed = false ∧ evalExpr env fuel e s = .runtimeFail []))
  | e, sym, ρ, s, outs, hb, hm, h => by
    unfold symEvalPureList at h
    cases hp : symEvalPure sym e with
    | some sv =>
      simp only [hp] at h; injection h with ho; subst ho
      intro fuel hle
      left
      refine ⟨sv.eval ρ, symEvalPure_sound env hm e sv hp fuel hle, sv, sym, List.Mem.head _, ρ,
        agreeLt_refl _ _, hb, Nat.le_refl _, symEvalPure_bounded hb e sv hp, hm, rfl⟩
    | none =>
      simp only [hp] at h
      cases e with
      | const v =>
        cases v with
        | thing tid =>
          simp only at h; injection h with ho; subst ho
          intro fuel hle
          cases fuel with
          | zero => simp [exprDepth] at hle
          | succ k =>
            rcases ensureNamedThing_sound (tid := tid) hb hm with ⟨ρ', hag, hb1, hle1, htid1, hm1, hρt⟩
            left
            refine ⟨.thing tid, rfl, .thing (sym.ensureNamedThing tid).1, (sym.ensureNamedThing tid).2, List.Mem.head _,
              ρ', hag, hb1, hle1, htid1, hm1, by simp [SymVal.eval, hρt]⟩
        | num _ => simp at h
        | bool _ => simp at h
        | text _ => simp at h
      | var _ => simp at h
      | oldVar _ => simp at h
      | answer => simp at h
      | workout _ _ => simp at h
      | field target f =>
        cases ht : symEvalPureList pool mustSucceed sym target with
        | none => simp [ht] at h
        | some ts =>
          simp only [ht] at h
          intro fuel hle
          cases fuel with
          | zero => simp [exprDepth] at hle
          | succ k =>
            simp only [exprDepth] at hle
            cases symEvalPureList_sound_aux env pool mustSucceed target sym ρ s ts hb hm ht k (by omega) with
            | inr hrf =>
              right; exact ⟨hrf.1, by simp [evalExpr, hrf.2]⟩
            | inl hok =>
              rcases hok with ⟨tv, hevT, stv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem h hmem1 with ⟨zs, hfz, hsub⟩
              cases stv with
              | thing tid =>
                simp only at hfz
                cases hgf : sym1.getField tid f with
                | none => simp [hgf] at hfz
                | some fv =>
                  simp only [hgf] at hfz; injection hfz with hzs; subst hzs
                  have hsf := symGetField_sound hm1 hgf
                  have htv : tv = .thing (ρ1.thing tid) := hval1.symm
                  left
                  refine ⟨fv.eval ρ1, by simp [evalExpr, hevT, htv, hsf], fv, sym1, hsub _ (List.Mem.head _),
                    ρ1, hag1, hb1, hle1, symGetField_bounded hb1 hgf, hm1, rfl⟩
              | num e =>
                cases mustSucceed with
                | true => simp at hfz
                | false =>
                  right; refine ⟨rfl, ?_⟩
                  have htv : tv = .num (e.eval ρ1.num) := hval1.symm
                  simp [evalExpr, hevT, htv]
              | bool b =>
                cases mustSucceed with
                | true => simp at hfz
                | false =>
                  right; refine ⟨rfl, ?_⟩
                  have htv : tv = .bool (b.eval ρ1) := hval1.symm
                  simp [evalExpr, hevT, htv]
              | text tx =>
                cases mustSucceed with
                | true => simp at hfz
                | false =>
                  right; refine ⟨rfl, ?_⟩
                  have htv : tv = .text tx := hval1.symm
                  simp [evalExpr, hevT, htv]
      | oldField target f =>
        cases ht : symEvalPureList pool mustSucceed sym target with
        | none => simp [ht] at h
        | some ts =>
          simp only [ht] at h
          intro fuel hle
          cases fuel with
          | zero => simp [exprDepth] at hle
          | succ k =>
            simp only [exprDepth] at hle
            cases symEvalPureList_sound_aux env pool mustSucceed target sym ρ s ts hb hm ht k (by omega) with
            | inr hrf =>
              right; exact ⟨hrf.1, by simp [evalExpr, hrf.2]⟩
            | inl hok =>
              rcases hok with ⟨tv, hevT, stv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem h hmem1 with ⟨zs, hfz, hsub⟩
              cases stv with
              | thing tid =>
                simp only at hfz
                cases hgf : sym1.getOldField tid f with
                | none => simp [hgf] at hfz
                | some fv =>
                  simp only [hgf] at hfz; injection hfz with hzs; subst hzs
                  have hsf := symGetOldField_sound hm1 hgf
                  have htv : tv = .thing (ρ1.thing tid) := hval1.symm
                  left
                  refine ⟨fv.eval ρ1, by simp [evalExpr, hevT, htv, hsf], fv, sym1, hsub _ (List.Mem.head _),
                    ρ1, hag1, hb1, hle1, symGetOldField_bounded hb1 hgf, hm1, rfl⟩
              | num e =>
                cases mustSucceed with
                | true => simp at hfz
                | false =>
                  right; refine ⟨rfl, ?_⟩
                  have htv : tv = .num (e.eval ρ1.num) := hval1.symm
                  simp [evalExpr, hevT, htv]
              | bool b =>
                cases mustSucceed with
                | true => simp at hfz
                | false =>
                  right; refine ⟨rfl, ?_⟩
                  have htv : tv = .bool (b.eval ρ1) := hval1.symm
                  simp [evalExpr, hevT, htv]
              | text tx =>
                cases mustSucceed with
                | true => simp at hfz
                | false =>
                  right; refine ⟨rfl, ?_⟩
                  have htv : tv = .text tx := hval1.symm
                  simp [evalExpr, hevT, htv]
      | neg inner =>
        cases hi : symEvalPureList pool mustSucceed sym inner with
        | none => simp [hi] at h
        | some is =>
          simp only [hi] at h
          intro fuel hle
          cases fuel with
          | zero => simp [exprDepth] at hle
          | succ k =>
            simp only [exprDepth] at hle
            cases symEvalPureList_sound_aux env pool mustSucceed inner sym ρ s is hb hm hi k (by omega) with
            | inr hrf => right; exact ⟨hrf.1, by simp [evalExpr, hrf.2]⟩
            | inl hok =>
              rcases hok with ⟨iv, hevI, siv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem h hmem1 with ⟨zs, hfz, hsub⟩
              cases siv with
              | num a =>
                simp only at hfz; injection hfz with hzs; subst hzs
                have hiv : iv = .num (a.eval ρ1.num) := hval1.symm
                left
                refine ⟨.num (-(a.eval ρ1.num)), by simp [evalExpr, hevI, hiv], .num a.neg, sym1,
                  hsub _ (List.Mem.head _), ρ1, hag1, hb1, hle1, symLinLt_neg hlt1, hm1,
                  by simp [SymVal.eval, linExpr_eval_neg]⟩
              | bool b =>
                cases mustSucceed with
                | true => simp at hfz
                | false =>
                  right; refine ⟨rfl, ?_⟩
                  have hiv : iv = .bool (b.eval ρ1) := hval1.symm
                  simp [evalExpr, hevI, hiv]
              | text tx =>
                cases mustSucceed with
                | true => simp at hfz
                | false =>
                  right; refine ⟨rfl, ?_⟩
                  have hiv : iv = .text tx := hval1.symm
                  simp [evalExpr, hevI, hiv]
              | thing tid =>
                cases mustSucceed with
                | true => simp at hfz
                | false =>
                  right; refine ⟨rfl, ?_⟩
                  have hiv : iv = .thing (ρ1.thing tid) := hval1.symm
                  simp [evalExpr, hevI, hiv]
      | abs inner =>
        cases hi : symEvalPureList pool mustSucceed sym inner with
        | none => simp [hi] at h
        | some is =>
          simp only [hi] at h
          intro fuel hle
          cases fuel with
          | zero => simp [exprDepth] at hle
          | succ k =>
            simp only [exprDepth] at hle
            cases symEvalPureList_sound_aux env pool mustSucceed inner sym ρ s is hb hm hi k (by omega) with
            | inr hrf => right; exact ⟨hrf.1, by simp [evalExpr, hrf.2]⟩
            | inl hok =>
              rcases hok with ⟨iv, hevI, siv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem h hmem1 with ⟨zs, hfz, hsub⟩
              cases siv with
              | num a =>
                simp only at hfz; injection hfz with hzs; subst hzs
                have hiv : iv = .num (a.eval ρ1.num) := hval1.symm
                by_cases hneg : a.eval ρ1.num < 0
                · have hpos : (0 : Rat) < (-a.eval ρ1.num) := by
                    have := Rat.add_lt_add_right (c := -a.eval ρ1.num).mpr hneg
                    simpa [Rat.add_neg_cancel, Rat.zero_add] using this
                  have hbEv : (SymBool.lin ⟨a.neg, true⟩).eval ρ1 = true := by
                    simp [SymBool.eval, linExpr_eval_neg, hpos]
                  rcases symAssumeBool_sound pool ρ1 s (.lin ⟨a.neg, true⟩) true sym1 hm1 hbEv with ⟨sym2, hmem2, hm2⟩
                  have hb2 := symAssumeBool_bounded pool (.lin ⟨a.neg, true⟩) true sym1 sym2 hb1 (symLinLt_neg hlt1) hmem2
                  left
                  refine ⟨.num (-a.eval ρ1.num), by simp [evalExpr, hevI, hiv, hneg], .num a.neg, sym2,
                    hsub _ (List.mem_append.mpr (Or.inr (List.mem_map.mpr ⟨sym2, hmem2, rfl⟩))),
                    ρ1, hag1, hb2.1, by rw [hb2.2]; exact hle1, by rw [hb2.2]; exact symLinLt_neg hlt1, hm2,
                    by simp [SymVal.eval, linExpr_eval_neg]⟩
                · have hnn : (0 : Rat) ≤ a.eval ρ1.num := Rat.not_lt.mp hneg
                  have hbEv : (SymBool.lin ⟨a, false⟩).eval ρ1 = true := by
                    simp [SymBool.eval, hnn]
                  rcases symAssumeBool_sound pool ρ1 s (.lin ⟨a, false⟩) true sym1 hm1 hbEv with ⟨sym2, hmem2, hm2⟩
                  have hb2 := symAssumeBool_bounded pool (.lin ⟨a, false⟩) true sym1 sym2 hb1 hlt1 hmem2
                  left
                  refine ⟨.num (a.eval ρ1.num), by simp [evalExpr, hevI, hiv, hneg], .num a, sym2,
                    hsub _ (List.mem_append.mpr (Or.inl (List.mem_map.mpr ⟨sym2, hmem2, rfl⟩))),
                    ρ1, hag1, hb2.1, by rw [hb2.2]; exact hle1, by rw [hb2.2]; exact hlt1, hm2, rfl⟩
              | bool b =>
                cases mustSucceed with
                | true => simp at hfz
                | false =>
                  right; refine ⟨rfl, ?_⟩
                  have hiv : iv = .bool (b.eval ρ1) := hval1.symm
                  simp [evalExpr, hevI, hiv]
              | text tx =>
                cases mustSucceed with
                | true => simp at hfz
                | false =>
                  right; refine ⟨rfl, ?_⟩
                  have hiv : iv = .text tx := hval1.symm
                  simp [evalExpr, hevI, hiv]
              | thing tid =>
                cases mustSucceed with
                | true => simp at hfz
                | false =>
                  right; refine ⟨rfl, ?_⟩
                  have hiv : iv = .thing (ρ1.thing tid) := hval1.symm
                  simp [evalExpr, hevI, hiv]
      | bin op l r =>
        cases hl : symEvalPureList pool mustSucceed sym l with
        | none => simp [hl] at h
        | some ls =>
          simp only [hl] at h
          intro fuel hle
          cases fuel with
          | zero => simp [exprDepth] at hle
          | succ k =>
            simp only [exprDepth] at hle
            cases symEvalPureList_sound_aux env pool mustSucceed l sym ρ s ls hb hm hl k (by omega) with
            | inr hrf => right; exact ⟨hrf.1, by simp [evalExpr, hrf.2]⟩
            | inl hokL =>
              rcases hokL with ⟨lv, hevL, slv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem h hmem1 with ⟨zs1, hfz1, hsub1⟩
              cases hr : symEvalPureList pool mustSucceed sym1 r with
              | none => simp [hr] at hfz1
              | some rs =>
                simp only [hr] at hfz1
                cases symEvalPureList_sound_aux env pool mustSucceed r sym1 ρ1 s rs hb1 hm1 hr k (by omega) with
                | inr hrf => right; exact ⟨hrf.1, by simp [evalExpr, hevL, hrf.2]⟩
                | inl hokR =>
                  rcases hokR with ⟨rv, hevR, srv, sym2, hmem2, ρ2, hag2, hb2, hle2, hlt2, hm2, hval2⟩
                  rcases optFlatMap_mem hfz1 hmem2 with ⟨zs2, hfz2, hsub2⟩
                  have hag12 : Valuation.agreeLt sym.nextId ρ ρ2 := agreeLt_trans hag1 (agreeLt_mono hle1 hag2)
                  have hle12 : sym.nextId ≤ sym2.nextId := Nat.le_trans hle1 hle2
                  have hlt1' : symValLt sym2.nextId slv := symValLt_mono hle2 hlt1
                  have hval1' : slv.eval ρ2 = lv := (symVal_eval_agreeLt hag2 hlt1).symm.trans hval1
                  cases slv with
                  | num a =>
                    cases srv with
                    | num b =>
                      have hlv : lv = .num (a.eval ρ2.num) := hval1'.symm
                      have hrv : rv = .num (b.eval ρ2.num) := hval2.symm
                      cases op with
                      | add =>
                        simp only at hfz2; injection hfz2 with hzs2; subst hzs2
                        left
                        refine ⟨.num (a.eval ρ2.num + b.eval ρ2.num), by simp [evalExpr, hevL, hevR, hlv, hrv, evalBinOp],
                          .num (a.add b), sym2, hsub1 _ (hsub2 _ (List.Mem.head _)), ρ2, hag12, hb2, hle12,
                          symLinLt_add hlt1' hlt2, hm2, by simp [SymVal.eval, linExpr_eval_add]⟩
                      | sub =>
                        simp only at hfz2; injection hfz2 with hzs2; subst hzs2
                        left
                        refine ⟨.num (a.eval ρ2.num - b.eval ρ2.num), by simp [evalExpr, hevL, hevR, hlv, hrv, evalBinOp],
                          .num (a.sub b), sym2, hsub1 _ (hsub2 _ (List.Mem.head _)), ρ2, hag12, hb2, hle12,
                          symLinLt_sub hlt1' hlt2, hm2, by simp [SymVal.eval, linExpr_eval_sub]⟩
                      | mul =>
                        simp only at hfz2
                        by_cases haE : a.terms.isEmpty
                        · simp only [haE, ↓reduceIte] at hfz2; injection hfz2 with hzs2; subst hzs2
                          have haT : a.terms = [] := List.isEmpty_iff.mp haE
                          have haVal : a.eval ρ2.num = a.const := by simp [LinExpr.eval, haT, evalTerms, Rat.add_zero]
                          left
                          refine ⟨.num (a.const * b.eval ρ2.num), by simp [evalExpr, hevL, hevR, hlv, hrv, evalBinOp, haVal],
                            .num (b.scale a.const), sym2, hsub1 _ (hsub2 _ (List.Mem.head _)), ρ2, hag12, hb2, hle12,
                            symLinLt_scale hlt2, hm2, by simp [SymVal.eval, linExpr_eval_scale]⟩
                        · simp only [haE, Bool.false_eq_true, ↓reduceIte] at hfz2
                          by_cases hbE : b.terms.isEmpty
                          · simp only [hbE, ↓reduceIte] at hfz2; injection hfz2 with hzs2; subst hzs2
                            have hbT : b.terms = [] := List.isEmpty_iff.mp hbE
                            have hbVal : b.eval ρ2.num = b.const := by simp [LinExpr.eval, hbT, evalTerms, Rat.add_zero]
                            left
                            refine ⟨.num (a.eval ρ2.num * b.const), by simp [evalExpr, hevL, hevR, hlv, hrv, evalBinOp, hbVal],
                              .num (a.scale b.const), sym2, hsub1 _ (hsub2 _ (List.Mem.head _)), ρ2, hag12, hb2, hle12,
                              symLinLt_scale hlt1', hm2, by simp [SymVal.eval, linExpr_eval_scale, Rat.mul_comm]⟩
                          · simp only [hbE, Bool.false_eq_true, ↓reduceIte] at hfz2; injection hfz2 with hzs2; subst hzs2
                            let prod := a.eval ρ2.num * b.eval ρ2.num
                            let ρ3 := ρ2.setNum sym2.nextId prod
                            have hag3 : Valuation.agreeLt sym2.nextId ρ2 ρ3 := agreeLt_setNum (Nat.le_refl _)
                            have hb3 := bumpNextId_bounded (n := sym2.nextId + 1) hb2
                            have hmax : max sym2.nextId (sym2.nextId + 1) = sym2.nextId + 1 := Nat.max_eq_right (Nat.le_succ _)
                            have hb3' : ({ sym2 with nextId := sym2.nextId + 1 } : SymState).bounded := by
                              have := hb3.1; unfold SymState.bumpNextId at this; rw [hmax] at this; exact this
                            have hm3 : ({ sym2 with nextId := sym2.nextId + 1 } : SymState).matches ρ3 s := by
                              have := matches_of_agreeLt hb2 hm2 hag3
                              exact this
                            left
                            refine ⟨.num prod, by simp [evalExpr, hevL, hevR, hlv, hrv, evalBinOp, prod],
                              .num (LinExpr.ofVar sym2.nextId), { sym2 with nextId := sym2.nextId + 1 },
                              hsub1 _ (hsub2 _ (List.Mem.head _)), ρ3, agreeLt_trans hag12 (agreeLt_mono hle12 hag3),
                              hb3', Nat.le_trans hle12 (Nat.le_succ _),
                              (fun p hp => by cases hp with | head => exact Nat.lt_succ_self _ | tail _ h => cases h),
                              hm3, by simp [SymVal.eval, LinExpr.eval, LinExpr.ofVar, evalTerms, ρ3, Valuation.setNum, Rat.one_mul, Rat.add_zero, Rat.zero_add]⟩
                      | div =>
                        simp only at hfz2
                        by_cases hbE : b.terms.isEmpty
                        · simp only [hbE, ↓reduceIte] at hfz2
                          have hbT : b.terms = [] := List.isEmpty_iff.mp hbE
                          have hbVal : b.eval ρ2.num = b.const := by simp [LinExpr.eval, hbT, evalTerms, Rat.add_zero]
                          by_cases hb0 : b.const == 0
                          · simp only [hb0, ↓reduceIte] at hfz2
                            cases mustSucceed with
                            | true => simp at hfz2
                            | false =>
                              right; refine ⟨rfl, ?_⟩
                              simp [evalExpr, hevL, hevR, hlv, hrv, evalBinOp, hbVal, hb0]
                          · simp only [hb0, Bool.false_eq_true, ↓reduceIte] at hfz2; injection hfz2 with hzs2; subst hzs2
                            left
                            refine ⟨.num (a.eval ρ2.num / b.const),
                              by simp [evalExpr, hevL, hevR, hlv, hrv, evalBinOp, hbVal, hb0],
                              .num (a.scale ((1 : Rat) / b.const)), sym2, hsub1 _ (hsub2 _ (List.Mem.head _)),
                              ρ2, hag12, hb2, hle12, symLinLt_scale hlt1', hm2,
                              by simp only [SymVal.eval, linExpr_eval_scale]; rw [← rat_div_eq_inv_mul]⟩
                        · simp only [hbE, Bool.false_eq_true, ↓reduceIte] at hfz2
                          by_cases hdiv0 : b.eval ρ2.num == 0
                          · cases mustSucceed with
                            | true =>
                              exfalso
                              have hbZero : b.eval ρ2.num = 0 := beq_iff_eq.mp hdiv0
                              by_cases hent : symEntails pool sym2 (.lin ⟨b, true⟩) || symEntails pool sym2 (.lin ⟨b.neg, true⟩)
                              · simp only [Bool.or_eq_true] at hent
                                cases hent with
                                | inl hgt =>
                                  have hpos := (symBool_lin_eval_true ρ2 ⟨b, true⟩).mp (symEntails_sound hm2 hgt)
                                  simp [LinFact.holds, hbZero] at hpos
                                | inr hlt =>
                                  have hpos := (symBool_lin_eval_true ρ2 ⟨b.neg, true⟩).mp (symEntails_sound hm2 hlt)
                                  simp [LinFact.holds, linExpr_eval_neg, hbZero] at hpos
                              · simp [hent] at hfz2
                            | false =>
                              right; refine ⟨rfl, ?_⟩
                              simp [evalExpr, hevL, hevR, hlv, hrv, evalBinOp, hdiv0]
                          · have hzsEq : zs2 = [(.num (LinExpr.ofVar sym2.nextId), { sym2 with nextId := sym2.nextId + 1 })] := by
                              cases mustSucceed with
                              | false => simp only [Bool.false_eq_true, ↓reduceIte] at hfz2; injection hfz2 with hx; exact hx.symm
                              | true =>
                                simp only [↓reduceIte] at hfz2
                                by_cases hent : symEntails pool sym2 (.lin ⟨b, true⟩) || symEntails pool sym2 (.lin ⟨b.neg, true⟩)
                                · simp only [hent, ↓reduceIte] at hfz2; injection hfz2 with hx; exact hx.symm
                                · simp [hent] at hfz2
                            subst hzsEq
                            let quot := a.eval ρ2.num / b.eval ρ2.num
                            let ρ3 := ρ2.setNum sym2.nextId quot
                            have hag3 : Valuation.agreeLt sym2.nextId ρ2 ρ3 := agreeLt_setNum (Nat.le_refl _)
                            have hb3 := bumpNextId_bounded (n := sym2.nextId + 1) hb2
                            have hmax : max sym2.nextId (sym2.nextId + 1) = sym2.nextId + 1 := Nat.max_eq_right (Nat.le_succ _)
                            have hb3' : ({ sym2 with nextId := sym2.nextId + 1 } : SymState).bounded := by
                              have := hb3.1; unfold SymState.bumpNextId at this; rw [hmax] at this; exact this
                            have hm3 : ({ sym2 with nextId := sym2.nextId + 1 } : SymState).matches ρ3 s := by
                              have := matches_of_agreeLt hb2 hm2 hag3
                              exact this
                            left
                            refine ⟨.num quot, by simp [evalExpr, hevL, hevR, hlv, hrv, evalBinOp, hdiv0, quot],
                              .num (LinExpr.ofVar sym2.nextId), { sym2 with nextId := sym2.nextId + 1 },
                              hsub1 _ (hsub2 _ (List.Mem.head _)), ρ3, agreeLt_trans hag12 (agreeLt_mono hle12 hag3),
                              hb3', Nat.le_trans hle12 (Nat.le_succ _),
                              (fun p hp => by cases hp with | head => exact Nat.lt_succ_self _ | tail _ h => cases h),
                              hm3, by simp [SymVal.eval, LinExpr.eval, LinExpr.ofVar, evalTerms, ρ3, Valuation.setNum, Rat.one_mul, Rat.add_zero, Rat.zero_add]⟩
                    | bool b =>
                      cases mustSucceed with
                      | true => simp at hfz2
                      | false =>
                        right; refine ⟨rfl, ?_⟩
                        have hlv : lv = .num (a.eval ρ2.num) := hval1'.symm
                        have hrv : rv = .bool (b.eval ρ2) := hval2.symm
                        simp [evalExpr, hevL, hevR, hlv, hrv, evalBinOp]
                    | text tx =>
                      cases mustSucceed with
                      | true => simp at hfz2
                      | false =>
                        right; refine ⟨rfl, ?_⟩
                        have hlv : lv = .num (a.eval ρ2.num) := hval1'.symm
                        have hrv : rv = .text tx := hval2.symm
                        simp [evalExpr, hevL, hevR, hlv, hrv, evalBinOp]
                    | thing tid =>
                      cases mustSucceed with
                      | true => simp at hfz2
                      | false =>
                        right; refine ⟨rfl, ?_⟩
                        have hlv : lv = .num (a.eval ρ2.num) := hval1'.symm
                        have hrv : rv = .thing (ρ2.thing tid) := hval2.symm
                        simp [evalExpr, hevL, hevR, hlv, hrv, evalBinOp]
                  | bool b =>
                    cases mustSucceed with
                    | true => simp at hfz2
                    | false =>
                      right; refine ⟨rfl, ?_⟩
                      have hlv : lv = .bool (b.eval ρ2) := hval1'.symm
                      simp [evalExpr, hevL, hevR, hlv, evalBinOp]
                  | text tx =>
                    cases mustSucceed with
                    | true => simp at hfz2
                    | false =>
                      right; refine ⟨rfl, ?_⟩
                      have hlv : lv = .text tx := hval1'.symm
                      simp [evalExpr, hevL, hevR, hlv, evalBinOp]
                  | thing tid =>
                    cases mustSucceed with
                    | true => simp at hfz2
                    | false =>
                      right; refine ⟨rfl, ?_⟩
                      have hlv : lv = .thing (ρ2.thing tid) := hval1'.symm
                      simp [evalExpr, hevL, hevR, hlv, evalBinOp]
      | cmp op l r =>
        cases hl : symEvalPureList pool mustSucceed sym l with
        | none => simp [hl] at h
        | some ls =>
          simp only [hl] at h
          intro fuel hle
          cases fuel with
          | zero => simp [exprDepth] at hle
          | succ k =>
            simp only [exprDepth] at hle
            cases symEvalPureList_sound_aux env pool mustSucceed l sym ρ s ls hb hm hl k (by omega) with
            | inr hrf => right; exact ⟨hrf.1, by simp [evalExpr, hrf.2]⟩
            | inl hokL =>
              rcases hokL with ⟨lv, hevL, slv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem h hmem1 with ⟨zs1, hfz1, hsub1⟩
              cases hr : symEvalPureList pool mustSucceed sym1 r with
              | none => simp [hr] at hfz1
              | some rs =>
                simp only [hr] at hfz1
                cases symEvalPureList_sound_aux env pool mustSucceed r sym1 ρ1 s rs hb1 hm1 hr k (by omega) with
                | inr hrf => right; exact ⟨hrf.1, by simp [evalExpr, hevL, hrf.2]⟩
                | inl hokR =>
                  rcases hokR with ⟨rv, hevR, srv, sym2, hmem2, ρ2, hag2, hb2, hle2, hlt2, hm2, hval2⟩
                  rcases optFlatMap_mem hfz1 hmem2 with ⟨zs2, hfz2, hsub2⟩
                  have hag12 : Valuation.agreeLt sym.nextId ρ ρ2 := agreeLt_trans hag1 (agreeLt_mono hle1 hag2)
                  have hle12 : sym.nextId ≤ sym2.nextId := Nat.le_trans hle1 hle2
                  have hlt1' : symValLt sym2.nextId slv := symValLt_mono hle2 hlt1
                  have hval1' : slv.eval ρ2 = lv := (symVal_eval_agreeLt hag2 hlt1).symm.trans hval1
                  cases hcmp : symEvalCmp op slv srv with
                  | some b =>
                    simp only [hcmp] at hfz2; injection hfz2 with hzs2; subst hzs2
                    have hevC := symEvalCmp_sound ρ2 op slv srv b hcmp
                    rw [hval1', hval2] at hevC
                    left
                    refine ⟨.bool (b.eval ρ2), by simp [evalExpr, hevL, hevR, hevC], .bool b, sym2,
                      hsub1 _ (hsub2 _ (List.Mem.head _)), ρ2, hag12, hb2, hle12,
                      symEvalCmp_bounded hlt1' hlt2 hcmp, hm2, rfl⟩
                  | none =>
                    simp only [hcmp] at hfz2
                    cases mustSucceed with
                    | true => simp at hfz2
                    | false =>
                      right; refine ⟨rfl, ?_⟩
                      have hnone : evalCmpOp op lv rv = none := by
                        rw [← hval1', ← hval2]
                        cases op <;> cases slv <;> cases srv <;> simp [symEvalCmp] at hcmp <;> simp [evalCmpOp, SymVal.eval]
                      simp [evalExpr, hevL, hevR, hnone]
      | not inner =>
        cases hi : symEvalPureList pool mustSucceed sym inner with
        | none => simp [hi] at h
        | some is =>
          simp only [hi] at h
          intro fuel hle
          cases fuel with
          | zero => simp [exprDepth] at hle
          | succ k =>
            simp only [exprDepth] at hle
            cases symEvalPureList_sound_aux env pool mustSucceed inner sym ρ s is hb hm hi k (by omega) with
            | inr hrf => right; exact ⟨hrf.1, by simp [evalExpr, hrf.2]⟩
            | inl hok =>
              rcases hok with ⟨iv, hevI, siv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem h hmem1 with ⟨zs, hfz, hsub⟩
              cases siv with
              | bool b =>
                simp only at hfz; injection hfz with hzs; subst hzs
                have hiv : iv = .bool (b.eval ρ1) := hval1.symm
                left
                refine ⟨.bool (!b.eval ρ1), by simp [evalExpr, hevI, hiv], .bool (.not b), sym1,
                  hsub _ (List.Mem.head _), ρ1, hag1, hb1, hle1, hlt1, hm1, rfl⟩
              | num a =>
                cases mustSucceed with
                | true => simp at hfz
                | false => right; exact ⟨rfl, by have hiv : iv = .num (a.eval ρ1.num) := hval1.symm; simp [evalExpr, hevI, hiv]⟩
              | text tx =>
                cases mustSucceed with
                | true => simp at hfz
                | false => right; exact ⟨rfl, by have hiv : iv = .text tx := hval1.symm; simp [evalExpr, hevI, hiv]⟩
              | thing tid =>
                cases mustSucceed with
                | true => simp at hfz
                | false => right; exact ⟨rfl, by have hiv : iv = .thing (ρ1.thing tid) := hval1.symm; simp [evalExpr, hevI, hiv]⟩
      | and l r =>
        cases hl : symEvalPureList pool mustSucceed sym l with
        | none => simp [hl] at h
        | some ls =>
          simp only [hl] at h
          intro fuel hle
          cases fuel with
          | zero => simp [exprDepth] at hle
          | succ k =>
            simp only [exprDepth] at hle
            cases symEvalPureList_sound_aux env pool mustSucceed l sym ρ s ls hb hm hl k (by omega) with
            | inr hrf => right; exact ⟨hrf.1, by simp [evalExpr, hrf.2]⟩
            | inl hokL =>
              rcases hokL with ⟨lv, hevL, slv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem h hmem1 with ⟨zs1, hfz1, hsub1⟩
              cases slv with
              | bool b1 =>
                simp only at hfz1
                cases htOut : optFlatMap (fun sT =>
                  match symEvalPureList pool mustSucceed sT r with
                  | none => none
                  | some rs =>
                    optFlatMap (fun (rv, sym2) =>
                      match rv with
                      | SymVal.bool b2 => some [(SymVal.bool b2, sym2)]
                      | _ => if mustSucceed then none else some []) rs) (symAssumeBool pool true b1 sym1) with
                | none => simp [htOut] at hfz1
                | some trueOut =>
                  simp only [htOut] at hfz1; injection hfz1 with hzs1; subst hzs1
                  cases hb1v : b1.eval ρ1 with
                  | false =>
                    have hlv : lv = .bool false := by rw [← hval1]; simp [SymVal.eval, hb1v]
                    rcases symAssumeBool_sound pool ρ1 s b1 false sym1 hm1 hb1v with ⟨sF, hsFMem, hsFm⟩
                    have hsFb := symAssumeBool_bounded pool b1 false sym1 sF hb1 hlt1 hsFMem
                    left
                    refine ⟨.bool false, by simp [evalExpr, hevL, hlv], .bool (.lit false), sF,
                      hsub1 _ (List.mem_append.mpr (Or.inl (List.mem_map.mpr ⟨sF, hsFMem, rfl⟩))),
                      ρ1, hag1, hsFb.1, by rw [hsFb.2]; exact hle1, trivial, hsFm, rfl⟩
                  | true =>
                    have hlv : lv = .bool true := by rw [← hval1]; simp [SymVal.eval, hb1v]
                    rcases symAssumeBool_sound pool ρ1 s b1 true sym1 hm1 hb1v with ⟨sT, hsTMem, hsTm⟩
                    have hsTb := symAssumeBool_bounded pool b1 true sym1 sT hb1 hlt1 hsTMem
                    rcases optFlatMap_mem htOut hsTMem with ⟨zsT, hfzT, hsubT⟩
                    cases hr : symEvalPureList pool mustSucceed sT r with
                    | none => simp [hr] at hfzT
                    | some rs =>
                      simp only [hr] at hfzT
                      cases symEvalPureList_sound_aux env pool mustSucceed r sT ρ1 s rs hsTb.1 hsTm hr k (by omega) with
                      | inr hrf => right; exact ⟨hrf.1, by simp [evalExpr, hevL, hlv, hrf.2]⟩
                      | inl hokR =>
                        rcases hokR with ⟨rv, hevR, srv, sym2, hmem2, ρ2, hag2, hb2, hle2, hlt2, hm2, hval2⟩
                        rcases optFlatMap_mem hfzT hmem2 with ⟨zs2, hfz2, hsub2⟩
                        have hleS : sym.nextId ≤ sT.nextId := by rw [hsTb.2]; exact hle1
                        have hag12 : Valuation.agreeLt sym.nextId ρ ρ2 := agreeLt_trans hag1 (agreeLt_mono hleS hag2)
                        have hle12 : sym.nextId ≤ sym2.nextId := Nat.le_trans hleS hle2
                        cases srv with
                        | bool b2 =>
                          simp only at hfz2; injection hfz2 with hzs2; subst hzs2
                          have hrv : rv = .bool (b2.eval ρ2) := hval2.symm
                          left
                          refine ⟨.bool (b2.eval ρ2), by simp [evalExpr, hevL, hlv, hevR, hrv], .bool b2, sym2,
                            hsub1 _ (List.mem_append.mpr (Or.inr (hsubT _ (hsub2 _ (List.Mem.head _))))),
                            ρ2, hag12, hb2, hle12, hlt2, hm2, rfl⟩
                        | num a =>
                          cases mustSucceed with
                          | true => simp at hfz2
                          | false => right; exact ⟨rfl, by have hrv : rv = .num (a.eval ρ2.num) := hval2.symm; simp [evalExpr, hevL, hlv, hevR, hrv]⟩
                        | text tx =>
                          cases mustSucceed with
                          | true => simp at hfz2
                          | false => right; exact ⟨rfl, by have hrv : rv = .text tx := hval2.symm; simp [evalExpr, hevL, hlv, hevR, hrv]⟩
                        | thing tid =>
                          cases mustSucceed with
                          | true => simp at hfz2
                          | false => right; exact ⟨rfl, by have hrv : rv = .thing (ρ2.thing tid) := hval2.symm; simp [evalExpr, hevL, hlv, hevR, hrv]⟩
              | num a =>
                cases mustSucceed with
                | true => simp at hfz1
                | false => right; exact ⟨rfl, by have hlv : lv = .num (a.eval ρ1.num) := hval1.symm; simp [evalExpr, hevL, hlv]⟩
              | text tx =>
                cases mustSucceed with
                | true => simp at hfz1
                | false => right; exact ⟨rfl, by have hlv : lv = .text tx := hval1.symm; simp [evalExpr, hevL, hlv]⟩
              | thing tid =>
                cases mustSucceed with
                | true => simp at hfz1
                | false => right; exact ⟨rfl, by have hlv : lv = .thing (ρ1.thing tid) := hval1.symm; simp [evalExpr, hevL, hlv]⟩
      | or l r =>
        cases hl : symEvalPureList pool mustSucceed sym l with
        | none => simp [hl] at h
        | some ls =>
          simp only [hl] at h
          intro fuel hle
          cases fuel with
          | zero => simp [exprDepth] at hle
          | succ k =>
            simp only [exprDepth] at hle
            cases symEvalPureList_sound_aux env pool mustSucceed l sym ρ s ls hb hm hl k (by omega) with
            | inr hrf => right; exact ⟨hrf.1, by simp [evalExpr, hrf.2]⟩
            | inl hokL =>
              rcases hokL with ⟨lv, hevL, slv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem h hmem1 with ⟨zs1, hfz1, hsub1⟩
              cases slv with
              | bool b1 =>
                simp only at hfz1
                cases hfOut : optFlatMap (fun sF =>
                  match symEvalPureList pool mustSucceed sF r with
                  | none => none
                  | some rs =>
                    optFlatMap (fun (rv, sym2) =>
                      match rv with
                      | SymVal.bool b2 => some [(SymVal.bool b2, sym2)]
                      | _ => if mustSucceed then none else some []) rs) (symAssumeBool pool false b1 sym1) with
                | none => simp [hfOut] at hfz1
                | some falseOut =>
                  simp only [hfOut] at hfz1; injection hfz1 with hzs1; subst hzs1
                  cases hb1v : b1.eval ρ1 with
                  | true =>
                    have hlv : lv = .bool true := by rw [← hval1]; simp [SymVal.eval, hb1v]
                    rcases symAssumeBool_sound pool ρ1 s b1 true sym1 hm1 hb1v with ⟨sT, hsTMem, hsTm⟩
                    have hsTb := symAssumeBool_bounded pool b1 true sym1 sT hb1 hlt1 hsTMem
                    left
                    refine ⟨.bool true, by simp [evalExpr, hevL, hlv], .bool (.lit true), sT,
                      hsub1 _ (List.mem_append.mpr (Or.inl (List.mem_map.mpr ⟨sT, hsTMem, rfl⟩))),
                      ρ1, hag1, hsTb.1, by rw [hsTb.2]; exact hle1, trivial, hsTm, rfl⟩
                  | false =>
                    have hlv : lv = .bool false := by rw [← hval1]; simp [SymVal.eval, hb1v]
                    rcases symAssumeBool_sound pool ρ1 s b1 false sym1 hm1 hb1v with ⟨sF, hsFMem, hsFm⟩
                    have hsFb := symAssumeBool_bounded pool b1 false sym1 sF hb1 hlt1 hsFMem
                    rcases optFlatMap_mem hfOut hsFMem with ⟨zsF, hfzF, hsubF⟩
                    cases hr : symEvalPureList pool mustSucceed sF r with
                    | none => simp [hr] at hfzF
                    | some rs =>
                      simp only [hr] at hfzF
                      cases symEvalPureList_sound_aux env pool mustSucceed r sF ρ1 s rs hsFb.1 hsFm hr k (by omega) with
                      | inr hrf => right; exact ⟨hrf.1, by simp [evalExpr, hevL, hlv, hrf.2]⟩
                      | inl hokR =>
                        rcases hokR with ⟨rv, hevR, srv, sym2, hmem2, ρ2, hag2, hb2, hle2, hlt2, hm2, hval2⟩
                        rcases optFlatMap_mem hfzF hmem2 with ⟨zs2, hfz2, hsub2⟩
                        have hleS : sym.nextId ≤ sF.nextId := by rw [hsFb.2]; exact hle1
                        have hag12 : Valuation.agreeLt sym.nextId ρ ρ2 := agreeLt_trans hag1 (agreeLt_mono hleS hag2)
                        have hle12 : sym.nextId ≤ sym2.nextId := Nat.le_trans hleS hle2
                        cases srv with
                        | bool b2 =>
                          simp only at hfz2; injection hfz2 with hzs2; subst hzs2
                          have hrv : rv = .bool (b2.eval ρ2) := hval2.symm
                          left
                          refine ⟨.bool (b2.eval ρ2), by simp [evalExpr, hevL, hlv, hevR, hrv], .bool b2, sym2,
                            hsub1 _ (List.mem_append.mpr (Or.inr (hsubF _ (hsub2 _ (List.Mem.head _))))),
                            ρ2, hag12, hb2, hle12, hlt2, hm2, rfl⟩
                        | num a =>
                          cases mustSucceed with
                          | true => simp at hfz2
                          | false => right; exact ⟨rfl, by have hrv : rv = .num (a.eval ρ2.num) := hval2.symm; simp [evalExpr, hevL, hlv, hevR, hrv]⟩
                        | text tx =>
                          cases mustSucceed with
                          | true => simp at hfz2
                          | false => right; exact ⟨rfl, by have hrv : rv = .text tx := hval2.symm; simp [evalExpr, hevL, hlv, hevR, hrv]⟩
                        | thing tid =>
                          cases mustSucceed with
                          | true => simp at hfz2
                          | false => right; exact ⟨rfl, by have hrv : rv = .thing (ρ2.thing tid) := hval2.symm; simp [evalExpr, hevL, hlv, hevR, hrv]⟩
              | num a =>
                cases mustSucceed with
                | true => simp at hfz1
                | false => right; exact ⟨rfl, by have hlv : lv = .num (a.eval ρ1.num) := hval1.symm; simp [evalExpr, hevL, hlv]⟩
              | text tx =>
                cases mustSucceed with
                | true => simp at hfz1
                | false => right; exact ⟨rfl, by have hlv : lv = .text tx := hval1.symm; simp [evalExpr, hevL, hlv]⟩
              | thing tid =>
                cases mustSucceed with
                | true => simp at hfz1
                | false => right; exact ⟨rfl, by have hlv : lv = .thing (ρ1.thing tid) := hval1.symm; simp [evalExpr, hevL, hlv]⟩

def symCheckCond (pool : CertPool) (sym : SymState) (cond : Expr) : Bool :=
  match symEvalPureList pool true sym cond with
  | none => false
  | some outs =>
    outs.all (fun (sv, sym') =>
      match sv with
      | .bool b => symEntails pool sym' b
      | _ => false)

def ObligationHolds (env : Env) (o : Obligation) : Prop :=
  (∃ f, evalExpr env f o.condition o.stateAt = .ok (.bool true) []) ∧
  (∀ f, evalExpr env f o.condition o.stateAt ≠ .outOfFuel →
    evalExpr env f o.condition o.stateAt = .ok (.bool true) [])

theorem symCheckCond_sound {pool : CertPool} {ρ : Valuation} {sym : SymState} {s : State} {cond : Expr}
    (hb : sym.bounded) (hm : sym.matches ρ s) (hchk : symCheckCond pool sym cond = true) :
    ∀ env, ObligationHolds env ⟨cond, s⟩ := by
  intro env
  unfold symCheckCond at hchk
  cases he : symEvalPureList pool true sym cond with
  | none => simp [he] at hchk
  | some outs =>
    simp only [he, List.all_eq_true] at hchk
    have hAtDepth : evalExpr env (exprDepth cond) cond s = .ok (.bool true) [] := by
      cases symEvalPureList_sound env pool true cond sym ρ s outs hb hm he (exprDepth cond) (Nat.le_refl _) with
      | inr hrf => cases hrf.1
      | inl hok =>
        rcases hok with ⟨v, hev, sv, sym', hmem, ρ', _, _, _, _, hm', hval⟩
        have hall := hchk (sv, sym') hmem
        cases sv with
        | bool b =>
          have hbt := symEntails_sound hm' hall
          have hv : v = .bool true := by rw [← hval]; simp [SymVal.eval, hbt]
          rw [hv] at hev; exact hev
        | _ => simp at hall
    refine ⟨⟨exprDepth cond, hAtDepth⟩, ?_⟩
    intro f hne
    have h1 := evalExpr_mono (Nat.le_max_left f (exprDepth cond)) hne
    have h2 := evalExpr_mono (Nat.le_max_right f (exprDepth cond)) (by rw [hAtDepth]; intro hc; cases hc)
    rw [hAtDepth] at h2
    exact h1.symm.trans h2

def symAssumeExpr (pool : CertPool) (pos : Bool) (sym : SymState) (cond : Expr) : Option (List SymState) :=
  match symEvalPureList pool false sym cond with
  | none => none
  | some outs =>
    some (outs.flatMap (fun (sv, sym1) =>
      match sv with
      | .bool b => symAssumeBool pool pos b sym1
      | _ => []))

theorem symAssumeExpr_sound {env : Env} {pool : CertPool} {pos : Bool} {ρ : Valuation}
    {sym : SymState} {s : State} {cond : Expr} {outs : List SymState}
    (hb : sym.bounded) (hm : sym.matches ρ s)
    (hass : symAssumeExpr pool pos sym cond = some outs)
    {f : Nat} {obls : List Obligation}
    (hev : evalExpr env f cond s = .ok (.bool pos) obls) :
    ∃ sym' ∈ outs, ∃ ρ',
      Valuation.agreeLt sym.nextId ρ ρ' ∧
      sym'.bounded ∧ sym.nextId ≤ sym'.nextId ∧
      sym'.matches ρ' s := by
  unfold symAssumeExpr at hass
  cases he : symEvalPureList pool false sym cond with
  | none => simp [he] at hass
  | some pairs =>
    simp only [he] at hass; injection hass with ho; subst ho
    have hDepth := symEvalPureList_sound env pool false cond sym ρ s pairs hb hm he (exprDepth cond) (Nat.le_refl _)
    have hSame : evalExpr env (exprDepth cond) cond s = .ok (.bool pos) obls := by
      have h1 := evalExpr_mono (Nat.le_max_left f (exprDepth cond)) (by rw [hev]; intro hc; cases hc)
      have hne2 : evalExpr env (exprDepth cond) cond s ≠ .outOfFuel := by
        cases hDepth with
        | inl hok => rcases hok with ⟨_, hokE, _⟩; rw [hokE]; intro hc; cases hc
        | inr hrf => rw [hrf.2]; intro hc; cases hc
      have h2 := evalExpr_mono (Nat.le_max_right f (exprDepth cond)) hne2
      rw [hev] at h1
      exact h2.symm.trans h1
    cases hDepth with
    | inr hrf => rw [hrf.2] at hSame; cases hSame
    | inl hok =>
      rcases hok with ⟨v, hev2, sv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
      rw [hev2] at hSame; injection hSame with hvEq _
      subst hvEq
      cases sv with
      | bool b =>
        have hbp : b.eval ρ1 = pos := by injection hval1
        rcases symAssumeBool_sound pool ρ1 s b pos sym1 hm1 hbp with ⟨sym2, hmem2, hm2⟩
        have hb2 := symAssumeBool_bounded pool b pos sym1 sym2 hb1 hlt1 hmem2
        refine ⟨sym2, List.mem_flatMap.mpr ⟨(.bool b, sym1), hmem1, hmem2⟩,
          ρ1, hag1, hb2.1, by rw [hb2.2]; exact hle1, hm2⟩
      | num _ => cases hval1
      | text _ => cases hval1
      | thing _ => cases hval1

structure VerbSpec where
  name : Name
  params : List (Name × ValKind)
  thingFields : List (Name × Name × ValKind)
  globals : List (Name × ValKind)
  returnKind : Option ValKind
  deriving Repr

structure WorkoutSpec where
  name : Name
  params : List (Name × ValKind)
  thingFields : List (Name × Name × ValKind)
  globals : List (Name × ValKind)
  returnKind : ValKind
  deriving Repr

structure EnvSpec where
  verbs : List VerbSpec
  workouts : List WorkoutSpec
  deriving Repr

def EnvSpec.empty : EnvSpec := ⟨[], []⟩

def EnvSpec.findVerb (es : EnvSpec) (name : Name) : Option VerbSpec :=
  es.verbs.find? (fun v => v.name == name)

def EnvSpec.findWorkout (es : EnvSpec) (name : Name) : Option WorkoutSpec :=
  es.workouts.find? (fun w => w.name == name)

structure InitSpec where
  globals : List (Name × ValKind)
  things : List (ThingId × List (Name × ValKind))
  deriving Repr

def InitSpec.empty : InitSpec := ⟨[], []⟩

structure LoopReqs where
  globals : List (Name × ValKind)
  locals : List (Name × ValKind)
  fields : List (SymId × Name × ValKind)
  deriving Repr

structure PostObl where
  post : Expr
  returnsValue : Bool
  reqGlobals : List (Name × ValKind)
  reqFields : List (SymId × Name × ValKind)
  returnKind : Option ValKind
  deriving Repr

def symMeetsLoopReqs (reqs : LoopReqs) (sym : SymState) : Bool :=
  reqs.globals.all (fun (x, k) => match assocGet sym.globals x with | some sv => sv.kind == k | none => false) &&
  reqs.locals.all (fun (x, k) => match assocGet sym.locals x with | some (some sv) => sv.kind == k | _ => false) &&
  reqs.fields.all (fun (t, f, k) => match sym.getField t f with | some sv => sv.kind == k | none => false)

def symMeetsPostReqs (po : PostObl) (sym : SymState) : Bool :=
  po.reqGlobals.all (fun (x, k) => match assocGet sym.globals x with | some sv => sv.kind == k | none => false) &&
  po.reqFields.all (fun (t, f, k) => match sym.getField t f with | some sv => sv.kind == k | none => false)

def havocGlobals (mGlobals : List Name) :
    List (Name × SymVal) → SymId → List (Name × SymVal) × List (Name × ValKind) × SymId
  | [], nid => ([], [], nid)
  | (x, sv) :: rest, nid =>
    let (rGs, rReqs, nid1) := havocGlobals mGlobals rest nid
    if mGlobals.contains x then
      match freshSymVal sv.kind nid1 with
      | some (sv', nid2) => ((x, sv') :: rGs, (x, sv.kind) :: rReqs, nid2)
      | none => (rGs, rReqs, nid1)
    else
      ((x, sv) :: rGs, rReqs, nid1)

def havocLocals (mLocals : List Name) :
    List (Name × Option SymVal) → SymId → List (Name × Option SymVal) × List (Name × ValKind) × SymId
  | [], nid => ([], [], nid)
  | (x, opt) :: rest, nid =>
    let (rLs, rReqs, nid1) := havocLocals mLocals rest nid
    if mLocals.contains x then
      match opt with
      | some sv =>
        match freshSymVal sv.kind nid1 with
        | some (sv', nid2) => ((x, some sv') :: rLs, (x, sv.kind) :: rReqs, nid2)
        | none => ((x, none) :: rLs, rReqs, nid1)
      | none => ((x, none) :: rLs, rReqs, nid1)
    else
      ((x, opt) :: rLs, rReqs, nid1)

def havocHeap (createsThing : Bool) (mFields : List Name) :
    List ((SymId × Name) × SymVal) → SymId → List ((SymId × Name) × SymVal) × List (SymId × Name × ValKind) × SymId
  | [], nid => ([], [], nid)
  | ((t, f), sv) :: rest, nid =>
    let (rHp, rReqs, nid1) := havocHeap createsThing mFields rest nid
    if createsThing || mFields.contains f then
      match freshSymVal sv.kind nid1 with
      | some (sv', nid2) => (((t, f), sv') :: rHp, (t, f, sv.kind) :: rReqs, nid2)
      | none => (rHp, rReqs, nid1)
    else
      (((t, f), sv) :: rHp, rReqs, nid1)

def havocLoop (m : ModSet) (sym : SymState) : Option (SymState × LoopReqs) :=
  if m.unknownCall || !noDupKeys sym.globals || !noDupKeys sym.locals then
    none
  else
    let (gs', gReqs, nid1) := havocGlobals m.globals sym.globals sym.nextId
    let (ls', lReqs, nid2) := havocLocals m.locals sym.locals nid1
    let (hp', fReqs, nid3) := havocHeap m.createsThing m.fields sym.heap nid2
    let symH : SymState := {
      sym with
      globals := gs'
      locals := ls'
      maybeLocals := m.letLocals ++ sym.maybeLocals
      heap := hp'
      nextId := nid3
    }
    some (symH, ⟨gReqs, lReqs, fReqs⟩)

def allocGlobalsSpec : List (Name × ValKind) → SymId → List (Name × SymVal) × SymId
  | [], nid => ([], nid)
  | (x, k) :: rest, nid =>
    let (rGs, nid1) := allocGlobalsSpec rest nid
    match freshSymVal k nid1 with
    | some (sv, nid2) => ((x, sv) :: rGs, nid2)
    | none => (rGs, nid1)

def allocParamsSpec : List (Name × ValKind) → SymId → List (Name × Option SymVal) × SymId
  | [], nid => ([], nid)
  | (x, k) :: rest, nid =>
    let (rLs, nid1) := allocParamsSpec rest nid
    match freshSymVal k nid1 with
    | some (sv, nid2) => ((x, some sv) :: rLs, nid2)
    | none => ((x, none) :: rLs, nid1)

def allocThingFieldsSpec (locals : List (Name × Option SymVal)) :
    List (Name × Name × ValKind) → SymId → Option (List ((SymId × Name) × SymVal) × List (SymId × Name × ValKind) × SymId)
  | [], nid => some ([], [], nid)
  | (pname, fname, k) :: rest, nid =>
    match allocThingFieldsSpec locals rest nid with
    | none => none
    | some (rHp, rReqs, nid1) =>
      match assocGet locals pname with
      | some (some (.thing tid)) =>
        match freshSymVal k nid1 with
        | some (sv, nid2) => some (((tid, fname), sv) :: rHp, (tid, fname, k) :: rReqs, nid2)
        | none => some (rHp, rReqs, nid1)
      | _ => none

def buildSymFromSpec (params : List (Name × ValKind)) (thingFields : List (Name × Name × ValKind))
    (globals : List (Name × ValKind)) : Option (SymState × List (SymId × Name × ValKind)) :=
  if !noDupKeys params || !noDupKeys globals then
    none
  else
    let (ls, nid1) := allocParamsSpec params 0
    let (gs, nid2) := allocGlobalsSpec globals nid1
    match allocThingFieldsSpec ls thingFields nid2 with
    | none => none
    | some (hp, fReqs, nid3) =>
      some ({
        globals := gs
        locals := ls
        maybeLocals := []
        heap := hp
        oldGlobals := gs
        oldHeap := hp
        answer := none
        linFacts := []
        boolFacts := []
        thingEqs := []
        thingNeqs := []
        namedThings := []
        nextId := nid3
      }, fReqs)

def allocInitThings : List (ThingId × List (Name × ValKind)) → SymState → Option SymState
  | [], sym => some sym
  | (tid, fs) :: rest, sym =>
    match allocInitThings rest sym with
    | none => none
    | some sym1 =>
      if !noDupKeys fs then none
      else
        let (tSym, sym2) := sym1.ensureNamedThing tid
        let rec goFields : List (Name × ValKind) → SymId → List ((SymId × Name) × SymVal) × SymId
          | [], nid => ([], nid)
          | (fn, k) :: rs, nid =>
            let (rh, nid1) := goFields rs nid
            match freshSymVal k nid1 with
            | some (sv, nid2) => (((tSym, fn), sv) :: rh, nid2)
            | none => (rh, nid1)
        let (added, nid') := goFields fs sym2.nextId
        some { sym2 with heap := added ++ sym2.heap, nextId := nid' }

def buildSymFromInit (init : InitSpec) : Option SymState :=
  if !noDupKeys init.globals then
    none
  else
    let (gs, nid1) := allocGlobalsSpec init.globals 0
    let sym0 : SymState := { SymState.empty with globals := gs, nextId := nid1 }
    allocInitThings init.things sym0

def checkCallArgsSpec (params : List (Name × ValKind)) (argVals : List SymVal) : Bool :=
  params.length == argVals.length &&
  (params.zip argVals).all (fun ((_, k), sv) => sv.kind == k)

def checkCallThingFields (sym : SymState) (boundLocals : List (Name × Option SymVal))
    (tfs : List (Name × Name × ValKind)) : Option (List (SymId × Name × ValKind)) :=
  match tfs with
  | [] => some []
  | (pname, fname, k) :: rest =>
    match checkCallThingFields sym boundLocals rest with
    | none => none
    | some r =>
      match assocGet boundLocals pname with
      | some (some (.thing tid)) =>
        match sym.getField tid fname with
        | some sv => if sv.kind == k then some ((tid, fname, k) :: r) else none
        | none => none
      | _ => none

def checkCallGlobals (sym : SymState) (gs : List (Name × ValKind)) : Bool :=
  gs.all (fun (x, k) => match assocGet sym.globals x with | some sv => sv.kind == k | none => false)

def havocCallGlobals (mGlobals : List Name) (specGlobals : List (Name × ValKind)) :
    List (Name × SymVal) → SymId → List (Name × SymVal) × SymId
  | [], nid => ([], nid)
  | (x, sv) :: rest, nid =>
    let (rGs, nid1) := havocCallGlobals mGlobals specGlobals rest nid
    if mGlobals.contains x then
      match assocGet specGlobals x with
      | some k =>
        match freshSymVal k nid1 with
        | some (sv', nid2) => ((x, sv') :: rGs, nid2)
        | none => (rGs, nid1)
      | none => (rGs, nid1)
    else
      ((x, sv) :: rGs, nid1)

def havocCallHeap (createsThing : Bool) (mFields : List Name)
    (specFields : List (SymId × Name × ValKind)) (sym : SymState) :
    List ((SymId × Name) × SymVal) → SymId → List ((SymId × Name) × SymVal) × SymId
  | [], nid => ([], nid)
  | ((t, f), sv) :: rest, nid =>
    let (rHp, nid1) := havocCallHeap createsThing mFields specFields sym rest nid
    if createsThing || mFields.contains f then
      match specFields.find? (fun (ts, fs, _) => fs == f && sym.knownEq ts t) with
      | some (_, _, k) =>
        match freshSymVal k nid1 with
        | some (sv', nid2) => (((t, f), sv') :: rHp, nid2)
        | none => (rHp, nid1)
      | none => (rHp, nid1)
    else
      (((t, f), sv) :: rHp, nid1)

def allocSpecFields (specFields : List (SymId × Name × ValKind)) :
    SymId → List ((SymId × Name) × SymVal) × SymId
  | nid =>
    match specFields with
    | [] => ([], nid)
    | (t, f, k) :: rest =>
      let (rh, nid1) := allocSpecFields rest nid
      match freshSymVal k nid1 with
      | some (sv, nid2) => (((t, f), sv) :: rh, nid2)
      | none => (rh, nid1)

def havocCallLocals (mLocals : List Name) :
    List (Name × Option SymVal) → List (Name × Option SymVal)
  | [] => []
  | (x, opt) :: rest =>
    if mLocals.contains x then (x, none) :: havocCallLocals mLocals rest
    else (x, opt) :: havocCallLocals mLocals rest

mutual
def symEvalExpr (env : Env) (specs : EnvSpec) (pool : CertPool) (sym : SymState) (e : Expr) :
    Option (List (SymVal × SymState)) :=
  if exprWorkoutFree e then
    symEvalPureList pool false sym e
  else
    match e with
    | .field target f =>
      match symEvalExpr env specs pool sym target with
      | none => none
      | some ts =>
        optFlatMap (fun (tv, sym1) =>
          match tv with
          | .thing tid => match sym1.getField tid f with | some v => some [(v, sym1)] | none => none
          | _ => some []) ts
    | .oldField target f =>
      match symEvalExpr env specs pool sym target with
      | none => none
      | some ts =>
        optFlatMap (fun (tv, sym1) =>
          match tv with
          | .thing tid => match sym1.getOldField tid f with | some v => some [(v, sym1)] | none => none
          | _ => some []) ts
    | .neg inner =>
      match symEvalExpr env specs pool sym inner with
      | none => none
      | some is =>
        optFlatMap (fun (iv, sym1) =>
          match iv with
          | .num a => some [(.num a.neg, sym1)]
          | _ => some []) is
    | .abs inner =>
      match symEvalExpr env specs pool sym inner with
      | none => none
      | some is =>
        optFlatMap (fun (iv, sym1) =>
          match iv with
          | .num a =>
            let pos := (symAssumeBool pool true (.lin ⟨a, false⟩) sym1).map (fun s' => (.num a, s'))
            let neg := (symAssumeBool pool true (.lin ⟨a.neg, true⟩) sym1).map (fun s' => (.num a.neg, s'))
            some (pos ++ neg)
          | _ => some []) is
    | .bin op l r =>
      match symEvalExpr env specs pool sym l with
      | none => none
      | some ls =>
        optFlatMap (fun (lv, sym1) =>
          match symEvalExpr env specs pool sym1 r with
          | none => none
          | some rs =>
            optFlatMap (fun (rv, sym2) =>
              match lv, rv with
              | .num a, .num b =>
                match op with
                | .add => some [(.num (a.add b), sym2)]
                | .sub => some [(.num (a.sub b), sym2)]
                | .mul =>
                  if a.terms.isEmpty then some [(.num (b.scale a.const), sym2)]
                  else if b.terms.isEmpty then some [(.num (a.scale b.const), sym2)]
                  else some [(.num (LinExpr.ofVar sym2.nextId), { sym2 with nextId := sym2.nextId + 1 })]
                | .div =>
                  if b.terms.isEmpty then
                    if b.const == 0 then some []
                    else some [(.num (a.scale ((1 : Rat) / b.const)), sym2)]
                  else some [(.num (LinExpr.ofVar sym2.nextId), { sym2 with nextId := sym2.nextId + 1 })]
              | _, _ => some []) rs) ls
    | .cmp op l r =>
      match symEvalExpr env specs pool sym l with
      | none => none
      | some ls =>
        optFlatMap (fun (lv, sym1) =>
          match symEvalExpr env specs pool sym1 r with
          | none => none
          | some rs =>
            optFlatMap (fun (rv, sym2) =>
              match symEvalCmp op lv rv with
              | some b => some [(.bool b, sym2)]
              | none => some []) rs) ls
    | .not inner =>
      match symEvalExpr env specs pool sym inner with
      | none => none
      | some is =>
        optFlatMap (fun (iv, sym1) =>
          match iv with
          | .bool b => some [(.bool (.not b), sym1)]
          | _ => some []) is
    | .and l r =>
      match symEvalExpr env specs pool sym l with
      | none => none
      | some ls =>
        optFlatMap (fun (lv, sym1) =>
          match lv with
          | .bool b1 =>
            let falseOut := (symAssumeBool pool false b1 sym1).map (fun sF => (.bool (.lit false), sF))
            match optFlatMap (fun sT =>
              match symEvalExpr env specs pool sT r with
              | none => none
              | some rs =>
                optFlatMap (fun (rv, sym2) =>
                  match rv with
                  | .bool b2 => some [(.bool b2, sym2)]
                  | _ => some []) rs) (symAssumeBool pool true b1 sym1) with
            | none => none
            | some trueOut => some (falseOut ++ trueOut)
          | _ => some []) ls
    | .or l r =>
      match symEvalExpr env specs pool sym l with
      | none => none
      | some ls =>
        optFlatMap (fun (lv, sym1) =>
          match lv with
          | .bool b1 =>
            let trueOut := (symAssumeBool pool true b1 sym1).map (fun sT => (.bool (.lit true), sT))
            match optFlatMap (fun sF =>
              match symEvalExpr env specs pool sF r with
              | none => none
              | some rs =>
                optFlatMap (fun (rv, sym2) =>
                  match rv with
                  | .bool b2 => some [(.bool b2, sym2)]
                  | _ => some []) rs) (symAssumeBool pool false b1 sym1) with
            | none => none
            | some falseOut => some (trueOut ++ falseOut)
          | _ => some []) ls
    | .workout name args =>
      match env.findWorkout name with
      | none => some []
      | some w =>
        match specs.findWorkout name with
        | none => none
        | some wspec =>
          match symEvalExprList env specs pool args sym with
          | none => none
          | some argStates =>
            optFlatMap (fun (argVals, sym1) =>
              if w.params.length != argVals.length then some []
              else if !checkCallArgsSpec wspec.params argVals || !checkCallGlobals sym1 wspec.globals ||
                  !noDupKeys sym1.globals || !noDupKeys wspec.params then none
              else
                let boundLocals := (w.params.zip argVals).map (fun (k, v) => (k, some v))
                match checkCallThingFields sym1 boundLocals wspec.thingFields with
                | none => none
                | some callFields =>
                  let symCallee : SymState := {
                    sym1 with
                    locals := boundLocals
                    maybeLocals := []
                    answer := none
                    oldGlobals := sym1.globals
                    oldHeap := sym1.heap
                  }
                  if !symCheckCond pool symCallee w.pre then none
                  else
                    let m := modifiesStmt env 16 true w.body
                    if m.unknownCall then none
                    else
                      match freshSymVal wspec.returnKind sym1.nextId with
                      | none => none
                      | some (retSym, nid1) =>
                        let (gsEnd, nid2) := havocCallGlobals m.globals wspec.globals sym1.globals nid1
                        let (hpEnd, nid3) := havocCallHeap m.createsThing m.fields callFields sym1 sym1.heap nid2
                        let symEnd : SymState := {
                          symCallee with
                          globals := gsEnd
                          locals := havocCallLocals m.locals boundLocals
                          maybeLocals := m.letLocals
                          heap := hpEnd
                          answer := some retSym
                          nextId := nid3
                        }
                        let postStates := match symAssumeExpr pool true symEnd w.post with
                          | some ps => ps
                          | none => [symEnd]
                        some (postStates.map (fun sp =>
                          (retSym, {
                            sym1 with
                            linFacts := sp.linFacts
                            boolFacts := sp.boolFacts
                            thingEqs := sp.thingEqs
                            thingNeqs := sp.thingNeqs
                            namedThings := sp.namedThings
                            nextId := sp.nextId
                          })))) argStates
    | _ => none

def symEvalExprList (env : Env) (specs : EnvSpec) (pool : CertPool) :
    List Expr → SymState → Option (List (List SymVal × SymState))
  | [], sym => some [([], sym)]
  | e :: rest, sym =>
    match symEvalExpr env specs pool sym e with
    | none => none
    | some evs =>
      optFlatMap (fun (v, sym1) =>
        match symEvalExprList env specs pool rest sym1 with
        | none => none
        | some rvs => some (rvs.map (fun (vs, sym2) => (v :: vs, sym2)))) evs
end

def symEvalFields (env : Env) (specs : EnvSpec) (pool : CertPool) :
    List (Name × Expr) → SymState → Option (List (List (Name × SymVal) × SymState))
  | [], sym => some [([], sym)]
  | (k, e) :: rest, sym =>
    match symEvalExpr env specs pool sym e with
    | none => none
    | some evs =>
      optFlatMap (fun (v, sym1) =>
        match symEvalFields env specs pool rest sym1 with
        | none => none
        | some rvs => some (rvs.map (fun (kvs, sym2) => ((k, v) :: kvs, sym2)))) evs

def symCheckRepeatUnroll (stepFn : SymState → Option (List SymState))
    (pool : CertPool) (invOpt : Option Expr) : Nat → SymState → Option (List SymState)
  | 0, sym => some [sym]
  | n + 1, sym =>
    match stepFn sym with
    | none => none
    | some afterBody =>
      optFlatMap (fun symA =>
        let okInv := match invOpt with | some inv => symCheckCond pool symA inv | none => true
        if !okInv then none
        else symCheckRepeatUnroll stepFn pool invOpt n symA) afterBody

def symCheckStmt (env : Env) (specs : EnvSpec) (pool : CertPool) (inCall : Bool)
    (postOpt : Option PostObl) : Stmt → SymState → Option (List SymState)
  | .skip, sym => some [sym]
  | .assignVar x e isLet, sym =>
    match symEvalExpr env specs pool sym e with
    | none => none
    | some evs => some (evs.map (fun (sv, sym1) => sym1.setVar x sv isLet inCall))
  | .assignField target f e, sym =>
    match symEvalExpr env specs pool sym target with
    | none => none
    | some ts =>
      optFlatMap (fun (tv, sym1) =>
        match tv with
        | .thing tid =>
          match symEvalExpr env specs pool sym1 e with
          | none => none
          | some evs => some (evs.flatMap (fun (sv, sym2) => symWriteField pool 8 tid f sv sym2))
        | _ => some []) ts
  | .createThing tid fs, sym =>
    match symEvalFields env specs pool fs sym with
    | none => none
    | some fStates =>
      optFlatMap (fun (kvs, sym1) =>
        match symCreateThing tid kvs sym1 with
        | some sym2 => some [sym2]
        | none => none) fStates
  | .seq s1 s2, sym =>
    match symCheckStmt env specs pool inCall postOpt s1 sym with
    | none => none
    | some mid => optFlatMap (symCheckStmt env specs pool inCall postOpt s2) mid
  | .ifElse cond yesB noB, sym =>
    match symEvalExpr env specs pool sym cond with
    | none => none
    | some cvs =>
      optFlatMap (fun (cv, sym1) =>
        match cv with
        | .bool b =>
          match optFlatMap (symCheckStmt env specs pool inCall postOpt yesB) (symAssumeBool pool true b sym1),
                optFlatMap (symCheckStmt env specs pool inCall postOpt noB) (symAssumeBool pool false b sym1) with
          | some ys, some ns => some (ys ++ ns)
          | _, _ => none
        | _ => some []) cvs
  | .repeatN countExpr invOpt body, sym =>
    match symEvalExpr env specs pool sym countExpr with
    | none => none
    | some cvs =>
      optFlatMap (fun (cv, sym1) =>
        match cv with
        | .num r =>
          if r.terms.isEmpty && r.const.den == 1 && decide (0 ≤ r.const.num) && r.const.num.toNat ≤ 8 then
            let okInit := match invOpt with | some inv => symCheckCond pool sym1 inv | none => true
            if !okInit then none
            else symCheckRepeatUnroll (symCheckStmt env specs pool inCall postOpt body) pool invOpt r.const.num.toNat sym1
          else
            match invOpt with
            | none => none
            | some inv =>
              if !symCheckCond pool sym1 inv then none
              else
                let m := modifiesStmt env 16 inCall body
                match havocLoop m sym1 with
                | none => none
                | some (symH, reqs) =>
                  match symAssumeExpr pool true symH inv with
                  | none => none
                  | some loopStates =>
                    match optFlatMap (fun symL =>
                      match symCheckStmt env specs pool inCall postOpt body symL with
                      | none => none
                      | some afterBody =>
                        if afterBody.all (fun symA => symCheckCond pool symA inv && symMeetsLoopReqs reqs symA) then
                          some ([] : List SymState)
                        else none) loopStates with
                    | none => none
                    | some _ => some loopStates
        | _ => some []) cvs
  | .whileLoop cond inv measure body, sym =>
    if !symCheckCond pool sym inv then none
    else
      let m := modifiesStmt env 16 inCall body
      match havocLoop m sym with
      | none => none
      | some (symH, reqs) =>
        match symAssumeExpr pool true symH inv with
        | none => none
        | some invStates =>
          optFlatMap (fun symI =>
            match symEvalExpr env specs pool symI cond with
            | none => none
            | some cvs =>
              optFlatMap (fun (cv, symI1) =>
                match cv with
                | .bool b =>
                  let exitStates := symAssumeBool pool false b symI1
                  let enterStates := symAssumeBool pool true b symI1
                  let okBody := enterStates.all (fun symB =>
                    match symEvalPureList pool true symB measure with
                    | none => false
                    | some m0s =>
                      m0s.all (fun (mv0, symM0) =>
                        match mv0 with
                        | .num m0 =>
                          symEntails pool symM0 (.lin ⟨m0, false⟩) &&
                          match symCheckStmt env specs pool inCall postOpt body symM0 with
                          | none => false
                          | some afterBody =>
                            afterBody.all (fun symA =>
                              symCheckCond pool symA inv &&
                              symMeetsLoopReqs reqs symA &&
                              match symEvalPureList pool true symA measure with
                              | none => false
                              | some m1s =>
                                m1s.all (fun (mv1, symM1) =>
                                  match mv1 with
                                  | .num m1 => symEntails pool symM1 (.lin ⟨m0.sub (m1.add (LinExpr.ofRat 1)), false⟩)
                                  | _ => false))
                        | _ => false))
                  if okBody then some exitStates else none
                | _ => some []) cvs) invStates
  | .callVerb name args retVarOpt isLet, sym =>
    match env.findVerb name with
    | none => some []
    | some vdef =>
      match specs.findVerb name with
      | none => none
      | some vspec =>
        match symEvalExprList env specs pool args sym with
        | none => none
        | some argStates =>
          optFlatMap (fun (argVals, sym1) =>
            if vdef.params.length != argVals.length then some []
            else if !checkCallArgsSpec vspec.params argVals || !checkCallGlobals sym1 vspec.globals ||
                !noDupKeys sym1.globals || !noDupKeys vspec.params then none
            else if !vdef.returnsValue && retVarOpt.isSome then none
            else
              let boundLocals := (vdef.params.zip argVals).map (fun (k, v) => (k, some v))
              match checkCallThingFields sym1 boundLocals vspec.thingFields with
              | none => none
              | some callFields =>
                let symCallee : SymState := {
                  sym1 with
                  locals := boundLocals
                  maybeLocals := []
                  answer := none
                  oldGlobals := sym1.globals
                  oldHeap := sym1.heap
                }
                if !symCheckCond pool symCallee vdef.pre then none
                else
                  let m := modifiesStmt env 16 true vdef.body
                  if m.unknownCall then none
                  else
                    let retAlloc : Option (Option SymVal × SymId) :=
                      if vdef.returnsValue then
                        match vspec.returnKind with
                        | none => none
                        | some rk =>
                          match freshSymVal rk sym1.nextId with
                          | some (rsv, nid1) => some (some rsv, nid1)
                          | none => none
                      else some (none, sym1.nextId)
                    match retAlloc with
                    | none => none
                    | some (retOpt, nid1) =>
                      let (gsEnd, nid2) := havocCallGlobals m.globals vspec.globals sym1.globals nid1
                      let (hpEnd, nid3) := havocCallHeap m.createsThing m.fields callFields sym1 sym1.heap nid2
                      let symEnd : SymState := {
                        symCallee with
                        globals := gsEnd
                        locals := havocCallLocals m.locals boundLocals
                        maybeLocals := m.letLocals
                        heap := hpEnd
                        answer := retOpt
                        nextId := nid3
                      }
                      let postStates := match symAssumeExpr pool true symEnd vdef.post with
                        | some ps => ps
                        | none => [symEnd]
                      some (postStates.map (fun sp =>
                        let sBack0 : SymState := {
                          sp with
                          locals := sym1.locals
                          maybeLocals := sym1.maybeLocals
                          oldGlobals := sym1.oldGlobals
                          oldHeap := sym1.oldHeap
                          answer := sym1.answer
                        }
                        match retVarOpt, retOpt with
                        | some x, some rsv => sBack0.setVar x rsv isLet inCall
                        | _, _ => sBack0))) argStates
  | .returnVal eOpt, sym =>
    match eOpt with
    | none =>
      match postOpt with
      | none => some []
      | some po =>
        if po.returnsValue then some []
        else
          let symEnd := { sym with answer := none }
          if symCheckCond pool symEnd po.post && symMeetsPostReqs po symEnd then some [] else none
    | some e =>
      match symEvalExpr env specs pool sym e with
      | none => none
      | some evs =>
        match postOpt with
        | none => some []
        | some po =>
          if !po.returnsValue then none
          else
            let ok := evs.all (fun (sv, sym1) =>
              let kindOk := match po.returnKind with | some rk => sv.kind == rk | none => false
              let symEnd := { sym1 with answer := some sv }
              kindOk && symCheckCond pool symEnd po.post && symMeetsPostReqs po symEnd)
            if ok then some [] else none
  | .tryCatch body handler, sym =>
    match symCheckStmt env specs pool inCall postOpt body sym,
          symCheckStmt env specs pool inCall postOpt handler sym with
    | some bs, some hs => some (bs ++ hs)
    | _, _ => none
  | .fail, _ => some []
  | .promise cond, sym =>
    if symCheckCond pool sym cond then some [sym] else none

def symCheckVerb (env : Env) (specs : EnvSpec) (pool : CertPool) (vdef : VerbDef) (vspec : VerbSpec) : Bool :=
  if vdef.name != vspec.name || vdef.params != vspec.params.map Prod.fst then false
  else if vdef.returnsValue != vspec.returnKind.isSome then false
  else
    match buildSymFromSpec vspec.params vspec.thingFields vspec.globals with
    | none => false
    | some (sym0, fReqs) =>
      match symAssumeExpr pool true sym0 vdef.pre with
      | none => false
      | some preStates =>
        let po : PostObl := ⟨vdef.post, vdef.returnsValue, vspec.globals, fReqs, vspec.returnKind⟩
        preStates.all (fun sym1 =>
          match symCheckStmt env specs pool true (some po) vdef.body sym1 with
          | none => false
          | some endStates =>
            if vdef.returnsValue then true
            else endStates.all (fun symE =>
              let symEnd := { symE with answer := none }
              symCheckCond pool symEnd vdef.post && symMeetsPostReqs po symEnd))

def symCheckWorkout (env : Env) (specs : EnvSpec) (pool : CertPool) (wdef : WorkoutDef) (wspec : WorkoutSpec) : Bool :=
  if wdef.name != wspec.name || wdef.params != wspec.params.map Prod.fst then false
  else
    match buildSymFromSpec wspec.params wspec.thingFields wspec.globals with
    | none => false
    | some (sym0, fReqs) =>
      match symAssumeExpr pool true sym0 wdef.pre with
      | none => false
      | some preStates =>
        let po : PostObl := ⟨wdef.post, true, wspec.globals, fReqs, some wspec.returnKind⟩
        preStates.all (fun sym1 =>
          match symCheckStmt env specs pool true (some po) wdef.body sym1 with
          | none => false
          | some _ => true)

def symCheckEnv (env : Env) (specs : EnvSpec) (pool : CertPool) : Bool :=
  env.verbs.all (fun vdef =>
    match specs.findVerb vdef.name with
    | some vspec => symCheckVerb env specs pool vdef vspec
    | none => false) &&
  env.workouts.all (fun wdef =>
    match specs.findWorkout wdef.name with
    | some wspec => symCheckWorkout env specs pool wdef wspec
    | none => false)

def symCheckProgram (prog : Program) (specs : EnvSpec) (init : InitSpec) (pool : CertPool) : Bool :=
  if !symCheckEnv prog.env specs pool then false
  else
    match buildSymFromInit init with
    | none => false
    | some sym0 => (symCheckStmt prog.env specs pool false none prog.main sym0).isSome

def StateMeetsLoopReqs (ρ : Valuation) (reqs : LoopReqs) (s : State) : Prop :=
  (∀ p ∈ reqs.globals, ∃ v, assocGet s.globals p.1 = some v ∧ valKind v = p.2) ∧
  (∀ p ∈ reqs.locals, ∃ v, assocGet s.locals p.1 = some v ∧ valKind v = p.2) ∧
  (∀ p ∈ reqs.fields, ∃ v, s.getField (ρ.thing p.1) p.2.1 = some v ∧ valKind v = p.2.2)

theorem valKind_beq_iff (a b : ValKind) : (a == b) = true ↔ a = b := by
  cases a <;> cases b <;> decide

theorem freshSymVal_lt {k : ValKind} {n n' : SymId} {sv : SymVal}
    (hf : freshSymVal k n = some (sv, n')) :
    n' = n + 1 ∧ symValLt n' sv := by
  cases k <;> simp only [freshSymVal] at hf
  · injection hf with h1; injection h1 with hsv hn; subst hsv; subst hn
    exact ⟨rfl, fun q hq => by cases hq with | head => exact Nat.lt_succ_self _ | tail _ h => cases h⟩
  · injection hf with h1; injection h1 with hsv hn; subst hsv; subst hn
    exact ⟨rfl, Nat.lt_succ_self _⟩
  · cases hf
  · injection hf with h1; injection h1 with hsv hn; subst hsv; subst hn
    exact ⟨rfl, Nat.lt_succ_self _⟩

def ParamsMatch (ps : List (Name × ValKind)) (vals : List Val) : Prop :=
  ∃ hlen : ps.length = vals.length,
    ∀ i, (hi : i < ps.length) → valKind (vals[i]'(hlen ▸ hi)) = (ps[i]'hi).2

def ThingFieldsMatch (bound : List (Name × Val)) (tfs : List (Name × Name × ValKind)) (s : State) : Prop :=
  ∀ p ∈ tfs, ∃ tid v, assocGet bound p.1 = some (.thing tid) ∧ s.getField tid p.2.1 = some v ∧ valKind v = p.2.2

def GlobalsMatch (gs : List (Name × ValKind)) (s : State) : Prop :=
  ∀ p ∈ gs, ∃ v, assocGet s.globals p.1 = some v ∧ valKind v = p.2

def InitMatches (init : InitSpec) (s : State) : Prop :=
  s.locals = [] ∧
  GlobalsMatch init.globals s ∧
  ∀ p ∈ init.things, ∀ f ∈ p.2, ∃ v, s.getField p.1 f.1 = some v ∧ valKind v = f.2

theorem initMatches_empty (s : State) (hloc : s.locals = []) : InitMatches InitSpec.empty s :=
  ⟨hloc, (fun _ h => by cases h), (fun _ h _ _ => by cases h)⟩

theorem symMeetsLoopReqs_sound {ρ ρ₁ : Valuation} {n : SymId} {reqs : LoopReqs} {sym : SymState} {s : State}
    (hm : sym.matches ρ₁ s) (hchk : symMeetsLoopReqs reqs sym = true)
    (hag : Valuation.agreeLt n ρ ρ₁) (hfieldsLt : ∀ p ∈ reqs.fields, p.1 < n) :
    StateMeetsLoopReqs ρ reqs s := by
  unfold symMeetsLoopReqs at hchk
  simp only [Bool.and_eq_true, List.all_eq_true] at hchk
  refine ⟨?_, ?_, ?_⟩
  · intro ⟨x, k⟩ hmem
    have h1 := hchk.1.1 (x, k) hmem
    cases hg : assocGet sym.globals x with
    | none => simp [hg] at h1
    | some sv =>
      simp only [hg] at h1
      have hk := (valKind_beq_iff sv.kind k).mp h1
      refine ⟨sv.eval ρ₁, hm.2.2.2.2.2.1 x sv hg, ?_⟩
      rw [symVal_eval_kind, hk]
  · intro ⟨x, k⟩ hmem
    have h1 := hchk.1.2 (x, k) hmem
    cases hl : assocGet sym.locals x with
    | none => simp [hl] at h1
    | some opt =>
      cases opt with
      | none => simp [hl] at h1
      | some sv =>
        simp only [hl] at h1
        have hk := (valKind_beq_iff sv.kind k).mp h1
        refine ⟨sv.eval ρ₁, hm.2.2.2.2.2.2.1 x (some sv) hl, ?_⟩
        rw [symVal_eval_kind, hk]
  · intro ⟨t, f, k⟩ hmem
    have h1 := hchk.2 (t, f, k) hmem
    cases hf : sym.getField t f with
    | none => simp [hf] at h1
    | some sv =>
      simp only [hf] at h1
      have hk := (valKind_beq_iff sv.kind k).mp h1
      have htEq : ρ.thing t = ρ₁.thing t := hag.2.2 t (hfieldsLt (t, f, k) hmem)
      refine ⟨sv.eval ρ₁, ?_, by rw [symVal_eval_kind, hk]⟩
      rw [htEq]
      exact symGetField_sound hm hf

theorem havocGlobals_props (mGlobals : List Name) (gs : List (Name × SymVal)) :
    ∀ nid,
      let r := havocGlobals mGlobals gs nid
      nid ≤ r.2.2 ∧
      ((∀ p ∈ gs, symValLt nid p.2) → ∀ q ∈ r.1, symValLt r.2.2 q.2) ∧
      (∀ p ∈ r.2.1, ∃ sv, (p.1, sv) ∈ gs ∧ sv.kind = p.2) ∧
      (∀ (ρ : Valuation) (s s' : State),
        (∀ p ∈ gs, symValLt nid p.2) →
        noDupKeys gs = true →
        (∀ x sv, assocGet gs x = some sv → assocGet s.globals x = some (sv.eval ρ)) →
        (∀ x, ¬ (x ∈ mGlobals) → assocGet s'.globals x = assocGet s.globals x) →
        (∀ p ∈ r.2.1, ∃ v, assocGet s'.globals p.1 = some v ∧ valKind v = p.2) →
        ∃ ρ', Valuation.agreeLt nid ρ ρ' ∧
          ∀ x sv, assocGet r.1 x = some sv → assocGet s'.globals x = some (sv.eval ρ')) := by
  induction gs with
  | nil =>
    intro nid
    refine ⟨Nat.le_refl _, (fun _ _ h => by cases h), (fun _ h => by cases h), ?_⟩
    intro ρ s s' _ _ _ _ _
    exact ⟨ρ, agreeLt_refl _ _, fun _ _ h => by cases h⟩
  | cons p rest ih =>
    rcases p with ⟨x, sv⟩
    intro nid
    obtain ⟨hleR, hltR, hreqR, hmatchR⟩ := ih nid
    let r := havocGlobals mGlobals rest nid
    have hrDef : havocGlobals mGlobals rest nid = (r.1, r.2.1, r.2.2) := rfl
    simp only [havocGlobals]
    have hndSplit : ∀ (hnd : noDupKeys ((x, sv) :: rest) = true),
        noDupKeys rest = true ∧ ∀ y v, (y, v) ∈ rest → y ≠ x := by
      intro hnd
      simp only [noDupKeys, Bool.and_eq_true, Bool.not_eq_true'] at hnd
      refine ⟨hnd.2, fun y v hy heq => ?_⟩
      subst heq
      have hany : rest.any (fun q => q.1 == y) = true := List.any_eq_true.mpr ⟨(y, v), hy, beq_self_eq_true y⟩
      rw [hany] at hnd; cases hnd.1
    by_cases hm : mGlobals.contains x
    · simp only [hm, ↓reduceIte]
      cases hf : freshSymVal sv.kind r.2.2 with
      | none =>
        refine ⟨hleR, fun hall => hltR (fun q hq => hall q (List.Mem.tail _ hq)),
          fun q hq => let ⟨w, hw1, hw2⟩ := hreqR q hq; ⟨w, List.Mem.tail _ hw1, hw2⟩, ?_⟩
        intro ρ s s' hall hnd hget hframe hreqs
        rcases hndSplit hnd with ⟨hndR, hneR⟩
        refine hmatchR ρ s s' (fun q hq => hall q (List.Mem.tail _ hq)) hndR ?_ hframe hreqs
        intro y w hy
        have hne : x ≠ y := Ne.symm (hneR y w (assocGet_mem hy))
        have h1 : assocGet ((x, sv) :: rest) y = some w := by
          simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hy
        exact hget y w h1
      | some fv =>
        rcases fv with ⟨sv', nid2⟩
        have hfreshLt := freshSymVal_lt hf
        have hle2 : r.2.2 ≤ nid2 := by rw [hfreshLt.1]; exact Nat.le_succ _
        refine ⟨Nat.le_trans hleR hle2, ?_, ?_, ?_⟩
        · intro hall q hq
          cases hq with
          | head => exact hfreshLt.2
          | tail _ hIn => exact symValLt_mono hle2 (hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn)
        · intro q hq
          cases hq with
          | head => exact ⟨sv, List.Mem.head _, rfl⟩
          | tail _ hIn =>
            rcases hreqR q hIn with ⟨w, hw1, hw2⟩
            exact ⟨w, List.Mem.tail _ hw1, hw2⟩
        · intro ρ s s' hall hnd hget hframe hreqs
          rcases hndSplit hnd with ⟨hndR, hneR⟩
          have hgetR : ∀ y w, assocGet rest y = some w → assocGet s.globals y = some (w.eval ρ) := by
            intro y w hy
            have hne : x ≠ y := Ne.symm (hneR y w (assocGet_mem hy))
            exact hget y w (by simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hy)
          rcases hmatchR ρ s s' (fun q hq => hall q (List.Mem.tail _ hq)) hndR hgetR hframe
            (fun q hq => hreqs q (List.Mem.tail _ hq)) with ⟨ρ1, hag1, hgs1⟩
          rcases hreqs (x, sv.kind) (List.Mem.head _) with ⟨vx, hvxGet, hvxKind⟩
          rcases assignFresh_sound (ρ := ρ1) hf hvxKind with ⟨_, _, hag2, hevX⟩
          let ρ2 := ρ1.assignFresh r.2.2 vx
          refine ⟨ρ2, agreeLt_trans hag1 (agreeLt_mono hleR hag2), ?_⟩
          intro y w hy
          simp only [assocGet] at hy
          by_cases hxy : x == y
          · simp only [hxy, ↓reduceIte] at hy; injection hy with hw; subst hw
            have hxEq : x = y := beq_iff_eq.mp hxy; subst hxEq
            rw [hevX]; exact hvxGet
          · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
            have hwLt : symValLt r.2.2 w := hltR (fun q hq => hall q (List.Mem.tail _ hq)) (y, w) (assocGet_mem hy)
            rw [← symVal_eval_agreeLt hag2 hwLt]
            exact hgs1 y w hy
    · simp only [hm, Bool.false_eq_true, ↓reduceIte]
      have hNotM : ¬ (x ∈ mGlobals) := fun hc => hm (List.contains_iff_mem.mpr hc)
      refine ⟨hleR, ?_, ?_, ?_⟩
      · intro hall q hq
        cases hq with
        | head => exact symValLt_mono hleR (hall (x, sv) (List.Mem.head _))
        | tail _ hIn => exact hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn
      · intro q hq
        rcases hreqR q hq with ⟨w, hw1, hw2⟩
        exact ⟨w, List.Mem.tail _ hw1, hw2⟩
      · intro ρ s s' hall hnd hget hframe hreqs
        rcases hndSplit hnd with ⟨hndR, hneR⟩
        have hgetR : ∀ y w, assocGet rest y = some w → assocGet s.globals y = some (w.eval ρ) := by
          intro y w hy
          have hne : x ≠ y := Ne.symm (hneR y w (assocGet_mem hy))
          exact hget y w (by simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hy)
        rcases hmatchR ρ s s' (fun q hq => hall q (List.Mem.tail _ hq)) hndR hgetR hframe hreqs with ⟨ρ1, hag1, hgs1⟩
        refine ⟨ρ1, hag1, ?_⟩
        intro y w hy
        simp only [assocGet] at hy
        by_cases hxy : x == y
        · simp only [hxy, ↓reduceIte] at hy; injection hy with hw; subst hw
          have hxEq : x = y := beq_iff_eq.mp hxy; subst hxEq
          rw [hframe x hNotM]
          rw [← symVal_eval_agreeLt hag1 (hall (x, sv) (List.Mem.head _))]
          exact hget x sv (by simp [assocGet])
        · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
          exact hgs1 y w hy

theorem havocLocals_props (mLocals : List Name) (ls : List (Name × Option SymVal)) :
    ∀ nid,
      let r := havocLocals mLocals ls nid
      nid ≤ r.2.2 ∧
      ((∀ p ∈ ls, ∀ sv, p.2 = some sv → symValLt nid sv) → ∀ q ∈ r.1, ∀ sv, q.2 = some sv → symValLt r.2.2 sv) ∧
      (∀ p ∈ r.2.1, ∃ sv, (p.1, some sv) ∈ ls ∧ sv.kind = p.2) ∧
      (∀ x, assocHas r.1 x = assocHas ls x) ∧
      (∀ (ρ : Valuation) (s s' : State),
        (∀ p ∈ ls, ∀ sv, p.2 = some sv → symValLt nid sv) →
        noDupKeys ls = true →
        (∀ x opt, assocGet ls x = some opt →
          match opt with
          | some sv => assocGet s.locals x = some (sv.eval ρ)
          | none => assocHas s.locals x = true) →
        (∀ x, ¬ (x ∈ mLocals) → assocGet s'.locals x = assocGet s.locals x) →
        (∀ x, assocHas s.locals x = true → assocHas s'.locals x = true) →
        (∀ p ∈ r.2.1, ∃ v, assocGet s'.locals p.1 = some v ∧ valKind v = p.2) →
        ∃ ρ', Valuation.agreeLt nid ρ ρ' ∧
          ∀ x opt, assocGet r.1 x = some opt →
            match opt with
            | some sv => assocGet s'.locals x = some (sv.eval ρ')
            | none => assocHas s'.locals x = true) := by
  induction ls with
  | nil =>
    intro nid
    refine ⟨Nat.le_refl _, (fun _ _ h => by cases h), (fun _ h => by cases h), (fun _ => rfl), ?_⟩
    intro ρ s s' _ _ _ _ _ _
    exact ⟨ρ, agreeLt_refl _ _, fun _ _ h => by cases h⟩
  | cons p rest ih =>
    rcases p with ⟨x, opt⟩
    intro nid
    obtain ⟨hleR, hltR, hreqR, hhasR, hmatchR⟩ := ih nid
    let r := havocLocals mLocals rest nid
    simp only [havocLocals]
    have hndSplit : ∀ (hnd : noDupKeys ((x, opt) :: rest) = true),
        noDupKeys rest = true ∧ ∀ y o, (y, o) ∈ rest → y ≠ x := by
      intro hnd
      simp only [noDupKeys, Bool.and_eq_true, Bool.not_eq_true'] at hnd
      refine ⟨hnd.2, fun y o hy heq => ?_⟩
      subst heq
      have hany : rest.any (fun q => q.1 == y) = true := List.any_eq_true.mpr ⟨(y, o), hy, beq_self_eq_true y⟩
      rw [hany] at hnd; cases hnd.1
    have hHasCons : ∀ (o' : Option SymVal) (y : Name),
        assocHas ((x, o') :: r.1) y = assocHas ((x, opt) :: rest) y := by
      intro o' y
      unfold assocHas assocGet
      by_cases hxy : x == y
      · simp [hxy]
      · simp only [hxy, Bool.false_eq_true, ↓reduceIte]
        exact hhasR y
    by_cases hm : mLocals.contains x
    · simp only [hm, ↓reduceIte]
      cases opt with
      | none =>
        refine ⟨hleR, ?_, fun q hq => let ⟨w, hw1, hw2⟩ := hreqR q hq; ⟨w, List.Mem.tail _ hw1, hw2⟩,
          hHasCons none, ?_⟩
        · intro hall q hq sv hsv
          cases hq with
          | head => cases hsv
          | tail _ hIn => exact hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn sv hsv
        · intro ρ s s' hall hnd hget hframe hpres hreqs
          rcases hndSplit hnd with ⟨hndR, hneR⟩
          have hgetR : ∀ y o, assocGet rest y = some o →
              match o with | some sv => assocGet s.locals y = some (sv.eval ρ) | none => assocHas s.locals y = true := by
            intro y o hy
            have hne : x ≠ y := Ne.symm (hneR y o (assocGet_mem hy))
            exact hget y o (by simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hy)
          rcases hmatchR ρ s s' (fun a ha => hall a (List.Mem.tail _ ha)) hndR hgetR hframe hpres hreqs with ⟨ρ1, hag1, hls1⟩
          refine ⟨ρ1, hag1, ?_⟩
          intro y o hy
          simp only [assocGet] at hy
          by_cases hxy : x == y
          · simp only [hxy, ↓reduceIte] at hy; injection hy with ho; subst ho
            have hxEq : x = y := beq_iff_eq.mp hxy; subst hxEq
            exact hpres x (hget x none (by simp [assocGet]))
          · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
            exact hls1 y o hy
      | some sv =>
        dsimp only
        cases hf : freshSymVal sv.kind r.2.2 with
        | none =>
          simp only [r] at hf
          simp only
          refine ⟨hleR, ?_, fun q hq => let ⟨w, hw1, hw2⟩ := hreqR q hq; ⟨w, List.Mem.tail _ hw1, hw2⟩,
            hHasCons none, ?_⟩
          · intro hall q hq w hw
            cases hq with
            | head => cases hw
            | tail _ hIn => exact hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn w hw
          · intro ρ s s' hall hnd hget hframe hpres hreqs
            rcases hndSplit hnd with ⟨hndR, hneR⟩
            have hgetR : ∀ y o, assocGet rest y = some o →
                match o with | some w => assocGet s.locals y = some (w.eval ρ) | none => assocHas s.locals y = true := by
              intro y o hy
              have hne : x ≠ y := Ne.symm (hneR y o (assocGet_mem hy))
              exact hget y o (by simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hy)
            rcases hmatchR ρ s s' (fun a ha => hall a (List.Mem.tail _ ha)) hndR hgetR hframe hpres hreqs with ⟨ρ1, hag1, hls1⟩
            refine ⟨ρ1, hag1, ?_⟩
            intro y o hy
            simp only [assocGet] at hy
            by_cases hxy : x == y
            · simp only [hxy, ↓reduceIte] at hy; injection hy with ho; subst ho
              have hxEq : x = y := beq_iff_eq.mp hxy; subst hxEq
              have hsHas : assocHas s.locals x = true :=
                (assocHas_true_iff s.locals x).mpr ⟨sv.eval ρ, hget x (some sv) (by simp [assocGet])⟩
              exact hpres x hsHas
            · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
              exact hls1 y o hy
        | some fv =>
          rcases fv with ⟨sv', nid2⟩
          simp only [r] at hf
          simp only
          have hfreshLt := freshSymVal_lt hf
          have hle2 : r.2.2 ≤ nid2 := by rw [hfreshLt.1]; exact Nat.le_succ _
          refine ⟨Nat.le_trans hleR hle2, ?_, ?_, hHasCons (some sv'), ?_⟩
          · intro hall q hq w hw
            cases hq with
            | head => injection hw with h; subst h; exact hfreshLt.2
            | tail _ hIn => exact symValLt_mono hle2 (hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn w hw)
          · intro q hq
            cases hq with
            | head => exact ⟨sv, List.Mem.head _, rfl⟩
            | tail _ hIn =>
              rcases hreqR q hIn with ⟨w, hw1, hw2⟩
              exact ⟨w, List.Mem.tail _ hw1, hw2⟩
          · intro ρ s s' hall hnd hget hframe hpres hreqs
            rcases hndSplit hnd with ⟨hndR, hneR⟩
            have hgetR : ∀ y o, assocGet rest y = some o →
                match o with | some w => assocGet s.locals y = some (w.eval ρ) | none => assocHas s.locals y = true := by
              intro y o hy
              have hne : x ≠ y := Ne.symm (hneR y o (assocGet_mem hy))
              exact hget y o (by simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hy)
            rcases hmatchR ρ s s' (fun a ha => hall a (List.Mem.tail _ ha)) hndR hgetR hframe hpres
              (fun q hq => hreqs q (List.Mem.tail _ hq)) with ⟨ρ1, hag1, hls1⟩
            rcases hreqs (x, sv.kind) (List.Mem.head _) with ⟨vx, hvxGet, hvxKind⟩
            rcases assignFresh_sound (ρ := ρ1) hf hvxKind with ⟨_, _, hag2, hevX⟩
            let ρ2 := ρ1.assignFresh r.2.2 vx
            refine ⟨ρ2, agreeLt_trans hag1 (agreeLt_mono hleR hag2), ?_⟩
            intro y o hy
            simp only [assocGet] at hy
            by_cases hxy : x == y
            · simp only [hxy, ↓reduceIte] at hy; injection hy with ho; subst ho
              have hxEq : x = y := beq_iff_eq.mp hxy; subst hxEq
              dsimp only [ρ2, r]
              rw [hevX]; exact hvxGet
            · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
              cases o with
              | none => exact hls1 y none hy
              | some w =>
                have hwLt : symValLt r.2.2 w := hltR (fun a ha => hall a (List.Mem.tail _ ha)) (y, some w) (assocGet_mem hy) w rfl
                dsimp only
                rw [← symVal_eval_agreeLt hag2 hwLt]
                exact hls1 y (some w) hy
    · simp only [hm, Bool.false_eq_true, ↓reduceIte]
      have hNotM : ¬ (x ∈ mLocals) := fun hc => hm (List.contains_iff_mem.mpr hc)
      refine ⟨hleR, ?_, fun q hq => let ⟨w, hw1, hw2⟩ := hreqR q hq; ⟨w, List.Mem.tail _ hw1, hw2⟩,
        hHasCons opt, ?_⟩
      · intro hall q hq w hw
        cases hq with
        | head => exact symValLt_mono hleR (hall (x, opt) (List.Mem.head _) w hw)
        | tail _ hIn => exact hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn w hw
      · intro ρ s s' hall hnd hget hframe hpres hreqs
        rcases hndSplit hnd with ⟨hndR, hneR⟩
        have hgetR : ∀ y o, assocGet rest y = some o →
            match o with | some w => assocGet s.locals y = some (w.eval ρ) | none => assocHas s.locals y = true := by
          intro y o hy
          have hne : x ≠ y := Ne.symm (hneR y o (assocGet_mem hy))
          exact hget y o (by simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hy)
        rcases hmatchR ρ s s' (fun a ha => hall a (List.Mem.tail _ ha)) hndR hgetR hframe hpres hreqs with ⟨ρ1, hag1, hls1⟩
        refine ⟨ρ1, hag1, ?_⟩
        intro y o hy
        simp only [assocGet] at hy
        by_cases hxy : x == y
        · simp only [hxy, ↓reduceIte] at hy; injection hy with ho; subst ho
          have hxEq : x = y := beq_iff_eq.mp hxy; subst hxEq
          cases opt with
          | none =>
            have hsHas := hget x none (by simp [assocGet])
            unfold assocHas at hsHas ⊢
            rw [hframe x hNotM]; exact hsHas
          | some w =>
            dsimp only
            rw [hframe x hNotM]
            rw [← symVal_eval_agreeLt hag1 (hall (x, some w) (List.Mem.head _) w rfl)]
            exact hget x (some w) (by simp [assocGet])
        · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
          exact hls1 y o hy

theorem havocHeap_props (createsThing : Bool) (mFields : List Name) (hp : List ((SymId × Name) × SymVal)) :
    ∀ nid,
      let r := havocHeap createsThing mFields hp nid
      nid ≤ r.2.2 ∧
      ((∀ p ∈ hp, p.1.1 < nid ∧ symValLt nid p.2) → ∀ q ∈ r.1, q.1.1 < r.2.2 ∧ symValLt r.2.2 q.2) ∧
      (∀ p ∈ r.2.1, ∃ sv, ((p.1, p.2.1), sv) ∈ hp ∧ sv.kind = p.2.2) ∧
      (∀ (ρ : Valuation) (s s' : State),
        (∀ p ∈ hp, p.1.1 < nid ∧ symValLt nid p.2) →
        (∀ p ∈ hp, s.getField (ρ.thing p.1.1) p.1.2 = some (p.2.eval ρ)) →
        (createsThing = false → ∀ tid f, ¬ (f ∈ mFields) → s'.getField tid f = s.getField tid f) →
        (∀ p ∈ r.2.1, ∃ v, s'.getField (ρ.thing p.1) p.2.1 = some v ∧ valKind v = p.2.2) →
        ∃ ρ', Valuation.agreeLt nid ρ ρ' ∧
          ∀ p ∈ r.1, s'.getField (ρ'.thing p.1.1) p.1.2 = some (p.2.eval ρ')) := by
  induction hp with
  | nil =>
    intro nid
    refine ⟨Nat.le_refl _, (fun _ _ h => by cases h), (fun _ h => by cases h), ?_⟩
    intro ρ s s' _ _ _ _
    exact ⟨ρ, agreeLt_refl _ _, fun _ h => by cases h⟩
  | cons p rest ih =>
    rcases p with ⟨⟨t, f⟩, sv⟩
    intro nid
    obtain ⟨hleR, hltR, hreqR, hmatchR⟩ := ih nid
    let r := havocHeap createsThing mFields rest nid
    simp only [havocHeap]
    by_cases hm : createsThing || mFields.contains f
    · simp only [hm, ↓reduceIte]
      cases hf : freshSymVal sv.kind r.2.2 with
      | none =>
        refine ⟨hleR, fun hall => hltR (fun a ha => hall a (List.Mem.tail _ ha)),
          fun q hq => let ⟨w, hw1, hw2⟩ := hreqR q hq; ⟨w, List.Mem.tail _ hw1, hw2⟩, ?_⟩
        intro ρ s s' hall hget hframe hreqs
        exact hmatchR ρ s s' (fun a ha => hall a (List.Mem.tail _ ha)) (fun a ha => hget a (List.Mem.tail _ ha)) hframe hreqs
      | some fv =>
        rcases fv with ⟨sv', nid2⟩
        have hfreshLt := freshSymVal_lt hf
        have hle2 : r.2.2 ≤ nid2 := by rw [hfreshLt.1]; exact Nat.le_succ _
        refine ⟨Nat.le_trans hleR hle2, ?_, ?_, ?_⟩
        · intro hall q hq
          cases hq with
          | head =>
            exact ⟨Nat.lt_of_lt_of_le (hall ((t, f), sv) (List.Mem.head _)).1 (Nat.le_trans hleR hle2), hfreshLt.2⟩
          | tail _ hIn =>
            have hqR := hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn
            exact ⟨Nat.lt_of_lt_of_le hqR.1 hle2, symValLt_mono hle2 hqR.2⟩
        · intro q hq
          cases hq with
          | head => exact ⟨sv, List.Mem.head _, rfl⟩
          | tail _ hIn =>
            rcases hreqR q hIn with ⟨w, hw1, hw2⟩
            exact ⟨w, List.Mem.tail _ hw1, hw2⟩
        · intro ρ s s' hall hget hframe hreqs
          rcases hmatchR ρ s s' (fun a ha => hall a (List.Mem.tail _ ha)) (fun a ha => hget a (List.Mem.tail _ ha))
            hframe (fun q hq => hreqs q (List.Mem.tail _ hq)) with ⟨ρ1, hag1, hhp1⟩
          rcases hreqs (t, f, sv.kind) (List.Mem.head _) with ⟨vf, hvfGet, hvfKind⟩
          rcases assignFresh_sound (ρ := ρ1) hf hvfKind with ⟨_, _, hag2, hevF⟩
          let ρ2 := ρ1.assignFresh r.2.2 vf
          have hag12 : Valuation.agreeLt nid ρ ρ2 := agreeLt_trans hag1 (agreeLt_mono hleR hag2)
          refine ⟨ρ2, hag12, ?_⟩
          intro q hq
          cases hq with
          | head =>
            rw [← hag12.2.2 t (hall ((t, f), sv) (List.Mem.head _)).1, hevF]
            exact hvfGet
          | tail _ hIn =>
            have hqR := hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn
            rw [← hag2.2.2 q.1.1 hqR.1, ← symVal_eval_agreeLt hag2 hqR.2]
            exact hhp1 q hIn
    · simp only [hm, Bool.false_eq_true, ↓reduceIte]
      have hcrF : createsThing = false := by cases createsThing with | false => rfl | true => simp at hm
      have hNotF : ¬ (f ∈ mFields) := by
        intro hc
        have : mFields.contains f = true := List.contains_iff_mem.mpr hc
        rw [hcrF, this] at hm; simp at hm
      refine ⟨hleR, ?_, fun q hq => let ⟨w, hw1, hw2⟩ := hreqR q hq; ⟨w, List.Mem.tail _ hw1, hw2⟩, ?_⟩
      · intro hall q hq
        cases hq with
        | head =>
          have h0 := hall ((t, f), sv) (List.Mem.head _)
          exact ⟨Nat.lt_of_lt_of_le h0.1 hleR, symValLt_mono hleR h0.2⟩
        | tail _ hIn => exact hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn
      · intro ρ s s' hall hget hframe hreqs
        rcases hmatchR ρ s s' (fun a ha => hall a (List.Mem.tail _ ha)) (fun a ha => hget a (List.Mem.tail _ ha))
          hframe hreqs with ⟨ρ1, hag1, hhp1⟩
        refine ⟨ρ1, hag1, ?_⟩
        intro q hq
        cases hq with
        | head =>
          have h0 := hall ((t, f), sv) (List.Mem.head _)
          rw [← hag1.2.2 t h0.1, ← symVal_eval_agreeLt hag1 h0.2, hframe hcrF (ρ.thing t) f hNotF]
          exact hget ((t, f), sv) (List.Mem.head _)
        | tail _ hIn => exact hhp1 q hIn

theorem evalStmt_preserves_local_has {env : Env} {fuel : Nat} {inCall : Bool} {st : Stmt} {s : State} {res : ExecResult}
    (h : evalStmt env fuel inCall st s = some res) :
    ∀ x, assocHas s.locals x = true → assocHas res.state.locals x = true := by
  exact (evalStmt_preserves_local_has_all env fuel).2.2 inCall st s res h
where
  evalStmt_preserves_local_has_all (env : Env) (fuel : Nat) :
    (∀ inCall n invOpt body s res, evalRepeat env fuel inCall n invOpt body s = some res →
      ∀ x, assocHas s.locals x = true → assocHas res.state.locals x = true) ∧
    (∀ inCall cond inv measure body s res, evalWhile env fuel inCall cond inv measure body s = some res →
      ∀ x, assocHas s.locals x = true → assocHas res.state.locals x = true) ∧
    (∀ inCall st s res, evalStmt env fuel inCall st s = some res →
      ∀ x, assocHas s.locals x = true → assocHas res.state.locals x = true) := by
    induction fuel with
    | zero =>
      refine ⟨fun _ _ _ _ _ _ h => by simp [evalRepeat] at h,
              fun _ _ _ _ _ _ _ h => by simp [evalWhile] at h,
              fun _ _ _ _ h => by simp [evalStmt] at h⟩
    | succ k ih =>
      obtain ⟨ihR, ihW, ihS⟩ := ih
      have hSetVarHas : ∀ (s0 : State) (y : Name) (v : Val) (isLet ic : Bool) (x : Name),
          assocHas s0.locals x = true → assocHas (s0.setVar y v isLet ic).locals x = true := by
        intro s0 y v isLet ic x hx
        unfold State.setVar
        split
        · split
          · by_cases hxy : y = x
            · subst hxy; exact (assocHas_true_iff _ _).mpr ⟨v, assocGet_set_eq _ _ _⟩
            · rcases (assocHas_true_iff _ _).mp hx with ⟨w, hw⟩
              exact (assocHas_true_iff _ _).mpr ⟨w, by rw [assocGet_set_ne _ _ hxy]; exact hw⟩
          · exact hx
        · exact hx
      refine ⟨?_, ?_, ?_⟩
      · intro inCall n invOpt body s res h x hx
        cases n with
        | zero => simp only [evalRepeat] at h; injection h with hr; subst hr; exact hx
        | succ m =>
          simp only [evalRepeat] at h
          cases h1 : evalStmt env k inCall body s with
          | none => simp [h1] at h
          | some res1 =>
            simp only [h1] at h
            have hx1 := ihS inCall body s res1 h1 x hx
            cases hst : res1.status with
            | normal =>
              simp only [hst] at h
              cases h2 : evalRepeat env k inCall m invOpt body res1.state with
              | none => simp [h2] at h
              | some res2 => simp only [h2] at h; injection h with hr; subst hr; exact ihR inCall m invOpt body res1.state res2 h2 x hx1
            | _ => simp only [hst] at h; injection h with hr; subst hr; exact hx1
      · intro inCall cond inv measure body s res h x hx
        simp only [evalWhile] at h
        cases hc : evalExpr env k cond s with
        | outOfFuel => simp [hc] at h
        | preFailed _ => simp only [hc] at h; injection h with hr; subst hr; exact hx
        | runtimeFail _ => simp only [hc] at h; injection h with hr; subst hr; exact hx
        | ok cv _ =>
          simp only [hc] at h
          cases cv with
          | bool b =>
            cases b with
            | false => injection h with hr; subst hr; exact hx
            | true =>
              cases h1 : evalStmt env k inCall body s with
              | none => simp [h1] at h
              | some res1 =>
                simp only [h1] at h
                have hx1 := ihS inCall body s res1 h1 x hx
                cases hst : res1.status with
                | normal =>
                  simp only [hst] at h
                  cases h2 : evalWhile env k inCall cond inv measure body res1.state with
                  | none => simp [h2] at h
                  | some res2 => simp only [h2] at h; injection h with hr; subst hr; exact ihW inCall cond inv measure body res1.state res2 h2 x hx1
                | _ => simp only [hst] at h; injection h with hr; subst hr; exact hx1
          | _ => injection h with hr; subst hr; exact hx
      · intro inCall st s res h x hx
        cases st with
        | skip => simp only [evalStmt] at h; injection h with hr; subst hr; exact hx
        | assignVar y e isLet =>
          simp only [evalStmt] at h
          cases he : evalExpr env k e s with
          | outOfFuel => simp [he] at h
          | preFailed _ => simp only [he] at h; injection h with hr; subst hr; exact hx
          | runtimeFail _ => simp only [he] at h; injection h with hr; subst hr; exact hx
          | ok v _ => simp only [he] at h; injection h with hr; subst hr; exact hSetVarHas s y v isLet inCall x hx
        | assignField target f e =>
          simp only [evalStmt] at h
          cases ht : evalExpr env k target s with
          | outOfFuel => simp [ht] at h
          | preFailed _ => simp only [ht] at h; injection h with hr; subst hr; exact hx
          | runtimeFail _ => simp only [ht] at h; injection h with hr; subst hr; exact hx
          | ok tv _ =>
            simp only [ht] at h
            cases tv with
            | thing tid =>
              cases he : evalExpr env k e s with
              | outOfFuel => simp [he] at h
              | preFailed _ => simp only [he] at h; injection h with hr; subst hr; exact hx
              | runtimeFail _ => simp only [he] at h; injection h with hr; subst hr; exact hx
              | ok v _ =>
                simp only [he] at h
                cases hs : s.setField tid f v with
                | none => simp only [hs] at h; injection h with hr; subst hr; exact hx
                | some s' =>
                  simp only [hs] at h; injection h with hr; subst hr
                  unfold State.setField at hs
                  cases hg : assocGet s.heap tid with
                  | none => simp [hg] at hs
                  | some fs => simp only [hg] at hs; injection hs with hEq; subst hEq; exact hx
            | _ => injection h with hr; subst hr; exact hx
        | createThing tid fs =>
          simp only [evalStmt] at h
          cases hf : evalFields env k fs s with
          | outOfFuel => simp [hf] at h
          | preFailed _ => simp only [hf] at h; injection h with hr; subst hr; exact hx
          | runtimeFail _ => simp only [hf] at h; injection h with hr; subst hr; exact hx
          | ok kvs _ => simp only [hf] at h; injection h with hr; subst hr; exact hx
        | seq s1 s2 =>
          simp only [evalStmt] at h
          cases h1 : evalStmt env k inCall s1 s with
          | none => simp [h1] at h
          | some res1 =>
            simp only [h1] at h
            have hx1 := ihS inCall s1 s res1 h1 x hx
            cases hst : res1.status with
            | normal =>
              simp only [hst] at h
              cases h2 : evalStmt env k inCall s2 res1.state with
              | none => simp [h2] at h
              | some res2 => simp only [h2] at h; injection h with hr; subst hr; exact ihS inCall s2 res1.state res2 h2 x hx1
            | _ => simp only [hst] at h; injection h with hr; subst hr; exact hx1
        | ifElse cond yesB noB =>
          simp only [evalStmt] at h
          cases hc : evalExpr env k cond s with
          | outOfFuel => simp [hc] at h
          | preFailed _ => simp only [hc] at h; injection h with hr; subst hr; exact hx
          | runtimeFail _ => simp only [hc] at h; injection h with hr; subst hr; exact hx
          | ok cv _ =>
            simp only [hc] at h
            cases cv with
            | bool b =>
              cases b with
              | true =>
                cases h1 : evalStmt env k inCall yesB s with
                | none => simp [h1] at h
                | some res1 => simp only [h1] at h; injection h with hr; subst hr; exact ihS inCall yesB s res1 h1 x hx
              | false =>
                cases h2 : evalStmt env k inCall noB s with
                | none => simp [h2] at h
                | some res2 => simp only [h2] at h; injection h with hr; subst hr; exact ihS inCall noB s res2 h2 x hx
            | _ => injection h with hr; subst hr; exact hx
        | repeatN countExpr invOpt body =>
          simp only [evalStmt] at h
          cases hc : evalExpr env k countExpr s with
          | outOfFuel => simp [hc] at h
          | preFailed _ => simp only [hc] at h; injection h with hr; subst hr; exact hx
          | runtimeFail _ => simp only [hc] at h; injection h with hr; subst hr; exact hx
          | ok cv _ =>
            simp only [hc] at h
            cases cv with
            | num r =>
              by_cases hrn : r.den == 1 && decide (0 ≤ r.num)
              · simp only [hrn, ↓reduceIte] at h
                cases h1 : evalRepeat env k inCall r.num.toNat invOpt body s with
                | none => simp [h1] at h
                | some res1 => simp only [h1] at h; injection h with hr; subst hr; exact ihR inCall r.num.toNat invOpt body s res1 h1 x hx
              · simp only [hrn, Bool.false_eq_true, ↓reduceIte] at h; injection h with hr; subst hr; exact hx
            | _ => injection h with hr; subst hr; exact hx
        | whileLoop cond inv measure body =>
          simp only [evalStmt] at h
          cases h1 : evalWhile env k inCall cond inv measure body s with
          | none => simp [h1] at h
          | some res1 => simp only [h1] at h; injection h with hr; subst hr; exact ihW inCall cond inv measure body s res1 h1 x hx
        | callVerb name args retVarOpt isLet =>
          simp only [evalStmt] at h
          cases hv : env.findVerb name with
          | none => simp only [hv] at h; injection h with hr; subst hr; exact hx
          | some vdef =>
            simp only [hv] at h
            cases ha : evalExprList env k args s with
            | outOfFuel => simp [ha] at h
            | preFailed _ => simp only [ha] at h; injection h with hr; subst hr; exact hx
            | runtimeFail _ => simp only [ha] at h; injection h with hr; subst hr; exact hx
            | ok argVals _ =>
              simp only [ha] at h
              cases hb : bindParams vdef.params argVals with
              | none => simp only [hb] at h; injection h with hr; subst hr; exact hx
              | some bound =>
                simp only [hb] at h
                cases hp : evalExpr env k vdef.pre { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap } with
                | outOfFuel => simp [hp] at h
                | preFailed _ => simp only [hp] at h; injection h with hr; subst hr; exact hx
                | runtimeFail _ => simp only [hp] at h; injection h with hr; subst hr; exact hx
                | ok pv _ =>
                  simp only [hp] at h
                  cases pv with
                  | bool pb =>
                    cases pb with
                    | false => injection h with hr; subst hr; exact hx
                    | true =>
                      cases hbody : evalStmt env k true vdef.body { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap } with
                      | none => simp [hbody] at h
                      | some resB =>
                        simp only [hbody] at h
                        cases hst : resB.status with
                        | preFailed => simp only [hst] at h; injection h with hr; subst hr; exact hx
                        | runtimeFail => simp only [hst] at h; injection h with hr; subst hr; exact hx
                        | normal =>
                          simp only [hst] at h
                          cases hrv : vdef.returnsValue with
                          | true => simp only [hrv, ↓reduceIte] at h; injection h with hr; subst hr; exact hx
                          | false => simp only [hrv, Bool.false_eq_true, ↓reduceIte] at h; injection h with hr; subst hr; exact hx
                        | returned rv =>
                          simp only [hst] at h
                          cases hrv : (vdef.returnsValue && rv.isNone) with
                          | true => simp only [hrv, ↓reduceIte] at h; injection h with hr; subst hr; exact hx
                          | false =>
                            simp only [hrv, Bool.false_eq_true, ↓reduceIte] at h; injection h with hr; subst hr
                            cases retVarOpt with
                            | none => exact hx
                            | some y =>
                              cases rv with
                              | none => exact hx
                              | some val => exact hSetVarHas _ y val isLet inCall x hx
                  | _ => injection h with hr; subst hr; exact hx
        | returnVal eOpt =>
          simp only [evalStmt] at h
          cases eOpt with
          | none => injection h with hr; subst hr; exact hx
          | some e =>
            cases he : evalExpr env k e s with
            | outOfFuel => simp [he] at h
            | preFailed _ => simp only [he] at h; injection h with hr; subst hr; exact hx
            | runtimeFail _ => simp only [he] at h; injection h with hr; subst hr; exact hx
            | ok _ _ => simp only [he] at h; injection h with hr; subst hr; exact hx
        | tryCatch body handler =>
          simp only [evalStmt] at h
          cases h1 : evalStmt env k inCall body s with
          | none => simp [h1] at h
          | some res1 =>
            simp only [h1] at h
            cases hst : res1.status with
            | runtimeFail =>
              simp only [hst] at h
              cases h2 : evalStmt env k inCall handler s with
              | none => simp [h2] at h
              | some res2 => simp only [h2] at h; injection h with hr; subst hr; exact ihS inCall handler s res2 h2 x hx
            | _ => simp only [hst] at h; injection h with hr; subst hr; exact ihS inCall body s res1 h1 x hx
        | fail => simp only [evalStmt] at h; injection h with hr; subst hr; exact hx
        | promise _ => simp only [evalStmt] at h; injection h with hr; subst hr; exact hx

theorem havocLoop_sound {m : ModSet} {sym symH : SymState} {reqs : LoopReqs}
    (hb : sym.bounded) (hh : havocLoop m sym = some (symH, reqs)) :
    m.unknownCall = false ∧
    symH.bounded ∧
    sym.nextId ≤ symH.nextId ∧
    (∀ p ∈ reqs.fields, p.1 < sym.nextId) ∧
    (∀ ρ s, sym.matches ρ s → StateMeetsLoopReqs ρ reqs s) ∧
    (∀ ρ s s', sym.matches ρ s → FramePreserved m s s' →
      (∀ x, assocHas s.locals x = true → assocHas s'.locals x = true) →
      StateMeetsLoopReqs ρ reqs s' →
      ∃ ρ', Valuation.agreeLt sym.nextId ρ ρ' ∧ symH.matches ρ' s') := by
  unfold havocLoop at hh
  by_cases hbad : m.unknownCall || !noDupKeys sym.globals || !noDupKeys sym.locals
  · simp [hbad] at hh
  · simp only [hbad, Bool.false_eq_true, ↓reduceIte] at hh
    have hmOk : m.unknownCall = false := by cases hm : m.unknownCall with | false => rfl | true => simp [hm] at hbad
    have hndG : noDupKeys sym.globals = true := by cases hg : noDupKeys sym.globals with | true => rfl | false => simp [hmOk, hg] at hbad
    have hndL : noDupKeys sym.locals = true := by cases hl : noDupKeys sym.locals with | true => rfl | false => simp [hmOk, hndG, hl] at hbad
    injection hh with hpair; injection hpair with hsymH hreqs
    subst hsymH; subst hreqs
    let gRes := havocGlobals m.globals sym.globals sym.nextId
    let lRes := havocLocals m.locals sym.locals gRes.2.2
    let hRes := havocHeap m.createsThing m.fields sym.heap lRes.2.2
    obtain ⟨hleG, hltG, hreqG, hmatchG⟩ := havocGlobals_props m.globals sym.globals sym.nextId
    obtain ⟨hleL, hltL, hreqL, hhasL, hmatchL⟩ := havocLocals_props m.locals sym.locals gRes.2.2
    obtain ⟨hleH, hltH, hreqH, hmatchH⟩ := havocHeap_props m.createsThing m.fields sym.heap lRes.2.2
    have hleGL : sym.nextId ≤ lRes.2.2 := Nat.le_trans hleG hleL
    have hleAll : sym.nextId ≤ hRes.2.2 := Nat.le_trans hleGL hleH
    have hleLH : gRes.2.2 ≤ hRes.2.2 := Nat.le_trans hleL hleH
    refine ⟨hmOk, ?_, hleAll, ?_, ?_, ?_⟩
    · refine ⟨fun f hf => symLinLt_mono hleAll (hb.1 f hf),
        fun p hp => Nat.lt_of_lt_of_le (hb.2.1 p hp) hleAll,
        fun p hp => ⟨Nat.lt_of_lt_of_le (hb.2.2.1 p hp).1 hleAll, Nat.lt_of_lt_of_le (hb.2.2.1 p hp).2 hleAll⟩,
        fun p hp => ⟨Nat.lt_of_lt_of_le (hb.2.2.2.1 p hp).1 hleAll, Nat.lt_of_lt_of_le (hb.2.2.2.1 p hp).2 hleAll⟩,
        fun p hp => Nat.lt_of_lt_of_le (hb.2.2.2.2.1 p hp) hleAll,
        fun p hp => symValLt_mono hleLH (hltG hb.2.2.2.2.2.1 p hp),
        fun p hp w hw => symValLt_mono hleH (hltL (fun a ha b hb' => symValLt_mono hleG (hb.2.2.2.2.2.2.1 a ha b hb')) p hp w hw),
        hltH (fun a ha => ⟨Nat.lt_of_lt_of_le (hb.2.2.2.2.2.2.2.1 a ha).1 hleGL, symValLt_mono hleGL (hb.2.2.2.2.2.2.2.1 a ha).2⟩),
        fun p hp => symValLt_mono hleAll (hb.2.2.2.2.2.2.2.2.1 p hp),
        fun p hp => ⟨Nat.lt_of_lt_of_le (hb.2.2.2.2.2.2.2.2.2.1 p hp).1 hleAll, symValLt_mono hleAll (hb.2.2.2.2.2.2.2.2.2.1 p hp).2⟩,
        fun sv hans => symValLt_mono hleAll (hb.2.2.2.2.2.2.2.2.2.2 sv hans)⟩
    · intro p hp
      rcases hreqH p hp with ⟨sv, hmem, _⟩
      exact (hb.2.2.2.2.2.2.2.1 _ hmem).1
    · intro ρ s hm
      refine ⟨?_, ?_, ?_⟩
      · intro p hp
        rcases hreqG p hp with ⟨sv, hmem, hk⟩
        have hget := assocGet_of_noDupKeys sym.globals hndG hmem
        exact ⟨sv.eval ρ, hm.2.2.2.2.2.1 p.1 sv hget, by rw [symVal_eval_kind, hk]⟩
      · intro p hp
        rcases hreqL p hp with ⟨sv, hmem, hk⟩
        have hget := assocGet_of_noDupKeys sym.locals hndL hmem
        exact ⟨sv.eval ρ, hm.2.2.2.2.2.2.1 p.1 (some sv) hget, by rw [symVal_eval_kind, hk]⟩
      · intro p hp
        rcases hreqH p hp with ⟨sv, hmem, hk⟩
        exact ⟨sv.eval ρ, hm.2.2.2.2.2.2.2.2.1 _ hmem, by rw [symVal_eval_kind, hk]⟩
    · intro ρ s s' hm hframe hpresL hreqs
      rcases hframe hmOk with ⟨hog, hoh, ha, hfg, hfl, hfll, hff⟩
      rcases hmatchG ρ s s' hb.2.2.2.2.2.1 hndG hm.2.2.2.2.2.1 hfg hreqs.1 with ⟨ρ1, hag1, hgs1⟩
      have hm1 : sym.matches ρ1 s := matches_of_agreeLt hb hm hag1
      rcases hmatchL ρ1 s s' (fun a ha' b hb' => symValLt_mono hleG (hb.2.2.2.2.2.2.1 a ha' b hb'))
        hndL hm1.2.2.2.2.2.2.1 hfl hpresL hreqs.2.1 with ⟨ρ2, hag2, hls2⟩
      have hag12 : Valuation.agreeLt sym.nextId ρ ρ2 := agreeLt_trans hag1 (agreeLt_mono hleG hag2)
      have hm2 : sym.matches ρ2 s := matches_of_agreeLt hb hm hag12
      have hreqsF2 : ∀ p ∈ hRes.2.1, ∃ v, s'.getField (ρ2.thing p.1) p.2.1 = some v ∧ valKind v = p.2.2 := by
        intro p hp
        rcases hreqH p hp with ⟨sv, hmem, _⟩
        rw [← hag12.2.2 p.1 (hb.2.2.2.2.2.2.2.1 _ hmem).1]
        exact hreqs.2.2 p hp
      rcases hmatchH ρ2 s s' (fun a ha' => ⟨Nat.lt_of_lt_of_le (hb.2.2.2.2.2.2.2.1 a ha').1 hleGL, symValLt_mono hleGL (hb.2.2.2.2.2.2.2.1 a ha').2⟩)
        hm2.2.2.2.2.2.2.2.2.1 hff hreqsF2 with ⟨ρ3, hag3, hhp3⟩
      have hagAll : Valuation.agreeLt sym.nextId ρ ρ3 := agreeLt_trans hag12 (agreeLt_mono hleGL hag3)
      have hm3 : sym.matches ρ3 s := matches_of_agreeLt hb hm hagAll
      have hag13 : Valuation.agreeLt gRes.2.2 ρ1 ρ3 := agreeLt_trans hag2 (agreeLt_mono hleL hag3)
      refine ⟨ρ3, hagAll, ?_⟩
      refine ⟨hm3.1, hm3.2.1, hm3.2.2.1, hm3.2.2.2.1, hm3.2.2.2.2.1, ?_, ?_, ?_, hhp3, ?_, ?_, ?_⟩
      · intro x sv hget
        have hlt := hltG hb.2.2.2.2.2.1 (x, sv) (assocGet_mem hget)
        rw [← symVal_eval_agreeLt hag13 hlt]
        exact hgs1 x sv hget
      · intro x opt hget
        cases opt with
        | none => exact hls2 x none hget
        | some sv =>
          have hlt := hltL (fun a ha' b hb' => symValLt_mono hleG (hb.2.2.2.2.2.2.1 a ha' b hb')) (x, some sv) (assocGet_mem hget) sv rfl
          dsimp only
          rw [← symVal_eval_agreeLt hag3 hlt]
          exact hls2 x (some sv) hget
      · intro x hhasF hNotMb
        rw [hhasL x] at hhasF
        have hNotLet : ¬ (x ∈ m.letLocals) := fun hc => hNotMb (List.mem_append.mpr (Or.inl hc))
        have hNotOld : ¬ (x ∈ sym.maybeLocals) := fun hc => hNotMb (List.mem_append.mpr (Or.inr hc))
        exact hfll x hNotLet (hm.2.2.2.2.2.2.2.1 x hhasF hNotOld)
      · rw [hog]; exact hm3.2.2.2.2.2.2.2.2.2.1
      · intro p hp
        have hOld := hm3.2.2.2.2.2.2.2.2.2.2.1 p hp
        unfold State.getOldField at hOld ⊢
        rw [hoh]; exact hOld
      · rw [ha]; exact hm3.2.2.2.2.2.2.2.2.2.2.2

theorem symMeetsPostReqs_sound {ρ : Valuation} {po : PostObl} {sym : SymState} {s : State}
    (hm : sym.matches ρ s) (hchk : symMeetsPostReqs po sym = true) :
    GlobalsMatch po.reqGlobals s ∧
    (∀ p ∈ po.reqFields, ∃ v, s.getField (ρ.thing p.1) p.2.1 = some v ∧ valKind v = p.2.2) := by
  unfold symMeetsPostReqs at hchk
  simp only [Bool.and_eq_true, List.all_eq_true] at hchk
  refine ⟨?_, ?_⟩
  · intro ⟨x, k⟩ hmem
    have h1 := hchk.1 (x, k) hmem
    cases hg : assocGet sym.globals x with
    | none => simp [hg] at h1
    | some sv =>
      simp only [hg] at h1
      have hk := (valKind_beq_iff sv.kind k).mp h1
      exact ⟨sv.eval ρ, hm.2.2.2.2.2.1 x sv hg, by rw [symVal_eval_kind, hk]⟩
  · intro ⟨t, f, k⟩ hmem
    have h1 := hchk.2 (t, f, k) hmem
    cases hf : sym.getField t f with
    | none => simp [hf] at h1
    | some sv =>
      simp only [hf] at h1
      have hk := (valKind_beq_iff sv.kind k).mp h1
      exact ⟨sv.eval ρ, symGetField_sound hm hf, by rw [symVal_eval_kind, hk]⟩

theorem allocGlobalsSpec_props (gs : List (Name × ValKind)) :
    ∀ nid,
      let r := allocGlobalsSpec gs nid
      nid ≤ r.2 ∧
      (∀ q ∈ r.1, symValLt r.2 q.2) ∧
      (∀ (ρ : Valuation) (s : State),
        noDupKeys gs = true →
        GlobalsMatch gs s →
        ∃ ρ', Valuation.agreeLt nid ρ ρ' ∧
          ∀ x sv, assocGet r.1 x = some sv → assocGet s.globals x = some (sv.eval ρ')) := by
  induction gs with
  | nil =>
    intro nid
    refine ⟨Nat.le_refl _, (fun _ h => by cases h), ?_⟩
    intro ρ s _ _
    exact ⟨ρ, agreeLt_refl _ _, fun _ _ h => by cases h⟩
  | cons p rest ih =>
    rcases p with ⟨x, k⟩
    intro nid
    obtain ⟨hleR, hltR, hmatchR⟩ := ih nid
    let r := allocGlobalsSpec rest nid
    simp only [allocGlobalsSpec]
    cases hf : freshSymVal k r.2 with
    | none =>
      refine ⟨hleR, hltR, ?_⟩
      intro ρ s hnd hg
      simp only [noDupKeys, Bool.and_eq_true] at hnd
      exact hmatchR ρ s hnd.2 (fun q hq => hg q (List.Mem.tail _ hq))
    | some fv =>
      rcases fv with ⟨sv, nid2⟩
      have hfl := freshSymVal_lt hf
      have hle2 : r.2 ≤ nid2 := by rw [hfl.1]; exact Nat.le_succ _
      refine ⟨Nat.le_trans hleR hle2, ?_, ?_⟩
      · intro q hq
        cases hq with
        | head => exact hfl.2
        | tail _ hIn => exact symValLt_mono hle2 (hltR q hIn)
      · intro ρ s hnd hg
        simp only [noDupKeys, Bool.and_eq_true] at hnd
        rcases hmatchR ρ s hnd.2 (fun q hq => hg q (List.Mem.tail _ hq)) with ⟨ρ1, hag1, hgs1⟩
        rcases hg (x, k) (List.Mem.head _) with ⟨vx, hvxGet, hvxKind⟩
        rcases assignFresh_sound (ρ := ρ1) hf hvxKind with ⟨_, _, hag2, hevX⟩
        let ρ2 := ρ1.assignFresh r.2 vx
        refine ⟨ρ2, agreeLt_trans hag1 (agreeLt_mono hleR hag2), ?_⟩
        intro y w hy
        simp only [assocGet] at hy
        by_cases hxy : x == y
        · simp only [hxy, ↓reduceIte] at hy; injection hy with hw; subst hw
          have hxEq : x = y := beq_iff_eq.mp hxy; subst hxEq
          rw [hevX]; exact hvxGet
        · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
          rw [← symVal_eval_agreeLt hag2 (hltR (y, w) (assocGet_mem hy))]
          exact hgs1 y w hy

theorem allocParamsSpec_props (ps : List (Name × ValKind)) :
    ∀ nid,
      let r := allocParamsSpec ps nid
      nid ≤ r.2 ∧
      (∀ q ∈ r.1, ∀ sv, q.2 = some sv → symValLt r.2 sv) ∧
      (∀ x, assocHas r.1 x = assocHas ps x) ∧
      (∀ (ρ : Valuation) (vals : List Val),
        noDupKeys ps = true →
        ParamsMatch ps vals →
        ∃ ρ', Valuation.agreeLt nid ρ ρ' ∧
          (∀ x opt, assocGet r.1 x = some opt →
            match opt with
            | some sv => assocGet ((ps.map Prod.fst).zip vals) x = some (sv.eval ρ')
            | none => assocHas ((ps.map Prod.fst).zip vals) x = true) ∧
          (∀ x, assocHas r.1 x = false → assocHas ((ps.map Prod.fst).zip vals) x = false)) := by
  induction ps with
  | nil =>
    intro nid
    refine ⟨Nat.le_refl _, (fun _ h => by cases h), (fun _ => rfl), ?_⟩
    intro ρ vals _ hpm
    rcases hpm with ⟨hlen, _⟩
    cases vals with
    | nil => exact ⟨ρ, agreeLt_refl _ _, (fun _ _ h => by cases h), (fun _ _ => rfl)⟩
    | cons _ _ => simp at hlen
  | cons p rest ih =>
    rcases p with ⟨x, k⟩
    intro nid
    obtain ⟨hleR, hltR, hhasR, hmatchR⟩ := ih nid
    let r := allocParamsSpec rest nid
    simp only [allocParamsSpec]
    have hHasCons : ∀ (o : Option SymVal) (y : Name),
        assocHas ((x, o) :: r.1) y = assocHas ((x, k) :: rest) y := by
      intro o y
      unfold assocHas assocGet
      by_cases hxy : x == y
      · simp [hxy]
      · simp only [hxy, Bool.false_eq_true, ↓reduceIte]; exact hhasR y
    cases hf : freshSymVal k r.2 with
    | none =>
      refine ⟨hleR, ?_, hHasCons none, ?_⟩
      · intro q hq w hw
        cases hq with
        | head => cases hw
        | tail _ hIn => exact hltR q hIn w hw
      · intro ρ vals hnd hpm
        rcases hpm with ⟨hlen, hkind⟩
        cases vals with
        | nil => simp at hlen
        | cons v vs =>
          simp only [noDupKeys, Bool.and_eq_true] at hnd
          have hpmR : ParamsMatch rest vs := ⟨by simp at hlen; omega, fun i hi => hkind (i + 1) (Nat.succ_lt_succ hi)⟩
          rcases hmatchR ρ vs hnd.2 hpmR with ⟨ρ1, hag1, hget1, hfalse1⟩
          refine ⟨ρ1, hag1, ?_, ?_⟩
          · intro y o hy
            simp only [assocGet, List.map, List.zip_cons_cons] at hy ⊢
            by_cases hxy : x == y
            · simp only [hxy, ↓reduceIte] at hy; injection hy with ho; subst ho
              simp [assocHas, assocGet, hxy]
            · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
              cases o with
              | none =>
                have hh := hget1 y none hy
                rcases (assocHas_true_iff _ _).mp hh with ⟨w, hw⟩
                exact (assocHas_true_iff _ _).mpr ⟨w, by simp [assocGet, hxy, hw]⟩
              | some w =>
                dsimp only
                simp only [hxy, Bool.false_eq_true, ↓reduceIte]
                exact hget1 y (some w) hy
          · intro y hfy
            rw [assocHas_false_iff] at hfy ⊢
            simp only [assocGet, List.map, List.zip_cons_cons] at hfy ⊢
            by_cases hxy : x == y
            · simp [hxy] at hfy
            · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hfy ⊢
              exact (assocHas_false_iff _ _).mp (hfalse1 y ((assocHas_false_iff _ _).mpr hfy))
    | some fv =>
      rcases fv with ⟨sv, nid2⟩
      have hfl := freshSymVal_lt hf
      have hle2 : r.2 ≤ nid2 := by rw [hfl.1]; exact Nat.le_succ _
      refine ⟨Nat.le_trans hleR hle2, ?_, hHasCons (some sv), ?_⟩
      · intro q hq w hw
        cases hq with
        | head => injection hw with h; subst h; exact hfl.2
        | tail _ hIn => exact symValLt_mono hle2 (hltR q hIn w hw)
      · intro ρ vals hnd hpm
        rcases hpm with ⟨hlen, hkind⟩
        cases vals with
        | nil => simp at hlen
        | cons v vs =>
          simp only [noDupKeys, Bool.and_eq_true] at hnd
          have hpmR : ParamsMatch rest vs := ⟨by simp at hlen; omega, fun i hi => hkind (i + 1) (Nat.succ_lt_succ hi)⟩
          rcases hmatchR ρ vs hnd.2 hpmR with ⟨ρ1, hag1, hget1, hfalse1⟩
          have hvKind : valKind v = k := hkind 0 (Nat.zero_lt_succ _)
          rcases assignFresh_sound (ρ := ρ1) hf hvKind with ⟨_, _, hag2, hevX⟩
          let ρ2 := ρ1.assignFresh r.2 v
          refine ⟨ρ2, agreeLt_trans hag1 (agreeLt_mono hleR hag2), ?_, ?_⟩
          · intro y o hy
            simp only [assocGet, List.map, List.zip_cons_cons] at hy ⊢
            by_cases hxy : x == y
            · simp only [hxy, ↓reduceIte] at hy; injection hy with ho; subst ho
              dsimp only [ρ2, r]
              simp only [r] at hevX
              simp only [hxy, ↓reduceIte, hevX]
            · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
              cases o with
              | none =>
                have hh := hget1 y none hy
                rcases (assocHas_true_iff _ _).mp hh with ⟨w, hw⟩
                exact (assocHas_true_iff _ _).mpr ⟨w, by simp [assocGet, hxy, hw]⟩
              | some w =>
                dsimp only
                simp only [hxy, Bool.false_eq_true, ↓reduceIte]
                rw [← symVal_eval_agreeLt hag2 (hltR (y, some w) (assocGet_mem hy) w rfl)]
                exact hget1 y (some w) hy
          · intro y hfy
            rw [assocHas_false_iff] at hfy ⊢
            simp only [assocGet, List.map, List.zip_cons_cons] at hfy ⊢
            by_cases hxy : x == y
            · simp [hxy] at hfy
            · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hfy ⊢
              exact (assocHas_false_iff _ _).mp (hfalse1 y ((assocHas_false_iff _ _).mpr hfy))

theorem allocThingFieldsSpec_props (locals : List (Name × Option SymVal))
    (tfs : List (Name × Name × ValKind)) :
    ∀ nid hp fReqs nid',
      allocThingFieldsSpec locals tfs nid = some (hp, fReqs, nid') →
      nid ≤ nid' ∧
      ((∀ p ∈ locals, ∀ sv, p.2 = some sv → symValLt nid sv) →
        (∀ q ∈ hp, q.1.1 < nid' ∧ symValLt nid' q.2) ∧
        (∀ q ∈ fReqs, q.1 < nid')) ∧
      (∀ (ρ : Valuation) (bound : List (Name × Val)) (s : State),
        (∀ p ∈ locals, ∀ sv, p.2 = some sv → symValLt nid sv) →
        (∀ x sv, assocGet locals x = some (some sv) → assocGet bound x = some (sv.eval ρ)) →
        ThingFieldsMatch bound tfs s →
        ∃ ρ', Valuation.agreeLt nid ρ ρ' ∧
          (∀ q ∈ hp, s.getField (ρ'.thing q.1.1) q.1.2 = some (q.2.eval ρ')) ∧
          (∀ p ∈ tfs, ∀ sEnd : State,
            (∀ q ∈ fReqs, ∃ v, sEnd.getField (ρ'.thing q.1) q.2.1 = some v ∧ valKind v = q.2.2) →
            p.2.2 ≠ .text →
            ∃ tid v, assocGet bound p.1 = some (.thing tid) ∧ sEnd.getField tid p.2.1 = some v ∧ valKind v = p.2.2)) := by
  induction tfs with
  | nil =>
    intro nid hp fReqs nid' h
    simp only [allocThingFieldsSpec] at h
    injection h with h1; injection h1 with hhp h2; injection h2 with hfr hn
    subst hhp; subst hfr; subst hn
    refine ⟨Nat.le_refl _, fun _ => ⟨(fun _ h => by cases h), (fun _ h => by cases h)⟩, ?_⟩
    intro ρ bound s _ _ _
    exact ⟨ρ, agreeLt_refl _ _, (fun _ h => by cases h), (fun _ h => by cases h)⟩
  | cons p rest ih =>
    rcases p with ⟨pname, fname, k⟩
    intro nid hp fReqs nid' h
    simp only [allocThingFieldsSpec] at h
    cases hr : allocThingFieldsSpec locals rest nid with
    | none => simp [hr] at h
    | some rr =>
      rcases rr with ⟨rHp, rReqs, nid1⟩
      simp only [hr] at h
      obtain ⟨hleR, hltR, hmatchR⟩ := ih nid rHp rReqs nid1 hr
      cases hloc : assocGet locals pname with
      | none => simp [hloc] at h
      | some opt =>
        simp only [hloc] at h
        cases opt with
        | none => simp at h
        | some lsv =>
          cases lsv with
          | thing tid =>
            simp only at h
            cases hf : freshSymVal k nid1 with
            | none =>
              simp only [hf] at h
              injection h with h1; injection h1 with hhp h2; injection h2 with hfr hn
              subst hhp; subst hfr; subst hn
              have hkText : k = .text := by cases k <;> simp [freshSymVal] at hf; rfl
              refine ⟨hleR, hltR, ?_⟩
              intro ρ bound s hlocLt hbound htfm
              rcases hmatchR ρ bound s hlocLt hbound (fun q hq => htfm q (List.Mem.tail _ hq)) with ⟨ρ1, hag1, hhp1, hpost1⟩
              refine ⟨ρ1, hag1, hhp1, ?_⟩
              intro q hq sEnd hfrEnd hnotText
              cases hq with
              | head => exact False.elim (hnotText hkText)
              | tail _ hIn => exact hpost1 q hIn sEnd hfrEnd hnotText
            | some fv =>
              rcases fv with ⟨sv, nid2⟩
              simp only [hf] at h
              injection h with h1; injection h1 with hhp h2; injection h2 with hfr hn
              subst hhp; subst hfr; subst hn
              have hfl := freshSymVal_lt hf
              have hle2 : nid1 ≤ nid2 := by rw [hfl.1]; exact Nat.le_succ _
              refine ⟨Nat.le_trans hleR hle2, ?_, ?_⟩
              · intro hlocLt
                have htidLt : tid < nid := hlocLt (pname, some (.thing tid)) (assocGet_mem hloc) (.thing tid) rfl
                obtain ⟨hHpLt, hFrLt⟩ := hltR hlocLt
                refine ⟨?_, ?_⟩
                · intro q hq
                  cases hq with
                  | head => exact ⟨Nat.lt_of_lt_of_le htidLt (Nat.le_trans hleR hle2), hfl.2⟩
                  | tail _ hIn =>
                    exact ⟨Nat.lt_of_lt_of_le (hHpLt q hIn).1 hle2, symValLt_mono hle2 (hHpLt q hIn).2⟩
                · intro q hq
                  cases hq with
                  | head => exact Nat.lt_of_lt_of_le htidLt (Nat.le_trans hleR hle2)
                  | tail _ hIn => exact Nat.lt_of_lt_of_le (hFrLt q hIn) hle2
              · intro ρ bound s hlocLt hbound htfm
                have htidLt : tid < nid := hlocLt (pname, some (.thing tid)) (assocGet_mem hloc) (.thing tid) rfl
                rcases hmatchR ρ bound s hlocLt hbound (fun q hq => htfm q (List.Mem.tail _ hq)) with ⟨ρ1, hag1, hhp1, hpost1⟩
                rcases htfm (pname, fname, k) (List.Mem.head _) with ⟨tidC, vC, hboundC, hfieldC, hkindC⟩
                have hboundTid : assocGet bound pname = some (.thing (ρ.thing tid)) := hbound pname (.thing tid) hloc
                rw [hboundTid] at hboundC
                injection hboundC with hthEq; injection hthEq with htidEq
                rcases assignFresh_sound (ρ := ρ1) hf hkindC with ⟨_, _, hag2, hevF⟩
                let ρ2 := ρ1.assignFresh nid1 vC
                have hag12 : Valuation.agreeLt nid ρ ρ2 := agreeLt_trans hag1 (agreeLt_mono hleR hag2)
                obtain ⟨hHpLt, hFrLt⟩ := hltR hlocLt
                refine ⟨ρ2, hag12, ?_, ?_⟩
                · intro q hq
                  cases hq with
                  | head =>
                    rw [← hag12.2.2 tid htidLt, htidEq, hevF]
                    exact hfieldC
                  | tail _ hIn =>
                    have hqLt := hHpLt q hIn
                    rw [← hag2.2.2 q.1.1 hqLt.1, ← symVal_eval_agreeLt hag2 hqLt.2]
                    exact hhp1 q hIn
                · intro q hq sEnd hfrEnd hnotText
                  cases hq with
                  | head =>
                    rcases hfrEnd (tid, fname, k) (List.Mem.head _) with ⟨vE, hvE, hkE⟩
                    rw [← hag12.2.2 tid htidLt, htidEq] at hvE
                    exact ⟨tidC, vE, by rw [← htidEq]; exact hboundTid, hvE, hkE⟩
                  | tail _ hIn =>
                    have hfr1 : ∀ x ∈ rReqs, ∃ v, sEnd.getField (ρ1.thing x.1) x.2.1 = some v ∧ valKind v = x.2.2 := by
                      intro x hx
                      rcases hfrEnd x (List.Mem.tail _ hx) with ⟨vE, hvE, hkE⟩
                      rw [← hag2.2.2 x.1 (hFrLt x hx)] at hvE
                      exact ⟨vE, hvE, hkE⟩
                    exact hpost1 q hIn sEnd hfr1 hnotText
          | num _ => simp at h
          | bool _ => simp at h
          | text _ => simp at h

theorem buildSymFromSpec_sound {params : List (Name × ValKind)} {tfs : List (Name × Name × ValKind)}
    {globals : List (Name × ValKind)} {sym0 : SymState} {fReqs : List (SymId × Name × ValKind)}
    (hb : buildSymFromSpec params tfs globals = some (sym0, fReqs))
    {s : State} {argVals : List Val} {bound : List (Name × Val)}
    (hpm : ParamsMatch params argVals)
    (hbind : bindParams (params.map Prod.fst) argVals = some bound)
    (htfm : ThingFieldsMatch bound tfs s)
    (hgm : GlobalsMatch globals s) :
    sym0.bounded ∧
    (∀ q ∈ fReqs, q.1 < sym0.nextId) ∧
    ∃ ρ, sym0.matches ρ { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap } ∧
      (∀ p ∈ tfs, ∀ sEnd : State,
        (∀ q ∈ fReqs, ∃ v, sEnd.getField (ρ.thing q.1) q.2.1 = some v ∧ valKind v = q.2.2) →
        p.2.2 ≠ .text →
        ∃ tid v, assocGet bound p.1 = some (.thing tid) ∧ sEnd.getField tid p.2.1 = some v ∧ valKind v = p.2.2) := by
  unfold buildSymFromSpec at hb
  by_cases hbad : !noDupKeys params || !noDupKeys globals
  · simp [hbad] at hb
  · simp only [hbad, Bool.false_eq_true, ↓reduceIte] at hb
    have hndP : noDupKeys params = true := by cases hp : noDupKeys params with | true => rfl | false => simp [hp] at hbad
    have hndG : noDupKeys globals = true := by cases hg : noDupKeys globals with | true => rfl | false => simp [hndP, hg] at hbad
    let pRes := allocParamsSpec params 0
    let gRes := allocGlobalsSpec globals pRes.2
    cases htf : allocThingFieldsSpec pRes.1 tfs gRes.2 with
    | none => simp [pRes, gRes, htf] at hb
    | some tRes =>
      rcases tRes with ⟨hp, fReqs', nid3⟩
      simp only [pRes, gRes, htf] at hb
      injection hb with hpair; injection hpair with hsym0 hfEq
      subst hsym0; subst hfEq
      have hboundEq : bound = (params.map Prod.fst).zip argVals := by
        unfold bindParams at hbind
        simp only [List.length_map, beq_iff_eq] at hbind
        by_cases hlen : params.length = argVals.length
        · simp only [hlen, ↓reduceIte] at hbind; injection hbind with h; exact h.symm
        · simp [hlen] at hbind
      subst hboundEq
      obtain ⟨hleP, hltP, _, hmatchP⟩ := allocParamsSpec_props params 0
      obtain ⟨hleG, hltG, hmatchG⟩ := allocGlobalsSpec_props globals pRes.2
      obtain ⟨hleH, hltH, hmatchH⟩ := allocThingFieldsSpec_props pRes.1 tfs gRes.2 hp fReqs' nid3 htf
      have hlocLt2 : ∀ p ∈ pRes.1, ∀ sv, p.2 = some sv → symValLt gRes.2 sv :=
        fun p hp' sv hsv => symValLt_mono hleG (hltP p hp' sv hsv)
      obtain ⟨hHpLt, hFrLt⟩ := hltH hlocLt2
      let ρ0 : Valuation := ⟨fun _ => 0, fun _ => false, fun _ => ""⟩
      rcases hmatchP ρ0 argVals hndP hpm with ⟨ρ1, _, hloc1, hfalse1⟩
      rcases hmatchG ρ1 s hndG hgm with ⟨ρ2, hag2, hglob2⟩
      have hloc2 : ∀ x sv, assocGet pRes.1 x = some (some sv) →
          assocGet ((params.map Prod.fst).zip argVals) x = some (sv.eval ρ2) := by
        intro x sv hget
        rw [← symVal_eval_agreeLt hag2 (hltP (x, some sv) (assocGet_mem hget) sv rfl)]
        exact hloc1 x (some sv) hget
      rcases hmatchH ρ2 ((params.map Prod.fst).zip argVals) s hlocLt2 hloc2 htfm with ⟨ρ3, hag3, hhp3, hpost3⟩
      have hag23 : Valuation.agreeLt pRes.2 ρ1 ρ3 := agreeLt_trans hag2 (agreeLt_mono hleG hag3)
      refine ⟨?_, hFrLt, ρ3, ?_, hpost3⟩
      · refine ⟨(fun _ h => by cases h), (fun _ h => by cases h), (fun _ h => by cases h),
          (fun _ h => by cases h), (fun _ h => by cases h),
          (fun p hp' => symValLt_mono hleH (hltG p hp')),
          (fun p hp' sv hsv => symValLt_mono (Nat.le_trans hleG hleH) (hltP p hp' sv hsv)),
          hHpLt,
          (fun p hp' => symValLt_mono hleH (hltG p hp')),
          hHpLt,
          (fun _ h => by cases h)⟩
      · refine ⟨(fun _ h => by cases h), (fun _ h => by cases h), (fun _ h => by cases h),
          (fun _ h => by cases h), (fun _ h => by cases h), ?_, ?_, ?_, hhp3, ?_, hhp3, (fun _ h => by cases h)⟩
        · intro x sv hget
          rw [← symVal_eval_agreeLt hag3 (hltG (x, sv) (assocGet_mem hget))]
          exact hglob2 x sv hget
        · intro x opt hget
          cases opt with
          | none => exact hloc1 x none hget
          | some sv =>
            dsimp only
            rw [← symVal_eval_agreeLt hag23 (hltP (x, some sv) (assocGet_mem hget) sv rfl)]
            exact hloc1 x (some sv) hget
        · intro x hfalse _
          exact hfalse1 x hfalse
        · intro x sv hget
          rw [← symVal_eval_agreeLt hag3 (hltG (x, sv) (assocGet_mem hget))]
          exact hglob2 x sv hget

theorem havocCallGlobals_props (mGlobals : List Name) (specGlobals : List (Name × ValKind))
    (gs : List (Name × SymVal)) :
    ∀ nid,
      let r := havocCallGlobals mGlobals specGlobals gs nid
      nid ≤ r.2 ∧
      ((∀ p ∈ gs, symValLt nid p.2) → ∀ q ∈ r.1, symValLt r.2 q.2) ∧
      (∀ (ρ : Valuation) (s s' : State),
        (∀ p ∈ gs, symValLt nid p.2) →
        noDupKeys gs = true →
        (∀ x sv, assocGet gs x = some sv → assocGet s.globals x = some (sv.eval ρ)) →
        (∀ x, ¬ (x ∈ mGlobals) → assocGet s'.globals x = assocGet s.globals x) →
        GlobalsMatch specGlobals s' →
        ∃ ρ', Valuation.agreeLt nid ρ ρ' ∧
          ∀ x sv, assocGet r.1 x = some sv → assocGet s'.globals x = some (sv.eval ρ')) := by
  induction gs with
  | nil =>
    intro nid
    refine ⟨Nat.le_refl _, (fun _ _ h => by cases h), ?_⟩
    intro ρ s s' _ _ _ _ _
    exact ⟨ρ, agreeLt_refl _ _, fun _ _ h => by cases h⟩
  | cons p rest ih =>
    rcases p with ⟨x, sv⟩
    intro nid
    obtain ⟨hleR, hltR, hmatchR⟩ := ih nid
    let r := havocCallGlobals mGlobals specGlobals rest nid
    simp only [havocCallGlobals]
    have hndSplit : ∀ (hnd : noDupKeys ((x, sv) :: rest) = true),
        noDupKeys rest = true ∧ ∀ y v, (y, v) ∈ rest → y ≠ x := by
      intro hnd
      simp only [noDupKeys, Bool.and_eq_true, Bool.not_eq_true'] at hnd
      refine ⟨hnd.2, fun y v hy heq => ?_⟩
      subst heq
      have hany : rest.any (fun q => q.1 == y) = true := List.any_eq_true.mpr ⟨(y, v), hy, beq_self_eq_true y⟩
      rw [hany] at hnd; cases hnd.1
    by_cases hm : mGlobals.contains x
    · simp only [hm, ↓reduceIte]
      cases hsg : assocGet specGlobals x with
      | none =>
        refine ⟨hleR, fun hall => hltR (fun a ha => hall a (List.Mem.tail _ ha)), ?_⟩
        intro ρ s s' hall hnd hget hframe hgm
        rcases hndSplit hnd with ⟨hndR, hneR⟩
        refine hmatchR ρ s s' (fun a ha => hall a (List.Mem.tail _ ha)) hndR ?_ hframe hgm
        intro y w hy
        have hne : x ≠ y := Ne.symm (hneR y w (assocGet_mem hy))
        exact hget y w (by simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hy)
      | some k =>
        dsimp only
        cases hf : freshSymVal k r.2 with
        | none =>
          simp only [r] at hf; dsimp only
          refine ⟨hleR, fun hall => hltR (fun a ha => hall a (List.Mem.tail _ ha)), ?_⟩
          intro ρ s s' hall hnd hget hframe hgm
          rcases hndSplit hnd with ⟨hndR, hneR⟩
          refine hmatchR ρ s s' (fun a ha => hall a (List.Mem.tail _ ha)) hndR ?_ hframe hgm
          intro y w hy
          have hne : x ≠ y := Ne.symm (hneR y w (assocGet_mem hy))
          exact hget y w (by simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hy)
        | some fv =>
          rcases fv with ⟨sv', nid2⟩
          simp only [r] at hf; dsimp only
          have hfl := freshSymVal_lt hf
          have hle2 : r.2 ≤ nid2 := by rw [hfl.1]; exact Nat.le_succ _
          refine ⟨Nat.le_trans hleR hle2, ?_, ?_⟩
          · intro hall q hq
            cases hq with
            | head => exact hfl.2
            | tail _ hIn => exact symValLt_mono hle2 (hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn)
          · intro ρ s s' hall hnd hget hframe hgm
            rcases hndSplit hnd with ⟨hndR, hneR⟩
            have hgetR : ∀ y w, assocGet rest y = some w → assocGet s.globals y = some (w.eval ρ) := by
              intro y w hy
              have hne : x ≠ y := Ne.symm (hneR y w (assocGet_mem hy))
              exact hget y w (by simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hy)
            rcases hmatchR ρ s s' (fun a ha => hall a (List.Mem.tail _ ha)) hndR hgetR hframe hgm with ⟨ρ1, hag1, hgs1⟩
            rcases hgm (x, k) (assocGet_mem hsg) with ⟨vx, hvxGet, hvxKind⟩
            rcases assignFresh_sound (ρ := ρ1) hf hvxKind with ⟨_, _, hag2, hevX⟩
            let ρ2 := ρ1.assignFresh r.2 vx
            refine ⟨ρ2, agreeLt_trans hag1 (agreeLt_mono hleR hag2), ?_⟩
            intro y w hy
            simp only [assocGet] at hy
            by_cases hxy : x == y
            · simp only [hxy, ↓reduceIte] at hy; injection hy with hw; subst hw
              have hxEq : x = y := beq_iff_eq.mp hxy; subst hxEq
              rw [hevX]; exact hvxGet
            · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
              rw [← symVal_eval_agreeLt hag2 (hltR (fun a ha => hall a (List.Mem.tail _ ha)) (y, w) (assocGet_mem hy))]
              exact hgs1 y w hy
    · simp only [hm, Bool.false_eq_true, ↓reduceIte]
      have hNotM : ¬ (x ∈ mGlobals) := fun hc => hm (List.contains_iff_mem.mpr hc)
      refine ⟨hleR, ?_, ?_⟩
      · intro hall q hq
        cases hq with
        | head => exact symValLt_mono hleR (hall (x, sv) (List.Mem.head _))
        | tail _ hIn => exact hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn
      · intro ρ s s' hall hnd hget hframe hgm
        rcases hndSplit hnd with ⟨hndR, hneR⟩
        have hgetR : ∀ y w, assocGet rest y = some w → assocGet s.globals y = some (w.eval ρ) := by
          intro y w hy
          have hne : x ≠ y := Ne.symm (hneR y w (assocGet_mem hy))
          exact hget y w (by simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hy)
        rcases hmatchR ρ s s' (fun a ha => hall a (List.Mem.tail _ ha)) hndR hgetR hframe hgm with ⟨ρ1, hag1, hgs1⟩
        refine ⟨ρ1, hag1, ?_⟩
        intro y w hy
        simp only [assocGet] at hy
        by_cases hxy : x == y
        · simp only [hxy, ↓reduceIte] at hy; injection hy with hw; subst hw
          have hxEq : x = y := beq_iff_eq.mp hxy; subst hxEq
          rw [hframe x hNotM, ← symVal_eval_agreeLt hag1 (hall (x, sv) (List.Mem.head _))]
          exact hget x sv (by simp [assocGet])
        · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
          exact hgs1 y w hy

theorem havocCallHeap_props (createsThing : Bool) (mFields : List Name)
    (specFields : List (SymId × Name × ValKind)) (sym : SymState)
    (hp : List ((SymId × Name) × SymVal)) :
    ∀ nid,
      let r := havocCallHeap createsThing mFields specFields sym hp nid
      nid ≤ r.2 ∧
      ((∀ p ∈ hp, p.1.1 < nid ∧ symValLt nid p.2) → ∀ q ∈ r.1, q.1.1 < r.2 ∧ symValLt r.2 q.2) ∧
      (∀ (ρ : Valuation) (s s' : State),
        sym.matches ρ s →
        (∀ p ∈ hp, p.1.1 < nid ∧ symValLt nid p.2) →
        (∀ p ∈ hp, s.getField (ρ.thing p.1.1) p.1.2 = some (p.2.eval ρ)) →
        (createsThing = false → ∀ tid f, ¬ (f ∈ mFields) → s'.getField tid f = s.getField tid f) →
        (∀ q ∈ specFields, q.2.2 ≠ .text → ∃ v, s'.getField (ρ.thing q.1) q.2.1 = some v ∧ valKind v = q.2.2) →
        ∃ ρ', Valuation.agreeLt nid ρ ρ' ∧
          ∀ p ∈ r.1, s'.getField (ρ'.thing p.1.1) p.1.2 = some (p.2.eval ρ')) := by
  induction hp with
  | nil =>
    intro nid
    refine ⟨Nat.le_refl _, (fun _ _ h => by cases h), ?_⟩
    intro ρ s s' _ _ _ _ _
    exact ⟨ρ, agreeLt_refl _ _, fun _ h => by cases h⟩
  | cons p rest ih =>
    rcases p with ⟨⟨t, f⟩, sv⟩
    intro nid
    obtain ⟨hleR, hltR, hmatchR⟩ := ih nid
    let r := havocCallHeap createsThing mFields specFields sym rest nid
    simp only [havocCallHeap]
    by_cases hm : createsThing || mFields.contains f
    · simp only [hm, ↓reduceIte]
      cases hsf : specFields.find? (fun q => q.2.1 == f && sym.knownEq q.1 t) with
      | none =>
        refine ⟨hleR, fun hall => hltR (fun a ha => hall a (List.Mem.tail _ ha)), ?_⟩
        intro ρ s s' hsymM hall hget hframe hsfM
        exact hmatchR ρ s s' hsymM (fun a ha => hall a (List.Mem.tail _ ha)) (fun a ha => hget a (List.Mem.tail _ ha)) hframe hsfM
      | some sp =>
        rcases sp with ⟨ts, fs, k⟩
        dsimp only
        cases hf : freshSymVal k r.2 with
        | none =>
          simp only [r] at hf; dsimp only
          refine ⟨hleR, fun hall => hltR (fun a ha => hall a (List.Mem.tail _ ha)), ?_⟩
          intro ρ s s' hsymM hall hget hframe hsfM
          exact hmatchR ρ s s' hsymM (fun a ha => hall a (List.Mem.tail _ ha)) (fun a ha => hget a (List.Mem.tail _ ha)) hframe hsfM
        | some fv =>
          rcases fv with ⟨sv', nid2⟩
          simp only [r] at hf; dsimp only
          have hfl := freshSymVal_lt hf
          have hle2 : r.2 ≤ nid2 := by rw [hfl.1]; exact Nat.le_succ _
          have hNotText : k ≠ .text := by intro hc; rw [hc] at hf; simp [freshSymVal] at hf
          refine ⟨Nat.le_trans hleR hle2, ?_, ?_⟩
          · intro hall q hq
            cases hq with
            | head => exact ⟨Nat.lt_of_lt_of_le (hall ((t, f), sv) (List.Mem.head _)).1 (Nat.le_trans hleR hle2), hfl.2⟩
            | tail _ hIn =>
              have hqR := hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn
              exact ⟨Nat.lt_of_lt_of_le hqR.1 hle2, symValLt_mono hle2 hqR.2⟩
          · intro ρ s s' hsymM hall hget hframe hsfM
            rcases hmatchR ρ s s' hsymM (fun a ha => hall a (List.Mem.tail _ ha))
              (fun a ha => hget a (List.Mem.tail _ ha)) hframe hsfM with ⟨ρ1, hag1, hhp1⟩
            have hspMem := List.mem_of_find?_eq_some hsf
            have hspPred := List.find?_some hsf
            simp only [Bool.and_eq_true, beq_iff_eq] at hspPred
            rcases hsfM (ts, fs, k) hspMem hNotText with ⟨vf, hvfGet, hvfKind⟩
            have htsEq : ρ.thing ts = ρ.thing t := knownEq_sound hsymM hspPred.2
            rw [htsEq, hspPred.1] at hvfGet
            rcases assignFresh_sound (ρ := ρ1) hf hvfKind with ⟨_, _, hag2, hevF⟩
            let ρ2 := ρ1.assignFresh r.2 vf
            have hag12 : Valuation.agreeLt nid ρ ρ2 := agreeLt_trans hag1 (agreeLt_mono hleR hag2)
            refine ⟨ρ2, hag12, ?_⟩
            intro q hq
            cases hq with
            | head =>
              rw [← hag12.2.2 t (hall ((t, f), sv) (List.Mem.head _)).1, hevF]
              exact hvfGet
            | tail _ hIn =>
              have hqR := hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn
              rw [← hag2.2.2 q.1.1 hqR.1, ← symVal_eval_agreeLt hag2 hqR.2]
              exact hhp1 q hIn
    · simp only [hm, Bool.false_eq_true, ↓reduceIte]
      have hcrF : createsThing = false := by cases createsThing with | false => rfl | true => simp at hm
      have hNotF : ¬ (f ∈ mFields) := by
        intro hc; have : mFields.contains f = true := List.contains_iff_mem.mpr hc
        rw [hcrF, this] at hm; simp at hm
      refine ⟨hleR, ?_, ?_⟩
      · intro hall q hq
        cases hq with
        | head =>
          have h0 := hall ((t, f), sv) (List.Mem.head _)
          exact ⟨Nat.lt_of_lt_of_le h0.1 hleR, symValLt_mono hleR h0.2⟩
        | tail _ hIn => exact hltR (fun a ha => hall a (List.Mem.tail _ ha)) q hIn
      · intro ρ s s' hsymM hall hget hframe hsfM
        rcases hmatchR ρ s s' hsymM (fun a ha => hall a (List.Mem.tail _ ha))
          (fun a ha => hget a (List.Mem.tail _ ha)) hframe hsfM with ⟨ρ1, hag1, hhp1⟩
        refine ⟨ρ1, hag1, ?_⟩
        intro q hq
        cases hq with
        | head =>
          have h0 := hall ((t, f), sv) (List.Mem.head _)
          rw [← hag1.2.2 t h0.1, ← symVal_eval_agreeLt hag1 h0.2, hframe hcrF (ρ.thing t) f hNotF]
          exact hget ((t, f), sv) (List.Mem.head _)
        | tail _ hIn => exact hhp1 q hIn

theorem havocCallLocals_props (mLocals : List Name) (ls : List (Name × Option SymVal)) :
    (∀ q ∈ havocCallLocals mLocals ls, ∀ sv, q.2 = some sv → (q.1, some sv) ∈ ls) ∧
    (∀ x, assocHas (havocCallLocals mLocals ls) x = assocHas ls x) ∧
    (∀ (ρ : Valuation) (s s' : State),
      noDupKeys ls = true →
      (∀ x opt, assocGet ls x = some opt →
        match opt with
        | some sv => assocGet s.locals x = some (sv.eval ρ)
        | none => assocHas s.locals x = true) →
      (∀ x, ¬ (x ∈ mLocals) → assocGet s'.locals x = assocGet s.locals x) →
      (∀ x, assocHas s.locals x = true → assocHas s'.locals x = true) →
      ∀ x opt, assocGet (havocCallLocals mLocals ls) x = some opt →
        match opt with
        | some sv => assocGet s'.locals x = some (sv.eval ρ)
        | none => assocHas s'.locals x = true) := by
  induction ls with
  | nil =>
    exact ⟨(fun _ h => by cases h), (fun _ => rfl), (fun _ _ _ _ _ _ _ _ _ h => by cases h)⟩
  | cons p rest ih =>
    rcases p with ⟨x, opt⟩
    obtain ⟨hmemR, hhasR, hmatchR⟩ := ih
    simp only [havocCallLocals]
    have hndSplit : ∀ (hnd : noDupKeys ((x, opt) :: rest) = true),
        noDupKeys rest = true ∧ ∀ y o, (y, o) ∈ rest → y ≠ x := by
      intro hnd
      simp only [noDupKeys, Bool.and_eq_true, Bool.not_eq_true'] at hnd
      refine ⟨hnd.2, fun y o hy heq => ?_⟩
      subst heq
      have hany : rest.any (fun q => q.1 == y) = true := List.any_eq_true.mpr ⟨(y, o), hy, beq_self_eq_true y⟩
      rw [hany] at hnd; cases hnd.1
    by_cases hm : mLocals.contains x
    · simp only [hm, ↓reduceIte]
      refine ⟨?_, ?_, ?_⟩
      · intro q hq sv hsv
        cases hq with
        | head => cases hsv
        | tail _ hIn => exact List.Mem.tail _ (hmemR q hIn sv hsv)
      · intro y
        unfold assocHas assocGet
        by_cases hxy : x == y
        · simp [hxy]
        · simp only [hxy, Bool.false_eq_true, ↓reduceIte]; exact hhasR y
      · intro ρ s s' hnd hget hframe hpres y o hy
        rcases hndSplit hnd with ⟨hndR, hneR⟩
        simp only [assocGet] at hy
        by_cases hxy : x == y
        · simp only [hxy, ↓reduceIte] at hy; injection hy with ho; subst ho
          have hxEq : x = y := beq_iff_eq.mp hxy; subst hxEq
          cases opt with
          | none => exact hpres x (hget x none (by simp [assocGet]))
          | some sv => exact hpres x ((assocHas_true_iff _ _).mpr ⟨sv.eval ρ, hget x (some sv) (by simp [assocGet])⟩)
        · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
          have hgetR : ∀ z oz, assocGet rest z = some oz →
              match oz with | some w => assocGet s.locals z = some (w.eval ρ) | none => assocHas s.locals z = true := by
            intro z oz hz
            have hne : x ≠ z := Ne.symm (hneR z oz (assocGet_mem hz))
            exact hget z oz (by simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hz)
          exact hmatchR ρ s s' hndR hgetR hframe hpres y o hy
    · simp only [hm, Bool.false_eq_true, ↓reduceIte]
      have hNotM : ¬ (x ∈ mLocals) := fun hc => hm (List.contains_iff_mem.mpr hc)
      refine ⟨?_, ?_, ?_⟩
      · intro q hq sv hsv
        cases hq with
        | head => dsimp only at hsv ⊢; rw [← hsv]; exact List.Mem.head _
        | tail _ hIn => exact List.Mem.tail _ (hmemR q hIn sv hsv)
      · intro y
        unfold assocHas assocGet
        by_cases hxy : x == y
        · simp [hxy]
        · simp only [hxy, Bool.false_eq_true, ↓reduceIte]; exact hhasR y
      · intro ρ s s' hnd hget hframe hpres y o hy
        rcases hndSplit hnd with ⟨hndR, hneR⟩
        simp only [assocGet] at hy
        by_cases hxy : x == y
        · simp only [hxy, ↓reduceIte] at hy; injection hy with ho; subst ho
          have hxEq : x = y := beq_iff_eq.mp hxy; subst hxEq
          cases opt with
          | none =>
            have hh := hget x none (by simp [assocGet])
            unfold assocHas at hh ⊢
            rw [hframe x hNotM]; exact hh
          | some sv =>
            dsimp only
            rw [hframe x hNotM]
            exact hget x (some sv) (by simp [assocGet])
        · simp only [hxy, Bool.false_eq_true, ↓reduceIte] at hy
          have hgetR : ∀ z oz, assocGet rest z = some oz →
              match oz with | some w => assocGet s.locals z = some (w.eval ρ) | none => assocHas s.locals z = true := by
            intro z oz hz
            have hne : x ≠ z := Ne.symm (hneR z oz (assocGet_mem hz))
            exact hget z oz (by simp only [assocGet, beq_false_of_ne hne, Bool.false_eq_true, ↓reduceIte]; exact hz)
          exact hmatchR ρ s s' hndR hgetR hframe hpres y o hy

theorem checkCallArgsSpec_sound {ρ : Valuation} {params : List (Name × ValKind)}
    {argVals : List SymVal} (h : checkCallArgsSpec params argVals = true) :
    ParamsMatch params (argVals.map (SymVal.eval ρ)) := by
  unfold checkCallArgsSpec at h
  simp only [Bool.and_eq_true, beq_iff_eq, List.all_eq_true] at h
  rcases h with ⟨hlen, hall⟩
  refine ⟨by simp [hlen], ?_⟩
  intro i hi
  have hmem : (params[i]'hi, argVals[i]'(hlen ▸ hi)) ∈ params.zip argVals := by
    rw [List.mem_iff_getElem]
    exact ⟨i, by simp [hlen]; omega, by simp⟩
  have hk := hall _ hmem
  simp only [List.getElem_map, symVal_eval_kind]
  exact (valKind_beq_iff _ _).mp hk

theorem checkCallGlobals_sound {ρ : Valuation} {sym : SymState} {s : State}
    {gs : List (Name × ValKind)} (hm : sym.matches ρ s) (h : checkCallGlobals sym gs = true) :
    GlobalsMatch gs s := by
  unfold checkCallGlobals at h
  simp only [List.all_eq_true] at h
  intro ⟨x, k⟩ hmem
  have h1 := h (x, k) hmem
  cases hg : assocGet sym.globals x with
  | none => simp [hg] at h1
  | some sv =>
    simp only [hg] at h1
    exact ⟨sv.eval ρ, hm.2.2.2.2.2.1 x sv hg, by rw [symVal_eval_kind, (valKind_beq_iff _ _).mp h1]⟩

theorem assocGet_zip_eval {ρ : Valuation} :
    ∀ (ps : List Name) (svs : List SymVal) (x : Name),
      ps.length = svs.length →
      (∀ sv, assocGet ((ps.zip svs).map (fun (k, v) => (k, some v))) x = some (some sv) →
        assocGet (ps.zip (svs.map (SymVal.eval ρ))) x = some (sv.eval ρ)) ∧
      (assocHas ((ps.zip svs).map (fun (k, v) => (k, some v))) x = false →
        assocHas (ps.zip (svs.map (SymVal.eval ρ))) x = false) := by
  intro ps
  induction ps with
  | nil =>
    intro svs x _
    exact ⟨(fun _ h => by cases h), (fun _ => rfl)⟩
  | cons p rest ih =>
    intro svs x hlen
    cases svs with
    | nil => simp at hlen
    | cons sv svRest =>
      obtain ⟨ihG, ihF⟩ := ih svRest x (by simp at hlen; omega)
      refine ⟨?_, ?_⟩
      · intro w hw
        simp only [List.zip_cons_cons, List.map, assocGet] at hw ⊢
        by_cases hpx : p == x
        · simp only [hpx, ↓reduceIte] at hw ⊢; injection hw with h1; injection h1 with h2; subst h2; rfl
        · simp only [hpx, Bool.false_eq_true, ↓reduceIte] at hw ⊢; exact ihG w hw
      · intro hf
        rw [assocHas_false_iff] at hf ⊢
        simp only [List.zip_cons_cons, List.map, assocGet] at hf ⊢
        by_cases hpx : p == x
        · simp [hpx] at hf
        · simp only [hpx, Bool.false_eq_true, ↓reduceIte] at hf ⊢
          exact (assocHas_false_iff _ _).mp (ihF ((assocHas_false_iff _ _).mpr hf))

theorem noDupKeys_zip_some {ps : List (Name × ValKind)} {svs : List SymVal}
    (hnd : noDupKeys ps = true) (hlen : ps.length = svs.length) :
    noDupKeys (((ps.map Prod.fst).zip svs).map (fun (k, v) => (k, some v))) = true := by
  induction ps generalizing svs with
  | nil => rfl
  | cons p rest ih =>
    rcases p with ⟨x, k⟩
    cases svs with
    | nil => simp at hlen
    | cons sv svRest =>
      simp only [noDupKeys, Bool.and_eq_true, Bool.not_eq_true'] at hnd
      simp only [List.map, List.zip_cons_cons, noDupKeys, Bool.and_eq_true, Bool.not_eq_true']
      refine ⟨?_, ih hnd.2 (by simp at hlen; omega)⟩
      cases hany : (((rest.map Prod.fst).zip svRest).map (fun (k, v) => (k, some v))).any (fun q => q.1 == x) with
      | false => rfl
      | true =>
        rcases List.any_eq_true.mp hany with ⟨⟨k2, v2⟩, hIn, hk2⟩
        rcases List.mem_map.mp hIn with ⟨⟨k3, v3⟩, hIn3, heq3⟩
        injection heq3 with hk3 _; subst hk3
        have hmemFst : k3 ∈ rest.map Prod.fst := (List.of_mem_zip hIn3).1
        rcases List.mem_map.mp hmemFst with ⟨q, hq, rfl⟩
        have hcontra : rest.any (fun p => p.1 == x) = true := List.any_eq_true.mpr ⟨q, hq, hk2⟩
        rw [hcontra] at hnd; cases hnd.1

theorem checkCallThingFields_sound {ρ : Valuation} {sym : SymState} {s : State}
    {ps : List Name} {argVals : List SymVal}
    (hm : sym.matches ρ s) (hlen : ps.length = argVals.length) :
    ∀ tfs callFields,
      checkCallThingFields sym ((ps.zip argVals).map (fun (k, v) => (k, some v))) tfs = some callFields →
      ThingFieldsMatch (ps.zip (argVals.map (SymVal.eval ρ))) tfs s ∧
      (∀ q ∈ callFields, q.2.2 ≠ .text →
        ∃ pname, (pname, q.2.1, q.2.2) ∈ tfs ∧ assocGet (ps.zip (argVals.map (SymVal.eval ρ))) pname = some (.thing (ρ.thing q.1))) := by
  intro tfs
  induction tfs with
  | nil =>
    intro cf h
    simp only [checkCallThingFields] at h; injection h with hcf; subst hcf
    exact ⟨(fun _ h => by cases h), (fun _ h => by cases h)⟩
  | cons p rest ih =>
    rcases p with ⟨pname, fname, k⟩
    intro cf h
    simp only [checkCallThingFields] at h
    cases hr : checkCallThingFields sym ((ps.zip argVals).map (fun (k, v) => (k, some v))) rest with
    | none => simp [hr] at h
    | some r =>
      simp only [hr] at h
      obtain ⟨hTfmR, hCfR⟩ := ih r hr
      cases hloc : assocGet ((ps.zip argVals).map (fun (k, v) => (k, some v))) pname with
      | none => simp [hloc] at h
      | some opt =>
        simp only [hloc] at h
        cases opt with
        | none => simp at h
        | some lsv =>
          cases lsv with
          | thing tid =>
            simp only at h
            cases hgf : sym.getField tid fname with
            | none => simp [hgf] at h
            | some sv =>
              simp only [hgf] at h
              by_cases hk : sv.kind == k
              · simp only [hk, ↓reduceIte] at h; injection h with hcf; subst hcf
                have hkEq := (valKind_beq_iff _ _).mp hk
                have hBound : assocGet (ps.zip (argVals.map (SymVal.eval ρ))) pname = some (.thing (ρ.thing tid)) :=
                  (assocGet_zip_eval ps argVals pname hlen).1 (.thing tid) hloc
                refine ⟨?_, ?_⟩
                · intro q hq
                  cases hq with
                  | head => exact ⟨ρ.thing tid, sv.eval ρ, hBound, symGetField_sound hm hgf, by rw [symVal_eval_kind, hkEq]⟩
                  | tail _ hIn => exact hTfmR q hIn
                · intro q hq hnt
                  cases hq with
                  | head => exact ⟨pname, List.Mem.head _, hBound⟩
                  | tail _ hIn =>
                    rcases hCfR q hIn hnt with ⟨pn, hmem, hbnd⟩
                    exact ⟨pn, List.Mem.tail _ hmem, hbnd⟩
              · simp [hk] at h
          | num _ => simp at h
          | bool _ => simp at h
          | text _ => simp at h

theorem checkCallThingFields_lt {sym : SymState} {boundLocals : List (Name × Option SymVal)} {nid : SymId}
    (hb : ∀ p ∈ boundLocals, ∀ sv, p.2 = some sv → symValLt nid sv) :
    ∀ tfs callFields, checkCallThingFields sym boundLocals tfs = some callFields →
      ∀ q ∈ callFields, q.1 < nid := by
  intro tfs
  induction tfs with
  | nil =>
    intro cf h q hq; simp [checkCallThingFields] at h; subst h; cases hq
  | cons p rest ih =>
    rcases p with ⟨pname, fname, k⟩
    intro cf h q hq
    simp only [checkCallThingFields] at h
    cases hr : checkCallThingFields sym boundLocals rest with
    | none => simp [hr] at h
    | some r =>
      simp only [hr] at h
      cases hgl : assocGet boundLocals pname with
      | none => simp [hgl] at h
      | some opt =>
        simp only [hgl] at h
        cases opt with
        | none => simp at h
        | some lsv =>
          cases lsv with
          | thing tid =>
            simp only at h
            cases hgf : sym.getField tid fname with
            | none => simp [hgf] at h
            | some sv =>
              simp only [hgf] at h
              by_cases hk : sv.kind == k
              · simp only [hk, ↓reduceIte] at h; injection h with hcf; subst hcf
                cases hq with
                | head => exact hb (pname, some (.thing tid)) (assocGet_mem hgl) (.thing tid) rfl
                | tail _ hIn => exact ih r hr q hIn
              · simp [hk] at h
          | num _ => simp at h
          | bool _ => simp at h
          | text _ => simp at h

theorem allocInitThings_sound (things : List (ThingId × List (Name × ValKind))) :
    ∀ sym sym',
      allocInitThings things sym = some sym' →
      sym.bounded →
      (∀ (ρ : Valuation) (s : State), sym.matches ρ s →
        (∀ p ∈ things, ∀ f ∈ p.2, ∃ v, s.getField p.1 f.1 = some v ∧ valKind v = f.2) →
        sym'.bounded ∧ sym.nextId ≤ sym'.nextId ∧ ∃ ρ', Valuation.agreeLt sym.nextId ρ ρ' ∧ sym'.matches ρ' s) := by
  induction things with
  | nil =>
    intro sym sym' h hb ρ s hm _
    simp only [allocInitThings] at h; injection h with heq; subst heq
    exact ⟨hb, Nat.le_refl _, ρ, agreeLt_refl _ _, hm⟩
  | cons p rest ih =>
    rcases p with ⟨tid, fs⟩
    intro sym sym' h hb ρ s hm hinit
    simp only [allocInitThings] at h
    cases hr : allocInitThings rest sym with
    | none => simp [hr] at h
    | some sym1 =>
      simp only [hr] at h
      by_cases hnd : !noDupKeys fs
      · simp [hnd] at h
      · simp only [hnd, Bool.false_eq_true, ↓reduceIte] at h
        injection h with hsym'; subst hsym'
        obtain ⟨hb1, hle1, ρ1, hag1, hm1⟩ := ih sym sym1 hr hb ρ s hm (fun q hq => hinit q (List.Mem.tail _ hq))
        obtain ⟨ρ2, hag2, hb2, hle2, htidLt2, hm2, hρt2⟩ := ensureNamedThing_sound (tid := tid) hb1 hm1
        let tSym := (sym1.ensureNamedThing tid).1
        let sym2 := (sym1.ensureNamedThing tid).2
        have hgo : ∀ (flist : List (Name × ValKind)) (nid : SymId),
            let res := allocInitThings.goFields tSym flist nid
            nid ≤ res.2 ∧
            (tSym < nid → ∀ q ∈ res.1, q.1.1 < res.2 ∧ symValLt res.2 q.2) ∧
            (∀ (ρa : Valuation), tSym < nid → ρa.thing tSym = tid →
              (∀ f ∈ flist, ∃ v, s.getField tid f.1 = some v ∧ valKind v = f.2) →
              ∃ ρb, Valuation.agreeLt nid ρa ρb ∧
                ∀ q ∈ res.1, s.getField (ρb.thing q.1.1) q.1.2 = some (q.2.eval ρb)) := by
          intro flist
          induction flist with
          | nil =>
            intro nid
            exact ⟨Nat.le_refl _, (fun _ _ h => by cases h),
              (fun ρa _ _ _ => ⟨ρa, agreeLt_refl _ _, fun _ h => by cases h⟩)⟩
          | cons fp frest ihf =>
            rcases fp with ⟨fn, fk⟩
            intro nid
            obtain ⟨hleF, hltF, hmatchF⟩ := ihf nid
            let rf := allocInitThings.goFields tSym frest nid
            simp only [allocInitThings.goFields]
            cases hfr : freshSymVal fk rf.2 with
            | none =>
              refine ⟨hleF, hltF, ?_⟩
              intro ρa htLt hρt hfsM
              exact hmatchF ρa htLt hρt (fun q hq => hfsM q (List.Mem.tail _ hq))
            | some fv =>
              rcases fv with ⟨sv, nid2⟩
              have hfl := freshSymVal_lt hfr
              have hle2' : rf.2 ≤ nid2 := by rw [hfl.1]; exact Nat.le_succ _
              refine ⟨Nat.le_trans hleF hle2', ?_, ?_⟩
              · intro htLt q hq
                cases hq with
                | head => exact ⟨Nat.lt_of_lt_of_le htLt (Nat.le_trans hleF hle2'), hfl.2⟩
                | tail _ hIn =>
                  have hqF := hltF htLt q hIn
                  exact ⟨Nat.lt_of_lt_of_le hqF.1 hle2', symValLt_mono hle2' hqF.2⟩
              · intro ρa htLt hρt hfsM
                rcases hmatchF ρa htLt hρt (fun q hq => hfsM q (List.Mem.tail _ hq)) with ⟨ρb, hagb, hfb⟩
                rcases hfsM (fn, fk) (List.Mem.head _) with ⟨vf, hvfGet, hvfKind⟩
                rcases assignFresh_sound (ρ := ρb) hfr hvfKind with ⟨_, _, hagc, hevF⟩
                let ρc := ρb.assignFresh rf.2 vf
                have hagbc : Valuation.agreeLt nid ρa ρc := agreeLt_trans hagb (agreeLt_mono hleF hagc)
                refine ⟨ρc, hagbc, ?_⟩
                intro q hq
                cases hq with
                | head =>
                  rw [← hagbc.2.2 tSym htLt, hρt, hevF]
                  exact hvfGet
                | tail _ hIn =>
                  have hqF := hltF htLt q hIn
                  rw [← hagc.2.2 q.1.1 hqF.1, ← symVal_eval_agreeLt hagc hqF.2]
                  exact hfb q hIn
        obtain ⟨hleG, hltG, hmatchG⟩ := hgo fs sym2.nextId
        rcases hmatchG ρ2 htidLt2 hρt2 (hinit (tid, fs) (List.Mem.head _)) with ⟨ρ3, hag3, hhp3⟩
        have hm3 : sym2.matches ρ3 s := matches_of_agreeLt hb2 hm2 hag3
        have hbm := bumpNextId_bounded (n := (allocInitThings.goFields tSym fs sym2.nextId).2) hb2
        have hmax : max sym2.nextId (allocInitThings.goFields tSym fs sym2.nextId).2 = (allocInitThings.goFields tSym fs sym2.nextId).2 :=
          Nat.max_eq_right hleG
        have hb2' : ({ sym2 with nextId := (allocInitThings.goFields tSym fs sym2.nextId).2 } : SymState).bounded := by
          have := hbm.1; unfold SymState.bumpNextId at this; rw [hmax] at this; exact this
        refine ⟨?_, Nat.le_trans hle1 (Nat.le_trans hle2 hleG), ρ3, agreeLt_trans hag1 (agreeLt_mono hle1 (agreeLt_trans hag2 (agreeLt_mono hle2 hag3))), ?_⟩
        · refine ⟨hb2'.1, hb2'.2.1, hb2'.2.2.1, hb2'.2.2.2.1, hb2'.2.2.2.2.1, hb2'.2.2.2.2.2.1, hb2'.2.2.2.2.2.2.1, ?_,
            hb2'.2.2.2.2.2.2.2.2⟩
          intro q hq
          cases List.mem_append.mp hq with
          | inl h1 => exact hltG htidLt2 q h1
          | inr h2 => exact hb2'.2.2.2.2.2.2.2.1 q h2
        · refine ⟨hm3.1, hm3.2.1, hm3.2.2.1, hm3.2.2.2.1, hm3.2.2.2.2.1, hm3.2.2.2.2.2.1, hm3.2.2.2.2.2.2.1,
            hm3.2.2.2.2.2.2.2.1, ?_, hm3.2.2.2.2.2.2.2.2.2⟩
          intro q hq
          cases List.mem_append.mp hq with
          | inl h1 => exact hhp3 q h1
          | inr h2 => exact hm3.2.2.2.2.2.2.2.2.1 q h2

theorem buildSymFromInit_sound {init : InitSpec} {sym0 : SymState}
    (hb : buildSymFromInit init = some sym0) {s : State} (him : InitMatches init s) :
    sym0.bounded ∧ ∃ ρ, sym0.matches ρ s := by
  unfold buildSymFromInit at hb
  by_cases hnd : !noDupKeys init.globals
  · simp [hnd] at hb
  · simp only [hnd, Bool.false_eq_true, ↓reduceIte] at hb
    have hndG : noDupKeys init.globals = true := by cases h : noDupKeys init.globals with | true => rfl | false => simp [h] at hnd
    let gRes := allocGlobalsSpec init.globals 0
    obtain ⟨_, hltG, hmatchG⟩ := allocGlobalsSpec_props init.globals 0
    let ρ0 : Valuation := ⟨fun _ => 0, fun _ => false, fun _ => ""⟩
    rcases hmatchG ρ0 s hndG him.2.1 with ⟨ρ1, _, hglob1⟩
    let symG : SymState := { SymState.empty with globals := gRes.1, nextId := gRes.2 }
    have hbG : symG.bounded :=
      ⟨(fun _ h => by cases h), (fun _ h => by cases h), (fun _ h => by cases h),
       (fun _ h => by cases h), (fun _ h => by cases h), hltG,
       (fun _ h => by cases h), (fun _ h => by cases h), (fun _ h => by cases h),
       (fun _ h => by cases h), (fun _ h => by cases h)⟩
    have hmG : symG.matches ρ1 s :=
      ⟨(fun _ h => by cases h), (fun _ h => by cases h), (fun _ h => by cases h),
       (fun _ h => by cases h), (fun _ h => by cases h), hglob1,
       (fun _ _ h => by cases h), (fun x _ _ => by rw [him.1]; rfl),
       (fun _ h => by cases h), (fun _ _ h => by cases h), (fun _ h => by cases h), (fun _ h => by cases h)⟩
    obtain ⟨hbFin, _, ρFin, _, hmFin⟩ := allocInitThings_sound init.things symG sym0 hb hbG ρ1 s hmG him.2.2
    exact ⟨hbFin, ρFin, hmFin⟩

def PostSafe (env : Env) (ρ0 : Valuation) (po : PostObl) (res : ExecResult) : Prop :=
  ∀ rv, res.status = .returned rv →
    (po.returnsValue = true → rv ≠ none →
      let sEnd := { res.state with answer := rv }
      ObligationHolds env ⟨po.post, sEnd⟩ ∧
      GlobalsMatch po.reqGlobals sEnd ∧
      (∀ q ∈ po.reqFields, ∃ v, sEnd.getField (ρ0.thing q.1) q.2.1 = some v ∧ valKind v = q.2.2) ∧
      (∀ v, rv = some v → ∃ rk, po.returnKind = some rk ∧ valKind v = rk)) ∧
    (po.returnsValue = false →
      rv = none ∧
      let sEnd := { res.state with answer := none }
      ObligationHolds env ⟨po.post, sEnd⟩ ∧
      GlobalsMatch po.reqGlobals sEnd ∧
      (∀ q ∈ po.reqFields, ∃ v, sEnd.getField (ρ0.thing q.1) q.2.1 = some v ∧ valKind v = q.2.2))

def PostSafeOpt (env : Env) (ρ0 : Valuation) : Option PostObl → ExecResult → Prop
  | none, _ => True
  | some po, res => PostSafe env ρ0 po res

def PostBounded (n : SymId) : Option PostObl → Prop
  | none => True
  | some po => ∀ q ∈ po.reqFields, q.1 < n

theorem postBounded_mono {n m : SymId} {postOpt : Option PostObl} (hle : n ≤ m)
    (h : PostBounded n postOpt) : PostBounded m postOpt := by
  cases postOpt with
  | none => trivial
  | some po => intro q hq; exact Nat.lt_of_lt_of_le (h q hq) hle

theorem postSafeOpt_agreeLt {env : Env} {n : SymId} {ρ1 ρ2 : Valuation} {postOpt : Option PostObl} {res : ExecResult}
    (hb : PostBounded n postOpt) (hag : Valuation.agreeLt n ρ1 ρ2)
    (hs : PostSafeOpt env ρ2 postOpt res) : PostSafeOpt env ρ1 postOpt res := by
  cases postOpt with
  | none => trivial
  | some po =>
    intro rv h1
    rcases hs rv h1 with ⟨hT, hF⟩
    refine ⟨?_, ?_⟩
    · intro hrv hne
      rcases hT hrv hne with ⟨hO, hG, hFl, hK⟩
      refine ⟨hO, hG, (fun q hq => by rw [hag.2.2 q.1 (hb q hq)]; exact hFl q hq), hK⟩
    · intro hrv
      rcases hF hrv with ⟨hnone, hO, hG, hFl⟩
      refine ⟨hnone, hO, hG, fun q hq => ?_⟩
      rw [hag.2.2 q.1 (hb q hq)]; exact hFl q hq

theorem postSafeOpt_of_nonReturn {env : Env} {ρ0 : Valuation} {postOpt : Option PostObl} {res : ExecResult}
    (h : ∀ rv, res.status ≠ .returned rv) : PostSafeOpt env ρ0 postOpt res := by
  cases postOpt with
  | none => trivial
  | some po => intro rv hret; exact False.elim (h rv hret)

theorem postSafeOpt_with_obls {env : Env} {ρ0 : Valuation} {postOpt : Option PostObl}
    {st : StmtStatus} {s : State} {obls1 obls2 : List Obligation}
    (h : PostSafeOpt env ρ0 postOpt ⟨st, s, obls1⟩) : PostSafeOpt env ρ0 postOpt ⟨st, s, obls2⟩ := by
  cases postOpt with
  | none => trivial
  | some po => exact h

theorem symAssumeExpr_sound_or_keep {env : Env} {pool : CertPool} {ρ : Valuation}
    {sym : SymState} {s : State} {cond : Expr}
    (hb : sym.bounded) (hm : sym.matches ρ s)
    (hHolds : ObligationHolds env ⟨cond, s⟩) :
    let postStates := match symAssumeExpr pool true sym cond with | some ps => ps | none => [sym]
    ∃ sp ∈ postStates, ∃ ρ',
      Valuation.agreeLt sym.nextId ρ ρ' ∧
      sp.bounded ∧ sym.nextId ≤ sp.nextId ∧ sp.matches ρ' s := by
  cases hass : symAssumeExpr pool true sym cond with
  | none =>
    exact ⟨sym, List.Mem.head _, ρ, agreeLt_refl _ _, hb, Nat.le_refl _, hm⟩
  | some ps =>
    rcases hHolds.1 with ⟨f, hev⟩
    exact symAssumeExpr_sound hb hm hass hev

def applyRetVar (sBack0 : State) (retVarOpt : Option Name) (retConcrete : Option Val) (isLet inCall : Bool) : State :=
  match retVarOpt, retConcrete with
  | some x, some v => sBack0.setVar x v isLet inCall
  | _, _ => sBack0

theorem symCheckEnv_sound_all (env : Env) (specs : EnvSpec) (pool : CertPool)
    (hEnv : symCheckEnv env specs pool = true) (fuel : Nat) :
    (∀ e sym ρ s outs, sym.bounded → sym.matches ρ s →
      symEvalExpr env specs pool sym e = some outs →
      match evalExpr env fuel e s with
      | .outOfFuel => True
      | .preFailed _ => False
      | .runtimeFail obls => ∀ o ∈ obls, ObligationHolds env o
      | .ok v obls =>
        (∀ o ∈ obls, ObligationHolds env o) ∧
        ∃ sv sym', (sv, sym') ∈ outs ∧ ∃ ρ',
          Valuation.agreeLt sym.nextId ρ ρ' ∧
          sym'.bounded ∧ sym.nextId ≤ sym'.nextId ∧
          symValLt sym'.nextId sv ∧
          sym'.matches ρ' s ∧ sv.eval ρ' = v) ∧
    (∀ es sym ρ s outs, sym.bounded → sym.matches ρ s →
      symEvalExprList env specs pool es sym = some outs →
      match evalExprList env fuel es s with
      | .outOfFuel => True
      | .preFailed _ => False
      | .runtimeFail obls => ∀ o ∈ obls, ObligationHolds env o
      | .ok vs obls =>
        (∀ o ∈ obls, ObligationHolds env o) ∧
        ∃ svs sym', (svs, sym') ∈ outs ∧ ∃ ρ',
          Valuation.agreeLt sym.nextId ρ ρ' ∧
          sym'.bounded ∧ sym.nextId ≤ sym'.nextId ∧
          (∀ sv ∈ svs, symValLt sym'.nextId sv) ∧
          sym'.matches ρ' s ∧ svs.map (SymVal.eval ρ') = vs) ∧
    (∀ fs sym ρ s outs, sym.bounded → sym.matches ρ s →
      symEvalFields env specs pool fs sym = some outs →
      match evalFields env fuel fs s with
      | .outOfFuel => True
      | .preFailed _ => False
      | .runtimeFail obls => ∀ o ∈ obls, ObligationHolds env o
      | .ok kvs obls =>
        (∀ o ∈ obls, ObligationHolds env o) ∧
        ∃ skvs sym', (skvs, sym') ∈ outs ∧ ∃ ρ',
          Valuation.agreeLt sym.nextId ρ ρ' ∧
          sym'.bounded ∧ sym.nextId ≤ sym'.nextId ∧
          (∀ p ∈ skvs, symValLt sym'.nextId p.2) ∧
          sym'.matches ρ' s ∧ skvs.map (fun (k, v) => (k, v.eval ρ')) = kvs) ∧
    (∀ inCall postOpt n invOpt body sym ρ s outs res,
      sym.bounded → sym.matches ρ s → PostBounded sym.nextId postOpt →
      symCheckRepeatUnroll (symCheckStmt env specs pool inCall postOpt body) pool invOpt n sym = some outs →
      evalRepeat env fuel inCall n invOpt body s = some res →
      res.status ≠ .preFailed ∧
      (∀ o ∈ res.obls, ObligationHolds env o) ∧
      PostSafeOpt env ρ postOpt res ∧
      (res.status = .normal → ∃ sym' ∈ outs, ∃ ρ',
        Valuation.agreeLt sym.nextId ρ ρ' ∧ sym'.bounded ∧ sym.nextId ≤ sym'.nextId ∧ sym'.matches ρ' res.state)) ∧
    (∀ inCall postOpt n inv body sym symH reqs loopStates ρ s sCur res,
      sym.bounded → sym.matches ρ s → PostBounded sym.nextId postOpt →
      havocLoop (modifiesStmt env 16 inCall body) sym = some (symH, reqs) →
      symAssumeExpr pool true symH inv = some loopStates →
      (∀ symL ∈ loopStates, ∃ afterBody,
        symCheckStmt env specs pool inCall postOpt body symL = some afterBody ∧
        afterBody.all (fun symA => symCheckCond pool symA inv && symMeetsLoopReqs reqs symA) = true) →
      FramePreserved (modifiesStmt env 16 inCall body) s sCur →
      (∀ x, assocHas s.locals x = true → assocHas sCur.locals x = true) →
      StateMeetsLoopReqs ρ reqs sCur →
      ObligationHolds env ⟨inv, sCur⟩ →
      evalRepeat env fuel inCall n (some inv) body sCur = some res →
      res.status ≠ .preFailed ∧
      (∀ o ∈ res.obls, ObligationHolds env o) ∧
      PostSafeOpt env ρ postOpt res ∧
      (res.status = .normal → ∃ sym' ∈ loopStates, ∃ ρ',
        Valuation.agreeLt sym.nextId ρ ρ' ∧ sym'.bounded ∧ sym.nextId ≤ sym'.nextId ∧ sym'.matches ρ' res.state)) ∧
    (∀ inCall postOpt cond inv measure body sym symH reqs invStates exitOuts ρ s sCur res,
      sym.bounded → sym.matches ρ s → PostBounded sym.nextId postOpt →
      havocLoop (modifiesStmt env 16 inCall body) sym = some (symH, reqs) →
      symAssumeExpr pool true symH inv = some invStates →
      optFlatMap (fun symI =>
        match symEvalExpr env specs pool symI cond with
        | none => none
        | some cvs =>
          optFlatMap (fun (cv, symI1) =>
            match cv with
            | .bool b =>
              let exitStates := symAssumeBool pool false b symI1
              let enterStates := symAssumeBool pool true b symI1
              let okBody := enterStates.all (fun symB =>
                match symEvalPureList pool true symB measure with
                | none => false
                | some m0s =>
                  m0s.all (fun (mv0, symM0) =>
                    match mv0 with
                    | .num m0 =>
                      symEntails pool symM0 (.lin ⟨m0, false⟩) &&
                      match symCheckStmt env specs pool inCall postOpt body symM0 with
                      | none => false
                      | some afterBody =>
                        afterBody.all (fun symA =>
                          symCheckCond pool symA inv &&
                          symMeetsLoopReqs reqs symA &&
                          match symEvalPureList pool true symA measure with
                          | none => false
                          | some m1s =>
                            m1s.all (fun (mv1, symM1) =>
                              match mv1 with
                              | .num m1 => symEntails pool symM1 (.lin ⟨m0.sub (m1.add (LinExpr.ofRat 1)), false⟩)
                              | _ => false))
                    | _ => false))
              if okBody then some exitStates else none
            | _ => some []) cvs) invStates = some exitOuts →
      FramePreserved (modifiesStmt env 16 inCall body) s sCur →
      (∀ x, assocHas s.locals x = true → assocHas sCur.locals x = true) →
      StateMeetsLoopReqs ρ reqs sCur →
      ObligationHolds env ⟨inv, sCur⟩ →
      evalWhile env fuel inCall cond inv measure body sCur = some res →
      res.status ≠ .preFailed ∧
      (∀ o ∈ res.obls, ObligationHolds env o) ∧
      PostSafeOpt env ρ postOpt res ∧
      (res.status = .normal → ∃ sym' ∈ exitOuts, ∃ ρ',
        Valuation.agreeLt sym.nextId ρ ρ' ∧ sym'.bounded ∧ sym.nextId ≤ sym'.nextId ∧ sym'.matches ρ' res.state)) ∧
    (∀ inCall postOpt st sym ρ s outs res,
      sym.bounded → sym.matches ρ s → PostBounded sym.nextId postOpt →
      symCheckStmt env specs pool inCall postOpt st sym = some outs →
      evalStmt env fuel inCall st s = some res →
      res.status ≠ .preFailed ∧
      (∀ o ∈ res.obls, ObligationHolds env o) ∧
      PostSafeOpt env ρ postOpt res ∧
      (res.status = .normal → ∃ sym' ∈ outs, ∃ ρ',
        Valuation.agreeLt sym.nextId ρ ρ' ∧ sym'.bounded ∧ sym.nextId ≤ sym'.nextId ∧ sym'.matches ρ' res.state)) := by
  induction fuel with
  | zero =>
    refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
    · intro _ _ _ _ _ _ _ _; simp [evalExpr]
    · intro _ _ _ _ _ _ _ _; simp [evalExprList]
    · intro _ _ _ _ _ _ _ _; simp [evalFields]
    · intro _ _ _ _ _ _ _ _ _ _ _ _ _ _ h; simp [evalRepeat] at h
    · intro _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ h; simp [evalRepeat] at h
    · intro _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ h; simp [evalWhile] at h
    · intro _ _ _ _ _ _ _ _ _ _ _ _ h; simp [evalStmt] at h
  | succ k ih =>
    obtain ⟨ihE, ihEL, ihF, ihRU, ihRI, ihW, ihS⟩ := ih
    have hEnvParts :
        (∀ vdef ∈ env.verbs, ∃ vspec, specs.findVerb vdef.name = some vspec ∧ symCheckVerb env specs pool vdef vspec = true) ∧
        (∀ wdef ∈ env.workouts, ∃ wspec, specs.findWorkout wdef.name = some wspec ∧ symCheckWorkout env specs pool wdef wspec = true) := by
      unfold symCheckEnv at hEnv
      simp only [Bool.and_eq_true, List.all_eq_true] at hEnv
      refine ⟨fun v hv => ?_, fun w hw => ?_⟩
      · have h1 := hEnv.1 v hv
        cases hs : specs.findVerb v.name with
        | none => simp [hs] at h1
        | some vs => simp only [hs] at h1; exact ⟨vs, rfl, h1⟩
      · have h1 := hEnv.2 w hw
        cases hs : specs.findWorkout w.name with
        | none => simp [hs] at h1
        | some ws => simp only [hs] at h1; exact ⟨ws, rfl, h1⟩
    have hOblsAppend : ∀ {a b : List Obligation},
        (∀ o ∈ a, ObligationHolds env o) → (∀ o ∈ b, ObligationHolds env o) →
        ∀ o ∈ a ++ b, ObligationHolds env o := by
      intro a b ha hb o ho
      cases List.mem_append.mp ho with
      | inl h1 => exact ha o h1
      | inr h2 => exact hb o h2
    refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
    · intro e sym ρ s outs hb hm hse
      unfold symEvalExpr at hse
      by_cases hwf : exprWorkoutFree e
      · simp only [hwf, ↓reduceIte] at hse
        have hDepth := symEvalPureList_sound env pool false e sym ρ s outs hb hm hse (exprDepth e) (Nat.le_refl _)
        cases hev : evalExpr env (k + 1) e s with
        | outOfFuel => trivial
        | preFailed obls =>
          have h1 := evalExpr_mono (Nat.le_max_left (k + 1) (exprDepth e)) (by rw [hev]; intro hc; cases hc)
          have hne2 : evalExpr env (exprDepth e) e s ≠ .outOfFuel := by
            cases hDepth with
            | inl hok => rcases hok with ⟨_, hokE, _⟩; rw [hokE]; intro hc; cases hc
            | inr hrf => rw [hrf.2]; intro hc; cases hc
          have h2 := evalExpr_mono (Nat.le_max_right (k + 1) (exprDepth e)) hne2
          rw [hev] at h1
          have heq := h1.symm.trans h2
          cases hDepth with
          | inl hok => rcases hok with ⟨_, hokE, _⟩; rw [hokE] at heq; cases heq
          | inr hrf => rw [hrf.2] at heq; cases heq
        | runtimeFail obls =>
          have h1 := evalExpr_mono (Nat.le_max_left (k + 1) (exprDepth e)) (by rw [hev]; intro hc; cases hc)
          have hne2 : evalExpr env (exprDepth e) e s ≠ .outOfFuel := by
            cases hDepth with
            | inl hok => rcases hok with ⟨_, hokE, _⟩; rw [hokE]; intro hc; cases hc
            | inr hrf => rw [hrf.2]; intro hc; cases hc
          have h2 := evalExpr_mono (Nat.le_max_right (k + 1) (exprDepth e)) hne2
          rw [hev] at h1
          have heq := h1.symm.trans h2
          cases hDepth with
          | inl hok => rcases hok with ⟨_, hokE, _⟩; rw [hokE] at heq; cases heq
          | inr hrf => rw [hrf.2] at heq; injection heq with ho; subst ho; intro o h; cases h
        | ok v obls =>
          have h1 := evalExpr_mono (Nat.le_max_left (k + 1) (exprDepth e)) (by rw [hev]; intro hc; cases hc)
          have hne2 : evalExpr env (exprDepth e) e s ≠ .outOfFuel := by
            cases hDepth with
            | inl hok => rcases hok with ⟨_, hokE, _⟩; rw [hokE]; intro hc; cases hc
            | inr hrf => rw [hrf.2]; intro hc; cases hc
          have h2 := evalExpr_mono (Nat.le_max_right (k + 1) (exprDepth e)) hne2
          rw [hev] at h1
          have heq := h1.symm.trans h2
          cases hDepth with
          | inr hrf => rw [hrf.2] at heq; cases heq
          | inl hok =>
            rcases hok with ⟨v2, hokE, rest⟩
            rw [hokE] at heq; injection heq with hv ho; subst hv; subst ho
            exact ⟨(fun _ h => by cases h), rest⟩
      · simp only [hwf, Bool.false_eq_true, ↓reduceIte] at hse
        cases e with
        | const _ => simp [exprWorkoutFree] at hwf
        | var _ => simp [exprWorkoutFree] at hwf
        | oldVar _ => simp [exprWorkoutFree] at hwf
        | answer => simp [exprWorkoutFree] at hwf
        | field target f =>
          cases ht : symEvalExpr env specs pool sym target with
          | none => simp [ht] at hse
          | some ts =>
            simp only [ht] at hse
            have hT := ihE target sym ρ s ts hb hm ht
            simp only [evalExpr]
            cases h1 : evalExpr env k target s with
            | outOfFuel => trivial
            | preFailed obls => rw [h1] at hT; exact hT
            | runtimeFail obls => rw [h1] at hT; exact hT
            | ok tv obls =>
              rw [h1] at hT
              rcases hT with ⟨hObls, stv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem hse hmem1 with ⟨zs, hfz, hsub⟩
              cases stv with
              | thing tid =>
                simp only at hfz
                cases hgf : sym1.getField tid f with
                | none => simp [hgf] at hfz
                | some fv =>
                  simp only [hgf] at hfz; injection hfz with hzs; subst hzs
                  have htv : tv = .thing (ρ1.thing tid) := hval1.symm
                  rw [htv]; dsimp only; rw [symGetField_sound hm1 hgf]
                  exact ⟨hObls, fv, sym1, hsub _ (List.Mem.head _), ρ1, hag1, hb1, hle1, symGetField_bounded hb1 hgf, hm1, rfl⟩
              | num a => rw [← hval1]; exact hObls
              | bool b => rw [← hval1]; exact hObls
              | text tx => rw [← hval1]; exact hObls
        | oldField target f =>
          cases ht : symEvalExpr env specs pool sym target with
          | none => simp [ht] at hse
          | some ts =>
            simp only [ht] at hse
            have hT := ihE target sym ρ s ts hb hm ht
            simp only [evalExpr]
            cases h1 : evalExpr env k target s with
            | outOfFuel => trivial
            | preFailed obls => rw [h1] at hT; exact hT
            | runtimeFail obls => rw [h1] at hT; exact hT
            | ok tv obls =>
              rw [h1] at hT
              rcases hT with ⟨hObls, stv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem hse hmem1 with ⟨zs, hfz, hsub⟩
              cases stv with
              | thing tid =>
                simp only at hfz
                cases hgf : sym1.getOldField tid f with
                | none => simp [hgf] at hfz
                | some fv =>
                  simp only [hgf] at hfz; injection hfz with hzs; subst hzs
                  have htv : tv = .thing (ρ1.thing tid) := hval1.symm
                  rw [htv]; dsimp only; rw [symGetOldField_sound hm1 hgf]
                  exact ⟨hObls, fv, sym1, hsub _ (List.Mem.head _), ρ1, hag1, hb1, hle1, symGetOldField_bounded hb1 hgf, hm1, rfl⟩
              | num a => rw [← hval1]; exact hObls
              | bool b => rw [← hval1]; exact hObls
              | text tx => rw [← hval1]; exact hObls
        | neg inner =>
          cases hi : symEvalExpr env specs pool sym inner with
          | none => simp [hi] at hse
          | some is =>
            simp only [hi] at hse
            have hI := ihE inner sym ρ s is hb hm hi
            simp only [evalExpr]
            cases h1 : evalExpr env k inner s with
            | outOfFuel => trivial
            | preFailed obls => rw [h1] at hI; exact hI
            | runtimeFail obls => rw [h1] at hI; exact hI
            | ok iv obls =>
              rw [h1] at hI
              rcases hI with ⟨hObls, siv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem hse hmem1 with ⟨zs, hfz, hsub⟩
              cases siv with
              | num a =>
                simp only at hfz; injection hfz with hzs; subst hzs
                rw [← hval1]
                exact ⟨hObls, .num a.neg, sym1, hsub _ (List.Mem.head _), ρ1, hag1, hb1, hle1, symLinLt_neg hlt1, hm1,
                  by simp [SymVal.eval, linExpr_eval_neg]⟩
              | bool _ => rw [← hval1]; exact hObls
              | text _ => rw [← hval1]; exact hObls
              | thing _ => rw [← hval1]; exact hObls
        | abs inner =>
          cases hi : symEvalExpr env specs pool sym inner with
          | none => simp [hi] at hse
          | some is =>
            simp only [hi] at hse
            have hI := ihE inner sym ρ s is hb hm hi
            simp only [evalExpr]
            cases h1 : evalExpr env k inner s with
            | outOfFuel => trivial
            | preFailed obls => rw [h1] at hI; exact hI
            | runtimeFail obls => rw [h1] at hI; exact hI
            | ok iv obls =>
              rw [h1] at hI
              rcases hI with ⟨hObls, siv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem hse hmem1 with ⟨zs, hfz, hsub⟩
              cases siv with
              | num a =>
                simp only at hfz; injection hfz with hzs; subst hzs
                rw [← hval1]
                by_cases hneg : a.eval ρ1.num < 0
                · simp only [SymVal.eval, hneg, ↓reduceIte]
                  have hpos : (0 : Rat) < (-a.eval ρ1.num) := by
                    have := Rat.add_lt_add_right (c := -a.eval ρ1.num).mpr hneg
                    simpa [Rat.add_neg_cancel, Rat.zero_add] using this
                  have hbEv : (SymBool.lin ⟨a.neg, true⟩).eval ρ1 = true := by simp [SymBool.eval, linExpr_eval_neg, hpos]
                  rcases symAssumeBool_sound pool ρ1 s (.lin ⟨a.neg, true⟩) true sym1 hm1 hbEv with ⟨sym2, hmem2, hm2⟩
                  have hb2 := symAssumeBool_bounded pool (.lin ⟨a.neg, true⟩) true sym1 sym2 hb1 (symLinLt_neg hlt1) hmem2
                  exact ⟨hObls, .num a.neg, sym2,
                    hsub _ (List.mem_append.mpr (Or.inr (List.mem_map.mpr ⟨sym2, hmem2, rfl⟩))),
                    ρ1, hag1, hb2.1, by rw [hb2.2]; exact hle1, by rw [hb2.2]; exact symLinLt_neg hlt1, hm2,
                    by simp [linExpr_eval_neg]⟩
                · simp only [SymVal.eval, hneg, ↓reduceIte]
                  have hnn : (0 : Rat) ≤ a.eval ρ1.num := Rat.not_lt.mp hneg
                  have hbEv : (SymBool.lin ⟨a, false⟩).eval ρ1 = true := by simp [SymBool.eval, hnn]
                  rcases symAssumeBool_sound pool ρ1 s (.lin ⟨a, false⟩) true sym1 hm1 hbEv with ⟨sym2, hmem2, hm2⟩
                  have hb2 := symAssumeBool_bounded pool (.lin ⟨a, false⟩) true sym1 sym2 hb1 hlt1 hmem2
                  exact ⟨hObls, .num a, sym2,
                    hsub _ (List.mem_append.mpr (Or.inl (List.mem_map.mpr ⟨sym2, hmem2, rfl⟩))),
                    ρ1, hag1, hb2.1, by rw [hb2.2]; exact hle1, by rw [hb2.2]; exact hlt1, hm2, rfl⟩
              | bool _ => rw [← hval1]; exact hObls
              | text _ => rw [← hval1]; exact hObls
              | thing _ => rw [← hval1]; exact hObls
        | bin op l r =>
          cases hl : symEvalExpr env specs pool sym l with
          | none => simp [hl] at hse
          | some ls =>
            simp only [hl] at hse
            have hL := ihE l sym ρ s ls hb hm hl
            simp only [evalExpr]
            cases h1 : evalExpr env k l s with
            | outOfFuel => trivial
            | preFailed obls1 => rw [h1] at hL; exact hL
            | runtimeFail obls1 => rw [h1] at hL; exact hL
            | ok lv obls1 =>
              rw [h1] at hL
              rcases hL with ⟨hObls1, slv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem hse hmem1 with ⟨zs1, hfz1, hsub1⟩
              cases hr : symEvalExpr env specs pool sym1 r with
              | none => simp [hr] at hfz1
              | some rs =>
                simp only [hr] at hfz1
                have hR := ihE r sym1 ρ1 s rs hb1 hm1 hr
                cases h2 : evalExpr env k r s with
                | outOfFuel => trivial
                | preFailed obls2 => rw [h2] at hR; exact hR
                | runtimeFail obls2 => rw [h2] at hR; exact hOblsAppend hObls1 hR
                | ok rv obls2 =>
                  rw [h2] at hR
                  rcases hR with ⟨hObls2, srv, sym2, hmem2, ρ2, hag2, hb2, hle2, hlt2, hm2, hval2⟩
                  rcases optFlatMap_mem hfz1 hmem2 with ⟨zs2, hfz2, hsub2⟩
                  have hObls12 := hOblsAppend hObls1 hObls2
                  have hag12 : Valuation.agreeLt sym.nextId ρ ρ2 := agreeLt_trans hag1 (agreeLt_mono hle1 hag2)
                  have hle12 : sym.nextId ≤ sym2.nextId := Nat.le_trans hle1 hle2
                  have hlt1' : symValLt sym2.nextId slv := symValLt_mono hle2 hlt1
                  have hval1' : slv.eval ρ2 = lv := (symVal_eval_agreeLt hag2 hlt1).symm.trans hval1
                  rw [← hval1', ← hval2]
                  cases slv with
                  | num a =>
                    cases srv with
                    | num b =>
                      cases op with
                      | add =>
                        simp only at hfz2; injection hfz2 with hzs2; subst hzs2
                        simp only [evalBinOp, SymVal.eval]
                        exact ⟨hObls12, .num (a.add b), sym2, hsub1 _ (hsub2 _ (List.Mem.head _)),
                          ρ2, hag12, hb2, hle12, symLinLt_add hlt1' hlt2, hm2, by simp [linExpr_eval_add]⟩
                      | sub =>
                        simp only at hfz2; injection hfz2 with hzs2; subst hzs2
                        simp only [evalBinOp, SymVal.eval]
                        exact ⟨hObls12, .num (a.sub b), sym2, hsub1 _ (hsub2 _ (List.Mem.head _)),
                          ρ2, hag12, hb2, hle12, symLinLt_sub hlt1' hlt2, hm2, by simp [linExpr_eval_sub]⟩
                      | mul =>
                        simp only at hfz2
                        simp only [evalBinOp, SymVal.eval]
                        by_cases haE : a.terms.isEmpty
                        · simp only [haE, ↓reduceIte] at hfz2; injection hfz2 with hzs2; subst hzs2
                          have haVal : a.eval ρ2.num = a.const := by simp [LinExpr.eval, List.isEmpty_iff.mp haE, evalTerms, Rat.add_zero]
                          exact ⟨hObls12, .num (b.scale a.const), sym2, hsub1 _ (hsub2 _ (List.Mem.head _)),
                            ρ2, hag12, hb2, hle12, symLinLt_scale hlt2, hm2, by simp [linExpr_eval_scale, haVal]⟩
                        · simp only [haE, Bool.false_eq_true, ↓reduceIte] at hfz2
                          by_cases hbE : b.terms.isEmpty
                          · simp only [hbE, ↓reduceIte] at hfz2; injection hfz2 with hzs2; subst hzs2
                            have hbVal : b.eval ρ2.num = b.const := by simp [LinExpr.eval, List.isEmpty_iff.mp hbE, evalTerms, Rat.add_zero]
                            exact ⟨hObls12, .num (a.scale b.const), sym2, hsub1 _ (hsub2 _ (List.Mem.head _)),
                              ρ2, hag12, hb2, hle12, symLinLt_scale hlt1', hm2, by simp [linExpr_eval_scale, hbVal, Rat.mul_comm]⟩
                          · simp only [hbE, Bool.false_eq_true, ↓reduceIte] at hfz2; injection hfz2 with hzs2; subst hzs2
                            let prod := a.eval ρ2.num * b.eval ρ2.num
                            let ρ3 := ρ2.setNum sym2.nextId prod
                            have hag3 : Valuation.agreeLt sym2.nextId ρ2 ρ3 := agreeLt_setNum (Nat.le_refl _)
                            have hb3 := bumpNextId_bounded (n := sym2.nextId + 1) hb2
                            have hmax : max sym2.nextId (sym2.nextId + 1) = sym2.nextId + 1 := Nat.max_eq_right (Nat.le_succ _)
                            have hb3' : ({ sym2 with nextId := sym2.nextId + 1 } : SymState).bounded := by
                              have := hb3.1; unfold SymState.bumpNextId at this; rw [hmax] at this; exact this
                            have hm3 : ({ sym2 with nextId := sym2.nextId + 1 } : SymState).matches ρ3 s := by
                              have := matches_of_agreeLt hb2 hm2 hag3; exact this
                            exact ⟨hObls12, .num (LinExpr.ofVar sym2.nextId), { sym2 with nextId := sym2.nextId + 1 },
                              hsub1 _ (hsub2 _ (List.Mem.head _)), ρ3, agreeLt_trans hag12 (agreeLt_mono hle12 hag3),
                              hb3', Nat.le_trans hle12 (Nat.le_succ _),
                              (fun p hp => by cases hp with | head => exact Nat.lt_succ_self _ | tail _ h => cases h),
                              hm3, by simp [LinExpr.eval, LinExpr.ofVar, evalTerms, ρ3, Valuation.setNum, Rat.one_mul, Rat.add_zero, Rat.zero_add, prod]⟩
                      | div =>
                        simp only at hfz2
                        simp only [evalBinOp, SymVal.eval]
                        by_cases hb0 : b.eval ρ2.num == 0
                        · simp only [hb0, ↓reduceIte]; exact hObls12
                        · simp only [hb0, Bool.false_eq_true, ↓reduceIte]
                          by_cases hbE : b.terms.isEmpty
                          · simp only [hbE, ↓reduceIte] at hfz2
                            have hbVal : b.eval ρ2.num = b.const := by simp [LinExpr.eval, List.isEmpty_iff.mp hbE, evalTerms, Rat.add_zero]
                            rw [hbVal] at hb0
                            simp only [hb0, Bool.false_eq_true, ↓reduceIte] at hfz2; injection hfz2 with hzs2; subst hzs2
                            exact ⟨hObls12, .num (a.scale ((1 : Rat) / b.const)), sym2, hsub1 _ (hsub2 _ (List.Mem.head _)),
                              ρ2, hag12, hb2, hle12, symLinLt_scale hlt1', hm2,
                              by simp only [linExpr_eval_scale, hbVal]; rw [← rat_div_eq_inv_mul]⟩
                          · simp only [hbE, Bool.false_eq_true, ↓reduceIte] at hfz2; injection hfz2 with hzs2; subst hzs2
                            let quot := a.eval ρ2.num / b.eval ρ2.num
                            let ρ3 := ρ2.setNum sym2.nextId quot
                            have hag3 : Valuation.agreeLt sym2.nextId ρ2 ρ3 := agreeLt_setNum (Nat.le_refl _)
                            have hb3 := bumpNextId_bounded (n := sym2.nextId + 1) hb2
                            have hmax : max sym2.nextId (sym2.nextId + 1) = sym2.nextId + 1 := Nat.max_eq_right (Nat.le_succ _)
                            have hb3' : ({ sym2 with nextId := sym2.nextId + 1 } : SymState).bounded := by
                              have := hb3.1; unfold SymState.bumpNextId at this; rw [hmax] at this; exact this
                            have hm3 : ({ sym2 with nextId := sym2.nextId + 1 } : SymState).matches ρ3 s := by
                              have := matches_of_agreeLt hb2 hm2 hag3; exact this
                            exact ⟨hObls12, .num (LinExpr.ofVar sym2.nextId), { sym2 with nextId := sym2.nextId + 1 },
                              hsub1 _ (hsub2 _ (List.Mem.head _)), ρ3, agreeLt_trans hag12 (agreeLt_mono hle12 hag3),
                              hb3', Nat.le_trans hle12 (Nat.le_succ _),
                              (fun p hp => by cases hp with | head => exact Nat.lt_succ_self _ | tail _ h => cases h),
                              hm3, by simp [LinExpr.eval, LinExpr.ofVar, evalTerms, ρ3, Valuation.setNum, Rat.one_mul, Rat.add_zero, Rat.zero_add, quot]⟩
                    | bool _ => simp only [evalBinOp, SymVal.eval]; exact hObls12
                    | text _ => simp only [evalBinOp, SymVal.eval]; exact hObls12
                    | thing _ => simp only [evalBinOp, SymVal.eval]; exact hObls12
                  | bool _ => simp only [evalBinOp, SymVal.eval]; exact hObls12
                  | text _ => simp only [evalBinOp, SymVal.eval]; exact hObls12
                  | thing _ => simp only [evalBinOp, SymVal.eval]; exact hObls12
        | cmp op l r =>
          cases hl : symEvalExpr env specs pool sym l with
          | none => simp [hl] at hse
          | some ls =>
            simp only [hl] at hse
            have hL := ihE l sym ρ s ls hb hm hl
            simp only [evalExpr]
            cases h1 : evalExpr env k l s with
            | outOfFuel => trivial
            | preFailed obls1 => rw [h1] at hL; exact hL
            | runtimeFail obls1 => rw [h1] at hL; exact hL
            | ok lv obls1 =>
              rw [h1] at hL
              rcases hL with ⟨hObls1, slv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem hse hmem1 with ⟨zs1, hfz1, hsub1⟩
              cases hr : symEvalExpr env specs pool sym1 r with
              | none => simp [hr] at hfz1
              | some rs =>
                simp only [hr] at hfz1
                have hR := ihE r sym1 ρ1 s rs hb1 hm1 hr
                cases h2 : evalExpr env k r s with
                | outOfFuel => trivial
                | preFailed obls2 => rw [h2] at hR; exact hR
                | runtimeFail obls2 => rw [h2] at hR; exact hOblsAppend hObls1 hR
                | ok rv obls2 =>
                  rw [h2] at hR
                  rcases hR with ⟨hObls2, srv, sym2, hmem2, ρ2, hag2, hb2, hle2, hlt2, hm2, hval2⟩
                  rcases optFlatMap_mem hfz1 hmem2 with ⟨zs2, hfz2, hsub2⟩
                  have hObls12 := hOblsAppend hObls1 hObls2
                  have hag12 : Valuation.agreeLt sym.nextId ρ ρ2 := agreeLt_trans hag1 (agreeLt_mono hle1 hag2)
                  have hle12 : sym.nextId ≤ sym2.nextId := Nat.le_trans hle1 hle2
                  have hlt1' : symValLt sym2.nextId slv := symValLt_mono hle2 hlt1
                  have hval1' : slv.eval ρ2 = lv := (symVal_eval_agreeLt hag2 hlt1).symm.trans hval1
                  cases hcmp : symEvalCmp op slv srv with
                  | some b =>
                    simp only [hcmp] at hfz2; injection hfz2 with hzs2; subst hzs2
                    have hevC := symEvalCmp_sound ρ2 op slv srv b hcmp
                    rw [hval1', hval2] at hevC
                    dsimp only
                    rw [hevC]
                    exact ⟨hObls12, .bool b, sym2, hsub1 _ (hsub2 _ (List.Mem.head _)), ρ2, hag12, hb2, hle12,
                      symEvalCmp_bounded hlt1' hlt2 hcmp, hm2, rfl⟩
                  | none =>
                    have hnone : evalCmpOp op lv rv = none := by
                      rw [← hval1', ← hval2]
                      cases op <;> cases slv <;> cases srv <;> simp [symEvalCmp] at hcmp <;> simp [evalCmpOp, SymVal.eval]
                    dsimp only
                    rw [hnone]; exact hObls12
        | not inner =>
          cases hi : symEvalExpr env specs pool sym inner with
          | none => simp [hi] at hse
          | some is =>
            simp only [hi] at hse
            have hI := ihE inner sym ρ s is hb hm hi
            simp only [evalExpr]
            cases h1 : evalExpr env k inner s with
            | outOfFuel => trivial
            | preFailed obls => rw [h1] at hI; exact hI
            | runtimeFail obls => rw [h1] at hI; exact hI
            | ok iv obls =>
              rw [h1] at hI
              rcases hI with ⟨hObls, siv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem hse hmem1 with ⟨zs, hfz, hsub⟩
              cases siv with
              | bool b =>
                simp only at hfz; injection hfz with hzs; subst hzs
                rw [← hval1]
                exact ⟨hObls, .bool (.not b), sym1, hsub _ (List.Mem.head _), ρ1, hag1, hb1, hle1, hlt1, hm1, rfl⟩
              | num _ => rw [← hval1]; exact hObls
              | text _ => rw [← hval1]; exact hObls
              | thing _ => rw [← hval1]; exact hObls
        | and l r =>
          cases hl : symEvalExpr env specs pool sym l with
          | none => simp [hl] at hse
          | some ls =>
            simp only [hl] at hse
            have hL := ihE l sym ρ s ls hb hm hl
            simp only [evalExpr]
            cases h1 : evalExpr env k l s with
            | outOfFuel => trivial
            | preFailed obls1 => rw [h1] at hL; exact hL
            | runtimeFail obls1 => rw [h1] at hL; exact hL
            | ok lv obls1 =>
              rw [h1] at hL
              rcases hL with ⟨hObls1, slv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem hse hmem1 with ⟨zs1, hfz1, hsub1⟩
              cases slv with
              | bool b1 =>
                simp only at hfz1
                cases htOut : optFlatMap (fun sT =>
                  match symEvalExpr env specs pool sT r with
                  | none => none
                  | some rs =>
                    optFlatMap (fun (rv, sym2) =>
                      match rv with
                      | SymVal.bool b2 => some [(SymVal.bool b2, sym2)]
                      | _ => some []) rs) (symAssumeBool pool true b1 sym1) with
                | none => simp [htOut] at hfz1
                | some trueOut =>
                  simp only [htOut] at hfz1; injection hfz1 with hzs1; subst hzs1
                  rw [← hval1]
                  cases hb1v : b1.eval ρ1 with
                  | false =>
                    simp only [SymVal.eval, hb1v]
                    rcases symAssumeBool_sound pool ρ1 s b1 false sym1 hm1 hb1v with ⟨sF, hsFMem, hsFm⟩
                    have hsFb := symAssumeBool_bounded pool b1 false sym1 sF hb1 hlt1 hsFMem
                    exact ⟨hObls1, .bool (.lit false), sF,
                      hsub1 _ (List.mem_append.mpr (Or.inl (List.mem_map.mpr ⟨sF, hsFMem, rfl⟩))),
                      ρ1, hag1, hsFb.1, by rw [hsFb.2]; exact hle1, trivial, hsFm, rfl⟩
                  | true =>
                    simp only [SymVal.eval, hb1v]
                    rcases symAssumeBool_sound pool ρ1 s b1 true sym1 hm1 hb1v with ⟨sT, hsTMem, hsTm⟩
                    have hsTb := symAssumeBool_bounded pool b1 true sym1 sT hb1 hlt1 hsTMem
                    rcases optFlatMap_mem htOut hsTMem with ⟨zsT, hfzT, hsubT⟩
                    cases hr : symEvalExpr env specs pool sT r with
                    | none => simp [hr] at hfzT
                    | some rs =>
                      simp only [hr] at hfzT
                      have hR := ihE r sT ρ1 s rs hsTb.1 hsTm hr
                      cases h2 : evalExpr env k r s with
                      | outOfFuel => trivial
                      | preFailed obls2 => rw [h2] at hR; exact hR
                      | runtimeFail obls2 => rw [h2] at hR; exact hOblsAppend hObls1 hR
                      | ok rv obls2 =>
                        rw [h2] at hR
                        rcases hR with ⟨hObls2, srv, sym2, hmem2, ρ2, hag2, hb2, hle2, hlt2, hm2, hval2⟩
                        rcases optFlatMap_mem hfzT hmem2 with ⟨zs2, hfz2, hsub2⟩
                        have hleS : sym.nextId ≤ sT.nextId := by rw [hsTb.2]; exact hle1
                        cases srv with
                        | bool b2 =>
                          simp only at hfz2; injection hfz2 with hzs2; subst hzs2
                          rw [← hval2]
                          exact ⟨hOblsAppend hObls1 hObls2, .bool b2, sym2,
                            hsub1 _ (List.mem_append.mpr (Or.inr (hsubT _ (hsub2 _ (List.Mem.head _))))),
                            ρ2, agreeLt_trans hag1 (agreeLt_mono hleS hag2), hb2, Nat.le_trans hleS hle2, hlt2, hm2, rfl⟩
                        | num _ => rw [← hval2]; exact hOblsAppend hObls1 hObls2
                        | text _ => rw [← hval2]; exact hOblsAppend hObls1 hObls2
                        | thing _ => rw [← hval2]; exact hOblsAppend hObls1 hObls2
              | num _ => rw [← hval1]; exact hObls1
              | text _ => rw [← hval1]; exact hObls1
              | thing _ => rw [← hval1]; exact hObls1
        | or l r =>
          cases hl : symEvalExpr env specs pool sym l with
          | none => simp [hl] at hse
          | some ls =>
            simp only [hl] at hse
            have hL := ihE l sym ρ s ls hb hm hl
            simp only [evalExpr]
            cases h1 : evalExpr env k l s with
            | outOfFuel => trivial
            | preFailed obls1 => rw [h1] at hL; exact hL
            | runtimeFail obls1 => rw [h1] at hL; exact hL
            | ok lv obls1 =>
              rw [h1] at hL
              rcases hL with ⟨hObls1, slv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              rcases optFlatMap_mem hse hmem1 with ⟨zs1, hfz1, hsub1⟩
              cases slv with
              | bool b1 =>
                simp only at hfz1
                cases hfOut : optFlatMap (fun sF =>
                  match symEvalExpr env specs pool sF r with
                  | none => none
                  | some rs =>
                    optFlatMap (fun (rv, sym2) =>
                      match rv with
                      | SymVal.bool b2 => some [(SymVal.bool b2, sym2)]
                      | _ => some []) rs) (symAssumeBool pool false b1 sym1) with
                | none => simp [hfOut] at hfz1
                | some falseOut =>
                  simp only [hfOut] at hfz1; injection hfz1 with hzs1; subst hzs1
                  rw [← hval1]
                  cases hb1v : b1.eval ρ1 with
                  | true =>
                    simp only [SymVal.eval, hb1v]
                    rcases symAssumeBool_sound pool ρ1 s b1 true sym1 hm1 hb1v with ⟨sT, hsTMem, hsTm⟩
                    have hsTb := symAssumeBool_bounded pool b1 true sym1 sT hb1 hlt1 hsTMem
                    exact ⟨hObls1, .bool (.lit true), sT,
                      hsub1 _ (List.mem_append.mpr (Or.inl (List.mem_map.mpr ⟨sT, hsTMem, rfl⟩))),
                      ρ1, hag1, hsTb.1, by rw [hsTb.2]; exact hle1, trivial, hsTm, rfl⟩
                  | false =>
                    simp only [SymVal.eval, hb1v]
                    rcases symAssumeBool_sound pool ρ1 s b1 false sym1 hm1 hb1v with ⟨sF, hsFMem, hsFm⟩
                    have hsFb := symAssumeBool_bounded pool b1 false sym1 sF hb1 hlt1 hsFMem
                    rcases optFlatMap_mem hfOut hsFMem with ⟨zsF, hfzF, hsubF⟩
                    cases hr : symEvalExpr env specs pool sF r with
                    | none => simp [hr] at hfzF
                    | some rs =>
                      simp only [hr] at hfzF
                      have hR := ihE r sF ρ1 s rs hsFb.1 hsFm hr
                      cases h2 : evalExpr env k r s with
                      | outOfFuel => trivial
                      | preFailed obls2 => rw [h2] at hR; exact hR
                      | runtimeFail obls2 => rw [h2] at hR; exact hOblsAppend hObls1 hR
                      | ok rv obls2 =>
                        rw [h2] at hR
                        rcases hR with ⟨hObls2, srv, sym2, hmem2, ρ2, hag2, hb2, hle2, hlt2, hm2, hval2⟩
                        rcases optFlatMap_mem hfzF hmem2 with ⟨zs2, hfz2, hsub2⟩
                        have hleS : sym.nextId ≤ sF.nextId := by rw [hsFb.2]; exact hle1
                        cases srv with
                        | bool b2 =>
                          simp only at hfz2; injection hfz2 with hzs2; subst hzs2
                          rw [← hval2]
                          exact ⟨hOblsAppend hObls1 hObls2, .bool b2, sym2,
                            hsub1 _ (List.mem_append.mpr (Or.inr (hsubF _ (hsub2 _ (List.Mem.head _))))),
                            ρ2, agreeLt_trans hag1 (agreeLt_mono hleS hag2), hb2, Nat.le_trans hleS hle2, hlt2, hm2, rfl⟩
                        | num _ => rw [← hval2]; exact hOblsAppend hObls1 hObls2
                        | text _ => rw [← hval2]; exact hOblsAppend hObls1 hObls2
                        | thing _ => rw [← hval2]; exact hOblsAppend hObls1 hObls2
              | num _ => rw [← hval1]; exact hObls1
              | text _ => rw [← hval1]; exact hObls1
              | thing _ => rw [← hval1]; exact hObls1
        | workout name args =>
          simp only [evalExpr]
          cases hw : env.findWorkout name with
          | none => exact fun _ h => by cases h
          | some w =>
            simp only [hw] at hse
            cases hws : specs.findWorkout name with
            | none => simp [hws] at hse
            | some wspec =>
              simp only [hws] at hse
              cases ha : symEvalExprList env specs pool args sym with
              | none => simp [ha] at hse
              | some argStates =>
                simp only [ha] at hse
                have hA := ihEL args sym ρ s argStates hb hm ha
                cases haE : evalExprList env k args s with
                | outOfFuel => trivial
                | preFailed oblsA => rw [haE] at hA; exact hA
                | runtimeFail oblsA => rw [haE] at hA; exact hA
                | ok argVals oblsA =>
                  rw [haE] at hA
                  rcases hA with ⟨hOblsA, sArgs, sym1, hmemA, ρ1, hag1, hb1, hle1, hArgsLt, hm1, hArgsEval⟩
                  rcases optFlatMap_mem hse hmemA with ⟨zs, hfz, hsub⟩
                  cases hbind : bindParams w.params argVals with
                  | none => simp only [hbind]; exact hOblsA
                  | some bound =>
                    simp only [hbind]
                    have hlenEq : w.params.length = sArgs.length := by
                      unfold bindParams at hbind
                      by_cases hl : w.params.length == argVals.length
                      · have := beq_iff_eq.mp hl; rw [← hArgsEval, List.length_map] at this; exact this
                      · simp [hl] at hbind
                    have hlenNe : (w.params.length != sArgs.length) = false := by
                      simp [bne, hlenEq]
                    simp only [hlenNe, Bool.false_eq_true, ↓reduceIte] at hfz
                    by_cases hbad : !checkCallArgsSpec wspec.params sArgs || !checkCallGlobals sym1 wspec.globals ||
                        !noDupKeys sym1.globals || !noDupKeys wspec.params
                    · simp [hbad] at hfz
                    · simp only [hbad, Bool.false_eq_true, ↓reduceIte] at hfz
                      have hArgSpec : checkCallArgsSpec wspec.params sArgs = true := by
                        cases h : checkCallArgsSpec wspec.params sArgs with | true => rfl | false => simp [h] at hbad
                      have hGlobSpec : checkCallGlobals sym1 wspec.globals = true := by
                        cases h : checkCallGlobals sym1 wspec.globals with | true => rfl | false => simp [hArgSpec, h] at hbad
                      have hNdG : noDupKeys sym1.globals = true := by
                        cases h : noDupKeys sym1.globals with | true => rfl | false => simp [hArgSpec, hGlobSpec, h] at hbad
                      have hNdP : noDupKeys wspec.params = true := by
                        cases h : noDupKeys wspec.params with | true => rfl | false => simp [hArgSpec, hGlobSpec, hNdG, h] at hbad
                      let boundLocals := (w.params.zip sArgs).map (fun (k, v) => (k, some v))
                      cases hctf : checkCallThingFields sym1 boundLocals wspec.thingFields with
                      | none => simp [boundLocals, hctf] at hfz
                      | some callFields =>
                        simp only [boundLocals, hctf] at hfz
                        let symCallee : SymState := {
                          sym1 with
                          locals := boundLocals
                          maybeLocals := []
                          answer := none
                          oldGlobals := sym1.globals
                          oldHeap := sym1.heap
                        }
                        cases hPreOk : symCheckCond pool symCallee w.pre with
                        | false =>
                          have hPreF : symCheckCond pool { sym1 with locals := boundLocals, maybeLocals := [], answer := none, oldGlobals := sym1.globals, oldHeap := sym1.heap } w.pre = false := hPreOk
                          simp [boundLocals, hPreF] at hfz
                        | true =>
                          have hPreOk' : symCheckCond pool symCallee w.pre = true := hPreOk
                          have hPreT : symCheckCond pool { sym1 with locals := boundLocals, maybeLocals := [], answer := none, oldGlobals := sym1.globals, oldHeap := sym1.heap } w.pre = true := hPreOk
                          simp only [boundLocals, hPreT, Bool.not_true, Bool.false_eq_true, ↓reduceIte] at hfz
                          have hBoundEq : bound = w.params.zip argVals := by
                            unfold bindParams at hbind
                            by_cases hl : w.params.length == argVals.length
                            · simp only [hl, ↓reduceIte] at hbind; injection hbind with hx; exact hx.symm
                            · simp [hl] at hbind
                          let sCallee : State := { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
                          have hCalleeB : symCallee.bounded := by
                            refine ⟨hb1.1, hb1.2.1, hb1.2.2.1, hb1.2.2.2.1, hb1.2.2.2.2.1, hb1.2.2.2.2.2.1, ?_,
                              hb1.2.2.2.2.2.2.2.1, hb1.2.2.2.2.2.1, hb1.2.2.2.2.2.2.2.1, (fun _ h => by cases h)⟩
                            intro q hq sv hsv
                            rcases List.mem_map.mp hq with ⟨⟨kn, kv⟩, hIn, rfl⟩
                            injection hsv with hkv; subst hkv
                            exact hArgsLt kv (List.of_mem_zip hIn).2
                          have hCalleeM : symCallee.matches ρ1 sCallee := by
                            refine ⟨hm1.1, hm1.2.1, hm1.2.2.1, hm1.2.2.2.1, hm1.2.2.2.2.1, hm1.2.2.2.2.2.1, ?_, ?_,
                              hm1.2.2.2.2.2.2.2.2.1, hm1.2.2.2.2.2.1, hm1.2.2.2.2.2.2.2.2.1, (fun _ h => by cases h)⟩
                            · intro x opt hget
                              cases opt with
                              | none =>
                                exfalso
                                rcases List.mem_map.mp (assocGet_mem hget) with ⟨⟨kn, kv⟩, _, heq⟩
                                injection heq with _ h2; cases h2
                              | some sv =>
                                dsimp only [sCallee]
                                rw [hBoundEq, ← hArgsEval]
                                exact (assocGet_zip_eval w.params sArgs x hlenEq).1 sv hget
                            · intro x hfalse _
                              dsimp only [sCallee]
                              rw [hBoundEq, ← hArgsEval]
                              exact (assocGet_zip_eval w.params sArgs x hlenEq).2 hfalse
                          have hPreHolds := symCheckCond_sound hCalleeB hCalleeM hPreOk' env
                          cases hPreE : evalExpr env k w.pre sCallee with
                          | outOfFuel => simp only [sCallee] at hPreE; simp only
                          | preFailed oblsP =>
                            have := hPreHolds.2 k (by rw [hPreE]; intro hc; cases hc)
                            rw [hPreE] at this; cases this
                          | runtimeFail oblsP =>
                            have := hPreHolds.2 k (by rw [hPreE]; intro hc; cases hc)
                            rw [hPreE] at this; cases this
                          | ok pv oblsP =>
                            have hPvEq := hPreHolds.2 k (by rw [hPreE]; intro hc; cases hc)
                            rw [hPreE] at hPvEq; injection hPvEq with hpv hoblsP; subst hpv; subst hoblsP
                            cases hBodyE : evalStmt env k true w.body sCallee with
                            | none => simp only [sCallee] at hBodyE; simp only
                            | some resW =>
                              simp only
                              have hwMem : w ∈ env.workouts := List.mem_of_find?_eq_some hw
                              have hwName0 := List.find?_some hw
                              have hwName : w.name = name := beq_iff_eq.mp hwName0
                              rcases hEnvParts.2 w hwMem with ⟨wspec', hws', hChkW⟩
                              rw [hwName] at hws'; rw [hws] at hws'; injection hws' with hwsEq; subst hwsEq
                              unfold symCheckWorkout at hChkW
                              by_cases hwn : w.name != wspec.name || w.params != wspec.params.map Prod.fst
                              · simp [hwn] at hChkW
                              · simp only [hwn, Bool.false_eq_true, ↓reduceIte] at hChkW
                                have hwParamsEq : w.params = wspec.params.map Prod.fst := by
                                  cases h : (w.params == wspec.params.map Prod.fst) with
                                  | true => exact beq_iff_eq.mp h
                                  | false =>
                                    have : (w.params != wspec.params.map Prod.fst) = true := by simp [bne, h]
                                    simp [this] at hwn
                                cases hbs : buildSymFromSpec wspec.params wspec.thingFields wspec.globals with
                                | none => simp [hbs] at hChkW
                                | some bPair =>
                                  rcases bPair with ⟨sym0, fReqs⟩
                                  simp only [hbs] at hChkW
                                  cases hpreAss : symAssumeExpr pool true sym0 w.pre with
                                  | none => simp [hpreAss] at hChkW
                                  | some preStates =>
                                    simp only [hpreAss, List.all_eq_true] at hChkW
                                    have hPm : ParamsMatch wspec.params argVals := by
                                      rw [← hArgsEval]; exact checkCallArgsSpec_sound hArgSpec
                                    have hBind' : bindParams (wspec.params.map Prod.fst) argVals = some bound := by
                                      rw [← hwParamsEq]; exact hbind
                                    have hCtfSound := checkCallThingFields_sound hm1 hlenEq wspec.thingFields callFields hctf
                                    have hTfm : ThingFieldsMatch bound wspec.thingFields s := by
                                      rw [hBoundEq, ← hArgsEval]; exact hCtfSound.1
                                    have hGm : GlobalsMatch wspec.globals s := checkCallGlobals_sound hm1 hGlobSpec
                                    obtain ⟨hb0, hFrLt, ρ0, hm0, hPostF⟩ := buildSymFromSpec_sound hbs hPm hBind' hTfm hGm
                                    rcases symAssumeExpr_sound hb0 hm0 hpreAss hPreE with ⟨symW1, hW1Mem, ρW1, hagW1, hbW1, hleW1, hmW1⟩
                                    have hChkW1 := hChkW symW1 hW1Mem
                                    cases hBodyChk : symCheckStmt env specs pool true (some ⟨w.post, true, wspec.globals, fReqs, some wspec.returnKind⟩) w.body symW1 with
                                    | none => simp [hBodyChk] at hChkW1
                                    | some _ =>
                                      have hPbW : PostBounded symW1.nextId (some ⟨w.post, true, wspec.globals, fReqs, some wspec.returnKind⟩) :=
                                        fun q hq => Nat.lt_of_lt_of_le (hFrLt q hq) hleW1
                                      obtain ⟨hNePre, hOblsW, hPostW, _⟩ := ihS true (some ⟨w.post, true, wspec.globals, fReqs, some wspec.returnKind⟩)
                                        w.body symW1 ρW1 sCallee _ resW hbW1 hmW1 hPbW hBodyChk hBodyE
                                      have hOblsSoFar : ∀ o ∈ oblsA ++ [] ++ resW.obls, ObligationHolds env o :=
                                        hOblsAppend (hOblsAppend hOblsA (fun _ h => by cases h)) hOblsW
                                      cases hstW : resW.status with
                                      | preFailed => exact hNePre hstW
                                      | runtimeFail => exact hOblsSoFar
                                      | normal => exact hOblsSoFar
                                      | returned rvOpt =>
                                        cases rvOpt with
                                        | none => exact hOblsSoFar
                                        | some rv =>
                                          have hPostSafe := (hPostW (some rv) hstW).1 rfl (by intro hc; cases hc)
                                          rcases hPostSafe with ⟨hPostHolds, hPostGlob, hPostFields, hPostKind⟩
                                          rcases hPostKind rv rfl with ⟨rk, hrkEq, hRvKind⟩
                                          injection hrkEq with hrk; subst hrk
                                          let m := modifiesStmt env 16 true w.body
                                          by_cases hmUnk : m.unknownCall
                                          · simp [m, hmUnk] at hfz
                                          · simp only [m, hmUnk, Bool.false_eq_true, ↓reduceIte] at hfz
                                            have hmOk : m.unknownCall = false := by cases h : m.unknownCall with | false => rfl | true => simp [h] at hmUnk
                                            cases hfrRet : freshSymVal wspec.returnKind sym1.nextId with
                                            | none => simp [hfrRet] at hfz
                                            | some retPair =>
                                              rcases retPair with ⟨retSym, nid1⟩
                                              simp only [hfrRet] at hfz
                                              injection hfz with hzs; subst hzs
                                              have hRetLt := freshSymVal_lt hfrRet
                                              have hleRet : sym1.nextId ≤ nid1 := by rw [hRetLt.1]; exact Nat.le_succ _
                                              rcases assignFresh_sound (ρ := ρ1) hfrRet hRvKind with ⟨_, _, hagRet, hevRet⟩
                                              let ρR := ρ1.assignFresh sym1.nextId rv
                                              have hm1R : sym1.matches ρR s := matches_of_agreeLt hb1 hm1 hagRet
                                              have hCalleeMR : symCallee.matches ρR sCallee := matches_of_agreeLt hCalleeB hCalleeM hagRet
                                              have hFrameW := evalStmt_frame (d := 16) hBodyE
                                              rcases hFrameW hmOk with ⟨_, _, _, hfgW, hflW, hfllW, hffW⟩
                                              have hPresLW := evalStmt_preserves_local_has hBodyE
                                              let gRes := havocCallGlobals m.globals wspec.globals sym1.globals nid1
                                              let hRes := havocCallHeap m.createsThing m.fields callFields sym1 sym1.heap gRes.2
                                              obtain ⟨hleG, hltG, hmatchG⟩ := havocCallGlobals_props m.globals wspec.globals sym1.globals nid1
                                              obtain ⟨hleH, hltH, hmatchH⟩ := havocCallHeap_props m.createsThing m.fields callFields sym1 sym1.heap gRes.2
                                              obtain ⟨hmemL, hhasL, hmatchL⟩ := havocCallLocals_props m.locals boundLocals
                                              rcases hmatchG ρR sCallee resW.state
                                                (fun p hp => symValLt_mono hleRet (hb1.2.2.2.2.2.1 p hp)) hNdG hm1R.2.2.2.2.2.1 hfgW hPostGlob with ⟨ρG, hagG, hgsG⟩
                                              have hagRG : Valuation.agreeLt sym1.nextId ρ1 ρG := agreeLt_trans hagRet (agreeLt_mono hleRet hagG)
                                              have hm1G : sym1.matches ρG s := matches_of_agreeLt hb1 hm1 hagRG
                                              have hCalleeMG : symCallee.matches ρG sCallee := matches_of_agreeLt hCalleeB hCalleeM hagRG
                                              have hFieldsEnd : ∀ q ∈ callFields, q.2.2 ≠ .text →
                                                  ∃ v, resW.state.getField (ρG.thing q.1) q.2.1 = some v ∧ valKind v = q.2.2 := by
                                                intro q hq hnt
                                                rcases hCtfSound.2 q hq hnt with ⟨pname, hpfMem, hBndP⟩
                                                have hqLt : q.1 < sym1.nextId :=
                                                  checkCallThingFields_lt hCalleeB.2.2.2.2.2.2.1 wspec.thingFields callFields hctf q hq
                                                have hFields0 : ∀ r ∈ fReqs, ∃ v, resW.state.getField (ρ0.thing r.1) r.2.1 = some v ∧ valKind v = r.2.2 := by
                                                  intro r hr
                                                  have h1 := hPostFields r hr
                                                  rw [← hagW1.2.2 r.1 (hFrLt r hr)] at h1
                                                  exact h1
                                                rcases hPostF (pname, q.2.1, q.2.2) hpfMem resW.state hFields0 hnt with ⟨tidC, vC, hBndC, hFldC, hKndC⟩
                                                rw [hBoundEq, ← hArgsEval] at hBndC
                                                rw [hBndP] at hBndC; injection hBndC with h1; injection h1 with htidEq
                                                rw [← hagRG.2.2 q.1 hqLt, htidEq]
                                                exact ⟨vC, hFldC, hKndC⟩
                                              rcases hmatchH ρG s resW.state hm1G
                                                (fun p hp => ⟨Nat.lt_of_lt_of_le (hb1.2.2.2.2.2.2.2.1 p hp).1 (Nat.le_trans hleRet hleG),
                                                  symValLt_mono (Nat.le_trans hleRet hleG) (hb1.2.2.2.2.2.2.2.1 p hp).2⟩)
                                                hm1G.2.2.2.2.2.2.2.2.1 hffW hFieldsEnd with ⟨ρH, hagH, hhpH⟩
                                              have hagRH : Valuation.agreeLt sym1.nextId ρ1 ρH := agreeLt_trans hagRG (agreeLt_mono (Nat.le_trans hleRet hleG) hagH)
                                              have hagRetH : Valuation.agreeLt nid1 ρR ρH := agreeLt_trans hagG (agreeLt_mono hleG hagH)
                                              have hm1H : sym1.matches ρH s := matches_of_agreeLt hb1 hm1 hagRH
                                              have hCalleeMH : symCallee.matches ρH sCallee := matches_of_agreeLt hCalleeB hCalleeM hagRH
                                              let symEnd : SymState := {
                                                symCallee with
                                                globals := gRes.1
                                                locals := havocCallLocals m.locals boundLocals
                                                maybeLocals := m.letLocals
                                                heap := hRes.1
                                                answer := some retSym
                                                nextId := hRes.2
                                              }
                                              have hleAll : sym1.nextId ≤ hRes.2 := Nat.le_trans hleRet (Nat.le_trans hleG hleH)
                                              have hEndB : symEnd.bounded := by
                                                refine ⟨fun f hf => symLinLt_mono hleAll (hb1.1 f hf),
                                                  fun p hp => Nat.lt_of_lt_of_le (hb1.2.1 p hp) hleAll,
                                                  fun p hp => ⟨Nat.lt_of_lt_of_le (hb1.2.2.1 p hp).1 hleAll, Nat.lt_of_lt_of_le (hb1.2.2.1 p hp).2 hleAll⟩,
                                                  fun p hp => ⟨Nat.lt_of_lt_of_le (hb1.2.2.2.1 p hp).1 hleAll, Nat.lt_of_lt_of_le (hb1.2.2.2.1 p hp).2 hleAll⟩,
                                                  fun p hp => Nat.lt_of_lt_of_le (hb1.2.2.2.2.1 p hp) hleAll,
                                                  fun p hp => symValLt_mono hleH (hltG (fun a ha => symValLt_mono hleRet (hb1.2.2.2.2.2.1 a ha)) p hp),
                                                  fun p hp sv hsv => symValLt_mono hleAll (hCalleeB.2.2.2.2.2.2.1 (p.1, some sv) (hmemL p hp sv hsv) sv rfl),
                                                  hltH (fun a ha => ⟨Nat.lt_of_lt_of_le (hb1.2.2.2.2.2.2.2.1 a ha).1 (Nat.le_trans hleRet hleG),
                                                    symValLt_mono (Nat.le_trans hleRet hleG) (hb1.2.2.2.2.2.2.2.1 a ha).2⟩),
                                                  fun p hp => symValLt_mono hleAll (hb1.2.2.2.2.2.1 p hp),
                                                  fun p hp => ⟨Nat.lt_of_lt_of_le (hb1.2.2.2.2.2.2.2.1 p hp).1 hleAll, symValLt_mono hleAll (hb1.2.2.2.2.2.2.2.1 p hp).2⟩,
                                                  fun sv hans => by injection hans with h; subst h; exact symValLt_mono (Nat.le_trans hleG hleH) hRetLt.2⟩
                                              have hNdBnd : noDupKeys boundLocals = true := by
                                                dsimp only [boundLocals]; rw [hwParamsEq]
                                                exact noDupKeys_zip_some hNdP (by rw [← List.length_map (f := Prod.fst), ← hwParamsEq]; exact hlenEq)
                                              have hEndM : symEnd.matches ρH { resW.state with answer := some rv } := by
                                                refine ⟨hm1H.1, hm1H.2.1, hm1H.2.2.1, hm1H.2.2.2.1, hm1H.2.2.2.2.1, ?_, ?_, ?_, hhpH, ?_, ?_, ?_⟩
                                                · intro x sv hget
                                                  have hlt := hltG (fun a ha => symValLt_mono hleRet (hb1.2.2.2.2.2.1 a ha)) (x, sv) (assocGet_mem hget)
                                                  rw [← symVal_eval_agreeLt hagH hlt]
                                                  exact hgsG x sv hget
                                                · exact hmatchL ρH sCallee resW.state hNdBnd hCalleeMH.2.2.2.2.2.2.1 hflW hPresLW
                                                · intro x hfalse hNotLet
                                                  rw [hhasL x] at hfalse
                                                  exact hfllW x hNotLet (hCalleeMH.2.2.2.2.2.2.2.1 x hfalse (fun hc => by cases hc))
                                                · have hog := (hFrameW hmOk).1
                                                  rw [hog]; exact hm1H.2.2.2.2.2.1
                                                · intro p hp
                                                  have hoh := (hFrameW hmOk).2.1
                                                  have hOld := hm1H.2.2.2.2.2.2.2.2.1 p hp
                                                  unfold State.getOldField; rw [hoh]; exact hOld
                                                · intro sv hans; injection hans with h; subst h
                                                  rw [← symVal_eval_agreeLt hagRetH hRetLt.2, hevRet]
                                              rcases symAssumeExpr_sound_or_keep (pool := pool) hEndB hEndM hPostHolds with ⟨sp, hspMem, ρP, hagP, hspB, hleP, hspM⟩
                                              have hag1P : Valuation.agreeLt sym1.nextId ρ1 ρP := agreeLt_trans hagRH (agreeLt_mono hleAll hagP)
                                              have hm1P : sym1.matches ρP s := matches_of_agreeLt hb1 hm1 hag1P
                                              have hle1P : sym1.nextId ≤ sp.nextId := Nat.le_trans hleAll hleP
                                              let symOut : SymState := {
                                                sym1 with
                                                linFacts := sp.linFacts
                                                boolFacts := sp.boolFacts
                                                thingEqs := sp.thingEqs
                                                thingNeqs := sp.thingNeqs
                                                namedThings := sp.namedThings
                                                nextId := sp.nextId
                                              }
                                              dsimp only
                                              refine ⟨hOblsAppend hOblsSoFar (fun o ho => by cases ho with | head => exact hPostHolds | tail _ h => cases h),
                                                retSym, symOut,
                                                hsub _ (List.mem_map.mpr ⟨sp, hspMem, rfl⟩), ρP,
                                                agreeLt_trans hag1 (agreeLt_mono hle1 hag1P), ?_, Nat.le_trans hle1 hle1P,
                                                symValLt_mono (Nat.le_trans (Nat.le_trans hleG hleH) hleP) hRetLt.2, ?_,
                                                by rw [← symVal_eval_agreeLt (agreeLt_trans hagRetH (agreeLt_mono (Nat.le_trans hleG hleH) hagP)) hRetLt.2, hevRet]⟩
                                              · refine ⟨hspB.1, hspB.2.1, hspB.2.2.1, hspB.2.2.2.1, hspB.2.2.2.2.1,
                                                  fun p hp => symValLt_mono hle1P (hb1.2.2.2.2.2.1 p hp),
                                                  fun p hp sv hsv => symValLt_mono hle1P (hb1.2.2.2.2.2.2.1 p hp sv hsv),
                                                  fun p hp => ⟨Nat.lt_of_lt_of_le (hb1.2.2.2.2.2.2.2.1 p hp).1 hle1P, symValLt_mono hle1P (hb1.2.2.2.2.2.2.2.1 p hp).2⟩,
                                                  fun p hp => symValLt_mono hle1P (hb1.2.2.2.2.2.2.2.2.1 p hp),
                                                  fun p hp => ⟨Nat.lt_of_lt_of_le (hb1.2.2.2.2.2.2.2.2.2.1 p hp).1 hle1P, symValLt_mono hle1P (hb1.2.2.2.2.2.2.2.2.2.1 p hp).2⟩,
                                                  fun sv hans => symValLt_mono hle1P (hb1.2.2.2.2.2.2.2.2.2.2 sv hans)⟩
                                              · exact ⟨hspM.1, hspM.2.1, hspM.2.2.1, hspM.2.2.2.1, hspM.2.2.2.2.1, hm1P.2.2.2.2.2⟩
    · intro es sym ρ s outs hb hm hsel
      cases es with
      | nil =>
        simp only [symEvalExprList] at hsel; injection hsel with ho; subst ho
        simp only [evalExprList]
        exact ⟨(fun _ h => by cases h), [], sym, List.Mem.head _, ρ, agreeLt_refl _ _, hb, Nat.le_refl _, (fun _ h => by cases h), hm, rfl⟩
      | cons e rest =>
        simp only [symEvalExprList] at hsel
        cases he : symEvalExpr env specs pool sym e with
        | none => simp [he] at hsel
        | some evs =>
          simp only [he] at hsel
          have hE := ihE e sym ρ s evs hb hm he
          simp only [evalExprList]
          cases h1 : evalExpr env k e s with
          | outOfFuel => trivial
          | preFailed obls1 => rw [h1] at hE; exact hE
          | runtimeFail obls1 => rw [h1] at hE; exact hE
          | ok v obls1 =>
            rw [h1] at hE
            rcases hE with ⟨hObls1, sv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
            rcases optFlatMap_mem hsel hmem1 with ⟨zs, hfz, hsub⟩
            cases hr : symEvalExprList env specs pool rest sym1 with
            | none => simp [hr] at hfz
            | some rvs =>
              simp only [hr] at hfz; injection hfz with hzs; subst hzs
              have hR := ihEL rest sym1 ρ1 s rvs hb1 hm1 hr
              cases h2 : evalExprList env k rest s with
              | outOfFuel => trivial
              | preFailed obls2 => rw [h2] at hR; exact hR
              | runtimeFail obls2 => rw [h2] at hR; exact hOblsAppend hObls1 hR
              | ok vs obls2 =>
                rw [h2] at hR
                rcases hR with ⟨hObls2, svs, sym2, hmem2, ρ2, hag2, hb2, hle2, hlt2, hm2, hval2⟩
                refine ⟨hOblsAppend hObls1 hObls2, sv :: svs, sym2,
                  hsub _ (List.mem_map.mpr ⟨(svs, sym2), hmem2, rfl⟩),
                  ρ2, agreeLt_trans hag1 (agreeLt_mono hle1 hag2), hb2, Nat.le_trans hle1 hle2, ?_, hm2, ?_⟩
                · intro x hx
                  cases hx with
                  | head => exact symValLt_mono hle2 hlt1
                  | tail _ hIn => exact hlt2 x hIn
                · simp only [List.map, ← symVal_eval_agreeLt hag2 hlt1, hval1, hval2]
    · intro fs sym ρ s outs hb hm hsf
      cases fs with
      | nil =>
        simp only [symEvalFields] at hsf; injection hsf with ho; subst ho
        simp only [evalFields]
        exact ⟨(fun _ h => by cases h), [], sym, List.Mem.head _, ρ, agreeLt_refl _ _, hb, Nat.le_refl _, (fun _ h => by cases h), hm, rfl⟩
      | cons pair rest =>
        rcases pair with ⟨fn, e⟩
        simp only [symEvalFields] at hsf
        cases he : symEvalExpr env specs pool sym e with
        | none => simp [he] at hsf
        | some evs =>
          simp only [he] at hsf
          have hE := ihE e sym ρ s evs hb hm he
          simp only [evalFields]
          cases h1 : evalExpr env k e s with
          | outOfFuel => trivial
          | preFailed obls1 => rw [h1] at hE; exact hE
          | runtimeFail obls1 => rw [h1] at hE; exact hE
          | ok v obls1 =>
            rw [h1] at hE
            rcases hE with ⟨hObls1, sv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
            rcases optFlatMap_mem hsf hmem1 with ⟨zs, hfz, hsub⟩
            cases hr : symEvalFields env specs pool rest sym1 with
            | none => simp [hr] at hfz
            | some rvs =>
              simp only [hr] at hfz; injection hfz with hzs; subst hzs
              have hR := ihF rest sym1 ρ1 s rvs hb1 hm1 hr
              cases h2 : evalFields env k rest s with
              | outOfFuel => trivial
              | preFailed obls2 => rw [h2] at hR; exact hR
              | runtimeFail obls2 => rw [h2] at hR; exact hOblsAppend hObls1 hR
              | ok kvs obls2 =>
                rw [h2] at hR
                rcases hR with ⟨hObls2, skvs, sym2, hmem2, ρ2, hag2, hb2, hle2, hlt2, hm2, hval2⟩
                refine ⟨hOblsAppend hObls1 hObls2, (fn, sv) :: skvs, sym2,
                  hsub _ (List.mem_map.mpr ⟨(skvs, sym2), hmem2, rfl⟩),
                  ρ2, agreeLt_trans hag1 (agreeLt_mono hle1 hag2), hb2, Nat.le_trans hle1 hle2, ?_, hm2, ?_⟩
                · intro x hx
                  cases hx with
                  | head => exact symValLt_mono hle2 hlt1
                  | tail _ hIn => exact hlt2 x hIn
                · simp only [List.map, ← symVal_eval_agreeLt hag2 hlt1, hval1, hval2]
    · intro inCall postOpt n invOpt body sym ρ s outs res hb hm hpb hchk hev
      cases n with
      | zero =>
        simp only [symCheckRepeatUnroll] at hchk; injection hchk with ho; subst ho
        simp only [evalRepeat] at hev; injection hev with hr; subst hr
        refine ⟨(by intro hc; cases hc), (fun _ h => by cases h),
          postSafeOpt_of_nonReturn (fun _ h => by cases h), ?_⟩
        intro _; exact ⟨sym, List.Mem.head _, ρ, agreeLt_refl _ _, hb, Nat.le_refl _, hm⟩
      | succ m =>
        simp only [symCheckRepeatUnroll] at hchk
        simp only [evalRepeat] at hev
        cases hsb : symCheckStmt env specs pool inCall postOpt body sym with
        | none => simp [hsb] at hchk
        | some afterBody =>
          simp only [hsb] at hchk
          cases h1 : evalStmt env k inCall body s with
          | none => simp [h1] at hev
          | some res1 =>
            simp only [h1] at hev
            obtain ⟨hNe1, hObls1, hPost1, hNorm1⟩ := ihS inCall postOpt body sym ρ s afterBody res1 hb hm hpb hsb h1
            cases hst1 : res1.status with
            | preFailed => exact False.elim (hNe1 hst1)
            | runtimeFail =>
              simp only [hst1] at hev; injection hev with hr; subst hr
              exact ⟨hNe1, hObls1, hPost1, fun h => by rw [hst1] at h; cases h⟩
            | returned rv =>
              simp only [hst1] at hev; injection hev with hr; subst hr
              exact ⟨hNe1, hObls1, hPost1, fun h => by rw [hst1] at h; cases h⟩
            | normal =>
              simp only [hst1] at hev
              rcases hNorm1 hst1 with ⟨symA, hmemA, ρA, hagA, hbA, hleA, hmA⟩
              rcases optFlatMap_mem hchk hmemA with ⟨zs, hfz, hsub⟩
              have hInvObl : ∀ o ∈ (match invOpt with | some inv => [Obligation.mk inv res1.state] | none => []), ObligationHolds env o := by
                cases invOpt with
                | none => intro _ h; cases h
                | some inv =>
                  by_cases hi : !symCheckCond pool symA inv
                  · simp [hi] at hfz
                  · have hiOk : symCheckCond pool symA inv = true := by cases h : symCheckCond pool symA inv with | true => rfl | false => simp [h] at hi
                    intro o ho; cases ho with | head => exact symCheckCond_sound hbA hmA hiOk env | tail _ h => cases h
              have hfz' : symCheckRepeatUnroll (symCheckStmt env specs pool inCall postOpt body) pool invOpt m symA = some zs := by
                cases invOpt with
                | none => simpa using hfz
                | some inv =>
                  by_cases hi : !symCheckCond pool symA inv
                  · simp [hi] at hfz
                  · simpa [hi] using hfz
              cases h2 : evalRepeat env k inCall m invOpt body res1.state with
              | none => simp [h2] at hev
              | some res2 =>
                simp only [h2] at hev; injection hev with hr; subst hr
                obtain ⟨hNe2, hObls2, hPost2, hNorm2⟩ := ihRU inCall postOpt m invOpt body symA ρA res1.state zs res2
                  hbA hmA (postBounded_mono hleA hpb) hfz' h2
                refine ⟨hNe2, hOblsAppend (hOblsAppend hObls1 hInvObl) hObls2,
                  postSafeOpt_with_obls (postSafeOpt_agreeLt hpb hagA hPost2), ?_⟩
                · intro hnorm2
                  rcases hNorm2 hnorm2 with ⟨sym', hmem', ρ', hag', hb', hle', hm'⟩
                  exact ⟨sym', hsub _ hmem', ρ', agreeLt_trans hagA (agreeLt_mono hleA hag'), hb', Nat.le_trans hleA hle', hm'⟩
    · intro inCall postOpt n inv body sym symH reqs loopStates ρ s sCur res hb hm hpb hhav hass hbodyOk hfr hpres hreqs hInvCur hev
      obtain ⟨hmOk, hbH, hleH, hFrLt, _, hReenter⟩ := havocLoop_sound hb hhav
      cases n with
      | zero =>
        simp only [evalRepeat] at hev; injection hev with hr; subst hr
        rcases hReenter ρ s sCur hm hfr hpres hreqs with ⟨ρH, hagH, hmH⟩
        rcases hInvCur.1 with ⟨fI, hevI⟩
        rcases symAssumeExpr_sound hbH hmH hass hevI with ⟨symL, hLMem, ρL, hagL, hbL, hleL, hmL⟩
        refine ⟨(by intro hc; cases hc), (fun _ h => by cases h),
          postSafeOpt_of_nonReturn (fun _ h => by cases h), ?_⟩
        intro _
        exact ⟨symL, hLMem, ρL, agreeLt_trans hagH (agreeLt_mono hleH hagL), hbL, Nat.le_trans hleH hleL, hmL⟩
      | succ m =>
        simp only [evalRepeat] at hev
        rcases hReenter ρ s sCur hm hfr hpres hreqs with ⟨ρH, hagH, hmH⟩
        rcases hInvCur.1 with ⟨fI, hevI⟩
        rcases symAssumeExpr_sound hbH hmH hass hevI with ⟨symL, hLMem, ρL, hagL, hbL, hleL, hmL⟩
        have hagAll : Valuation.agreeLt sym.nextId ρ ρL := agreeLt_trans hagH (agreeLt_mono hleH hagL)
        have hleAll : sym.nextId ≤ symL.nextId := Nat.le_trans hleH hleL
        rcases hbodyOk symL hLMem with ⟨afterBody, hsb, hAfterAll⟩
        cases h1 : evalStmt env k inCall body sCur with
        | none => simp [h1] at hev
        | some res1 =>
          simp only [h1] at hev
          obtain ⟨hNe1, hObls1, hPost1, hNorm1⟩ := ihS inCall postOpt body symL ρL sCur afterBody res1 hbL hmL (postBounded_mono hleAll hpb) hsb h1
          cases hst1 : res1.status with
          | preFailed => exact False.elim (hNe1 hst1)
          | runtimeFail =>
            simp only [hst1] at hev; injection hev with hr; subst hr
            exact ⟨hNe1, hObls1, postSafeOpt_agreeLt hpb hagAll hPost1, fun h => by rw [hst1] at h; cases h⟩
          | returned rv =>
            simp only [hst1] at hev; injection hev with hr; subst hr
            exact ⟨hNe1, hObls1, postSafeOpt_agreeLt hpb hagAll hPost1, fun h => by rw [hst1] at h; cases h⟩
          | normal =>
            simp only [hst1] at hev
            rcases hNorm1 hst1 with ⟨symA, hmemA, ρA, hagA, hbA, hleA, hmA⟩
            have hA := List.all_eq_true.mp hAfterAll symA hmemA
            simp only [Bool.and_eq_true] at hA
            have hInv1 := symCheckCond_sound hbA hmA hA.1 env
            have hReqs1 := symMeetsLoopReqs_sound hmA hA.2 (agreeLt_trans hagAll (agreeLt_mono hleAll hagA)) hFrLt
            have hFr1 := framePreserved_trans hfr (evalStmt_frame (d := 16) h1)
            have hPres1 : ∀ x, assocHas s.locals x = true → assocHas res1.state.locals x = true :=
              fun x hx => evalStmt_preserves_local_has h1 x (hpres x hx)
            cases h2 : evalRepeat env k inCall m (some inv) body res1.state with
            | none => simp [h2] at hev
            | some res2 =>
              simp only [h2] at hev; injection hev with hr; subst hr
              obtain ⟨hNe2, hObls2, hPost2, hNorm2⟩ := ihRI inCall postOpt m inv body sym symH reqs loopStates ρ s res1.state res2
                hb hm hpb hhav hass hbodyOk hFr1 hPres1 hReqs1 hInv1 h2
              exact ⟨hNe2, hOblsAppend (hOblsAppend hObls1 (fun o ho => by cases ho with | head => exact hInv1 | tail _ h => cases h)) hObls2,
                postSafeOpt_with_obls hPost2, hNorm2⟩
    · intro inCall postOpt cond inv measure body sym symH reqs invStates exitOuts ρ s sCur res hb hm hpb hhav hass hloopChk hfr hpres hreqs hInvCur hev
      obtain ⟨hmOk, hbH, hleH, hFrLt, _, hReenter⟩ := havocLoop_sound hb hhav
      simp only [evalWhile] at hev
      rcases hReenter ρ s sCur hm hfr hpres hreqs with ⟨ρH, hagH, hmH⟩
      rcases hInvCur.1 with ⟨fI, hevI⟩
      rcases symAssumeExpr_sound hbH hmH hass hevI with ⟨symI, hIMem, ρI, hagI, hbI, hleI, hmI⟩
      have hagAll : Valuation.agreeLt sym.nextId ρ ρI := agreeLt_trans hagH (agreeLt_mono hleH hagI)
      have hleAll : sym.nextId ≤ symI.nextId := Nat.le_trans hleH hleI
      rcases optFlatMap_mem hloopChk hIMem with ⟨zsI, hfzI, hsubI⟩
      cases hc : symEvalExpr env specs pool symI cond with
      | none => simp [hc] at hfzI
      | some cvs =>
        simp only [hc] at hfzI
        have hC := ihE cond symI ρI sCur cvs hbI hmI hc
        cases hcE : evalExpr env k cond sCur with
        | outOfFuel => simp [hcE] at hev
        | preFailed oblsC => rw [hcE] at hC; exact False.elim hC
        | runtimeFail oblsC =>
          rw [hcE] at hC
          simp only [hcE] at hev; injection hev with hr; subst hr
          exact ⟨(by intro hc; cases hc), hC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
        | ok cv oblsC =>
          rw [hcE] at hC
          rcases hC with ⟨hOblsC, scv, symI1, hmemC, ρI1, hagI1, hbI1, hleI1, hltC, hmI1, hvalC⟩
          rcases optFlatMap_mem hfzI hmemC with ⟨zsC, hfzC, hsubC⟩
          have hagAll1 : Valuation.agreeLt sym.nextId ρ ρI1 := agreeLt_trans hagAll (agreeLt_mono hleAll hagI1)
          have hleAll1 : sym.nextId ≤ symI1.nextId := Nat.le_trans hleAll hleI1
          cases scv with
          | bool b =>
            simp only at hfzC
            by_cases hOkB : (symAssumeBool pool true b symI1).all (fun symB =>
              match symEvalPureList pool true symB measure with
              | none => false
              | some m0s =>
                m0s.all (fun (mv0, symM0) =>
                  match mv0 with
                  | .num m0 =>
                    symEntails pool symM0 (.lin ⟨m0, false⟩) &&
                    match symCheckStmt env specs pool inCall postOpt body symM0 with
                    | none => false
                    | some afterBody =>
                      afterBody.all (fun symA =>
                        symCheckCond pool symA inv &&
                        symMeetsLoopReqs reqs symA &&
                        match symEvalPureList pool true symA measure with
                        | none => false
                        | some m1s =>
                          m1s.all (fun (mv1, symM1) =>
                            match mv1 with
                            | .num m1 => symEntails pool symM1 (.lin ⟨m0.sub (m1.add (LinExpr.ofRat 1)), false⟩)
                            | _ => false))
                  | _ => false))
            · simp only [hOkB, ↓reduceIte] at hfzC; injection hfzC with hzsC; subst hzsC
              have hcv : cv = .bool (b.eval ρI1) := hvalC.symm
              rw [hcE, hcv] at hev
              cases hbv : b.eval ρI1 with
              | false =>
                simp only [hbv] at hev; injection hev with hr; subst hr
                rcases symAssumeBool_sound pool ρI1 sCur b false symI1 hmI1 hbv with ⟨symEx, hExMem, hmEx⟩
                have hbEx := symAssumeBool_bounded pool b false symI1 symEx hbI1 hltC hExMem
                refine ⟨(by intro hc; cases hc), hOblsC, postSafeOpt_of_nonReturn (fun _ h => by cases h), ?_⟩
                intro _
                exact ⟨symEx, hsubI _ (hsubC _ hExMem), ρI1, hagAll1, hbEx.1, by rw [hbEx.2]; exact hleAll1, hmEx⟩
              | true =>
                simp only [hbv] at hev
                rcases symAssumeBool_sound pool ρI1 sCur b true symI1 hmI1 hbv with ⟨symB, hBMem, hmB⟩
                have hbB := symAssumeBool_bounded pool b true symI1 symB hbI1 hltC hBMem
                have hBAll := List.all_eq_true.mp hOkB symB hBMem
                cases hm0 : symEvalPureList pool true symB measure with
                | none => simp [hm0] at hBAll
                | some m0s =>
                  simp only [hm0, List.all_eq_true] at hBAll
                  cases symEvalPureList_sound env pool true measure symB ρI1 sCur m0s hbB.1 hmB hm0 (exprDepth measure) (Nat.le_refl _) with
                  | inr hrf => cases hrf.1
                  | inl hokM =>
                    rcases hokM with ⟨_, _, mv0, symM0, hM0Mem, ρM0, hagM0, hbM0, hleM0, _, hmM0, _⟩
                    have hM0All := hBAll (mv0, symM0) hM0Mem
                    cases mv0 with
                    | num m0 =>
                      simp only [Bool.and_eq_true] at hM0All
                      cases hsb : symCheckStmt env specs pool inCall postOpt body symM0 with
                      | none => simp [hsb] at hM0All
                      | some afterBody =>
                        simp only [hsb, List.all_eq_true] at hM0All
                        have hleAllB : sym.nextId ≤ symM0.nextId := Nat.le_trans hleAll1 (by rw [← hbB.2]; exact hleM0)
                        have hagAllB : Valuation.agreeLt sym.nextId ρ ρM0 :=
                          agreeLt_trans hagAll1 (agreeLt_mono (by rw [hbB.2]; exact hleAll1) hagM0)
                        cases h1 : evalStmt env k inCall body sCur with
                        | none => simp [h1] at hev
                        | some res1 =>
                          simp only [h1] at hev
                          obtain ⟨hNe1, hObls1, hPost1, hNorm1⟩ := ihS inCall postOpt body symM0 ρM0 sCur afterBody res1
                            hbM0 hmM0 (postBounded_mono hleAllB hpb) hsb h1
                          cases hst1 : res1.status with
                          | preFailed => exact False.elim (hNe1 hst1)
                          | runtimeFail =>
                            simp only [hst1] at hev; injection hev with hr; subst hr
                            exact ⟨(by intro hc; cases hc), hOblsAppend hOblsC hObls1,
                              postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
                          | returned rv =>
                            simp only [hst1] at hev; injection hev with hr; subst hr
                            exact ⟨(by intro hc; cases hc), hOblsAppend hOblsC hObls1,
                              postSafeOpt_with_obls (postSafeOpt_agreeLt hpb hagAllB (by rw [← hst1]; exact hPost1)), fun h => by cases h⟩
                          | normal =>
                            simp only [hst1] at hev
                            rcases hNorm1 hst1 with ⟨symA, hAMem, ρA, hagA, hbA, hleA, hmA⟩
                            have hAAll := hM0All.2 symA hAMem
                            simp only [Bool.and_eq_true] at hAAll
                            have hInv1 := symCheckCond_sound hbA hmA hAAll.1.1 env
                            have hReqs1 := symMeetsLoopReqs_sound hmA hAAll.1.2 (agreeLt_trans hagAllB (agreeLt_mono hleAllB hagA)) hFrLt
                            have hFr1 := framePreserved_trans hfr (evalStmt_frame (d := 16) h1)
                            have hPres1 : ∀ x, assocHas s.locals x = true → assocHas res1.state.locals x = true :=
                              fun x hx => evalStmt_preserves_local_has h1 x (hpres x hx)
                            cases h2 : evalWhile env k inCall cond inv measure body res1.state with
                            | none => simp [h2] at hev
                            | some res2 =>
                              simp only [h2] at hev; injection hev with hr; subst hr
                              obtain ⟨hNe2, hObls2, hPost2, hNorm2⟩ := ihW inCall postOpt cond inv measure body sym symH reqs invStates exitOuts ρ s res1.state res2
                                hb hm hpb hhav hass hloopChk hFr1 hPres1 hReqs1 hInv1 h2
                              exact ⟨hNe2,
                                hOblsAppend (hOblsAppend (hOblsAppend hOblsC hObls1) (fun o ho => by cases ho with | head => exact hInv1 | tail _ h => cases h)) hObls2,
                                postSafeOpt_with_obls hPost2, hNorm2⟩
                    | _ => simp at hM0All
            · simp [hOkB] at hfzC
          | num _ =>
            rw [hcE, ← hvalC] at hev; injection hev with hr; subst hr
            exact ⟨(by intro hc; cases hc), hOblsC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
          | text _ =>
            rw [hcE, ← hvalC] at hev; injection hev with hr; subst hr
            exact ⟨(by intro hc; cases hc), hOblsC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
          | thing _ =>
            rw [hcE, ← hvalC] at hev; injection hev with hr; subst hr
            exact ⟨(by intro hc; cases hc), hOblsC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
    · intro inCall postOpt st sym ρ s outs res hb hm hpb hchk hev
      cases st with
      | skip =>
        simp only [symCheckStmt] at hchk; injection hchk with ho; subst ho
        simp only [evalStmt] at hev; injection hev with hr; subst hr
        exact ⟨(by intro hc; cases hc), (fun _ h => by cases h), postSafeOpt_of_nonReturn (fun _ h => by cases h),
          fun _ => ⟨sym, List.Mem.head _, ρ, agreeLt_refl _ _, hb, Nat.le_refl _, hm⟩⟩
      | assignVar x e isLet =>
        simp only [symCheckStmt] at hchk
        simp only [evalStmt] at hev
        cases he : symEvalExpr env specs pool sym e with
        | none => simp [he] at hchk
        | some evs =>
          simp only [he] at hchk; injection hchk with ho; subst ho
          have hE := ihE e sym ρ s evs hb hm he
          cases h1 : evalExpr env k e s with
          | outOfFuel => simp [h1] at hev
          | preFailed _ => rw [h1] at hE; exact False.elim hE
          | runtimeFail obls =>
            rw [h1] at hE; simp only [h1] at hev; injection hev with hr; subst hr
            exact ⟨(by intro hc; cases hc), hE, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
          | ok v obls =>
            rw [h1] at hE; simp only [h1] at hev; injection hev with hr; subst hr
            rcases hE with ⟨hObls, sv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
            have hsb := symSetVar_bounded (x := x) (isLet := isLet) (inCall := inCall) hb1 hlt1
            refine ⟨(by intro hc; cases hc), hObls, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun _ => ?_⟩
            refine ⟨sym1.setVar x sv isLet inCall, List.mem_map.mpr ⟨(sv, sym1), hmem1, rfl⟩,
              ρ1, hag1, hsb.1, by rw [hsb.2]; exact hle1, ?_⟩
            rw [← hval1]
            exact symSetVar_sound hm1 x sv isLet inCall
      | assignField target f e =>
        simp only [symCheckStmt] at hchk
        simp only [evalStmt] at hev
        cases ht : symEvalExpr env specs pool sym target with
        | none => simp [ht] at hchk
        | some ts =>
          simp only [ht] at hchk
          have hT := ihE target sym ρ s ts hb hm ht
          cases h1 : evalExpr env k target s with
          | outOfFuel => simp [h1] at hev
          | preFailed _ => rw [h1] at hT; exact False.elim hT
          | runtimeFail obls1 =>
            rw [h1] at hT; simp only [h1] at hev; injection hev with hr; subst hr
            exact ⟨(by intro hc; cases hc), hT, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
          | ok tv obls1 =>
            rw [h1] at hT
            rcases hT with ⟨hObls1, stv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
            rcases optFlatMap_mem hchk hmem1 with ⟨zs1, hfz1, hsub1⟩
            cases stv with
            | thing tid =>
              simp only at hfz1
              cases he : symEvalExpr env specs pool sym1 e with
              | none => simp [he] at hfz1
              | some evs =>
                simp only [he] at hfz1; injection hfz1 with hzs1; subst hzs1
                have hE := ihE e sym1 ρ1 s evs hb1 hm1 he
                rw [h1, ← hval1] at hev
                simp only [SymVal.eval] at hev
                cases h2 : evalExpr env k e s with
                | outOfFuel => simp [h2] at hev
                | preFailed _ => rw [h2] at hE; exact False.elim hE
                | runtimeFail obls2 =>
                  rw [h2] at hE; simp only [h2] at hev; injection hev with hr; subst hr
                  exact ⟨(by intro hc; cases hc), hOblsAppend hObls1 hE, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
                | ok v obls2 =>
                  rw [h2] at hE; simp only [h2] at hev
                  rcases hE with ⟨hObls2, sv, sym2, hmem2, ρ2, hag2, hb2, hle2, hlt2, hm2, hval2⟩
                  have htidEq : ρ1.thing tid = ρ2.thing tid := hag2.2.2 tid hlt1
                  rw [htidEq, ← hval2] at hev
                  cases hsf : s.setField (ρ2.thing tid) f (sv.eval ρ2) with
                  | none =>
                    simp only [hsf] at hev; injection hev with hr; subst hr
                    exact ⟨(by intro hc; cases hc), hOblsAppend hObls1 hObls2, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
                  | some s' =>
                    simp only [hsf] at hev; injection hev with hr; subst hr
                    rcases symWriteField_sound pool ρ2 s s' tid f sv hsf 8 sym2 hm2 with ⟨sym3, hmem3, hm3⟩
                    have hb3 := symWriteField_bounded pool tid f sv 8 sym2 sym3 hb2 (Nat.lt_of_lt_of_le hlt1 hle2) hlt2 hmem3
                    refine ⟨(by intro hc; cases hc), hOblsAppend hObls1 hObls2, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun _ => ?_⟩
                    exact ⟨sym3, hsub1 _ (List.mem_flatMap.mpr ⟨(sv, sym2), hmem2, hmem3⟩),
                      ρ2, agreeLt_trans hag1 (agreeLt_mono hle1 hag2), hb3.1, by rw [hb3.2]; exact Nat.le_trans hle1 hle2, hm3⟩
            | num _ =>
              rw [h1, ← hval1] at hev; injection hev with hr; subst hr
              exact ⟨(by intro hc; cases hc), hObls1, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
            | bool _ =>
              rw [h1, ← hval1] at hev; injection hev with hr; subst hr
              exact ⟨(by intro hc; cases hc), hObls1, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
            | text _ =>
              rw [h1, ← hval1] at hev; injection hev with hr; subst hr
              exact ⟨(by intro hc; cases hc), hObls1, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
      | createThing tid fs =>
        simp only [symCheckStmt] at hchk
        simp only [evalStmt] at hev
        cases hfs : symEvalFields env specs pool fs sym with
        | none => simp [hfs] at hchk
        | some fStates =>
          simp only [hfs] at hchk
          have hF := ihF fs sym ρ s fStates hb hm hfs
          cases h1 : evalFields env k fs s with
          | outOfFuel => simp [h1] at hev
          | preFailed _ => rw [h1] at hF; exact False.elim hF
          | runtimeFail obls =>
            rw [h1] at hF; simp only [h1] at hev; injection hev with hr; subst hr
            exact ⟨(by intro hc; cases hc), hF, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
          | ok kvs obls =>
            rw [h1] at hF; simp only [h1] at hev; injection hev with hr; subst hr
            rcases hF with ⟨hObls, skvs, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
            rcases optFlatMap_mem hchk hmem1 with ⟨zs, hfz, hsub⟩
            cases hcr : symCreateThing tid skvs sym1 with
            | none => simp [hcr] at hfz
            | some sym2 =>
              simp only [hcr] at hfz; injection hfz with hzs; subst hzs
              obtain ⟨hag2, hb2, hn2, hm2⟩ := symCreateThing_sound hb1 hm1 hlt1 hcr
              refine ⟨(by intro hc; cases hc), hObls, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun _ => ?_⟩
              refine ⟨sym2, hsub _ (List.Mem.head _), ρ1.setThing sym1.nextId tid,
                agreeLt_trans hag1 (agreeLt_mono hle1 hag2), hb2, by rw [hn2]; exact Nat.le_trans hle1 (Nat.le_succ _), ?_⟩
              rw [← hval1]; exact hm2
      | seq s1 s2 =>
        simp only [symCheckStmt] at hchk
        simp only [evalStmt] at hev
        cases hs1 : symCheckStmt env specs pool inCall postOpt s1 sym with
        | none => simp [hs1] at hchk
        | some mid =>
          simp only [hs1] at hchk
          cases h1 : evalStmt env k inCall s1 s with
          | none => simp [h1] at hev
          | some res1 =>
            simp only [h1] at hev
            obtain ⟨hNe1, hObls1, hPost1, hNorm1⟩ := ihS inCall postOpt s1 sym ρ s mid res1 hb hm hpb hs1 h1
            cases hst1 : res1.status with
            | preFailed => exact False.elim (hNe1 hst1)
            | runtimeFail =>
              simp only [hst1] at hev; injection hev with hr; subst hr
              exact ⟨hNe1, hObls1, hPost1, fun h => by rw [hst1] at h; cases h⟩
            | returned rv =>
              simp only [hst1] at hev; injection hev with hr; subst hr
              exact ⟨hNe1, hObls1, hPost1, fun h => by rw [hst1] at h; cases h⟩
            | normal =>
              simp only [hst1] at hev
              rcases hNorm1 hst1 with ⟨sym1, hmem1, ρ1, hag1, hb1, hle1, hm1⟩
              rcases optFlatMap_mem hchk hmem1 with ⟨zs, hfz, hsub⟩
              cases h2 : evalStmt env k inCall s2 res1.state with
              | none => simp [h2] at hev
              | some res2 =>
                simp only [h2] at hev; injection hev with hr; subst hr
                obtain ⟨hNe2, hObls2, hPost2, hNorm2⟩ := ihS inCall postOpt s2 sym1 ρ1 res1.state zs res2
                  hb1 hm1 (postBounded_mono hle1 hpb) hfz h2
                refine ⟨hNe2, hOblsAppend hObls1 hObls2,
                  postSafeOpt_with_obls (postSafeOpt_agreeLt hpb hag1 hPost2), ?_⟩
                intro hnorm2
                rcases hNorm2 hnorm2 with ⟨sym2, hmem2, ρ2, hag2, hb2, hle2, hm2⟩
                exact ⟨sym2, hsub _ hmem2, ρ2, agreeLt_trans hag1 (agreeLt_mono hle1 hag2), hb2, Nat.le_trans hle1 hle2, hm2⟩
      | ifElse cond yesB noB =>
        simp only [symCheckStmt] at hchk
        simp only [evalStmt] at hev
        cases hc : symEvalExpr env specs pool sym cond with
        | none => simp [hc] at hchk
        | some cvs =>
          simp only [hc] at hchk
          have hC := ihE cond sym ρ s cvs hb hm hc
          cases h1 : evalExpr env k cond s with
          | outOfFuel => simp [h1] at hev
          | preFailed _ => rw [h1] at hC; exact False.elim hC
          | runtimeFail oblsC =>
            rw [h1] at hC; simp only [h1] at hev; injection hev with hr; subst hr
            exact ⟨(by intro hc; cases hc), hC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
          | ok cv oblsC =>
            rw [h1] at hC
            rcases hC with ⟨hOblsC, scv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
            rcases optFlatMap_mem hchk hmem1 with ⟨zs, hfz, hsub⟩
            cases scv with
            | bool b =>
              simp only at hfz
              cases hys : optFlatMap (symCheckStmt env specs pool inCall postOpt yesB) (symAssumeBool pool true b sym1) with
              | none => simp [hys] at hfz
              | some ys =>
                cases hns : optFlatMap (symCheckStmt env specs pool inCall postOpt noB) (symAssumeBool pool false b sym1) with
                | none => simp [hys, hns] at hfz
                | some ns =>
                  simp only [hys, hns] at hfz; injection hfz with hzs; subst hzs
                  rw [h1, ← hval1] at hev
                  cases hbv : b.eval ρ1 with
                  | true =>
                    simp only [SymVal.eval, hbv] at hev
                    rcases symAssumeBool_sound pool ρ1 s b true sym1 hm1 hbv with ⟨sY, hsYMem, hsYm⟩
                    have hsYb := symAssumeBool_bounded pool b true sym1 sY hb1 hlt1 hsYMem
                    rcases optFlatMap_mem hys hsYMem with ⟨zsY, hfzY, hsubY⟩
                    cases h2 : evalStmt env k inCall yesB s with
                    | none => simp [h2] at hev
                    | some resB =>
                      simp only [h2] at hev; injection hev with hr; subst hr
                      have hleY : sym.nextId ≤ sY.nextId := by rw [hsYb.2]; exact hle1
                      obtain ⟨hNeB, hOblsB, hPostB, hNormB⟩ := ihS inCall postOpt yesB sY ρ1 s zsY resB
                        hsYb.1 hsYm (postBounded_mono hleY hpb) hfzY h2
                      refine ⟨hNeB, hOblsAppend hOblsC hOblsB,
                        postSafeOpt_with_obls (postSafeOpt_agreeLt hpb hag1 hPostB), ?_⟩
                      intro hnormB
                      rcases hNormB hnormB with ⟨sym2, hmem2, ρ2, hag2, hb2, hle2, hm2⟩
                      exact ⟨sym2, hsub _ (List.mem_append.mpr (Or.inl (hsubY _ hmem2))),
                        ρ2, agreeLt_trans hag1 (agreeLt_mono hleY hag2), hb2, Nat.le_trans hleY hle2, hm2⟩
                  | false =>
                    simp only [SymVal.eval, hbv] at hev
                    rcases symAssumeBool_sound pool ρ1 s b false sym1 hm1 hbv with ⟨sN, hsNMem, hsNm⟩
                    have hsNb := symAssumeBool_bounded pool b false sym1 sN hb1 hlt1 hsNMem
                    rcases optFlatMap_mem hns hsNMem with ⟨zsN, hfzN, hsubN⟩
                    cases h2 : evalStmt env k inCall noB s with
                    | none => simp [h2] at hev
                    | some resB =>
                      simp only [h2] at hev; injection hev with hr; subst hr
                      have hleN : sym.nextId ≤ sN.nextId := by rw [hsNb.2]; exact hle1
                      obtain ⟨hNeB, hOblsB, hPostB, hNormB⟩ := ihS inCall postOpt noB sN ρ1 s zsN resB
                        hsNb.1 hsNm (postBounded_mono hleN hpb) hfzN h2
                      refine ⟨hNeB, hOblsAppend hOblsC hOblsB,
                        postSafeOpt_with_obls (postSafeOpt_agreeLt hpb hag1 hPostB), ?_⟩
                      intro hnormB
                      rcases hNormB hnormB with ⟨sym2, hmem2, ρ2, hag2, hb2, hle2, hm2⟩
                      exact ⟨sym2, hsub _ (List.mem_append.mpr (Or.inr (hsubN _ hmem2))),
                        ρ2, agreeLt_trans hag1 (agreeLt_mono hleN hag2), hb2, Nat.le_trans hleN hle2, hm2⟩
            | num _ =>
              rw [h1, ← hval1] at hev; injection hev with hr; subst hr
              exact ⟨(by intro hc; cases hc), hOblsC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
            | text _ =>
              rw [h1, ← hval1] at hev; injection hev with hr; subst hr
              exact ⟨(by intro hc; cases hc), hOblsC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
            | thing _ =>
              rw [h1, ← hval1] at hev; injection hev with hr; subst hr
              exact ⟨(by intro hc; cases hc), hOblsC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
      | repeatN countExpr invOpt body =>
        simp only [symCheckStmt] at hchk
        simp only [evalStmt] at hev
        cases hc : symEvalExpr env specs pool sym countExpr with
        | none => simp [hc] at hchk
        | some cvs =>
          simp only [hc] at hchk
          have hC := ihE countExpr sym ρ s cvs hb hm hc
          cases h1 : evalExpr env k countExpr s with
          | outOfFuel => simp [h1] at hev
          | preFailed _ => rw [h1] at hC; exact False.elim hC
          | runtimeFail oblsC =>
            rw [h1] at hC; simp only [h1] at hev; injection hev with hr; subst hr
            exact ⟨(by intro hc; cases hc), hC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
          | ok cv oblsC =>
            rw [h1] at hC
            rcases hC with ⟨hOblsC, scv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
            rcases optFlatMap_mem hchk hmem1 with ⟨zs, hfz, hsub⟩
            cases scv with
            | num r =>
              simp only at hfz
              rw [h1, ← hval1] at hev
              by_cases hrn : (r.eval ρ1.num).den == 1 && decide (0 ≤ (r.eval ρ1.num).num)
              · simp only [SymVal.eval, hrn, ↓reduceIte] at hev
                by_cases hconst : r.terms.isEmpty && r.const.den == 1 && decide (0 ≤ r.const.num) && r.const.num.toNat ≤ 8
                · simp only [hconst, ↓reduceIte] at hfz
                  have hrE : r.eval ρ1.num = r.const := by
                    simp only [Bool.and_eq_true] at hconst
                    simp [LinExpr.eval, List.isEmpty_iff.mp hconst.1.1.1, evalTerms, Rat.add_zero]
                  have hInitObl : ∀ o ∈ (match invOpt with | some inv => [Obligation.mk inv s] | none => []), ObligationHolds env o := by
                    cases invOpt with
                    | none => intro _ h; cases h
                    | some inv =>
                      by_cases hi : !symCheckCond pool sym1 inv
                      · simp [hi] at hfz
                      · have hiOk : symCheckCond pool sym1 inv = true := by cases h : symCheckCond pool sym1 inv with | true => rfl | false => simp [h] at hi
                        intro o ho; cases ho with | head => exact symCheckCond_sound hb1 hm1 hiOk env | tail _ h => cases h
                  have hUnrollChk : symCheckRepeatUnroll (symCheckStmt env specs pool inCall postOpt body) pool invOpt r.const.num.toNat sym1 = some zs := by
                    cases invOpt with
                    | none => simpa using hfz
                    | some inv =>
                      by_cases hi : !symCheckCond pool sym1 inv
                      · simp [hi] at hfz
                      · simpa [hi] using hfz
                  cases h2 : evalRepeat env k inCall (r.eval ρ1.num).num.toNat invOpt body s with
                  | none => simp [h2] at hev
                  | some resR =>
                    simp only [h2] at hev; injection hev with hr; subst hr
                    rw [hrE] at h2
                    obtain ⟨hNeR, hOblsR, hPostR, hNormR⟩ := ihRU inCall postOpt r.const.num.toNat invOpt body sym1 ρ1 s zs resR
                      hb1 hm1 (postBounded_mono hle1 hpb) hUnrollChk h2
                    refine ⟨hNeR, hOblsAppend (hOblsAppend hOblsC hInitObl) hOblsR,
                      postSafeOpt_with_obls (postSafeOpt_agreeLt hpb hag1 hPostR), ?_⟩
                    intro hnormR
                    rcases hNormR hnormR with ⟨sym2, hmem2, ρ2, hag2, hb2, hle2, hm2⟩
                    exact ⟨sym2, hsub _ hmem2, ρ2, agreeLt_trans hag1 (agreeLt_mono hle1 hag2), hb2, Nat.le_trans hle1 hle2, hm2⟩
                · simp only [hconst, Bool.false_eq_true, ↓reduceIte] at hfz
                  cases invOpt with
                  | none => simp at hfz
                  | some inv =>
                    by_cases hi : !symCheckCond pool sym1 inv
                    · simp [hi] at hfz
                    · simp only [hi, Bool.false_eq_true, ↓reduceIte] at hfz
                      have hiOk : symCheckCond pool sym1 inv = true := by cases h : symCheckCond pool sym1 inv with | true => rfl | false => simp [h] at hi
                      have hInitInv := symCheckCond_sound hb1 hm1 hiOk env
                      cases hhav : havocLoop (modifiesStmt env 16 inCall body) sym1 with
                      | none => simp [hhav] at hfz
                      | some hPair =>
                        rcases hPair with ⟨symH, reqs⟩
                        simp only [hhav] at hfz
                        cases hass : symAssumeExpr pool true symH inv with
                        | none => simp [hass] at hfz
                        | some loopStates =>
                          simp only [hass] at hfz
                          cases hbod : optFlatMap (fun symL =>
                            match symCheckStmt env specs pool inCall postOpt body symL with
                            | none => none
                            | some afterBody =>
                              if afterBody.all (fun symA => symCheckCond pool symA inv && symMeetsLoopReqs reqs symA) then
                                some ([] : List SymState)
                              else none) loopStates with
                          | none =>
                            simp only [hbod] at hfz
                            cases hfz
                          | some _ =>
                            simp only [hbod] at hfz; injection hfz with hzs; subst hzs
                            have hBodyOk : ∀ symL ∈ loopStates, ∃ afterBody,
                                symCheckStmt env specs pool inCall postOpt body symL = some afterBody ∧
                                afterBody.all (fun symA => symCheckCond pool symA inv && symMeetsLoopReqs reqs symA) = true := by
                              intro symL hLMem
                              rcases optFlatMap_mem hbod hLMem with ⟨_, hfzL, _⟩
                              cases hsb : symCheckStmt env specs pool inCall postOpt body symL with
                              | none => simp [hsb] at hfzL
                              | some ab =>
                                simp only [hsb] at hfzL
                                by_cases hall : ab.all (fun symA => symCheckCond pool symA inv && symMeetsLoopReqs reqs symA) = true
                                · exact ⟨ab, rfl, hall⟩
                                · simp [hall] at hfzL
                            obtain ⟨_, _, _, _, hReqsInit, _⟩ := havocLoop_sound hb1 hhav
                            cases h2 : evalRepeat env k inCall (r.eval ρ1.num).num.toNat (some inv) body s with
                            | none => simp [h2] at hev
                            | some resR =>
                              simp only [h2] at hev; injection hev with hr; subst hr
                              obtain ⟨hNeR, hOblsR, hPostR, hNormR⟩ := ihRI inCall postOpt (r.eval ρ1.num).num.toNat inv body
                                sym1 symH reqs loopStates ρ1 s s resR hb1 hm1 (postBounded_mono hle1 hpb) hhav hass hBodyOk
                                (framePreserved_refl _ _) (fun _ h => h) (hReqsInit ρ1 s hm1) hInitInv h2
                              refine ⟨hNeR, hOblsAppend (hOblsAppend hOblsC (fun o ho => by cases ho with | head => exact hInitInv | tail _ h => cases h)) hOblsR,
                                postSafeOpt_with_obls (postSafeOpt_agreeLt hpb hag1 hPostR), ?_⟩
                              intro hnormR
                              rcases hNormR hnormR with ⟨sym2, hmem2, ρ2, hag2, hb2, hle2, hm2⟩
                              exact ⟨sym2, hsub _ hmem2, ρ2, agreeLt_trans hag1 (agreeLt_mono hle1 hag2), hb2, Nat.le_trans hle1 hle2, hm2⟩
              · simp only [SymVal.eval, hrn, Bool.false_eq_true, ↓reduceIte] at hev; injection hev with hr; subst hr
                exact ⟨(by intro hc; cases hc), hOblsC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
            | bool _ =>
              rw [h1, ← hval1] at hev; injection hev with hr; subst hr
              exact ⟨(by intro hc; cases hc), hOblsC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
            | text _ =>
              rw [h1, ← hval1] at hev; injection hev with hr; subst hr
              exact ⟨(by intro hc; cases hc), hOblsC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
            | thing _ =>
              rw [h1, ← hval1] at hev; injection hev with hr; subst hr
              exact ⟨(by intro hc; cases hc), hOblsC, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
      | whileLoop cond inv measure body =>
        simp only [symCheckStmt] at hchk
        simp only [evalStmt] at hev
        by_cases hi : !symCheckCond pool sym inv
        · simp [hi] at hchk
        · simp only [hi, Bool.false_eq_true, ↓reduceIte] at hchk
          have hiOk : symCheckCond pool sym inv = true := by cases h : symCheckCond pool sym inv with | true => rfl | false => simp [h] at hi
          have hInitInv := symCheckCond_sound hb hm hiOk env
          cases hhav : havocLoop (modifiesStmt env 16 inCall body) sym with
          | none => simp [hhav] at hchk
          | some hPair =>
            rcases hPair with ⟨symH, reqs⟩
            simp only [hhav] at hchk
            cases hass : symAssumeExpr pool true symH inv with
            | none => simp [hass] at hchk
            | some invStates =>
              simp only [hass] at hchk
              obtain ⟨_, _, _, _, hReqsInit, _⟩ := havocLoop_sound hb hhav
              cases h2 : evalWhile env k inCall cond inv measure body s with
              | none => simp [h2] at hev
              | some resW =>
                simp only [h2] at hev; injection hev with hr; subst hr
                obtain ⟨hNeW, hOblsW, hPostW, hNormW⟩ := ihW inCall postOpt cond inv measure body sym symH reqs invStates outs
                  ρ s s resW hb hm hpb hhav hass hchk (framePreserved_refl _ _) (fun _ h => h) (hReqsInit ρ s hm) hInitInv h2
                exact ⟨hNeW, hOblsAppend (fun o ho => by cases ho with | head => exact hInitInv | tail _ h => cases h) hOblsW,
                  postSafeOpt_with_obls hPostW, hNormW⟩
      | callVerb name args retVarOpt isLet =>
        simp only [symCheckStmt] at hchk
        simp only [evalStmt] at hev
        cases hv : env.findVerb name with
        | none =>
          simp only [hv] at hev; injection hev with hr; subst hr
          exact ⟨(by intro hc; cases hc), (fun _ h => by cases h), postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
        | some vdef =>
          simp only [hv] at hchk hev
          cases hvs : specs.findVerb name with
          | none => simp [hvs] at hchk
          | some vspec =>
            simp only [hvs] at hchk
            cases ha : symEvalExprList env specs pool args sym with
            | none => simp [ha] at hchk
            | some argStates =>
              simp only [ha] at hchk
              have hA := ihEL args sym ρ s argStates hb hm ha
              cases haE : evalExprList env k args s with
              | outOfFuel => simp [haE] at hev
              | preFailed _ => rw [haE] at hA; exact False.elim hA
              | runtimeFail oblsA =>
                rw [haE] at hA; simp only [haE] at hev; injection hev with hr; subst hr
                exact ⟨(by intro hc; cases hc), hA, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
              | ok argVals oblsA =>
                rw [haE] at hA; simp only [haE] at hev
                rcases hA with ⟨hOblsA, sArgs, sym1, hmemA, ρ1, hag1, hb1, hle1, hArgsLt, hm1, hArgsEval⟩
                rcases optFlatMap_mem hchk hmemA with ⟨zs, hfz, hsub⟩
                cases hbind : bindParams vdef.params argVals with
                | none =>
                  simp only [hbind] at hev; injection hev with hr; subst hr
                  exact ⟨(by intro hc; cases hc), hOblsA, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
                | some bound =>
                  simp only [hbind] at hev
                  have hlenEq : vdef.params.length = sArgs.length := by
                    unfold bindParams at hbind
                    by_cases hl : vdef.params.length == argVals.length
                    · have := beq_iff_eq.mp hl; rw [← hArgsEval, List.length_map] at this; exact this
                    · simp [hl] at hbind
                  have hlenNe : (vdef.params.length != sArgs.length) = false := by simp [bne, hlenEq]
                  simp only [hlenNe, Bool.false_eq_true, ↓reduceIte] at hfz
                  by_cases hbad : !checkCallArgsSpec vspec.params sArgs || !checkCallGlobals sym1 vspec.globals ||
                      !noDupKeys sym1.globals || !noDupKeys vspec.params
                  · simp [hbad] at hfz
                  · simp only [hbad, Bool.false_eq_true, ↓reduceIte] at hfz
                    have hArgSpec : checkCallArgsSpec vspec.params sArgs = true := by
                      cases h : checkCallArgsSpec vspec.params sArgs with | true => rfl | false => simp [h] at hbad
                    have hGlobSpec : checkCallGlobals sym1 vspec.globals = true := by
                      cases h : checkCallGlobals sym1 vspec.globals with | true => rfl | false => simp [hArgSpec, h] at hbad
                    have hNdG : noDupKeys sym1.globals = true := by
                      cases h : noDupKeys sym1.globals with | true => rfl | false => simp [hArgSpec, hGlobSpec, h] at hbad
                    have hNdP : noDupKeys vspec.params = true := by
                      cases h : noDupKeys vspec.params with | true => rfl | false => simp [hArgSpec, hGlobSpec, hNdG, h] at hbad
                    by_cases hRetVoid : !vdef.returnsValue && retVarOpt.isSome
                    · simp [hRetVoid] at hfz
                    · simp only [hRetVoid, Bool.false_eq_true, ↓reduceIte] at hfz
                      let boundLocals := (vdef.params.zip sArgs).map (fun (k, v) => (k, some v))
                      cases hctf : checkCallThingFields sym1 boundLocals vspec.thingFields with
                      | none => simp [boundLocals, hctf] at hfz
                      | some callFields =>
                        simp only [boundLocals, hctf] at hfz
                        let symCallee : SymState := {
                          sym1 with
                          locals := boundLocals
                          maybeLocals := []
                          answer := none
                          oldGlobals := sym1.globals
                          oldHeap := sym1.heap
                        }
                        cases hPreOk : symCheckCond pool symCallee vdef.pre with
                        | false =>
                          have hPreF : symCheckCond pool { sym1 with locals := boundLocals, maybeLocals := [], answer := none, oldGlobals := sym1.globals, oldHeap := sym1.heap } vdef.pre = false := hPreOk
                          simp [boundLocals, hPreF] at hfz
                        | true =>
                          have hPreOk' : symCheckCond pool symCallee vdef.pre = true := hPreOk
                          have hPreT : symCheckCond pool { sym1 with locals := boundLocals, maybeLocals := [], answer := none, oldGlobals := sym1.globals, oldHeap := sym1.heap } vdef.pre = true := hPreOk
                          simp only [boundLocals, hPreT, Bool.not_true, Bool.false_eq_true, ↓reduceIte] at hfz
                          have hBoundEq : bound = vdef.params.zip argVals := by
                            unfold bindParams at hbind
                            by_cases hl : vdef.params.length == argVals.length
                            · simp only [hl, ↓reduceIte] at hbind; injection hbind with hx; exact hx.symm
                            · simp [hl] at hbind
                          let sCallee : State := { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
                          have hCalleeB : symCallee.bounded := by
                            refine ⟨hb1.1, hb1.2.1, hb1.2.2.1, hb1.2.2.2.1, hb1.2.2.2.2.1, hb1.2.2.2.2.2.1, ?_,
                              hb1.2.2.2.2.2.2.2.1, hb1.2.2.2.2.2.1, hb1.2.2.2.2.2.2.2.1, (fun _ h => by cases h)⟩
                            intro q hq sv hsv
                            rcases List.mem_map.mp hq with ⟨⟨kn, kv⟩, hIn, rfl⟩
                            injection hsv with hkv; subst hkv
                            exact hArgsLt kv (List.of_mem_zip hIn).2
                          have hCalleeM : symCallee.matches ρ1 sCallee := by
                            refine ⟨hm1.1, hm1.2.1, hm1.2.2.1, hm1.2.2.2.1, hm1.2.2.2.2.1, hm1.2.2.2.2.2.1, ?_, ?_,
                              hm1.2.2.2.2.2.2.2.2.1, hm1.2.2.2.2.2.1, hm1.2.2.2.2.2.2.2.2.1, (fun _ h => by cases h)⟩
                            · intro x opt hget
                              cases opt with
                              | none =>
                                exfalso
                                rcases List.mem_map.mp (assocGet_mem hget) with ⟨⟨kn, kv⟩, _, heq⟩
                                injection heq with _ h2; cases h2
                              | some sv =>
                                dsimp only [sCallee]
                                rw [hBoundEq, ← hArgsEval]
                                exact (assocGet_zip_eval vdef.params sArgs x hlenEq).1 sv hget
                            · intro x hfalse _
                              dsimp only [sCallee]
                              rw [hBoundEq, ← hArgsEval]
                              exact (assocGet_zip_eval vdef.params sArgs x hlenEq).2 hfalse
                          have hPreHolds := symCheckCond_sound hCalleeB hCalleeM hPreOk' env
                          cases hPreE : evalExpr env k vdef.pre sCallee with
                          | outOfFuel => simp [sCallee, hPreE] at hev
                          | preFailed _ =>
                            have := hPreHolds.2 k (by rw [hPreE]; intro hc; cases hc)
                            rw [hPreE] at this; cases this
                          | runtimeFail _ =>
                            have := hPreHolds.2 k (by rw [hPreE]; intro hc; cases hc)
                            rw [hPreE] at this; cases this
                          | ok pv oblsP =>
                            have hPvEq := hPreHolds.2 k (by rw [hPreE]; intro hc; cases hc)
                            rw [hPreE] at hPvEq; injection hPvEq with hpv hoblsP; subst hpv; subst hoblsP
                            simp only [sCallee, hPreE] at hev
                            cases hBodyE : evalStmt env k true vdef.body sCallee with
                            | none => simp only [sCallee] at hBodyE; simp [hBodyE] at hev
                            | some resB =>
                              have hBodyE' : evalStmt env k true vdef.body { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap } = some resB := hBodyE
                              simp only [hBodyE'] at hev
                              have hvMem : vdef ∈ env.verbs := List.mem_of_find?_eq_some hv
                              have hvName0 := List.find?_some hv
                              have hvName : vdef.name = name := beq_iff_eq.mp hvName0
                              rcases hEnvParts.1 vdef hvMem with ⟨vspec', hvs', hChkV⟩
                              rw [hvName] at hvs'; rw [hvs] at hvs'; injection hvs' with hvsEq; subst hvsEq
                              unfold symCheckVerb at hChkV
                              by_cases hvn : vdef.name != vspec.name || vdef.params != vspec.params.map Prod.fst
                              · simp [hvn] at hChkV
                              · simp only [hvn, Bool.false_eq_true, ↓reduceIte] at hChkV
                                have hvParamsEq : vdef.params = vspec.params.map Prod.fst := by
                                  cases h : (vdef.params == vspec.params.map Prod.fst) with
                                  | true => exact beq_iff_eq.mp h
                                  | false =>
                                    have : (vdef.params != vspec.params.map Prod.fst) = true := by simp [bne, h]
                                    simp [this] at hvn
                                by_cases hrvMatch : vdef.returnsValue != vspec.returnKind.isSome
                                · simp [hrvMatch] at hChkV
                                · simp only [hrvMatch, Bool.false_eq_true, ↓reduceIte] at hChkV
                                  cases hbs : buildSymFromSpec vspec.params vspec.thingFields vspec.globals with
                                  | none => simp [hbs] at hChkV
                                  | some bPair =>
                                    rcases bPair with ⟨sym0, fReqs⟩
                                    simp only [hbs] at hChkV
                                    cases hpreAss : symAssumeExpr pool true sym0 vdef.pre with
                                    | none => simp [hpreAss] at hChkV
                                    | some preStates =>
                                      simp only [hpreAss, List.all_eq_true] at hChkV
                                      have hPm : ParamsMatch vspec.params argVals := by
                                        rw [← hArgsEval]; exact checkCallArgsSpec_sound hArgSpec
                                      have hBind' : bindParams (vspec.params.map Prod.fst) argVals = some bound := by
                                        rw [← hvParamsEq]; exact hbind
                                      have hCtfSound := checkCallThingFields_sound hm1 hlenEq vspec.thingFields callFields hctf
                                      have hTfm : ThingFieldsMatch bound vspec.thingFields s := by
                                        rw [hBoundEq, ← hArgsEval]; exact hCtfSound.1
                                      have hGm : GlobalsMatch vspec.globals s := checkCallGlobals_sound hm1 hGlobSpec
                                      obtain ⟨hb0, hFrLt, ρ0, hm0, hPostF⟩ := buildSymFromSpec_sound hbs hPm hBind' hTfm hGm
                                      rcases symAssumeExpr_sound hb0 hm0 hpreAss hPreE with ⟨symV1, hV1Mem, ρV1, hagV1, hbV1, hleV1, hmV1⟩
                                      have hChkV1 := hChkV symV1 hV1Mem
                                      let poV : PostObl := ⟨vdef.post, vdef.returnsValue, vspec.globals, fReqs, vspec.returnKind⟩
                                      cases hBodyChk : symCheckStmt env specs pool true (some poV) vdef.body symV1 with
                                      | none => simp [poV, hBodyChk] at hChkV1
                                      | some endStates =>
                                        simp only [poV, hBodyChk] at hChkV1
                                        have hPbV : PostBounded symV1.nextId (some poV) :=
                                          fun q hq => Nat.lt_of_lt_of_le (hFrLt q hq) hleV1
                                        obtain ⟨hNePre, hOblsB, hPostB, hNormB⟩ := ihS true (some poV) vdef.body symV1 ρV1 sCallee
                                          endStates resB hbV1 hmV1 hPbV hBodyChk hBodyE
                                        have hOblsSoFar : ∀ o ∈ oblsA ++ [] ++ resB.obls, ObligationHolds env o :=
                                          hOblsAppend (hOblsAppend hOblsA (fun _ h => by cases h)) hOblsB
                                        have finishCall :
                                            ∀ (retConcrete : Option Val) (sEnd : State),
                                              sEnd = { resB.state with answer := retConcrete } →
                                              ObligationHolds env ⟨vdef.post, sEnd⟩ →
                                              GlobalsMatch vspec.globals sEnd →
                                              (∀ q ∈ fReqs, ∃ v, sEnd.getField (ρV1.thing q.1) q.2.1 = some v ∧ valKind v = q.2.2) →
                                              (vdef.returnsValue = true → ∃ v rk, retConcrete = some v ∧ vspec.returnKind = some rk ∧ valKind v = rk) →
                                              (vdef.returnsValue = false → retConcrete = none) →
                                              let sBack0 : State := { resB.state with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap }
                                              ∃ sym' ∈ zs, ∃ ρ', Valuation.agreeLt sym1.nextId ρ1 ρ' ∧ sym'.bounded ∧ sym1.nextId ≤ sym'.nextId ∧
                                                sym'.matches ρ' (applyRetVar sBack0 retVarOpt retConcrete isLet inCall) := by
                                          intro retConcrete sEnd hsEndEq hPostH hPostG hPostFl hRetT hRetF
                                          let m := modifiesStmt env 16 true vdef.body
                                          by_cases hmUnk : m.unknownCall
                                          · simp [m, hmUnk] at hfz
                                          · simp only [m, hmUnk, Bool.false_eq_true, ↓reduceIte] at hfz
                                            have hmOk : m.unknownCall = false := by cases h : m.unknownCall with | false => rfl | true => simp [h] at hmUnk
                                            have hRetAlloc : ∃ retOpt nid1 ρR,
                                                (if vdef.returnsValue then
                                                  match vspec.returnKind with
                                                  | none => none
                                                  | some rk =>
                                                    match freshSymVal rk sym1.nextId with
                                                    | some (rsv, nid1) => some (some rsv, nid1)
                                                    | none => none
                                                else some (none, sym1.nextId)) = some (retOpt, nid1) ∧
                                                sym1.nextId ≤ nid1 ∧
                                                Valuation.agreeLt sym1.nextId ρ1 ρR ∧
                                                (∀ sv, retOpt = some sv → symValLt nid1 sv ∧ retConcrete = some (sv.eval ρR)) ∧
                                                (retOpt = none → retConcrete = none) := by
                                              cases hrv : vdef.returnsValue with
                                              | false =>
                                                refine ⟨none, sym1.nextId, ρ1, by simp, Nat.le_refl _, agreeLt_refl _ _, (fun _ h => by cases h), fun _ => hRetF hrv⟩
                                              | true =>
                                                rcases hRetT hrv with ⟨rv, rk, hrc, hrk, hrvk⟩
                                                simp only [hrv, ↓reduceIte, hrk] at hfz ⊢
                                                cases hfr : freshSymVal rk sym1.nextId with
                                                | none => simp [hfr] at hfz
                                                | some pair =>
                                                  rcases pair with ⟨rsv, nid1⟩
                                                  have hfl := freshSymVal_lt hfr
                                                  rcases assignFresh_sound (ρ := ρ1) hfr hrvk with ⟨_, _, hagR, hevR⟩
                                                  refine ⟨some rsv, nid1, ρ1.assignFresh sym1.nextId rv, rfl, by rw [hfl.1]; exact Nat.le_succ _,
                                                    hagR, fun sv hsv => by injection hsv with h; subst h; exact ⟨hfl.2, by rw [hrc, hevR]⟩, fun h => by cases h⟩
                                            rcases hRetAlloc with ⟨retOpt, nid1, ρR, hAllocEq, hleRet, hagRet, hRetSome, hRetNone⟩
                                            simp only [hAllocEq] at hfz; injection hfz with hzs; subst hzs
                                            have hm1R : sym1.matches ρR s := matches_of_agreeLt hb1 hm1 hagRet
                                            have hCalleeMR : symCallee.matches ρR sCallee := matches_of_agreeLt hCalleeB hCalleeM hagRet
                                            have hFrameB := evalStmt_frame (d := 16) hBodyE
                                            rcases hFrameB hmOk with ⟨_, _, _, hfgB, hflB, hfllB, hffB⟩
                                            have hPresLB := evalStmt_preserves_local_has hBodyE
                                            let gRes := havocCallGlobals m.globals vspec.globals sym1.globals nid1
                                            let hRes := havocCallHeap m.createsThing m.fields callFields sym1 sym1.heap gRes.2
                                            obtain ⟨hleG, hltG, hmatchG⟩ := havocCallGlobals_props m.globals vspec.globals sym1.globals nid1
                                            obtain ⟨hleH, hltH, hmatchH⟩ := havocCallHeap_props m.createsThing m.fields callFields sym1 sym1.heap gRes.2
                                            obtain ⟨hmemL, hhasL, hmatchL⟩ := havocCallLocals_props m.locals boundLocals
                                            have hPostGB : GlobalsMatch vspec.globals resB.state := by rw [hsEndEq] at hPostG; exact hPostG
                                            rcases hmatchG ρR sCallee resB.state
                                              (fun p hp => symValLt_mono hleRet (hb1.2.2.2.2.2.1 p hp)) hNdG hm1R.2.2.2.2.2.1 hfgB hPostGB with ⟨ρG, hagG, hgsG⟩
                                            have hagRG : Valuation.agreeLt sym1.nextId ρ1 ρG := agreeLt_trans hagRet (agreeLt_mono hleRet hagG)
                                            have hm1G : sym1.matches ρG s := matches_of_agreeLt hb1 hm1 hagRG
                                            have hFieldsEnd : ∀ q ∈ callFields, q.2.2 ≠ .text →
                                                ∃ v, resB.state.getField (ρG.thing q.1) q.2.1 = some v ∧ valKind v = q.2.2 := by
                                              intro q hq hnt
                                              rcases hCtfSound.2 q hq hnt with ⟨pname, hpfMem, hBndP⟩
                                              have hqLt : q.1 < sym1.nextId :=
                                                checkCallThingFields_lt hCalleeB.2.2.2.2.2.2.1 vspec.thingFields callFields hctf q hq
                                              have hFields0 : ∀ r ∈ fReqs, ∃ v, resB.state.getField (ρ0.thing r.1) r.2.1 = some v ∧ valKind v = r.2.2 := by
                                                intro r hr
                                                have h1 := hPostFl r hr
                                                rw [hsEndEq] at h1
                                                rw [← hagV1.2.2 r.1 (hFrLt r hr)] at h1
                                                exact h1
                                              rcases hPostF (pname, q.2.1, q.2.2) hpfMem resB.state hFields0 hnt with ⟨tidC, vC, hBndC, hFldC, hKndC⟩
                                              rw [hBoundEq, ← hArgsEval] at hBndC
                                              rw [hBndP] at hBndC; injection hBndC with h1; injection h1 with htidEq
                                              rw [← hagRG.2.2 q.1 hqLt, htidEq]
                                              exact ⟨vC, hFldC, hKndC⟩
                                            rcases hmatchH ρG s resB.state hm1G
                                              (fun p hp => ⟨Nat.lt_of_lt_of_le (hb1.2.2.2.2.2.2.2.1 p hp).1 (Nat.le_trans hleRet hleG),
                                                symValLt_mono (Nat.le_trans hleRet hleG) (hb1.2.2.2.2.2.2.2.1 p hp).2⟩)
                                              hm1G.2.2.2.2.2.2.2.2.1 hffB hFieldsEnd with ⟨ρH, hagH, hhpH⟩
                                            have hagRH : Valuation.agreeLt sym1.nextId ρ1 ρH := agreeLt_trans hagRG (agreeLt_mono (Nat.le_trans hleRet hleG) hagH)
                                            have hagRetH : Valuation.agreeLt nid1 ρR ρH := agreeLt_trans hagG (agreeLt_mono hleG hagH)
                                            have hm1H : sym1.matches ρH s := matches_of_agreeLt hb1 hm1 hagRH
                                            have hCalleeMH : symCallee.matches ρH sCallee := matches_of_agreeLt hCalleeB hCalleeM hagRH
                                            let symEnd : SymState := {
                                              symCallee with
                                              globals := gRes.1
                                              locals := havocCallLocals m.locals boundLocals
                                              maybeLocals := m.letLocals
                                              heap := hRes.1
                                              answer := retOpt
                                              nextId := hRes.2
                                            }
                                            have hleAll : sym1.nextId ≤ hRes.2 := Nat.le_trans hleRet (Nat.le_trans hleG hleH)
                                            have hEndB : symEnd.bounded := by
                                              refine ⟨fun f hf => symLinLt_mono hleAll (hb1.1 f hf),
                                                fun p hp => Nat.lt_of_lt_of_le (hb1.2.1 p hp) hleAll,
                                                fun p hp => ⟨Nat.lt_of_lt_of_le (hb1.2.2.1 p hp).1 hleAll, Nat.lt_of_lt_of_le (hb1.2.2.1 p hp).2 hleAll⟩,
                                                fun p hp => ⟨Nat.lt_of_lt_of_le (hb1.2.2.2.1 p hp).1 hleAll, Nat.lt_of_lt_of_le (hb1.2.2.2.1 p hp).2 hleAll⟩,
                                                fun p hp => Nat.lt_of_lt_of_le (hb1.2.2.2.2.1 p hp) hleAll,
                                                fun p hp => symValLt_mono hleH (hltG (fun a ha => symValLt_mono hleRet (hb1.2.2.2.2.2.1 a ha)) p hp),
                                                fun p hp sv hsv => symValLt_mono hleAll (hCalleeB.2.2.2.2.2.2.1 (p.1, some sv) (hmemL p hp sv hsv) sv rfl),
                                                hltH (fun a ha => ⟨Nat.lt_of_lt_of_le (hb1.2.2.2.2.2.2.2.1 a ha).1 (Nat.le_trans hleRet hleG),
                                                  symValLt_mono (Nat.le_trans hleRet hleG) (hb1.2.2.2.2.2.2.2.1 a ha).2⟩),
                                                fun p hp => symValLt_mono hleAll (hb1.2.2.2.2.2.1 p hp),
                                                fun p hp => ⟨Nat.lt_of_lt_of_le (hb1.2.2.2.2.2.2.2.1 p hp).1 hleAll, symValLt_mono hleAll (hb1.2.2.2.2.2.2.2.1 p hp).2⟩,
                                                fun sv hans => symValLt_mono (Nat.le_trans hleG hleH) (hRetSome sv hans).1⟩
                                            have hNdBnd : noDupKeys boundLocals = true := by
                                              dsimp only [boundLocals]; rw [hvParamsEq]
                                              exact noDupKeys_zip_some hNdP (by rw [← List.length_map (f := Prod.fst), ← hvParamsEq]; exact hlenEq)
                                            have hEndM : symEnd.matches ρH sEnd := by
                                              rw [hsEndEq]
                                              refine ⟨hm1H.1, hm1H.2.1, hm1H.2.2.1, hm1H.2.2.2.1, hm1H.2.2.2.2.1, ?_, ?_, ?_, hhpH, ?_, ?_, ?_⟩
                                              · intro x sv hget
                                                have hlt := hltG (fun a ha => symValLt_mono hleRet (hb1.2.2.2.2.2.1 a ha)) (x, sv) (assocGet_mem hget)
                                                rw [← symVal_eval_agreeLt hagH hlt]
                                                exact hgsG x sv hget
                                              · exact hmatchL ρH sCallee resB.state hNdBnd hCalleeMH.2.2.2.2.2.2.1 hflB hPresLB
                                              · intro x hfalse hNotLet
                                                rw [hhasL x] at hfalse
                                                exact hfllB x hNotLet (hCalleeMH.2.2.2.2.2.2.2.1 x hfalse (fun hc => by cases hc))
                                              · have hog := (hFrameB hmOk).1
                                                rw [hog]; exact hm1H.2.2.2.2.2.1
                                              · intro p hp
                                                have hoh := (hFrameB hmOk).2.1
                                                have hOld := hm1H.2.2.2.2.2.2.2.2.1 p hp
                                                unfold State.getOldField; rw [hoh]; exact hOld
                                              · intro sv hans
                                                have h1 := hRetSome sv hans
                                                rw [← symVal_eval_agreeLt hagRetH h1.1]; exact h1.2
                                            rcases symAssumeExpr_sound_or_keep (pool := pool) hEndB hEndM hPostH with ⟨sp, hspMem, ρP, hagP, hspB, hleP, hspM⟩
                                            have hag1P : Valuation.agreeLt sym1.nextId ρ1 ρP := agreeLt_trans hagRH (agreeLt_mono hleAll hagP)
                                            have hm1P : sym1.matches ρP s := matches_of_agreeLt hb1 hm1 hag1P
                                            have hle1P : sym1.nextId ≤ sp.nextId := Nat.le_trans hleAll hleP
                                            let sBackSym0 : SymState := {
                                              sp with
                                              locals := sym1.locals
                                              maybeLocals := sym1.maybeLocals
                                              oldGlobals := sym1.oldGlobals
                                              oldHeap := sym1.oldHeap
                                              answer := sym1.answer
                                            }
                                            have hBack0B : sBackSym0.bounded :=
                                              ⟨hspB.1, hspB.2.1, hspB.2.2.1, hspB.2.2.2.1, hspB.2.2.2.2.1, hspB.2.2.2.2.2.1,
                                               fun p hp sv hsv => symValLt_mono hle1P (hb1.2.2.2.2.2.2.1 p hp sv hsv),
                                               hspB.2.2.2.2.2.2.2.1,
                                               fun p hp => symValLt_mono hle1P (hb1.2.2.2.2.2.2.2.2.1 p hp),
                                               fun p hp => ⟨Nat.lt_of_lt_of_le (hb1.2.2.2.2.2.2.2.2.2.1 p hp).1 hle1P, symValLt_mono hle1P (hb1.2.2.2.2.2.2.2.2.2.1 p hp).2⟩,
                                               fun sv hans => symValLt_mono hle1P (hb1.2.2.2.2.2.2.2.2.2.2 sv hans)⟩
                                            have hBack0M : sBackSym0.matches ρP { resB.state with locals := s.locals, answer := s.answer, oldGlobals := s.oldGlobals, oldHeap := s.oldHeap } := by
                                              rw [hsEndEq] at hspM
                                              exact ⟨hspM.1, hspM.2.1, hspM.2.2.1, hspM.2.2.2.1, hspM.2.2.2.2.1, hspM.2.2.2.2.2.1,
                                                hm1P.2.2.2.2.2.2.1, hm1P.2.2.2.2.2.2.2.1, hspM.2.2.2.2.2.2.2.2.1,
                                                hm1P.2.2.2.2.2.2.2.2.2.1, hm1P.2.2.2.2.2.2.2.2.2.2.1, hm1P.2.2.2.2.2.2.2.2.2.2.2⟩
                                            cases retVarOpt with
                                            | none =>
                                              exact ⟨sBackSym0, List.mem_map.mpr ⟨sp, hspMem, rfl⟩, ρP, hag1P, hBack0B, hle1P, hBack0M⟩
                                            | some rx =>
                                              cases retOpt with
                                              | none =>
                                                have hrcNone := hRetNone rfl
                                                rw [hrcNone]
                                                exact ⟨sBackSym0, List.mem_map.mpr ⟨sp, hspMem, rfl⟩, ρP, hag1P, hBack0B, hle1P, hBack0M⟩
                                              | some rsv =>
                                                have h1 := hRetSome rsv rfl
                                                have hRsvLt : symValLt sp.nextId rsv := symValLt_mono (Nat.le_trans (Nat.le_trans hleG hleH) hleP) h1.1
                                                have hRsvEv : retConcrete = some (rsv.eval ρP) := by
                                                  rw [← symVal_eval_agreeLt (agreeLt_trans hagRetH (agreeLt_mono (Nat.le_trans hleG hleH) hagP)) h1.1]; exact h1.2
                                                rw [hRsvEv]
                                                have hsb := symSetVar_bounded (x := rx) (isLet := isLet) (inCall := inCall) hBack0B hRsvLt
                                                exact ⟨sBackSym0.setVar rx rsv isLet inCall, List.mem_map.mpr ⟨sp, hspMem, rfl⟩, ρP, hag1P,
                                                  hsb.1, by rw [hsb.2]; exact hle1P, symSetVar_sound hBack0M rx rsv isLet inCall⟩
                                        cases hstB : resB.status with
                                        | preFailed => exact False.elim (hNePre hstB)
                                        | runtimeFail =>
                                          simp only [hstB] at hev; injection hev with hr; subst hr
                                          exact ⟨(by intro hc; cases hc), hOblsSoFar, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
                                        | normal =>
                                          simp only [hstB] at hev
                                          cases hrv : vdef.returnsValue with
                                          | true =>
                                            simp only [hrv, ↓reduceIte] at hev; injection hev with hr; subst hr
                                            exact ⟨(by intro hc; cases hc), hOblsSoFar, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
                                          | false =>
                                            simp only [hrv, Bool.false_eq_true, ↓reduceIte] at hev; injection hev with hr; subst hr
                                            simp only [hrv, Bool.false_eq_true, ↓reduceIte, List.all_eq_true] at hChkV1
                                            rcases hNormB hstB with ⟨symE, hEMem, ρE, hagE, hbE, _, hmE⟩
                                            have hEAll := hChkV1 symE hEMem
                                            simp only [Bool.and_eq_true] at hEAll
                                            have hEndB0 : ({ symE with answer := none } : SymState).bounded :=
                                              ⟨hbE.1, hbE.2.1, hbE.2.2.1, hbE.2.2.2.1, hbE.2.2.2.2.1, hbE.2.2.2.2.2.1, hbE.2.2.2.2.2.2.1,
                                               hbE.2.2.2.2.2.2.2.1, hbE.2.2.2.2.2.2.2.2.1, hbE.2.2.2.2.2.2.2.2.2.1, (fun _ h => by cases h)⟩
                                            have hEndM0 : ({ symE with answer := none } : SymState).matches ρE { resB.state with answer := none } :=
                                              ⟨hmE.1, hmE.2.1, hmE.2.2.1, hmE.2.2.2.1, hmE.2.2.2.2.1, hmE.2.2.2.2.2.1, hmE.2.2.2.2.2.2.1,
                                               hmE.2.2.2.2.2.2.2.1, hmE.2.2.2.2.2.2.2.2.1, hmE.2.2.2.2.2.2.2.2.2.1, hmE.2.2.2.2.2.2.2.2.2.2.1,
                                               (fun _ h => by cases h)⟩
                                            have hPostH := symCheckCond_sound hEndB0 hEndM0 hEAll.1 env
                                            obtain ⟨hPostG, hPostFlE⟩ := symMeetsPostReqs_sound hEndM0 hEAll.2
                                            have hPostFl : ∀ q ∈ fReqs, ∃ v, ({ resB.state with answer := none } : State).getField (ρV1.thing q.1) q.2.1 = some v ∧ valKind v = q.2.2 := by
                                              intro q hq; rw [hagE.2.2 q.1 (hPbV q hq)]; exact hPostFlE q hq
                                            have hFin := finishCall none { resB.state with answer := none } rfl hPostH hPostG hPostFl
                                              (fun h => by rw [hrv] at h; cases h) (fun _ => rfl)
                                            have hNoRetVar : retVarOpt = none := by
                                              cases retVarOpt with
                                              | none => rfl
                                              | some _ => simp [hrv] at hRetVoid
                                            simp only [hNoRetVar] at hFin
                                            rcases hFin with ⟨sym', hsymMem, ρ', hag', hb', hle', hm'⟩
                                            exact ⟨(by intro hc; cases hc),
                                              hOblsAppend hOblsSoFar (fun o ho => by cases ho with | head => exact hPostH | tail _ h => cases h),
                                              postSafeOpt_of_nonReturn (fun _ h => by cases h),
                                              fun _ => ⟨sym', hsub _ hsymMem, ρ', agreeLt_trans hag1 (agreeLt_mono hle1 hag'), hb', Nat.le_trans hle1 hle', hm'⟩⟩
                                        | returned rv =>
                                          simp only [hstB] at hev
                                          cases hrvN : (vdef.returnsValue && rv.isNone) with
                                          | true =>
                                            simp only [hrvN, ↓reduceIte] at hev; injection hev with hr; subst hr
                                            exact ⟨(by intro hc; cases hc), hOblsSoFar, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
                                          | false =>
                                            simp only [hrvN, Bool.false_eq_true, ↓reduceIte] at hev; injection hev with hr; subst hr
                                            cases hrv : vdef.returnsValue with
                                            | true =>
                                              have hRvNe : rv ≠ none := by
                                                intro hc; rw [hrv, hc] at hrvN; simp at hrvN
                                              rcases (hPostB rv hstB).1 hrv hRvNe with ⟨hPostH, hPostG, hPostFl, hPostK⟩
                                              have hFin := finishCall rv { resB.state with answer := rv } rfl hPostH hPostG hPostFl
                                                (fun _ => match rv, hRvNe, hPostK with
                                                  | some v, _, hK => let ⟨rk, hrk, hvk⟩ := hK v rfl; ⟨v, rk, rfl, hrk, hvk⟩)
                                                (fun h => by rw [hrv] at h; cases h)
                                              rcases hFin with ⟨sym', hsymMem, ρ', hag', hb', hle', hm'⟩
                                              exact ⟨(by intro hc; cases hc),
                                                hOblsAppend hOblsSoFar (fun o ho => by cases ho with | head => exact hPostH | tail _ h => cases h),
                                                postSafeOpt_of_nonReturn (fun _ h => by cases h),
                                                fun _ => ⟨sym', hsub _ hsymMem, ρ', agreeLt_trans hag1 (agreeLt_mono hle1 hag'), hb', Nat.le_trans hle1 hle', hm'⟩⟩
                                            | false =>
                                              rcases (hPostB rv hstB).2 hrv with ⟨hrvNone, hPostH, hPostG, hPostFl⟩
                                              subst hrvNone
                                              have hFin := finishCall none { resB.state with answer := none } rfl hPostH hPostG hPostFl
                                                (fun h => by rw [hrv] at h; cases h) (fun _ => rfl)
                                              rcases hFin with ⟨sym', hsymMem, ρ', hag', hb', hle', hm'⟩
                                              exact ⟨(by intro hc; cases hc),
                                                hOblsAppend hOblsSoFar (fun o ho => by cases ho with | head => exact hPostH | tail _ h => cases h),
                                                postSafeOpt_of_nonReturn (fun _ h => by cases h),
                                                fun _ => ⟨sym', hsub _ hsymMem, ρ', agreeLt_trans hag1 (agreeLt_mono hle1 hag'), hb', Nat.le_trans hle1 hle', hm'⟩⟩
      | returnVal eOpt =>
        simp only [symCheckStmt] at hchk
        simp only [evalStmt] at hev
        cases eOpt with
        | none =>
          injection hev with hr; subst hr
          refine ⟨(by intro hc; cases hc), (fun _ h => by cases h), ?_, fun h => by cases h⟩
          cases postOpt with
          | none => trivial
          | some po =>
            intro rv hret; injection hret with hrv; subst hrv
            refine ⟨fun _ hne => False.elim (hne rfl), fun hrvF => ?_⟩
            simp only [hrvF, Bool.false_eq_true, ↓reduceIte] at hchk
            by_cases hok : symCheckCond pool { sym with answer := none } po.post && symMeetsPostReqs po { sym with answer := none }
            · simp only [Bool.and_eq_true] at hok
              have hEndB0 : ({ sym with answer := none } : SymState).bounded :=
                ⟨hb.1, hb.2.1, hb.2.2.1, hb.2.2.2.1, hb.2.2.2.2.1, hb.2.2.2.2.2.1, hb.2.2.2.2.2.2.1,
                 hb.2.2.2.2.2.2.2.1, hb.2.2.2.2.2.2.2.2.1, hb.2.2.2.2.2.2.2.2.2.1, (fun _ h => by cases h)⟩
              have hEndM0 : ({ sym with answer := none } : SymState).matches ρ { s with answer := none } :=
                ⟨hm.1, hm.2.1, hm.2.2.1, hm.2.2.2.1, hm.2.2.2.2.1, hm.2.2.2.2.2.1, hm.2.2.2.2.2.2.1,
                 hm.2.2.2.2.2.2.2.1, hm.2.2.2.2.2.2.2.2.1, hm.2.2.2.2.2.2.2.2.2.1, hm.2.2.2.2.2.2.2.2.2.2.1,
                 (fun _ h => by cases h)⟩
              obtain ⟨hPG, hPF⟩ := symMeetsPostReqs_sound hEndM0 hok.2
              exact ⟨rfl, symCheckCond_sound hEndB0 hEndM0 hok.1 env, hPG, hPF⟩
            · simp [hok] at hchk
        | some e =>
          cases he : symEvalExpr env specs pool sym e with
          | none => simp [he] at hchk
          | some evs =>
            simp only [he] at hchk
            have hE := ihE e sym ρ s evs hb hm he
            cases h1 : evalExpr env k e s with
            | outOfFuel => simp [h1] at hev
            | preFailed _ => rw [h1] at hE; exact False.elim hE
            | runtimeFail obls =>
              rw [h1] at hE; simp only [h1] at hev; injection hev with hr; subst hr
              exact ⟨(by intro hc; cases hc), hE, postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
            | ok v obls =>
              rw [h1] at hE; simp only [h1] at hev; injection hev with hr; subst hr
              rcases hE with ⟨hObls, sv, sym1, hmem1, ρ1, hag1, hb1, hle1, hlt1, hm1, hval1⟩
              refine ⟨(by intro hc; cases hc), hObls, ?_, fun h => by cases h⟩
              cases postOpt with
              | none => trivial
              | some po =>
                by_cases hrvF : !po.returnsValue
                · simp [hrvF] at hchk
                · simp only [hrvF, Bool.false_eq_true, ↓reduceIte] at hchk
                  have hrvT : po.returnsValue = true := by cases h : po.returnsValue with | true => rfl | false => simp [h] at hrvF
                  by_cases hall : evs.all (fun (sv, sym1) =>
                    (match po.returnKind with | some rk => sv.kind == rk | none => false) &&
                    symCheckCond pool { sym1 with answer := some sv } po.post &&
                    symMeetsPostReqs po { sym1 with answer := some sv })
                  · have hEv1 := List.all_eq_true.mp hall (sv, sym1) hmem1
                    simp only [Bool.and_eq_true] at hEv1
                    have hEndB1 : ({ sym1 with answer := some sv } : SymState).bounded :=
                      ⟨hb1.1, hb1.2.1, hb1.2.2.1, hb1.2.2.2.1, hb1.2.2.2.2.1, hb1.2.2.2.2.2.1, hb1.2.2.2.2.2.2.1,
                       hb1.2.2.2.2.2.2.2.1, hb1.2.2.2.2.2.2.2.2.1, hb1.2.2.2.2.2.2.2.2.2.1,
                       fun w hw => by injection hw with h; subst h; exact hlt1⟩
                    have hEndM1 : ({ sym1 with answer := some sv } : SymState).matches ρ1 { s with answer := some v } :=
                      ⟨hm1.1, hm1.2.1, hm1.2.2.1, hm1.2.2.2.1, hm1.2.2.2.2.1, hm1.2.2.2.2.2.1, hm1.2.2.2.2.2.2.1,
                       hm1.2.2.2.2.2.2.2.1, hm1.2.2.2.2.2.2.2.2.1, hm1.2.2.2.2.2.2.2.2.2.1, hm1.2.2.2.2.2.2.2.2.2.2.1,
                       fun w hw => by injection hw with h; subst h; rw [hval1]⟩
                    obtain ⟨hPG, hPF1⟩ := symMeetsPostReqs_sound hEndM1 hEv1.2
                    intro rv hret; injection hret with hrv; subst hrv
                    refine ⟨fun _ _ => ?_, fun hF => by rw [hrvT] at hF; cases hF⟩
                    refine ⟨symCheckCond_sound hEndB1 hEndM1 hEv1.1.2 env, hPG,
                      (fun q hq => by rw [hag1.2.2 q.1 (hpb q hq)]; exact hPF1 q hq), ?_⟩
                    intro v' hv'; injection hv' with hveq; subst hveq
                    cases hrk : po.returnKind with
                    | none => simp [hrk] at hEv1
                    | some rk =>
                      simp only [hrk] at hEv1
                      exact ⟨rk, rfl, by rw [← hval1, symVal_eval_kind, (valKind_beq_iff _ _).mp hEv1.1.1]⟩
                  · simp [hall] at hchk
      | tryCatch body handler =>
        simp only [symCheckStmt] at hchk
        simp only [evalStmt] at hev
        cases hsb : symCheckStmt env specs pool inCall postOpt body sym with
        | none => simp [hsb] at hchk
        | some bs =>
          cases hsh : symCheckStmt env specs pool inCall postOpt handler sym with
          | none => simp [hsb, hsh] at hchk
          | some hs =>
            simp only [hsb, hsh] at hchk; injection hchk with ho; subst ho
            cases h1 : evalStmt env k inCall body s with
            | none => simp [h1] at hev
            | some res1 =>
              simp only [h1] at hev
              obtain ⟨hNe1, hObls1, hPost1, hNorm1⟩ := ihS inCall postOpt body sym ρ s bs res1 hb hm hpb hsb h1
              cases hst1 : res1.status with
              | preFailed => exact False.elim (hNe1 hst1)
              | normal =>
                simp only [hst1] at hev; injection hev with hr; subst hr
                refine ⟨hNe1, hObls1, hPost1, fun h => ?_⟩
                rcases hNorm1 h with ⟨sym1, hmem1, ρ1, hag1, hb1, hle1, hm1⟩
                exact ⟨sym1, List.mem_append.mpr (Or.inl hmem1), ρ1, hag1, hb1, hle1, hm1⟩
              | returned rv =>
                simp only [hst1] at hev; injection hev with hr; subst hr
                exact ⟨hNe1, hObls1, hPost1, fun h => by rw [hst1] at h; cases h⟩
              | runtimeFail =>
                simp only [hst1] at hev
                cases h2 : evalStmt env k inCall handler s with
                | none => simp [h2] at hev
                | some res2 =>
                  simp only [h2] at hev; injection hev with hr; subst hr
                  obtain ⟨hNe2, hObls2, hPost2, hNorm2⟩ := ihS inCall postOpt handler sym ρ s hs res2 hb hm hpb hsh h2
                  refine ⟨hNe2, hOblsAppend hObls1 hObls2, postSafeOpt_with_obls hPost2, fun h => ?_⟩
                  rcases hNorm2 h with ⟨sym2, hmem2, ρ2, hag2, hb2, hle2, hm2⟩
                  exact ⟨sym2, List.mem_append.mpr (Or.inr hmem2), ρ2, hag2, hb2, hle2, hm2⟩
      | fail =>
        simp only [symCheckStmt] at hchk; injection hchk with ho; subst ho
        simp only [evalStmt] at hev; injection hev with hr; subst hr
        exact ⟨(by intro hc; cases hc), (fun _ h => by cases h), postSafeOpt_of_nonReturn (fun _ h => by cases h), fun h => by cases h⟩
      | promise cond =>
        simp only [symCheckStmt] at hchk
        simp only [evalStmt] at hev; injection hev with hr; subst hr
        by_cases hc : symCheckCond pool sym cond
        · simp only [hc, ↓reduceIte] at hchk; injection hchk with ho; subst ho
          exact ⟨(by intro h; cases h),
            (fun o ho => by cases ho with | head => exact symCheckCond_sound hb hm hc env | tail _ h => cases h),
            postSafeOpt_of_nonReturn (fun _ h => by cases h),
            fun _ => ⟨sym, List.Mem.head _, ρ, agreeLt_refl _ _, hb, Nat.le_refl _, hm⟩⟩
        · simp [hc] at hchk

theorem symCheckVerb_sound {env : Env} {specs : EnvSpec} {pool : CertPool}
    {name : Name} {vdef : VerbDef} {vspec : VerbSpec}
    (hEnv : symCheckEnv env specs pool = true)
    (hv : env.findVerb name = some vdef)
    (hvs : specs.findVerb name = some vspec) :
    ∀ (s : State) (argVals : List Val) (bound : List (Name × Val)) (fuel : Nat) (res : ExecResult),
      ParamsMatch vspec.params argVals →
      bindParams vdef.params argVals = some bound →
      ThingFieldsMatch bound vspec.thingFields s →
      GlobalsMatch vspec.globals s →
      (∃ fPre oblsPre, evalExpr env fPre vdef.pre { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap } = .ok (.bool true) oblsPre) →
      evalStmt env fuel true vdef.body { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap } = some res →
      res.status ≠ .preFailed ∧
      (∀ o ∈ res.obls, ObligationHolds env o) ∧
      (res.status = .normal → vdef.returnsValue = false → ObligationHolds env ⟨vdef.post, { res.state with answer := none }⟩) ∧
      (∀ rv, res.status = .returned rv → ¬ (vdef.returnsValue = true ∧ rv = none) →
        ObligationHolds env ⟨vdef.post, { res.state with answer := rv }⟩) := by
  intro s argVals bound fuel res hpm hbind htfm hgm hPre hev
  unfold symCheckEnv at hEnv
  simp only [Bool.and_eq_true, List.all_eq_true] at hEnv
  have hvMem : vdef ∈ env.verbs := List.mem_of_find?_eq_some hv
  have hvName0 := List.find?_some hv
  have hvName : vdef.name = name := beq_iff_eq.mp hvName0
  have hChk0 := hEnv.1 vdef hvMem
  rw [hvName, hvs] at hChk0
  unfold symCheckVerb at hChk0
  by_cases hvn : vdef.name != vspec.name || vdef.params != vspec.params.map Prod.fst
  · simp [hvn] at hChk0
  · simp only [hvn, Bool.false_eq_true, ↓reduceIte] at hChk0
    have hvParamsEq : vdef.params = vspec.params.map Prod.fst := by
      cases h : (vdef.params == vspec.params.map Prod.fst) with
      | true => exact beq_iff_eq.mp h
      | false =>
        have : (vdef.params != vspec.params.map Prod.fst) = true := by simp [bne, h]
        simp [this] at hvn
    by_cases hrvMatch : vdef.returnsValue != vspec.returnKind.isSome
    · simp [hrvMatch] at hChk0
    · simp only [hrvMatch, Bool.false_eq_true, ↓reduceIte] at hChk0
      cases hbs : buildSymFromSpec vspec.params vspec.thingFields vspec.globals with
      | none => simp [hbs] at hChk0
      | some bPair =>
        rcases bPair with ⟨sym0, fReqs⟩
        simp only [hbs] at hChk0
        cases hpreAss : symAssumeExpr pool true sym0 vdef.pre with
        | none => simp [hpreAss] at hChk0
        | some preStates =>
          simp only [hpreAss, List.all_eq_true] at hChk0
          have hBind' : bindParams (vspec.params.map Prod.fst) argVals = some bound := by rw [← hvParamsEq]; exact hbind
          obtain ⟨hb0, hFrLt, ρ0, hm0, _⟩ := buildSymFromSpec_sound hbs hpm hBind' htfm hgm
          rcases hPre with ⟨fPre, oblsPre, hevPre⟩
          rcases symAssumeExpr_sound hb0 hm0 hpreAss hevPre with ⟨sym1, hMem1, ρ1, _, hb1, hle1, hm1⟩
          have hChk1 := hChk0 sym1 hMem1
          let po : PostObl := ⟨vdef.post, vdef.returnsValue, vspec.globals, fReqs, vspec.returnKind⟩
          cases hBodyChk : symCheckStmt env specs pool true (some po) vdef.body sym1 with
          | none => simp [po, hBodyChk] at hChk1
          | some endStates =>
            simp only [po, hBodyChk] at hChk1
            have hPb : PostBounded sym1.nextId (some po) := fun q hq => Nat.lt_of_lt_of_le (hFrLt q hq) hle1
            obtain ⟨hNe, hObls, hPost, hNorm⟩ := (symCheckEnv_sound_all env specs pool (by unfold symCheckEnv; simp only [Bool.and_eq_true, List.all_eq_true]; exact hEnv) fuel).2.2.2.2.2.2
              true (some po) vdef.body sym1 ρ1 { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
              endStates res hb1 hm1 hPb hBodyChk hev
            refine ⟨hNe, hObls, ?_, ?_⟩
            · intro hstN hrvF
              simp only [hrvF, Bool.false_eq_true, ↓reduceIte, List.all_eq_true] at hChk1
              rcases hNorm hstN with ⟨symE, hEMem, ρE, _, hbE, _, hmE⟩
              have hEAll := hChk1 symE hEMem
              simp only [Bool.and_eq_true] at hEAll
              have hEndB : ({ symE with answer := none } : SymState).bounded :=
                ⟨hbE.1, hbE.2.1, hbE.2.2.1, hbE.2.2.2.1, hbE.2.2.2.2.1, hbE.2.2.2.2.2.1, hbE.2.2.2.2.2.2.1,
                 hbE.2.2.2.2.2.2.2.1, hbE.2.2.2.2.2.2.2.2.1, hbE.2.2.2.2.2.2.2.2.2.1, (fun _ h => by cases h)⟩
              have hEndM : ({ symE with answer := none } : SymState).matches ρE { res.state with answer := none } :=
                ⟨hmE.1, hmE.2.1, hmE.2.2.1, hmE.2.2.2.1, hmE.2.2.2.2.1, hmE.2.2.2.2.2.1, hmE.2.2.2.2.2.2.1,
                 hmE.2.2.2.2.2.2.2.1, hmE.2.2.2.2.2.2.2.2.1, hmE.2.2.2.2.2.2.2.2.2.1, hmE.2.2.2.2.2.2.2.2.2.2.1,
                 (fun _ h => by cases h)⟩
              exact symCheckCond_sound hEndB hEndM hEAll.1 env
            · intro rv hstR hnotBad
              cases hrv : vdef.returnsValue with
              | true =>
                have hne : rv ≠ none := fun hc => hnotBad ⟨hrv, hc⟩
                exact ((hPost rv hstR).1 hrv hne).1
              | false =>
                rcases (hPost rv hstR).2 hrv with ⟨hrvN, hHolds, _, _⟩
                subst hrvN; exact hHolds

theorem symCheckWorkout_sound {env : Env} {specs : EnvSpec} {pool : CertPool}
    {name : Name} {wdef : WorkoutDef} {wspec : WorkoutSpec}
    (hEnv : symCheckEnv env specs pool = true)
    (hw : env.findWorkout name = some wdef)
    (hws : specs.findWorkout name = some wspec) :
    ∀ (s : State) (argVals : List Val) (bound : List (Name × Val)) (fuel : Nat) (res : ExecResult),
      ParamsMatch wspec.params argVals →
      bindParams wdef.params argVals = some bound →
      ThingFieldsMatch bound wspec.thingFields s →
      GlobalsMatch wspec.globals s →
      (∃ fPre oblsPre, evalExpr env fPre wdef.pre { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap } = .ok (.bool true) oblsPre) →
      evalStmt env fuel true wdef.body { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap } = some res →
      res.status ≠ .preFailed ∧
      (∀ o ∈ res.obls, ObligationHolds env o) ∧
      (∀ v, res.status = .returned (some v) → ObligationHolds env ⟨wdef.post, { res.state with answer := some v }⟩) := by
  intro s argVals bound fuel res hpm hbind htfm hgm hPre hev
  unfold symCheckEnv at hEnv
  simp only [Bool.and_eq_true, List.all_eq_true] at hEnv
  have hwMem : wdef ∈ env.workouts := List.mem_of_find?_eq_some hw
  have hwName0 := List.find?_some hw
  have hwName : wdef.name = name := beq_iff_eq.mp hwName0
  have hChk0 := hEnv.2 wdef hwMem
  rw [hwName, hws] at hChk0
  unfold symCheckWorkout at hChk0
  by_cases hwn : wdef.name != wspec.name || wdef.params != wspec.params.map Prod.fst
  · simp [hwn] at hChk0
  · simp only [hwn, Bool.false_eq_true, ↓reduceIte] at hChk0
    have hwParamsEq : wdef.params = wspec.params.map Prod.fst := by
      cases h : (wdef.params == wspec.params.map Prod.fst) with
      | true => exact beq_iff_eq.mp h
      | false =>
        have : (wdef.params != wspec.params.map Prod.fst) = true := by simp [bne, h]
        simp [this] at hwn
    cases hbs : buildSymFromSpec wspec.params wspec.thingFields wspec.globals with
    | none => simp [hbs] at hChk0
    | some bPair =>
      rcases bPair with ⟨sym0, fReqs⟩
      simp only [hbs] at hChk0
      cases hpreAss : symAssumeExpr pool true sym0 wdef.pre with
      | none => simp [hpreAss] at hChk0
      | some preStates =>
        simp only [hpreAss, List.all_eq_true] at hChk0
        have hBind' : bindParams (wspec.params.map Prod.fst) argVals = some bound := by rw [← hwParamsEq]; exact hbind
        obtain ⟨hb0, hFrLt, ρ0, hm0, _⟩ := buildSymFromSpec_sound hbs hpm hBind' htfm hgm
        rcases hPre with ⟨fPre, oblsPre, hevPre⟩
        rcases symAssumeExpr_sound hb0 hm0 hpreAss hevPre with ⟨sym1, hMem1, ρ1, _, hb1, hle1, hm1⟩
        have hChk1 := hChk0 sym1 hMem1
        let po : PostObl := ⟨wdef.post, true, wspec.globals, fReqs, some wspec.returnKind⟩
        cases hBodyChk : symCheckStmt env specs pool true (some po) wdef.body sym1 with
        | none => simp [po, hBodyChk] at hChk1
        | some endStates =>
          have hPb : PostBounded sym1.nextId (some po) := fun q hq => Nat.lt_of_lt_of_le (hFrLt q hq) hle1
          obtain ⟨hNe, hObls, hPost, _⟩ := (symCheckEnv_sound_all env specs pool (by unfold symCheckEnv; simp only [Bool.and_eq_true, List.all_eq_true]; exact hEnv) fuel).2.2.2.2.2.2
            true (some po) wdef.body sym1 ρ1 { s with locals := bound, answer := none, oldGlobals := s.globals, oldHeap := s.heap }
            endStates res hb1 hm1 hPb hBodyChk hev
          exact ⟨hNe, hObls, fun v hst => ((hPost (some v) hst).1 rfl (by intro hc; cases hc)).1⟩

theorem symCheckProgram_sound {prog : Program} {specs : EnvSpec} {init : InitSpec} {pool : CertPool}
    (hChk : symCheckProgram prog specs init pool = true) :
    ∀ (s : State) (fuel : Nat) (res : ExecResult),
      InitMatches init s →
      runProgram prog fuel s = some res →
      res.status ≠ .preFailed ∧
      (∀ o ∈ res.obls, ObligationHolds prog.env o) := by
  intro s fuel res him hrun
  unfold symCheckProgram at hChk
  by_cases hEnvF : !symCheckEnv prog.env specs pool
  · simp [hEnvF] at hChk
  · simp only [hEnvF, Bool.false_eq_true, ↓reduceIte] at hChk
    have hEnvOk : symCheckEnv prog.env specs pool = true := by
      cases h : symCheckEnv prog.env specs pool with | true => rfl | false => simp [h] at hEnvF
    cases hbs : buildSymFromInit init with
    | none => simp [hbs] at hChk
    | some sym0 =>
      simp only [hbs] at hChk
      cases hMain : symCheckStmt prog.env specs pool false none prog.main sym0 with
      | none => simp [hMain] at hChk
      | some outs =>
        obtain ⟨hb0, ρ0, hm0⟩ := buildSymFromInit_sound hbs him
        obtain ⟨hNe, hObls, _, _⟩ := (symCheckEnv_sound_all prog.env specs pool hEnvOk fuel).2.2.2.2.2.2
          false none prog.main sym0 ρ0 s outs res hb0 hm0 trivial hMain hrun
        exact ⟨hNe, hObls⟩

end EnglishScriptSymbolic
