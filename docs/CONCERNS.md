# Risks and open questions

Two reviews of EnglishScript raised forty-two concerns. The first, of the reference and four of the examples, raised thirty, from compiler scalability to the language's dependence on English. The second, of the to-do list for the web, raised twelve about reactions and the page library. They were offered as architectural risks, not as confirmed defects. This document takes each one and says what is actually so: it was measured or probed against the compiler, and given a verdict.

A third review was adversarial: its task was to break the reference. It found twenty-four things to settle, four of them blockers. They are set out near the end, and they matter more than anything measured before them.

The initial measurements were made on 20 November 2026 (Windows on ARM64, Python 3.12). The verdicts and figures below were rechecked and remeasured on 23 December 2026 (Linux on ARM64, Python 3.12, compiler version 1.41.0). Where a November 2026 figure is kept for comparison, it is labelled with that date. These figures show the shape of a cost, not a cross-machine benchmark.

| Verdict | Meaning | How many |
|---|---|---|
| **Confirmed** | The risk is real today, and the evidence is given | 1 |
| **Partly** | Real, but narrower than stated, or partly addressed | 14 |
| **Handled** | The language already does what the concern asks for | 22 |
| **Not yet** | Would matter at a scale nothing has reached, or concerns something not built | 1 |
| **By design** | A deliberate choice, with a cost that is accepted | 4 |

## The ten that come first

After the three reviews in November 2026, ten things were put ahead of everything else. All ten are fixed, and each fix was checked with a program that showed the fault. `tools/research/review_blockers.py` and `tools/research/later_fixes.py` are those programs.

| | Issue | Standing |
|---|---|---|
| P0 | Numbers that are not whole were not said exactly | **Fixed.** The exact fraction is rounded, a half away from nothing. `Say 123,456,789,012,345,678,901 + 0.5.` says `123,456,789,012,345,678,901.5`. |
| P0 | A check for nothing was wrongly kept inside a loop | **Fixed.** What is known before a loop is not assumed for anything the loop can change. A chain of things can be followed with `While the spot is not nothing:`. |
| P0 | A name could also be an adjective | **Fixed.** A name may not be an adjective, nor begin with one, whichever comes first. Two kinds may not share a name or a plural. |
| P0 | Rules were checked at the wrong time, or not at all | **Fixed.** A rule holds from its own sentence on. It may read only written-out values, variables made with `always`, and the thing's own stored properties, so nothing can break it behind its back. The Python error is gone. Rules are also checked statically by `--prove` (and Lean 4 via `--prover lean`), and subkind rules are enforced when a thing is mutated as its parent kind. |
| P1 | Accepted sentences with two readings | **Fixed.** Six shapes are refused until brackets say which reading is meant: a filter followed by arithmetic, a second `whose` where a thing is being made, `whether` with `and` or `or`, `or else` beside arithmetic, `not` in front of `and` or `or`, and `the X of Y` when X is also a value in view. |
| P1 | The compiler's vocabulary lookup | **Fixed for plain sentences.** The old `defined_word` scan is gone; plain sentences no longer scale with the vocabulary. Defining hundreds of kinds with adjectives still grows faster than linear in `adjective_is_free` / `kind_visible` (see "What was measured"). |
| P1 | Reactions checked against every thing | **Fixed.** A sentence that changes one thing checks that thing. Ticking one card among 200 fell from 72 ms (November 2026) to 6.9 ms (December 2026). |
| P1 | Private names collide across chapters | **Fixed.** A name a chapter does not share is its own, and other files may use the word, for variables, verbs, adjectives, things and kinds alike. Two chapters that each keep a private `count`, a private verb `tidy` and a private kind `cell` run side by side. A name that files share still means one thing in the whole program. |
| P1 | No indexed collections | **Fixed.** Lists, sets and maps are built. Behind `whose <property> is <value>` there is an index: looking up each of 1,600 things took 2.3 s in November 2026 and 0.014 s in December 2026. |
| P2 | Few kinds of element on a page | **Done.** The page library now has thirty-five kinds, including landmarks, dialogs, expanders, toggles, checkboxes, sliders, tables, menus, canvases, code listings, a keyboard and a router, plus `Inside` blocks and encapsulated components. |

Two more things were built right after those ten, because the measurements asked for them.

**A reaction for when everything has settled.** `Whenever everything has settled:` is carried out once at the end of a turn, however much the turn changed. The to-do list now saves itself there and keeps its displayed state with `Keep` rules in `examples/tasks/showing.english`. On 200 cards, "Tick them all" took 13.1 seconds and saved the list 201 times in November 2026. In December 2026 it takes 7.5 milliseconds and saves once.

| One action on 200 cards | November 2026 (before) | December 2026 (current) |
|---|---|---|
| Tick one card | 72 ms, 1 save | 6.9 ms, 1 save |
| Type a letter in the Find box | 37 ms, 0 saves | 4.6 ms, 0 saves |
| Add a card | 66 ms, 1 save | 11.5 ms, 1 save |
| Tick them all | 13,110 ms, 201 saves | 7.5 ms, 1 save |

