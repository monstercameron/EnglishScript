# Research Notes: One Vocabulary for Intent, Implementation, Intelligence, and Proof

## Central Research Thesis

> **EnglishScript: a language in which requirements, implementation, intelligence, and correctness are expressed in the same vocabulary.**

Most programming languages treat natural-language readability, executable implementation, probabilistic AI calls, and formal verification as separate worlds connected by glue code and manual discipline. Conventional software teams maintain six parallel artifacts that drift apart as soon as requirements change:

1. **Business analyst** → Requirements document
2. **Product owner** → Acceptance criteria
3. **Software engineer** → Implementation
4. **QA engineer** → Test suite
5. **AI engineer** → Prompts and evaluations
6. **Verification engineer** → Formal specification

EnglishScript tests a different division of labor over **one shared, executable source of truth**:

- **Domain experts** state intent, business rules, and guarantees directly in the source (`In every case, ...`, `This verb works only when ...`, `A knight's purse is never less than $0.`).
- **AI agents and engineers** write the implementation and use probabilistic primitives (`Judge`, `Ask the model`) where judgment is genuinely uncertain.
- **The compiler and prover** enforce the guarantees before the program runs, refusing any implementation or AI-authored change that violates them—with plain-English counterexamples rather than solver jargon.
- **The runtime** executes the accepted program deterministically (and replays counterexample transcripts on demand).

A domain expert can add a single sentence:

```text
In every case, an employee's new salary is at least the employee's previous salary.
```

An AI coding agent can implement the promotion workflow, while the compiler refuses any implementation that breaks that guarantee. The domain expert does not have to trust the AI voluntarily, and does not have to read low-level host code to audit the requirement.

---

## Closest Precedents

| Language / Tool | Shared source of truth | Gap relative to EnglishScript's thesis |
| --- | --- | --- |
| **Logical English** (Kowalski) | Business experts and executable logic | No general-purpose imperative orchestration or native AI computation |
| **Catala** | Lawyers, programmers, and statutory law | No native probabilistic / LLM intelligence |
| **NASA FRETish** | Domain experts and formal verification tools | Requirements analysis only; not a general-purpose executable language |
| **Attempto Controlled English** | Human-readable knowledge and formal logic | Not a general-purpose application language |
| **Inform 7** | Writers, developers, and executable world models | No general-purpose compile-time formal verification |
| **Dafny** | Programmers and mathematical verifiers | Programmer-only syntax; no native AI operations |
| **Gherkin / Cucumber** | Business analysts, developers, and automated tests | Separate step definitions; tests only sampled cases, no universal proofs |
| **BAML** | Developers and AI models | Typed AI I/O, but no universal behavioral proofs |
| **Eiffel** | Design by Contract in program source | Programmer syntax; contracts checked primarily at runtime, no AI primitives |

### Historical Progression

| Era | Technology | Central idea |
| --- | --- | --- |
| 1959 | COBOL | Business-readable computation |
| 1986 | Eiffel | Correctness through contracts in source |
| 1990s | Attempto Controlled English | English with formal semantics |
| 2006 | Inform 7 | Executable descriptions of worlds |
| 2008 | Cucumber / Gherkin | Executable business requirements |
| 2009–2010 | Dafny | Specification and verified implementation |
| 2021 | Catala | Executable legislation with formal semantics |
| 2020s | BAML | Typed AI computation |
| 2026 | **EnglishScript** | Synthesis of readable English, execution, probabilistic intelligence, and compile-time proof |

---

## Design Lessons from Lean 4 and Inform 7

Research into **Lean 4** (interactive theorem proving and tactic ergonomics) and **Inform 7** (plain-English syntax and narrative compiler diagnostics) highlights concrete design principles that directly strengthen EnglishScript's Promises system:

