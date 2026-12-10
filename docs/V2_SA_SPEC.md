# EnglishScript 1.1–1.53 Unified Syntax & Architecture Specification (All 53 Tier S + Tier A Features)

**Release Span:** `1.1.0` through `1.53.0` (`+0.1.0` per feature in exact Master Impact Rank order)
**Baseline:** EnglishScript `1.0.0` (`docs/V1_DESIGN.md`, `docs/SYNTAX.md`, `docs/PROOFS.md`, `englishscript/compiler.py`, `prover.py`, `runtime.py`, `lexer.py`, `models.py`, `libraries/page.py`, `app_builder.py`)
**Source Research:** `docs/RESEARCH.md` (§46 Master Impact Ranking & Pillars I–IX deep dives)

---

## 1. Core Architectural Invariants & Backward Compatibility

Every feature from `1.1.0` through `1.53.0` obeys six inviolable laws enforced by the existing test suite (`python -m unittest discover -s tests`):

1. **Frozen `KEYWORDS` (Zero Reserved-Word Bloat) & Lexer Discipline:**
   - `KEYWORDS` in `englishscript/compiler.py` (lines 79–86) gains **zero** new entries across all 53 releases.
   - Every new construct is recognized strictly by **position** (top-level vs. verb-head vs. block-body vs. expression tail) and **surrounding structure** (leading phrase + terminating `:` or `.` + required linking words).
   - **Collision Rule (Single-Reading Axiom):** Whenever a new contextual starter (`Using`, `Find`, `Suppose`, `Imagine`, `Explain`, `Recognize`, `Assess`, `Compare`, `Rank`, `Extract`, `Establish`, `Match`, `Propose`, `Provided`, `Release`, `Acting`, `Authorize`, `Revoke`, `Record`, `Discharge`, `Waive`, `Escalate`, `Interpret`, `Confirm`, `Policy`, `Restore`, `Verify`, `Install`, `Request`, `Consider`, `Adapt`, `Compose`, `Save`, `Look`) collides with a user-defined verb, kind, variable, or role in scope at that site, the compiler **refuses the sentence showing both readings** rather than silently guessing.
   - **Dispatch Order vs. `BORROWED`, `FILLERS`, `borrowed_advice`, & `read_type_name` (`compiler.py:133–188, 2939–2948, 10501–10560`):**
     - `Using` (`BORROWED["using"] = "use"`) and `Show` (`BORROWED["show"] = "say"`) live in `BORROWED`. Contextual parsers for `Using <provider> as the <contract>:` (`P2`) and `Show <panel>.` (`W1`, active only inside `At` route blocks when `page` is loaded) run **before** `start_advice`/`BORROWED` fallback, AND `borrowed_advice` (used by `advise_inside` during linting) exempts valid `Using ... as the ...:` and `Show <panel>.` forms. Invalid forms like `Using math.` or `Show "hi".` still fall through cleanly to `BORROWED` so every existing linter test passes unchanged.
     - `table_advice` adds explicit `||` detection (since `|` joins `TOKEN_RE`) so `If x == 1 || y == 2:` inside refused blocks keeps exact `test_linter.py:189–197` and `385` advice.
     - `compiler.py:read_type_name` picks the **longest match** across `{match_generic, match_contract, match_noun, match_choice_set, match_refinement, also}` rather than greedy kind-first (preventing prefix collisions like `shift` shadowing `shift status` in `P6`).
     - Role-projected views (`F8`) use ONLY `A <role> view of a <kind> shows:`, eliminating any top-level `Show` collision.
     - Deterministic-first parsing (`I11`) reuses existing `raw as a <type>` (eliminating any `FILLERS`/`BORROWED` collision).
   - **Lexer Extensions (`englishscript/lexer.py`):**
     - Explicit `TOKEN_RE` ordering: multi-character operators FIRST (`..<` before `..` before `.`; `<=>` before `<=`; `=>` before `=`; `>=`; `!=`), plus `[` `]`, `~`, and Unicode math punctuation `∀ ∃ ∈ ∉ ⊆ ≤ ≥ ≠ ∧ ∨ ¬ ⇒ ⇔ · | ∞`. Symbols `ℕ`, `ℕ₀`, `ℤ`, `ℚ`, `ℝ` match existing `WORD` (`[^\W\d_]\w*`); `ℝ≥0` and `Real>=0` lex cleanly as 3 tokens (`WORD`, `PUNCT("≥"|">=")`, `NUMBER("0")`) and are combined in `_math_syntax.py`.
     - **Conservative Opener Registration (Zero False Positives on User Verbs):** Only unambiguous single-word openers (`using`, `suppose`, `consider`, `possibility`, `provided`, `policy`, `imagine`, `propose`, `inputs`, `examples`, `counterexamples`) join `_BLOCK_OPENER_SINGLE`/`OPENERS`. Multi-word starters (`("acting", "as")`, `("within", "an")`, `("at", "<TEXT>")`, `("at", "any")`, `("compared", "with")`, `("match", "each")`, `("accept", "when")`, `("test", "cases")`, `("borderline", "examples")`, `("in", "an")`, `("for", "<NUMBER>")`, `("if", "none")`, `("find", ...)`, `("prefer", ":")`, `("ask", ... "allowing ... to:")`, `("ask", "the", "model", "for", "a", "verified")`, `("let", ... "where:")`) are matched via structured `_BLOCK_OPENER_PAIR` / `_is_block_opener_start` / `_check_blocks` checks so user verbs like `To test a dragon:` or `Match Smaug.` are never misclassified!
     - `_paren_depth` counts `(` and `[` as `+1` and `)` and `]` as `-1` so half-open math intervals `(0, 1]` and `[0, 1)` balance cleanly to `0` on multi-line continuations while `compiler.py` enforces exact matching except in interval-type position.
     - Zero inline colons are used in `E15` (`An assumption called ... is ...`) or `M1`/`M5` quantifiers (`∀ x ∈ S, P` / `forall x in S, P`), preserving `_two_sentences` untouched!
     - All prose child sentences inside indented blocks begin with a capital letter (consistent with `linter.py`'s capitalization rule). Symbolic math constraint lines inside `Find ... where:` (`3x + 2y ≤ 120.`, `x + y ≤ 10.`) starting with a number or lowercase decision variable are explicitly exempted from `linter.py:capital()` alongside `1.0.0`'s existing exemptions for choice variants, record fields, and contract verb signatures.
     - Multiple `This chapter ...` header sentences (`This chapter is a constitution.`, `This chapter is a portable concept package.`, `This chapter shares only ...`) are permitted in any order at the top of a chapter file (before definitions).

2. **Zero Banned or Implementation Jargon in User-Facing Messages:**
   - `tests/test_linter.py` (`test_no_compiler_words_in_any_message`) scans every non-docstring multi-word string literal in `compiler.py`, `lexer.py`, `runtime.py`, and `linter.py` (and all linter outputs) against:
     ```python
     BANNED = ("token", "syntax", "parse", "invalid", "illegal", "unexpected", "identifier",
               "expression", "statement", "operator", "string", "boolean", "null", "exception", "eof")
     ```
     (case-insensitive, singular or plural `\bs?\b`).
   - All new modules (`solver.py`, `lean_backend.py`, `web_targets.py`, `describe.py`, `eval_challenge.py`, `pgre.py`, `_math_syntax.py`, `_ai_syntax.py`, `_policy_syntax.py`) MUST obey the exact same rule AND avoid implementation jargon (`taint`, `lattice`, `contravariant`, `monomorphize`, `SMT`, `closure`, `lambda`, `quantifier`, `interface`, `type parameter`, `refinement type`, `AST`, `bytecode`, `sandbox`, `serialization`) in user-facing text.
   - **Vocabulary Substitutions Enforced Throughout This Spec:**
     - Use `"grant"` or `"authorization"` (never `"delegation token"`).
     - Use `"disallowed change"` / `"may not move"` (never `"illegal transition"`).
     - Use `"calculation"` / `"rule"` (never `"expression"` / `"statement"`).
     - Use `"value"` / `"read directly"` (never `"parsed value"` / `"exact_parsed"`).
     - Use `"valid"` / `"is not valid"` / `"does not meet the rule"` (never `"invalid"` — including a clean breaking upgrade in `libraries/page.py` replacing `can be invalid` with `can be valid`!).
     - Use `"nothing"` (never `"null"`).
     - Use `"symbol"` / `"sign"` (never `"operator"`).
     - Use `"isolated check"` (never `"sandbox"` in user-facing diagnostics).
     - Use `"contract"` (never `"interface"`).

3. **`RULES` Synchronization (`test_every_rule_names_a_real_section`) & `PROBLEM_NAMES`:**
   - Any new key added to `RULES` in `englishscript/lexer.py` MUST point to an existing section heading in `docs/SYNTAX.md` (new sections `19.1`–`19.x` are added alongside the feature that introduces a new `RULES` key, or existing sections `1`–`18.6` are referenced).
   - New diagnostic `CATEGORIES` in `lexer.py` (keeping all existing 13 intact):
     - `"authority": ("Authority", "of authority")` (`E9`, `G3`)
     - `"evidence": ("Evidence", "of evidence")` (`E5`, `I11`, `G14`)
     - `"accessibility": ("Accessibility", "of accessibility")` (`W3`)
     - `"policy": ("Policy", "of policy")` (`E7`, `PGRE-1`)
   - Concise new `PROBLEM_KINDS` in `lexer.py`: `an unauthorized action`, `an ungrounded extraction`, `an exhausted allowance`, `a missing solution`, `a search limit`, `a broken assumption`, `a forbidden policy action`, `an unmet quality goal`, `an ambiguous obligation`, `a missing obligation`, `a scan limit`, `a model budget`, `an unbounded optimization`.

4. **Semver, Per-File Header Compatibility & Canonical Program Digest (`ast_sha256`):**
   - Each completed feature bumps `englishscript/__init__.py` (`__version__ = "1.<N>.0"`, `SYNTAX_VERSION = "1.<N>.0"`), `englishscript/compiler.py` (`SYNTAX_MAJOR = 1`, `SYNTAX_MINOR = <N>`), and `CHANGELOG.md` by `+0.1.0`, from `1.1.0` (`N=1`) to `1.53.0` (`N=53`).
   - `compiler.py:version_header` accepts `EnglishScript 1.<k>.` whenever `0 <= k <= SYNTAX_MINOR`, and continues accepting `EnglishScript 0.1.` and headerless files. Mixed-version chapters remain valid per file.
   - **Canonical Program Digest (`ast_sha256`, shared by `E15`, `G3`, `F3`, `PGRE-1`):** SHA-256 over the normalized token stream of the main file and every transitively loaded chapter/constitution in deterministic import order (stripping comments and trailing whitespace, preserving token kind, normalized text, and `INDENT`/`DEDENT`/`END` structure).

5. **Unified Output Binding, Confidence & Intentional Breaking Improvements:**
   - **Unified Output Inference Rule:** Whenever an AI/async/verification sentence names the output type (`Recognize`, `Extract`, `Assess`, `Compare`, `Rank`, `Compose`, `Interpret`, `Verify ... as a rewrite of`, `Request`), the compiler **infers the result type automatically** (an explicit `(<type>)` annotation is optional, never forced for synthesized types like `grounded <record>` or `verified implementation of <verb>`). All such sentences support `and let [the] <name> [(<type>)] be the result [and [let] <aux> be the likelihood | report]` and `and set <target> to the result`.
   - **Unified Confidence/Margin Phrasing:** `with at least <pct> confidence [and a margin of at least <pct>]` across `C1`, `C3`, `I2`, and `I7`.
   - **Documented Intentional Breaking Improvements Across `1.1.0`–`1.53.0`:**
     | Release | ID | Breaking Improvement | Affected Legacy Code / Tests to Update |
     |---|---|---|---|
     | `1.1.0` | `P11` | `private` and `confidential` enforce **implicit control-flow non-interference (`pc_protected`)** universally (closing `V1_DESIGN.md:428`), including `Try:`, loop exits, and non-private state mutations. | Any code branching on a secret before an external sink or public mutation must avoid the sink or explicitly audit with `Release ... as public because "..."`. |
     | `1.2.0` | `P6` | Kind-shorthand lifecycles forbid `Now <thing> is not <state>.` (a lifecycle thing is always in exactly one state). | Lifecycle code uses `Now <thing> is <target-state>.` only. |
     | `1.9.0` | `E5` | `Acting as <actor>:` (`E9`) refuses `opinion`-level (model/judge-guessed) actor expressions at compile time. | Require verified/established or non-opinion actor bindings in `Acting as`. |
     | `1.20.0` | `W3` | `field`, `editor`, `menu` add explicit `label` (distinct from `hint`); `picture` adds `decorative`; `_web_style.py` upgrades WCAG 2.0 `0.03928` threshold to WCAG 2.1 `0.04045`; opt-in rules / `--strict-a11y` fail low-contrast palettes and unlabelled controls. | Update `site/` or apps opting into `Every look meets WCAG AA contrast.` / `Every field has a label.`. |
     | `1.21.0` | `W4` | Public `page` panels are statically enforced `P11` disclosure sinks (refusing `private`/`confidential` values in `wording`/`label`/`hint`/`caption` and reparenting via `Set widget's panel to ...`). | Route confidential UI data through a `confidential panel` or `Release ... as public because "..."`. |
     | `1.24.0` | `M0` | `the square root of x` and non-whole powers (`x raised to the power of 0.5`) now have orthogonal exactness flag **`real`** (`float64` with NaN/Inf/complex traps), replacing the legacy 12-place `Fraction` truncation workaround; turning `real` into exact `number`/`money` requires an explicit `rounded to ...` gate. | Update `tests/test_englishscript.py:2664–2676`, `tests/test_proofs.py:280`, `tests/test_examples.py:73`, and `examples/newton.english` where exact `number` was assumed after `square root` / `0.5` power. |
     | `1.25.0` | `M1` | `!=` becomes an accepted ASCII math dual of `≠` / `is not` (while `==` and condition-level `||` remain refused). | Update `tests/test_linter.py:383` (`"If 1 != 1:"`). |
     | `1.47.0` | `W8` | `libraries/page.py` replaces banned-word adjective `can be invalid` on `field`/`editor` with `can be valid` (default `valid`, toggled to `not valid` on failure). | Update `tests/test_page.py`, `tests/test_web_core.py`, `tests/test_web_app.py:91`, and any `page` examples referencing `is invalid` to `is not valid`. |

6. **Four-System Epistemic Honesty & Fail-Closed Soundness:**
   - **System 0** owns control flow, exact arithmetic (`Fraction`), state mutations, privacy/integrity/modal firewalls, authority, budgets, and runtime enforcement.
   - **System 1** (`Judge`, `Recognize`, `Assess`, `Compare`, `Rank`) returns calibrated probabilities/scores tagged `opinion`; never silently impersonates `verified` evidence or formal probability distributions.
   - **System 2** (`Ask the model`, `Extract`, `Compose`, `Propose`) produces untrusted proposals validated deterministically by System 0 (`where`, verbatim span grounding, constrained types, tool allow-lists).
   - **System 3** (`--prove`, `provably`, `P6`, `P11`, `E7`, `PGRE-1`, `I10`, `L1`, `G3`) is sound: whenever a check exceeds decidability or budgets, it reports `"I can't tell"` (`status="unknown"`). Mandatory compile-time gates (`provably`, `P6`, `E7`, `I10`, `PGRE-1`, `G3`) are **strictly fail-closed** (`unknown` = refuse).

---

## 2. Modular Architecture & Interface Contracts (Zero Circular Imports)

To keep `compiler.py`, `prover.py`, and `runtime.py` maintainable across 53 releases, heavy subsystems live in **six new focused modules** plus **three lightweight syntax helper modules** (`_math_syntax.py`, `_ai_syntax.py`, `_policy_syntax.py`, mirroring `libraries/_web_syntax.py`).

### Dependency DAG (Strictly Acyclic)
```text
stdlib only
  └── solver.py  (SimplexSolver, InfVal, LinTerm, CP/LP/MIP, Bipartite Matching, Normal CDF/Quantiles, Intervals)
  └── lexer.py
        └── runtime.py  (uses solver.py for Interval/Distribution/Recourse helpers)
        └── prover.py   (imports & re-exports SimplexSolver/InfVal/LinTerm from solver.py)
        └── libraries/_web_style.py  (includes W3 WCAG 2.1 contrast & a11y checkers)
              └── libraries/_web_syntax.py, libraries/page.py
        └── _math_syntax.py, _ai_syntax.py, _policy_syntax.py
              └── compiler.py  (imports prover, runtime, lexer, syntax helpers)
                    └── pgre.py           (lazy fresh isolated Compiler() + prover checks; Pyodide-included)
                    └── models.py         (listeners, tool loop, Transcript; Pyodide-included)
                    └── describe.py       (pure-Python certificates/diff/questions/describe; Pyodide-included)
                    └── eval_challenge.py (pure-Python S13 QuickCheck / C11 / G5; Pyodide-included)
                    └── web_targets.py    (CLI-only; excluded from Pyodide zip)
                    └── lean_backend.py   (CLI-only; excluded from Pyodide zip)
                          └── app_builder.py & __main__.py
```
`app_builder.py:EXCLUDED_MODULES` adds ONLY truly CLI-only modules (`"lean_backend.py"`, `"web_targets.py"`), keeping pure-Python `solver.py`, `pgre.py`, `describe.py`, `eval_challenge.py`, and `_*_syntax.py` inside Pyodide bundles so `S13`, `E11`, `E12`, `I10`, and `PGRE-1` work natively in browser apps and the Playground!

### 2.1 Existing Module Responsibilities

| Module | Owned Responsibilities Across `1.1.0`–`1.53.0` |
|---|---|
| `englishscript/lexer.py` | `CATEGORIES`, `RULES`, concise `PROBLEM_KINDS`; Unicode/ASCII math symbols, `..`/`..<`, `[` `]`, `~`, zero-whitespace `.` metadata, balanced `()`/`[]` `_paren_depth`, all new block openers (`M1`, `M2`, `M5`). |
| `englishscript/compiler.py` + `_*_syntax.py` | Frozen `KEYWORDS`; relaxed verb-head ordering; contextual parsing & type-checking for all 53 constructs; `pc_protected` & `pc_sources` (`P11`); `ChoiceSet.lifecycle` (`P6`); effect-row abilities & `Using` (`P2`); monotonic `E9` authority; Biba integrity & `origin` (`E5`, `I11`); modal `imagined` tag (`G14`); dimensional types (`P7`); orthogonal `real` exactness flag (`M0`); `interval` (`F12`); `Distribution` (`M9`); canonical `ast_sha256`; `SYNTAX_MINOR`; compiled `program.ir` for `W5`. |
| `englishscript/runtime.py` | Per-strand handler/actor/allowance stacks in `Strands` (`P2`, `E9`, `F4`); snapshot-immune monotonic spend ledger (`F4`); `World.revisions`, `code_epoch`, unconditional `_commit_pending_swaps()` (`PGRE-1`); `ProvenanceLog` with call-time input snapshots (`E2`); `RealValue` (NaN/Inf/complex-trapping float64, `M0`); `IntervalValue` with monotonic unique IDs (`F12`); `DistributionValue` with unique IDs (`M9`); `VerifiedCalculation` (`I10`); `DurableCheckpoint` event-sourced replay (`F3`); typed `ConfirmedCache` (`I13`). |
| `englishscript/prover.py` | Re-exports `SimplexSolver`/`InfVal`/`LinTerm` from `solver.py`; `PathState` extensions (lifecycle state sets & dynamic RHS + reaction invalidation, `Assumptions`, `provenance`/`origin`, `real` outward intervals, `Interval` correlated linear variables, `Distribution` outward-bracketed LP quantile lowering, `Ratio Bounds Lemma`, polarized `∀`/`∃` Skolemization `M5`, strict pure-loop-free 2-run self-composition `P11`/`E12`, same-tier disjointness `E7`, `C' ∧ ¬C` UNSAT check `G3`, UI settle invariants `W4`, `I4` tool havoc). |
| `englishscript/models.py` | Preserves 4-arg `(question, state, shape, complaint)` listener contract (`I4` passes tools via `shape["tools"]`); `Transcript` (`tool_trace`, `code_swap`, `concept_hash`); `Recognize`/multi-label/score (zero-sum guard)/swap-debiased `Compare`/`Rank` (`C1`, `C2`, `C3`); grounded `Extract` (`C5`); `F4` worst-case cost escrow hook. |
| `englishscript/libraries/page.py` + `_web_syntax.py` + `_web_style.py` | WCAG 2.1 `0.04045` luminance/contrast & a11y checkers in `_web_style.py` (`W3`); `omitted` DOM exclusion & `confidential panel` (`W4`); `label`, `decorative`, `opened from` (`W3`); `At` route table & normalized dead-link checker (`W1`); `Inside` unnamed markup (`W2`); `valid` replacing `invalid` + `expecting a <type>` + `<field>'s value` (`W8`). |
| `englishscript/app_builder.py` & `__main__.py` | CLI flags dispatch; adds CLI-only modules to `EXCLUDED_MODULES`; delegates heavy work to the 6 new modules. |

### 2.2 Six New Focused Modules (Exact Public Interfaces)

All six modules are 100% pure Python stdlib (zero circular imports), with optional external tool invocation isolated to `lean_backend.py` (CLI-only `lean` subprocess) and `models.py` (network listeners).

#### 1. `englishscript/solver.py` (Pure-Stdlib Leaf — Powers `prover.py`, `P4`, `M6`, `F12`, `I7`, `I9`, `M9`, `E2` recourse)
```python
class InfVal: ...
class LinTerm: ...
class SimplexSolver: ...  # Exact rational simplex, re-exported by prover.py

@dataclass(frozen=True)
class VarSpec:
    name: str
    kind: str                      # "int" | "rat" | "choice" | "subset" | "assign"
    lo: Fraction | None = None
    hi: Fraction | None = None
    domain: tuple[object, ...] = ()
    keys: tuple[object, ...] = ()  # for "assign" maps

@dataclass(frozen=True)
class LinearConstraint:
    coeffs: dict[str, Fraction]
    op: str                        # "<=" | "<" | "=" | ">=" | ">" | "!="
    rhs: Fraction
    label: str = ""

@dataclass(frozen=True)
class Objective:
    direction: str                 # "min" | "max"
    coeffs: dict[str, Fraction]
    const: Fraction = Fraction(0)

@dataclass(frozen=True)
class SolveResult:
    status: str                    # "optimal" | "feasible" | "infeasible" | "unbounded" | "limit"
    assignment: dict[str, object]
    objective_values: tuple[Fraction, ...]
    steps_used: int

class ConstraintModel:
    vars: list[VarSpec]
    linear: list[LinearConstraint]
    all_different: list[tuple[str, ...]]
    predicates: list[Callable[[dict[str, object]], bool]]
    objectives: list[Objective]

def solve_model(
    model: ConstraintModel,
    *,
    max_steps: int = 100_000,
    branch_scorer: Callable[[dict[str, object], str, list[object]], list[object]] | None = None,
    max_guidance_calls: int = 0,
) -> SolveResult: ...

def solve_lp_mip(
    vars: list[VarSpec],
    constraints: list[LinearConstraint],
    objective: Objective | None,
    *,
    max_bb_nodes: int = 10_000,
    max_pivots: int = 50_000,
) -> SolveResult: ...

def solve_max_weight_matching(
    left_ids: list[int],
    right_ids: list[int],
    edges: list[tuple[int, int, Fraction]],
) -> list[tuple[int, int, Fraction]]: ...

def solve_min_l1_recourse(
    current: dict[str, Fraction],
    actionable: set[str],
    target_paths: list[list[LinearConstraint]],
) -> list[dict[str, Fraction]]: ...

def normal_cdf(x: float, mean: float, sd: float) -> float: ...
def normal_quantile_bounds(p: Fraction) -> tuple[Fraction, Fraction]: ...  # certified outward (lo, hi)
def tight_interval_bounds(
    expr_coeffs: dict[int, Fraction],   # keyed strictly by unique monotonic interval IDs
    const: Fraction,
    var_bounds: dict[int, tuple[Fraction, Fraction]],
) -> tuple[Fraction, Fraction]: ...
```
- **Determinism Law:** Variable order = declaration/`Thing.serial` order; value order = declaration/`Thing.serial` order; ties broken lexicographically first; step/pivot/node limits are deterministic integers (never wall-clock timeouts).

#### 2. `englishscript/lean_backend.py` (Powers `L1`, `M5`, `PGRE-1` escalation)
```python
@dataclass(frozen=True)
class LeanObligation:
    name: str
    source_file: str | None
    line: int
    english_text: str
    lean_code: str

@dataclass(frozen=True)
class LeanVerdict:
    name: str
    status: str                    # "holds" | "unknown" | "unavailable"
    lean_file: str
    diagnostic: str = ""

def emit_lean_module(program, *, target_names: set[str] | None = None) -> tuple[str, list[LeanObligation]]: ...
def check_with_lean(
    program,
    *,
    lean_bin: str = "lean",
    timeout_seconds: int = 30,
    target_names: set[str] | None = None,
) -> list[LeanVerdict]: ...
```
- Targets **core Lean 4 (`Init`) ONLY** (zero Mathlib dependency, zero `nlinarith`), using exact rational `EsRat` (`num: Int`, `den: Nat`, `den_pos: den > 0`) and denominator-cleared `Int` arithmetic with `omega` / `decide` / `simp` / `grind`. Sanitizes all identifiers and comments against Lean injection, rejects ANY output mentioning `sorry` even on exit `0`, and returns `status="unavailable"` if `lean` is not on `PATH`.

#### 3. `englishscript/web_targets.py` (CLI-Only — Powers `W5`, `W6`, `W1`, `W4`)
```python
@dataclass(frozen=True)
class BuildArtifact:
    files: dict[str, bytes]        # relative posix path -> UTF-8 HTML/CSS/JS bytes
    routes: tuple[str, ...]
    target: str                    # "static" | "web" | "hybrid"
    warnings: tuple[str, ...]

def build_static_site(source: str, *, folder=None, name=None) -> BuildArtifact: ...
def build_web_app(source: str, *, folder=None, name=None, ai_proxy: str | None = None) -> BuildArtifact: ...
def build_hybrid_site(source: str, *, folder=None, name=None, pyodide_url: str | None = None) -> BuildArtifact: ...
def write_build_artifact(artifact: BuildArtifact, out_dir: str | Path) -> list[Path]: ...
```
- Target 2 (`build_web_app`) compiles `program.ir` to self-contained HTML + CSS + ES-module JS with exact `BigInt` rational `Rat`, fine-grained signal `Keep` settling (`KEEP_ROUNDS = 10`), keyed list reconciliation, `Try:`/`Together as one change:` undo logs, `AbortController`-backed `Strands`, and typed proxy `fetch()` for AI calls (never embedding API keys). Fails closed on unsupported features (`sandbox`, `system`, `Find`, `PGRE-1`) directing the user to `--build-hybrid` or `--build-app`.
- WCAG 2.1 contrast & a11y checks (`check_wcag_contrast`, `check_accessibility_rules`) live in `englishscript/libraries/_web_style.py` so `compiler.py` can invoke them without circular imports.

#### 4. `englishscript/describe.py` (Pure-Python / Pyodide-Included — Powers `F13`, `E15`, `E12`, `E11`, `G12`)
```python
@dataclass(frozen=True)
class GuaranteeCertificate:
    file: str
    ast_sha256: str
    unconditional: list[dict]
    conditional: list[dict]        # carries assumptions + declassifications + Adapt + M9 model assumptions
    empirical: list[dict]          # Judge / Ask / QuickCheck / --eval / real tolerances / dynamic a11y
    declassifications: list[dict]

def build_certificate(source: str, *, folder=None, name=None, eval_summary=None) -> GuaranteeCertificate: ...
def render_certificate(cert: GuaranteeCertificate, *, fmt: str = "markdown") -> str: ...
def describe_program(source: str, *, folder=None, name=None, fmt: str = "markdown", actor: str | None = None) -> str: ...
def semantic_diff(old_source: str, new_source: str, *, old_folder=None, new_folder=None, samples: int = 500, seed: int = 0) -> dict: ...
def analyze_questions(source: str, *, folder=None, name=None, critic_model=None) -> list[dict]: ...
def explain_why(source: str, line: int, *, folder=None, name=None, repo_root=None) -> dict: ...
def simulate_removal(source: str, line: int, *, folder=None, name=None) -> dict: ...
```

#### 5. `englishscript/eval_challenge.py` (Pure-Python / Pyodide-Included — Powers `S13`, `C11`, `G11`, `G5`)
```python
@dataclass(frozen=True)
class PropertyTestResult:
    line: int
    count: int
    seed: int
    passed: bool
    shrunk_case: dict[str, object] | None
    message: str

@dataclass(frozen=True)
class EvalReport:
    concepts: list[dict]
    passed: bool
    warnings: list[str]

@dataclass(frozen=True)
class ChallengeReport:
    immune_goals: list[dict]
    exploits: list[dict]
    survived_goals: list[dict]

def run_property_test(program, spec, *, seed: int = 0) -> PropertyTestResult: ...
def evaluate_concepts(source: str, *, folder=None, name=None, listeners=None) -> EvalReport: ...
def compare_model_replacement(source: str, old_spec: str, new_spec: str, *, folder=None, name=None, max_p95_ms: float | None = None) -> dict: ...
def challenge_program(source: str, *, folder=None, name=None, actor: str | None = None, runs: int = 500, max_depth: int = 12, seed: int = 0, red_team_model=None) -> ChallengeReport: ...
```

#### 6. `englishscript/pgre.py` (Runtime-Included — Powers `I10`, `G3`, `PGRE-1`)
```python
@dataclass(frozen=True)
class SealedContract:
    verb_id: str
    contract_sha256: str
    params: tuple[tuple[str, str, str], ...]
    return_type: str | None
    pre_texts: tuple[str, ...]
    post_texts: tuple[str, ...]
    changes_only: tuple[str, ...]
    never_fails: bool
    allowed_effects: frozenset[str]
    depends_only_on: frozenset[str] | None

@dataclass(frozen=True)
class VerifiedImpl:
    verb_id: str
    contract_sha256: str
    candidate_sha256: str
    source: str
    compiled_body: object
    proof_summary: dict
    backend: str                   # "prover" | "lean4"

@dataclass
class VerbSlot:
    verb_id: str
    sealed_contract: SealedContract
    revisions: dict[int, dict]
    active_rev: int

@dataclass(frozen=True)
class VerifiedCalculation:
    calc_sha256: str
    source: str
    inputs: tuple[tuple[str, str], ...]
    return_type: str
    evaluator: Callable[[dict[str, object]], object]
    proof_summary: dict

def verify_candidate_calculation(source: str, inputs: list[dict], return_type: str, proof_conds: list[str], *, type_prelude: str = "") -> tuple[VerifiedCalculation | None, str | None]: ...
def verify_candidate_rewrite(slot: VerbSlot, candidate_source: str, *, type_prelude: str = "", use_lean: bool = False) -> tuple[VerifiedImpl | None, str | None]: ...
def check_constitution_non_weakening(old_constitution_src: str, new_constitution_src: str) -> tuple[bool, list[str]]: ...
```
- Uses lazy imports of `compiler`/`prover` and compiles every candidate inside a **fresh isolated `Compiler()`** seeded ONLY with `type_prelude` (never mutating or deepcopying a live host `Compiler`).

---

## 3. Master Release Schedule (`1.1.0` → `1.53.0`)

| Version | ID | Feature | Tier | Primary Modules |
|---|---|---|---|---|
| `1.1.0` | `P11` | SPARK Information-Flow & Non-Interference | S | `compiler.py`, `prover.py`, `lexer.py` |
| `1.2.0` | `P6` | P-Style First-Class Entity Lifecycles | S | `compiler.py`, `prover.py`, `runtime.py` |
| `1.3.0` | `P2` | Koka / Unison Tail-Resumptive Scoped Effect Handlers | S | `compiler.py`, `runtime.py`, `prover.py` |
| `1.4.0` | `E9` | Authority-Oriented Programming & Budgeted AI Delegation | S | `compiler.py`, `runtime.py`, `prover.py`, `lexer.py` |
| `1.5.0` | `W5` | Three-Tier Web Compilation Targets (Static + Web-Native JS/CSS) | S | `web_targets.py`, `app_builder.py`, `__main__.py` |
| `1.6.0` | `E15` | Explicit Assumptions & Guarantee Certificates | S | `compiler.py`, `prover.py`, `describe.py`, `__main__.py` |
| `1.7.0` | `I4` | Typed System 0 Tool-Calling for Models | S | `compiler.py`, `models.py`, `runtime.py`, `prover.py` |
| `1.8.0` | `S13` | QuickCheck-Style Property-Based Testing (`SplitMix64` + Shrinking) | S | `compiler.py`, `eval_challenge.py`, `runtime.py` |
| `1.9.0` | `E5` | Evidence-Aware Programming & Biba Integrity Lattice | S | `compiler.py`, `prover.py`, `lexer.py` |
| `1.10.0` | `P4` | MiniZinc Declarative Constraint Solving (`Find ... where: ... Prefer ...`) | S | `compiler.py`, `solver.py`, `prover.py`, `runtime.py` |
| `1.11.0` | `L1` | Lean 4 Tier-1 Escalation Backend (`--emit-lean` / `--prover lean`) | S | `lean_backend.py`, `prover.py`, `__main__.py` |
| `1.12.0` | `E1` | Counterfactual Programming (`Suppose:` / `Consider these possibilities:`) | S | `compiler.py`, `runtime.py`, `prover.py` |
| `1.13.0` | `E2` | Explainable Programming (`Explain why` / `Explain what would have to change`) | S | `compiler.py`, `runtime.py`, `solver.py`, `prover.py` |
| `1.14.0` | `C1` | System 1 `Recognize`, Multi-Label Detection & Calibrated Abstention | S | `compiler.py`, `models.py`, `prover.py` |
| `1.15.0` | `C5` | System 2 Grounded `Extract` (Verbatim Span Verification + `unknown`) | S | `compiler.py`, `models.py`, `prover.py` |
| `1.16.0` | `F8` | Semantic Role-Projected Views (`A <role> view of a <kind> shows:` / `may never reveal`) | S | `compiler.py`, `runtime.py`, `prover.py` |
| `1.17.0` | `I2` | Semantic Collection Operations ("Semantic LINQ" w/ Predicate Pushdown) | S | `compiler.py`, `models.py`, `prover.py` |
| `1.18.0` | `W6` | Hybrid Progressive Hydration & Lazy-Pyodide Site Builder (`--build-hybrid`) | S | `web_targets.py`, `app_builder.py`, `__main__.py` |
| `1.19.0` | `I10` | System 0 Verified Calculation & Rule Isolation | S | `compiler.py`, `pgre.py`, `models.py`, `prover.py` |
| `1.20.0` | `W3` | Static & Structural Accessibility Guarantees + Exact WCAG 2.1 Contrast | A | `libraries/page.py`, `_web_syntax.py`, `_web_style.py` |
| `1.21.0` | `W4` | Verified UI Behavior & SPARK DOM-Omission Privacy (`omitted`) | A | `libraries/page.py`, `compiler.py`, `prover.py`, `web_targets.py` |
| `1.22.0` | `C11` | Teaching Semantic Concepts & Held-Out `--eval` Regression Harness | A | `compiler.py`, `models.py`, `eval_challenge.py`, `__main__.py` |
| `1.23.0` | `F13` | Self-Describing Applications (`--describe`) | A | `describe.py`, `compiler.py`, `__main__.py` |
| `1.24.0` | `M0` | The Exactness Firewall (`exact ℚ` vs. `real ℝ` + NaN/Inf/Complex Traps + Rounding Gates) | A | `compiler.py`, `runtime.py`, `prover.py` |
| `1.25.0` | `M1` | Optional Math Logic, Comparison & Set Symbols (+ ASCII + `a.prop` + `--style`) | A | `lexer.py`, `_math_syntax.py`, `compiler.py`, `linter.py`, `server.py` |
| `1.26.0` | `C2` | System 1 Reusable Anchored Scales & `Assess` | A | `_ai_syntax.py`, `compiler.py`, `models.py`, `prover.py` |
| `1.27.0` | `P7` | F# Compound Units of Measure & Dimensional Analysis | A | `compiler.py`, `runtime.py`, `prover.py` |
| `1.28.0` | `E7` | Defaults & Exceptions (Closed 4-Tier Catala `Policy` Blocks) | A | `_policy_syntax.py`, `compiler.py`, `prover.py`, `lexer.py` |
| `1.29.0` | `G14` | Modal `Imagined<T>` vs. `Real` World Isolation (`Imagine ...:`) | A | `compiler.py`, `runtime.py`, `prover.py` |
| `1.30.0` | `G5` | Artificial Immune System (`--challenge` 3-Stage Engine) | A | `eval_challenge.py`, `prover.py`, `__main__.py` |
| `1.31.0` | `M6` | Optimization as Mathematical Programming (`Find x, y ∈ ℕ₀ ... Maximize/Minimize`) | A | `_math_syntax.py`, `compiler.py`, `solver.py`, `prover.py` |
| `1.32.0` | `F4` | Resource-Aware Programming & Economic Correctness (`Within an allowance of`) | A | `compiler.py`, `runtime.py`, `models.py`, `prover.py` |
| `1.33.0` | `W1` | Declarative Web Routing (`At "/": ...`, Typed Params, Guards, Dead-Link Checks) | A | `libraries/_web_syntax.py`, `page.py`, `compiler.py`, `prover.py` |
| `1.34.0` | `I11` | Deterministic-First Semantic Fallbacks & Method-of-Origin Provenance | A | `compiler.py`, `runtime.py`, `prover.py` |
| `1.35.0` | `M2` | Mathematical Domain & Interval Refinement Types (`ℕ ℕ₀ ℤ ℚ ℝ ℝ≥0 [a, b]`) | A | `lexer.py`, `_math_syntax.py`, `compiler.py`, `prover.py` |
| `1.36.0` | `C3` | System 1 `Compare` (Swap-Debiased) & Exact-Permutation `Rank` | A | `_ai_syntax.py`, `compiler.py`, `models.py`, `prover.py` |
| `1.37.0` | `E12` | Semantic Version Control (`--diff` & `Compared with "<file>":`) | A | `describe.py`, `compiler.py`, `prover.py`, `__main__.py` |
| `1.38.0` | `F12` | Exact Rational Interval Arithmetic (`from $8,000 to $12,000` + Dependency Elimination) | A | `compiler.py`, `runtime.py`, `solver.py`, `prover.py` |
| `1.39.0` | `I9` | AI-Guided Exact Search Acceleration (Soundness-Preserving Branch Ordering) | A | `compiler.py`, `solver.py`, `models.py` |
| `1.40.0` | `G3` | Core Executable Constitutions (Frozen OCap Root + Non-Weakening `C' ∧ ¬C`) | A | `_policy_syntax.py`, `compiler.py`, `pgre.py`, `prover.py` |
| `1.41.0` | `PGRE-1` | PGRE Phase 1: Level-1 Pure-Linear Proof-Gated Hot Swapping | A | `pgre.py`, `compiler.py`, `runtime.py`, `prover.py`, `models.py` |
| `1.42.0` | `C8` | Semantic Types (`must` Hard Invariants vs. `should` Soft Quality Goals) | A | `_ai_syntax.py`, `compiler.py`, `models.py`, `prover.py` |
| `1.43.0` | `E8` | Obligation-Oriented Programming (`Record that ... owes`, `Discharge`, `overdue`) | A | `_policy_syntax.py`, `compiler.py`, `runtime.py`, `prover.py` |
| `1.44.0` | `I7` | Semantic Joins & Entity Matching (Blocking + Batched Jev + 1-to-1 Matching) | A | `_ai_syntax.py`, `compiler.py`, `models.py`, `solver.py`, `prover.py` |
| `1.45.0` | `W2` | Concise Unnamed Markup (`Inside Navigation: A link to "/" saying "Home".`) | A | `libraries/_web_syntax.py`, `compiler.py` |
| `1.46.0` | `F3` | Durable Human-Interaction Protocols (Checkpointed `Strands` + Multi-Day Timeouts) | A | `compiler.py`, `runtime.py`, `models.py` |
| `1.47.0` | `W8` | Unified Domain-to-Form Validation (`expecting a <type>` + `valid` + `<field>'s value`) | A | `libraries/page.py`, `_web_syntax.py`, `compiler.py`, `prover.py` |
| `1.48.0` | `E11` | Self-Questioning Programs (`--questions` Static Linter & Read-Only `--critic`) | A | `describe.py`, `linter.py`, `__main__.py` |
| `1.49.0` | `M5` | Quantified Mathematical System 3 Proofs (`∀ x ∈ 1..5, ...`, Skolemized + Ratio Bounds + Lean 4) | A | `_math_syntax.py`, `compiler.py`, `prover.py`, `lean_backend.py` |
| `1.50.0` | `M9` | Analytical Probability Distributions vs. System 1 Confidence (`Normal`, `P(...)`) | A | `_math_syntax.py`, `compiler.py`, `runtime.py`, `solver.py`, `prover.py` |
| `1.51.0` | `G11` | Transplanting Intelligence (PII-Free Portable `C11` Packages + `--eval --replace-model`) | A | `eval_challenge.py`, `compiler.py`, `__main__.py` |
| `1.52.0` | `G12` | Executable Development Memory (`--why` & `--what-if-removed`) | A | `describe.py`, `compiler.py`, `__main__.py` |
| `1.53.0` | `I13` | Minimal Composable Cognitive Combinators (`Propose ... up to K times`, `A confirmed cache`) | A | `_ai_syntax.py`, `compiler.py`, `runtime.py`, `models.py`, `prover.py` |

---

## 4. Part I — Tier S Feature Specifications (`1.1.0` – `1.19.0`)

---

### `1.1.0` — `P11`: SPARK Information-Flow & Non-Interference
**Modules:** `englishscript/compiler.py`, `englishscript/prover.py`, `englishscript/lexer.py`
**Depends on:** `1.0.0` §11 (`private`/`confidential`).

#### Canonical Syntax (Zero New `KEYWORDS`)
1. **Verb/Worked-Out Value Head Dependency Contracts** (any order in verb-head declarations alongside capabilities/frame):
   ```text
   The answer depends only on <input1> [, <input2>]... [and <inputN>].
   <target> depends only on <input1> [, <input2>]... [and <inputN>].
   ```
   Where each `<input>` is a role (`the patient`), a role property (`the patient's age`), or a global variable/thing property, and `<target>` is a role property or global variable written by the verb.
2. **Explicit Audited Declassification** (block body):
   ```text
   Release <name> as public because "<non-empty reason>".
   ```
   Recognized at sentence start when `Release <var-name> as public because <text literal>.` appears (refused if a user verb named `release` clashes).

#### Concrete Runnable Example
```englishscript
EnglishScript 1.1.
A patient has a label (text), an age (number), a heart rate (number) and a confidential diagnosis (text).

To work out the triage priority (number) for a patient:
  The answer depends only on the patient's age and the patient's heart rate.
  If the patient's heart rate is more than 120:
    The answer is 1.
  The answer is 2.

To work out the public acuity band (text) for a patient:
  Let band be "urgent" if the patient's diagnosis is "Cardiac Arrest", otherwise "routine".
  Release band as public because "Safe-harbor tier only; diagnosis wording is never disclosed".
  The answer is band.

There is a patient called Pat whose label is "Pat", whose age is 42, whose heart rate is 130 and whose diagnosis is "Cardiac Arrest".
Say "{the triage priority for Pat}: {the public acuity band for Pat}".
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Implicit control-flow leak to disclosure sink** (`Privacy`, `teach="privacy"`):
  `If the patient's diagnosis is "Oncology": Set tone to "gentle".` followed by `Ask the model "... {tone} ..."` →
  `"tone" depends on the patient's confidential "diagnosis" checked on line 5, so it cannot be sent to a model.`
- **Conditional sink or non-private mutation under protected branch** (`Privacy`):
  `If the patient's diagnosis is "Oncology": Ask the model "Greet." ...` or `Set public count to 1.` →
  `This action runs only when the confidential "diagnosis" check on line 5 holds, which would reveal private information.`
- **Early-exit / loop-exit / `Try:` failure covert channel** (`Privacy`):
  `If the patient's diagnosis is "Oncology": Stop.` (or `Stop repeating.`, `Skip this round.`, `Fail because ...` caught by `If that fails:`) followed by `Ask the model ...` →
  `Line 7 runs only when the confidential "diagnosis" check on line 5 did not leave the block, which would reveal whether that check held.`
- **Releasing a value whose type still carries private fields** (`Privacy`):
  `Release patient as public because "...".` →
  `"patient" holds a type containing private or confidential fields and cannot be released as public. Copy only non-private fields first.`
- **Dependency violation** (`Privacy`):
  `The answer depends only on the patient's age.` when body reads `patient's diagnosis` →
  `The answer also depends on the patient's "diagnosis" on line 6, which is not listed in "depends only on".`
- **Empty reason on `Release`** (`Privacy`):
  `Release band as public because "".` →
  `Give a non-empty plain-English reason after "because".`

#### Runtime & System 3 Behavior
- **Static `pc` Stack (`pc_protected: bool`, `pc_sources: frozenset[Origin]`):** Pushed on `If`, `Otherwise if`, `While`, `Repeat <count> times:` (when `<count>` is protected), `For each <x> in <coll>:` (when `<coll>` or its `where` filter is protected), `Depending on`, `Choose the answer by`, `Find`'s `If none exists:` (when `where:` reads protected data), and inline `if ... otherwise`; propagated to every `Let`, `Set`, `Add`, `Subtract`, `Multiply`, `Divide`, `Now`, `Remove`, `The answer is`, `Fail because`, and disclosure sink (`Judge`, `Ask the model`, `Ask the web`, `Send`, file writes, `the json of`).
  - **Closed Covert Channels:**
    1. While `pc_protected == True`, the compiler statically refuses mutating ANY non-private entity property, non-private global variable, creating/removing a `Thing`, firing a non-private `Whenever` reaction, or calling any verb that performs non-private writes or external sinks.
    2. Early exits (`Stop.`, `The answer is`, `Fail because`, `Stop repeating.`, `Skip this round.`, `Skip this <thing>.`) inside a protected branch raise `pc_protected` for subsequent sibling sentences in the same block/loop.
    3. `If that fails:` inherits `pc_protected` whenever any failure point inside its `Try:` body occurred under `pc_protected` or evaluated a `protected` operand.
- **`Release`:** Clears `protected` on a local variable `<name>` ONLY when `not type_contains_protected(binding.type)` (never directly on a `private`/`confidential` property or an entity/record carrying private fields), and appends `(file, line, name, reason)` to `compiler.declassifications`, printed by `--prove` as a Declassification Ledger.
- **System 3 (Soundness-Strict Optional Precision):** Structural flow check runs always (zero runtime overhead). If structural flow rejects a redundant algebraic cancellation (`age + zip - zip`), System 3 attempts 2-run relational self-composition in `SimplexSolver` **ONLY** when the verb is pure, loop-free, and contains zero `SUnknown`/`SOpaque` nodes, checking ALL symbolic path pairs `(p1, p2)` (including failure paths) for `answer_1 == answer_2` and identical termination; any unmodeled construct or `unknown` fails closed. Wall-clock timing channels remain explicitly documented as outside static flow guarantees.

---

### `1.2.0` — `P6`: P-Style First-Class Entity Lifecycles
**Modules:** `englishscript/compiler.py`, `englishscript/prover.py`, `englishscript/runtime.py`
**Depends on:** `1.0.0` `ChoiceSet` / tagged unions + `provably`.

#### Canonical Syntax (Zero New `KEYWORDS`)
1. **Top-level lifecycle declarations on a `ChoiceSet` (plain or payload-bearing tagged union)** or on a kind's own states:
   ```text
   A | An <choice-set> begins as <variant>.
   A | An <choice-set> may move from <src1> [, <src2>]... [or <srcN>] to <target-variant>.
   ```
   **Shorthand directly on a kind** (synthesizes a private lifecycle `ChoiceSet` stored on the kind's state):
   ```text
   A | An <kind> begins as <state>.
   A | An <kind> may move from <src1> [, <src2>]... [or <srcN>] to <target-state>.
   ```
   With kind-shorthand, `the task is completed` tests state, `Now the task is completed.` transitions state, and `all completed tasks` filters by state. (`Now the task is not completed.` is explicitly refused because a lifecycle thing is always in exactly one state.)
2. **Lifecycle reaction hook:**
   ```text
   Whenever a | an <kind>'s <prop> becomes <variant>:
   Whenever <Thing>'s <prop> becomes <variant>:
   ```

#### Concrete Runnable Example
```englishscript
EnglishScript 1.2.
A shift status is one of:
  open.
  assigned with a clinician (text).
  completed with a signer (text).
  cancelled with a reason (text).

A shift status begins as open.
A shift status may move from open to assigned.
A shift status may move from assigned to completed.
A shift status may move from open or assigned to cancelled.

A shift has a ward (text) and a status (shift status).

To complete a shift with a signer (text):
  This verb works only when the shift's status is assigned.
  Set the shift's status to completed whose signer is the signer.

There is a shift called Morning whose ward is "ICU".
Set Morning's status to assigned whose clinician is "Dr. Patel".
Complete Morning with "Dr. Lin".
Depending on Morning's status:
  For completed:
    Say Morning's status's signer.
  Otherwise:
    Say "Not completed."
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Unchecked transition** (`Promises`, `teach="promises"`):
  `Set the shift's status to completed whose signer is "Dr. Lin".` when `status` may be `open` →
  `A shift status may move to completed only from assigned, and here the shift's status may be open.`
  Hint: `Check "If the shift's status is assigned:" first, or add it to "This verb works only when".`
- **Dynamic RHS transition not proved safe for every reachable pair** (`Promises`):
  `Set the shift's status to next status.` when `next status` could be `open` while `status` is `assigned` →
  `A shift status may not move from assigned to open.`
- **Self-transition without explicit rule** (`Promises`):
  Moving `assigned -> assigned` is disallowed unless `A shift status may move from assigned to assigned.` is declared.
- **Negated lifecycle adjective** (`Meaning`):
  `Now the task is not completed.` → `A task is always in one lifecycle state; move it to another state with "Now the task is <state>." instead.`
- **Wrong starting state at creation** (`Promises`):
  `There is a shift called S whose ward is "ER" and whose status is completed whose signer is "A".` →
  `A shift status begins as open, so a new shift cannot start as completed.`
- **Unreachable variant** (`Style` / `Promises`):
  `In shift status, "archived" can never be reached from its starting state "open".`
- **Multiple `begins as`** (`Vocabulary`):
  `A shift status already begins as open.`

#### Runtime & System 3 Behavior
- **`ChoiceSet.lifecycle` & Longest-Match `read_type_name`:** Stores `initial: str`, `edges: dict[str, frozenset[str]]` (target -> allowed sources), `terminal: frozenset[str]`. Default value of any entity property of this type is `initial` (when `initial` has no required payload fields). `compiler.py:read_type_name` picks the **longest match** across `{match_generic, match_contract, match_noun, match_choice_set, match_refinement, also}` so multi-word lifecycle types like `shift status` cleanly resolve even when `shift` is also a kind!
- **Mandatory Two-Layer Verification (Fail-Closed):**
  1. Fast flow-narrowing in `compiler.py` (invalidated across same-kind aliasing mutations and `Whenever` reactions watching that kind/property).
  2. Mandatory System 3 `PathState` check on every `Set` / `Now` transition (static OR dynamic RHS): verifies `old(target) ∈ edges[v]` for EVERY feasible pair `(old, v)` in `PathState`; counterexample or `"I can't tell"` refuses compilation. Whenever a transition can trigger a `Whenever` watching that kind/property, `PathState` invalidates the lifecycle property after the transition unless the reaction is statically verified not to mutate it.
- **Automatic Partition & Terminal Facts in System 3:** Terminal variants (zero outgoing edges) emit 2-state invariance facts; for kind-shorthand lifecycles, `|state_1 things| + ... + |state_k things| = |things|` is automatically known to `SimplexSolver`.
- **Runtime Defense-in-Depth:** Every transition verifies `old_tag in edges[new_tag]`; violation rolls back `Try:` / `Together as one change:` and raises recoverable `a broken rule`. JSON hydration via `from json as` checks variant shape without forcing `initial`.

---

### `1.3.0` — `P2`: Koka / Unison Tail-Resumptive Scoped Effect Handlers
**Modules:** `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/prover.py`
**Depends on:** `1.0.0` §9 (Capabilities) & §17 (Behavioral Contracts).

#### Canonical Syntax (Zero New `KEYWORDS`)
1. **Verb/Worked-Out Value Ability Requirement** (verb-head declarations may appear in any natural order — `parse_contracts()` relaxes rigid stage ordering):
   ```text
   This verb needs a | an <contract>.
   This value needs a | an <contract>.
   ```
   Inside the body, the contract's verbs/worked-out values may be called directly (when unambiguous) or via `In the <contract>, <verb ...>`.
   `This value needs a <contract>.` statically requires every member of `<contract>` called by the worked-out value to promise `This verb changes nothing.` and `This verb produces no external effects.`.
2. **Scoped Handler Installation** (block body):
   ```text
   Using <provider> as the <contract>:
     <sentences>

   Using the replay "<path>" as the judge:
   Using the replay "<path>" as the model:
   Using the fixed date "<YYYY-MM-DD>" as the clock:
   Using <provider> as the judge:
   Using <provider> as the model:
   Using <provider> as the web:
   ```
   Parsed strictly before `BORROWED["using"]` when `Using <expr> as the <ability>:` ends with `:`.
   - Built-in handler contracts for custom providers:
     - `judge` provider: `judge a question (text) about a subject (text), giving (percent)` (and optional choice overload).
     - `model` provider: `answer a question (text) about a subject (text), giving (text)`.
     - `web` provider: `fetch a url (text), giving (text)`.
   - `P11` privacy STILL blocks sending `private`/`confidential` data to `Judge`/`Ask the model`/`Ask the web` even when a local/mock handler is installed via `Using`.

#### Concrete Runnable Example
```englishscript
EnglishScript 1.3.
A pager must know how to:
  alert a doctor (text) with a note (text), giving (yes or no).

A pager must promise that:
  For alert:
    This verb changes nothing.
    This verb never fails.

To escalate a patient (text) to a doctor (text):
  This verb needs a pager.
  Alert the doctor with "Urgent consult for {the patient}" and let ok be the result.
  If ok is no:
    Fail because "Pager did not respond.".

Mock Pager is a pager:
  To alert a doctor (text) with a note (text), giving (yes or no):
    This verb changes nothing.
    This verb never fails.
    The answer is yes.

Using Mock Pager as the pager:
  Using the fixed date "2026-06-15" as the clock:
    Escalate "Room 4B" to "Dr. Patel".
    Say "Escalated on {today}."
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Unhandled ability at top level or in verb lacking `needs`** (`Meaning`):
  `Escalate needs a pager, and no pager is installed here. Wrap this in "Using <provider> as the pager:".`
- **First-class verb value requiring an unhandled ability (`Perform`)** (`Meaning`):
  `make_verb_type` records `needed_abilities: frozenset[str]`; `Perform` refuses invoking a verb value whose `needed_abilities` are not handled in the calling scope.
- **Worked-out value needing an effectful/mutating contract** (`Promises`):
  `A worked-out value cannot call a contract verb that changes state or produces external effects.`
- **Ambient verb-name collision** (`Meaning`):
  `"Alert" could mean the top-level verb on line 2 or the pager's "alert". Write "In the pager, alert ..." to choose the pager.`
- **Provider does not fulfill contract** (`Promises`):
  Uses 1.0 §17 conformance errors.
- **Tail-resumptive only (no multi-shot continuations):** Handlers return once or fail with a recoverable problem.

#### Runtime & System 3 Behavior
- **Effect-Row Inference:** Extends `actual_effects(V)` from 5 built-in categories (`judge`, `model`, `web`, `files`, `user`) to `{builtin:..., ability:<contract>}`. `Using <P> as the <A>:` discharges `ability:<A>` and adds `actual_effects(P)`. `This verb produces no external effects.` requires the unhandled effect set to be empty.
- **Per-Strand & Reaction Handler Capture + Isolated `World.answers` (`runtime.py:Strands`):** `World.handler_stacks: dict[str, list]` is snapshotted and swapped per `Strand` in `Strands.go_on()`, captured at spawn time by `Meanwhile:`, and captured on `Reaction`/`keeper` objects registered inside `Using:` so handlers never escape or bleed across concurrent strands. `ModelRequest.key` and `judge_key()` include the active handler identity from `World.handler_stacks["judge" | "model"]` so replies from a `Using` mock/replay handler NEVER poison `World.answers` outside that `Using` block! `At the same time:` conflict checking flags two strands sharing an ability whose contract does not promise `This verb changes nothing.`.
- **System 3:** Modular verification assumes `A <contract> must promise that:` inside `This verb needs a <contract>.`; conformance already proved every installed `<provider>` satisfies those promises.

---

### `1.4.0` — `E9`: Authority-Oriented Programming & Budgeted AI Delegation
**Modules:** `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/prover.py`, `englishscript/lexer.py`
**Depends on:** `1.2.0` (`P6`), `1.3.0` (`P2`).
*(Also introduces built-in dates `tomorrow` and `yesterday` alongside `today`!)*

#### Canonical Syntax (Zero New `KEYWORDS`)
1. **Top-Level Authority Rules** (closed default-deny policy per guarded verb):
   ```text
   A | An <actor-kind> may <verb-signature-match> [when <condition>].
   <Named Actor> may <verb-signature-match> [when <condition>].
   Only a | an <actor-kind> [or a | an <actor-kind2>] may <verb-signature-match> [when <condition>].
   Nobody may <verb-signature-match> [when <condition>].
   No model may <verb-signature-match> [when <condition>].
   ```
   (When `<actor-kind>` coincides with a role name of the verb, the subject `the <actor-kind>` refers to the acting principal and the verb's own role is referenced by its role name; collisions are refused clearly.)
2. **Verb-Head Requirements & Explicit Spend Clause:**
   ```text
   This verb needs an actor.
   This verb spends <money-expr>.
   ```
   `This verb spends <money-expr>.` is required whenever budget-capped authorizations (`up to <money-limit>`) apply to the verb; runtime verifies `spend >= $0` and exact currency match against the authorization budget!
3. **Monotonically Attenuating Scoped Actor Context:**
   ```text
   Acting as <actor>:
     <sentences>
   ```
4. **Verb-First Budgeted, Expiring Delegation Grants** (non-transitive by default):
   ```text
   Authorize <grantee> on behalf of <grantor> to <verb-name> [up to <money-limit>] [until <date-or-time>].
   Revoke <grantee>'s authorization from <grantor> to <verb-name>.
   ```

#### Concrete Runnable Example
```englishscript
EnglishScript 1.4.
An actor has a title (text).
A customer is a kind of actor.
An assistant is a kind of actor.
An order has a buyer (customer), a total (USD) and a status (text).

To purchase an order:
  This verb needs an actor.
  This verb spends the order's total.
  Set the order's status to "paid".

A customer may purchase an order when the order's buyer is the customer.
Nobody may purchase an order when the order's status is "paid".

There is a customer called Alice whose title is "Alice".
There is an assistant called Helper whose title is "Shopper".
There is an order called Groceries whose buyer is Alice, whose total is $45 and whose status is "open".

Authorize Helper on behalf of Alice to purchase up to $100 until tomorrow.

Acting as Helper:
  Purchase Groceries.
Say Groceries's status.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Calling a guarded verb without an actor in scope** (`Authority`):
  `Purchase is governed by authority rules, and no actor is in effect here. Wrap this in "Acting as <actor>:" or add "This verb needs an actor." to the verb.`
- **Strict Monotonic Attenuation on Nested `Acting as`** (`Authority` / `an unauthorized action`):
  Nested `Acting as Inner:` inside `Acting as Outer:` NEVER escalates beyond `Outer`! Every guarded verb check inside a nested stack MUST pass the **intersection** of ALL active frames on the per-strand actor stack (both `Outer` and `Inner` must be authorized to perform that exact call with that spend, and any `Outer` delegation cap still applies). Attempting an unauthorized escalation fails cleanly (`Helper cannot escalate authority to Alice.`).
- **Authenticated `Authorize` / `Revoke` Enforcement** (`Authority` / `an unauthorized action`):
  Whenever an actor frame is active on the stack, `Authorize <grantee> on behalf of <grantor> ...` requires `active_actor is grantor`, NO enclosing non-`grantor` frame on the actor stack, and `not model_tainted` (ALWAYS refused under `model_tainted`!); `Revoke <grantee>'s authorization from <grantor> ...` requires `active_actor in (grantor, grantee)` and `not model_tainted`. Only un-scoped top-level host setup (empty actor stack, `not model_tainted`) may issue initial grants.
- **Sticky model restriction (`No model may`)**:
  Once inside a model/tool frame (`I4`), `model_tainted = True` is sticky on the per-strand authority stack and can NEVER be cleared by nested `Acting as <human>:`.
- **Budgeted authorization on a verb without `This verb spends ...`** (`Authority`):
  `"purchase" has no "This verb spends ..." rule, so an authorization cannot place a money limit on it.`
- **Currency mismatch or negative spend** (`Kinds of value` / `an unauthorized action`):
  `The spend amount (-$10) cannot be negative.` / `Authorization limit is in USD, but "purchase" spends EUR.`
- **Runtime denial (`Nobody may`, unauthorized role, expired or exhausted delegation)** (`While running`, recoverable `an unauthorized action`):
  `Helper is not allowed to purchase Groceries: nobody may purchase an order when the order's status is "paid".`
  `Helper's authorization from Alice to purchase has only $20 remaining, which is less than $45.`
- **Re-delegation blocked** (`Authority` / `an unauthorized action`):
  `Helper cannot pass on Alice's authorization to another actor.`
- **With `1.9.0` (`E5`) enabled:** `Acting as <actor>:` rejects an `opinion`-level (model-guessed) actor unless confirmed/verified.

#### Runtime & System 3 Behavior
- **Closed Evaluation Order (Stack Intersection — Monotonic Attenuation):** For EVERY active actor frame on the per-strand stack: (1) `Nobody may` / `No model may` (Tier-1 absolute denial — cannot be overridden even by delegation or nested `Acting as`), (2) direct `may` rules matching that frame's actor, (3) active unexpired `authorization` grants whose grantor satisfies (2) and whose `remaining budget >= spend` (decremented atomically via `Together as one change:`, rolled back on failed `Try:`), (4) default deny (`an unauthorized action`). Every frame on the stack must succeed for the action to proceed.
- **Clock Isolation:** Outside `--test`, authorization expiry checks the real wall clock (a `P2` mock clock `Using the fixed date ... as the clock:` CANNOT forge unexpired grants in production runs!). Under `--test`, simulated/fixed clocks apply deterministically.
- **System 3:** Proves statically that `Nobody may <verb> when P.` is never violated on any path where `<verb>` completes; proves `authorization's remaining budget >= $0` (`provably never less than $0`) so total delegated spending can never exceed the authorized cap.

---

### `1.5.0` — `W5`: Three-Tier Web Compilation Targets (Static HTML/CSS + Web-Native JS/CSS)
**Modules:** `englishscript/web_targets.py`, `englishscript/app_builder.py`, `englishscript/__main__.py`
**Depends on:** `1.0.0` `libraries/page.py`, `_web_style.py`, `app_builder.py`.

#### Canonical Syntax & CLI Interface (Zero New Language Syntax)
```text
python -m englishscript app.english --build-static dist/
python -m englishscript app.english --build-web dist/ [--ai-proxy /api/ai]
python -m englishscript app.english --build-app app.html       # existing Target 3 (Pyodide)
```
Python API: `build_static_site(...)`, `build_web_app(...)`, `write_build_artifact(...)`.

#### Concrete Runnable Example
```englishscript
EnglishScript 1.5.
Use the page library.
Title the page "Unit Price".

Let count be 1.
There is a heading called Title whose wording is "Count: 1".
There is a button called Increment whose label is "Add one".
Keep Title's wording as "Count: {count}".
Whenever Increment becomes pressed:
  Add 1 to count.
```
- `--build-static dist/` on a static document (no `Whenever`, `Ask`, `Judge`, `Ask the model`, `Ask the web`, `sandbox`) emits `dist/index.html` + `dist/style.css` (**0 KB JS**, except an optional `<1 KB` light/dark toggle if a `Palette` defines `In dark mode:`).
- `--build-web dist/` on the counter above emits `dist/index.html`, `dist/style.css`, and `dist/app.js` (zero Pyodide, `<15 KB` gzip, `<100 ms` startup).

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **`--build-static` given an interactive program:**
  `This program uses "Whenever" (line 9), which needs a browser script. Use --build-web or --build-app instead of --build-static.`
- **`--build-web` given an unsupported feature (`system`, `sandbox`, `Find`, `PGRE-1`):**
  Fails closed cleanly: `The "sandbox" library compiles EnglishScript live in the browser and needs --build-app (or --build-hybrid).`
- **`--build-web` with AI calls and no `--ai-proxy`:**
  Refuses unless `--ai-proxy <url>` (or a `Using` proxy handler) is supplied:
  `Browser apps never hold model keys. Pass --ai-proxy /api/ai or install a proxy handler.`

#### Runtime & System 3 Behavior
- **Target 1 (`--build-static`):** Runs `program.run()` headlessly (`_HEADLESS_DEPTH`), renders semantic HTML5 + resolved `_web_style.py` CSS (light + dark variables), and writes one `.html` file per discovered static route (discovering routes from `Depending on the router's path:` in `1.5.0` and `At "<path>":` once `W1` lands in `1.33.0`).
- **Target 2 (`--build-web`):** Compiles a clean structured IR emitted by `compiler.py` (`program.ir`, covering `Let`/`Set`/exact math/`If`/`Depending on`/`For each`/`Repeat`/`While`/`Try:`/`Together as one change:`/`Kind`/`Record`/`ChoiceSet`/`Keep`/`Whenever`/`page`/`Strands`/`Wait`/`Ask the web`/proxy AI, failing closed on anything outside the allow-list) to clean ES-module JavaScript with 5 semantic-fidelity guarantees matching Python `runtime.py`:
  1. **Exact `BigInt` Rational (`Rat`):** Reduced `[num, den]` `BigInt` arithmetic + half-away-from-zero formatting matching `runtime.py:fmt()` (`0.1 + 0.2 === 0.3` exact!).
  2. **Fine-Grained `Keep` Signals:** Property-level dirty flags settled at turn end (`KEEP_ROUNDS = 10`), plus keyed `Keep a <widget> for each` DOM reconciler keyed by `Thing.serial`.
  3. **Undo-Log `Try:` / `Together as one change:`:** Records `(thing, prop, oldVal)` writes and rolls back in $O(\text{writes})$ on recoverable failure.
  4. **Cooperative `Strands`:** `Wait` → cancellable `setTimeout`, `Ask the web` → `fetch` with `AbortController`, `At the same time:` → `Promise.all`.
  5. **Proxy-Backed AI:** `Judge` / `Ask the model` POST structured requests to `--ai-proxy` and validate replies identically to `read_model_reply`.
- **System 3:** Runs all mandatory `provably` / `P6` / `P11` / `E9` checks before writing output files; refuses to emit artifacts on proof error.

---

### `1.6.0` — `E15`: Explicit Assumptions & Guarantee Certificates
**Modules:** `englishscript/compiler.py`, `englishscript/prover.py`, `englishscript/describe.py`, `englishscript/__main__.py`
**Depends on:** `1.1.0` (`P11` Declassification Ledger).

#### Canonical Syntax (Zero New `KEYWORDS`; Zero Inline Colons!)
1. **Top-level Assumption Declarations** (mirrors `A palette called ...`; must refer only to names already declared above — no forward references!):
   ```text
   An assumption called <name> is "<prose description>".
   An assumption called <name> is that <condition>.
   ```
   `<name>` is a multi-word plain name (up to `MATCH_WORDS`).
2. **Scoped Conditional Promise Block:**
   ```text
   Provided <name1> [, <name2>]... [and <nameN>]:
     <promise sentences: In every case, ... / provably ...>
   ```
   Also accepts `Provided these assumptions hold:` (referencing all declared assumptions in the current file).
3. **CLI Flags:**
   ```text
   python -m englishscript app.english --prove --certificate [--format markdown|json]
   python -m englishscript app.english --prove --strict-guarantees [--allow-assumptions <file>]
   ```

#### Concrete Runnable Example
```englishscript
EnglishScript 1.6.
Let exchange rate (number) be 1.1.
An assumption called exchange feed stays positive is "The rate service returns rates greater than 0.".
An assumption called rate ceiling is that exchange rate is at least 0.5 and exchange rate is at most 5.

Provided rate ceiling:
  In every case, exchange rate is more than 0.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Unknown assumption name in `Provided`** (`Vocabulary`):
  `I don't know an assumption called "fast network". Declare it first with 'An assumption called fast network is "...".'`
- **Contradictory formal assumptions** (`Promises`):
  `These assumptions contradict one another and can never all hold at once: "low" (line 2) and "high" (line 3).`
- **`--strict-guarantees` failure:**
  Exits non-zero if any formal assumption or `Release ... as public` is present (unless allow-listed via `--allow-assumptions <file>`).
- **Runtime violation of a testable formal assumption (including after a mutation to any referenced variable/property):**
  Raises recoverable `a broken assumption`.

#### Runtime & System 3 Behavior
- **Mutation Soundness:** Every formal `An assumption called <name> is that <cond>.` is checked immediately at declaration AND re-checked automatically whenever any variable or property it mentions is mutated (raising `a broken assumption` on violation; `prover.py` re-verifies or invalidates the assumption across mutations unless the variable is `always`).
- Every `ProofResult` records `assumptions: frozenset[str]` and `declassifications: frozenset[str]`, propagated transitively across called verbs and contracts.
- `--prove --certificate` partitions every claim into exactly three auditable tiers (plus canonical `ast_sha256`):
  1. **Unconditional Guarantees** (0 assumptions, 0 declassifications, exact System 0/3 proof).
  2. **Conditional Guarantees** (lists exact assumptions, `Release` lines, `Adapt` calls, and `M9` distribution assumptions depended on).
  3. **Empirical Properties** (every `Judge`, `Ask the model`, `Ask the web`, QuickCheck `S13`, `--eval` `C11`, `C8` `should`, `real` tolerance, and dynamic `W3` contrast — NEVER placed in Tier 1).

---

### `1.7.0` — `I4`: Typed System 0 Tool-Calling for Models
**Modules:** `englishscript/compiler.py`, `englishscript/models.py`, `englishscript/runtime.py`, `englishscript/prover.py`
**Depends on:** `1.1.0` (`P11`), `1.3.0` (`P2`), `1.4.0` (`E9`).

#### Canonical Syntax (Zero New `KEYWORDS`; Capitalized Uniform Block!)
Optional trailing block on `Ask the model`:
```text
Ask the model <question> [about <state>]
  and let [the] <name> (<type>) be the reply
  [where <condition>],
  allowing up to <K> calls to:
    Work out the <workout-name> [<role-specs>].
    <Verb-name> [<role-specs>].
```
- `up to <K> calls` is required in the header (compile-time whole-number literal `1 <= K <= 32`).
- Tools are **read-only and effect-free by default** (`changes nothing`, `produces no external effects`, no `returns_protected`). Mutating tools are permitted ONLY when `, allowing changes under <actor>` is written on the header AND permitted by `E9` authority (with sticky `model_tainted = True` so `No model may` ALWAYS blocks!).

#### Concrete Runnable Example
```englishscript
EnglishScript 1.7.
To work out the shipping fee (USD) for a weight (number):
  This value works only when the weight is at least 0.
  The answer is $5 + $2 * the weight.

Ask the model "Estimate total order cost for a 3-unit parcel."
  and let quote (USD) be the reply
  where quote is at least $5,
  allowing up to 4 calls to:
    Work out the shipping fee for a weight.
Say quote.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Mutating or effectful tool in read-only block** (`Promises` / `Authority`):
  `"Delete order" changes world state, so a model cannot call it unless changes are explicitly permitted under an actor.`
- **Tool with `web`, `files`, or `model` effects** (`Promises`):
  `"Fetch rate" contacts the web, so it cannot be offered as a tool to a model.`
- **Tool returning confidential data** (`Privacy`):
  `"Look up password" returns private data, so it cannot be offered as a tool to a model.`
- **Call limit outside `1..32`** (`Kinds of value`):
  `"allowing up to <K> calls" requires a whole number between 1 and 32.`
- **Unlisted tool attempted at runtime:**
  Model replies with a tool call not in the allow-list → rejected by System 0 with a structured tool error; never executed.
- **Tool call cap exceeded at runtime:**
  After `K` calls without a final typed reply, System 0 sends one final "no more tool calls; give your final reply" turn; if still missing, raises recoverable `a model budget`.
- **Bad tool arguments from model:**
  Validated by `read_model_reply` + constrained types + `works only when` preconditions; bad arguments return a plain-English tool error back to the model (counts against `K`, never crashes host).

#### Runtime & System 3 Behavior
- **100% JSON-Serializable 4-Arg Listener Contract + System 0 Tool Loop (`models.py`):** Preserves `model(question, state, shape, complaint)` by attaching strictly JSON-serializable metadata (`shape["tools"]`, `shape["max_tool_calls"] = K`, `shape["tool_history"]` — NEVER placing Python callables inside `shape` so `Transcript` `json.dumps` and `replay:` matching always work cleanly!). **System 0 owns the tool-dispatch loop:** each round invokes the 4-arg listener; if it returns a structured tool-call dict `{"tool_call": {"name": ..., "args": {...}}}`, System 0 checks the allow-list, validates args, enforces `calls <= K`, executes the tool locally under `model_tainted = True`, appends to `tool_history`/`tool_trace`, and re-invokes the listener until a final typed reply is returned (or `K` is reached).
- **Deterministic `Transcript` Replay:** Records `"tool_trace": [{"tool", "args", "result", "error"}]` inside the `"ask"` entry. Under `--model replay:`, System 0 re-executes each deterministic tool on the recorded arguments and checks result parity!
- **System 3:** For read-only tools, `SAsk` retains exact zero-mutation frame invariance while assuming `where` on the reply; when mutating tools are allowed, every mutating tool must declare `This verb changes only ...` (if `changes_only is None`, `prover.py` conservatively havocs all mutable state; otherwise havocs the union of allowed tools' `changes_only` footprints!).

---

### `1.8.0` — `S13`: QuickCheck-Style Property-Based Testing (`SplitMix64` + Shrinking)
**Modules:** `englishscript/compiler.py`, `englishscript/eval_challenge.py`, `englishscript/runtime.py`
**Depends on:** `1.0.0` `SplitMix64`, Constrained Value Types, `For example`.

#### Canonical Syntax (Zero New `KEYWORDS`)
Recognized at sentence start when `For <count> generated cases with ...:` appears (consistent `<var> (<type>)` order, distinct from `For each` and `For example`):
```text
For <count> generated cases with a | an <var1> (<type1>) [, a | an <var2> (<type2>)]... [and a | an <varN> (<typeN>)]:
  <sentences including For example, <condition>.>
```
Where `<count>` is a compile-time positive whole number (`1 <= count <= 100_000`), and each `<type>` is any built-in type, choice set, constrained value type, value record, or entity kind.

#### Concrete Runnable Example
```englishscript
EnglishScript 1.8.
A quantity is a whole number between 1 and 50.
An account has a balance (USD).
An account starts with a balance of $100.

To work out the total (USD) for a price (USD) with a count (quantity):
  The answer is the price * the count.

For 200 generated cases with a qty (quantity) and an acct (account):
  Let before be acct's balance.
  Let cost be the total for $2 with qty.
  For example, cost is at least $2.
  For example, acct's balance is before.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Non-positive or non-whole count** (`Kinds of value`):
  `Write a whole number of at least 1 after "For", such as "For 200 generated cases with ...".`
- **No `For example` inside the generated block** (`Style` / `Meaning`):
  `A "For ... generated cases" block needs at least one "For example" check inside it.`
- **External effects inside generated test** (`Meaning`):
  Refuses `Ask the web`, `Write ... to the file`, `Ask` (from person), and unmocked `Judge`/`Ask the model` inside `For N generated cases` during `--test`.
- **Unsatisfiable generator rules** (rejection retry cap = 100 per case):
  `Could not generate a valid "account" satisfying its rules after 100 attempts.`
- **Shrunk failure report (`--test`):**
  ```text
  line 11: DOES NOT HOLD (after 14 generated cases, seed 0; shrunk to minimal case):
      qty = 1, acct = account(balance=$0)
      cost was $0, expected at least $2.
  ```

#### Runtime & System 3 Behavior
- **Derived Generators:** Automatically derived from every type's exact bounds, patterns (`looks like`), `ChoiceSet` variants, `P6` initial state, `Record` fields, and `Kind` rules (`never`/`always`), biased to probe boundary values (`0`, `1`, `-1`, `lo`, `hi`, `""`, empty list) first, with a deterministic cap of 100 rejection retries per case!
- **Deterministic Shrinking:** Uses `SplitMix64` (default seed `0` in `--test`, configurable via `--seed`). On first failing case, runs deterministic greedy shrinking up to 256 shrink steps inside `World._snapshot()` rollbacks.
- **System 3 / Guarantee Certificate (`E15`):** Always reported under **Empirical Properties** (`passed N generated cases, seed S — not a universal proof`), never as an unconditional theorem.

---

### `1.9.0` — `E5`: Evidence-Aware Programming & Biba Integrity Lattice
**Modules:** `englishscript/compiler.py`, `englishscript/prover.py`, `englishscript/lexer.py`
**Depends on:** `1.1.0` (`P11`), `1.4.0` (`E9`).

#### Canonical Syntax (Zero New `KEYWORDS`)
1. **Verified Evidence Type Modifier:**
   ```text
   (verified evidence of <type>)
   (verified evidence of <type>, if any)
   ```
2. **Establishment Ceremony:**
   ```text
   Establish <target> using <evidence-expr> [, confirmed by <actor>].
   ```
3. **Contract Evidence Promise** (inside `A <contract> must promise that:`):
   ```text
   This verb provides verified evidence.
   ```
4. **Global Integrity Policy Rule:**
   ```text
   No model's opinion alone may establish <kind>'s <property>.
   ```

#### Concrete Runnable Example
```englishscript
EnglishScript 1.9.
A customer has a label (text) and a verified identity (verified evidence of text, if any).

An id checker must know how to:
  check a passport code (text), giving (verified evidence of text).

An id checker must promise that:
  For check:
    This verb provides verified evidence.
    This verb changes nothing.

To onboard a customer with a passport (verified evidence of text):
  Establish the customer's verified identity using the passport.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Passing `opinion` or `unverified` data to `Establish` without confirmation** (`Evidence`, `teach="evidence"`):
  `"authenticity" comes from a judge (an opinion), not verified evidence. A model's or judge's opinion alone cannot establish a customer's verified identity.`
  `"raw note" is unverified input, not verified evidence. Verify it through a contract that provides verified evidence, or add ", confirmed by <actor>".`
- **Unauthenticated `confirmed by <actor>`** (`Evidence` / `Authority`):
  `, confirmed by <actor>` requires `<actor>` to be the active un-tainted `E9` actor (never a model!) OR `<evidence-expr>` to carry `user_confirmed` from `Confirm` (`I11`) / `F3`.
- **Implicit control-flow integrity downgrade** (`Evidence`):
  `If judge_chance is at least 90%: Establish customer's verified identity using passport.` (including `Repeat`, `For each`, `Find`'s `If none exists:`, `Try:` failure channels, and loop/early exits!) →
  `This "Establish" runs inside a branch that depends on a judge's opinion (line 8). Add ", confirmed by <actor>" or verify outside the opinion branch.`
- **Direct `Set` bypassing `Establish`** (`Evidence`):
  `Set customer's verified identity to "ID-123".` →
  `A "verified evidence" property can only be set with "Establish ... using ...", not plain "Set".`

#### Runtime & System 3 Behavior
- **3-Level Biba Integrity Lattice + Cross-Verb Opinion Propagation (Mathematical Dual of `P11` SPARK):**
  `opinion < unverified < verified`.
  - `Judge`, `Recognize`, `Assess`, `Compare`, `Ask the model`, `Interpret` → `opinion`.
  - `Ask` (user text), untrusted `Ask the web`, unannotated mutable entity properties / mutable globals read across verbs, `Extract` → `unverified`.
  - Literals/System 0 constants, `always` verified constants, `Establish ... using:`, `Confirm`/`F3` human replies, and contracts declaring `This verb provides verified evidence.` → `verified`.
  - Combining two operands yields `min(integrity(a), integrity(b))`; branching/looping/exiting/failing on an `opinion` lowers `pc_integrity` to `opinion` (covering `If`, `While`, `Repeat`, `For each`, `Find`'s `If none exists:`, `Try:`, and early/loop exits identically to `P11`!).
  - **Whole-Program Opinion-Taint Propagation (Prevents Cross-Verb `opinion` → `unverified` Laundering!):** Mirrors `compiler.py:check_privacy_graph`: any unannotated mutable entity property or global variable written anywhere with an `opinion` value (or under `pc_integrity == opinion`) propagates `opinion` taint to all readers across verbs, closing any laundering bypass into `Acting as` (`E9`) or `Save confirmed` (`I13`)!
  - **Progressive Disclosure:** Ordinary unannotated types accept any integrity level; only `(verified evidence of T)`, `Acting as`, and `Save confirmed` enforce the gate. Zero runtime overhead!
- **System 3:** Statically proves `No model's opinion alone may establish ...` across every verb, loop, and chapter.

---

### `1.10.0` — `P4`: Unified Declarative Constraint Solving (`Find ... where: ... Maximize/Minimize/Prefer`)
**Modules:** `englishscript/compiler.py`, `englishscript/solver.py`, `englishscript/prover.py`, `englishscript/runtime.py`
**Depends on:** `1.1.0` (`P11`), `solver.py`. *(Extended seamlessly in `1.31.0` `M6` with multi-variable LP/MIP and `ℕ₀`/`ℤ`/`ℚ` math domains!)*

#### Canonical Syntax (Zero New `KEYWORDS`; Unified With `M6`!)
```text
Find a | an <name> (<decision-type>) [within <N> steps] where:
  <pure constraint sentences (capitalized)>
[Maximize <linear-expr>. | Minimize <linear-expr>. |
 Prefer:
   The smallest <linear-expr>.
   The largest <linear-expr>.]
[If none exists:
  <sentences>]
```
Supported `<decision-type>` shapes:
1. Bounded scalar: `(whole number between <lo> and <hi>)`, `(number between <lo> and <hi>)`, `(time between <lo> and <hi>)`, `(<constrained-whole-or-numeric-type>)`, `(<choice-set>)`, `(<currency> between <lo> and <hi>)`, `(<P7-measure> between <lo> and <hi>)`.
2. Finite assignment: `(map from <finite-list-or-kind> to <finite-list-or-kind-or-choice-or-bounded-int>)`.
3. Finite subset: `(set of <plural-kind>)` drawn from `all <plural>` (or `from <list>`).

Allowed inside `where:`: linear arithmetic (`+`, `-`, `*` by constant), comparisons (`is`, `is not`, `<`, `<=`, `>`, `>=`, `between`), boolean logic (`and`, `or`, `not`), `For each <x> in <finite-list>:`, `every`/`no`/`at least one`, `all different`, pure table lookups.

#### Concrete Runnable Example
```englishscript
EnglishScript 1.10.
Find a quantity (whole number between 1 and 10) where:
  The quantity is at least 3.
  The quantity * 2 is at most 14.
Maximize the quantity.
If none exists:
  Fail because "No valid quantity.".
Say quantity.
```
Prints `7`.

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Side effects or AI inside `where:`** (`Meaning`):
  `Only pure System 0 rules may appear inside "Find ... where:", never model calls, web requests, or changes to the world.`
- **Unsupported nonlinear multiplication inside `where:`** (`Meaning`):
  `"Find ... where:" supports linear arithmetic and discrete choices; multiplying two unknown decision values is not supported here.`
- **Unbounded domain** (`Kinds of value`):
  `Every value in "Find" needs a finite range or finite set of choices (for example, "whole number between 0 and 100").`
- **No `If none exists:`:** For single-variable `Find`, `<name>` has type `(<decision-type>, if any)` (`nothing` when infeasible); for multi-variable `Find` (`M6`), `If none exists:` is mandatory unless System 3 proves feasibility.
- **Step budget exhausted at runtime:** Raises recoverable `a search limit` (default `100,000` deterministic steps).

#### Runtime & System 3 Behavior
- **Pure-Python `solver.py` Engine:** AC-3 / bounds consistency + `AllDifferent` propagation + MRV backtracking + exact rational Simplex/Branch-and-Bound + lexicographic multi-objective `Prefer:` + deterministic tie-breaking by declaration/`Thing.serial` order.
- **SPARK Privacy (`P11`) & `E5` Integrity:** If ANY constraint in `where:` or objective reads a `protected` (`private`/`confidential`) value, every bound result variable is statically marked `protected = True` AND `pc_protected = True` is pushed into `If none exists:` (and subsequent siblings if `If none exists:` exits/fails, closing the feasibility-bit covert channel!). The exact same propagation applies to `pc_integrity` when `where:` reads an `opinion` value.
- **System 3:** Injects every hard constraint in `where:` into `PathState` on the feasible continuation; explores both feasible and `If none exists:` branches soundly.

---

### `1.11.0` — `L1`: Lean 4 Tier-1 Escalation Backend (`--emit-lean` / `--prover lean`)
**Modules:** `englishscript/lean_backend.py`, `englishscript/prover.py`, `englishscript/__main__.py`
**Depends on:** `1.6.0` (`E15`).

#### Canonical Syntax & CLI Interface (Zero New Language Syntax)
```text
python -m englishscript app.english --emit-lean out.lean
python -m englishscript app.english --prove --prover lean
python -m englishscript app.english --prove --prover auto    # Simplex first, escalate [unknown] to Lean 4
```

#### Concrete Runnable Example
```englishscript
EnglishScript 1.11.
To work out the square sum (number) for a count (number):
  This value works only when the count is a whole number and the count is at least 0.
  By the end, the answer is at least 0.
  The answer is the count * (the count + 1).
```
- Pure-Python `prover.py` returns `holds` for linear cases and `CAN'T TELL` (`multiplying two unknown values together`) for arbitrary nonlinear formulas; `--prover lean` lowers `square sum` to core Lean 4 (`Init`, zero Mathlib) and discharges the theorem via Lean's kernel!

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Lean 4 binary not installed (`--prover lean`):**
  `I couldn't find "lean" on your PATH. Install Lean 4 or run --prove without --prover lean to use the built-in prover.` (Never claims `"holds"`!)
- **Lean tactic fails to close goal or emits `sorry`:**
  Any run whose exit code is non-zero OR whose stdout/stderr mentions `sorry` (even on exit 0) is treated strictly as `CAN'T TELL` mapped back to the exact EnglishScript source line (never leaks raw Lean internals into default output; raw `.lean` available via `--emit-lean`).
- **Imperative/external verbs:** Only pure `To work out` values, `changes only` verbs lowered to state-passing records, kinds (`structure`), choice sets (`inductive`), and their promises (`theorem`) are lowered; external-effect verbs remain honestly reported as outside Lean lowering.

#### Runtime & System 3 Behavior
- Zero runtime impact and zero Pyodide bloat (`lean_backend.py` is excluded from `app_builder.py` bundles).
- **Exact Rational Lowering & Core `Init` Soundness:**
  - Exact rational `number`/`money`/`percent` values lower to a self-contained core-Lean exact rational `structure EsRat` (`num : Int`, `den : Nat`, `den_pos : den > 0`, with cross-multiplied arithmetic and comparisons — NEVER unsound integer division `Int.ediv`!). Whole numbers (`is_whole`) lower directly to `Int`/`Nat`.
  - Uses ONLY core Lean 4 `Init` tactics (`omega`, `decide`, `simp`, `grind` where supported; ZERO Mathlib tactics such as `nlinarith`).
  - **Injection-Safe Emission:** Every user identifier is mangled to a safe `es_<hex_or_ascii>` token and all user prose comments are sanitized/stripped so no source text can inject Lean `axiom`, `sorry`, `macro`, or `#eval` commands.
  - Every explicit `An assumption called ...` (`E15`) is emitted as a named Lean `axiom` reflected back into `GuaranteeCertificate.conditional`.

---

### `1.12.0` — `E1`: Counterfactual Programming (`Suppose:` / `Consider these possibilities:`)
**Modules:** `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/prover.py`
**Depends on:** `1.0.0` `World._snapshot()`, `1.3.0` (`P2`).

#### Canonical Syntax (Zero New `KEYWORDS`)
1. **Dry-Run Block (`Suppose:`):**
   ```text
   Suppose[, giving (<inert-value-type>) and let [the] <name> be the result]:
     <sentences>
   ```
   Always rolls back every state mutation automatically on exit (no boilerplate `Leave everything as it was.` needed!). Enforces the recursive inert-value-type check (no live `Thing` at any nesting depth inside `Record`/`List`/`Set`/`Map`/`ChoiceSet`, preventing rolled-back phantom `Thing` escapes!). Once `G14` (`1.29.0`) lands, any value returned from `Suppose, giving (<inert-value-type>)` automatically carries the `(imagined <inert-value-type>)` modal tag so `Suppose:` can never bypass `G14`'s firewall.
2. **Multi-Branch Counterfactual Comparison (`Consider these possibilities:`):**
   ```text
   Consider these possibilities:
     Possibility "<Label1>":
       <sentences>
     Possibility "<Label2>":
       <sentences>
   Carry out the possibility with the smallest|largest <expr>[, provided <condition>].
   [If none fits:
     <sentences>]
   ```

#### Concrete Runnable Example
```englishscript
EnglishScript 1.12.
An account has a balance (USD).
There is an account called Alice whose balance is $100.

Suppose:
  Subtract $40 from Alice's balance.
  Say "Preview balance: {Alice's balance}."

Say "Actual balance: {Alice's balance}."
```
Prints `Preview balance: $60.` then `Actual balance: $100.`.

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Disallowed external or host-side effects inside `Suppose:` or `Consider:`** (`Meaning`):
  Statically forbids `Ask the web`, `Write ... to the file`, `Send`, `Wait`, `Meanwhile:`, `End the program.`, `Install`, `Record that ... owes`, `page`/DOM/canvas/`Remember` mutations, and real `E9` delegations inside `Suppose:`/`Consider:` →
  `Inside "Suppose:", a program may not contact the web, write files, wait, create obligations, or change page elements (found on line 6). Install a mock handler with "Using ... as ..." if you want to simulate it.`
- **Returning a live `Thing` from `Suppose, giving (...)`** (`Meaning`):
  `Only inert values (numbers, money, text, records, choices, or collections of them without live things) may leave a "Suppose:" block.`
- **Duplicate possibility labels** (`Vocabulary`):
  `Two possibilities in "Consider these possibilities:" are both called "Plan A". Give each one its own name.`
- **Missing `Carry out`** (`Layout`):
  `"Consider these possibilities:" must be followed by "Carry out the possibility with the smallest|largest ...".`

#### Runtime & System 3 Behavior
- **`Suppose:`:** Calls `restore = world._snapshot(env)` (snapshotting reversible `World` registries — things, vars, marks, answers cache, revisions, pending_swaps, obligations, confirmed caches — while keeping `F4`'s monotonic external-spend ledger strictly **outside** `_snapshot()` so real API spend is never rolled back!), permits `Say` and mocked `P2` handlers (`$0` cost), and unconditionally calls `restore()` on every exit (normal end, `The answer is`, `Stop.`, or failure).
- **`Consider:`:** Evaluates each possibility in an isolated snapshot with `Say` buffered, filters by `provided <cond>`, picks the optimal branch (ties broken deterministically in written order), and **commits the winning branch's snapshotted state and buffered output directly** (never double-executing the winning branch, preventing non-determinism with `random` or mocked handlers!). If no branch qualifies, restores `World` and runs `If none fits:` (or raises `a missing solution` if absent).
- **System 3:** `Suppose:` leaves `PathState` 100% unchanged after exiting (automatically proving zero real-world side effects); after `Carry out`, `provided <cond>` is assumed on the feasible path.

---

### `1.13.0` — `E2`: Explainable Programming (`Explain why` / `Explain what would have to change`)
**Modules:** `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/solver.py`, `englishscript/prover.py`
**Depends on:** `1.1.0` (`P11`), `1.10.0` (`P4` / `solver.py`).

#### Canonical Syntax (Zero New `KEYWORDS`)
1. **Optional reason tag on `The answer is`:**
   ```text
   The answer is <value> because <text>.
   ```
2. **Causal Trace Query:**
   ```text
   Explain <binding> and let [the] <name> be the explanation.
   Explain why <binding> is <value> and let [the] <name> be the explanation.
   Explain why <binding> is <value>.           # prints the explanation's summary via Say/out
   ```
3. **Minimal Counterfactual Recourse Query:**
   ```text
   Explain what would have to change [in <target1> [, <target2>]...] for <binding> to be <desired-value>
     and let [the] <name> be the explanation.
   ```
`<explanation>` has built-in record type `explanation` with fields `summary (text)` and `factors (list of text)` (saying an explanation prints its `summary`).

#### Concrete Runnable Example
```englishscript
EnglishScript 1.13.
An order has a total (USD) and a credit limit (USD).
A decision is one of approved or declined.

To decide an order, giving (decision):
  If the order's total is more than the order's credit limit:
    The answer is declined because "The total exceeds the credit limit.".
  The answer is approved.

There is an order called Purchase whose total is $1,200 and whose credit limit is $900.
Decide Purchase and let verdict be the result.
Explain why verdict is declined and let why be the explanation.
Explain what would have to change in Purchase's credit limit for verdict to be approved and let fix be the explanation.
Say why's summary.
Say fix's summary.
```
Prints the exact trigger (`The total exceeds the credit limit. (order's total was $1,200; order's credit limit was $900)`) and the exact verified recourse (`Increase Purchase's credit limit by at least $300.`).

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **SPARK Privacy Leak Prevention (`P11`):** If the explained verb branched on or read any `private`/`confidential` property, `why` and `fix` are statically marked `protected = True` — refusing disclosure to `Ask the model`, `Send`, `Write ... to the file`, or public UI panels unless released via `Release ... as public because "..."`!
- **Perturbing a `permanent` property in `Explain what would have to change in ...`** (`Meaning`):
  `Purchase's code is permanent and cannot be changed, so it cannot be listed as a change target.`
- **Target binding did not come from a verb, worked-out value, or policy** (`Meaning`):
  `"Explain" works on a result returned by a verb, worked-out value, or policy.`
- **Value mismatch at runtime (`Explain why verdict is declined` when `verdict` is `approved`):**
  Honestly sets `why's summary` to `"verdict is approved, not declined."` and `factors` to `[]` (never fabricates!).
- **Nonlinear / unsolvable recourse at runtime:** Honestly sets `fix's summary` to `"I can't work out exact changes for this decision."` and `factors` to `[]` — never fabricates!

#### Runtime & System 3 Behavior
- **Zero-Overhead Tracing + Call-Time Snapshots:** Compiler instruments branch provenance recording ONLY on verbs/worked-out values/policies actually referenced by an `Explain` sentence. `ProvenanceLog` snapshots all call-time input property values so later mutations to `Purchase` never corrupt the causal trace or recourse calculation.
- **Verified Recourse (`solver.solve_min_l1_recourse`):** Collects symbolic `PathState` paths yielding `<desired-value>`, excludes `permanent` and `protected` inputs, minimizes L1 change via `SimplexSolver`, and **re-executes the verb in a snapshot on every suggested remedy** to verify 100% soundness before returning it.

---

### `1.14.0` — `C1`: System 1 `Recognize`, Multi-Label Detection & Calibrated Abstention
**Modules:** `englishscript/_ai_syntax.py`, `englishscript/compiler.py`, `englishscript/models.py`, `englishscript/prover.py`
**Depends on:** `1.1.0` (`P11`), `1.9.0` (`E5`), `1.0.0` `Judge`.

#### Canonical Syntax (Zero New `KEYWORDS`; Unified Confidence & Inferred Output Types!)
1. **Single-Label Recognition with Deterministic Abstention:**
   ```text
   Recognize the <choice-set> of <subject>
     [with at least <threshold-percent> confidence]
     [and a margin of at least <margin-percent>]
     and let [the] <name> [(<choice-set>[, if any])] be the result
     [and [let] [the] <conf> [(percent)] be the likelihood].
   ```
   *(Output type is inferred automatically: `(<choice-set>, if any)` when a confidence or margin threshold is given and the choice set has no `unknown` variant; `(<choice-set>)` otherwise. Also supports `and set <target> to the result`.)*
2. **Multi-Label Detection:**
   ```text
   Recognize all applicable <plural-choice-set> in <subject>
     [with at least <threshold-percent> confidence]
     and let [the] <name> [(set of <plural-choice-set>)] be the result.
   ```
   (Default threshold for multi-label: `50%`; output type inferred as `set of <plural-choice-set>`.)

#### Concrete Runnable Example
```englishscript
EnglishScript 1.14.
A sentiment is one of positive, neutral or negative.
A topic is one of billing, delivery or support.

Let note be "My package arrived late and I was charged twice.".
Recognize the sentiment of note
  with at least 65% confidence
  and let mood be the result.
Recognize all applicable topics in note
  with at least 60% confidence
  and let found topics be the result.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Explicit non-optional annotation with confidence/margin abstention (and no `unknown` choice)** (`Kinds of value`):
  `Because the result may be uncertain, write "(sentiment, if any)" (or omit the type to infer it, or include "unknown" in sentiment).`
- **Threshold or margin out of `0%..100%`** (`Kinds of value`):
  `A confidence or margin threshold must be between 0% and 100%.`
- **Protected subject (`P11`):** Sending a `private`/`confidential` subject to `Recognize` is refused with `Privacy`.
- **Capability (`1.0.0` §9):** Counts as `judge` effect (`This verb asks no judge.` refuses `Recognize`).

#### Runtime & System 3 Behavior
- **Lowering:** Single-label lowers to `judge` (`Jev` `{"type": "choice"}`) with deterministic System 0 abstention (`max(p) < threshold` or `top1 - top2 < margin` → `nothing` / `unknown`). Multi-label lowers to one batched `judges(requests)` call ($k$ binary `noul` questions using `ChoiceSet.meanings`) and builds an `ESSet`.
- **Provenance:** Results are tagged `opinion` (`E5`), recorded with full probability vector in `Transcript`.
- **System 3:** Tracks `mood is not nothing => likelihood >= threshold` and `found topics ⊆ ChoiceSet`; forces `if any` narrowing before acting on uncertain results.

---

### `1.15.0` — `C5`: System 2 Grounded `Extract` (Verbatim Span Verification + `unknown`)
**Modules:** `englishscript/_ai_syntax.py`, `englishscript/compiler.py`, `englishscript/models.py`, `englishscript/prover.py`
**Depends on:** `1.1.0` (`P11`), `1.9.0` (`E5`).

#### Canonical Syntax (Zero New `KEYWORDS`; Grounded by Default + Inferred Type!)
```text
Extract a | an <record-kind> from <source-text>
  and let [the] <name> [(grounded <record-kind>)] be the result.
```
Extraction is **always grounded in verbatim passages by default**, and `<name>`'s type is inferred automatically as `grounded <record-kind>` where each field `f` of type `T` becomes a `grounded value` record with:
- `<name>'s <f>'s value` (`T, if any`)
- `<name>'s <f>'s passage` (`text, if any` — guaranteed non-empty verbatim substring of `<source-text>`)
- `<name>'s <f>'s start` (`number, if any` — 1-based inclusive start character offset)
- `<name>'s <f>'s end` (`number, if any` — 1-based inclusive end character offset)

#### Concrete Runnable Example
```englishscript
EnglishScript 1.15.
An invoice info is a record with:
  an invoice code (text, if any).
  an amount (USD, if any).
  a due date (date, if any).

Let raw be "Invoice #INV-42 for $250.00 due 2026-05-01.".
Extract an invoice info from raw and let found be the result.
If found's amount's value is not nothing:
  Say "Found {found's amount's value} quoted from '{found's amount's passage}'."
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Non-text source** (`Kinds of value`):
  `"Extract ... from ..." expects text to read from.`
- **Target is not a record** (`Kinds of value`):
  `"Extract" fills a record type, such as "an invoice info".`
- **Privacy & Capabilities:** Refuses `protected` `<source-text>` (`Privacy`); counts as `model` effect.
- **Runtime ungrounded quote after 3 attempts:** Retries with complaint `Your quoted passage for "<field>" does not appear word-for-word in the source text (or does not match the value). Quote the exact non-empty text or return nothing.` After 3 failed attempts, raises recoverable `an ungrounded extraction`.

#### Runtime & System 3 Behavior
- **Hard System 0 Verification:**
  1. Every non-`nothing` field MUST have `len(passage) >= 1` occurring verbatim inside `<source-text>` (if the model also supplies an approximate offset, picks the matching occurrence at that offset; otherwise checks exact match).
  2. Scalar numeric/money/percent values MUST match a complete numeric token in `passage` (with token boundaries, preventing `"$5"` matching inside `"$500"`, and checking exact currency symbol/code agreement so `"€250"` never matches `USD`).
- **Provenance (`E5`):** Tagged `unverified` (extracted with span anchor — stronger than bare `opinion`, still distinct from `verified evidence`).
- **Compiler Flow-Narrowing & System 3:** `compiler.py` flow-narrowing automatically couples `<name>'s <f>'s passage`, `<f>'s start`, and `<f>'s end` to `<name>'s <f>'s value is not nothing` so accessing `found's amount's passage` inside `If found's amount's value is not nothing:` compiles without redundant nothing-checks (`RULES["maybe_nothing"]`). System 3 assumes `start >= 1`, `end <= str_len(source)`, `start <= end`, and `value is not nothing => passage is not nothing`.

---

### `1.16.0` — `F8`: Semantic Role-Projected Views (`A <role> view of a <kind> shows:` / `may never reveal`)
**Modules:** `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/prover.py`
**Depends on:** `1.1.0` (`P11`).

#### Canonical Syntax (Zero New `KEYWORDS`; Zero `Show` Collision!)
One single clean top-level noun-style syntax:
```text
A | An <role-name> view of a | an <kind> shows:
  Its <prop1>.
  Its <prop2>.

# Non-disclosure invariant on the view:
A | An <role-name> view of a | an <kind> may never reveal its <prop>.

# Constructing a projected view (expression):
the <role-name> view of <thing>
```

#### Concrete Runnable Example
```englishscript
EnglishScript 1.16.
An order has a code (text), a total (USD) and a confidential cost (USD).
The profit of an order is its total - its cost.

A customer view of an order shows:
  Its code.
  Its total.

A customer view of an order may never reveal its cost.

There is an order called First whose code is "ORD-1", whose total is $80 and whose cost is $50.
Let public order be the customer view of First.
Say public order's total.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Direct or transitive leak through worked-out property** (`Privacy`, `teach="privacy"`):
  Adding `Its profit.` to `A customer view of an order shows:` when `may never reveal its cost.` holds →
  `A customer view of an order may never reveal its "cost", and "profit" depends on "cost".`
- **Confidential field included without explicit release** (`Privacy`):
  A view exposes no `private`/`confidential` property (so `the customer view of First` has `type_contains_protected == False` and can safely cross JSON, web, and model boundaries!).
- **Accessing unprojected field on view** (`Vocabulary`):
  `public order's cost` → `A customer view of an order has no field called "cost".`

#### Runtime & System 3 Behavior
- Synthesizes a concrete immutable `Record` type (`<role> view of <kind>`) whose constructor copies only the listed properties — omitted/confidential fields are physically absent from the record, JSON output, and UI.
- **System 3:** Verifies every `may never reveal` clause statically via `P11` origin tracking over stored and worked-out properties.

---

### `1.17.0` — `I2`: Semantic Collection Operations ("Semantic LINQ" w/ Predicate Pushdown)
**Modules:** `englishscript/_ai_syntax.py`, `englishscript/compiler.py`, `englishscript/models.py`, `englishscript/prover.py`
**Depends on:** `1.14.0` (`C1`), `1.0.0` §18A (`where`).

#### Canonical Syntax (Zero New `KEYWORDS`; Uniform Capitalized Block!)
Multi-line `where:` query block (distinct from single-line 1.0 `<coll> where <cond>` by the trailing `:`):
```text
Let [the] <name> be all [<adj>...] <plural-kind> [of <thing>] where:
  <Pure S0 condition sentence>.
  According to a judge, <semantic condition> [with at least <pct> confidence].
  Judge at most <N> <plural-kind-or-items>.
  [Keep the <K> most relevant.]
```
Also works on `Let [the] <name> be <list-or-set> where:` (with `it`/`its` or `each <word>`).

#### Concrete Runnable Example
```englishscript
EnglishScript 1.17.
An article has a title (text), a status (text) and a body (text).
There is an article called A1 whose title is "Taxes", whose status is "published" and whose body is "Filing tips.".
There is an article called A2 whose title is "Draft", whose status is "draft" and whose body is "Unfinished.".

Let matches be all articles where:
  The article's status is "published".
  According to a judge, the article is about personal finance with at least 80% confidence.
  Judge at most 100 articles.
  Keep the 5 most relevant.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Missing fan-out cap** (`Meaning` / `Promises`):
  Semantic `where:` without `Judge at most <N> ...` (and outside an `F4` `Within an allowance of` block) →
  `A semantic "where:" block needs an upper limit on judged items (for example, "Judge at most 250 articles.") so a large collection cannot cause unbounded model calls.`
- **Protected property read in semantic clause** (`Privacy`):
  Refused by `P11` SPARK privacy check.
- **Stage-1 survivors exceed `<N>` at runtime:**
  Raises recoverable `a scan limit` before issuing any judge call.

#### Runtime & System 3 Behavior
- **4-Stage Compiler Query Planner:**
  1. **Predicate Pushdown (S0 First):** Partition conjuncts by `Effects`; execute ALL pure System 0 predicates first (`$0`, exact).
  2. **Fan-Out Guard:** Verify `len(survivors) <= N` (else raise `a scan limit`).
  3. **Batched System 1 (`Jev.judges`):** Chunk survivors into batches (size 32), deduplicate via `World.answers`, filter deterministically by exact `Fraction` probability `>= threshold`.
  4. **Deterministic Top-K:** When `Keep the <K> most relevant.` is present, sort descending by exact calibrated score (ties broken by `Thing.serial`) and slice `[:K]`.
- **System 3:** Proves every item in `<name>` satisfies every Stage-1 S0 predicate, `len(result) <= min(len(source), K)`, and `result ⊆ source`. Stage-2 relevance is listed under **Empirical** in Guarantee Certificates.

---

### `1.18.0` — `W6`: Hybrid Progressive Hydration & Lazy-Pyodide Site Builder (`--build-hybrid`)
**Modules:** `englishscript/web_targets.py`, `englishscript/app_builder.py`, `englishscript/__main__.py`
**Depends on:** `1.5.0` (`W5`), `1.33.0` (`W1` optional — works with both `Depending on the router's path:` and `At` routes).

#### Canonical Syntax & CLI Interface (Zero New Language Syntax)
```text
python -m englishscript site/main.english --build-hybrid dist/ [--pyodide <url>] [--interactive-routes /playground,/proofs,/studio]
```
Python API: `build_hybrid_site(source, folder=..., name=..., pyodide_url=...)`.

#### Concrete Runnable Example
- Running `--build-hybrid dist/` on `site/main.english` prerenders every static route (`/`, `/systems`, `/research`, `/reference`, etc.) into standalone HTML+CSS pages (`<50 ms` First Contentful Paint, 0 KB Pyodide loaded on arrival, full search-engine indexability, `<2 KB` theme-toggle + route-prefetch script).
- Only when the reader visits an interactive route using `sandbox` or live proving (`/playground`, `/proofs`, `/studio`) — or clicks an embedded `"Run live"` trigger — does the tiny loader fetch Pyodide + `es-runtime.zip` and hydrate ONLY the interactive panel!

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Uses `system` library:** Same refusal as `--build-app` (`The "system" library accesses local files...`).
- **Missing interactive route in route table:** Emits a clear build warning naming the unrecognized route path.

#### Runtime & System 3 Behavior
- Reuses `app_builder._dry_run_metadata()` generalized across every discovered route to capture prerendered `<main id="englishscript-page">` HTML and CSS.
- Emits shared `es-runtime.zip` once (not duplicated per route!), keeping static routes under `45 KB` gzip.
- Runs full compile + System 3 mandatory checks before emitting `dist/`.

---

### `1.19.0` — `I10`: System 0 Verified Calculation & Rule Isolation
**Modules:** `englishscript/compiler.py`, `englishscript/pgre.py`, `englishscript/models.py`, `englishscript/prover.py`
**Depends on:** `1.1.0` (`P11`), `1.6.0` (`E15`).

#### Canonical Syntax (Zero New `KEYWORDS`; Capitalized Uniform Block + Idiomatic Call!)
```text
Ask the model for a verified calculation (<return-type>) called <name> for <purpose-text>:
  Inputs:
    The <param1> (<type1> [, <bound-clause>]).
    The <param2> (<type2> [, <bound-clause>]).
  In every case, <proof-condition>.

# Variant for a yes-or-no rule:
Ask the model for a verified rule called <name> for <purpose-text>:
  Inputs:
    ...
  In every case, <proof-condition>.

# Evaluating a verified calculation or rule (zero `=` inside ordinary English!):
Let [the] <out> be <name> with <param1> as <v1> [and <param2> as <v2>].
```
Note: Pure and loop-free by construction (`changes nothing`, `produces no external effects`, `never fails`); uses `calculation` and `rule` (never banned words `expression` or `statement`!).

#### Concrete Runnable Example
```englishscript
EnglishScript 1.19.
Ask the model for a verified calculation (USD) called loyalty cut for "tiered loyalty discount":
  Inputs:
    The subtotal (USD, at least $0).
    The years (number, between 0 and 50).
  In every case, the answer is between $0 and 25% of the subtotal.

Let saved be loyalty cut with subtotal as $600 and years as 5.
Say saved.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Disallowed construct in model reply:** Loops, recursion, `World` reads, external verbs, `Ask`, `Judge`, or undeclared names are rejected by a **fresh isolated `Compiler()`** restricted to pure loop-free arithmetic/logic/piecewise `if ... otherwise`.
- **Fail-closed `prover.py` rejection (including `never_fails = True`!):**
  - Division by zero (or any unchecked runtime failure) OR `[fails]` postcondition → feeds exact `SimplexSolver` counterexample into retry complaint (up to 3 attempts):
    `When subtotal is $100 and years is 5, your calculation gives $30, which breaks the rule that the answer is at most 25% of the subtotal.`
  - `[unknown]` → fail-closed REJECT (prompts model to simplify to linear/piecewise arithmetic). After 3 failures, raises recoverable `a bad reply`.
- **Missing parameter at evaluation site** (`Grammar`):
  `"loyalty cut" expects values for: subtotal and years.`
- **Argument violates declared input bound at runtime:** Raises recoverable `a broken rule`.

#### Runtime & System 3 Behavior
- Compiles candidate inside a fresh isolated `Compiler()` (never mutating host `Compiler`), verifies `never_fails = True` and every `In every case, ...` postcondition via `prover.py` (augmented with the sound positive-divisor bound lemma `x >= 0 and d >= 1 => 0 <= x / d <= x` for safe installment ratios as well as all linear/piecewise formulas!), and returns an immutable `VerifiedCalculation` holding canonical AST + `calc_sha256` + exact `Fraction` evaluator — runs at `$0` cost and zero float drift on every subsequent evaluation!
- **System 3:** Calling `<name> with ...` checks the declared input bounds and automatically assumes the proved `In every case, ...` postcondition on the output!

---

## 5. Part II — Tier A Feature Specifications (`1.20.0` – `1.53.0`)

---

### `1.20.0` — `W3`: Static & Structural Accessibility Guarantees + Exact WCAG 2.1 Contrast
**Modules:** `englishscript/libraries/page.py`, `englishscript/libraries/_web_syntax.py`, `englishscript/libraries/_web_style.py`, `englishscript/__main__.py`
**Depends on:** `1.0.0` `page` library.

#### Canonical Syntax (Zero New `KEYWORDS`)
1. **Structural `page.py` Upgrades:**
   - `field`, `editor`, `menu` gain optional/checkable `label (text, if any)` (rendered as `<label for="...">` / `aria-label`, distinct from `hint` placeholder).
   - `picture` gains `can be decorative` (`alt=""` + `aria-hidden="true"`).
   - `dialog` gains `opened from (button, if any)` (auto-populated from `Whenever <btn> becomes pressed:` to restore keyboard focus on dismiss).
2. **Top-Level Static Accessibility Declarations (optional; `--strict-a11y` turns warnings into compile errors):**
   ```text
   Every look meets WCAG AA contrast.
   Every look meets WCAG AAA contrast.
   Every field has a label.
   Every picture is captioned or decorative.
   ```

#### Concrete Runnable Example
```englishscript
EnglishScript 1.20.
Use the page library.

A palette called Paper has:
  Surface is "#F7F5EF".
  Ink is "#292D28".
  Accent is "#477A62".
  Accent Ink is "#FFFFFF".
  In dark mode:
    Surface is "#181C19".
    Ink is "#EDF2EC".
    Accent is "#8EC5A4".
    Accent Ink is "#132119".

Use the palette Paper.
Every look meets WCAG AA contrast.
Every field has a label.

A look called Primary Button has:
  Background is accent.
  Text color is accent ink.

There is a field called Book Search whose label is "Search books" and whose hint is "Title or author".
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **WCAG 2.1 contrast failure** (`Accessibility`, `teach="accessibility"`):
  `In look "Primary Button" (dark mode), text color "accent ink" (#FFFFFF) on background "accent" (#8EC5A4) has contrast 1.97:1, below WCAG AA (needs 4.5:1).`
- **Missing field label** (`Accessibility`):
  `Field "Book Search" on line 19 has no label. Add "whose label is \"...\"".`
- **Uncaptioned non-decorative picture** (`Accessibility`):
  `Picture "Banner" on line 22 has neither a caption nor "Now Banner is decorative.". Add "whose caption is \"...\"" or mark it decorative.`
- **Heading level skip warning (`--lint` / `--strict-a11y`):**
  `Heading "Details" uses level 4 straight after level 1; avoid skipping heading levels.`

#### Runtime & System 3 Behavior
- **Exact WCAG 2.1 Contrast in `_web_style.py` (Zero Circular Imports):** Upgrades `_web_style.py:525` from legacy WCAG 2.0 `0.03928` to WCAG 2.1 `0.04045` sRGB linearization (`L = 0.2126 R + 0.7152 G + 0.0722 B`, ratio `(L1 + 0.05) / (L2 + 0.05)`). Resolves 3/4/6/8-digit hex (alpha compositing over inherited surface), `color-mix`, `transparent`, `current`, inherited surface, and bold large text (`>= 24px` or bold `>= 18.67px` [`14pt`] → `3.0:1` AA / `4.5:1` AAA; normal → `4.5:1` AA / `7.0:1` AAA) across every `(look × state [base, hovered, focused, chosen] × mode [light, dark])`.
- Guarantee Certificate (`E15`) clearly marks contrast on photographic/dynamic backgrounds and alt-text quality as **Empirical**, while static palette contrast and label presence are **Unconditional**.

---

### `1.21.0` — `W4`: Verified UI Behavior & SPARK DOM-Omission Privacy (`omitted`)
**Modules:** `englishscript/libraries/page.py`, `englishscript/compiler.py`, `englishscript/prover.py`, `englishscript/web_targets.py`
**Depends on:** `1.1.0` (`P11`), `1.2.0` (`P6`), `1.20.0` (`W3`).

#### Canonical Syntax (Zero New `KEYWORDS`)
1. **DOM Omission State on all `page` elements (distinct from CSS `hidden`):**
   - Every `page` element `can be omitted.` (never created in / removed from DOM and never serialized into HTML!).
   - `Keep <element> omitted unless <condition>.` / `Keep <element> omitted when <condition>.` (also updates `compiler.py:expects_reactions` to recognize `unless` alongside `when`!).
2. **Explicit Confidential Panels & Mandatory UI Invariants:**
   ```text
   There is a confidential panel called <Name> [whose ...].
   A | An <element-kind> is provably [always] disabled when <condition>.
   A | An <element-kind> is provably [always] omitted unless <condition>.
   <Element> is provably [always] disabled when <condition>.
   <Element> is provably [always] omitted unless <condition>.
   No confidential value may be shown in any public panel.
   ```

#### Concrete Runnable Example
```englishscript
EnglishScript 1.21.
Use the page library.
Let item count be 0.
Let admin access be no.

There is a button called Checkout whose label is "Pay now".
There is a button called Wipe whose label is "Delete all".
Keep Checkout disabled when item count is 0.
Keep Wipe omitted unless admin access is yes.

Checkout is provably disabled when item count is 0.
Wipe is provably omitted unless admin access is yes.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Confidential value rendered into a public panel (or reparented into one via `Set widget's panel to Public Panel.`)** (`Privacy`):
  `Set Status's wording to customer's confidential routing key.` inside a public panel →
  `Status sits in a public panel, so it cannot show the customer's confidential "routing key".`
  `Set Secret Note's panel to Public Panel.` when `Secret Note` holds confidential wording →
  `Secret Note holds confidential data and cannot be moved into the public panel "Public Panel".`
- **Unproved UI invariant** (`Promises`):
  `Checkout is provably disabled when item count is 0.` without `Keep Checkout disabled when item count is 0.` →
  `Checkout can remain enabled when item count is 0.`
- **Honest Client-vs-Server Notice:** `--prove --certificate` explicitly notes that UI omission prevents accidental browser disclosure and does not replace server-side `E9` authority enforcement.

#### Runtime & System 3 Behavior
- In `page.py` and `web_targets.py`, `omitted` physically detaches/skips the DOM node and excludes its wording from static HTML prerenders.
- System 3 encodes every `Keep <elem> disabled/omitted ...` rule into `PathState` at `World.settle()` and proves UI invariants via `SimplexSolver` on every turn.

---

### `1.22.0` — `C11`: Teaching Semantic Concepts & Held-Out `--eval` Regression Harness
**Modules:** `englishscript/compiler.py`, `englishscript/models.py`, `englishscript/eval_challenge.py`, `englishscript/__main__.py`
**Depends on:** `1.14.0` (`C1`), `1.6.0` (`E15`).

#### Canonical Syntax (Zero New `KEYWORDS`)
```text
A | An <kind-or-text> is [a | an] <concept-name> according to a judge:
  It means "<plain-English definition>".
  [Examples:
    "<positive example 1>".]
  [Counterexamples:
    "<negative example 1>".]
  [Borderline examples:
    "<borderline example 1>".]
  [Test cases:
    "<held-out positive>" is yes.
    "<held-out negative>" is no.
    "<held-out borderline>" is borderline.]
```
*(Subject may be `A text` or any declared `Kind`/`Record`; for multi-field kinds, `Test cases:` also accepts constructed instances such as `A message whose subject is "Bill" and whose body is "Charged twice" is yes.`!)*
CLI: `python -m englishscript app.english --eval --model <spec> [--json]`

#### Concrete Runnable Example
```englishscript
EnglishScript 1.22.
A message has a body (text).

A message is frustrated according to a judge:
  It means "dissatisfaction caused by an unresolved problem or repeated delay".
  Examples:
    "I have called three times and nothing changed.".
  Counterexamples:
    "Thank you for the quick update.".
  Test cases:
    "Still waiting after two weeks with zero response." is yes.
    "Could you share the tracking number?" is no.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Overfitting warning in `--eval`:** If a concept defines `Examples:` without held-out `Test cases:`, `--eval` emits:
  `Warning: concept "frustrated" has no held-out "Test cases:". Scoring only its prompt examples can hide overfitting.`
- **Missing `--model` on `--eval`:**
  `--eval needs a listener to evaluate against. Pass --model <spec> (for example, --model jev or --model replay:cases.jsonl).`
- **No silent property calls:** A judge-defined concept is queried explicitly via `Recognize` / `Judge` / `according to a judge` / `Compose` (never silently on ordinary property reads).

#### Runtime & System 3 Behavior
- Computes a canonical `concept_hash = sha256(definition + examples + counterexamples)` included in `judge_key()` and `Transcript` so editing any definition/example automatically invalidates stale caches.
- `Test cases:` are NEVER sent to the model as prompt examples; `--eval` scores held-out cases (`yes >= 75%`, `no <= 25%`, `borderline in 30%..70%`) and exports results into `GuaranteeCertificate.empirical`.

---

### `1.23.0` — `F13`: Self-Describing Applications (`--describe`)
**Modules:** `englishscript/describe.py`, `englishscript/compiler.py`, `englishscript/__main__.py`
**Depends on:** `1.4.0` (`E9`), `1.6.0` (`E15`), `1.16.0` (`F8`).

#### Canonical Syntax & CLI Interface (Zero New Language Syntax Required)
```text
python -m englishscript app.english --describe --format markdown|json|openapi|mcp-tools [--actor <kind>]
```
`--actor customer` filters output to verbs permitted by `E9` authority for `customer`.

#### Concrete Runnable Example
Running `python -m englishscript checkout.english --describe --format mcp-tools` reflects every compiled `Proc`/`Workout`, its role JSON schema (including constrained value ranges and patterns), `works only when` preconditions, `changes only` frame, `never fails`, `may` effects, `E9` authority rules, `F8` role views, and `E15` guarantee tier into ready-to-serve MCP tool definitions.

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Unknown format:** `Choose one of: markdown, json, openapi, mcp-tools.`
- **Unknown `--actor`:** `This program has no actor kind called "<name>".`
- **Privacy Guarantee:** `--describe` NEVER exports `private`/`confidential` default values or secrets into schemas; protected fields are annotated `"disclosed": false` and excluded from `mcp-tools` / `openapi` public responses.

#### Runtime & System 3 Behavior
- Pure compile-time reflection over `Compiler` + `Verifier` tables; zero runtime overhead.

---

### `1.24.0` — `M0`: The Exactness Firewall (`exact ℚ` vs. `real ℝ` + NaN/Inf/Complex Traps + Rounding Gates)
**Modules:** `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/prover.py`
**Depends on:** `1.0.0` `Fraction` arithmetic.

#### Canonical Syntax (Zero New `KEYWORDS`)
1. **Orthogonal Exactness Flag `real`** (approximate IEEE-754 float64, distinct from exact `Fraction`; composes orthogonally with `number`, currencies like `real USD`, and `P7` dimensional measures!):
   ```text
   Let x (real) be 2.5.
   Let r be x as a real.
   Let s be the square root of 2.           # static type: real (clean breaking upgrade!)
   Let e be the exponential of x.
   Let l be the natural logarithm of x.
   Let g be the sigmoid of x.
   Let sn be the sine of x.
   Let cs be the cosine of x.
   Let tn be the tangent of x.
   ```
   - `x raised to the power of n` stays exact `number` (`Fraction`) whenever `n` is a compile-time whole number (or proved whole number), and has static type `real` for fractional/non-whole exponents (e.g., `2 raised to the power of 0.5`).
   - Multiplying exact `$10 * raw` (where `raw` is `real`) yields `real USD` (preserving currency/dimension while marking approximate!).
2. **Explicit Narrowing Gate (`real` → exact `number` / `money` / `percent` / measure):**
   ```text
   <real-expr> rounded to <n> decimal places
   <real-expr> rounded to the nearest <exact-step>
   ```
   (e.g., `(the square root of 2) rounded to 4 decimal places`, `($10 * raw) rounded to the nearest $0.01` → exact `USD`!)

#### Concrete Runnable Example
```englishscript
EnglishScript 1.24.
Let raw (real) be the sigmoid of 0.
Let fee (USD) be ($10 * raw) rounded to the nearest $0.01.
Let root approx (number) be (the square root of 2) rounded to 4 decimal places.
Say "{fee}, {root approx}".
```
Prints `$5.00, 1.4142`.

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Implicit narrowing `real` → exact `money` / `number`** (`Kinds of value`):
  `Let price (USD) be $10 * (the sigmoid of 1).` →
  `This value is an approximate real USD amount, which cannot become exact USD without rounding. Write "(...) rounded to the nearest $0.01".`
- **Bare equality `=` on `real`, or using `real` in sets/maps/`is in`/`Depending on`/unique rules** (`Meaning`):
  `If a is b:` where `a`, `b` are `real` →
  `Approximate real numbers may differ by tiny rounding differences; compare with "is at most", "is at least", or "the absolute value of (a - b) is at most ...".`
  `Let s be a set of raw.` / `map from real to text` / `No two readings may have the same approx.` →
  `Approximate real numbers cannot be keys, set items, or matched by exact equality. Round to an exact number first.`
- **Runtime NaN / Infinity / Complex Trap:** Any `real` operation producing `NaN`, `+Inf`, `-Inf`, or Python `complex` (e.g., `the square root of -1`, `natural logarithm of 0`, `exponential of 1000`, `(-2) raised to the power of 0.5`) immediately raises recoverable `a bad number` (never propagates `NaN`, `Inf`, or `complex`!).
- **Intentional Breaking Improvement:** `the square root of x` always returns static type `real`; legacy tests expecting exact `Fraction` after `square root` or `0.5` power are updated to use `real` or explicit `rounded to ...`.

#### Runtime & System 3 Behavior
- `RealValue` wraps finite Python `float` with NaN/Inf/complex guards. Widening `exact → real` is implicit when mixed with a `real` operand (preserving currency/dimension and trapping `OverflowError` via recoverable `a bad number`).
- **System 3:** Tracks exact outward rational range axioms for transcendental functions (`0 < sigmoid(x) < 1`, `square root >= 0`, `exponential > 0`, `-1 <= sine/cosine <= 1`), and annotates any proof using `real` approximations as **Empirical** (`Numerical`) in Guarantee Certificates (`E15`).

---

### `1.25.0` — `M1`: Optional Math Logic, Comparison & Set Symbols (+ ASCII Duals + `a.prop` + `--style`)
**Modules:** `englishscript/lexer.py`, `englishscript/_math_syntax.py`, `englishscript/compiler.py`, `englishscript/linter.py`, `englishscript/server.py`, `englishscript/__main__.py`
**Depends on:** `1.24.0` (`M0`).

#### Canonical Syntax (Zero New `KEYWORDS`; 100% Optional Dual Surface Over Identical IR; Zero Inline Colons!)
| Concept | Canonical English | Unicode Math | ASCII Dual |
|---|---|---|---|
| Quantifiers | `for every x in S, ...` / `for at least one x in S, ...` | `∀ x ∈ S, ...` / `∃ x ∈ S, ...` | `forall x in S, ...` / `exists x in S, ...` |
| Membership / Subset | `x is [not] in S` / `A is a subset of B` | `x ∈ S`, `x ∉ S`, `A ⊆ B` | `x in S`, `x not in S`, `A is a subset of B` |
| Comparisons | `is at most` / `is at least` / `is not` | `≤`, `≥`, `≠` | `<=`, `>=`, `!=` |
| Logic | `and` / `or` / `not` / `A implies B` / `A if and only if B` | `∧`, `∨`, `¬`, `⇒`, `⇔` | `and`, `or`, `not`, `=>`, `<=>` |
| Magnitude / Cardinality | `the absolute value of x` / `the number of items in S` | `\|x\|` / `\|S\|` | `\|x\|` / `\|S\|` |
| Property dot | `a's prop` / `the prop of a` | `a.prop` *(zero-whitespace)* | `a.prop` *(zero-whitespace)* |
| Numeric prefix mul | `3 * x` | `3x`, `3·x` | `3x`, `3 * x` |

- **Zero-Whitespace Member Dot Rule:** Interior `.` is property access iff `prev.end == tok.col` AND `after.col == tok.end` AND `after.kind == "WORD"` AND `prev` has `Thing` or `Record` type; longest-match property lookup supports multi-word properties (`i.due date`). Sentence-ending `.` and decimals (`3.14`) are untouched; `a . b` is refused.
- **No Arbitrary Implicit Variable Juxtaposition:** Only `NUMBER` immediately adjacent (zero whitespace) to `WORD` (not a unit suffix) or `(` emits `*` (`3x`, `2(a + b)`). Multi-variable multiplication requires `*` or `·`.
- **Single-Reading Brackets:** Mixing `∧`, `∨`, `⇒`, `⇔` without brackets is refused identically to mixing `and`/`or`.
- **Linter Style Policy:** `--lint --style mixed|english-only|ascii-only` (`english-only` flags math symbols and offers automatic rewrite hints).
- **LSP (`server.py`):** `\forall`, `\in`, `\le`, `\ge`, `\ne`, `\implies`, `\iff`, `\and`, `\or`, `\not`, `\subseteq` completions + plain-English hover glosses.

#### Concrete Runnable Example
```englishscript
EnglishScript 1.25.
Let scores be a list of 10, 20 and 30.
If |scores| ≥ 3 ∧ 20 ∈ scores ∧ 5 ≠ 6:
  In every case, (|scores| ≥ 3) ⇒ (|scores| > 0).
  Say "All checks pass."
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Mixed logic signs without brackets** (`Meaning`, `teach="and_or"`):
  `Put brackets around parts joined by "∧" and "∨" so there is only one way to group them.`
- **Adjacent nested magnitude bars `||x| - |y||` in value-prefix position** (`Meaning`, `teach="value_order"`):
  `Put brackets inside nested "|...|" bars, such as "|(|x| - |y|)|".`
- **C-style `||` between conditions & `==` remain refused:** `If 1 is 1 || 2 is 2:` (condition-combinator position) keeps its exact `test_linter.py:385` refusal (`"|"`, `"or"`); `==` keeps its `table_advice` (`compiler.py:10512`) refusal.
- **Spaced dot `a . b`:** `Write "a's b" (or "a.b" without spaces).`

#### Runtime & System 3 Behavior
- Single-IR guarantee: every math form lowers in the parser to the exact same `Expr` and `prover.py` node (`SCmp`, `SBool`, `SNot`, `SInColl`, `SCollLen`, `SAbs`, `SField`, `SQuant`) as its plain-English twin. Zero semantic drift!

---

### `1.26.0` — `C2`: System 1 Reusable Anchored Scales & `Assess`
**Modules:** `englishscript/_ai_syntax.py`, `englishscript/compiler.py`, `englishscript/models.py`, `englishscript/prover.py`
**Depends on:** `1.14.0` (`C1`).

#### Canonical Syntax (Zero New `KEYWORDS`)
```text
A | An <scale-name> is a scale from <lo> to <hi> where:
  <a1> means "<anchor description 1>".
  <a2> means "<anchor description 2>".
  ...

Assess <subject> on the <scale-name>
  and let [the] <name> [(number)] be the result.
```
- Between 2 and 10 anchor lines; anchors `<a1> < <a2> < ... < <am>` must be strictly increasing, with `<a1> == <lo>` and `<am> == <hi>`.

#### Concrete Runnable Example
```englishscript
EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".

Let ticket be "Production database is down.".
Assess ticket on the urgency scale and let score be the result.
In every case, score is between 0 and 100.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Fewer than 2 or more than 10 anchors** (`Meaning`):
  `A scale needs between 2 and 10 anchor points.`
- **Non-increasing or out-of-range anchors** (`Meaning`):
  `Anchor points in a scale must increase strictly from the lowest value (0) to the highest value (100).`
- **Degenerate judge output (`sum(p_i) <= 0` or NaN at runtime):** Raises recoverable `a bad reply` (never divides by zero!).
- **Privacy & Capabilities:** Protected `<subject>` refused (`Privacy`); counts as `judge` effect.

#### Runtime & System 3 Behavior
- Lowers to Jev `{"type": "score", "criteria": [...]}`. System 0 validates `sum(p_i) > 0` and computes exact `Fraction` expectation $\sum a_i p_i / \sum p_i$ guaranteed in `[lo, hi]`.
- Tagged `opinion` (`E5`); System 3 automatically injects `lo <= score <= hi` into `PathState` (`SimplexSolver`).

---

### `1.27.0` — `P7`: F# Compound Units of Measure & Dimensional Analysis
**Modules:** `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/prover.py`
**Depends on:** `1.0.0` `time` & multi-currency money.

#### Canonical Syntax (Zero New `KEYWORDS`)
```text
# Base unit of a measure (and nominal distinct measures):
A | An <unit> [(plural <plural>)] is a unit of <measure>.
A | An <derived-unit> [(plural <plural>)] is <scale> <base-unit-plural>.

# Compound derived measure names (clean articles + numerator products!):
A | An <compound-name> is <measure1> per <measure2> [per <measure3>]... .
A | An <compound-name> is square <measure>.
A | An <compound-name> is cubic <measure>.
A | An <compound-name> is <measure1> * <measure2>.

# Literals (both singular and plural, plus currency rates like $50 per hour) & display/conversion:
<number> <unit-singular-or-plural> [per <unit2>]...
<money-literal> per <unit>                    # e.g., $50 per hour
<measure-expr> in <unit-plural>               # exact dimensionless number in that unit
<measure-expr> shown in <unit-plural>         # formatted text "<num> <unit>"
```
*(In `0 metres`, `0` carries length dimension; bare `0` stays dimensionless `number` — comparing `distance > 0 metres` or `distance > 0`? Bare `0` is NOT silently coerced to metres, preventing hidden dimension slips!)*

#### Concrete Runnable Example
```englishscript
EnglishScript 1.27.
A gram is a unit of drug mass.
A milligram is 0.001 grams.
A body kilogram is a unit of body mass.
A metre is a unit of length.
A kilometre is 1,000 metres.
A speed is length per time.
An area is square length.

Let distance be 150 kilometres.
Let trip be 2 hours.
Let pace (speed) be distance / trip.
Say pace shown in kilometres per hour.
```
Prints `75 kilometres per hour`.

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Dimension mismatch in `+`, `-`, or comparisons** (`Kinds of value`):
  `You cannot add length and time directly.`
- **Non-literal or non-integer exponent on a dimensional value** (`Kinds of value`):
  `A measured quantity can only be raised to a fixed whole-number power (such as 2 or 3).`
- **Non-positive unit scale** (`Kinds of value`):
  `A unit scale must be greater than 0.`
- **Unit-vs-variable clash with `M1` prefix multiplication:** `10m` when both unit `m` and variable `m` exist → refused showing both readings (`10 metres` vs `10 * m`).
- **Affine limitation:** Linear units cover ratio scales only; affine calendar dates remain `date`.

#### Runtime & System 3 Behavior
- **Compile-Time Abelian Group:** Canonical sparse sorted tuple `tuple[tuple[str, int], ...]` (`number = ()`, `TIME_UNITS` unified as `(("time", 1),)`, currencies = `(("currency:USD", 1),)`, supporting compound rates like `USD per hour` and numerator products like `force * length`). `*` adds exponents, `/` subtracts exponents, fixed whole powers scale exponents, `50% of <measure>` preserves dimension, and built-in `total`/`average`/`larger`/`smaller`/`clamped` are dimension-polymorphic.
- **Zero Runtime Overhead:** 100% erased to exact `Fraction` in canonical base units; `SimplexSolver` proves unit invariants natively out of the box!

---

### `1.28.0` — `E7`: Defaults & Exceptions (Closed 4-Tier Catala `Policy` Blocks)
**Modules:** `englishscript/_policy_syntax.py`, `englishscript/compiler.py`, `englishscript/prover.py`, `englishscript/lexer.py`
**Depends on:** `1.13.0` (`E2`), `solver.py` (`SimplexSolver`).

#### Canonical Syntax (Zero New `KEYWORDS`)
```text
Policy for the <value-name> (<return-type>) [<prep> a | an <role> [(<type>)]]...:
  [Refuse when <standard-condition> [because "<reason>"].]
  [However, if <cond>, the answer is <expr>.]
  [If <cond>, the answer is <expr>.]
  [Unless <cond>, the answer is <expr>.]
  Normally, the answer is <default-expr>.
```
Also supports `Policy for whether <predicate-name> [<roles>]:` (return type `yes or no`).
Invocation matches worked-out values (`the <value-name> of ...`) and integrates directly with `E2` (`Explain why verdict is ...`).

#### Concrete Runnable Example
```englishscript
EnglishScript 1.28.
An expense has an amount (USD), a remaining allowance (USD) and a region (text).

Policy for the approval needed (yes or no) of an expense:
  Refuse when the expense's amount is more than the expense's remaining allowance.
  However, if the expense's region is "international", the answer is yes.
  If the expense's amount is less than $50, the answer is no.
  Normally, the answer is yes.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Same-tier overlapping Tier-2 (`However,`) or Tier-3 (`If`/`Unless`) rules with differing answers (Fail-Closed `SimplexSolver` check!)** (`Policy`, `teach="policy"`):
  Two Tier-3 `If` rules `amount < $50 -> no` and `region is "travel" -> yes` →
  `Two rules in this policy disagree when the expense's amount is $25 and the expense's region is "travel": line 6 gives no, while line 7 gives yes. Promote one with "However," or narrow their conditions so they cannot both hold.`
  *(Multiple Tier-1 `Refuse when` clauses are exempt from disjointness — overlapping refusals simply refuse consistently!)*
- **Missing or duplicate `Normally,` default** (`Policy`):
  `A Policy block needs exactly one "Normally, the answer is ..." rule so every case has one default answer.`
- **Side effects / AI inside `Policy`** (`Policy`):
  Refused (policies are pure and closed to their defining block).
- **Runtime `Refuse when` trigger:** Raises recoverable `a forbidden policy action`.

#### Runtime & System 3 Behavior
- **Closed 4-Tier Priority Order:** (1) `Refuse when` > (2) `However,` > (3) `If`/`Unless` > (4) `Normally,`.
- Pairwise disjointness check runs via `SimplexSolver` on every pair of same-tier Tier-2 or Tier-3 rules whose outputs are not provably equal; `"I can't tell"` is fail-closed (requires explicit tier promotion or disjoint guard).
- System 3 reasons over closed `Policy` blocks identically to `Depending on`.

---

### `1.29.0` — `G14`: Modal `Imagined<T>` vs. `Real` World Isolation (`Imagine ...:`)
**Modules:** `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/prover.py`
**Depends on:** `1.3.0` (`P2`), `1.9.0` (`E5`), `1.12.0` (`E1`).

#### Canonical Syntax (Zero New `KEYWORDS`)
```text
# Concise canonical form:
Imagine [a | an] <name> (<inert-value-type>):
  <hypothetical sentences ending with The answer is ...>

# Readable long synonym (also accepted):
In an imaginary world[, giving (<inert-value-type>) and let [the] <name> be the result]:
  <hypothetical sentences>

# Explicit projection / adaptation boundary back into reality:
Adapt <imagined-value> to reality using <pure-or-Find-expr> and let [the] <real-name> be the result.
```
Values escaping `Imagine` / `In an imaginary world` (and `Suppose, giving (<T>)` from `E1`) carry static modal type `(imagined <T>)`.

#### Concrete Runnable Example
```englishscript
EnglishScript 1.29.
A budget plan is a record with:
  a spend (USD).

Imagine ideal (budget plan):
  The answer is a budget plan whose spend is $500.

Adapt ideal to reality using (a budget plan whose spend is the smaller of ideal's spend and $300)
  and let actual be the result.
Say actual's spend.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Passing an `imagined` value to a real-world mutation or authority block** (`Evidence`, `teach="evidence"`):
  `An imagined budget plan cannot be stored in real state or used to grant real authority. Adapt it to reality first.`
- **Returning a live mutable `Thing` (directly or nested inside a `Record`/`List`/`Set`/`Map`/`ChoiceSet`!)** (`Evidence`):
  Recursive inert-type check rejects any live `Thing` at any nesting depth →
  `Only inert values (numbers, money, text, records, choices, or collections of them without live things) may leave an imaginary world.`
- **Disallowed external or host-side effects inside `Imagine`** (`Meaning`):
  Sealed Koka handler blocks `web`, `files`, `Send`, `Wait`, `Meanwhile:`, `End the program.`, `Install`, `Record that ... owes`, real `E9` delegations, and `page`/DOM/canvas/`Remember` mutations.

#### Runtime & System 3 Behavior
- Snapshots reversible `World` registries (`World._snapshot()`, keeping `F4`'s monotonic external-spend ledger strictly outside `_snapshot()`), installs a sealed Koka effect frame, rolls back unconditionally on exit, and stamps the returned inert value with static modal tag `imagined = True` (100% decidable compile-time firewall; zero runtime overhead).
- `Adapt` clears `imagined = False`, **preserves `P11` `protected` and `E5` `opinion`**, and records the adaptation boundary in `GuaranteeCertificate.conditional`.
- System 3 guarantees unconditionally that no `imagined` payment, entity, or authorization ever enters real state.

---

### `1.30.0` — `G5`: Artificial Immune System (`--challenge` 3-Stage Engine)
**Modules:** `englishscript/eval_challenge.py`, `englishscript/prover.py`, `englishscript/__main__.py`
**Depends on:** `1.4.0` (`E9`), `1.8.0` (`S13`), `1.23.0` (`F13`).

#### Canonical Syntax & CLI Interface (Zero New Language Syntax)
```text
python -m englishscript service.english --challenge [--actor <kind>] [--runs 500] [--max-depth 12] [--seed 0] [--red-team --model <spec>] [--write-case exploit.jsonl]
```

#### Concrete Runnable Example
Runs against any program with `In every case`, `provably`, `P6` lifecycles, `P11` privacy, or `E9` authority rules:
1. **Stage 1 (Static Proof Elimination):** Marks goals proved unreachable by `prover.py` / SPARK as `[proved immune]`, and reports any single-verb static counterexample immediately.
2. **Stage 2 (Stateful `SplitMix64` QuickCheck Fuzzing):** Generates randomized multi-step call sequences over all verbs callable by `--actor` (including negative edge values, same-kind aliasing, `Try:` recovery, and deterministic `Strands` interleavings), shrinking any rule violation to its minimal reproducible step sequence!
3. **Stage 3 (Opt-In `--red-team --model <spec>`):** Feeds the `F13` surface and unproved goals to System 2 to suggest multi-step business-logic exploits, executes every proposed attack inside an isolated `World._snapshot()`, and reports ONLY attacks verified to break a rule at runtime (zero LLM false positives!).

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Zero-rule program:** `This program has no rules, promises, or authority policies to challenge.`
- **Honest Output Labeling:** Always distinguishes `[proved immune]` (Stage 1) from `[survived 500 challenge runs — not universally proved]` (Stage 2/3). Exits non-zero if any exploit is found.

#### Runtime & System 3 Behavior
- Pure analysis tool; every candidate exploit executes inside `World._snapshot()` with rollback and deterministic `SplitMix64` seeding.

---

### `1.31.0` — `M6`: Optimization as Mathematical Programming (`Find x, y ∈ ℕ₀ ... Maximize/Minimize`)
**Modules:** `englishscript/_math_syntax.py`, `englishscript/compiler.py`, `englishscript/solver.py`, `englishscript/prover.py`
**Depends on:** `1.10.0` (`P4`), `1.25.0` (`M1`). *(Unifies directly into `P4`'s `Find` construct and introduces `ℕ`, `ℕ₀`, `ℤ`, `ℚ` / `Nat`, `Nat0`, `Int`, `Rat` domain shorthands cleanly before `M2` expands them to `ℝ` and intervals!)*

#### Canonical Syntax (Zero New `KEYWORDS`; Unified With `P4`!)
Multi-variable mathematical programming surface extending `P4`'s `Find`:
```text
Find <v1> [, <v2>]... ∈ <domain> [and <v3> ∈ <domain2>]... where:
  <Linear inequalities / equalities>.
Maximize <linear-expr>.     # or: Minimize <linear-expr>.
If none exists:
  <sentences>
```
Plain-English dual also supported: `Find whole numbers x and y at least 0 where: ... Maximize 50 * x + 40 * y.`.
ASCII math dual: `Find x, y in Nat0 where: ...`.

#### Concrete Runnable Example
```englishscript
EnglishScript 1.31.
Find x, y ∈ ℕ₀ where:
  3x + 2y ≤ 120.
  2x + 4y ≤ 160.
Maximize 50x + 40y.
If none exists:
  Fail because "No feasible production plan.".
In every case, 3x + 2y ≤ 120.
Say "x = {x}, y = {y}."
```
Prints `x = 20, y = 30.` (exact `Fraction` optimal objective `2,200`).

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Strict inequalities (`<`, `>`, `!=`) on continuous decision variables under `Maximize`/`Minimize`** (`Meaning`):
  `Strict inequalities ("<", ">", "≠") on continuous decision values cannot achieve a maximum or minimum; use "≤" or "≥" (or restrict the values to whole numbers).`
- **Unbounded objective at runtime:** Raises recoverable `an unbounded optimization`.
- **Missing `If none exists:`:** Refused at compile time for multi-variable `Find` unless System 3 statically proves feasibility (`Add an "If none exists:" block in case no values satisfy all constraints.`).
- **Nonlinear objective or constraint:** Refused clearly (`"Maximize" / "Minimize" works on linear combinations of the decision values.`).
- **Pivot or node budget exceeded (`MAX_PIVOTS = 50_000`, `MAX_BB_NODES = 10_000`):** Raises recoverable `a search limit`.

#### Runtime & System 3 Behavior
- `solver.solve_lp_mip` implements exact rational **Phase I + Phase II Simplex with Bland's anti-cycling rule** + **Branch-and-Bound with incumbent pruning** for `ℕ`/`ℕ₀`/`ℤ` variables (100% pure Python / Pyodide native, deterministic pivot & node budgets).
- **System 3:** Every `where:` constraint is injected into `PathState` after `Find` succeeds, so downstream `In every case` proofs over `x`, `y` hold immediately!

---

### `1.32.0` — `F4`: Resource-Aware Programming & Economic Correctness (`Within an allowance of`)
**Modules:** `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/models.py`, `englishscript/prover.py`
**Depends on:** `1.3.0` (`P2`), `1.0.0` `USD` exact `Fraction`.

#### Canonical Syntax (Zero New `KEYWORDS`)
```text
An allowance called <Name> has a limit of <USD-amount>.

Within an allowance of <USD-amount> [from <Name>]:
  <sentences>

# Catching exhaustion with standard 1.0 Try:
Try:
  Within an allowance of <USD-amount> [from <Name>]:
    <sentences>
If that fails because of an exhausted allowance:
  <sentences>
```
Querying remaining budget: `<Name>'s remaining allowance` (`USD`).

#### Concrete Runnable Example
```englishscript
EnglishScript 1.32.
An allowance called Monthly AI has a limit of $5.00.

Try:
  Within an allowance of $0.05 from Monthly AI:
    Judge "Is this urgent?" about "Server offline" and let p (percent) be the chance.
    Say p.
If that fails because of an exhausted allowance:
  Say "Routed to human queue."
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Negative allowance limit** (`Kinds of value`):
  `An allowance limit cannot be less than $0.`
- **Child allowance exceeds parent allowance (static when literals)** (`Promises`):
  `This inner allowance ($10.00) exceeds the enclosing allowance ($5.00).`
- **Runtime insufficient pre-call escrow:** Raises recoverable `an exhausted allowance` **before** calling the external model API!

#### Runtime & System 3 Behavior
- **Pre-Call Worst-Case Escrow + Snapshot-Immune External Spend Ledger:** Each listener declares `(worst_case_call_cost, actual_call_cost)` in exact `Fraction` USD (with safe default pricing table in `models.py`). Before invoking `judge`/`model`, System 0 atomically reserves `worst_case_call_cost` from every active allowance on the per-strand stack (failing with `an exhausted allowance` before sending any network call if any active allowance would drop below `$0`), then refunds `worst_case_call_cost - actual_call_cost` when the reply returns. **Crucial Soundness Rule:** Actual external API spend lives in a monotonic ledger **outside `World._snapshot()`** so a failed `Try:` retry NEVER rolls back real money already spent on an external API call!
- **System 3:** Proves `remaining allowance >= $0` and `total spent <= limit` via `SimplexSolver`!

---

### `1.33.0` — `W1`: Declarative Web Routing (`At "/": ...`)
**Modules:** `englishscript/libraries/_web_syntax.py`, `englishscript/libraries/page.py`, `englishscript/compiler.py`, `englishscript/prover.py`
**Depends on:** `1.0.0` `page` library, `1.21.0` (`W4`).

#### Canonical Syntax (Zero New `KEYWORDS`)
Active when `Use the page library.` is loaded:
```text
At "<route-pattern>"[, when <guard-condition>]:
  <sentences (e.g., Show <Panel>. Title the page "...".)>

At any other path:
  <sentences>
```
- `<route-pattern>` supports typed path parameters `{name (text)}` and `{id (whole number)}` (e.g., `At "/orders/{order id (whole number)}":`).
- `Show <panel>.` (only inside `At` blocks, resolved before `BORROWED["show"]`) displays `<panel>` and hides all sibling view panels declared across other `At` blocks.
- **Path Normalization Rule (Unified with `W2`):** Internal link targets `"/docs"` and `"#/docs"` normalize to the identical canonical path `"/docs"` for both hash/history routing and dead-link checking!

#### Concrete Runnable Example
```englishscript
EnglishScript 1.33.
Use the page library.
There is a panel called Home View.
There is a panel called Order View.
There is a panel called Missing View.
There is a note called Order Heading whose panel is Order View.

At "/":
  Show Home View.
  Title the page "Home".

At "/orders/{order id (whole number)}":
  Show Order View.
  Set Order Heading's wording to "Order #{order id}".
  Title the page "Order #{order id}".

At any other path:
  Show Missing View.
  Title the page "Not found".
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Duplicate or overlapping route pattern** (`Meaning`):
  `Two "At" routes match the same path shape: "/orders/{a}" (line 8) and "/orders/{b}" (line 14).`
- **Dead internal link warning (`--lint` / compile warning):**
  `Link target "/ordrs" does not match any "At" route in this program.`
- **Unsupported parameter type in route** (`Kinds of value`):
  `A path parameter in "At" must be (text) or (whole number).`

#### Runtime & System 3 Behavior
- Compiles into a deterministic route table hooked onto `page.py`'s `router` (`Go to "/orders/42".` matches cleanly; non-whole segments like `"/orders/abc"` fall through to `At any other path:`).
- **System 3:** Route guards (`, when <cond>`) enter `PathState` on the route body, proving guarded views (such as `Admin View`) are never shown when `<cond>` is false.

---

### `1.34.0` — `I11`: Deterministic-First Semantic Fallbacks & Method-of-Origin Provenance
**Modules:** `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/prover.py`
**Depends on:** `1.9.0` (`E5`).

#### Canonical Syntax (Zero New `KEYWORDS`; Zero `FILLERS`/`BORROWED` Collision!)
Reuses existing `1.0.0` deterministic reading (`<source-text> as a | an <target-type>`, automatically tagged `origin = "exact_read"` at `$0` cost) paired with explicit model fallback and user confirmation:
```text
Let [the] <name> be <source-text> as a | an <target-type>.
Interpret <source-text> as a | an <target-type> using a model and let [the] <name> be the result.
Interpret <source-text> as a | an <target-type> using a model and set <name> to the result.
Confirm <name> with the user.

# Provenance conditions (zero banned words!):
<name> was read directly
<name> was inferred
<name> was confirmed
```
*(In `Interpret ... as a <T> using a model`, output type is inferred automatically as `(<T>, if any)`! Uses `read directly` / `inferred` / `confirmed`, never banned word `parsed`!)*

#### Concrete Runnable Example
```englishscript
EnglishScript 1.34.
Let raw be "2026-05-14".
Let chosen be raw as a date.
If chosen is nothing:
  Interpret raw as a date using a model and set chosen to the result.
If chosen is not nothing and chosen was inferred:
  Confirm chosen with the user.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Unconfirmed inferred value passed to a confirmed-only rule/sink** (`Evidence`):
  `In every case, no booking uses an unconfirmed inferred date.` violated →
  `Here "chosen" may have been inferred by a model without user confirmation.`
- **Privacy & Capabilities:** `Interpret ... using a model` counts as `model` effect and refuses `protected` `<source-text>`; `raw as a date` is pure System 0 (`$0`, zero model calls!).

#### Runtime & System 3 Behavior
- Tracks 4-state provenance `origin ∈ {"exact_read", "rule_derived", "model_inferred", "user_confirmed"}` alongside `E5` integrity.
- **System 3:** Encodes `origin` in `PathState.domains`, proving confirmation gates statically (`chosen was inferred` excluded after `Confirm chosen with the user.` or along the `raw as a date` non-`nothing` branch).

---

### `1.35.0` — `M2`: Mathematical Domain & Interval Refinement Types (`ℕ`, `ℕ₀`, `ℤ`, `ℚ`, `ℝ`, `ℝ≥0`, `[a, b]`)
**Modules:** `englishscript/lexer.py`, `englishscript/_math_syntax.py`, `englishscript/compiler.py`, `englishscript/prover.py`
**Depends on:** `1.24.0` (`M0`), `1.25.0` (`M1`), `1.31.0` (`M6`), `1.0.0` Constrained Value Types.

#### Canonical Syntax (Zero New `KEYWORDS`; Clean No-Double-Paren Form!)
Accepted inside type parentheses `(...)`, inline domain annotations (`Let x in (0, 1) be 0.5.` / `Let x ∈ (0, 1) be 0.5.`), and top-level domain declarations (`A | An <name> belongs to <domain>.` / `A | An <name> is <domain>.`):
- **Set Symbols (+ ASCII Duals):**
  - `ℕ` / `Nat` → whole number `>= 1`
  - `ℕ₀` / `Nat0` → whole number `>= 0`
  - `ℤ` / `Int` → any whole number
  - `ℚ` / `Rat` → exact rational `number`
  - `ℝ` / `Real` → approximate `real` (`M0`)
  - `ℝ≥0` / `Real>=0` → `real >= 0`
- **Continuous Interval Types:** `[a, b]`, `(a, b]`, `[a, b)`, `(a, b)` where `a` or `b` may be `-∞`/`-infinity` or `∞`/`infinity`; base type inferred from endpoints (`[0%, 100%]` → `percent`, `[$0, $1000]` → `USD`, `[0, 1]` → exact `number`, `[0, 1] in ℝ` → `real`).
- *(Discrete whole-number ranges in `M5` use `a..b` and `a..<b`, keeping `[a, b]` unambiguous as continuous interval types/values!)*

#### Concrete Runnable Example
```englishscript
EnglishScript 1.35.
A stock count is ℕ₀.
A unit ratio belongs to [0, 1].
A product has a price (USD) and a stock (ℕ).

Let r (unit ratio) be 0.25.
Let open rate in (0, 1) be 0.5.
In every case, r is at least 0 and r is at most 1.
In every case, open rate is more than 0 and open rate is less than 1.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Empty interval** (`Kinds of value`):
  `[10, 5]` or `(5, 5)` → `The range (5, 5) contains no values.`
- **Exactness Firewall (`M0`) on money + `ℝ≥0`:**
  `A customer's balance belongs to ℝ≥0.` when `balance` is `USD` →
  `"balance" is exact USD, not an approximate real number. Write "belongs to [$0, ∞)" or "is at least $0".`
- **Literal outside domain:** `Let n (ℕ) be 0.` → refused at compile time (`0 does not meet the rule for ℕ (must be at least 1).`).

#### Runtime & System 3 Behavior
- Lowers 100% directly onto `1.0.0` Constrained Value Types (`_combine_interval`, `SRefinementCheck`) with zero extra runtime classes! `lexer.py:_paren_depth` balances `(`/`[` against `)`/`]` so half-open intervals `(a, b]` and `[a, b)` lex cleanly across lines. `prover.py` assumes exact bounds and `is_whole` automatically.

---

### `1.36.0` — `C3`: System 1 `Compare` (Swap-Debiased) & Exact-Permutation `Rank`
**Modules:** `englishscript/_ai_syntax.py`, `englishscript/compiler.py`, `englishscript/models.py`, `englishscript/prover.py`
**Depends on:** `1.14.0` (`C1`), `1.26.0` (`C2`).

#### Canonical Syntax (Zero New `KEYWORDS`; Unified Margin & Inferred Output Types!)
```text
Compare <itemA> and <itemB>
  by <criterion-text>
  [with a margin of at least <margin-percent>]
  and let [the] <winner> be the result
  [and [let] [the] <conf> [(percent)] be the likelihood].

Rank <list-expr>
  by <criterion-text>
  and let [the] <ordered> be the result.
```
*(Output type inferred automatically: `<T>, if any` when a margin is given, `<T>` otherwise; `list of <T>` for `Rank`. Also accepts `be the verdict` as an alias for `be the result`.)*

#### Concrete Runnable Example
```englishscript
EnglishScript 1.36.
Let drafts be a list of "Short clear reply." and "Long vague reply.".
Rank drafts by "clarity and directness" and let ordered be the result.
In every case, the number of items in ordered is the number of items in drafts.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Mismatched types in `Compare`** (`Kinds of value`):
  `Both values in "Compare" must have the same type.`
- **Non-list in `Rank`** (`Kinds of value`):
  `"Rank" expects a list of items.`
- **Privacy & Capabilities:** Protected subjects refused (`Privacy`); counts as `judge` effect.

#### Runtime & System 3 Behavior
- **Swap-Debiased `Compare`:** Issues BOTH `(A, B)` and `(B, A)` in a single batched `judges()` call, averages $p(A) = \frac{1}{2}(p_1(\text{first}) + p_2(\text{second}))$, and picks the deterministic winner (or `nothing` when `with a margin of at least <margin>` and `|p(A) - p(B)| < margin`).
- **Exact-Permutation `Rank`:** Never lets a model rewrite items! Assigns 1-based slot IDs `1..N`. For $N \le 8$, uses batched pairwise/score Jev calls; for $N > 8$, uses per-item calibrated score + stable sort (breaking ties by original index). Reconstructs the output list strictly from original object references — guaranteeing exact bijection!
- **System 3:** For `Compare(A, B)`, knows `winner is A or winner is B` (or `nothing` if margin given). For `Rank(L)`, proves `len(ordered) == len(L)` and every element of `ordered` belongs to `L`.

---

### `1.37.0` — `E12`: Semantic Version Control (`--diff` & `Compared with "<file>":`)
**Modules:** `englishscript/describe.py`, `englishscript/compiler.py`, `englishscript/prover.py`, `englishscript/__main__.py`
**Depends on:** `1.8.0` (`S13`), `1.6.0` (`E15`).

#### Canonical Syntax & CLI Interface (Zero New `KEYWORDS`)
1. **CLI Behavioral Diff:**
   ```text
   python -m englishscript --diff old.english new.english [--samples 500] [--seed 0] [--json]
   ```
2. **Declarative Cross-Version Compatibility Block (top-level):**
   ```text
   Compared with "<old-file-path>":
     For every <arg1> [(<type1>)] [and <arg2> [(<type2>)]],
       the new <workout-name> <roles> <comparison> the previous <workout-name> <roles>.
   ```

#### Concrete Runnable Example
```englishscript
EnglishScript 1.37.
# In pricing_v2.english:
To work out the discount (USD) of an order (USD):
  This value works only when the order is at least $0.
  The answer is 15% of the order.

Compared with "pricing_v1.english":
  For every order (USD),
    the new discount of the order is at least the previous discount of the order.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Path traversal or cyclic `Compared with` reference** (`Vocabulary`):
  Refuses `..` escapes outside the project folder and detects cycles (`A` compared with `B` compared with `A`).
- **Behavioral regression witness found** (`Promises`):
  `Compared with "pricing_v1.english", the new discount is smaller when the order is $50 (was $5.00, now $0.00).`
- **Signature mismatch between versions:**
  `In "pricing_v1.english", "discount" takes different roles than in this file, so they cannot be compared automatically.`
- **Stateful / external-effect verb in `Compared with`:**
  `"Compared with" proves pure worked-out values and "changes nothing" verbs.`

#### Runtime & System 3 Behavior
- **2-Run Symbolic Product Program:** Compiles both versions, aligns matching pure worked-out values/verbs, pairs symbolic paths $(p_{\text{old}}, p_{\text{new}})$ (pruning UNSAT path intersections early via `SimplexSolver`), checks `new != old` or the `Compared with` inequality, and re-runs `old`'s promises on `new` to report broken vs. preserved guarantees!
- **QuickCheck Fallback (`S13`):** Whenever the pair exceeds `prover.py`'s linear fragment, runs 500 seeded `SplitMix64` differential tests and explicitly labels the result as empirical (`tested across 500 cases, not universally proved`).

---

### `1.38.0` — `F12`: Exact Rational Interval Arithmetic (`from $8,000 to $12,000` + Dependency Elimination)
**Modules:** `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/solver.py`, `englishscript/prover.py`
**Depends on:** `1.10.0` (`solver.py`), `1.24.0` (`M0`).

#### Canonical Syntax (Zero New `KEYWORDS`; Zero Collision With `PREPOSITIONS["to"]`!)
```text
Let <name> be from <lo> to <hi>.                     # e.g., from $8,000 to $12,000
Let <name> be [<lo>, <hi>].                          # optional math dual (M1/M2)
Let <name> (interval of <numeric-or-currency>) be from <lo> to <hi>.

# Unambiguous modal interval comparisons:
<interval> is always more than <v>                   # lo > v
<interval> is always at least <v>                    # lo >= v
<interval> is always less than <v>                   # hi < v
<interval> is always at most <v>                     # hi <= v
<interval> is never negative                         # lo >= 0
<interval> could be less than <v>                    # lo < v
<interval> could be more than <v>                    # hi > v
<interval> could be at most <v>                      # lo <= v
<interval> could be at least <v>                     # hi >= v
```
Property accessors: `<interval>'s low`, `<interval>'s high`.

#### Concrete Runnable Example
```englishscript
EnglishScript 1.38.
Let renovation be from $8,000 to $12,000.
Let furniture be from $2,000 to $3,000.
Let budget be $16,000.
Let remaining be budget - renovation - furniture.

In every case, remaining is always more than $0.
If remaining could be less than $2,000:
  Say "Request firmer quotes."
```
`remaining` equals `from $1,000 to $6,000`; `In every case` holds; prints `Request firmer quotes.`.

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Inverted literal range** (`Kinds of value`):
  `Let x be from $12,000 to $8,000.` → `The lower end ($12,000) cannot be greater than the upper end ($8,000).`
- **Ambiguous bare comparison on an interval** (`Meaning`):
  `If remaining is less than $2,000:` →
  `"remaining" is a range of possible values, so "is less than" is ambiguous. Write "is always less than" or "could be less than".`
- **Division by an interval containing zero:** Raises recoverable `a division by zero` (and flagged by System 3!).

#### Runtime & System 3 Behavior
- `IntervalValue(lo: Fraction, hi: Fraction, sym_coeffs: dict[int, Fraction], var_bounds: dict[int, tuple[Fraction, Fraction]])`: Exact rational outward bounds with zero float drift. Each created interval gets a **unique monotonic integer ID** (NEVER variable name strings, preventing reassignment/aliasing corruption!), and nonlinear `*`/`/` of two intervals resets `sym_coeffs` to a fresh ID over the outward product/quotient bounds. Linear combinations (`x - x`, `price - 10% of price`) evaluate via `solver.tight_interval_bounds`, eliminating classic interval dependency blow-up (`x - x == from $0 to $0`!).
- **System 3:** Models each source interval as a symbolic variable bounded by `lo <= v <= hi` in `SimplexSolver`, proving exact dependency-free inequalities!

---

### `1.39.0` — `I9`: AI-Guided Exact Search Acceleration (Soundness-Preserving Branch Ordering)
**Modules:** `englishscript/compiler.py`, `englishscript/solver.py`, `englishscript/models.py`
**Depends on:** `1.10.0` (`P4`), `1.31.0` (`M6`), `1.32.0` (`F4`).

#### Canonical Syntax (Zero New `KEYWORDS`)
Optional trailing clause on any `Find ... where:` block:
```text
Find <decision-vars> where:
  <Hard constraints>
[Maximize <expr>. | Minimize <expr>. | Prefer: ...]
Guided by a judge estimating <guidance-text>,
  using at most <K> judge calls.
If none exists:
  <sentences>
```
`<K>` is a compile-time positive whole number (`1 <= K <= 200`).

#### Concrete Runnable Example
```englishscript
EnglishScript 1.39.
Find x, y ∈ ℕ₀ where:
  x + y ≤ 10.
  2x + y ≤ 14.
Maximize 3x + 2y.
Guided by a judge estimating "which branch yields higher balanced utilization",
  using at most 10 judge calls.
If none exists:
  Fail because "No solution.".
Say "{x}, {y}."
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Missing call cap** (`Meaning`):
  `"Guided by a judge" needs "using at most <N> judge calls." so search guidance stays within a fixed call cap.`
- **Protected data inside guidance** (`Privacy`):
  Refused by `P11` SPARK privacy check; counts as `judge` effect.

#### Runtime & System 3 Behavior
- **Strict Permutation Soundness Firewall:** `branch_scorer` in `solver.solve_model` ONLY reorders candidate branches at shallow search depth (`depth <= 4`); `solver.py` **validates that the returned list is an exact permutation of the input candidates** (`len(out) == len(inp)` and same multiset — never dropping, duplicating, or inventing candidates, silently falling back to deterministic System 0 order if malformed or once `K` calls are used or when no judge is attached).
- **Deterministic Replay:** Heuristic scores are cached by canonical partial-state signature and recorded in `Transcript`.
- **System 3 / Guarantee Certificate (`E15`):** Solution validity remains **Unconditional** (`AI guidance affected branch ordering only; every constraint holds exactly.`).

---

### `1.40.0` — `G3`: Core Executable Constitutions (Frozen OCap Root + Non-Weakening `C' ∧ ¬C`)
**Modules:** `englishscript/_policy_syntax.py`, `englishscript/compiler.py`, `englishscript/pgre.py`, `englishscript/prover.py`
**Depends on:** `1.1.0` (`P11`), `1.3.0` (`P2`), `1.4.0` (`E9`), `1.37.0` (`E12`).

#### Canonical Syntax (Zero New `KEYWORDS`)
1. **Frozen Root Chapter Declaration** (must appear before any other chapter is used; parsed before `1.0.0`'s `as <alias>` because `"the"` is never a valid alias!):
   ```text
   Use the <plain-words-name> chapter as the constitution [pinned to "<sha256>"].
   ```
   *(Chapter names follow `RULES["chapter"]`: plain words of letters separated by spaces — e.g., `Use the safety rules chapter as the constitution.` loads `safety_rules.english`.)*
   Inside `safety_rules.english` (multiple `This chapter ...` header sentences are allowed at the top of a chapter; constitutional authority rules use deferred symbolic matching against verbs declared by the importing program or shared by the constitution):
   ```text
   This chapter is a constitution.
   # May contain: E9 authority rules (Only ... may / Nobody may / No model may), P11 privacy/non-disclosure laws,
   # P6 lifecycle prohibitions, provably invariants, and capability ceilings.
   ```
2. **Non-Weakening Amendment Verification (CLI & API):**
   ```text
   python -m englishscript --check-amendment old_constitution.english new_constitution.english
   ```

#### Concrete Runnable Example
```englishscript
# safety_rules.english
EnglishScript 1.40.
This chapter is a constitution.
An authorized actor has a label (text).
Only an authorized actor may transfer money.
No model may approve a refund.
```
```englishscript
# app.english
EnglishScript 1.40.
Use the safety rules chapter as the constitution.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Chapter attempting to override or weaken a constitutional law** (`Authority`):
  `Chapter "plugin" breaks the constitution rule on line 4 ("No model may approve a refund.").`
- **Hash mismatch on `pinned to`** (`Authority`):
  `Constitution "safety_rules" has digest "sha256:...", which does not match pinned "sha256:...".`
- **Weakening amendment (`C' ∧ ¬C` satisfiable or `unknown` — fail-closed!)** (`Promises`):
  `The proposed amendment weakens the constitution: when amount is $500, the old rule on line 4 forbids it while the new constitution allows it.`
- **Capability amplification by an imported chapter:** Statically rejected via `P2` + `E9` attenuation mask (an extension chapter can never claim effects absent from its installer's capability set).

#### Runtime & System 3 Behavior
- `Unit.is_constitution = True` marks constitutional laws non-overridable across all chapters; `pgre.check_constitution_non_weakening` checks $C' \land \neg C$ UNSAT across linear, discrete, authority, and privacy clauses (fail-closed on `unknown`).

---

### `1.41.0` — `PGRE-1`: PGRE Phase 1 — Level-1 Pure-Linear Proof-Gated Hot Swapping
**Modules:** `englishscript/pgre.py`, `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/prover.py`, `englishscript/models.py`
**Depends on:** `1.19.0` (`I10`), `1.40.0` (`G3`).

#### Canonical Syntax (Zero New `KEYWORDS`; Inferred Output Type + `these lines:`!)
1. **Opt-in Rewritable Pure Verb / Worked-Out Value** (head declaration):
   ```text
   This verb may be rewritten.
   This value may be rewritten.
   ```
   Requires: `This verb changes nothing.`, `This verb produces no external effects.`, and `This verb never fails.` (Level-1 pure total contract!).
2. **Verify, Install, and Restore (5-Stage Proof-Carrying Code Lattice):**
   ```text
   Verify <candidate-source-text> as a rewrite of <verb-name>
     and let [the] <impl> be the result
     [and [let] [the] <report> be the report].

   Install <impl>.
   Restore <verb-name> to revision <N>.
   ```
   *(Output types inferred automatically: `<impl>` is `(verified implementation of <verb-name>, if any)` and `<report>` is `text`!)*
   Query current revision number: `the active revision of <verb-name>` (`number`).

#### Concrete Runnable Example (Live Discount Mutation Lab — MVE #1)
```englishscript
EnglishScript 1.41.
To calculate the discount for a purchase (USD), giving (USD):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.

Let candidate be these lines:
  "If the purchase is at least $500:"
  "  The answer is 20% of the purchase."
  "The answer is 5% of the purchase."

Verify candidate as a rewrite of calculate the discount
  and let verified be the result
  and let notes be the report.
If verified is not nothing:
  Install verified.
Otherwise:
  Say notes.
Calculate the discount for $600 and let cut be the result.
Say cut.
```
Prints `$120.00` (and rejects `"The answer is 30% of the purchase."` with `When the purchase is $1, the answer is $0.30.`).

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Marking a stateful or effectful verb as rewritable in Level-1** (`Policy`):
  `"This verb may be rewritten." requires "This verb changes nothing.", "This verb produces no external effects.", and "This verb never fails.".`
- **Attempting to `Install` raw text or another verb's verified implementation** (`Kinds of value`):
  `"Install" requires a verified implementation of the same verb, not plain text.`
- **Fail-closed verification gate:** Compiles candidate in a **fresh isolated `Compiler()`** and rejects on ANY compile error, effect violation, privacy violation, `Release ... as public` declassification (candidates may NEVER introduce unaudited declassifications!), `[fails]` proof, OR `[unknown]` proof (`_CantTell`, loop without decreasing variant, nonlinear product, `MAX_PATHS` exhaustion) — returning `nothing` + plain-English `report` (never crashing the live service!).
- **Restoring nonexistent revision at runtime:** Raises recoverable `a bad number`.

#### Runtime & System 3 Behavior
- **Zero Overhead on Immutable Verbs:** Ordinary verbs keep direct `proc.body` calls; only `mutable == True` verbs dispatch through `World.revisions[slot_id]` (`VerbSlot`).
- **Unconditional Atomic Quiescent Swap & Snapshot/Replay:** `Install` stages `world.pending_swaps[slot_id] = rev_id`, committed **unconditionally** at every quiescent turn boundary (`World.settle()`, NOT gated by `if world.settlers or world.keepers:`) with `world.code_epoch += 1` and a `Transcript` `"code_swap"` entry (supported in `Transcript._entry`) for bit-exact historical replay. Both `active_rev` and `pending_swaps` are snapshotted in `World._snapshot()`.
- **Zero Caller Re-Proofs Required:** Because `prover.py` verifies callers modularly against `SealedContract`, every caller proof remains 100% sound under every admitted rewrite!

---

### `1.42.0` — `C8`: Semantic Types (`must` Hard Invariants vs. `should` Soft Quality Goals)
**Modules:** `englishscript/_ai_syntax.py`, `englishscript/compiler.py`, `englishscript/models.py`, `englishscript/prover.py`
**Depends on:** `1.14.0` (`C1`), `1.22.0` (`C11`), `1.0.0` Constrained Value Types.

#### Canonical Syntax (Zero New `KEYWORDS`; Inferred Type + `asking`!)
```text
A | An <type-name> is text where:
  <Pure S0 condition using "must">.
  <System 1 quality goal using "should"> [(at least <pct>)].

# Constructing via System 2 (checks BOTH must and should, retrying up to 3 times):
Compose a | an <type-name> [about <subject>] [asking <prompt>]
  [where <extra S0 must condition>]
  and let [the] <name> [(<type-name>[, if any])] be the result.
```
*(Output type inferred automatically as `(<type-name>, if any)` unless annotated non-optional `(<type-name>)`, in which case unmet quality raises recoverable `an unmet quality goal`.)*

#### Concrete Runnable Example
```englishscript
EnglishScript 1.42.
A text is polite according to a judge:
  It means "courteous, calm, and respectful in tone".

A support response is text where:
  The number of items in the words of it must be at most 120.
  It must not contain "guarantee".
  It should be polite (at least 85%).

Compose a support response about "Delayed parcel" asking "Apologize and explain the delay."
  and let draft be the result.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Out-of-scope variable in standalone type `must` clause** (`Vocabulary`):
  Refused cleanly (`Type rules may refer only to "it" and top-level constants; put request-specific rules in "Compose ... where ...".`).
- **No silent model calls on plain `Let`:** `Let r (support response) be "Thanks.".` checks ONLY `must` clauses (never fires a hidden judge call!).
- **Unmet `should` threshold after 3 retries in `Compose`:** Returns `nothing` when inferred/typed `(<type-name>, if any)`, or raises recoverable `an unmet quality goal` when explicitly typed non-optional `(<type-name>)`.

#### Runtime & System 3 Behavior
- **`must` clauses** lower straight to `1.0.0` Constrained Value Type checks and are assumed unconditionally by System 3 (**Unconditional** in Guarantee Certificates).
- **`should` clauses** are NEVER treated as mathematical facts by System 3 and always appear under **Empirical Properties** in Guarantee Certificates (`E15`).

---

### `1.43.0` — `E8`: Obligation-Oriented Programming (`Record that ... owes`, `Discharge`, `overdue`)
**Modules:** `englishscript/_policy_syntax.py`, `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/prover.py`
**Depends on:** `1.2.0` (`P6`), `1.0.0` `Strands` virtual clock.
*(Also adds `day`/`days` (`86400`) and `week`/`weeks` (`604800`) to `TIME_UNITS`, with `compiler.py:4431` guarding `day`/`days` via `not s.peek(2).is_word("after", "before")` so `1.0.0` date arithmetic `10 days after d1` and `1 day before d1` remain 100% intact!)*

#### Canonical Syntax (Zero New `KEYWORDS`; Clean Verb-First!)
```text
# Create an obligation (with optional binding):
Record that <debtor> owes <creditor> a | an <kind-word> [for <subject>] [within <duration>]
  [and let [the] <ob> be the obligation].

# Lifecycle actions:
Discharge the <kind-word> obligation [for <subject>].
Discharge <ob>.
Waive the <kind-word> obligation [for <subject>].
Waive <ob>.
Escalate <ob>.

# Overdue reaction:
Whenever an obligation becomes overdue:
  <sentences>
```
Built-in `obligation` kind has `debtor`, `creditor`, `subject (if any)`, `kind (text)`, `due at (date/time)`, and `P6` lifecycle `status`:
`begins as pending`, `may move from pending or overdue to fulfilled`, `may move from pending or overdue to waived`, `may move from pending to overdue`, `may move from overdue to escalated`.

#### Concrete Runnable Example
```englishscript
EnglishScript 1.43.
A party has a title (text).
There is a party called Store whose title is "Shop".
There is a party called Alice whose title is "Alice".

Record that Store owes Alice a delivery within 2 days and let commitment be the obligation.
Discharge commitment.
Say commitment's status.
```
Prints `fulfilled`.

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Discharging a waived or already fulfilled obligation** (`Promises` / `a broken rule`):
  Refused statically by `P6` lifecycle checking (`An obligation status may move to fulfilled only from pending or overdue.`).
- **Ambiguous lookup on `Discharge the delivery obligation.`** (multiple pending matches at runtime):
  Raises recoverable `an ambiguous obligation` (or `a missing obligation` when none exists).
- **Non-positive deadline (`within 0 days` or negative):** Refused at compile time (`An obligation deadline must be greater than 0.`).

#### Runtime & System 3 Behavior
- Stored in `World.things` (automatically rolled back on failed `Try:` / `Together as one change:` and JSON-serializable with absolute `due at`).
- Sets `compiler.timed = True` and schedules a cancellable `Strands` timer (instantaneous on simulated clock in `--test`!) that transitions `pending -> overdue` and fires `Whenever an obligation becomes overdue:`. **`Discharge` and `Waive` immediately cancel the scheduled timer** so fulfilled/waived obligations never hold the event loop open!
- System 3 enforces all `P6` lifecycle transitions statically.

---

### `1.44.0` — `I7`: Semantic Joins & Entity Matching (Blocking + Batched Jev + Margin Abstention + 1-to-1 Matching)
**Modules:** `englishscript/_ai_syntax.py`, `englishscript/compiler.py`, `englishscript/models.py`, `englishscript/solver.py`, `englishscript/prover.py`
**Depends on:** `1.14.0` (`C1`), `1.17.0` (`I2`), `1.34.0` (`I11`), `1.32.0` (`F4`).

#### Canonical Syntax (Zero New `KEYWORDS`; Uniform 2-Space Indented Capitalized Block!)
```text
Match each <left-var> in <left-list> to at most one <right-var> in <right-list>:
  Only pair when <pure S0 blocking condition relating left-var and right-var>.
  Judge whether they are <criterion-text>
    with at least <threshold-pct> confidence
    [and a margin of at least <margin-pct>].
  Judge at most <N> pairs.
  Let <matches-name> be the matches, <unmatched-name> be the unmatched and <ambiguous-name> be the ambiguous.
```
Each item in `<matches-name>` is a built-in `inferred match` record with `left`, `right`, and `confidence (percent)` (tagged `origin = model_inferred`).

#### Concrete Runnable Example
```englishscript
EnglishScript 1.44.
A charge has a merchant (text) and an amount (USD).
A receipt has a vendor (text) and an amount (USD).
There is a charge called C1 whose merchant is "CAFE JOE" and whose amount is $5.
There is a receipt called R1 whose vendor is "Joe's Coffee" and whose amount is $5.

Match each c in all charges to at most one r in all receipts:
  Only pair when r's amount is c's amount.
  Judge whether they are "the same merchant" with at least 80% confidence and a margin of at least 15%.
  Judge at most 50 pairs.
  Let paired be the matches, missing be the unmatched and unclear be the ambiguous.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Missing `Only pair when`** (`Meaning`):
  `"Match each ... to at most one ...:" needs a pure System 0 "Only pair when ..." rule to avoid checking every possible pair with a model.`
- **Missing `Judge at most <N> pairs.`** (`Meaning`):
  `Add "Judge at most <N> pairs." to bound model calls.`
- **Blocked pairs exceed `<N>` at runtime:** Raises recoverable `a scan limit`.
- **Protected property in `Judge whether they are`** (`Privacy`): Refused statically by `P11`.

#### Runtime & System 3 Behavior
- **Stage 1 (S0 Blocking):** Evaluates `Only pair when` in pure System 0 (using hash/range bucket fast-paths for equality/difference predicates) and verifies `len(pairs) <= N`.
- **Stage 2 (Batched Jev + Margin Abstention):** Scores surviving pairs in batched `judges()` calls. Any left item with two right candidates `>= threshold` within `margin` is routed deterministically to `<ambiguous-name>` (never guesses!).
- **Stage 3 (Exact 1-to-1 Bipartite Matching):** Calls `solver.solve_max_weight_matching` (exact `Fraction` weights, tie-breaking by `Thing.serial`), guaranteeing no right item is matched twice!
- **System 3:** Proves `|paired| + |missing| + |unclear| == |left-list|`, every pair satisfies `Only pair when`, all matched right items are distinct, and every pair carries `origin = model_inferred`.

---

### `1.45.0` — `W2`: Concise Unnamed Markup (`Inside Navigation: A link to "/" saying "Home".`)
**Modules:** `englishscript/libraries/_web_syntax.py`, `englishscript/compiler.py`
**Depends on:** `1.0.0` `page` library.

#### Canonical Syntax (Zero New `KEYWORDS`)
Recognized **strictly inside `Inside <holder>:`** blocks when `Use the page library.` is active (never at top level, where `A <kind> ...` defines a kind or rule):
```text
Inside <holder>:
  A link to <target-text> saying <wording-text>[, dressed as <Look>].
  A [level <n>] heading saying <wording-text>[, dressed as <Look>].
  A paragraph saying <wording-text>[, dressed as <Look>].
  A note saying <wording-text>[, dressed as <Look>].
  A quote saying <wording-text>[, dressed as <Look>].
  A prose saying <wording-text>[, dressed as <Look>].
  A badge saying <wording-text>[, dressed as <Look>].
  A picture from <source-text> captioned <caption-text>[, dressed as <Look>].
  A decorative picture from <source-text>[, dressed as <Look>].
  A divider[, dressed as <Look>].
```

#### Concrete Runnable Example
```englishscript
EnglishScript 1.45.
Use the page library.
There is a navigation called Top Nav.
Inside Top Nav:
  A level 2 heading saying "Menu".
  A link to "/" saying "Home".
  A link to "/docs" saying "Docs".
  A divider.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Used outside `Inside <holder>:` (at top level)** (`Layout`):
  `Unnamed page elements like "A link to ... saying ..." belong inside an "Inside <panel>:" block.`
- **Picture without `captioned` or `decorative` when `W3` rule active:** Caught statically by `W3`.

#### Runtime & System 3 Behavior
- Pure compile-time desugaring to `There is a new <page-kind> ...` with `panel = <holder>` and a private compiler-generated name. Zero runtime cost; integrates automatically with `W1` normalized route/dead-link checking (`"/docs"` and `"#/docs"` match identically) and `W3` accessibility checks.

---

### `1.46.0` — `F3`: Durable Human-Interaction Protocols (Checkpointed `Strands` + Multi-Day Timeouts)
**Modules:** `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/models.py`
**Depends on:** `1.4.0` (`E9`), `1.9.0` (`E5`), `1.43.0` (`E8` `days`/`weeks`), `1.0.0` `Strands`.

#### Canonical Syntax (Zero New `KEYWORDS`; Clean Article + `asking` + Optional Handle!)
```text
Request a | an <decision-choice-set> on <subject> from <actor> [asking <prompt-text>]
  [and let [the] <req> be the request].
Wait for <req> for up to <duration>
  and let [the] <name> be the result.
Wait for <actor>'s decision on <subject> for up to <duration>
  and let [the] <name> be the result.
```
*(Output type inferred automatically as `(<decision-choice-set>, if any)` — `nothing` when `<duration>` elapses without an authenticated reply, or matches a `timed out` variant if defined.)*
CLI / Runtime Checkpoint Support: `Program.run(..., checkpoint_file="workflow.json")` saves and resumes suspended waits across process restarts.

#### Concrete Runnable Example
```englishscript
EnglishScript 1.46.
A person has a title (text).
A purchase has a title (text).
A review outcome is one of approved or rejected.

There is a person called Manager whose title is "Pat".
There is a purchase called Laptop whose title is "Laptop".

Request a review outcome on Laptop from Manager asking "Approve laptop purchase?" and let req be the request.
Wait for req for up to 3 days and let decision be the result.
If decision is nothing:
  Say "Timed out waiting for approval."
Otherwise:
  Say "Decision: {decision}."
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Response from wrong actor at runtime** (`Authority` / `an unauthorized action`):
  `Only Manager may answer the decision request on Laptop.`
- **Resuming a checkpoint against a modified program (canonical `ast_sha256` mismatch):**
  `Checkpoint "workflow.json" belongs to an older version of this program (sha256:...) and cannot be replayed directly against the current version.`
- **Used inside `Together as one change:`, `Suppose:`, or `Imagine`:** Refused statically (`Waiting for a person's decision cannot appear inside an atomic or hypothetical block.`).

#### Runtime & System 3 Behavior
- **Deterministic Event-Sourced Replay:** Persists `(workflow_id, ast_sha256, event_log, pending_requests)` to JSON at every `Wait for ...` yield point. `event_log` records every non-deterministic input (`ask`, `judge`, `model`, `web`, `random`, `today`, and external side-effect completion markers), and during resume replay re-feeds logged answers while suppressing duplicate external `Send`/`Write`/web side effects until reaching the suspended yield point! Simulates multi-day timeouts instantaneously on `Strands`' virtual clock in `--test`!
- Verified human response is tagged `user_confirmed` (`I11` / `E5`); System 3 handles both decided and timed-out (`nothing`) branches soundly.

---

### `1.47.0` — `W8`: Unified Domain-to-Form Validation (`expecting a <type>` + `valid` + `<field>'s value`)
**Modules:** `englishscript/libraries/page.py`, `englishscript/libraries/_web_syntax.py`, `englishscript/compiler.py`, `englishscript/prover.py`
**Depends on:** `1.20.0` (`W3`), `1.21.0` (`W4`), `1.0.0` Constrained Value Types.

#### Canonical Syntax (Zero New `KEYWORDS`; Zero Banned Words — Replaces Legacy `invalid` With `valid`!)
- **Clean Breaking Upgrade in `libraries/page.py`:** `A field can be valid.` / `An editor can be valid.` replaces legacy `can be invalid.` (removing the banned word `"invalid"` completely from the language and all diagnostics; existing `page` tests are updated to `is not valid`).
```text
There is a field called <Name>
  whose label is "<label>",
  expecting a | an <type-or-constrained-type>.

# Typed accessor on bound field (static type: (<T>, if any)):
<Name>'s value
```
Automatically maintains `<Name> is valid` via reactive `Keep` whenever `<Name>'s wording` passes conversion and refinement checks for `<T>`, and sets HTML input attributes (`type="email"`, `inputmode="numeric"`, `min`, `max`).

#### Concrete Runnable Example
```englishscript
EnglishScript 1.47.
Use the page library.
A quantity is a whole number between 1 and 99.

There is a field called Count Input
  whose label is "Quantity",
  expecting a quantity.
There is a button called Submit whose label is "Order".
Keep Submit disabled when Count Input is not valid.

Whenever Submit becomes pressed:
  Let order quantity be Count Input's value or else fail because "Enter a quantity between 1 and 99.".
  Say "Ordered {order quantity}."
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Accessing `value` on a field without `expecting a ...`** (`Vocabulary`):
  `"Count Input" has no expected type declared, so it has no "value" property (use "wording" for raw text, or add "expecting a <type>").`
- **Unsupported non-readable type in `expecting`** (`Kinds of value`):
  `"expecting" accepts text, numbers, money, currencies, percentages, dates, patterns, and constrained value types.`

#### Runtime & System 3 Behavior
- Single source of truth: the exact same `1.0.0` Constrained Value Type validator drives HTML hints, live `valid` state, and `<Name>'s value`.
- **System 3:** Knows `Count Input is valid => Count Input's value is not nothing` and assumes `<T>`'s refinement bounds on `order quantity`!

---

### `1.48.0` — `E11`: Self-Questioning Programs (`--questions` Static Linter & Read-Only `--critic`)
**Modules:** `englishscript/describe.py`, `englishscript/linter.py`, `englishscript/__main__.py`
**Depends on:** `1.2.0` (`P6`), `1.4.0` (`E9`), `1.23.0` (`F13`).

#### Canonical Syntax & CLI Interface (Zero New Language Syntax)
```text
python -m englishscript app.english --questions [--json]
python -m englishscript app.english --questions --critic --model <spec>
```

#### Concrete Runnable Example
Running `--questions` on a loan policy deterministically audits **7 structural specification gaps** (100% pure Python, Pyodide-native):
1. Binary threshold on a `Judge` chance (`>= 50%`) with no uncertainty/middle review band.
2. Unprotected `Judge` / `Ask the model` / `Ask the web` call lacking a `Try: If that fails because of no model / a web problem:` fallback.
3. State-mutating verb lacking an `E9` `may` rule in a program using authority.
4. Mutated `ChoiceSet` status property lacking a `P6` lifecycle (`begins as` / `may move from ... to ...`).
5. Monetary subtraction or division lacking a proved non-negative / non-zero guard.
6. `Find` or `if any` lookup failing abruptly without an explicit fallback.
7. `confidential` property on a kind used near an AI call without a `P11` `depends only on:` declaration.

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **`--critic` without `--model`:** `--critic needs --model <spec> to ask for domain review questions.`
- **Read-Only Safety Invariant:** `--critic` is strictly advisory; it NEVER modifies source files or injects assumptions into compilation.

#### Runtime & System 3 Behavior
- Pure static analysis over compiled AST + `Verifier` summaries; zero runtime overhead.

---

### `1.49.0` — `M5`: Quantified Mathematical System 3 Proofs (`∀ x ∈ 1..5, ...`, Polarized Skolemization + Ratio Bounds + Lean 4)
**Modules:** `englishscript/_math_syntax.py`, `englishscript/compiler.py`, `englishscript/prover.py`, `englishscript/lean_backend.py`
**Depends on:** `1.11.0` (`L1`), `1.25.0` (`M1`), `1.35.0` (`M2`).

#### Canonical Syntax (Zero New `KEYWORDS`; Zero Inline Colons; Distinct Discrete Ranges `a..b` / `a..<b`!)
Inside `In every case`, `By the end`, `On success`, `Each time round`, and `If`:
```text
∀ <x> [, <y>] ∈ <collection-or-discrete-range>, <condition>
∃ <x> ∈ <collection-or-discrete-range>, <condition>
<list>[<index>]                                      # 1-based indexing (identical to item <index> of <list>)
<list1> is a permutation of <list2>
```
- **ASCII & English Duals:** `forall x, y in S, ...`, `exists x in S, ...`, `for every x in whole numbers from a to b, ...`, `for every x in whole numbers from a up to b, ...`.
- **Discrete Whole-Number Ranges (Strictly Distinct From Continuous `[a, b]` in `M2`!):**
  - `a..b` (inclusive whole numbers `{a, a+1, ..., b}`)
  - `a..<b` (half-open whole numbers `{a, a+1, ..., b-1}`)

#### Concrete Runnable Example
```englishscript
EnglishScript 1.49.
To work out the progress (number) from a completed (ℕ₀) over a total (ℕ₀):
  This value works only when the completed is at most the total.
  By the end, 0 ≤ the answer ∧ the answer ≤ 1.
  If the total is 0:
    The answer is 0.
  The answer is the completed / the total.

In every case, ∀ x ∈ 1..5, x ≥ 1 ∧ x ≤ 5.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Unbounded quantifier in executable `If`** (`Meaning`):
  `If ∀ x ∈ ℝ, x ≥ 0:` → `An "If" check can loop only over a finite list, set, or bounded whole-number range, not an infinite domain.`
- **Out-of-bounds `list[i]` access:** When `1 ≤ i ≤ |list|` is NOT proved, `list[i]` has type `(<T>, if any)`; when proved in-bounds (e.g., inside `∀ i ∈ 1..<|ans|, ans[i] ≤ ans[i + 1]`), narrows automatically to `<T>`!

#### Runtime & System 3 Behavior
- **Three-Tier Sound Prover Engine:**
  1. **Ratio Bounds Lemma (Native `prover.py`):** If `0 <= a <= b` and `b > 0`, `prover.py` proves `0 <= a / b <= 1` natively (powering `Daybook` progress & normalized ratios!).
  2. **Finite Unrolling + Polarized Skolemization (`prover.py`):**
     - Bounded literal ranges (`|range| <= 64`) unroll cleanly into finite conjunctions/disjunctions.
     - **Positive (Goal) Polarity:** Proving `∀ i ∈ lo..<hi, P(i)` introduces a fresh Skolem whole-number constant `i_0` with `lo <= i_0 < hi` and checks `P(i_0)` (proving `∃` requires a concrete witness or fails closed to `unknown`).
     - **Negative (Assumption) Polarity:** Assuming `∃ i ∈ lo..<hi, P(i)` introduces a fresh Skolem witness `i_0` satisfying `P(i_0)`; assuming `∀ i ∈ lo..<hi, P(i)` instantiates `P(t)` only on ground index terms `t` present in the goal (never unsoundly flipping polarity!).
  3. **Lean 4 Tier-1 Escalation (`L1`):** Deep inductive & `is a permutation of` (`List.Perm`) proofs escalate cleanly to `--prover lean` using core Lean 4 `Init` tactics (returning `CAN'T TELL` honestly when running pure-Python without Lean).

---

### `1.50.0` — `M9`: Analytical Probability Distributions vs. System 1 Confidence (`Normal`, `P(...)`)
**Modules:** `englishscript/_math_syntax.py`, `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/solver.py`, `englishscript/prover.py`
**Depends on:** `1.24.0` (`M0`), `1.27.0` (`P7`), `1.31.0` (`M6`).

#### Canonical Syntax (Zero New `KEYWORDS`; Complete Plain-English & Math Duals!)
```text
# Plain English & Math Dual for ALL 6 formal distributions (supports --style english-only!):
Let <name> follow a Normal distribution with mean <mu> and standard deviation <sd>.
Let <name> ~ Normal(<mu>, <sd>).
Let <name> follow a Uniform distribution from <lo> to <hi>.
Let <name> ~ Uniform(<lo>, <hi>).
Let <name> follow a Bernoulli distribution with chance <p>.
Let <name> ~ Bernoulli(<p>).
Let <name> follow a Binomial distribution with <n> trials and chance <p>.
Let <name> ~ Binomial(<n>, <p>).
Let <name> follow a Poisson distribution with rate <rate>.
Let <name> ~ Poisson(<rate>).
Let <name> follow an Exponential distribution with rate <rate>.
Let <name> ~ Exponential(<rate>).

# Probability query (strictly for formal Distributions, NEVER System 1 Judge!):
the probability that (<event>)                       # returns real in [0, 1] (comparable to [0, 1] or exact 0%..100%)
the probability that (<eventA>) given (<eventB>)     # canonical English conditional probability
P(<event>)                                           # optional math dual
P(<eventA> | <eventB>)                               # optional math dual (parses |x| inside terms before splitting |!)
```
`Judge` confidence has distinct type `chance` (refined `percent` ∈ `[0%, 100%]` with `opinion` provenance). Comparisons against `P(<event>)` / `the probability that (...)` accept both `[0, 1]` real/number thresholds (`≥ 0.99`) and `0%..100%` percentages (`≥ 99%`, normalized as `p / 100`), while keeping ordinary `number`/`real` vs. `percent` comparisons refused!

#### Concrete Runnable Example
```englishscript
EnglishScript 1.50.
Let delivery ~ Normal(30 minutes, 5 minutes).
Let deadline be 60 minutes.

Find a departure (time between 0 minutes and 60 minutes) where:
  P(departure + delivery ≤ deadline) ≥ 0.99.
Maximize departure.
If none exists:
  Fail because "Cannot meet 99% on-time target.".
Say departure shown in minutes.
```
Lowers analytically via certified outward `solver.normal_quantile_bounds(99/100)` (`hi ≈ 2.326348`) to `departure + 30 + hi * 5 <= 60` → exact deterministic departure time `≤ 18.368 minutes`!

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Epistemological Firewall — passing `Judge` `chance` into `P(...)` or `Normal(...)`:** (`Evidence`):
  `"spam chance" is a judge's empirical confidence, not a formal probability distribution. Use "Judge" thresholds directly, or declare a formal distribution explicitly.`
- **Non-positive standard deviation (`sd <= 0`) or `p` outside `[0, 1]`:** Refused at compile time on literals; raises recoverable `a bad number` dynamically.
- **Unit mismatch between `mean` and `standard deviation`** (`Kinds of value`):
  `Normal(30 minutes, 5 metres)` → `Mean and standard deviation of a Normal distribution must share the same measure.`
- **Conditional probability with `P(B) == 0` or unsupported joint event:** Raises recoverable `a bad number` when `P(B) == 0`; fails closed (`unknown` / clear refusal) outside decidable univariate or finite discrete events.

#### Runtime & System 3 Behavior
- **Correlated Linear Tracking by Unique Distribution ID:** Every created independent distribution carries a unique monotonic integer ID; affine linear combinations (`a*X + b*Y + c`) combine coefficients by ID so `X - X` has exact variance `0` (NEVER unsoundly computing `2 * Var(X)`!).
- **Certified Outward Quantile Bracketing (`solver.normal_quantile_bounds(p) -> (lo, hi)`):**
  - Endpoints `p == 0` and `p == 1` are handled explicitly without calling `erf_inv(±1)`: `P(X ≤ b) ≥ 0` and `P(X ≤ b) ≤ 1` are tautologically satisfied; `P(X ≤ b) ≥ 1` and `P(X ≤ b) ≤ 0` on continuous `Normal` are unsatisfiable (`infeasible`).
  - For `0 < p < 1`: `P(a + X <= b) >= q` uses the **upper** rational quantile bound `hi` (soundly strengthening `a + mu + hi * sd <= b`), and `P(a + X <= b) <= q` uses the **lower** rational quantile bound `lo` (soundly strengthening `a + mu + lo * sd >= b`).
- Exact CDF via `math.erf` (pure Python stdlib); `P(A | B)` computes exact `P(A ∧ B) / P(B)` over decidable univariate/discrete events after verifying `P(B) > 0`.
- Guarantee Certificates (`E15`) classify `M9` theorems as **Conditional** (`Provided delivery ~ Normal(30 minutes, 5 minutes)`), strictly separate from **Empirical** System 1 judgments.

---

### `1.51.0` — `G11`: Transplanting Intelligence (PII-Free Portable `C11` Packages + `--eval --replace-model`)
**Modules:** `englishscript/eval_challenge.py`, `englishscript/compiler.py`, `englishscript/__main__.py`
**Depends on:** `1.1.0` (`P11`), `1.22.0` (`C11`), `1.32.0` (`F4`).

#### Canonical Syntax & CLI Interface (Zero New `KEYWORDS`)
1. **Portable Concept Chapter Declaration** (multiple `This chapter ...` headers allowed at top of chapter):
   ```text
   This chapter is a portable concept package.
   ```
   Statically verifies that every concept definition, `Examples:`, `Counterexamples:`, and `Test cases:` exported by the chapter contains **zero references to `private`/`confidential` data** (enforced by `P11` SPARK).
2. **Automated Model Replacement Gate (CLI):**
   ```text
   python -m englishscript app.english --eval --replace-model <old-spec> <new-spec> [--max-p95-ms 200] [--max-cost-usd 0.01] [--json]
   ```

#### Concrete Runnable Example
```englishscript
# complaints_package.english
EnglishScript 1.51.
This chapter is a portable concept package.
This chapter shares only ticket and billing issue.

A ticket has a body (text).
A ticket is a billing issue according to a judge:
  It means "a complaint about an incorrect charge, invoice, or refund".
  Test cases:
    "You billed my card twice." is yes.
    "How do I reset my password?" is no.
```
Running `--eval --replace-model replay:old.jsonl replay:new.jsonl --max-p95-ms 200` verifies candidate accuracy `>=` incumbent, p95 latency `<= 200 ms`, and exact `F4` average/worst-case cost `<=` incumbent, exiting non-zero with a per-case diff on any regression!

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Confidential data referenced inside a portable concept package** (`Privacy`):
  `A portable concept package may not refer to private or confidential data (line 9).`
- **Failed replacement gate:**
  `Replacement refused: candidate accuracy (80%) is below incumbent (95%) on 3 held-out test cases.`

#### Runtime & System 3 Behavior
- Reuses `C11` `--eval` harness, `P11` static privacy check, and `F4` exact `Fraction` pricing; reports honestly under **Empirical Properties** that benchmark parity does not guarantee out-of-distribution equivalence.

---

### `1.52.0` — `G12`: Executable Development Memory (`--why` & `--what-if-removed`)
**Modules:** `englishscript/describe.py`, `englishscript/compiler.py`, `englishscript/__main__.py`
**Depends on:** `1.6.0` (`E15`), `1.30.0` (`G5`), `1.37.0` (`E12`).

#### Canonical Syntax & CLI Interface (Zero New `KEYWORDS`; Zero Line-Number Mismatch!)
1. **Optional Trailing Rule/Contract Provenance Metadata** (directly on any `In every case`, `provably`, `E9` `may`/`Nobody may`, `works only when`, or `By the end` sentence!):
   ```text
   <rule-or-promise-sentence> because "<plain-English rationale>" [verified by "<relative .jsonl replay path>"].
   ```
2. **CLI Queries:**
   ```text
   python -m englishscript app.english --why <line> [--json]
   python -m englishscript app.english --what-if-removed <line> [--json]
   ```

#### Concrete Runnable Example
```englishscript
EnglishScript 1.52.
An account has a balance (USD).
An account's balance is provably never less than $0
  because "Prevent negative balances after double-refund bug (Incident #412)".
```
- `--why 3` prints the linked `because` rationale, optional `verified by` replay result, and Git blame commit summary (when in a Git repo) — or honestly prints `"No recorded reason or incident explains why this rule was added."` (never fabricates history!).
- `--what-if-removed 3` deletes the entire sentence (or entire indented block if `<line>` opens a block) in an in-memory copy of the source, runs `prover.py` + `E12` `--diff` + `For example` tests + linked incident transcripts, and lists every promise that flips from `holds` to `DOES NOT HOLD` and every test/incident that starts failing!

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Line out of range:** `File "app.english" has only 18 lines (asked for line 42).`
- **Removing a required definition breaks compilation:** Reports cleanly: `Removing line 2 stops the program from compiling because lines 3 and 7 depend on "account".`

#### Runtime & System 3 Behavior
- Metadata clauses have zero runtime effect (recorded on `Compiler.rule_metadata[line]`). `--what-if-removed` never modifies any file on disk.

---

### `1.53.0` — `I13`: Minimal Composable Cognitive Combinators (`Propose ... up to K times`, `A confirmed cache`)
**Modules:** `englishscript/_ai_syntax.py`, `englishscript/compiler.py`, `englishscript/runtime.py`, `englishscript/models.py`, `englishscript/prover.py`
**Depends on:** `1.7.0` (`I4`), `1.17.0` (`I2`), `1.34.0` (`I11`).

#### Canonical Syntax (Zero New `KEYWORDS`; Zero Shadowing + Zero `page.py` `Remember` Collision!)
Completes the 4-combinator cognitive core (alongside `I11` deterministic-first `as a <type>` and `I2` batched `where:`):
1. **Bounded Generate-Validate Loop with Counterexample Feedback (`The proposal is ...`):**
   ```text
   Propose a | an <name> (<type>) up to <K> times:
     <proposal sentences ending with The proposal is <expr>.>
   Accept when:
     <Pure S0 condition sentence 1>.
     <Pure S0 condition sentence 2>.
   Otherwise:
     <Mandatory fallback sentences ending with The proposal is <fallback-expr>.>
   ```
   Where `1 <= K <= 8` is a compile-time whole-number constant. `<name>` is cleanly bound in `Accept when:` and after the construct (zero triple-declaration shadowing!), and definite assignment of `The proposal is ...` is statically verified on every path of both the proposal body and `Otherwise:`!
2. **Statically Typed Confirmed Cache** (distinct from `page.py`'s `Remember <thing>`):
   ```text
   A confirmed cache called <CacheName> maps <key-type> to <value-type>.
   Save confirmed <value> for <key> in <CacheName>.
   Look up <key> in <CacheName> and let [the] <name> be the result.
   ```
   *(Output type of `Look up` inferred automatically as `(<value-type>, if any)`!)*

#### Concrete Runnable Example
```englishscript
EnglishScript 1.53.
A confirmed cache called Loyalty Discounts maps text to percent.

Propose a discount (percent) up to 3 times:
  Ask the model "Suggest a loyal customer discount." and let candidate (percent) be the reply.
  The proposal is candidate.
Accept when:
  The discount is at least 5%.
  The discount is at most 25%.
Otherwise:
  The proposal is 10%.

In every case, the discount is between 5% and 25%.
Look up "gold-tier" in Loyalty Discounts and let saved rate be the result.
If saved rate is nothing:
  Say discount.
```

#### Exact Refusal & Error Cases (Zero Banned Jargon)
- **Attempt cap outside `1..8`** (`Kinds of value`):
  `"up to <K> times" in "Propose" must be a whole number between 1 and 8.`
- **Missing `Accept when:`, `Otherwise:`, or `The proposal is ...`** (`Layout` / `Meaning`):
  `"Propose ... up to K times:" must be followed by "Accept when:" and "Otherwise:", and every path must end with "The proposal is ...".`
- **AI or mutation inside `Accept when:`** (`Meaning`):
  `Only pure System 0 checks may appear inside "Accept when:".`
- **Caching unconfirmed `opinion` in `Save confirmed`** (`Evidence`):
  `"Save confirmed" accepts verified or user-confirmed values, not an unconfirmed model opinion.`

#### Runtime & System 3 Behavior
- On each failed `Accept when:` clause, feeds the exact failing clause wording (plus evaluated values) into the next attempt's `ModelRequest.complaint`, rolling back each failed attempt cleanly via `World._snapshot()`.
- `Save confirmed` persists to `World.confirmed_caches[name]` (statically typed, snapshotted on `Try:`, recorded in `Transcript`), giving `$0` exact cache hits on repeat keys.
- **System 3:** Termination is proved unconditionally ($\le K$ iterations); on the accepted path, every `Accept when:` condition is assumed unconditionally, and the mandatory `Otherwise:` path keeps `This verb never fails.` provable even if all $K$ attempts fail!

---

## 6. Cross-Feature Grammar Collision & Interaction Matrix

| Potentially Colliding Token / Construct | Every Feature That Uses It | Exact Unambiguous Disambiguation Rule |
|---|---|---|
| `Using ...` | `P2` (`Using <P> as the <A>:`) vs. `BORROWED["using"]` | Top-level/body `Using <expr> as the <ability>:` ending with `:` parses as `P2` BEFORE `BORROWED`; anything else (`Using math.`) falls through to `BORROWED` (`Use the math library.`). |
| `Show ...` | `W1` (`Show <Panel>.`) vs. `BORROWED["show"]` | Inside `At` route when `page` loaded and `<Panel>` is a route view panel → `W1`; everywhere else falls through to `BORROWED` (`Say`). `F8` uses `A <role> view of a <kind> shows:` (zero `Show` collision!). |
| `where` / `where:` | `1.0` `Ask ... where <c>.`, `1.0` `<coll> where <c>`, `P4`/`M6` `Find ... where:`, `I2` `all <K> where:`, `C2` `scale ... where:`, `C8` `is text where:` | All 4 new forms end with `:` and have distinct leading stems (`Find ... where:`, `all ... where:` / `<coll> where:`, `is a scale ... where:`, `is text where:`); `1.0` forms have no colon after `where`. |
| `may` | `1.0` `This verb may ...`, `P6` `<K> may move from ... to ...`, `E9` `<Actor> may <verb>` / `Nobody may`, `F8` `may never reveal`, `PGRE-1` `This verb may be rewritten.` | Strictly distinguished by immediate successor words: `may move from` (`P6`), `may never reveal` (`F8`), `may be rewritten.` (`PGRE-1`), `This verb may <effect>` (`1.0`), `<actor> may <verb>` (`E9`). |
| `For ...` | `For each`, `For example`, `For <case>:`, `For <N> generated cases with ...:` (`S13`), `For every ...` (`E12`/`1.0`) | `For` followed immediately by `NUMBER` + `generated cases` → `S13`; `For each` / `For example` / `For every` / `Depending on` case arms remain 100% unchanged. |
| `At ...` | `At the same time:` (`0.1`), `At "<path>":` (`W1`), `At any other path:` (`W1`) | `At` followed by `the same time:` → concurrency; `At` followed by `TEXT` or `any other path:` (with `page` library) → `W1`. |
| `If none ...:` | `P4`/`M6`/`I9`/`M9` (`If none exists:`), `E1` (`If none fits:`), `VALUE_WORDS["none"]` (`compiler.py:158`) | `block()` intercepts `If none exists:` (immediately after `Find`) and `If none fits:` (immediately after `Consider`/`Carry out`) BEFORE `If` condition parsing (so `VALUE_WORDS["none"]` is never triggered on them; standalone uses outside `Find`/`Consider` are rejected with a layout error like `Otherwise:`). |
| `Otherwise:` | `1.0` `If`/`Depending on` vs. `I13` (`Propose ... Accept when: ... Otherwise:`) | `block()` and `RULES["otherwise"]` accept `Otherwise:` straight after `Accept when:` in `Propose`, in addition to `If` and `Depending on`. |
| `Use ... as ...` | `1.0` `Use the <name> chapter as <alias>.` vs. `G3` `Use the <name> chapter as the constitution [pinned to "..."].` | Checked before `as <alias>` in `use_chapter`: completely unambiguous because `"the"` is a keyword and never a valid chapter alias! |
| `from ... to ...` | `F12` (`from $8,000 to $12,000`), `1.0` `Subtract x from y`, `P6` `may move from a to b` | `from <lo> to <hi>` as a value expression starts with `from` and parses two numeric/currency operands; `Subtract ... from` and `may move from` consume `from` in their own verb/rule grammar first — zero collision with `PREPOSITIONS["to"]`! |
| `day` / `days` | `E8`/`F3` (`within 2 days`, `for up to 3 days`) vs. `1.0` `10 days after d1` / `1 day before d1` | `compiler.py:4431` guards `TIME_UNITS` on `day`/`days` with `not s.peek(2).is_word("after", "before")` so `1.0` date arithmetic stays 100% untouched! |
| `in` | `P7` (`<measure> in <unit>`), `M1` (`x in S`), `M2` (`Let x in (0, 1) be ...`), `I13` (`in <CacheName>`) | `P7` `<measure> in <unit>` triggers ONLY when the RHS is a declared unit name and LHS is a dimensional measure; `M1` `x in S` triggers when RHS is a collection (`list`/`set`/`map`/`text`); `M2` `in <domain>` appears only in `Let <name> in <domain> be ...` / `Find ... in <domain> where:`; `I13` appears only in `Save confirmed ... in <Cache>` / `Look up ... in <Cache>`. Collisions are refused clearly! |
| `[a, b]` vs `a..b` | `M2` (`[0, 1]` continuous interval type), `F12` (`[$8,000, $12,000]` interval literal), `M5` (`1..5` / `1..<5` discrete whole-number range), `list[i]` (`M5` 1-based index) | `[a, b]` always means continuous interval (type or `F12` value); `a..b` / `a..<b` always means discrete whole-number range; `expr[idx]` (zero-whitespace or immediately after a list expression) always means 1-based indexing. |
| `.` (period) | Sentence terminator, decimal `3.14`, `a..b` (`M5`), `a.prop` (`M1`) | Trailing `.` popped first; `..` / `..<` lexed as range tokens before single `.`; `NUMBER` regex captures `3.14`; interior `.` is member access ONLY with zero whitespace on BOTH sides (`prev.end == tok.col` and `after.col == tok.end`) on a `Thing`/`Record`. |
| `\|` (pipe) | `\|x\|` / `\|S\|` (`M1`), `P(A \| B)` (`M9`), `\|\|` refused (`test_linter.py:385`) | Inside `P(...)`, term parser consumes paired `\|...\|` BEFORE condition-level conditioning `\|` splits `A` and `B` (so `P(\|x\| ≤ 1 \| y > 0)` parses unambiguously!); `\|\|` in condition-combinator position keeps its exact `test_linter.py:385` refusal (`"\|"`, `"or"`); `\|\|` in value-prefix position advises brackets around nested `\|...\|`! |
| `P11` SPARK Privacy × Downstream Features | `E2`, `P4`/`M6`, `F8`, `W4`, `I4`, `I2`, `I7`, `I9`, `G11`, `C1`/`C2`/`C3`/`C5` | Every AI sink (even mocked via `P2`), public `page` panel (`W4`, including reparenting), `F8` view, and `G11` concept package rejects `protected` inputs; `E2` explanations and `P4` solutions inherit `protected = True` if any branch/constraint touched protected data; `Try:` and loop exits propagate `pc_protected`. |
| `E5` Integrity × Downstream Features | `C1`/`C2`/`C3`/`C5`, `I11`, `E9`, `G14`, `I13` | `Judge`/`Ask`/`Interpret` → `opinion`; `Extract`/unannotated mutable fields → `unverified`; `Confirm`/`F3` → `user_confirmed`; `Establish` → `verified`; `Acting as` refuses `opinion` actors and is monotonically attenuating; `Save confirmed` refuses `opinion`; `Imagined<T>` cannot enter real state without `Adapt`. |
| `M0` Exactness Firewall × Math | `M2`, `P7`, `F12`, `M6`, `M9` | `number`/`ℕ`/`ℕ₀`/`ℤ`/`ℚ`/`USD`/`P7` units/`F12` intervals/`M6` LP-MIP stay exact `Fraction`; orthogonal `real` flag (`real`, `real USD`, `ℝ`, `ℝ≥0`, `M9` CDFs) uses NaN/Inf/complex-trapping `float64`; `real → exact` ALWAYS requires explicit `rounded to`. |

---

## 7. Consolidated CLI Flag Matrix & Per-Release Verification Checklist

### 7.1 CLI Flags Added Across `1.1.0` – `1.53.0` (`englishscript/__main__.py`)

| Flag | Introduced | Purpose |
|---|---|---|
| `--build-static <DIR>` | `1.5.0` (`W5`) | Build Target 1 pure static HTML + CSS (0 KB JS). |
| `--build-web <DIR> [--ai-proxy <URL>]` | `1.5.0` (`W5`) | Build Target 2 Web-Native HTML + CSS + ES-module JS (`BigInt` `Rat` + signals). |
| `--certificate [--format markdown\|json]` | `1.6.0` (`E15`) | With `--prove`: emit 3-tier Guarantee Certificate (Unconditional / Conditional / Empirical). |
| `--strict-guarantees [--allow-assumptions <FILE>]` | `1.6.0` (`E15`) | With `--prove`: fail if unapproved assumptions or `Release` exist. |
| `--emit-lean <FILE>` / `--prover simplex\|lean\|auto` | `1.11.0` (`L1`) | Emit core Lean 4 (`Init`) module (`EsRat`, zero Mathlib) or invoke Lean 4 Tier-1 prover backend. |
| `--build-hybrid <DIR> [--interactive-routes ...]` | `1.18.0` (`W6`) | Build prerendered static routes + lazy Pyodide islands. |
| `--strict-a11y` | `1.20.0` (`W3`) | Promote WCAG 2.1 contrast and label/alt warnings to compile errors. |
| `--eval [--json]` | `1.22.0` (`C11`) | Run held-out semantic concept `Test cases:` against `--model <spec>`. |
| `--describe --format markdown\|json\|openapi\|mcp-tools [--actor <K>]` | `1.23.0` (`F13`) | Emit verified self-description / OpenAPI / MCP tool schemas. |
| `--style mixed\|english-only\|ascii-only` | `1.25.0` (`M1`) | With `--lint`: enforce team notation style. |
| `--challenge [--actor <K>] [--runs N] [--max-depth D] [--red-team]` | `1.30.0` (`G5`) | Run 3-stage Artificial Immune System (static + stateful fuzz + S2 red-team). |
| `--diff <OLD> <NEW> [--samples N] [--json]` | `1.37.0` (`E12`) | Run 2-run symbolic + QuickCheck semantic version diff. |
| `--check-amendment <OLD> <NEW>` | `1.40.0` (`G3`) | Prove non-weakening (`C' ∧ ¬C` UNSAT) for constitutional amendments. |
| `--questions [--critic] [--json]` | `1.48.0` (`E11`) | Run 7-check specification-gap linter (+ optional read-only AI critic). |
| `--replace-model <OLD> <NEW> [--max-p95-ms N] [--max-cost-usd X]` | `1.51.0` (`G11`) | With `--eval`: gate model swap on quality, p95 latency, and exact cost. |
| `--why <LINE>` / `--what-if-removed <LINE>` | `1.52.0` (`G12`) | Query development memory / incident replay / counterfactual rule deletion. |

### 7.2 Per-Release Definition of Done (Every Bump `1.1.0` → `1.53.0`)
1. Bump `__version__` and `SYNTAX_VERSION` in `englishscript/__init__.py` and `SYNTAX_MINOR` in `englishscript/compiler.py` by `+0.1.0`.
2. Add the feature's release entry to `CHANGELOG.md`.
3. Update `docs/SYNTAX.md` if any new `RULES` key is added to `englishscript/lexer.py` (so `test_every_rule_names_a_real_section` passes).
4. Verify `KEYWORDS` in `englishscript/compiler.py` is unchanged (`len` and exact members identical to `1.0.0`).
5. Add dedicated feature tests in the wave's test suite (`tests/test_sa_p01_tier_s_wave1.py` through `tests/test_sa_p08_tier_a_wave5.py`) covering: canonical happy path, every refusal/error case, System 3 proof/honesty behavior, and zero-collision with existing `0.1.0`/`1.0.0` vocabulary.
6. Verify zero comments in Python host code and zero `BANNED` words across all user-facing messages.
7. Run `python -m unittest discover -s tests` — 100% green including `test_no_compiler_words_in_any_message`, `test_every_rule_names_a_real_section`, `test_englishscript.py`, `test_v1_*.py`, `test_sa_*.py`, and Pokémon Red tests!
