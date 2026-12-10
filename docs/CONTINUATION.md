# EnglishScript — Week-End Continuation Guide (`v1.13.0` → `v1.53.0` & Beyond)

**Generated:** 2026-12-10 (End of Week Closeout)
**Repository:** `C:\Users\mreca\Desktop\EnglishScript` (`https://github.com/monstercameron/EnglishScript`)
**Branch:** `main` (clean working tree, synced with `origin/main`)
**Current Released Version:** **`1.13.0`** (`englishscript/__init__.py`, `SYNTAX_MINOR = 13`, commit `e321130`)

---

## 1. Where We Stopped (Executive Snapshot)

This week delivered:
1. **EnglishScript `1.0.0` Core + 6 System 3 Prover Upgrades + Focus Bouncer 4-System App** (`apps/bouncer/`, `tests/test_bouncer.py`, `tests/test_prover_upgrades.py`, `tests/test_v1_*.py`, `examples/showcase_1_0.english`).
2. **God-Tier Feature-by-Feature Adversarial Test Suite (`tests/features/`):** 25 dedicated test files (**508 tests**, 0 failures, 0 Python comments) + **14 real compiler/lexer/runtime/linter/web bug fixes**.
3. **Consolidated Master Research Document ([`docs/RESEARCH.md`](RESEARCH.md)):** Single file covering **Pillars I–X (`§1`–`§49`)**, **137 ranked concepts (`#1`–`#137`)**, **Bundles A–AD**, native Windows/Linux ARM64 LLVM IR & Python toolchain research (`§47`), provably race-free multi-threading + SoA/ECS + SIMD + System 3 → LLVM metadata (`§48`), and deferred open-issue tracking (`§49`). All **134 GitHub issues** filed & tagged.
4. **Adversarially Approved Unified S+A Specification ([`docs/V2_SA_SPEC.md`](V2_SA_SPEC.md)):** Complete conflict-free, compiler-grounded syntax & modular architecture spec for all 53 Tier S + Tier A features (`1.1.0` → `1.53.0`).
5. **13 of 53 Tier S+A Features Shipped & Pushed (`1.1.0` → `1.13.0`):** Every version bumped by `+0.1.0`, logged in [`CHANGELOG.md`](../CHANGELOG.md), verified with `tests/test_sa_*.py` + `tests/test_linter.py` + `tests/features/` (508 tests) + `python tools/build_site.py` + `tests/test_site.py` (17 tests), and pushed to `origin/main`.

---

## 2. Shipped Release & GitHub Issue Ledger (`1.0.0` – `1.13.0`)

| Version | Commit | Feature ID | Feature Name | GitHub Issue | Critic Status | Test Suite |
|---|---|---|---|---|---|---|
| `1.0.0`–`1.6.0` | `066f2e9` | `1.0.0` + `P11`, `P6`, `P2`, `E9`, `W5`, `E15` | `1.0.0` Core, 508 Feature Tests, Tier S Wave 1 (`1.1.0`–`1.6.0`) | `#1`–`#6` **CLOSED** | `VERDICT: APPROVE` | `tests/test_sa_p01_tier_s_wave1.py` (13) + `tests/features/` (508) + full `1,784/1,784` |
| `1.7.0` | `54642ed` | `I4` | Typed System 0 Tool-Calling for Models | `#110` **OPEN** *(6 deferred notes)* | Hit cap (9 rounds) | `tests/test_sa_1_07_i4.py` (24) |
| `1.8.0` | `6009a50` | `S13` | QuickCheck-Style Property-Based Testing (`SplitMix64` + Shrinking) | `#7` **OPEN** *(3 deferred notes)* | Hit cap (Round 4) | `tests/test_sa_1_08_s13.py` (12) |
| `1.9.0` | `267ea88` | `E5` | Evidence-Aware Programming & Biba Integrity Lattice | `#8` **OPEN** *(3 deferred notes)* | Hit cap (Round 2) | `tests/test_sa_1_09_e5.py` (15) |
| `1.10.0` | `a6f4fdd` | `P4` | Unified Declarative Constraint Solving (`Find ... where:`) | `#9` **CLOSED** | `VERDICT: APPROVE` (3 rounds) | `tests/test_sa_1_10_p4.py` (23) |
| `1.11.0` | `fcf9c0a` | `L1` | Lean 4 Tier-1 Escalation Backend (`--emit-lean` / `--prover lean`) | `#10` **CLOSED** | `VERDICT: APPROVE` (4 rounds) | `tests/test_sa_1_11_l1.py` (30) |
| `1.12.0` | `d0b7d9d` | `E1` | Counterfactual Programming (`Suppose:` / `Consider these possibilities:`) | `#11` **CLOSED** | `VERDICT: APPROVE` (3 rounds) | `tests/test_sa_1_12_e1.py` (20) |
| `1.13.0` | `e321130` | `E2` | Explainable Programming (`because`, `Explain`, linear recourse) | `#12` **OPEN** *(closeout: R2 + 3 items)* | Week-end closeout (all 6 R1 Criticals fixed) | `tests/test_sa_1_13_e2.py` (10) |