### 1. Short, Independent Contract and Invariant Sentences
- **Precedent:** Lean 4 multi-hypothesis signatures `(h1 : p > 0) (h2 : q > 0)` and sequential `have` steps; Inform 7 multi-sentence rule blocks.
- **EnglishScript design:** Allow multiple `This verb works only when ...`, multiple `By the end, ...`, and multiple `Each time round, ...` sentences instead of forcing a single run-on `and`-chain. Checking each clause independently lets the prover pinpoint the exact broken sentence.

### 2. Concrete `"Try this:"` Drop-In Hints
- **Precedent:** Lean 4 `try?` / `simp?` / `aesop` suggestions; Inform 7's exact reworded problem messages.
- **EnglishScript design:** When aliasing breaks a postcondition (`the giver and the taker are the same knight`), suggest `Try adding to "This verb works only when": the giver is not the taker.` When a rule may break on a subtraction, suggest the exact guard over the verb's inputs.

### 3. Minimal, Human-Readable Counterexamples
- **Precedent:** Lean 4 `plausible` (minimal shrunk counterexamples); Inform 7 copyeditor prose.
- **EnglishScript design:** Always include both judge outputs and non-judge inputs when both affect a failing path; exclude unconstrained variables from counterexamples; use plain-English stand-ins (`"first"`, `"second"`) instead of internal identifiers (`text_0_0`).

### 4. Flag Vacuous Proofs and Impossible Preconditions
- **Precedent:** Lean 4 dead-branch awareness; Inform 7 contradiction problem messages.
- **EnglishScript design:** A contradictory `This verb works only when` (e.g., `the amount is more than $10 and the amount is less than $5`) must never make `By the end` silently pass—flag it as an impossible condition. Similarly, mark unreachable `In every case` sentences as `(never reached)` rather than pretending real paths were verified.

### 5. Natural English Temporal Phrasing (`stayed the same`)
- **Precedent:** Inform 7's slot discipline and `was`/`now` temporal clarity.
- **EnglishScript design:** Inside `By the end`, allow `<property> stayed the same` as clear, unambiguous English shorthand for `<property> is <property> as it was`, alongside `as it was` for arithmetic comparisons.

### 6. Plain-English "Shared Whiteboard" on `"I Can't Tell"`
- **Precedent:** Lean 4 `grind` failure diagnostics (showing what was established vs. what blocked the proof); Inform 7's `"You wrote ... which I read as ..."`.
- **EnglishScript design:** When the prover returns `"I can't tell"`, point to the exact line and reason a value became opaque (such as multiplying two unknowns or an unannotated loop), and suggest the smallest structural change—an `If`, an `Each time round` promise, or a verb with `By the end`.

### 7. Honest Partial-Proof Workflows and Trust Accounting
- **Precedent:** Lean 4 `sorry` / `#print axioms`; Inform 7's Index and Skein (`Test me with`).
- **EnglishScript design:** `--prove` prints a clear ledger of proved promises, failed promises, unknown promises, and proved rules, and `--write-case` writes reproducible cases (replayable JSON transcripts for `Judge` failures compatible with `--model replay:`, and plain-English case notes for verb and value failures). Future work can explore explicit runtime-checked assumptions (`For now, in every case, ...`) and whole-number loop termination (`Each time round, <measure> gets smaller.`).

---

## Open Research Questions

1. **Where is the expressiveness cliff?** Exact rational linear arithmetic + discrete equality + path exploration handles guardrails, financial conservation, policy gating, and decision tables cleanly without SMT dependencies. How far can plain-English proof obligations go (whole-number termination, bounded collections, relational properties across groups) before authors hit solver limits or need Lean/Z3 backends?
2. **Proof-carrying AI edits:** When an AI agent edits an EnglishScript file under domain-expert promises, how much does the compiler's counterexample loop improve first-pass correctness compared to unit tests alone?
3. **Readability under real scale:** Can real multi-chapter business and UI applications stay genuinely readable by non-programmers as promises, kinds, and reactions grow?

---

## Top Open-Source Proof Engines & Potential Backends

Beyond the built-in pure-Python Simplex prover (`englishscript/prover.py`), three open-source proof engines anchor modern software verification (alongside **Rocq** [formerly Coq, LGPL 2.1] and **Isabelle/HOL** [BSD] among interactive theorem provers):