**Arithmetic and choices.** Remainders, rounding, whole powers, square roots, the larger and smaller of two values, and arithmetic on percentages are built, and so are fixed sets of choices (`A mood is one of sleepy, grumpy or content.`), tagged unions, records and generics. `examples/sorting.english` now uses lists; `examples/sha256.english` still builds bit operations and arrays from first principles on purpose (the `system` library also provides `the sha256 of`).

**Marks in the voice of a teacher.** Every refusal names its kind of mistake (spelling, punctuation, grammar and so on), gives the rule to remember and the section of the reference that teaches it, and, where the correction is certain, the corrected line. A misspelt word is answered with the word that was meant. Spanish controlled-language programs show their headings and rule texts in Spanish with exact line and column pointers ([LANGUAGES.md](LANGUAGES.md)).

**Then the rest.** After the ten, the remaining compiler, proof, native-code and tooling items were built. `tools/research/last_fixes.py` checks the core fixes, and [NATIVE.md](NATIVE.md), [PROOFS.md](PROOFS.md), [LANGUAGES.md](LANGUAGES.md) and [READER_STUDY.md](READER_STUDY.md) document the larger additions.

| What was asked for | What there is now |
|---|---|
| Kinds of problem, and something that always runs | `If the problem is a broken rule:` and 33 other built-in kinds, custom problem kinds, `Fail again.`, `Either way:`, `Together as one change:`, and undoable named steps (`Do as a step called "...":`, `Undo`). |
| Running a program's examples on their own | `--test` runs every `For example` with nothing said, asked or written; `For N generated cases with ...:` runs seeded property-based tests with shrinking; `--challenge` searches for counterexamples. |
| Seeing what set off what | `--trace` records each sentence and what triggered each reaction. `--decision` renders a source-linked HTML decision view, and `Explain` / `Explain what would have to change` give causal and counterfactual explanations at runtime. |
| Reactive dependencies | `Keep` keeps properties, variables and adjectives in step (in both directions when declared), and `Keep a <widget> for each ...:` keeps keyed lists in step. `examples/tasks/showing.english` has no tidying verb. |
| A verb with more than one shape | `To send a knight against a dragon:` and `To send a sum (money) to a knight:` both work. Two shapes with the same linking words are still refused. |
| A book beside the program | A book is looked for beside the file that uses it and beside the program, and refused if it is in both places. Chapters can be pinned with `--pin`. |
| Proofs of rules and promises | `--prove` checks rules, contracts, non-interference, lifecycles and UI invariants statically; `--prover lean` escalates to Lean 4, and `lean/Semantics.lean` proves a Lean model of the symbolic checker sound (the Python checker itself is tested, not proved). |
| Native speed and concurrency | `python -m englishscript native` compiles whole programs to C11/LLVM/Lean executables with column layout, proof-elided checks and multi-core `For each ... at the same time` ([NATIVE.md](NATIVE.md)). MLIR and WebGPU handle tensor kernels and long simulations. `Wait`, `Every`, `Meanwhile`, `At the same time`, `Whichever succeeds first` and `Try within` are built. |
| Other languages and reader evidence | Controlled Spanish (`Este programa está escrito en español.`) compiles, proves, tests and builds natively through one shared typed tree ([LANGUAGES.md](LANGUAGES.md)). A public reader study tests whether non-authors can predict and edit programs ([READER_STUDY.md](READER_STUDY.md); no results from people yet). |
| What tools needed from the compiler | `lint(..., notes=True)`, `englishscript.names(...)`, the reserved words, `--outline`, `--describe`, `--certificate` and the version number are public, and unsaved editor chapters are accepted. |

**Not done, and why.** In the Python interpreter, whole numbers are still kept as exact fractions so division and library contracts stay uniform; native compilation (`python -m englishscript native`) and LLVM JIT for rewritable loops handle speed-sensitive code instead. Bit operations on whole numbers (`and`, `or`, `xor`, shifts), times of day/time zones, an interactive step-through debugger, and a syntax-highlighting grammar or VS Code extension are not built. Loading arbitrary external Python libraries from a program remains refused by design.

## What was measured

Measured on 23 December 2026 (Linux on ARM64, Python 3.12.16) by running `tools/research/timing.py`, `tools/research/where_time_goes.py`, `tools/research/more_probes.py`, and `python -m englishscript native --optimize O2`.

