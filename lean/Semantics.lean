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