**GitHub Issue Totals (`134` total on `monstercameron/EnglishScript`):**
- **Closed as completed (`9`):** `#1`, `#2`, `#3`, `#4`, `#5`, `#6`, `#9`, `#10`, `#11`.
- **Closed as `not planned` Tier X ADRs (`11`):** `#101`–`#109`, `#133`, `#134`.
- **Open with landed implementation + deferred hardening notes (`4`):** `#110` (`1.7.0`), `#7` (`1.8.0`), `#8` (`1.9.0`), `#12` (`1.13.0`).
- **Open remaining S+A features (`40`):** `1.14.0`–`1.53.0` (`#13`–`#46`, `#111`–`#116`).
- **Open Pillar X `2.0` Native ARM64 / Multi-Threading / SoA / SIMD (`12`):** `#121`–`#132`.
- **Open Tier B / C / D backlog (`58`):** remaining roadmap issues.

---

## 3. Architecture & New Module Map

All 6 core architecture modules from [`docs/V2_SA_SPEC.md`](V2_SA_SPEC.md) are **already scaffolded and live** (keeping `compiler.py` modular and Pyodide bundles lean via `app_builder.py:EXCLUDED_MODULES`):

| Module | Role & Current Maturity |
|---|---|
| `englishscript/solver.py` | **Live** — Pure-stdlib leaf solver: exact `Fraction` Simplex, CP/LP/MIP (`P4`), `AllDifferent`, linear recourse (`E2`), plus ready hooks for `M6`, `F12`, `I9`, `I7`, `M9`. |
| `englishscript/lean_backend.py` | **Live** — Core Lean 4 `Init` backend (`L1`), `EsRat`, `sorry`/`admit` rejection, ready for `M5` quantifiers. Excluded from Pyodide bundle. |
| `englishscript/web_targets.py` | **Live** — Target 1 `--build-static` & Target 2 `--build-web` (`W5`, Node.js verified), ready for `W6` `--build-hybrid` & `W1` routes. Excluded from Pyodide bundle. |
| `englishscript/describe.py` | **Live** — `GuaranteeCertificate` (`E15`, `S13`, `L1`), ready for `F13` (`--describe` OpenAPI/MCP), `E12` (`--diff`), `E11` (`--questions`/`--critic`), `G12` (`--why`/`--what-if-removed`). |
| `englishscript/eval_challenge.py` | **Live** — `SplitMix64` QuickCheck generator/shrinker (`S13`), ready for `C11` (`--eval`), `G5` (`--challenge`), `G11` (`--replace-model`). |
| `englishscript/pgre.py` | **Scaffolded** — Ready for `I10` (`1.19.0` Verified Expression Sandbox) and `PGRE-1` (`1.41.0` Proof-Gated Hot Swapping). |
| `englishscript/_policy_syntax.py` | **Live** — `P11` SPARK info-flow, `P6` lifecycles, `P2` scoped effects, `E9` authority, `E15` assumptions, `E5` Biba integrity lattice. |
| `englishscript/_ai_syntax.py` | **Live** — `I4` typed System 0 tool-calling; extend here for `C1`, `C5`, `I2`, `C11`, `C2`, `I11`, `C3`, `C8`, `I7`, `I13`. |
| `englishscript/_find_syntax.py` | **Live** — `P4` unified `Find ... where:` parser/compiler/runtime; extend here for `M6` (`1.31.0`) & `I9` (`1.39.0`). |
| `englishscript/_counterfactual_syntax.py` | **Live** — `E1` `Suppose:` & `Consider these possibilities:`; extend here for `G14` (`1.29.0` `Imagine`). |
| `englishscript/_explain_syntax.py` | **Live** — `E2` `because`, `Explain`, `Explain what would have to change` recourse. |