| Question | Result (December 2026) |
|---|---|
| Compile time against program length | Linear: 183 to 219 microseconds a sentence from 1,000 sentences (0.183 s) to 16,000 (3.504 s). (250 sentences took 0.110 s including warmup.) |
| Compile time against vocabulary | Plain sentences no longer slow down with vocabulary (`defined_word` is gone). Defining many kinds with adjectives still grows faster than linear: 100 kinds take 0.079 s, 400 take 0.639 s, and 1,600 take 6.920 s. |
| Where that time goes | For 600 kinds (2.87 s total), the main cost is `adjective_is_free` (1.58 s with callees) and `kind_visible` (2.17 million calls, 0.65 s with callees), not parsing English phrases. |
| Compile time of the examples | All 42 examples (2,656 sentences without their chapters) compile in under 1 second total. The largest, `web_studio.english` (398 sentences), compiles in 92.0 ms; `sha256.english` (295 sentences) compiles in 144.2 ms. |
| Sentences carried out a second | In the Python interpreter: about 875,000/s for `Add 1 to the count.` (Python `Fraction`: 2,281,000/s; Python `int`: 34,555,000/s). 1,000,000 rounds take 1.11 s in the interpreter. Built with `native`, the same program takes about 5 ms, start-up included. With `--optimize O2` it takes under 1 ms, but that isn't a speed: the C compiler sees the answer and removes the loop, so 100,000,000 rounds take no longer. |
| SHA-256 throughput | `examples/sha256.english` hashes 300 bytes in 814 ms (~370 B/s) in the interpreter and in 7.1 ms (~42,000 B/s) when compiled with `native --optimize O2`, with identical output. |
| Finding a thing by a property | Indexed: 0.01 ms a lookup from 100 slots (0.001 s) to 1,600 slots (0.014 s; was 2.3 s in November 2026) and 6,400 slots (0.064 s). |
| Text, a letter at a time | Linear and cheap: 3.0 to 3.2 microseconds a letter up to 3,200 letters (0.010 s). |
| Fractions that grow | The sum of 1/k for k up to 2,000 takes 7 ms, though its denominator has 866 digits. |
| Limits | A `While` stops after 1,000,000 rounds (raised from 10,000). A verb may call itself 2,000 levels deep (raised from 200 in November 2026). `Repeat` has no limit (1,000,000 rounds take 1.11 s in the interpreter). Reactions stop at 200 levels and name the cycle. |

## The first thirty, one by one

### Scale

| Concern | Verdict | What is so | What it needs |
|---|---|---|---|
| Compiler scalability | **Partly** | Plain sentences compile linearly at about 183–219 µs each regardless of vocabulary size, and all 42 examples compile in under a second. Defining many kinds with adjectives still grows faster than linear (1,600 kinds in 6.92 s) because `adjective_is_free` and `kind_visible` scan visible kinds repeatedly. | Index adjective names by kind/visibility instead of scanning `kind_visible` on every kind definition. |
| Incremental compilation | **Not yet** | All 42 examples (2,656 sentences without chapters) compile in under a second. A chapter is read once per run, however many files use it. No compiled artifact cache exists yet. | Nothing until programs are much larger. Fixing kind/adjective definition scaling comes first. |
| Runtime performance | **Partly** | Indexed lookups (`whose <prop> is <val>`) and lists removed the quadratic search bottleneck (1,600 lookups in 0.014 s). Whole programs can now compile to native executables (`python -m englishscript native`, [NATIVE.md](NATIVE.md)) with column layout, multi-core `For each ... at the same time`, and proof-elided checks (`--report-perf`); rewritable loop verbs run via LLVM JIT, and tensor/simulation workloads compile through MLIR and WebGPU. A native build runs 1,000,000 loop rounds in about 5 ms (vs 1.11 s interpreted) and, with `--optimize O2`, hashes ~42,000 B/s in `sha256.english` (vs ~370 B/s interpreted). Programs using unsupported native features (models, files, web, pages) still run in the Python interpreter with exact fractions. | Broaden native coverage if interpreted programs become a real bottleneck. |
| Numeric representation | **By design** | Ordinary numbers and money stay exact fractions (`0.1 + 0.2` is `0.3`; native code stores small exact numbers in 16 bytes and money in exact cents, promoting on overflow). Opt-in `approximate` numbers/properties and 32-bit GPU floats cover continuous simulations and neural networks, with exact rounding back to money (`rounded to the nearest $0.01`). Intervals and domains (`[$0, ∞)`, `ℕ₀`) are supported. There are no bounded machine integers or bit operators. | Decide whether bit operations belong in the language or in a library (see section 14 of [SYNTAX.md](SYNTAX.md)). |

### Names and modules

