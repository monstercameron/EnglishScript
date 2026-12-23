# EnglishScript development status

## Release and checkout

The latest recorded release is EnglishScript 1.13.0. The active development branch is `codex/language-integration`. Its compiler currently reports syntax version 1.41.0 with `python -m englishscript --version`. Release completeness remains pending. The 1.13.0 changelog entry remains the historical release record.

The December 12 review began with 118 open GitHub issues. [The issue review](../TODO.md#feature-review-for-december-12-2026) tracks which ones were verified on the local integration branch and closed on GitHub. A passing focused suite alone cannot establish that a whole proposal is complete.

## Focused checks on this checkout

| Scope | Command | Result |
|---|---|---|
| Earlier release hardening for #7, #8, #12 and #110 | `python -m unittest tests.test_sa_1_07_i4 tests.test_sa_1_08_s13 tests.test_sa_1_09_e5 tests.test_sa_1_13_e2` | 71 passed |
| Campaign and layout | `python -m unittest discover -s apps/red-syntax` | 11 passed, including three full playthroughs and the gate recording |
| Authored campaign checks | `python -m englishscript test apps/red-syntax` | 404 held |
| Unreleased feature series for #13–#16, #111 and #112 | `python -m unittest tests.test_sa_1_14_c1 tests.test_sa_1_15_c5 tests.test_sa_1_16_f8 tests.test_sa_1_17_i2 tests.test_sa_1_18_w6 tests.test_sa_1_19_i10` | 82 passed |
| Recent proposals #135–#138 | `python -m unittest tests.test_history tests.test_relationships tests.test_requirement_questions tests.test_decision_view tests.test_reader_study` | 84 passed |

On December 12, the campaign passed 11 tests and 404 authored examples. Across 4,354 inputs, all three starter recordings matched the original milestones and trainer flags. Each battle ID occurred at most once in the victory list. An earlier live run showed the badge during the prize dialogue at input 1,735 and ended with both rewards after 1,747 inputs. Release acceptance and the reader study remain open.

The community fund scenario in `tests/test_civilization.py` connects the four systems. Two residents remember different balances. The model suggests grants from each resident's limited view, the judge scores each request, and the written rule selects one recipient. A proved transfer preserves the combined balance. Deterministic test doubles exercise ties, unsafe suggestions, insufficient funds and transcript replay. These checks establish neither fairness nor the quality of a live model.

## Previously released features and follow-up checks

The release entries for 1.7.0, 1.8.0, 1.9.0 and 1.13.0 remain in [`CHANGELOG.md`](../CHANGELOG.md). The follow-up review compared deferred cases with current code and tests. See [the research review](RESEARCH.md#49-follow-up-on-the-release-reviews).

| Issue | Released feature | Current known review work |
|---|---|---|
| [#7](https://github.com/monstercameron/EnglishScript/issues/7) | `S13` generated property tests, 1.8.0 | Closed after the CLI and Pyodide 0.26.4 reproduced the same shrunk recursive example with seed 0. Required record cycles and impossible uniqueness constraints fail explicitly. Choose replay outside generated cases. |
| [#8](https://github.com/monstercameron/EnglishScript/issues/8) | `E5` evidence and integrity flow, 1.9.0 | Public examples reject opinion laundering through calls, opaque verb parameters and failure handlers. |
| [#12](https://github.com/monstercameron/EnglishScript/issues/12) | `E2` explanations and recourse, 1.13.0 | Tests cover integer steps, adding money to a local amount and external effects through helpers. Directly printing an explanation with protected evidence is refused. |
| [#110](https://github.com/monstercameron/EnglishScript/issues/110) | `I4` typed model tools, 1.7.0 | Compiler checks and the mocked Claude/OpenAI adapters cover typed arguments, one-at-a-time calls, result history, protected control flow, authority and spending. The provider-tool tests do not establish live service behavior. |

The tests cover the exercised cases. In particular, the local output policy still permits an explicit `Say` of a private value. Hosts that expose local output to other readers need their own access checks.

## Unreleased feature series

These features are on `codex/language-integration`. See the [feature review](../TODO.md#feature-review-for-december-12-2026) for acceptance decisions.

| Syntax line | Issue | Feature | Test module |
|---|---:|---|---|
| 1.14.0 | [#13](https://github.com/monstercameron/EnglishScript/issues/13) | System 1 `Recognize`, multi-label detection and calibrated abstention | `tests/test_sa_1_14_c1.py` |
| 1.15.0 | [#14](https://github.com/monstercameron/EnglishScript/issues/14) | System 2 grounded `Extract` with verbatim span checks | `tests/test_sa_1_15_c5.py` |
| 1.16.0 | [#15](https://github.com/monstercameron/EnglishScript/issues/15) | Role projected views | `tests/test_sa_1_16_f8.py` |
| 1.17.0 | [#111](https://github.com/monstercameron/EnglishScript/issues/111) | Semantic collection filtering | `tests/test_sa_1_17_i2.py` |
| 1.18.0 | [#16](https://github.com/monstercameron/EnglishScript/issues/16) | Hybrid site builder | `tests/test_sa_1_18_w6.py` |
| 1.19.0 | [#112](https://github.com/monstercameron/EnglishScript/issues/112) | Verified calculations and predicates | `tests/test_sa_1_19_i10.py` |

The parser ceiling has advanced beyond this series on the same development branch. Check `python -m englishscript --version` for its current value. Feature coverage, documentation, issue review and release checks remain separate work.

## Newer prototypes and open proposals

The event-history and direct-relationship experiments passed their acceptance checks. Review continues on decision summaries and reader testing.

| Issue | What exists on the branch | Unknown or remaining work |
|---|---|---|
| [#135](https://github.com/monstercameron/EnglishScript/issues/135) | Explicit occurrences, typed queries, identity checks and `unknown` for incomplete histories. | Closed after testing rollback and comparing the campaign’s shared victory record against the original map and dialogue flags. |
| [#136](https://github.com/monstercameron/EnglishScript/issues/136) | Named ownership and custody queries match explicit reference filters after transfers, clearing a keeper, rollback and deletion. | Closed after checking identity, privacy and ambiguous possessives. The compiler offers both named phrases and explicit property filters. |
| [#137](https://github.com/monstercameron/EnglishScript/issues/137) | The decision view links thresholds, purposes, proof results and visible examples to the compiled source. After `program.test()`, the same instance can display observations for direct calls with public inputs and simple arithmetic. Stale source, a failed test run or changed results invalidate the corresponding evidence. | Complex paths remain unobserved. Named scenarios and human reviews have no verified linkage yet. |
| [#138](https://github.com/monstercameron/EnglishScript/issues/138) | Reader-study packet assignment, answer-key separation, scoring and fixture checks. | Participant results remain to be collected. Recruit readers, run the pilot and report anonymized findings. |

## Immediate integration work

The next integration pass added [source examples](SYNTAX.md#1810-single-use-values-generators-attributed-accounts-and-time-bounded-knowledge) for generators, attributed claims, expiring knowledge, bounded proposals, worker supervision, migrations, snapshots and tensor shapes. The [proof checks](PROOFS.md#what-does-reversing-a-patch-prove) distinguish an uninterrupted reversal from an interrupted one. The syntax-document tests exercise the printed standalone programs and independently compile development snippets. The campaign and layout tests and all 404 authored checks passed again during this pass.

- Keep the [campaign graph](../apps/red-syntax/progress.md) in sync with the stage changes. The benchmark checks 81 ordered pairs, 36 backward reachability claims and 27 milestone timings across 4,354 recorded inputs. The live 1,747-input route reached Pewter Gym with both rewards.
- Review the acceptance checks and semantics for #13–#16 and #111–#112 before treating the series as release complete.
- Continue the defined prototype boundaries and human review for #135–#138.
- Rerun the two symbolic-link checks on a host that can create them. Repeat the [project checks](../apps/red-syntax/README.md) whenever a library or project input changes.
- Review the remaining boundaries. Review panels accept named providers and can expose the vote counts used in limited agreement proofs. A provider alias cannot establish independent judgments. The synthesis command can obtain a proposal from a configured model and check it against an existing contract. Durable resumption of an interrupted call stack and an end-to-end native campaign remain open.

## Handoff for selected open issues

This is a source-and-test handoff for the listed issues, not an issue-completion report. The development behaviors below have focused tests; unlisted paths and release acceptance remain unverified.

| Issue | Present implementation and focused evidence | Work still open |
|---|---|---|
| [#35](https://github.com/monstercameron/EnglishScript/issues/35) Policy amendments | `englishscript/_constitution.py` pins and loads a root constitution, enforces selected authority ceilings, and exposes `check_constitution_non_weakening` for a limited authority-rule fragment. `tests/test_constitution.py` covers these cases. | General non-weakening checks for privacy, lifecycle and effect rules, plus a public amendment command. |
| [#36](https://github.com/monstercameron/EnglishScript/issues/36) Revising verbs | Source syntax for `Verify`, `Install`, `Restore` and the active-revision query is present in `englishscript/_revision_syntax.py`; `tests/test_revision_syntax.py` exercises it. The host API gates candidates against contracts, and `tests/test_revision_ledger.py` covers persisted revisions and restart loading through a supplied ledger. | General deployment coordination and operational approval are not established by the local, host-configured ledger tests. |
| [#40](https://github.com/monstercameron/EnglishScript/issues/40) Waiting for people | `englishscript/_decisions.py` persists requests, responses and checkpoints; `englishscript/_decision_resume.py` contains replay-to-decision support with checks for safe replay. Focused tests cover store restart and checkpoint integrity. | The existing decision tests do not establish an end-to-end application restart through a suspended wait and resumed continuation. Replay is restricted to inputs and effects the implementation can safely reproduce. |
| [#50](https://github.com/monstercameron/EnglishScript/issues/50) Execution profiles | `englishscript/_profiles.py` implements call, generated-token and elapsed-time limits plus `low`, `medium` and `high` effort; the model adapters receive supported timeout and effort settings. `tests/test_profiles.py` and `tests/test_profile_limits.py` cover budgets, expiry and adapter context. | Provider-specific conformance and release acceptance remain to be reviewed; profile tests do not establish identical enforcement by every external service. |
| [#61](https://github.com/monstercameron/EnglishScript/issues/61) Schema migrations | `englishscript/_migrations.py` checks pinned typed schemas, field copies, optional-scalar-to-list lifts and a restricted arithmetic-calculation fragment with explicit invariants. `tests/test_migrations.py` and `tests/test_migration_calculations.py` cover the supported transformations and refusals. | General checked transformations between versions are not supported. |
| [#93](https://github.com/monstercameron/EnglishScript/issues/93) Calculus | `englishscript/libraries/calculus.py` includes symbolic differentiation, a supported symbolic antiderivative fragment, approximate partial derivatives and forward/reverse automatic differentiation. Focused coverage is in `tests/test_calculus.py` and `tests/test_calculus_integration.py`. | The supported symbolic forms are limited; general numerical differential-equation solving remains open. |
| [#110](https://github.com/monstercameron/EnglishScript/issues/110) Model tools | `englishscript/_provider_tools.py` translates typed tool declarations and replies for the Claude and OpenAI adapters in `englishscript/models.py`. `tests/test_provider_tools.py` exercises those adapters with stand-ins; `tests/test_sa_1_07_i4.py` covers compiler-side safety and metering. | Live provider tool-call behavior and broader provider compatibility are not established by the stand-in tests. |
| [#115](https://github.com/monstercameron/EnglishScript/issues/115) Semantic joins | `englishscript/_semantic_join.py` supports exact blocking keys, bounded candidate pairs, batched judge requests and one-to-one assignment. `tests/test_semantic_join.py` covers blocking, pair-limit refusal, abstention and async batching. | Without usable exact blocking keys, candidate generation can still examine every pair up to the configured bound. |

## Native runtime status

The installed development wheel ran a two-line program through the interpreter and both native backends outside the checkout. Each printed `0.6667` for two thirds and `$3.50` for the money value. Use `python -m englishscript native sample.english --backend llvm -o sample.exe` with a working Clang installation. The `--report-perf` report includes the Python host's threading status. This field describes the Python process that produced the report.

The following Python entry points are opt-in experiments. The package extras install only their Python dependencies.

| Operation | What it checks and runs |
|---|---|
| `englishscript.native.jit.run_jit(module)` with the `llvm` extra | Takes a module from `englishscript.native.ir.lower_program`, verifies its generated LLVM and runs the supported scalar entry point in a child process. Use the usual Python main guard for spawning. Output comes back as a tuple of lines. Exact arithmetic calls Python fraction helpers. This runner does not swap a live procedure. |
| `englishscript.native.compute.matmul(left, right, capabilities)` with the `gpu` extra | Accepts matrices of `RealValue` inputs. The host supplies rates and limits via `DeviceCapabilities`. Without a favorable estimate and a usable adapter it uses the CPU. The WebGPU path uses 32-bit floating point. The hardware check compares a small product with the CPU result within tolerance. It does not measure speed. |
| `englishscript.libraries.tensors.relu(vector, backend="xdsl")` with the `mlir` and `llvm` extras | Checks the shape and the generated module, then compiles it with LLVM and runs it in the process; without `llvm` it runs in the xDSL interpreter. |
| `englishscript.native.lean.build_native_lean(program, output)` with Lean and Lake on the path | Builds a [kernel-checked integer example](PROOFS.md#what-does-lean-check) and prints the final values in assignment order. |

The experimental C11 and LLVM backends share a typed intermediate representation. Tests compare both backends with the interpreter on scalar programs, loops, branches and exact USD amounts. The Windows ARM64 run completed 79 of 80 checks successfully, including a Zig cross-build for Linux ARM64. Windows denied permission to create the symbolic link needed for the remaining check. The cross-build did not run on Linux.

The native subset cannot run a full project such as the campaign. The World, collection and scheduler tests exercise individual C runtime components. See [the campaign graph](../apps/red-syntax/progress.md) for the separate interpreter and browser benchmark.