---

## 4. Deferred Open-Issues Hardening Backlog (Full Details in [`docs/RESEARCH.md §49`](RESEARCH.md))

Before or alongside continuing `1.14.0`, four releases have explicitly tracked follow-up items (exact line citations and fix designs are in [`docs/RESEARCH.md §49`](RESEARCH.md)):

1. **`1.7.0` (`I4`, `#110`) — 6 items (5 Critical, 1 Major):**
   - `propagate_privacy` container-before-value ordering in list construction (`compiler.py:3399–3420`).
   - `Depending on <secret>:` early-exit `pc_exit_protected`/`pc_exit_deps` accumulation (`compiler.py:8284–8318`).
   - Conditional `AuthorityRule` (`when`/`whose`) and `spends_expr` privacy/effect dep recording (`_policy_syntax.py:772–825`, `_ai_syntax.py:550–596`).
   - Treat `This verb spends ...` as mutating world state in `_proc_mutates_world` + rollback grant budget on tool failure.
   - `AssumptionDef` `call_deps` and `Effects` tracking (`_policy_syntax.py:43–48, 1147–1154`).
   - Allow read-only `needs_actor` tool inside `This verb needs an actor.` (`_ai_syntax.py:192–193, 574–580`).
2. **`1.8.0` (`S13`, `#7`) — 3 items:**
   - Complete Round 4 Final Verification Critic sign-off.
   - Cap shrink recursion depth & yield same-typed payload subterms (`branch(sub) -> sub`) in `eval_challenge.py:1244–1261`.
   - Document/decide `--test` opt-in policy for read-only `Using the replay` inside generated cases (`_policy_syntax.py:554–578`).
3. **`1.9.0` (`E5`, `#8`) — 3 Critical interprocedural items:**
   - `R2-C5`: Indirect `pc_opinion` via `role_deps`/`field_deps`/`global_deps` at call sites and `Now`.
   - `R2-C6` (Part 2): Opaque first-class verb parameters in `Perform` (empty `verb_targets`).
   - `R2-C7`: Indirect `Try:` / `If that fails:` opinion failure propagation across helper calls & flags.
4. **`1.13.0` (`E2`, `#12`) — 4 closeout items (quick ~20-minute polish + Round 2 sign-off!):**
   - Run Round 2 adversarial critic verification.
   - `M2` (Major): Whole-number/integer refinement recourse stepping (`eps = Fraction(1)`) & `is_exact_eq` integer nudge (`solver.py:2068`, `_explain_syntax.py:946–953`).
   - `m1` (Minor): USD local augmented assignment (`Add $50 to gap.`) in symbolic recourse extractor.
   - `m3` (Minor): Transitive `direct_counterfactual_forbidden` / `direct_asks_user` propagation over `call_edges`.

---

## 5. Exact Remaining Roadmap (`1.14.0` → `1.53.0`, 40 Features)

Every feature is fully specified in [`docs/V2_SA_SPEC.md`](V2_SA_SPEC.md). Implement strictly in ranked order, bumping semver by `+0.1.0` and pushing 1 commit per version:

### Tier S — Remaining Wave 3 (`1.14.0` → `1.19.0`, 6 features)
| Version | ID | Issue | Feature | Primary Modules |
|---|---|---|---|---|
| **`1.14.0`** | `C1` | `#13` | System 1 `Recognize`, Multi-Label Detection & Calibrated Abstention | `_ai_syntax.py`, `models.py`, `compiler.py` |
| **`1.15.0`** | `C5` | `#14` | System 2 Grounded `Extract` (Verbatim Span Verification + `unknown`) | `_ai_syntax.py`, `models.py`, `compiler.py` |
| **`1.16.0`** | `F8` | `#15` | Semantic Role-Projected Views (`A <role> view of a <kind> shows:`) | `_policy_syntax.py`, `compiler.py`, `runtime.py` |
| **`1.17.0`** | `I2` | `#111` | Semantic Collection Operations ("Semantic LINQ" w/ Deterministic Pushdown) | `_ai_syntax.py`, `compiler.py` |
| **`1.18.0`** | `W6` | `#16` | Hybrid Progressive Hydration & Lazy-Pyodide Site Builder (`--build-hybrid`) | `web_targets.py`, `app_builder.py`, `__main__.py` |
| **`1.19.0`** | `I10` | `#112` | System 0 Verified Expression & Predicate Sandbox | `pgre.py`, `_ai_syntax.py`, `prover.py` |

### Tier A — Wave 4 (`1.20.0` → `1.26.0`, 7 features)
| Version | ID | Issue | Feature | Primary Modules |
|---|---|---|---|---|
| **`1.20.0`** | `W3` | `#17` | Static & Structural Accessibility Guarantees + Exact WCAG 2.1 (`0.04045`) Contrast | `libraries/_web_style.py`, `libraries/page.py`, `compiler.py` |
| **`1.21.0`** | `W4` | `#18` | Verified UI Behavior & SPARK DOM-Omission Privacy | `libraries/page.py`, `_policy_syntax.py`, `prover.py` |
| **`1.22.0`** | `C11` | `#19` | Teaching Semantic Concepts & Held-Out `--eval` Regression Harness | `eval_challenge.py`, `_ai_syntax.py`, `__main__.py` |
| **`1.23.0`** | `F13` | `#20` | Self-Describing Applications (`--describe` / Formal MCP & OpenAPI Contracts) | `describe.py`, `__main__.py` |
| **`1.24.0`** | `M0` | `#21` | The Exactness Firewall (`exact ℚ` Fraction vs. `real ℝ` + Rounding Gates) | `compiler.py`, `runtime.py`, `prover.py` |
| **`1.25.0`** | `M1` | `#22` | Optional Math Logic, Comparison & Set Operators (`∀ ∃ ∈ ≤ ≥ ≠ ⇒` + `--style english-only`) | `lexer.py`, `compiler.py`, `_math_syntax.py` |
| **`1.26.0`** | `C2` | `#23` | System 1 Reusable Anchored Scales & `Assess` | `_ai_syntax.py`, `models.py`, `compiler.py` |

### Tier A — Wave 5 (`1.27.0` → `1.33.0`, 7 features)
| Version | ID | Issue | Feature | Primary Modules |
|---|---|---|---|---|
| **`1.27.0`** | `P7` | `#24` | F# Compound Units of Measure & Dimensional Analysis | `_math_syntax.py`, `compiler.py`, `runtime.py`, `prover.py` |
| **`1.28.0`** | `E7` | `#25` | Defaults & Exceptions (Closed 4-Tier Catala `Policy` Blocks) | `_policy_syntax.py`, `compiler.py`, `prover.py` |
| **`1.29.0`** | `G14` | `#26` | Modal `Imagined<T>` vs. `Real` World Isolation (`Imagine ...:`) | `_counterfactual_syntax.py`, `compiler.py`, `runtime.py` |
| **`1.30.0`** | `G5` | `#27` | Artificial Immune System (`--challenge` Stateful Fuzzing + S2 Red-Teamer) | `eval_challenge.py`, `__main__.py` |
| **`1.31.0`** | `M6` | `#28` | Optimization as Mathematical Programming (`Find x, y ∈ ℕ₀ ... Maximize`) | `solver.py`, `_find_syntax.py`, `_math_syntax.py` |
| **`1.32.0`** | `F4` | `#29` | Resource-Aware Programming & Economic Correctness (`Within an allowance of`) | `_policy_syntax.py`, `runtime.py`, `models.py` |
| **`1.33.0`** | `W1` | `#30` | Declarative Web Routing (`At "/": ...` + Dead-Link Checking) | `libraries/page.py`, `web_targets.py`, `compiler.py` |