| Engine | Category | License | Core Strengths | Counterexamples | Checkable Proofs | Python / WASM Story |
| --- | --- | --- | --- | --- | --- | --- |
| **Z3** (Microsoft Research) | SMT Solver | MIT | Push-button compiler verification (Dafny, Verus, F\*); rich theories and tactics | Excellent | Fragile across combined theories | `z3-solver` (pip & npm WASM) |
| **cvc5** (Stanford & Iowa) | SMT Solver | BSD-3 | Strings, sequences, nonlinear arithmetic, quantifiers, SyGuS | Strong | Excellent (Alethe / LFSC certificates) | `cvc5` (pip & Emscripten WASM) |
| **Lean 4** (Lean FRO) | Proof Assistant & Language | Apache 2.0 | Dependent types, native `grind` / `omega` / `bv_decide`, `Mathlib`, AI proof loops, C codegen | Via `plausible` | Small auditable C++ kernel | Native CLI / PyPantograph / LeanInteract |

### Using Lean 4 with EnglishScript: A Four-Tier Roadmap

EnglishScript's prover already lowers source sentences into a typed symbolic IR (`SConst`, `SVar`, `SField`, `SBin`, `SCmp`, `SIf`, `PathState`). That IR maps cleanly onto **Lean 4** without sacrificing our zero-dependency in-browser prover:

1. **Tier 1 — Escalation Backend & Auditable Certificates (`--emit-lean` / `--prover lean`):**
   - Keep the built-in Simplex solver as the default for instant, zero-dependency browser/WASM checking and friendly counterexamples.
   - Lower kinds (`structure`), choice sets (`inductive`), pure worked-out values/verbs (`def` over scaled `Int` / exact rationals), and `works only when` / `By the end` / `In every case` / `never` promises (`theorem`) into **core Lean 4 (`Init`)** discharged automatically by `by grind` and `by omega` — requiring **zero Mathlib download**.
   - Unlocks nonlinear arithmetic, inductive properties over lists/collections, loop termination (`termination_by`), and independently verifiable `.lean` proof certificates.
2. **Tier 2 — Proof-Carrying AI Agent Loop (`PyPantograph` / `LeanInteract`):**
   - When `by grind` cannot close a complex invariant automatically, hand the open Lean goal over JSON REPL (`PyPantograph` or `LeanInteract`) to an AI proof agent (System 2) to synthesize tactics in a closed loop against Lean's kernel, while domain experts continue to read and edit only EnglishScript.
3. **Tier 3 — Verification-Guided Development for EnglishScript Itself (AWS Cedar Playbook):**
   - Formalize EnglishScript's core semantics and System 3 obligation checker as a compact executable Lean 4 model, prove prover soundness (a `[holds]` verdict can never be violated at runtime), and run differential fuzzing against `englishscript/runtime.py` and `englishscript/prover.py`.
4. **Tier 4 — Verified Native Compilation (Long-Term):**
   - Compile pure System 0 + System 3 EnglishScript modules lowered to Lean 4 via `lake build` into native binaries, eliding runtime rule checks wherever Lean proved them statically.

| Practical Constraint | Engineering Trade-Off | Mitigation |
| --- | --- | --- |
| **Browser / Pyodide** | Lean 4 is a native C++ binary, not a lightweight WASM library | Keep pure-Python `prover.py` as default; expose Lean 4 as an opt-in CLI/CI backend |
| **Mathlib Footprint** | Full `Mathlib` is multi-GB and heavy to build | Target core Lean 4 (`Init`) with integer-scaled money/numbers + `grind`/`omega` |
| **Diagnostics UX** | Raw Lean tactic errors leak type-theory syntax | Map Lean outcomes back to EnglishScript source lines and keep Simplex for plain-English counterexamples |
| **Imperative State** | EnglishScript uses mutable properties and `Whenever` reactions | Lower verbs plus their static `changes only` reaction closure into pure state-passing Lean functions |
