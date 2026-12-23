# To do

[Jump to the 118-issue feature review](#feature-review-for-december-12-2026).

## Release boundary

- Keep work on `codex/language-integration` marked unreleased. The recorded release is 1.13.0. `python -m englishscript --version` reports the live parser ceiling.
- After a Page library change, inspect the dependency hashes and refresh them with `python -m englishscript update apps/red-syntax`. Check the lock with `python -m englishscript install apps/red-syntax` and run all 404 examples with `python -m englishscript test apps/red-syntax`.
- After documentation and source changes settle, run `python tools/build_site.py`, `python -m unittest tests.test_site`, and the full test suite.

## Existing release hardening

The [follow-up review](docs/RESEARCH.md#49-follow-up-on-the-release-reviews) records the regression checks for #7, #8, #12 and #110. The generated-case checks for #7 now pass on the CLI and Pyodide.

- Keep recursive generator tests in both environments. The CLI tests reproduce a shrunk failure with distinct nested records and reject impossible uniqueness constraints.
- Check explanatory output when a helper gains access to private evidence indirectly. Distinguish local output from release to another reader.
- Recheck effects and evidence whenever a library adds an external operation. Verify that calling the operation through a helper preserves the same restrictions.

## Unreleased feature series through 1.19.0

The focused suites for #13–16 and #111–112 passed 82 tests at the review checkpoint. The feature review below tracks the current acceptance decisions.

| Version | Issue | Feature | Remaining work |
|---|---:|---|---|
| 1.14.0 | #13 | `Recognize` with calibrated abstention | Preserve replay, judge and multi-label regression checks. |
| 1.15.0 | #14 | Grounded `Extract` | Preserve nested replay, provenance, missing values and typed evidence checks. |
| 1.16.0 | #15 | Role projected views | Review privacy, field selection and serialization boundaries. |
| 1.17.0 | #111 | Semantic collection filtering | Preserve budget, batching, caching and stable ordering checks. |
| 1.18.0 | #16 | Hybrid site builder | Review generated routes, lazy loading and current browser behavior. |
| 1.19.0 | #112 | Verified calculations and predicates | Review the expression fragment, proof obligations and failure behavior. |

## Recent proposals

The review below records acceptance decisions for each proposal.

- **#135 Event history** passed the identity, rollback, replay and incomplete-history checks. The map and dialogue now consult the same recorded victory.
- **#136 Named relationships:** Test reverse queries through identity, transfer, deletion, privacy and rollback. Keep one explicit stored reference as the source of truth.
- **#137 Semantic zoom**. Extend coverage of observed examples beyond direct, public calls. Keep source freshness, compiler proofs, test observations and human reviews separate. Named scenario and human-review evidence still need trustworthy links.
- **#138 Reader study:** Recruit actual readers, run the pilot and publish anonymized results. Current packet generation and scoring tests cover the study tooling. Reader comprehension still needs participant results.

## Feature review for December 12, 2026

This review tracks the 118 issues open when the review began. The integration branch is unreleased. Each completed row records a verified implementation and a GitHub closure. Other rows record the most important remaining gap or design boundary.

- **Completed (20)**. Verified on the integration branch and closed on GitHub.
- **Partial (86)**. Part of the proposal works. The row identifies missing capability or integration.
- **Design limit (10)**. The current design is deliberately narrower or requires a policy choice.
- **Validation (2)**. Evidence is incomplete. The remaining work includes testing or research.

### Rules, evidence and interfaces

| Issue and feature | Finding | What works and what remains | Source or test |
|---|---|---|---|
| [#7](https://github.com/monstercameron/EnglishScript/issues/7) Generated cases | Completed | The CLI and Pyodide reproduced the same shrunk recursive example with seed 0. Generated cases require replay selection outside the loop. | `tests/test_generated_hardening.py` |
| [#8](https://github.com/monstercameron/EnglishScript/issues/8) Evidence levels | Completed | Protected values reject model opinions passed through nested verbs, reactions, global flags and chains of failure handlers. The compiler also accepts independent evidence in the same program. | `tests/test_evidence_handler_order.py` |
| [#12](https://github.com/monstercameron/EnglishScript/issues/12) Explanations | Completed | Explanations omit private facts from indirect calls and discard traces after overwrites. Exact recourse checks integer steps, currency updates and effects through helpers. | `tests/test_indirect_trace_isolation.py` |
| [#13](https://github.com/monstercameron/EnglishScript/issues/13) Recognition | Completed | Recognition abstains below its threshold, batches labels and replays recorded scores. Proofs track likelihood when a value is present. Evaluation and certificates flag uncertain calibration. | `tests/test_eval_calibration_warning.py` |
| [#14](https://github.com/monstercameron/EnglishScript/issues/14) Grounded extraction | Completed | Exact passages, amounts, dates, optional evidence and sealed source digests are checked. Nested replies replay across compilations. Changed schemas are rejected. | `tests/test_nested_transcript.py` |
| [#15](https://github.com/monstercameron/EnglishScript/issues/15) Role views | Completed | A view may show private and derived fields. They stay private inside the view, so a role never releases them by itself. `may never reveal` still refuses. | `englishscript/_role_views.py`, `tests/test_sa_1_16_f8.py` |
| [#16](https://github.com/monstercameron/EnglishScript/issues/16) Hybrid websites | Partial | Hybrid pages fetch their runtime and application as a same-origin pair. The published site still uses a single-page application. | `tools/build_site.py` |
| [#17](https://github.com/monstercameron/EnglishScript/issues/17) Accessibility | Completed | Looks with both colors are checked exactly before running. Inherited colors are a lint warning, and are checked for each visible element when the page runs. Pictures behind text and outside styles need separate testing. | `tests/test_inherited_contrast.py` |
| [#18](https://github.com/monstercameron/EnglishScript/issues/18) UI guarantees | Partial | Omission and selected UI proofs work. Nonlinear or unmodeled conditions can leave visibility guarantees unresolved. | `englishscript/_ui_proof.py` |
| [#19](https://github.com/monstercameron/EnglishScript/issues/19) Taught concepts | Completed | Certificates and descriptions link each concept to its held-out results and kinds of failure, and flag results from an older version. Results stay empirical. | `tests/test_concept_guarantee_links.py` |
| [#20](https://github.com/monstercameron/EnglishScript/issues/20) Self-description | Completed | Descriptions list what each role may do, see and is refused, and every spending block. Questions about a role are answered on the command line. | `tests/test_describe_roles_and_scopes.py` |
| [#21](https://github.com/monstercameron/EnglishScript/issues/21) Exact and approximate numbers | Partial | A real sum can prove an ordered comparison when the whole interval agrees. Before running refuses approximate arithmetic. Other operations and ambiguous bounds remain open. | `tests/test_real_enclosures.py` |
| [#22](https://github.com/monstercameron/EnglishScript/issues/22) Math notation | Completed | The English, ASCII and Unicode forms produced the same logic and the same proof results at and beyond a boundary. Editor completions, hover and opt-in style checks have tests. | `tests/test_math_parity.py` |
| [#23](https://github.com/monstercameron/EnglishScript/issues/23) Rating scales | Completed | An author can explicitly choose a plain-model fallback when no judge is connected. Ratings must be integers in range. A failed judge never triggers that fallback. | `englishscript/_scales.py` |
| [#24](https://github.com/monstercameron/EnglishScript/issues/24) Units | Completed | Units convert exactly and combine with `per`, `square` and `cubic`. Measured values can be listed, added up, averaged and clamped, and money can be paid per unit. Absolute readings such as temperatures convert but take no arithmetic. | `tests/test_measured_amounts.py`, `tests/test_offset_units.py` |
| [#25](https://github.com/monstercameron/EnglishScript/issues/25) Closed policies | Completed | Rules are local, pure and checked for conflicts. Explain names the selected tier and earlier misses. The prover checks the actual answer and keeps refusals separate. | `tests/test_closed_policy_proof.py` |
| [#26](https://github.com/monstercameron/EnglishScript/issues/26) Imagined values | Partial | Imagined values cannot authorize real writes. Adapt checks an explicit projection. Automatic projection onto numeric real-world constraints remains open. | `tests/test_preview_authority.py` |
| [#27](https://github.com/monstercameron/EnglishScript/issues/27) Adversarial tests | Partial | Challenges can enumerate two workers’ bounded sequences of whole calls. They do not yet explore a switch between two statements inside one call. | `englishscript/eval_challenge.py` |
| [#28](https://github.com/monstercameron/EnglishScript/issues/28) Optimization | Completed | Exact linear and whole-number searches are maximized, minimized and proved afterwards. A search whose numbers are all written is solved while compiling, so it can leave out the fallback. | `tests/test_find_feasibility.py` |
| [#29](https://github.com/monstercameron/EnglishScript/issues/29) Spending limits | Completed | Every call reserves its worst-case cost first. The ceiling on total spending is proved, given that providers stay within their declared limits. Charges in dynamic loops are enforced while running. | `tests/test_allowance_proofs.py`, `tests/test_static_allowance.py` |
| [#30](https://github.com/monstercameron/EnglishScript/issues/30) Routing | Partial | Async mounts recheck the exact path and permission when resuming. Permission revocation clears content on page synchronization. External changes must still trigger synchronization. | `englishscript/_route_syntax.py` |
| [#31](https://github.com/monstercameron/EnglishScript/issues/31) Refined domains | Completed | Names, properties and variables can belong to number domains and intervals, with units and degree signs. Exact money is kept out of the approximate reals, and the prover uses every bound. | `tests/test_domain_membership.py` |

### Proofs, decisions and change

| Issue and feature | Finding | What works and what remains | Source or test |
|---|---|---|---|
| [#32](https://github.com/monstercameron/EnglishScript/issues/32) Compare and rank | Completed | Both orders of a comparison are judged. A ranking keeps exactly the same items, and the prover knows it. A tied comparison gives nothing. | `tests/test_compare_things.py` |
| [#33](https://github.com/monstercameron/EnglishScript/issues/33) Behavior changes | Completed | The diff gives an exact example per changed region, compares verbs that only answer, lists changed properties and checks dropped promises. Unsupported comparisons are sampled or marked inconclusive. | `englishscript/describe.py`, `tests/test_diff_regions.py` |
| [#34](https://github.com/monstercameron/EnglishScript/issues/34) Uncertain quantities | Partial | Absolute values use exact interval bounds, including across zero. General nonlinear reasoning and model-supplied interval replies remain open. | `englishscript/_intervals.py` |
| [#35](https://github.com/monstercameron/EnglishScript/issues/35) Policy amendments | Partial | Amendments check imported restrictions and contract laws. A change to an unpinned dependency in place still needs a trustworthy baseline. | `englishscript/_constitution.py` |
| [#36](https://github.com/monstercameron/EnglishScript/issues/36) Revising verbs | Partial | Authors can declare, install and restore checked revisions. Captured calls respect active revisions. A keyed ledger or a replay transcript can retain swaps. Revisions remain limited to bounded, effect-free bodies. | `tests/test_revision_syntax.py` |
| [#37](https://github.com/monstercameron/EnglishScript/issues/37) Semantic text types | Completed | A `must` rule is any exact condition, checked on every value and assumed by the prover. `Compose` retries on rules, goals and case-specific `where` rules. A `should` goal stays a judge's opinion. | `tests/test_compose_text.py` |
| [#38](https://github.com/monstercameron/EnglishScript/issues/38) Obligations | Completed | Plain sentences create, discharge, waive and escalate obligations. A deadline fires on the program's clock. A host ledger keeps deadlines across restarts; the host owns its storage and the identity of each party. | `tests/test_obligations.py`, `tests/test_deadlines.py` |
| [#39](https://github.com/monstercameron/EnglishScript/issues/39) Unnamed page elements | Completed | Static and live markup tests include anonymous links. The syntax requires a concrete parent. | `tests/test_markup.py` |
| [#40](https://github.com/monstercameron/EnglishScript/issues/40) Waiting for people | Partial | Resumable approvals use an exclusive runner lock and journal completed answers and delivered output. Delivery and its checkpoint are separate, so a crash between them can repeat output. | `tests/test_decision_resume.py` |
| [#41](https://github.com/monstercameron/EnglishScript/issues/41) Domain-driven forms | Completed | Expected types set input attributes, validity and typed values. `email` is built in. The prover shows that a guarded button needs a valid value and knows the value's limits in the handler. | `tests/test_form_email_and_proof.py` |
| [#42](https://github.com/monstercameron/EnglishScript/issues/42) Missing requirements | Completed | One loan program raises all seven kinds of gap. Conditions that answer a question silence it, and the critic only advises. | `englishscript/_questions.py`, `tests/test_question_gaps.py` |
| [#43](https://github.com/monstercameron/EnglishScript/issues/43) Quantified proofs | Partial | Bounded finite lists can report concrete counterexample values, including nested witnesses. Arbitrary indexed invariants remain open. | `englishscript/_quantified.py` |
| [#44](https://github.com/monstercameron/EnglishScript/issues/44) Probability | Partial | Discrete, uniform and mixed discrete-uniform probabilities use exact arithmetic. Discrete thresholds can guide Find. Shared sources and unsupported Normal mixtures are refused. | `englishscript/_distributions.py` |
| [#45](https://github.com/monstercameron/EnglishScript/issues/45) Concept transfer | Completed | A concept exports with its meanings, examples and held-out cases. A replacement model must match quality, cost and speed. Export screens for personal data and asks the author to confirm the examples are synthetic; neither proves anonymity. | `tests/test_concept_package.py` |
| [#46](https://github.com/monstercameron/EnglishScript/issues/46) Development history | Completed | A removal report replays recorded incidents with and without a line and lists lifted limits and changed values. A line can be compared with the version before its last change. | `englishscript/_memory.py`, `tests/test_removal_memory.py` |
| [#47](https://github.com/monstercameron/EnglishScript/issues/47) Temporal checks | Completed | Rules about a thing's past hold for stored amounts and adjectives, and a monotonic rule can be proved. Bounded progress checks cover declared lifecycles, deadlocks and short cycles. Fairness and general concurrent scheduling are outside this work. | `englishscript/_history_rules.py`, `englishscript/_temporal.py`, `tests/test_history_rules.py` |
| [#48](https://github.com/monstercameron/EnglishScript/issues/48) Semantic properties | Completed | A judged adjective is worked out only by an explicit `Judge whether` sentence, which stores the result. Every sentence that reads adjectives refuses it and says so. | `tests/test_judged_adjectives.py` |
| [#49](https://github.com/monstercameron/EnglishScript/issues/49) Language tasks | Completed | Word limits, numbers, dates, protected terms and glossaries are checked and retried, and the prover knows the word limit. Number words and written dates are read in English and Spanish only. | `englishscript/_language_tasks.py`, `tests/test_language_tasks.py` |
| [#50](https://github.com/monstercameron/EnglishScript/issues/50) Execution profiles | Completed | Nested profiles enforce call, generated-token and time limits, and the program stops waiting at the deadline. A listener that is still working finishes in the background and its reply is dropped. | `tests/test_profile_sync_deadline.py` |
| [#51](https://github.com/monstercameron/EnglishScript/issues/51) Two-way updates | Completed | Variables, named things and whole kinds can be kept in both directions. A change updates every linked value at once, chains are worked back exactly, and the prover follows both directions. | `tests/test_two_way_values.py` |
| [#52](https://github.com/monstercameron/EnglishScript/issues/52) Recursive relations | Completed | Relations between things can use themselves and each other, and a relation that needs its own opposite is refused. `Whenever` cannot watch one, and the prover treats an answer as unknown. | `englishscript/_relations.py`, `englishscript/_inference.py`, `tests/test_relations.py` |
| [#53](https://github.com/monstercameron/EnglishScript/issues/53) Number of answers | Completed | Values and verbs can declare how many answers they give. A list known to have an item supplies a required first, last, smallest, largest, median or average, including after `Let`, after `Add` and inside a count check. Relations can be tested but not listed, so they have no answer count. | `tests/test_multiplicity.py` |

### Data, workflows and intent

| Issue and feature | Finding | What works and what remains | Source or test |
|---|---|---|---|
| [#54](https://github.com/monstercameron/EnglishScript/issues/54) Groups | Completed | One loop proves nonempty groups, correct keys and conservation of the total count. Mutations block invalid proofs. Runtime order follows the first occurrence of each key. | `tests/test_group_composition.py` |
| [#55](https://github.com/monstercameron/EnglishScript/issues/55) Piecewise equations | Completed | Equations take brackets, several values, powers, roots and signatures. Rows of a table are checked for full coverage and for rows that can't be reached when they compare one field with fixed amounts. | `englishscript/_equations.py`, `tests/test_equations.py` |
| [#56](https://github.com/monstercameron/EnglishScript/issues/56) Comprehensions | Completed | Sets, lists, totals and products can work out a value for each item, in English or math notation. The prover bounds the length of a filtered result and assumes its condition for each item. | `tests/test_each_value.py`, `tests/test_comprehensions.py` |
| [#57](https://github.com/monstercameron/EnglishScript/issues/57) Knowledge | Completed | Known, unknown, disputed and stale values have checks, proofs and expiry reactions, on variables and on properties. A property can state how long its knowledge stays current. The prover claims nothing about it after a wait. | `tests/test_knowledge_lifetimes.py`, `tests/test_knowledge.py` |
| [#58](https://github.com/monstercameron/EnglishScript/issues/58) Review panels | Completed | Panels keep each vote for replay, ask in one batch, and prove voting rules. Certificates separate one model with several perspectives from several providers and never claim independence. | `tests/test_panels.py`, `tests/test_panel_proofs.py`, `tests/test_panel_certificate.py` |
| [#59](https://github.com/monstercameron/EnglishScript/issues/59) Supervision | Partial | Supervision covers failure handling. Per-worker resettable state, pause and resume, and proof of recovery are incomplete. | `tests/test_supervision_interruptions.py` |
| [#60](https://github.com/monstercameron/EnglishScript/issues/60) Perspectives | Completed | The prover separates reports from facts and checks responses to a disagreement. It discards stale claims across loops and calls that may change them. | `tests/test_perspective_invalidation.py` |
| [#61](https://github.com/monstercameron/EnglishScript/issues/61) Schema migrations | Partial | Migrations can add verified numeric calculations while retaining a copy of every old field. Unsupported nonlinear transformations and unknown proofs are refused. | `englishscript/_migrations.py` |
| [#62](https://github.com/monstercameron/EnglishScript/issues/62) Historical facts | Partial | History lookup works. Retroactive corrections and monotonicity proofs are incomplete. | `englishscript/_bitemporal.py` |
| [#63](https://github.com/monstercameron/EnglishScript/issues/63) Live revision safety | Partial | Revision admission checks the exact source and its type prelude again. General equivalence of old and new revisions is still limited. | `englishscript/_revision.py` |
| [#64](https://github.com/monstercameron/EnglishScript/issues/64) Reversible patches | Partial | Same-world field patches are checked. Source-authored creation and removal, cross-world application and general inverse proofs remain open. | `englishscript/_patch_proof.py` |
| [#65](https://github.com/monstercameron/EnglishScript/issues/65) Proposals and plans | Partial | Revision preserves text variables and quoted terms, records each round and keeps an earlier valid draft. General preservation rules and authority checks for executing a plan still need review. | `tests/test_preserved_terms.py` |
| [#66](https://github.com/monstercameron/EnglishScript/issues/66) Reassessment | Completed | Assessments are stored with their evidence, superseded and asked again after a pause. Loops that would ask about the same evidence again are refused, also across several reactions. | `englishscript/_assessments.py`, `tests/test_evidence_cycles.py`, `tests/test_change_reactions.py` |
| [#67](https://github.com/monstercameron/EnglishScript/issues/67) Negotiation | Completed | People's wants and preferences can use written amounts or values worked out while running, including money. Conflicts name the smallest set of requirements. An agreement covers one or two decisions. | `englishscript/_agreement.py`, `tests/test_agreement.py` |
| [#68](https://github.com/monstercameron/EnglishScript/issues/68) Snapshots | Completed | Frozen reads, comparison and guarded restore have tests, including refusals when protected history changes. | `englishscript/_snapshots.py` |
| [#69](https://github.com/monstercameron/EnglishScript/issues/69) Forgetting | Partial | Live values and expired fields can be cleared. Reverse lineage, erasure of derived copies and an auditable retention guarantee remain incomplete. | `englishscript/_retention.py` |
| [#70](https://github.com/monstercameron/EnglishScript/issues/70) Single-use resources | Design limit | Consumption checks cover the declared linear record subset. Arbitrary references to removed objects are outside it. | `englishscript/_linear_handles.py` |
| [#71](https://github.com/monstercameron/EnglishScript/issues/71) Cleanup | Completed | Before leaving blocks have reverse-order and per-iteration cleanup tests. | `englishscript/_defer.py` |
| [#72](https://github.com/monstercameron/EnglishScript/issues/72) Components | Completed | A component declares named slots, places each once, and every use must fill them. A look can follow the width of its own box. | `tests/test_component_slots.py`, `tests/test_container_queries.py` |
| [#73](https://github.com/monstercameron/EnglishScript/issues/73) Intent | Completed | Lists of what success requires and what must never happen become proved promises or review notes. Unwritten steps refuse to run, and synthesis retries and writes only a body that passes. | `englishscript/_intent.py`, `tests/test_intent_goals.py` |
| [#74](https://github.com/monstercameron/EnglishScript/issues/74) Proof search | Design limit | A bounded set of suggested tactics is checked by Lean. Arbitrary model-written tactics are deliberately excluded. | `englishscript/_lean_search.py` |
| [#75](https://github.com/monstercameron/EnglishScript/issues/75) Priorities | Completed | Hard limits, ranked tiers and weighted goals work inside `Find`, with each goal scaled over what is still possible. Objectives are written in the search that uses them. | `englishscript/_objectives.py`, `tests/test_objectives.py`, `tests/test_objective_solver.py` |

### Planning, mathematics and formal verification

| Issue and feature | Finding | What works and what remains | Source or test |
|---|---|---|---|
| [#76](https://github.com/monstercameron/EnglishScript/issues/76) Wishes | Completed | Type-checked wishes can propose changes in different units. Exact optima and minimal conflicts matched exhaustive search on 100 small integer problems. | `tests/test_wish_units.py` |
| [#77](https://github.com/monstercameron/EnglishScript/issues/77) Causal repair | Partial | The causes command reports observed trigger chains without values. A complete causal history, authorized repair and compensation remain separate. | `englishscript/_cause_cli.py` |
| [#78](https://github.com/monstercameron/EnglishScript/issues/78) Analogy | Completed | A closed policy or a kind can be derived from another, with exceptions. Rules are proved or checked again for the new kind. | `englishscript/_analogy.py`, `englishscript/_kind_analogy.py`, `tests/test_kind_analogy.py` |
| [#79](https://github.com/monstercameron/EnglishScript/issues/79) Pinned chapters | Completed | Pins bind canonical source and the compiler version, and `--pin` prints one. Proofs are run again each time; results are not reused between runs. | `englishscript/_chapter_pin.py`, `tests/test_chapter_pin.py` |
| [#80](https://github.com/monstercameron/EnglishScript/issues/80) Distributed programs | Partial | Typed transfer adapters reject private fields and unsupported schemas. Generating coordinated client and server implementations remains open. | `tests/test_transfer_adapters.py` |
| [#81](https://github.com/monstercameron/EnglishScript/issues/81) Choosing questions | Completed | Exact information value for finite tables, up to 64 of each and depth 4. Questions that cannot change the decision are skipped. | `tests/test_information.py` |
| [#82](https://github.com/monstercameron/EnglishScript/issues/82) Grammars | Completed | Direct and indirect left recursion, ambiguity checks and typed trees work within stated limits. A condition can test text against a grammar, and a model reply can be held to one. | `tests/test_grammar_left_recursion.py`, `tests/test_grammar.py` |
| [#83](https://github.com/monstercameron/EnglishScript/issues/83) Connecting programs | Partial | Connection reports can propose one explicit linear unit conversion after checking compiled contracts. Generating adapters and ordering the protocol remain open. | `englishscript/_connect.py` |
| [#84](https://github.com/monstercameron/EnglishScript/issues/84) Tensors | Partial | Selected shape checks and kernels exist. Broader neural operations and consistent backend coverage remain open. | `englishscript/_tensor_syntax.py` |
| [#85](https://github.com/monstercameron/EnglishScript/issues/85) Alternative worlds | Partial | A frozen set of possible worlds supports pruning and checks. Executing each alternative with a fallback is incomplete. | `englishscript/_realities.py` |
| [#86](https://github.com/monstercameron/EnglishScript/issues/86) Compile-time evaluation | Completed | Numbers, text, lists and sets can be worked out before running, inline or in a block with loops. A step limit and size limits bound the work. Asking, files, dates and chance are refused. | `tests/test_compile_time_blocks.py` |
| [#87](https://github.com/monstercameron/EnglishScript/issues/87) Formal semantics | Partial | The Lean core covers selected operations. A general theorem connecting successful checker results to interpreter behavior remains open. | `lean/Core.lean` |
| [#88](https://github.com/monstercameron/EnglishScript/issues/88) Responsive styling | Completed | `When its box is under` and `When reduced motion is preferred` work in looks. CSS gives a measured box no width of its own, so one in a row fills the space it is given. | `tests/test_self_container.py` |
| [#89](https://github.com/monstercameron/EnglishScript/issues/89) Generators | Completed | Values can be given inside choices and nested loops, and files are read a line at a time. A generator cannot wait for a model or a person. | `englishscript/_generators.py`, `tests/test_generators.py` |
| [#90](https://github.com/monstercameron/EnglishScript/issues/90) Reactive cycles | Completed | `Keep` cycles that can never settle are refused before running. Cycles that depend on their values keep the check at run time. `Every` blocks can read a value at the start of the tick. | `tests/test_keep_cycles.py`, `tests/test_tick_memory.py` |
| [#91](https://github.com/monstercameron/EnglishScript/issues/91) Verified compilation | Partial | Lean builds check the identity of generated source, core and declared assumptions. Certification still covers only a closed integer subset. | `englishscript/native/lean.py` |
| [#92](https://github.com/monstercameron/EnglishScript/issues/92) Continuous systems | Partial | The integration solver refines bracketed crossings within a step. A crossing that leaves both endpoints on the same side can be missed. | `englishscript/libraries/dynamics.py` |
| [#93](https://github.com/monstercameron/EnglishScript/issues/93) Calculus | Partial | Integration now includes the logarithm of a positive variable. General symbolic integration remains open. | `englishscript/libraries/calculus.py` |
| [#94](https://github.com/monstercameron/EnglishScript/issues/94) Live upgrades | Partial | The upgrade checker compares one selected reaction body and its pins in isolation. General live chapter replacement remains incomplete. | `englishscript/_staged_migration.py` |
| [#95](https://github.com/monstercameron/EnglishScript/issues/95) Multilingual syntax | Partial | English and Spanish share a checked grammar for a subset of programs. Broader grammar coverage and diagnostics remain open. | `englishscript/_controlled_language.py` |
| [#96](https://github.com/monstercameron/EnglishScript/issues/96) Planning | Partial | Finite transitions support exact cumulative rewards, action limits and prior use. General rollout over application state remains open. | `englishscript/_horizon.py` |
| [#97](https://github.com/monstercameron/EnglishScript/issues/97) Mining specifications | Partial | The miner checks numeric candidates, including sums, after each assignment and inside branches. Loops, verb calls and imports get a final-state check. Drafting concepts from recurring patterns remains open. | `tests/test_mine_branches.py` |
| [#98](https://github.com/monstercameron/EnglishScript/issues/98) Program improvement | Completed | `improve` proves and times a replacement for a pure calculation, including branches, choices and helpers. Applying it requires the review digest and a fresh check. Loops and stateful verbs are refused. | `tests/test_evolution_transforms.py` |
| [#99](https://github.com/monstercameron/EnglishScript/issues/99) Simplification | Completed | `--simplify` removes unused values, repeated checks, unreachable branches and redundant policy rules. Each suggestion is shown only after a symbolic comparison proves it equivalent. | `tests/test_simplification_policies.py` |
| [#100](https://github.com/monstercameron/EnglishScript/issues/100) Civilization benchmark | Validation | A deterministic three-generation fixture exercises an institutional rule change. More realistic simulations and broader knowledge checks still need validation. | `tests/test_civilization.py` |

### Models and exact computation

| Issue and feature | Finding | What works and what remains | Source or test |
|---|---|---|---|
| [#110](https://github.com/monstercameron/EnglishScript/issues/110) Model tools | Completed | The typed tool adapters enforce permissions, read-only calls, budgets and rollback. Replay rejects changed results and inconsistent histories. Provider tests use local doubles. | `tests/test_tool_trace_consistency.py` |
| [#111](https://github.com/monstercameron/EnglishScript/issues/111) Semantic filters | Completed | Pure filters run first. A row ceiling or allowance bounds judge calls. Proofs preserve deterministic constraints and report judgment as empirical. | `tests/test_semantic_filter_certificate.py` |
| [#112](https://github.com/monstercameron/EnglishScript/issues/112) Checked calculations | Completed | Checked expressions reject unsafe or unproved candidates and validate typed inputs on every call. Date identity and order are supported. One verified expression matched 100,000 exact evaluations. | `tests/test_verified_input_types.py` |
| [#113](https://github.com/monstercameron/EnglishScript/issues/113) Evidence origins | Completed | The read, interpret, ask chain works as written. Origins follow values through verbs, answers, text and worked-out values, and the prover checks them. Properties and list items do not keep an origin. | `englishscript/_fallbacks.py`, `tests/test_method_origins.py` |
| [#114](https://github.com/monstercameron/EnglishScript/issues/114) Search guidance | Partial | The runtime checks each solution independently of judge ordering and rolls back its certificate with failed attempts. Connecting those records to the guarantee report remains open. | `tests/test_guided_find_certificate.py` |
| [#115](https://github.com/monstercameron/EnglishScript/issues/115) Semantic joins | Completed | Equality and exact numeric ranges narrow pairs before judging. A margin applies to each match and to the whole assignment; near ties are reported as ambiguous. | `tests/test_semantic_join_margins.py` |
| [#116](https://github.com/monstercameron/EnglishScript/issues/116) Reusable model operations | Completed | `Map each ... using <cache>` looks up a list and works out what is missing. `With confirmation of` and `Reuse confirmation for` carry an approval into a verb. | `tests/test_combinators_authored.py` |
| [#117](https://github.com/monstercameron/EnglishScript/issues/117) Semantic comparisons | Completed | Seven explicit comparisons, each in its own `If`. Consecutive comparisons of the same items are asked together. | `tests/test_semantic_comparison.py` |
| [#118](https://github.com/monstercameron/EnglishScript/issues/118) Reading semantic types | Completed | `must` rules are general exact conditions across fields, retried with the model and known to the prover. `should` rules stay a judge's opinion and are not retried. | `englishscript/_understand.py`, `tests/test_understood_rules.py` |
| [#119](https://github.com/monstercameron/EnglishScript/issues/119) Learned rules | Partial | A program can admit and withdraw a checked rule with signed host evidence. General model routing and replay remain open. | `englishscript/_checked_rules.py` |
| [#120](https://github.com/monstercameron/EnglishScript/issues/120) Multi-key sorting | Completed | Several stored keys, including cached judge scores, sort without judge calls. Things that tie follow their creation order. The prover keeps the length and members and proves the order. | `tests/test_multi_order.py` |

### Native execution and tooling

| Issue and feature | Finding | What works and what remains | Source or test |
|---|---|---|---|
| [#121](https://github.com/monstercameron/EnglishScript/issues/121) Native representation | Partial | Native lowering supports Boolean equality and inequality. Scheduling and replaceable procedure support remain limited. | `englishscript/native/ir.py` |
| [#122](https://github.com/monstercameron/EnglishScript/issues/122) World storage | Partial | An explicit host bridge maps checked scalar fields to native column tables. Ordinary programs do not select that storage automatically. | `runtime/libesrt.c` |
| [#123](https://github.com/monstercameron/EnglishScript/issues/123) Native builds | Partial | A relocated scalar project with imported chapters can produce a matching native binary. Full native application builds remain open. | `englishscript/native/build.py` |
| [#124](https://github.com/monstercameron/EnglishScript/issues/124) Parallel execution | Partial | The C11 backend can dispatch eligible counted integer additions to workers on request. General parallel loops and target portability remain open. | `tests/test_native_parallel.py` |
| [#125](https://github.com/monstercameron/EnglishScript/issues/125) Proof-based optimization | Partial | Native addition and subtraction fold known whole values only when operands and result fit the checked range. General interval evidence remains open. | `englishscript/native/llvm.py` |
| [#126](https://github.com/monstercameron/EnglishScript/issues/126) Native currency | Partial | Generic bulk money operations can select the exact cents kernel. Mixed and overflow cases keep the exact fallback. Automatic source-loop selection remains open. | `runtime/es_money.c` |
| [#127](https://github.com/monstercameron/EnglishScript/issues/127) Bounded concurrency | Completed | Positive bounds limit concurrent calls. FIFO output and transcripts survive reverse completion order. Cancellation stops new work and flags incomplete recordings. | `tests/test_concurrency_replay.py` |
| [#128](https://github.com/monstercameron/EnglishScript/issues/128) Performance reports | Partial | The report connects loop headers to native control flow and compiler remarks. The scalar representation cannot supply collection layout, aliasing or reaction evidence. | `englishscript/native/report.py` |
| [#129](https://github.com/monstercameron/EnglishScript/issues/129) Immediate native execution | Partial | The optional JIT can execute selected pure numeric revisions in isolation while old calls retain their pinned implementation. Unsupported procedures still use the interpreter. | `englishscript/native/jit.py` |
| [#130](https://github.com/monstercameron/EnglishScript/issues/130) Free-threaded Python | Partial | A list that repeats the same object runs in order to avoid competing writes. True parallel execution still needs partitioned world state and deterministic merging. | `tests/test_parallel_identity.py` |
| [#131](https://github.com/monstercameron/EnglishScript/issues/131) GPU execution | Partial | WebGPU supports approximate rank-one and rank-two arithmetic, rectification and matrix transpose. General tensor and differential-equation dispatch remain open. | `englishscript/native/compute.py` |
| [#132](https://github.com/monstercameron/EnglishScript/issues/132) MLIR | Partial | xDSL can execute selected shaped operations, rectification gradients and softmax. General model training and differential-equation lowering remain open. | `englishscript/native/tensor_mlir.py` |

### Auditability and reader research

| Issue and feature | Finding | What works and what remains | Source or test |
|---|---|---|---|
| [#135](https://github.com/monstercameron/EnglishScript/issues/135) Event history | Completed | Two active customers retain distinct counts and dates through rollback, replay and hypothetical changes. One victory list supplies map and dialogue checks against both original flags. | `tests/test_history.py` |
| [#136](https://github.com/monstercameron/EnglishScript/issues/136) Relationships | Completed | Identity, transfer, deletion, rollback and privacy match explicit reference queries. Ambiguous possessives now suggest both named and explicit forms. | `tests/test_relationship_hints.py` |
| [#137](https://github.com/monstercameron/EnglishScript/issues/137) Decision review | Partial | The host can verify reviewer attribution against the current decision, source and evidence. Collecting genuine reviews and managing reviewer trust are separate tasks. | `englishscript/_decision_view.py` |
| [#138](https://github.com/monstercameron/EnglishScript/issues/138) Reader study | Validation | Pinned exercises and scoring exist. Conduct a real pilot across the requested roles, report aggregate results and repeat after changes. | `tests/test_reader_study.py` |

## Native work

`runtime/` and `tests/test_native_*.py` contain experimental C and LLVM work. Verify the supported platforms, runtime behavior and complete build path before describing a native backend as complete.