### Tier A — Wave 6 (`1.34.0` → `1.40.0`, 7 features)
| Version | ID | Issue | Feature | Primary Modules |
|---|---|---|---|---|
| **`1.34.0`** | `I11` | `#113` | Deterministic-First Semantic Fallbacks & Method-of-Origin Provenance | `_ai_syntax.py`, `compiler.py`, `runtime.py` |
| **`1.35.0`** | `M2` | `#31` | Mathematical Domain & Interval Refinement Types (`ℕ ℕ₀ ℤ ℝ≥0 [0, 1]`) | `_math_syntax.py`, `compiler.py`, `prover.py` |
| **`1.36.0`** | `C3` | `#32` | System 1 `Compare` (Swap-Debiased) & Exact-Permutation `Rank` | `_ai_syntax.py`, `models.py` |
| **`1.37.0`** | `E12` | `#33` | Semantic Version Control (`--diff` & `Compared with "<path>":`) | `describe.py`, `__main__.py` |
| **`1.38.0`** | `F12` | `#34` | Exact Rational Interval Arithmetic (`from $8,000 to $12,000`) | `solver.py`, `_math_syntax.py`, `runtime.py`, `prover.py` |
| **`1.39.0`** | `I9` | `#114` | AI-Guided Exact Search Acceleration (Soundness-Preserving Branch Ordering) | `solver.py`, `_find_syntax.py`, `_ai_syntax.py` |
| **`1.40.0`** | `G3` | `#35` | Core Executable Constitutions (Immutable OCap Root & Non-Weakening Laws) | `_policy_syntax.py`, `compiler.py`, `describe.py` |

### Tier A — Wave 7 (`1.41.0` → `1.47.0`, 7 features)
| Version | ID | Issue | Feature | Primary Modules |
|---|---|---|---|---|
| **`1.41.0`** | `PGRE-1` | `#36` | Level-1 Pure-Linear Proof-Gated Hot Swapping + Live Lab | `pgre.py`, `runtime.py`, `models.py`, `compiler.py` |
| **`1.42.0`** | `C8` | `#37` | Semantic Types (`must` Hard Invariants vs. `should` Soft Quality Goals) | `_ai_syntax.py`, `compiler.py`, `prover.py` |
| **`1.43.0`** | `E8` | `#38` | Obligation-Oriented Programming (`Record that ... owes ...` / `Discharge`) | `_policy_syntax.py`, `runtime.py`, `compiler.py` |
| **`1.44.0`** | `I7` | `#115` | Semantic Joins & Entity Matching (Blocking + Exact Bipartite Matching) | `solver.py`, `_ai_syntax.py`, `compiler.py` |
| **`1.45.0`** | `W2` | `#39` | Concise Unnamed Markup (`Inside Navigation: A link to ... saying ...`) | `libraries/_web_syntax.py`, `libraries/page.py` |
| **`1.46.0`** | `F3` | `#40` | Durable Human-Interaction Protocols (`Request` / `Wait ...` Event-Sourced Replay) | `_policy_syntax.py`, `runtime.py`, `compiler.py` |
| **`1.47.0`** | `W8` | `#41` | Unified Domain-to-Form Validation (`valid` / `expecting a <type>` / `value`) | `libraries/page.py`, `libraries/_web_syntax.py`, `compiler.py` |