| Concern | Verdict | What is so | What it needs |
|---|---|---|---|
| Name collisions | **Handled** | Two chapters sharing one name with different meanings is refused, and the message names the conflicting chapter. Private names no longer collide across chapters (`later_fixes.py`). Qualified chapter aliases (`Use the ... chapter as ...`) let callers disambiguate explicitly. | Nothing. |
| Module dependency management | **Handled** | Cycles are refused and named (`a -> b -> a`), imports are not transitive, chapters load once, `This chapter shares only ...` controls exports, sibling books beside the program work (`last_fixes.py`), chapter pins (`--pin`, `pinned "..."`) prevent silent changes, and project manifests (`project.english`) manage dependencies. | A shared shelf of books outside one project remains open (section 14 of [SYNTAX.md](SYNTAX.md)). |
| Module isolation | **Partly** | Private names are isolated per chapter and checked only against what that file can see. Role views and privacy annotations restrict data flow. Still, the world is one world: a chapter's rules and reactions apply across the program, and a shared variable can be `Set` by any file that can name it. | Acceptable for the current design; read-only shared variables could narrow mutation further if needed. |
| Verb overloading | **Handled** | One verb word may have several shapes told apart by their linking prepositions (`To send a knight against a dragon:` and `To send a sum (money) to a knight:`). Two shapes with the same linking words are still refused so dispatch never depends on runtime value types. | Nothing. |
| Reserved vocabulary | **Confirmed** | 96 words are reserved (`len(englishscript.KEYWORDS) == 96`), frozen and documented in [SYNTAX.md](SYNTAX.md). Newer features (`page`, `web`, `tensors`, etc.) add no reserved words, using contextual forms or library kinds instead. Everyday words like `name`, `number`, `more`, `new` and `list` remain reserved. | Keep the reserved list frozen and reserve new forms by position. |
| Case insensitivity | **By design** | Names are matched without regard to capitals (`smaug` finds `Smaug`, and a second `SMAUG` is refused). External JSON keys match ignoring case and punctuation, with explicit renaming via `For a <kind>, <property> is written "<key>".`. | Nothing. |
| Automatic pluralization | **Handled** | Two kinds that share a plural (`bus` and `buse`) are refused at compile time (`probes.py`, `more_probes.py`). Any kind can declare an irregular plural (`A child (plural children) has ...`). Regular plurals follow the stated rule. | Nothing. |
| Refactoring safety | **Partly** | `python -m englishscript rename` and the LSP server rename a symbol throughout a file (including a kind's plural and `a`/`an` adjustments) and refuse any rename that introduces a linter problem. A name that a chapter shares is renamed in the files that use the chapter too, or nothing changes. Files kept further from the chapter than its own folder and the ones beside or above it are not seen. | Rename across a whole project, wherever its files are. |

### Data

| Concern | Verdict | What is so | What it needs |
|---|---|---|---|
| Collections and indexing | **Handled** | Lists (`a list of ...`, `Add`, `Remove`, `item N of`, `Set item N of`, comprehensions `the list of ... for each ...`), sets (`a set of ...`), typed maps (`map from K to V`), stable multi-key ordering (`in [reverse] order of`), and automatic indexing behind `whose <property> is <value>` (1,600 lookups in 0.014 s) are all built. | Nothing. |
| Type-system expressiveness | **Handled** | Includes fixed choice sets, tagged unions with exhaustive `Depending on` narrowing, immutable value records, generic records and choice sets (`A result of any value type is one of: ...`), refinement types and math domains/intervals (`[$0, ∞)`, `ℕ₀`), subkinds (`A filter is a kind of button.`), behavioral contracts, single-use handles, verified evidence types, `permanent` and `private` properties, and checked `if any` optionals. | Nothing. |
| Binary and text processing | **Partly** | Remainders, rounding, powers, roots, `letter N of`, `letters A to B of`, `split by`, character predicates, text patterns (`looks like`), `the base64 of`, `the decoded base64 of`, and `the sha256 of` (`system` library) are built. Raw byte values and bit operations (`and`, `or`, `xor`, shifts) on whole numbers are still absent (`examples/sha256.english` still builds bit ops from halving and `is divisible by 2`). | Decide whether to add bit operations and byte buffers (section 14 of [SYNTAX.md](SYNTAX.md)). |
| Data serialization | **Handled** | `the json of <value>` serializes values, records, lists, maps and things (`the json of Smaug` gives `{"name": "Smaug", "age": 771}`), `<text> from json as <type>` parses typed JSON, `Ask ... as JSON` reads structured JSON input, `Ask the web` / `Send` map JSON with `is written "<key>"`, JSON resources load into fact tables, and `python -m englishscript migrate` runs proved upgrades on JSON record files. (`examples/tasks/keeping.english` keeps its plain line format by choice.) | Nothing. |
| Standard-library coverage | **Partly** | Eleven built-in libraries ship today: `page`, `web`, `sandbox`, `system`, `random`, `calculus`, `dynamics`, `tensors`, `decisions`, `service` and `vulkan`. Built-in remainders, rounding, powers, roots, calendar dates (`date`, `days after`, `days between`), physical units/measures, multi-currency money and probability distributions are included. Times of day, time zones, calendar arithmetic like "a month from now", and broader general-purpose modules (databases, compression, crypto beyond SHA-256) are not built. | Add times of day and time zones when programs need them (section 14 of [SYNTAX.md](SYNTAX.md)). |
| Memory management | **Handled** | Reference-checked `Remove`, automatic `if any` nulling, cycle support, and rollback on failed `Try` work as designed. Native builds reclaim memory via reference counting without GC pauses ([NATIVE.md](NATIVE.md)). Inside verbs, using a thing or variable after `Remove` is now refused at compile time (`"k" was removed on line 5 and cannot be used again on line 6.`). At top level, a variable holding a removed thing is still caught at runtime when a property is read. | Extend compile-time post-removal tracking to top-level variables if needed. |

### Effects and failure

| Concern | Verdict | What is so | What it needs |
|---|---|---|---|
| Error handling | **Handled** | 34 built-in problem kinds (`If the problem is a broken rule:`, `a division by zero`, `no web`, `no model`, etc.), custom problem kinds (`is a kind of problem`), `Fail again.`, `Either way:` cleanup blocks, `Together as one change:`, and undoable named steps (`Do as a step called "...":`, `Undo`, `To compensate for ...`) are built. | Nothing. |
| Function side effects | **Handled** | Verbs now have statically checked effect and frame contracts (`This verb changes nothing.`, `This verb produces no external effects.`, `This verb changes only ...`, `This verb never fails.`), library effect declarations, scoped effect handlers (`This verb needs a <contract>.`, `Using ... as the <contract>:`), static effect isolation in `Suppose:` and `Find ... where:`, and `--outline` read/change summaries. Worked-out values (`To work out`) still cannot mutate state, say, make things or call verbs, and are explicitly documented as allowed to read files. | Nothing. |
| Concurrency complexity | **Partly** | `Wait`, `Every`, `Meanwhile`, work with a name that can be waited for and stopped, `At the same time`, `Whichever succeeds first`, `For each ... at the same time`, `Try within`, supervised workers with pause/resume/rollback, multi-core parallel loops in native builds and free-threaded Python, and browser async (`Program.run_async`) are built and statically checked for race freedom. Conservative rules still refuse parallel loops that share mutable state, work with a name runs only in the interpreter (section 12.3 of [SYNTAX.md](SYNTAX.md)), and concurrent programs have not been stress-tested by outside users. | External real-world concurrent programs to test where the conservative rules chafe. |
| Foreign-function interface | **By design** | A program can only `Use` built-in modules in `englishscript/libraries/`, never arbitrary Python modules. Project packages (`project.english`) share English chapters, not Python code. | Keep the boundary; document library capabilities via effect declarations and `--describe`. |

### Tooling

| Concern | Verdict | What is so | What it needs |
|---|---|---|---|
| Diagnostics | **Handled** | Teacher-style diagnostics give the mistake category, advice, the rule, a reference section link, spelling suggestions and certain auto-fixes (`--lint`). Spanish controlled-language programs produce Spanish headings and rule texts pointing at the exact Spanish line and column ([LANGUAGES.md](LANGUAGES.md)). | Nothing. |
| IDE support | **Partly** | `python -m englishscript.server` provides LSP diagnostics, quick fixes, hover (`--explain` notes, definitions, math glosses), outline, go to definition (across chapters), completion (including math commands), rename and controlled-language formatting, tested on Windows and Linux (`tests/test_server.py`, 64 tests). There is still no syntax-highlighting grammar, no VS Code extension, no find references or workspace symbols, and the Neovim/Helix configs in [EDITORS.md](EDITORS.md) remain untested in those editors. | Test editor setups in real editors; add a syntax grammar and a small VS Code extension. |
| Testing infrastructure | **Handled** | `--test` runs `For example` checks standalone without I/O; `For N generated cases with ...:` runs deterministic SplitMix64 property-based tests (`--test --seed`) with shrinking; `--prove` and `--prover lean` verify rules and contracts statically; `--challenge` searches for counterexamples with `--replay-case`; `--eval` checks semantic concepts against held-out cases; `--certificate` summarizes all three tiers. | Nothing. |
| Debugging and observability | **Partly** | `--trace` prints each sentence and reaction cause; `--explain`, `--decision NAME` (source-linked HTML decision view), `--report-perf`, `--why LINE`, `--what-if-removed LINE`, `--diff`, `--describe`, `--outline` and runtime `Explain` / `Explain what would have to change` explain behavior and performance. There is still no interactive step-through debugger or runtime CPU profiler. | A step-through debugger or DAP adapter if programs grow complex enough to need one. |

### The shape of the language

| Concern | Verdict | What is so | What it needs |
|---|---|---|---|
| Ambiguous relationship inference | **Handled** | `treasures of Smaug` works only when exactly one property links them; two links are refused with both readings shown. The six extra two-reading sentence shapes found by the adversarial review are also refused. | Nothing. |
| Syntax verbosity | **Partly** | The bank comparison in `site/content/compare.md` is 117 words (16 lines) in EnglishScript versus 124 (30 lines) in JavaScript and 172 (45 lines) in Java. The old `whose panel is ...` repetition in `examples/tasks/layout.english` is gone thanks to `Inside <holder>:`, unnamed markup (`A link to "/" saying "Home".`), `Inside each <kind>:` and `Keep a <widget> for each ...:`. Dense algorithms remain wordier than symbolic languages, and [READER_STUDY.md](READER_STUDY.md) flags phrases to watch when human readers try the language (no human results yet). | Collect human reader-study results ([READER_STUDY.md](READER_STUDY.md)) and adjust any phrasing that misleads readers. |
| Sentence punctuation | **By design** | One sentence to a line, a period at its end, a colon and an indent for a block. A sentence ending in a closing quotation mark needs no period (kept deliberately in both English and Spanish). | Nothing. |
| English-language dependence | **Partly** | Controlled Spanish (`Este programa está escrito en español.`) now parses into a shared typed tree (`englishscript/_languages/ir.py`) and lowers with an exact source map so Spanish programs compile, prove, lint, test, format, build natively and run with Spanish diagnostics ([LANGUAGES.md](LANGUAGES.md)). The core compiler (`compiler.py`) is still English-first, specialized features (libraries, web pages, models, dynamics, concurrency, tensors) are still English-only, and no third human language exists yet. | Split `compiler.py` into a language-agnostic core and extend non-English coverage beyond the core subset (issue #95). |

## Reactions and the page library

A second review looked at the to-do list for the web (`examples/web_todo.english` and the book in `examples/tasks`) and raised twelve more concerns, about what happens when one change sets off others and a page has to keep up. These were measured on the real program, through the page library's stand-in page, with every write to an element and to storage counted.

Measured on 23 December 2026 (`tools/research/page_events.py`, Linux on ARM64, Python 3.12), after targeted reaction checks, `Keep` rules, and `Whenever everything has settled:`:

| One action, on a list of | 10 cards | 50 cards | 200 cards |
|---|---|---|---|
| Tick one card | 0.7 ms, 1 save | 1.9 ms, 1 save | 6.9 ms, 1 save (Nov 2026: 72 ms) |
| Type a letter in the Find box | 0.4 ms, 0 saves | 1.3 ms, 0 saves | 4.6 ms, 0 saves (Nov 2026: 37 ms) |
| Type a letter in the entry box | 0.4 ms, 0 saves | 1.3 ms, 0 saves | 4.8 ms, 0 saves (Nov 2026: 1.2 ms) |
| Add a card | 1.2 ms, 1 save | 3.3 ms, 1 save | 11.5 ms, 1 save (Nov 2026: 66 ms) |
| Tick them all | 0.7 ms, 1 save | 2.1 ms, 1 save | **7.5 ms, 1 save** (Nov 2026: 13.1 s, 201 saves) |

Ticking one card touches 7 to 8 elements of the page regardless of list size. With no `Whenever` in the program at all, ticking one card touches 2 elements and takes 0.09 ms among 10 cards, 0.87 ms among 200 cards, and 4.16 ms among 1,000 cards (December 2026).

In November 2026, before targeted reaction checking and `Whenever everything has settled:`, the runtime re-tested every watched adjective on every card before every mutating sentence, making one `Tidy` quadratic and "Tick them all" cubic (13.1 s and 201 saves on 200 cards). Those bottlenecks are gone.

| Concern | Verdict | What is so | What it needs |
|---|---|---|---|
| Event recursion | **Handled** | Section 9.5 fixes the order: a reaction runs after the sentence that set it off; changed things run in creation order; reactions to the same change run in written order (`A:First B:First A:Second B:Second A:Third B:Third`). Infinite reaction loops stop at 200 levels, undo the whole event, and now name the exact circle (`page_events.py`). Reaction loops that would re-ask a judge about the same evidence are also refused. | Nothing. |
| Redundant updates | **Handled** | Targeted reaction checking, `Keep` rules (`examples/tasks/showing.english`) and `Whenever everything has settled:` removed the quadratic and cubic recomputation. On 200 cards, "Tick them all" fell from 13.1 s and 201 saves (November 2026) to 7.5 ms and 1 save (December 2026). | Nothing. |
| Reactive dependencies | **Handled** | `Keep` keeps stored properties, variables and adjectives equal to expressions automatically, including bidirectional `Keep` (`When ... is changed: Adjust ..., preserving ...`), cycle detection, and prover support. `Keep a <widget> for each ...:` keeps keyed lists in step, and `Whenever a <kind>'s <property> changes:` watches stored properties. `examples/tasks/showing.english` has no `Tidy` verb. | Nothing. |
| UI and data coupling | **Handled** | Programs can keep data kinds separate from UI elements using `Keep`, encapsulated `Inside each <kind>:` components, named slots and `Keep a <widget> for each ...:` keyed lists (`examples/web_components.english`, `examples/web_async_demo.english`, `examples/web_counters.english`). `examples/web_todo.english` keeps task data on `card` by choice. | Nothing. |
| Transaction boundaries | **Partly** | Verified in `page_events.py` (December 2026): a failed handler still rolls back the world and redraws the page cleanly so page and world never disagree. Two limits remain: `Remember` stays in storage like a file write (now documented in [PAGE.md](PAGE.md)), and a rejected keystroke reverts out of the field. | Decide whether a refused keystroke should stay in the input box with an error state rather than reverting. |
| Event ordering | **Handled** | Reaction order is specified, and `Whenever everything has settled:` batches post-turn work once per event ("Tick them all" on 200 cards runs in 7.5 ms with 1 save). | Nothing. |
| Component reuse | **Handled** | Encapsulated components (`Inside each <kind>:`), named slots (`A notice has slots body and actions.`) and declarative keyed lists (`Keep a <widget> for each ...:`) with automatic cleanup on removal are built (`examples/web_components.english`, [PAGE.md](PAGE.md), [WEB.md](WEB.md)). | Nothing. |
| Rendering efficiency | **Handled** | Targeted diffing writes only changed elements (0.87 ms for 200 cards, 4.16 ms for 1,000 cards with no `Whenever`, December 2026), keyed lists update widgets in place, and `--build-hybrid` serves static reading routes as plain HTML without loading Pyodide until needed. | Nothing. |
| Accessibility | **Partly** | All seven original gaps are closed, and the library now adds `label` on fields/editors/menus, `caption`/`decorative` on pictures, compile-time declarations (`Every look meets WCAG AA contrast.`, `Every field has a label.`, `Every picture is captioned or decorative.`), `--strict-a11y`, and runtime inherited-contrast checks on visible elements ([PAGE.md](PAGE.md)). As documented there, these are focused checks: they cannot judge whether labels are helpful, and images behind text, filters, outside style sheets and browser focus after removal are not checked automatically. | Manual browser and screen-reader testing on real pages. |
| Debugging | **Partly** | `--trace` records every sentence and names which reaction was triggered by what change (`last_fixes.py`), and libraries or pages can receive the same trace as data; `--decision` lists checks and reactions in order. There is still no built-in live event inspector in the browser page. | An optional browser trace panel for page events if needed. |
| Persistence frequency | **Handled** | `Whenever everything has settled:` plus the change check in `examples/tasks/keeping.english` saves once per event that alters the list (1 save for "Tick them all" on 200 cards, down from 201 in November 2026) and 0 times while typing. | Nothing. |
| Asynchronous operations | **Handled** | `Use the web library.` (`Ask the web`, `Send`, browser `pyfetch`), `Wait`, `Every`, `Meanwhile`, `At the same time`, `Whichever succeeds first`, `Try within`, debounced and cancellable reactions (`after 250 milliseconds of stillness, stopping any earlier run:`), and `Program.run_async` in Pyodide are built (`examples/web_async_demo.english`, [WEB.md](WEB.md)). Loading, ready and failed states are modelled with tagged unions. | Work with a name (`Meanwhile, as "the lullaby":`) can be waited for and stopped, but not yet in native or `--build-web` builds (section 12.3 of [SYNTAX.md](SYNTAX.md)). |

### The priorities for this part

All five priorities from November 2026 are now done:

1. **Check reactions against what a sentence changes, not against every thing.** Done.
2. **A reaction for when things have settled.** Done (`Whenever everything has settled:`).
3. **The seven accessibility gaps.** Done, plus compile-time declarations, `--strict-a11y`, and live inherited-contrast checks.
4. **A property kept equal to an expression.** Done (`Keep`, including bidirectional `Keep` and `Keep a <widget> for each ...:`).
5. **A trace of events.** Done (`--trace`, with reaction causes).

## An adversarial review of the reference

In November 2026, a reviewer who had no part in designing the language was asked to attack the reference and all the examples as a draft specification, and to prove each complaint with a program. It found twenty-four things to settle, four of them blockers. Each of the four blockers was reproduced in `tools/research/review_blockers.py` and has since been fixed (re-verified on 23 December 2026).

### The four blockers

| Finding (November 2026) | What happened then | Current status (December 2026) |
|---|---|---|
| **A number that is not whole is not said exactly.** | `Say 123,456,789,012,345,678,901 + 0.5.` went through binary floating point and printed `123,456,789,012,345,683,968`. | **Fixed.** Rounds the exact fraction (half away from zero): says `123,456,789,012,345,678,901.5`, `$0.13`, `$0.38`, `$0.01`. |
| **A check for nothing is refused where the value changes.** | `If the spot is not nothing:` was refused inside a loop that updated `the spot`. | **Fixed.** Checks before a loop are dropped for variables the loop can change; chains work with `Repeat` and `While`. |
| **A name may also be an adjective, and the adjective wins.** | `Ancient` as a thing name collided silently with an `ancient` adjective; `ancient rival` parsed as a two-word loop variable. | **Fixed.** A name may not be an adjective or begin with one, in either declaration order; all four cases in `review_blockers.py` are refused at compile time. |
| **Rules are not checked when the reference says, and one case crashes.** | Rules ran retroactively, crashed with Python `KeyError` on later variables, and ignored changes to referenced adjectives/variables. | **Fixed.** Rules hold from their sentence on, refuse existing violations cleanly, and reject dependencies on mutable variables or adjectives at compile time. |

### The rest, in brief

These were the remaining findings from the November 2026 adversarial review, with their current status where settled:

| Severity | Finding |
|---|---|
| Major | **Accepted sentences with two readings.** **Fixed:** all six ambiguous shapes (filter + arithmetic, second `whose`, `whether` with `and`/`or`, `or else` beside arithmetic, `not` before `and`/`or`, and `the X of Y` colliding with a value) are refused until bracketed. |
| Major | **`the X of`** could be a value or a property depending on what was visible. **Fixed:** refused when both are in view. |
| Major | **Text is filled in when it is made, not when it is said**, which the reference stated the other way round. **Fixed** in the reference. |
| Major | **A block may reuse a kind's name for a variable or a role; the top level may not.** Documented in the reference. |
| Major | **The list of what counts as a check for nothing was incomplete**, and an `if any` property could not be given a `never` rule. Updated in the reference and prover (`or else` and `or else fail because` are now followed). |
| Major | **Chapters.** A thing of an unshared kind can still be removed by a file that cannot name its kind. A property can have two types in two files, though the reference says it has one meaning. |
| Major | **The reference never mentioned the page library**, and said one library came with the language. **Fixed:** [SYNTAX.md](SYNTAX.md) section 9.4 now names all eleven libraries. |
| Major | **Unbuilt designs collided with what was built.** **Fixed:** `raised to the power of` avoids `Add ... to`, and concurrency accounts for reactions and `Keep`. |
| Major | **The limit of 10,000 rounds depended on the data and could not be recovered from.** **Partly fixed:** the limit is now 1,000,000 rounds. |
| Minor | Longest-first name matching, `comes before` ordering and short-circuiting are now stated in the reference. Text tests now have `not` forms (`does not contain`, `does not start with`, `does not end with`). `Now Adder is pressed.` staying pressed until the next page sync is documented in [PAGE.md](PAGE.md). |
| Examples | `tournament.english` and the wrong comments in `roots`, `sha256` and `triangle` were mended. |

### What held up

The reviewer tried hard to break these and could not: the checks for nothing, against aliasing, loops, verbs, reactions, removal and both branches of a `Try`; what a failed `Try` puts back; the order and depth of reactions; the purity of `To work out`; the visibility of names across chapters; the refusal of "and" mixed with "or"; the strictness of pronouns and of `the <kind>`; and the layout rules.

### What this changes

The November 2026 review tested the core promise ("one meaning, or a refusal") and found four blockers and eight two-reading shapes. Those blockers and two-reading shapes are now refused at compile time. What remains open is no longer correctness of the core grammar, but scaling kind/adjective definitions, completing multi-file editor tooling, expanding non-English coverage beyond core Spanish, and testing the language with human readers outside the project ([READER_STUDY.md](READER_STUDY.md)).

## Found along the way

Six things turned up in November 2026 that were on neither list, and where each stands in December 2026:

1. **Two kinds may share a plural.** **Fixed:** refused at compile time, and irregular plurals can be declared with `(plural ...)`.
2. **A `While` stops after 10,000 rounds.** **Partly fixed:** it now stops after 1,000,000 rounds.
3. **A worked-out value may read a file.** **Still true** (`probes.py`), and now stated plainly in the reference so `To work out` is not mistaken for forbidding file reads.
4. **The compiler's slow function arrived with chapters.** **Partly fixed:** `defined_word` is gone and plain sentences scale linearly, but defining hundreds of kinds with adjectives still scales superlinearly in `adjective_is_free` / `kind_visible`.
5. **Private names collide across chapters.** **Fixed:** private names are isolated per chapter.
6. **Checking reactions costs as much as there are things.** **Fixed:** targeted reaction checks and `Whenever everything has settled:` removed the quadratic and cubic costs.

## The priorities for the first thirty

All five priorities set in November 2026 have been addressed:

1. **Lists that can be made, changed and indexed, and finding a thing without searching.** Done (lists, sets, maps and automatic `whose` indexing).
2. **The compiler's vocabulary lookup.** Fixed for plain sentences; kind/adjective definition scaling (`adjective_is_free` / `kind_visible`) remains for very large vocabularies.
3. **Private names that may repeat across chapters.** Done.
4. **Remainders, bounded integers and bit operations.** Remainders, rounding, powers and roots are built; bit operations remain open (section 14 of [SYNTAX.md](SYNTAX.md)).
5. **Kinds with colliding plurals.** Done.

The open priorities now are: human reader evidence ([READER_STUDY.md](READER_STUDY.md)), editor polish (syntax highlighting, real-editor testing), indexing `adjective_is_free` / `kind_visible` for large vocabularies, and widening non-English coverage ([LANGUAGES.md](LANGUAGES.md)).

## How to repeat this

The scripts are in `tools/research`. Each takes the folder of the repository:

```text
python tools/research/timing.py .             how compiling and running scale
python tools/research/where_time_goes.py .    which functions the compiler spends its time in
python tools/research/probes.py .             small programs, one for each claim above
python tools/research/more_probes.py .        a few more, and the compile time of each example
python tools/research/review_blockers.py .    the four blockers of the adversarial review
python tools/research/later_fixes.py .        private names, lists, the index, arithmetic and choices
python tools/research/last_fixes.py .         kinds of problem, kept values, verb shapes, test and trace
python tools/research/page_events.py .        what one click costs on the to-do page, and what a failure leaves
python tools/research/page_where_time_goes.py .   which functions one tick spends its time in
```

They print what they find and change nothing (except `probes.py`, which writes a small `probe_out.txt` in the current working directory; run it from a scratch folder if you want to keep the repository clean). The times will differ on another computer; the shapes should not. Run today they show the compiler as it is now, with the fixes in, so several of them no longer show the fault they were written to find: a probe that once ran to a wrong answer now ends in a refusal.