### Tier A — Wave 8 (`1.48.0` → `1.53.0`, 6 features)
| Version | ID | Issue | Feature | Primary Modules |
|---|---|---|---|---|
| **`1.48.0`** | `E11` | `#42` | Self-Questioning Programs (`--questions` Static Linter & Read-Only `--critic`) | `describe.py`, `linter.py`, `__main__.py` |
| **`1.49.0`** | `M5` | `#43` | Quantified Mathematical System 3 Proofs (`∀ a, b ∈ ...`, Sort Permutation + Ratio Bounds) | `prover.py`, `lean_backend.py`, `_math_syntax.py` |
| **`1.50.0`** | `M9` | `#44` | Analytical Probability Distributions vs. System 1 Confidence (`Normal`, `P(...)`) | `solver.py`, `_math_syntax.py`, `prover.py` |
| **`1.51.0`** | `G11` | `#45` | Transplanting Intelligence (PII-Free Concept Packages + `--eval` Swap Gate) | `eval_challenge.py`, `_ai_syntax.py`, `compiler.py` |
| **`1.52.0`** | `G12` | `#46` | Executable Development Memory (`--why` & `--what-if-removed`) | `describe.py`, `compiler.py`, `__main__.py` |
| **`1.53.0`** | `I13` | `#116` | Minimal Composable Cognitive Combinators & Typed Confirmed Caches | `_ai_syntax.py`, `compiler.py`, `runtime.py` |

### Post-`1.53.0` Milestones
1. **Docs, GH Pages & Full Suite Polish (`1.53.0` final):** Update `README.md`, `docs/SYNTAX.md` (`SyntaxDocument` 100% green), `docs/PROOFS.md`, `docs/CONCERNS.md`, `docs/WEB.md`, `site/content/*.md`, `site/playground.english`, `examples/daybook.english`, run `python tools/build_site.py`, and run the FULL `python -m unittest discover -s tests`.
2. **Pillar X (`2.0` Native ARM64 / Multi-Threading / SoA / SIMD Track, `#121`–`#132`):**
   - Bundle AC: `N1` (`#121`) Typed `ES-IR` + C11 `libesrt` → `N2` (`#123`) C11 / textual `.ll` AOT via `ziglang cc`/`clang` → `N7` (`#129`) optional `llvmlite` OrcJIT (`LLJIT`) for `PGRE-1`/`I10` → `N12` (`#132`) `xDSL` for Pillar VI.
   - Bundle AD: `N3` (`#122`) Automatic SoA/ECS + 1-bit adjective bitsets → `N4` (`#125`) System 3 → LLVM metadata → `N5` (`#126`) fixed-point `i64` cents SIMD → `N6` (`#124`) 128B-padded Chase-Lev work-stealing fork-join pool + 6-point determinism → `N8` (`#127`) `at most K at a time` → `N9` (`#128`) `--report-perf`.

---

## 6. Operating Rules & Workflow Conventions (Do Not Break!)

1. **Per-Version Semver & Git Cadence:**
   - Bump `englishscript/__init__.py` (`__version__` & `SYNTAX_VERSION`) and `SYNTAX_MINOR` in `englishscript/compiler.py` by **`+0.1.0` per feature**.
   - Add a `## 1.<N>.0` section to [`CHANGELOG.md`](../CHANGELOG.md).
   - **1 commit + `git push origin main` per version.** Rebuild the site (`python tools/build_site.py`) and verify `tests/test_site.py` before every push.
   - Use `Closes #<num>` in the commit message ONLY when the adversarial critic emits **`VERDICT: APPROVE`** with zero open issues; otherwise use `Refs #<num>` and comment the exact open items on the GitHub issue.
2. **1-Hour Hard Cap Per Feature:**
   - Run an adversarial `research` critic refinement loop on every feature.
   - Enforce a **1-hour hard cap per feature**. If unresolved items remain at the cap, stop iterating, ensure all tests pass, log every remaining open issue explicitly in [`docs/RESEARCH.md §49`](RESEARCH.md), [`CHANGELOG.md`](../CHANGELOG.md), the commit message, and a GitHub issue comment, push, and move immediately to the next version.
3. **Breaking Changes Are Explicitly Allowed:**
   - Prefer clean, natural, intuitive English syntax over awkward legacy workarounds — update any affected tests/examples cleanly.
4. **`AGENTS.md` Engineering Hygiene:**
   - **Zero `#` comments in new/changed Python host code!** Keep functions small and clearly named.
   - **Zero `BANNED` compiler words** in multi-word user diagnostics (`python -m unittest tests.test_linter` enforces `test_no_compiler_words_in_any_message`).
   - **Frozen `KEYWORDS`:** Do NOT add words to `compiler.py:KEYWORDS`; parse new syntax contextually.
   - **No Git worktrees:** Work in the shared checkout (`C:\Users\mreca\Desktop\EnglishScript`), strictly 1 writer per file at a time.
   - **Single Research File:** Keep all research and deferred open-issue notes in [`docs/RESEARCH.md`](RESEARCH.md) (do not create split `RESEARCH_*.md` files).
   - **Zero Secrets:** Never print, log, or commit keys from `C:\Users\mreca\Desktop\shared\api keys.md`. Always use OpenAI `gpt-6-luna` if calling OpenAI.
5. **Fast Per-Version Verification Commands (~50 seconds total):**
   ```powershell
   python -m unittest tests.test_sa_1_14_c1 tests.test_sa_1_13_e2 tests.test_sa_1_12_e1 tests.test_sa_1_11_l1 tests.test_sa_1_10_p4 tests.test_sa_1_09_e5 tests.test_sa_1_08_s13 tests.test_sa_1_07_i4 tests.test_sa_p01_tier_s_wave1 tests.test_linter tests.test_self_hosting_010 tests.test_v1_m06_10_release
   python -m unittest discover -s tests/features
   python tools/build_site.py
   python -m unittest tests.test_site
   git diff --check
   ```
   *(Run the full `python -m unittest discover -s tests` — ~6 minutes including Pokémon Red browser tests — at wave boundaries and final `1.53.0` sign-off.)*

---

## 7. Ready-to-Use Resume Prompts for Next Week

### Option A — Resume S+A Rollout Directly at `1.14.0` (`C1`, `#13`)
> Read `AGENTS.md`, `docs/CONTINUATION.md`, and `docs/V2_SA_SPEC.md`. Resume the EnglishScript S+A rollout starting at **`1.14.0` (`C1`, GitHub `#13`)** through **`1.53.0` (`I13`, `#116`)** using a dedicated lead subagent with our exact rules: `+0.1.0` semver bump + `CHANGELOG.md` + adversarial critic loop + `build_site.py` + `tests/test_site.py` + 1 commit & push to `origin/main` per version, 1-hour hard cap per feature (logging any remaining open issues in `docs/RESEARCH.md §49`, `CHANGELOG.md`, commit message, and GitHub issue comment), breaking changes allowed, zero Python comments, and zero `BANNED` compiler words.

### Option B — Clear the 4 Open Hardening Issues (`#12`, `#7`, `#8`, `#110`) First, Then Resume `1.14.0`
> Read `AGENTS.md`, `docs/CONTINUATION.md`, and `docs/RESEARCH.md §49`. Before starting `1.14.0`, run a focused hardening pass to close the remaining open items on **`#12` (`1.13.0` `E2` — quickest, ~20 min)**, **`#7` (`1.8.0` `S13`)**, **`#8` (`1.9.0` `E5`)**, and **`#110` (`1.7.0` `I4`)**, verify each with an adversarial critic until `VERDICT: APPROVE`, rebuild the site, push & close each issue, and then continue `1.14.0` (`C1`, `#13`) → `1.53.0`.
