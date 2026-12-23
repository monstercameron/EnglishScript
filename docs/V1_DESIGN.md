# EnglishScript 1.0 Design Specification

**Read this first:** This is the design from December 10, 2026, for version 1.0, which has been built. For the sentences the compiler accepts now, read [SYNTAX.md](SYNTAX.md).

**Target version:** `1.0.0` (`__version__ = "1.0.0"`, `SYNTAX_VERSION = "1.0.0"`)
**Baseline:** EnglishScript `0.1.0` (`docs/SYNTAX.md`, `docs/PROOFS.md`, `apps/bouncer/policy.english`) plus the six landed System 3 prover upgrades (tagged-union implications `if <cond>, <cond>`, symbolic collections, symbolic strings, path deduplication + deferred clauses, `is [not] a whole number` + `Each time round, <expr> gets smaller.`, and `This verb never fails.` / `This value never fails.`).

---

## Core Design Invariants

Every 1.0 feature obeys five inviolable rules:

1. **Effortless, idiomatic English.** Every new construct reads aloud as ordinary English to someone who has never programmed.
2. **One reading per sentence.** Whenever a phrase could be read two ways (e.g., colliding with a user-defined name, adjective, property, or verb), the compiler refuses it and shows both readings.
3. **Frozen reserved-word list.** `KEYWORDS` (`englishscript/compiler.py`) gains **zero** new reserved words. Every new form is recognized strictly by position and surrounding structure.
4. **Zero programmer jargon in diagnostics.** All compiler, linter, prover, and runtime messages speak in EnglishScript's own vocabulary. Never use any word from `tests/test_linter.py`'s `BANNED` list (`token`, `syntax`, `parse`, `invalid`, `illegal`, `unexpected`, `identifier`, `expression`, `statement`, `operator`, `string`, `boolean`, `null`, `exception`, `eof`) or implementation jargon (`type parameter`, `interface`, `monomorphize`, `taint`, `closure`, `lambda`, `quantifier`, `contravariant`, `SMT`, `refinement type`) in user-facing messages. Use `"property"` for things and `"field"` for records.
5. **Four-System Synergy & Soundness.**
   - **System 0** (deterministic English logic): owns all control flow, mutations, privacy boundaries, atomicity, and types.
   - **System 1** (`Judge`): bounded probabilistic judgments; privacy-checked and capability-checked.
   - **System 2** (`Ask the model`): structured generation with deterministic `where` validation and retry; privacy-checked and capability-checked.
   - **System 3** (`--prove`, `In every case`, `provably never/always`, `On success/failure`, termination, quantification, bilinear sign/fraction bounds): formally sound, reproducible, zero-dependency verification; whenever something exceeds the prover's reach, it honestly reports `"I can't tell"` and never falsely claims `"holds"`.

---

## Milestone 0.2 — Natural English Grammar Consolidation

### 1. Multi-Line Sentences

Long sentences (`Judge`, `Ask the model`, `This verb works only when`, `To ...:`, `Let ... whose ...`, `Add (...) to ...`) may wrap across multiple physical lines using indented continuation lines.

#### Lexical Rule
Let a sentence begin on physical line $L_1$ with leading-space indentation $I_1$.
- If the line ends with `.` or `:` (outside quotes and `#` comments), the sentence is complete. Any subsequent indented line after `.` remains a `stray_indent` error; any subsequent indented line after `:` opens a child block as in 0.1.0.
- If the line does **not** end with `.` or `:` (including when it ends with a closing quote `"`):
  - **Missing-colon preservation:** If $L_1$ begins with a block-opening starter (`If`, `Otherwise if`, `Otherwise`, `For each`, `Repeat`, `While`, `Try`, `Whenever`, `Depending on`, `Choose the answer by`, `Inside`, `Meanwhile`, `At the same time`, `Whichever`, `Every`, `Together as one change`) AND the immediately following deeper-indented line $L_2$ begins with a complete sentence starter (e.g., `Say`, `Let`, `Set`, `Add`, `Subtract`, `Multiply`, `Divide`, `If`, `While`, `Repeat`, `For each`, `Try`, `Stop`, `Skip`, `End`, `Now`, `Remove`, `Ask`, `Judge`, `Write`, `Fail`, `Wait`, `The answer`, `In every case`, `This verb`, `This value`, `By the end`, `On success`, `On failure`, `Each time round`, `Each recursive call`) AND $L_1$ is NOT missing an unclosed `(`: do **not** merge $L_2$ into $L_1$, so $L_1$ emits the exact `colon` diagnostic on line $L_1$ ("A sentence that opens a block ends with a colon").
  - Otherwise, inspect the immediately following physical lines:
    - A blank line immediately ends continuation.
    - Comment-only lines (`# ...`) are skipped while peeking only if the next code line has indentation strictly greater than $I_1$ (and no blank line intervened).
    - If the next code line has indentation $I_k > I_1$, join it onto the current sentence with a single space, repeating until a joined line ends with `.` or `:` (outside quotes/comments), or until a blank line or a line with indentation $\le I_1$ is reached.
- **Quote-ended single-line sentences preserved:** `Say "Hello."` followed at the same or lesser indentation by `Say "World."` still ends cleanly at its closing `"` with no trailing period needed.
- **Block-opening multi-line sentences:** When a multi-line sentence ends with `:` on line $L_k$, the sentence's own block indentation is $I_1$ (the indent of its first line), so its child block begins on $L_{k+1}$ at any indentation $> I_1$ (whether equal to or different from the continuation indent).
- **Accurate diagnostics:** Every token retains its own physical `(line, col)` so underlines and error locations highlight the exact physical line and column.
- **Unindented incomplete line:** A line without `.`, `:`, or `"` followed by a line at $\le I_1$ still emits the `period` diagnostic on $L_1$. Tabs remain refused everywhere (`tabs`).

#### Examples
```englishscript
Judge "Does this message ask for a password or security code?"
  about the customer note
  and let the asking (percent) be the chance.

To decide route for a desk
  with an urgency (percent)
  against a junk risk (percent), giving (route):
  If the urgency is at least 85%:
    The answer is deliver.
  The answer is hold.
```

---

### 2. Multi-Word Kinds

Kinds (entities, value records, choice sets, parameterized templates, interfaces, and constrained value types) may have multi-word names made of plain words (none reserved in `KEYWORDS`, up to `MATCH_WORDS = 12` words).

#### Syntax
```text
A | An <multi-word kind> [(plural <multi-word plural>)] has ... .
A | An <multi-word kind> [(plural <multi-word plural>)] is a kind of <multi-word kind>.
A | An <multi-word kind> [(plural <multi-word plural>)] is a record with ... .
A | An <multi-word kind> [(plural <multi-word plural>)] is one of ... .
```

#### Pluralization Rules
- **Automatic last-word pluralization:** Pluralize only the final word using the existing rule (and check irregular suggestions on the final word):
  - `bank account` → `bank accounts`
  - `purchase order` → `purchase orders`
  - `city bus` → `city buses`
  - `credit entry` → `credit entries`
- **Explicit irregular plural:** `(plural <multi-word plural>)` overrides automatic pluralization:
  - `A young child (plural young children) has ...`
  - `A store shelf (plural store shelves) has ...`
  - Singular and plural must differ (`A wild sheep (plural wild sheep)` is refused).

#### Namespace & Collision Rules
- **Adjective-vs-kind collision freedom:** No adjective word may equal OR begin any kind's singular or plural name, and no kind's singular or plural name may begin with an existing adjective word.
- **Suffix collisions with `also` and `starts`:** When parsing a definition starting with `A | An <words>`, prioritize `<existing-kind> also has` and `<existing-kind> starts with` over introducing a new kind, and forbid defining a new kind whose name is `<existing-kind> also` or `<existing-kind> starts`.
- **Prefix overlap between two kinds (e.g., `bank` and `bank account`):** Both may coexist because `bank` is not an adjective; longest-match resolves `bank account` / `bank accounts` whenever those full words appear, and `bank` / `banks` otherwise.
- **Complete coverage everywhere a kind may appear:**
  - Definitions: `has`, `also has`, `starts with`, `is a kind of`, `is <adj> when`, `can be <adj>`, `The <prop> of a <kind> is ...`, `A <kind>'s <prop> is ...`, `For a <kind>, <prop> is written "..."`
  - Bare roles in verbs and worked-out values: `To close a bank account:`, `To work out the risk (percent) of a bank account:`
  - Creation, lookup, and copying: `There is a <kind> called ...`, `There is a new <kind> ...`, `the <kind> called "..."`, `a <kind> whose ...`, `a copy of ...`, `Copy the <kind> properties from ... to ...`
  - Groups, loops, reactions, and components: `For each [<adj>...] <kind>:`, `For each <name> in <plural>:`, `Stop at this <kind>.`, `Skip this <kind>.`, `all [<adj>...] <plural>`, `the number of <plural>`, `the total <prop> of <plural>`, `the <prop> of each <kind> in <list>`, `Inside each <kind>:`, `Keep a <kind> for each ...:`, `Whenever a <kind> becomes <adj>:`, `Keep each <kind>'s <prop> as ...`, `This verb changes only each <kind>'s <prop>.`
  - Types & tests: `(<kind>)`, `(<kind>, if any)`, `(list of <plural>)`, `(set of <plural>)`, `(map from <K> to <kind>)`, `If x is a <kind>:`.
- **Article linting (`a` vs `an`):** Checks the phonetic start of the first word (`a bank account`, `an order item`).

---

### 3. Targeted Disambiguation at Built-In Phrase Boundaries

In 0.1.0, greedy longest-first name matching rejected valid sentences such as:
```englishscript
Let the word be "apple".
Let the word starts be 1.
If the word starts with "a":
  Say "starts with a".
```
(Note: `docs/SYNTAX.md` §3 lines 368–375 and any test expecting refusal of that exact example are updated for 1.0.)

#### Disambiguation Rule
When matching a multi-word variable, role, thing, or property name starting at token index $i$:
1. Collect all matching candidate names in view, ordered longest-first.
2. Check whether a shorter candidate $N_{\text{short}}$ ends immediately before a **known built-in phrase boundary** whose leading words match right there:
   - Text & pattern tests: `starts with`, `ends with`, `does not start with`, `does not end with`, `does not contain`, `does not match`, `comes before`, `comes after`, `contains`, `matches`
   - Ordering, filtering & membership: `in order of`, `in reverse order of`, `in order`, `in reverse order`, `is in`, `is not in`, `where`, `transformed by`, `kept by`
   - Equality phrases: `has the same values as`, `does not have the same values as`
   - Postfix value forms: `joined with`, `split by`, `trimmed`, `clamped between`, `rounded to`, `rounded up`, `rounded down`, `rounded`, `raised to the power of`, `in upper case`, `in lower case`, `from json as`, `with each`, `as a`, `as an`, `as text`, `as money`, `converted to`
   - Contract phrases: `as it was`, `stayed the same`
3. **Bounded, side-effect-free disambiguation (zero silent guessing):**
   - Only trigger a speculative check when a shorter match sits immediately before one of the known boundaries above (at most one boundary split per name site — never exponential backtracking).
   - Speculative probes run on a saved/isolated copy of compiler diagnostics (`notes`, `used`, `warnings`, `has_promises`) and commit only the winning reading.
   - If $N_{\text{long}}$ yields a complete valid reading and $N_{\text{short}}$ + boundary does **not**, choose $N_{\text{long}}$ (e.g., `Say the word starts.` → `the word starts`).
   - If $N_{\text{short}}$ + boundary yields a complete valid reading and $N_{\text{long}}$ does **not**, choose $N_{\text{short}}$.
   - If **both** yield complete valid readings, **refuse** the sentence showing both readings.
   - If **neither** yields a valid reading, report the clearest local diagnostic at the point of failure.

---

### 4. Possessives (`Orders' cursor`) & Plural/Article Ergonomics

#### Possessive Form
- For any non-reserved word ending in `s` or `S` (length $\ge 2$, excluding **every** word in `KEYWORDS` ending in `s`: `its`, `is`, `as`, `has`, `yes`, `less`, `plus`, `minus`, `times`, `items`, `becomes`, `towards`, `always`), a trailing apostrophe `'` or curly `’` immediately followed by whitespace, punctuation, or end-of-line is lexed as a possessive equivalent to `'s`:
  - `Orders' cursor` ≡ `Orders's cursor`
  - `James' balance` ≡ `James's balance`
  - `the boss' office` ≡ `the boss's office`
- Single-quoted strings (`'Orders'`) still begin with `'` and produce the existing helpful diagnostic ("Text goes between double quotes, not single ones.").
- Contractions (`isn't`, `don't`, `can't`) have a letter immediately after `'` and keep their existing contraction diagnostic.

#### Plural, Article & `whose` Ergonomics
- `some` is accepted as the article for any list property, set property, or plural-named property (`some line items (list of line items)`, `some tags (set of text)`).
- `whose <prop> are <expr>` and `whose <prop> is <expr>` are both accepted for plural/collection properties across all five `whose` positions: `There is ... called`, `There is a new ...`, value record construction (`a <record> whose ...`), `a copy of ... whose ...`, and tagged-union variant construction (`<variant> whose ...`).
- Record and tagged-union `whose` clauses accept commas, `and`, AND Oxford commas `, and whose` (matching `There is ... called`).
- Irregular plural hints inspect the last word of multi-word kinds (`A store shelf` hints `(plural store shelves)`).

---

### 5. Unified Pattern Matching (`Depending on`, `Choose the answer by`, Inline Conditionals)

Unify case parsing, narrowing, reachability, and exhaustiveness into one shared matching engine across all three constructs:

1. **Shared Case Engine (`Depending on` & `Choose the answer by`):**
   - Identical subjects and cases:
     - Choice sets & tagged unions with payloads (`For ready:`, `For idle or failed:`)
     - `yes or no` (`For yes:`, `For no:` — exhaustive when both covered)
     - Numbers, money, currencies, percentages (`For 5:`, `For 1 to 10:`, `For at least 80%:`, `For less than $0:`)
     - Dates (`For the date "2026-03-01":`, `For the date "2026-01-01" to the date "2026-12-31":`, `For before the date "2026-03-01":`, `For after the date "2026-03-01":`)
     - Text & patterns (`For "admin":`, `For an order code:`)
     - Multiple subjects (`Depending on state and role:`, `For (ready and "admin"):`)
     - Wildcard `anything`
     - Guards `, when <condition>` — **with single-variant payload narrowing active inside the guard** (e.g., `For ready, when state's count is more than 0:`) as well as inside the body and inside `Choose the answer by`'s `use <expr>`.
   - **Narrowing rule:** Payload narrowing applies only when a case matches a single variant for that subject (`For ready:`), never for multi-variant cases (`For ready or failed:`).
   - **Shared Exhaustiveness:**
     - Guarded cases (`, when <cond>`) never count toward exhaustiveness.
     - Continuous rational domains (judge chances `0%..100%`, plain numbers, money, currencies, percentages) check exact rational intervals: `0% to 50%` + `51% to 100%` is **not** exhaustive (gap `50%..51%`), whereas `at most 50%` + `more than 50%` **is** exhaustive.
     - Discrete domains check exact finite coverage: choice sets, tagged unions, `yes or no`, bounded whole-number constrained types (e.g., `A rating is a whole number between 1 and 3.` covered by `For 1:`, `For 2:`, `For 3:`), and Cartesian products for multi-subject matching.
     - In a returning verb or `To work out`, an exhaustive `Depending on` whose every branch leaves (`The answer is ...` or `Fail because ...`) counts as **always leaving** (no dummy `Otherwise:` required).
     - In `--lint`, a `Depending on` over a choice set or tagged union that omits variants and has no `Otherwise:` emits a clear style warning naming the missing variants.
2. **Inline Conditional Narrowing (`<then> if <cond>, otherwise <else>`):**
   - **Condition-first parsing:** When parsing an expression, the compiler scans ahead at bracket-depth 0 for a top-level `if ... , otherwise ...` split, parses `<cond>` **first**, then parses `<then>` under `<cond>`'s true-branch narrowing and `<else>` under `<cond>`'s false-branch narrowing.
   - Narrowing covers:
     - Tagged union variants: `Let n be state's count if state is ready, otherwise 0.` (and symmetrically `Let n be 0 if state is not ready, otherwise state's count.`)
     - Optional values (`if any`): `Let s be Tom's mount's speed if Tom has a mount, otherwise 0.`
     - Subkinds: `Let t be person's title if person is a paladin, otherwise "Guest".`
   - System 3 mirrors this exact narrowing on both branches.

---

## Milestone 0.3 — Four-System Boundaries, Refinement Types & Privacy

### 6. Constrained Value Types (Refinement Types)

A constrained value type names a base value type together with a rule that every value of that type must obey.

#### Syntax
```text
A | An <name> [(plural <plural>)] is a whole number [<numeric-constraint>].
A | An <name> [(plural <plural>)] is a number <numeric-constraint>.
A | An <name> [(plural <plural>)] is money <numeric-constraint>.
A | An <name> [(plural <plural>)] is <currency> <numeric-constraint>.
A | An <name> [(plural <plural>)] is a percent <numeric-constraint>.
A | An <name> [(plural <plural>)] is text <text-constraint>.
A | An <name> [(plural <plural>)] is a date <date-constraint>.
A | An <name> [(plural <plural>)] is a time <numeric-constraint>.
A | An <name> [(plural <plural>)] is a | an <existing-constrained-type> <constraint>.
```
Note: `money`, `<currency>` (e.g., `USD`, `EUR`), and `text` take **no** article (`A price is EUR that is never negative.`, `An email address is text matching an email pattern.`).

Exact unambiguous constraint grammar:
- `<numeric-constraint>`:
  - `between <lo> and <hi>` (inclusive; `<lo>`, `<hi>` are literals or `always` variables of the base type)
  - `that is <clause> [(and | or) <clause>]...` (brackets required if mixing `and` and `or`), where each `<clause>` is one of:
    - Positive/direct forms: `at least <v>`, `at most <v>`, `more than <v>`, `greater than <v>`, `less than <v>`, `between <lo> and <hi>`, `divisible by <v>` (plain number / whole number only; `v` must be nonzero), `always positive` ($> 0$), `always at least <v>`, `always at most <v>`, `always more than <v>`, `always less than <v>`, `always between <lo> and <hi>`, `one of <v1>, <v2> or <v3>`
    - Negated forms (no double negation — `never not` is refused): `never negative` ($\ge 0$), `never zero` ($\ne 0$), `never less than <v>`, `never more than <v>`, `never at least <v>`, `never at most <v>`, `never <v>`, `not <v>`
- `<text-constraint>`:
  - `matching a | an <pattern>`
  - `that is never empty` (length $> 0$)
  - `whose length is <length-clause> [(and | or) <length-clause>]...` (e.g., `whose length is between 3 and 32`, `whose length is at most 100`)
  - `that is one of <t1>, <t2> or <t3>`
- `<date-constraint>`:
  - `between <d1> and <d2>`
  - `that comes before <d>`, `that comes after <d>`, `that is at least <d>`, `that is at most <d>`

#### Examples
```englishscript
A count is a whole number.
An age is a whole number between 0 and 150.
An adult age is an age that is at least 18.
A quantity is a whole number that is never negative.
A positive quantity is a quantity that is always positive.
A discount is a percent between 0% and 100%.
A euro price is EUR that is never negative.
A positive amount is USD that is always positive.
An email pattern looks like some letters or digits, "@", some letters or digits, ".", and at least 2 letters.
An email address is text matching an email pattern.
A username is text whose length is between 3 and 32.
```

#### Disambiguation & Validation
- Checked after `is a kind of`, `is a record with`, `is one of`, and `is a kind of problem`.
- `whole`, `negative`, `positive`, `empty`, `matching` are **not** reserved words.
- **Pluralization:** Automatic last-word pluralization (or `(plural <plural>)`) allows `(list of ages)`, `(set of email addresses)`, `(list of positive amounts)`.
- **Compile-time satisfiability check:** Trivially unsatisfiable definitions (`between 10 and 5`, `an age that is more than 200`, `divisible by 0`) are refused at compile time.

#### Semantics Across All Four Systems
- **Subtyping & Container Invariance:**
  - A value of constrained type `T` is usable anywhere its base type is expected (arithmetic, comparisons, `Say`, roles expecting the base type).
  - Collections (`list of <T-plural>`, `set of <T-plural>`, `map from K to T`) are **invariant** in their element/value type (`list of quantities` cannot be passed where `list of numbers` is expected for mutation, preventing corrupting a refined list with `-5`).
- **Compile-time constant validation:** Any literal placed into `T` (`Let a (age) be 200.`, `Let q (quantity) be 1.5.`, `whose email is "bad"`, `starts with`) is refused at compile time.
- **Runtime enforcement everywhere a value enters `T`:** `Let`, `Set`, `Add`, `Subtract`, `Multiply`, `Divide`, `Set item`, `Add ... to <list/set>`, `Set the entry for`, `... and set <target> to the result.`, `Keep`, `There is`, `There is a new`, record/variant construction, and passing arguments to a verb/worked-out value expecting `(T)`. Any violation rolls back the active `Try:` / `Together as one change:` and raises recoverable `a broken rule`.
- **Safe conversion:** `<expr> as a | an <T>` returns `(<T>, if any)` (`nothing` on violation); `<expr> can be read as a | an <T>` is a condition. Works on base-type values (`raw as an age`) and text (`"25" as an age`).
- **JSON, `Ask`, & `Ask the model`:**
  - `from json as (<T>)` validates `T`'s constraint and returns `nothing` on violation.
  - `Ask` and `Ask the model` accept `(<T>)` directly; `Ask the model` retries (up to 2 more times) with a plain-English complaint citing `T`'s rule on violation.
- **System 3 Soundness:**
  - Because every live value of type `T` is guaranteed to satisfy `T`'s rule, System 3 **automatically assumes `T`'s constraint** on every parameter, variable, property, record field, and list element of type `T`.
  - Whenever a dynamic base-type value is converted/stored/passed into `T`, System 3 checks whether `T`'s constraint is proved; if not proved, System 3 **forks a recoverable failure path (`a broken rule`)** so `This verb never fails.` and `On failure` remain 100% sound, and `--prove` / `--lint` emit a suggestion with a counterexample.

---

### 7. Immutable (`permanent`) Entity Properties & Explicit Identity vs. Value Equality

#### Permanent Entity Properties
```text
A | An <kind> has a | an | some [permanent] [private | confidential] <property> (<type>), ... .
A | An <kind> also has a | an | some [permanent] [private | confidential] <property> (<type>), ... .
```
- `permanent` is **not** reserved; recognized after `a`/`an`/`some` in `has`/`also has` only if another word follows before `(`. May appear before or after `private`/`confidential`.
- **Complete compile-time immutability:** Refused on `Set`, `Add`, `Subtract`, `Multiply`, `Divide`, `Set item`, `Remove ... from`, `Remove item`, `Remove the first/last item`, `Set/Add/Subtract/Multiply/Divide/Remove the entry for`, `Shuffle`, `... and set <target> to the result.`, `Keep`, and `Copy the ... properties` (as destination).
- **Soundness against `Remove` & Aliasing:**
  - If a `permanent` `if any` property of thing `A` points at thing `B`, `Remove B.` is refused at runtime with `a refused removal` (identical to a non-optional property) so `A`'s permanent property is never silently cleared!
  - Reading a `permanent` list/set/map property yields a value copy (matching EnglishScript's value-copy collection semantics) so mutating a local variable initialized from it never mutates the entity's permanent property.
- **On value records:** Writing `permanent` on a record field is refused ("Every field of a record is already permanent.").
- **System 3:** Every `permanent` property of every live thing is guaranteed unchanged across all verb calls, loops, and reactions.

#### Explicit Identity vs. Value Equality
```text
<a_thing> is [not] the same <kind> as <b_thing>         # identity equality (same thing in the world)
<a_thing> is [not] the same thing as <b_thing>          # identity equality (any compatible kinds)
<a> has the same values as <b>                          # structural value equality
<a> does not have the same values as <b>                # negated structural value equality
```
- `same` and `values` are **not** reserved.
- **Identity (`is [not] the same <kind|thing> as`):**
  - Both sides must be non-nothing (checked if `if any`) things compatible with `<kind>` (or any compatible kind for `the same thing`).
  - Refused on value records and primitives ("A point is a record, not a thing in the world — compare records with 'is' or 'has the same values as'.").
- **Value Equality (`has / does not have the same values as`):**
  - Both sides must have the same compile-time type and be non-nothing (checked if `if any`).
  - For **things**: compares every stored property (structural `is` for values/containers, identity `is` for nested thing references) AND every stored adjective (`can be`), **excluding** `name` and `serial`. Two things of a shared parent kind with different concrete subkinds at runtime yield `no`.
  - For **records, tagged unions, primitives, lists, sets, maps, dates, times, choices**: structural value equality.
  - Plain `is` / `is not` retains 100% of its 0.1.0 behavior.

---

### 8. Explicit `provably never` / `provably always` Mandatory Compile-Time Invariants

#### Syntax
```text
A | An <kind>'s <property> is provably never <comparison-tail>.
A | An <kind>'s <property> is provably always <comparison-tail>.
```
- `provably` is **not** reserved; recognized strictly between `is` and `never`/`always` in a rule sentence.

#### Semantics
- **Placement:** A `provably` rule must appear in the file that defines `<kind>`, before any thing of `<kind>` is created (`There is`, `There is a new`) or mutated.
- **Mandatory compile-time verification:** Runs automatically on every compile (`compile_source`, `run`, `--test`, `--lint`, `--prove`).
- **Complete mutation coverage:** Every creation (`There is`, `There is a new`) and every mutation (`Set`, `Add`, `Subtract`, `Multiply`, `Divide`, `... and set <target> to the result.`, `Copy the <kind> properties`, `Keep`, `Remove` clearing an `if any` field) affecting any property mentioned in the rule MUST be **proved** by System 3 to preserve the rule.
- Any counterexample OR `"I can't tell"` result **fails compilation** with a hard `Promises` error showing the counterexample or proof blocker and concrete advice.
- Runtime enforcement remains active as defense-in-depth (including when things are deserialized by `Ask the web`).

---

### 9. Capability & Effect Declarations

Verbs may declare which external capabilities they may use or must avoid.

#### Syntax
```text
# Allow-list permissions (when ANY "may" line is present, ONLY listed categories are allowed):
This verb may ask a judge.
This verb may ask a model.
This verb may contact the web.
This verb may write files.
This verb may talk to the user.

# Explicit denials (may be written alone or alongside compatible "may" lines):
This verb uses no network.
This verb asks no judge.
This verb asks no model.
This verb asks no judge or model.
This verb writes no files.
This verb produces no external effects.
```

#### Unified Effect Model (5 Categories)
Every sentence and verb has a statically inferred set of transitive **actual effects** across five categories, plus a `reads_external` flag (reading files or external environment/clock):
1. `judge`: `Judge ...`, judge/grade worked-out values
2. `model`: `Ask the model ...`, model worked-out values
3. `web`: `Ask the web ...`, `Send ... to ...`
4. `files`: `Write ... to the file`, `Add ... to the file`, `Make the folder ...`, `Write base64 ... to the file`
5. `user`: `Say ...`, `Say ... to the error stream.`, `Ask ...` (from person), `page`/`vulkan` UI output verbs

Built-in library verbs declare their exact category set (`web` → `{web}`; `system` file-writes → `{files}`; `system` reads → `reads_external`; `page`/`vulkan` → `{user}`; `random` → empty external effects, world mutation only).

#### Static Call-Graph Enforcement
`actual_effects(V)` is computed as the least fixed point over direct sentences in `V`, all called verbs (including mutual recursion, interface calls using the interface's declared effect bound, and `Perform` using the first-class verb's declared effect bound), and all `Whenever` reactions triggered by `V`'s mutations:
- **Permission allow-list:** If a verb has **no** `This verb may ...` lines, no allow-list restriction applies (100% 0.1.0 compatible). If a verb has **one or more** `This verb may ...` lines forming permitted set $P$, then `actual_effects(V)` must be a subset of $P$ (any unlisted category among `{judge, model, web, files, user}` is statically refused!).
- **Denials:**
  - `uses no network` forbids `web`.
  - `asks no judge` forbids `judge`.
  - `asks no model` forbids `model`.
  - `asks no judge or model` forbids `judge` and `model`.
  - `writes no files` forbids `files`.
  - `produces no external effects` forbids **all five** categories (`judge`, `model`, `web`, `files`, `user`) AND forbids `Wait` / concurrency (`Meanwhile`, `At the same time`, `Whichever`, `Every`, `Try within/while`, `Try up to ... waiting`).
- Redundant compatible declarations (e.g., `This verb may ask a model.` + `This verb uses no network.`) are allowed; contradictory ones (`This verb may contact the web.` + `This verb uses no network.`) are refused at compile time.
- Diagnostics report the full call chain in plain English:
  `Check out says "This verb uses no network.", but it uses Fetch rate, which contacts the web on line 24.`

#### Verb & Worked-Out Value Head Declaration Order
At the head of a verb or `To work out` block, contract sentences appear in this clear, flexible order (groups in order, any order within a group):
1. Preconditions: `This verb works only when ...` / `This value works only when ...`
2. Capabilities & Frame: `This verb may ...`, `This verb uses no network.`, `This verb asks no ...`, `This verb writes no files.`, `This verb produces no external effects.`, `This verb changes only ...` / `This verb changes nothing.`
3. Totality & Termination: `This verb never fails.` / `This value never fails.`, `Each recursive call uses a smaller ...`
4. Postconditions: `By the end, ...`, `On success, ...`, `On failure, ...`

---

### 10. Constrained Model Generation (`where`)

#### Syntax
```text
Ask the model <question> [about <state>]
  and let [the] <name> (<type>) be the reply
  where <condition>.
```
- `where` is **not** reserved; recognized strictly after `be the reply` at the end of `Ask the model`.
- `<name>` is in scope inside `<condition>`. If `<type>` is `if any`, `<condition>` is checked only when the reply is not `nothing`, and `<name>` is narrowed to non-nothing inside `<condition>`.
- **Purity & Privacy:** `<condition>` must be pure System 0 (model/judge/web worked-out values are refused inside `<condition>`) and **must not read any protected (`private`/`confidential`) data** (preventing oracle leaks through retries!).

#### Runtime Semantics
1. Sends the request to the model listener (providing the constraint text in `shape["where"]` as a hint while never trusting the model).
2. Validates the reply against `<type>` (including pattern or constrained type).
3. Evaluates `<condition>` deterministically in System 0.
   - If `<condition>` evaluates to `no`, retries (within the 3-attempt budget: 1 initial + up to 2 retries) with the complaint: `Your reply did not meet the requirement: <condition text>.`
   - If `<condition>` itself raises a recoverable runtime problem (e.g., division by zero), that problem propagates out of `Ask the model` immediately (not swallowed as a retry).
4. If all 3 attempts fail validation, raises recoverable `a bad reply`. Only an accepted reply is cached in `world.answers`.

#### System 3 Integration
- Immediately after `Ask the model ... where <condition>.`, System 3 assumes `<condition>` holds (or `(reply is nothing) or (<condition>)` for an `if any` reply).

---

### 11. Data Disclosure Boundaries (`private` / `confidential` Fields & Static Protection)

#### Syntax
```text
A customer has a permanent identifier (text), a full name (text), a private password (text) and a confidential tax code (text).

A payment card is a record with:
  a last four (text).
  a private card number (text).
  a confidential security code (text).

A credential is one of:
  token with a private secret (text).
  guest.
```
- `private` and `confidential` are exact synonyms meaning **protected (non-disclosable)** data. Neither is reserved.
- Diagnostics use a dedicated category `"privacy": ("Privacy", "of privacy")` in `englishscript/lexer.py` (with zero jargon: `"private property"` for things, `"private field"` for records).

#### Complete, Airtight Static Protection Rules
The compiler tracks two orthogonal static properties:
- **Type-level `contains_protected(T)`:** True iff `T` is a kind, record, or tagged union that declares any `private`/`confidential` property/field, or (recursively) contains a record/tagged-union/list/set/map whose element or field type is `contains_protected`.
- **Value-level `protected(expr)`:** True iff `expr` holds or derives from protected data.

**Universal Compositional Propagation Rule:**
1. **Direct sources:** Reading a `private`/`confidential` stored property, record field, or variant payload produces `protected = True`.
2. **Whole-object sources:** Any value whose type has `contains_protected(T)` has `protected = True` as a whole value.
3. **One safe projection (and ONLY this one):** Reading a **non-private stored property or record/variant field** of a `contains_protected` value whose own field type is NOT `contains_protected` produces `protected = False` (e.g., `customer's full name` and `card's last four` are clean!). Reading a **worked-out property** propagates protectedness from the worked-out property's body expression (`The leak of a customer is its password.` is `protected = True`!).
4. **Universal propagation across EVERY other operation:** Any expression that reads a `protected` operand produces a `protected` result — including fill-ins, text ops, `the length/words/lines/letters/position/character code of`, `the base64/decoded base64/sha256 of`, arithmetic, `whether`, `as <type>`, `in order`, `where`, `transformed by`, `kept by`, `the total/average/largest/smallest`, `item N of`, `the first/last of`, `Pick from`, `the entry for`, `the keys/values of`, `the <prop> of each`, inline conditionals (either branch), and collection literals.
5. **No laundering into non-private storage (statically refused):**
   - Refused to store a `protected` value into ANY non-private entity property, non-private record field, non-private record copy field, or non-private tagged-union variant field (unless that field's declared type is itself `contains_protected`, e.g., `an account (bank account)` or `result of customer`).
   - Covers `There is`, `There is a new`, `Set`, `Add ... to <entity list/set>`, `Set item ... of <entity list>`, `Set the entry for <k> in <entity map> to <v>` (for BOTH `<k>` and `<v>`!), `... and set <prop> to the result.`, `Copy the ... properties`, and record/variant construction.
   - Local variables and local containers track `protected` flow-sensitively across `If` / `Try` (union on merge) and **to a fixed point across loops** (`While`, `Repeat`, `For each`) so a loop-carried assignment on iteration 1 is caught at a sink on iteration 2! Top-level variables are `protected` if ever assigned a `protected` value.
6. **Interprocedural tracking (verbs, worked-out values, interfaces, first-class verbs):**
   - Every verb and worked-out value computes:
     - `disclosed_roles`: roles that reach any disclosure sink (transitively). Passing a `protected` argument to a disclosed role is refused.
     - `returns_protected`: true if any `The answer is ...` directly returns protected data (e.g., from a global thing `Alice's password`).
     - `result_depends_on_roles`: roles flowing to `The answer is ...`.
   - **Interface dispatch:** Passing a `contains_protected` value (e.g., `bank account`) to an interface parameter already typed `(bank account)` is allowed (every conforming implementation sees `(bank account)` as `contains_protected`). Passing a `protected` plain value (e.g., `customer's password` of type `text`) to an interface parameter typed `(text)` is **refused** unless the interface promises no disclosure effects (`uses no network`, `asks no judge or model`, `writes no files` / `produces no external effects`).
   - **First-class verbs (`Perform`):** Passing a `protected` plain value into `Perform` is refused unless the first-class verb is typed `with no external effects` or `pure`.
7. **Complete List of Statically Blocked Disclosure Sinks:**
   - `Judge <question> about <state> ...` (both `<question>` and `<state>`)
   - `Ask the model <question> [about <state>] ... [where <cond>]` (`<question>`, `<state>`, AND `<cond>`)
   - `To work out ..., ask the model / judge / grade ...` (question and roles)
   - `Ask the web for <url> ...` (`<url>`)
   - `Send <payload> to <url> ...` (`<payload>` and `<url>`)
   - `Write <val> to the file ...`, `Add <val> to the file ...`, `Write base64 <val> to the file ...` (both `<val>` and path)
   - `the json of <val>` (refused directly on `protected` values)
   - `Fail because <val>.`, `or else fail because <val>`, `Fail because of ..., saying <val>.` (prevents laundering via `the problem`)
   - Local display (`Say` / `Say ... to the error stream.`) is allowed for local terminal debugging and is NOT treated as an external network/model/file disclosure sink. (Indirect control-flow timing/branching channels are explicitly outside static dataflow protection.)

---

### 12. Explicit Atomic Blocks (`Together as one change:`)

#### Syntax
```text
Together as one change:
  <sentences>
```
- `Together` is **not** reserved; recognized strictly at sentence start as `Together as one change:`.

#### Runtime Semantics
1. Snapshots the entire mutable world state before entering the block: things, stored properties, stored adjectives, live indices and uniqueness indices, `Inside each` component parts, top-level and outer local variables, lists/sets/maps, and PRNG state.
2. Executes sentences in order.
3. If **any** recoverable problem arises (including `a broken rule`, `Fail because`, `a division by zero`, or a failure inside a called verb or `Whenever` reaction), **every change made inside the block is atomically rolled back** to the pre-block snapshot before the problem propagates out — whether or not an enclosing `Try:` catches it.
4. `Stop.`, `The answer is ...`, `Skip`, and `Stop repeating.` leave normally, keeping committed changes.

#### Static Compile-Time Restrictions (Transitive)
Inside `Together as one change:`, the compiler statically refuses (directly or transitively through called verbs and triggered reactions):
- ALL five external effect categories (`judge`, `model`, `web`, `files`, `user` — including `Say` and `Ask`)
- All waiting & concurrency forms (`Wait`, `Meanwhile`, `At the same time`, `Whichever`, `Every`, `Try within`, `Try while`, `Try up to ... waiting ...`)
- `End the program.`
- Any mutation that triggers a debounced/async `Whenever` reaction (`, after <duration> of stillness` or a reaction that waits or performs external effects)
- `Perform` on any first-class verb not typed `with no external effects` or `pure`.

#### System 3 Integration
On every failure path exiting `Together as one change:`, System 3 restores every symbolic variable and entity property to its exact pre-block symbolic value.

---

## Milestone 0.4 — Deep System 3 Verification

### 13. Outcome-Specific Contracts (`On success` & `On failure`)

#### Syntax
At the head of a verb, returning verb, or `To work out` block:
```text
On success, <condition>.
On failure, <condition>.
```
- `On` is already in `PREPOSITIONS` and starts no sentence in 0.1.0.

#### Semantics
- **`On success, <condition>.`:** Verified on every normal exit path (`The answer is ...`, `Stop.`, or falling off the end). Supports `<value> as it was`, `<prop> stayed the same`, and `the answer`. Equivalent to `By the end, <condition>.`.
- **`On failure, <condition>.`:** Verified on every recoverable failure path (`Fail because ...`, `Fail because of ...`, `or else fail because ...`, `a broken rule`, `a division by zero`, uncaught failure from a called verb, or rolled-back `Together as one change:`).
  - Supports `<value> as it was` and `<prop> stayed the same`.
  - Refuses `the answer` ("There is no answer when a verb fails.") and `the problem` (a verb's failure contract states what holds about the world, independent of wording).
  - Mutating sentences that fail before committing (e.g., `a broken rule`, `a division by zero` while evaluating the right-hand side) are modeled soundly as NOT applying that failed mutation before raising.
  - If a verb never fails on any path, `On failure` holds vacuously (marked `(never fails)` in `--prove` / `--explain`).
- **Modular caller reasoning in System 3:**
  - On normal return, callers assume `On success` / `By the end`.
  - On **uncaught** failure propagation out of a call into a caller's own `On failure` check, System 3 assumes the callee's `On failure` contract! (Inside a `Try:` block, `Try:`'s own rollback already restores the pre-`Try` world on failure.)

#### Sound Bilinear & Sign/Fraction Reasoning (System 3)
To prove real financial and domain formulas (such as `base - (discount of base)` and `price converted to USD at exchange rate`) without returning `"I can't tell"` on simple products of two bounded unknowns, System 3 includes exact, sound nonlinear bound inference:
- **Sign products:** If $a \ge 0$ and $b \ge 0$, infer $a \cdot b \ge 0$; if $a > 0$ and $b > 0$, infer $a \cdot b > 0$; if $a \le 0$ and $b \ge 0$, infer $a \cdot b \le 0$.
- **Unit-fraction / percentage scaling:** If $0 \le p \le 1$ (e.g., `0% <= cut <= 100%`) and $b \ge 0$, infer $0 \le p \cdot b \le b$ and consequently $0 \le b - p \cdot b \le b$!
- **Interval-product corners:** When both $a \in [l_a, u_a]$ and $b \in [l_b, u_b]$ have finite linear bounds, infer $a \cdot b \in [\min(l_a l_b, l_a u_b, u_a l_b, u_a u_b),\ \max(l_a l_b, l_a u_b, u_a l_b, u_a u_b)]$.
- Anything beyond these sound rules still honestly yields `"I can't tell"`.

---

### 14. Recursive Termination (`Each recursive call uses a smaller <expr>.`)

#### Syntax
At the head of a verb or `To work out` block:
```text
Each recursive call uses a smaller <expression>.
```
- `Each` is reserved and starts only `Each time round,` inside loops — zero ambiguity at the head of a verb or `To work out`.
- `<expression>` must be pure (no external effects or model calls) and evaluated over the entry roles/state.

#### Sound Well-Foundedness Proof Rules (System 3)
1. **Numeric measure** (`<expression>` has type `number`, including `the number of items in <list>` and `the length of <text>`):
   At every direct recursive call site, System 3 substitutes the call-site arguments (in the call-site symbolic state) into `<expression>` to obtain $M_{\text{call}}$, and proves BOTH:
   - $M_{\text{entry}} \ge 0$ under the path condition reaching the call, AND
   - $M_{\text{call}} \le M_{\text{entry}} - 1$ (which is equivalent to $M_{\text{call}} < M_{\text{entry}}$ whenever both are proved whole numbers).
   This guarantees termination over exact rationals (`Fraction`) in at most $\lfloor M_0 \rfloor + 1$ steps.
2. **Structural measure** (`<expression>` is a role of a self-referential record or choice set):
   At every direct recursive call site, System 3 proves the passed argument is a strict sub-part (direct or chained payload/record field) of the entry role (e.g., `the e's left` inside `For sum:`). Since records and choice sets are immutable finite trees, strict sub-part descent always terminates.
3. **Inductive postconditions:** Once termination is checked alongside `By the end` / `On success`, System 3 uses the verb/value's own `By the end` contract inductively at recursive call sites (just as loops use `Each time round`).
4. **Indirect & mutual recursion soundness:** If the body participates in a mutual recursion cycle ($A \to B \to A$) OR contains an indirect call (`Perform` or interface dispatch `In provider, ...`), System 3 honestly reports `"I can't tell"` rather than falsely proving termination.
5. **Unsupported measure type:** Refused at compile time ("Write a number, a list or text size, or a record or choice role that contains itself after 'Each recursive call uses a smaller'.").

---

### 15. Collection & World Quantification and Uniqueness

#### Quantified Conditions (Unambiguous Grammar)
Allowed everywhere a condition may appear (`If`, `While`, `In every case`, `This verb works only when`, `By the end`, `On success`, `On failure`, `Each time round`, `where`):

```text
# 1. Direct property or adjective over a bare kind (no trailing filter before 's!):
every [<adj>...] <kind> is [not] <comparison-tail>
every [<adj>...] <kind>'s <property> is [not] <comparison-tail>
every [<adj>...] <kind> has a | an | no <property>

no [<adj>...] <kind> is <comparison-tail>
no [<adj>...] <kind>'s <property> is <comparison-tail>
no [<adj>...] <kind> has a | an <property>

at least one [<adj>...] <kind> is [not] <comparison-tail>
at least one [<adj>...] <kind>'s <property> is [not] <comparison-tail>
at least one [<adj>...] <kind> has a | an | no <property>

# 2. Filtered group property or existence:
the <property> of every [<adj>...] <kind> [of <thing>] [whose ...] is [not] <comparison-tail>
the <property> of no [<adj>...] <kind> [of <thing>] [whose ...] is <comparison-tail>
the <property> of at least one [<adj>...] <kind> [of <thing>] [whose ...] is [not] <comparison-tail>
there is a | an [<adj>...] <kind> [of <thing>] [whose ...]
there is no [<adj>...] <kind> [of <thing>] [whose ...]

# 3. Direct & general quantification over lists and sets:
every <word> in <list-or-set> is [not] <comparison-tail>
no <word> in <list-or-set> is <comparison-tail>
at least one <word> in <list-or-set> is [not] <comparison-tail>

for every <word> in <list-or-set>, <condition>
for no <word> in <list-or-set>, <condition>
for at least one <word> in <list-or-set>, <condition>
```
- `<word>` in list/set quantification is a single plain non-reserved word not already in view, bound as `<word>` / `the <word>` inside the predicate.
- **Empty-collection semantics:** `every` and `no` hold when the collection/group is empty; `at least one` is false when empty.
- **Disambiguation:** `no`, `at`, `for` are reserved; `every` starts a quantified condition only when followed by a kind (or adjective + kind) or `<word> in <list-or-set>` (a variable named `every` keeps working in `every is 5`).

#### World Uniqueness Rules
```text
No two <plural kind> may have the same <property>.
Provably, no two <plural kind> may have the same <property>.
```
- Top-level definition; `<property>` must be a stored, hashable property of `<kind>` (`list`, `set`, and `map` properties are refused as uniqueness keys).
- **Subkind coverage:** A uniqueness rule on a parent kind applies across all live instances of that kind AND all of its subkinds.
- **Placement:** `Provably, no two ...` must appear in the file that defines `<kind>`, before any thing of `<kind>` is created or mutated.
- **Runtime enforcement:**
  - Checks existing live instances at the rule sentence, and every subsequent `There is`, `There is a new`, `Set`, `Add`, `Subtract`, `Multiply`, `Divide`, `Copy the <kind> properties`, and `... and set <prop> to the result.`.
  - Two things both having `nothing` for an `if any` property do **not** collide.
  - On violation: rolls back and raises recoverable `a broken rule`.
  - Backed by a live uniqueness index in `World` (snapshotted and rolled back on `Try:` / `Together as one change:` and pruned on `Remove`).
- **System 3 Verification:**
  - **Quantified promises:** Derives `every <kind>'s <prop> ...` from `never`/`always`/`provably` rules and constrained property types; proves over concrete finite worlds and via duality (`every K P` $\equiv$ `no K (not P)`); proves `at least one` via witnessing; proves universal list facts from `all ... where <cond>`, literal lists, or `Each time round`; reports `"I can't tell"` otherwise.
  - **Uniqueness proofs:** Checks initial `There is` things statically; allows self-assignment (`Set t's p to t's p`) and setting an `if any` property to `nothing`; proves `There is a new` / `Set t's p to x` whenever the path condition establishes `no <kind>'s <prop> is x` or `there is no <kind> whose <prop> is x` (or proves `x` differs from every known instance); with `Provably, no two ...`, any unproved creation or mutation fails compilation with a hard `Promises` error.

---

## Milestone 0.5 — Large-Scale Composition

### 16. Parameterized Generic Records & Choice Sets

#### Syntax
```text
# Single placeholder:
A | An <name> [(plural <plural>)] of any <param> type is a record with:
  <field lines>
A | An <name> [(plural <plural>)] of any <param> type is a record with <fields>.

A | An <name> [(plural <plural>)] of any <param> type is one of:
  <variant lines>

# Multiple placeholders:
A | An <name> [(plural <plural>)] of any <p1> type and any <p2> type is a record with:
  <field lines>
```
- Inside fields/variants, reference placeholders as `(<param> type)`, `(list of <param> type)`, `(set of <param> type)`, `(map from text to <param> type)`, `(<param> type, if any)`.
- With **exactly one** placeholder, `that type` is also accepted everywhere `<param> type` is accepted, plus `a <field> of that type` as shorthand for `a <field> (that type)`. With 2+ placeholders, `that type` is refused (`This record takes more than one kind of value; write "(first type)" or "(second type)" instead of "that type".`).
- **Instantiation syntax:**
  - `(result of customer)`, `(result of bank account)`, `(page of product)`, `(pair of text and number)`, `(list of pages of product)`.
  - **Nested & optional disambiguation:**
    - `(result of text, if any)` = an optional `result of text` (the result itself may be `nothing`).
    - `(result of (text, if any))` = a `result` whose inner value may be `nothing`.
    - `(result of (page of order))` = nested parameterized type (brackets required around nested parameterized or `if any` arguments!).
- **Construction:**
  - Records: `a page of product whose entries are items ...` (or `a page whose ...` when the expected type is already known from `Let`, `Set`, role, or `giving`).
  - Choice sets: `success whose value is the customer`, `failure whose reason is "Not found."` resolved from expected type, just like shared choices in 0.1.0.
- **Termination & Safety of Instantiation:**
  - **No non-regular polymorphic recursion:** A parameterized type `G` of `T` may refer recursively only to `G of T` with identical arguments (e.g., `box of (list of that type)` inside `box` is refused at compile time to guarantee finite instantiation).
  - **Hashability:** Determined recursively on the instantiated fields (e.g., `result of text` is hashable and valid as a map key; `page of product` contains a list so it is not hashable as a map key).
  - **Scope:** Parameterized definitions apply to records and choice sets only (not verbs or worked-out properties; trying to define a parameterized verb is refused clearly).
  - **Lazy concrete instantiation:** Each distinct instantiation produces a concrete `Record` / `ChoiceSet` keyed canonically, so `Depending on`, `Choose the answer by`, inline narrowing, `a copy of`, `is`, JSON, `Ask the model`/`Judge`, privacy (`contains_protected`), chapter sharing (`This chapter shares only result, page.`), and System 3 all work automatically and soundly.

---

### 17. Behavioral Interfaces (Contracts) with System 3 Verification

#### Syntax
```text
# 1. Required abilities:
A | An <contract> must know how to:
  <verb-signature>.
  work out the <name> (<type>) [<prep> a | an <role>]... .

# 2. Optional behavioral promises (must appear BEFORE any implementation or use of <contract>):
A | An <contract> must promise that:
  For <verb-name>:
    This verb works only when <condition>.
    This verb may ... / uses no network. / asks no ... / writes no files. / produces no external effects.
    This verb changes only ... / changes nothing.
    This verb never fails.
    By the end, <condition>.
    On success, <condition>.
    On failure, <condition>.
  For the <value-name>:
    This value works only when <condition>.
    This value never fails.
    By the end, <condition>.

# 3. Conformance (Form A — inline named provider; Form B — chapter alias):
<Name> is a | an <contract>:
  To <verb ...>:
    ...
  To work out ...:
    ...

Use the stripe chapter as Stripe.
Stripe is a | an <contract>.
```
- Within one contract, each required verb name must be unique (no overloaded verb shapes in the same contract), and worked-out value promises use `For the <value-name>:` with `This value ...` headers — eliminating all ambiguity.
- `A <contract> must promise that:` must appear before any provider implements or uses `<contract>`.
- Diagnostics never emit the word `"interface"` (use `"contract"` or `"<Name> does not fulfill <contract>"`).

#### Calling Through a Contract
- `<contract>` is a first-class type (`(payment provider)`, `(list of payment providers)`).
- Providers (`Stripe`, `Local Ledger`) are values of type `(<contract>)`.
- Member calls use existing qualified syntax (section 16.3):
  - Verb: `In the provider, charge final usd from (the shopper's account) and let outcome be the result.`
  - Worked-out value: `the provider's fee for final usd`

#### Static Verification at Conformance (`Local Ledger is a payment provider`)
1. **Signature conformance:** Every required verb and worked-out value exists with matching words, prepositions, role types, and return type. Role **names** may differ between the contract and implementation; the checker aligns roles by position/preposition and renames contract conditions accordingly before checking!
2. **Effect conformance:** For every member with effect constraints in `must promise that:`, the implementation's inferred `actual_effects` must stay within the contract's allowed effects.
3. **Frame conformance:** If the contract specifies `This verb changes nothing.` or `This verb changes only <targets>.`, the implementation's mutations — **including mutations to the provider's own chapter-level variables and things** — must stay within those targets.
4. **Behavioral & totality conformance (System 3):**
   - **Preconditions:** Every `works only when` precondition of the implementation must be **implied** by the contract's `works only when` preconditions (implementations may accept more inputs, never fewer!).
   - **Totality:** If the contract promises `This verb never fails.` / `This value never fails.`, System 3 proves totality of the implementation.
   - **Postconditions:** System 3 proves that the implementation satisfies every `By the end`, `On success`, and `On failure` promise in `must promise that:`.
   - Any failure or `"I can't tell"` refuses conformance at compile time.

#### Modular Call-Site Reasoning
- When a caller invokes a member through `(<contract>)`:
  - If the contract declares `must promise that:` for that member, System 3 checks its preconditions and assumes its postconditions, frame, totality, and effect bounds.
  - If a contract omits `must promise that:` (or omits a frame/effect bound on a member), callers conservatively treat that member as having unknown mutations, possible failure, and unrestricted external effects (so it is refused inside `Together as one change:`, `This verb uses no network.`, `This verb never fails.`, etc.).

---

### 18. Declarative Collection Filtering & Pure First-Class Verbs/Transforms

#### A. Declarative Collection Filtering (`where`)
```text
all [<adj>...] <plural kind> [of <thing>] where <condition>
<list-or-set> where <condition>
<list-or-set> where each <word> <condition>
all [<adj>...] <plural kind> [of <thing>] where each <word> <condition>
```
- **Subject binding:**
  - Without `each <word>`: `it` / `its` (and `the <kind>` for a kind/record collection when `<kind>` is not already in view) refers to each element. If another thing is already in view outside `where` and `it`/`its` is used, refused with a pointer to `where each <word> ...`.
  - With `each <word>`: `<word>` is a **single plain non-reserved word** not already in view. It is bound as `<word>` / `the <word>`, and `<condition>` starts immediately at `<word>` (e.g., `the prices where each price is more than $10`, `all orders where each entry's total is at least $50`).
- **Placement & Precedence (zero collision with `Ask the model ... where` or `+ - * /`):**
  - Unbracketed `<collection> where ...` is allowed ONLY as the whole value of `Let`, `Set`, `The answer is`, `For each <x> in ...:`, or inside brackets `(...)`. Inside `Ask the model ... about (<coll> where ...) and let ... where ...`, brackets keep the two `where` clauses completely separate.
- **Return type:** `all <plural> where ...` → `list of <plural>`; `<list> where ...` → same list type; `<set> where ...` → same set type.
- **System 3:** Records that every element of the filtered collection satisfies `<condition>` and that its count is at most the source collection's count.

#### B. Pure First-Class Verbs & Transforms (Effect-Safe Signatures)
```text
# Types (commas + "and" for 3+ roles):
(verb taking (<t1>) [, (<t2>)]... [and (<tn>)] [, giving (<ret>)] [<effect-bound>])
(verb taking nothing [, giving (<ret>)] [<effect-bound>])
(pure verb taking (<t1>) [, (<t2>)]... [and (<tn>)], giving (<ret>))
```
Where `<effect-bound>` is one or more of `using no network`, `asking no judge`, `asking no model`, `asking no judge or model`, `writing no files`, `with no external effects`.

```text
# Forming a first-class value:
the verb <verb-name>
the worked-out value <value-name>

# Invoking a first-class verb (arguments in the verb's To-definition role order):
Perform <verb-val> [with <a1> [, <a2>]... [and <an>]].
Perform <verb-val> [with <a1> [, <a2>]... [and <an>]] and let [the] <x> be the result.
Perform <verb-val> [with <a1> [, <a2>]... [and <an>]] and set <target> to the result.
Perform <verb-val> [with <a1> [, <a2>]... [and <an>]] and ignore the result.

# Invoking a pure verb as an expression:
the result of <pure-verb> [with <a1> [, <a2>]... [and <an>]]

# Declarative collection operations with 1-arg pure verbs:
<list> transformed by <pure-verb>          # (T -> U) -> (list of U-plural); refuses U = yes or no or if any unless list supports it
<list-or-set> kept by <pure-predicate>     # (T -> yes or no) -> filtered list/set of T
```
- **Precedence:** Inside a condition or arithmetic, a multi-argument `the result of <fn> with <a1> and <a2>` must be wrapped in `(...)` so `and` cannot collide with boolean `and`.
- **Name collisions:** `perform` and `verb` are not reserved; if a program defines a verb `perform` or variable `verb` that collides at a site, refused showing both readings.
- **Argument order:** Positional, matching the exact order roles were declared in the `To` / `To work out` header.
- **Coercion:** A `the worked-out value <v>` (whose body is pure) fits both `(pure verb taking ..., giving ...)` and any compatible `(verb taking ..., giving ...)`!
- **Soundness Rules:**
  1. **Effect soundness:** `the verb f` fits an effect-bounded type only if `actual_effects(f)` satisfies every bound. `(pure verb ...)` requires `changes nothing`, `actual_effects == empty`, `reads_external == False`, and no `Wait`/concurrency.
  2. **Frame soundness:** Inside any verb declaring `This verb changes nothing.` or `This verb changes only ...`, `Perform` is allowed ONLY on `(pure verb ...)` (never an arbitrary mutating first-class verb!).
  3. **Atomicity soundness:** Inside `Together as one change:`, `Perform` is allowed ONLY on `(verb ... with no external effects)` or `(pure verb ...)`, and `with no external effects` statically forbids `Wait` and all concurrency constructs.
  4. **Precondition soundness:** A verb or worked-out value with `works only when` preconditions cannot be taken as a first-class value (use constrained parameter types like `(positive amount)` instead so preconditions are enforced by the type itself!).
  5. **Privacy soundness:** Passing a `protected` plain value to `Perform` is refused unless the first-class verb is typed `with no external effects` or `pure`.
  6. **Overloads:** `the verb <name>` resolves against the expected type's argument count/types; if multiple shapes still match, refused listing all matching shapes.
  7. **`transformed by` return type:** Produces `list of <plural(U)>` for any valid list element type `U` (refusing non-listable element types like `yes or no` or `if any` with a clear `Kinds of value` message).

---

## Milestone 0.6 & 1.0 — Practical Infrastructure & Stabilization

### 19. Retries (`Try up to <n> times`)

#### Syntax
```text
Try up to <count> times[, waiting <duration> between attempts]:
  <sentences>
If that fails because of <kind> [or <kind>]...:
  <sentences>
[If that fails:
  <sentences>]
[Either way:
  <sentences>]
```
- `up`, `times`, `waiting`, `between`, `attempts` are **not** reserved; recognized strictly straight after `Try`.
- Does not combine with `within`/`while` on the same header (nest inside `Try within <time>:` for an overall timeout across all retries).
- **Compile-time & runtime validation:**
  - `<count>` must have type `number`; literal counts $< 1$ or non-whole are refused at compile time, and dynamic counts $< 1$ or non-whole raise recoverable `a bad count` before entering the block.
  - `<duration>` (optional) must have type `time`; literal durations $< 0$ seconds are refused at compile time, and dynamic durations $< 0$ seconds raise recoverable `a bad number`.
- **Selective retry & rollback:**
  - Retries ONLY when a recoverable problem matches one of the attached `If that fails` clauses (or any recoverable problem when a catch-all `If that fails:` or catchless `Either way:` is attached). Unmatched problems roll back and propagate immediately.
  - Every failed attempt rolls back all world-state changes before waiting `<duration>` (using the simulated clock in tests/replays; never waits after the final attempt or after success).
  - `Either way:` runs **once** after all attempts finish.
- **Atomic block safety:** `Try up to ... waiting <duration>` is refused inside `Together as one change:`.
- **System 3:** Models each retry as starting from the pre-block rolled-back world with fresh unknowns for `Ask the model`/`Ask the web`, and analyzes success/failure exits soundly.

---

### 20. Multi-Currency Money & Seeded Replayable Randomness

#### A. Multi-Currency Money
```text
# Built-in currencies (ISO 4217 codes — NOT reserved words):
USD  (symbol $, 2 decimals — exact alias for `money`)
EUR  (symbol €, 2 decimals)
GBP  (symbol £, 2 decimals)
JPY  (symbol ¥, 0 decimals)
CAD  (2 decimals, said as "10 CAD")
AUD  (2 decimals, said as "10 AUD")
CHF  (2 decimals, said as "10 CHF")

# User-declared currencies (at top level):
<CODE> [(written "<symbol>")] [with <n> decimal places] is a currency.
# Examples:
BRL (written "R$") is a currency.
KRW with 0 decimal places is a currency.
```

- **Lexing mechanism:**
  - `lexer.py` lexes the four built-in symbols `$`, `€`, `£`, `¥` directly as currency-number literals (`$10`, `€25.50`, `£12.99`, `¥1,500`).
  - Postfix literals (`10 USD`, `25 EUR`, `100 CAD`, `50 BRL`) lex as `NUMBER` + `WORD` and resolve in the compiler.
  - Custom symbols declared with `(written "<symbol>")` (e.g., `R$50`, where `<symbol>` is 1–3 letters optionally ending in `$`, `€`, `£`, or `¥`) are recognized in the compiler by joining zero-gap adjacent tokens (`tok1.col + tok1.width == tok2.col`, e.g., `WORD("R")` immediately adjacent to `$50`)!
- **Backward compatibility with `money`:** `money` and `USD` are the exact same type (`$5 + 10 USD` = `$15`; `(list of money)` = `(list of USD)`).
- **Plural collection types:** `(list of USD)`, `(list of EUR)`, `(set of GBP)`, `(list of BRL)`, `(map from text to EUR)`.
- **Strict Type Isolation (Never Silently Mixed):**
  - Mixing different currencies in arithmetic (`+`, `-`, `/`), comparisons (`=`, `<`, `>`, `<=`, `>=`, `is between`), or `the larger/smaller of` is refused at compile time (`You cannot add USD and EUR directly. Convert one first with "<amount> converted to USD at <rate>".`).
- **Explicit Conversion:**
  ```text
  <amount> converted to <currency> at <rate>
  ```
  - Postfix precedence (matching `as a number` / `rounded to the nearest`): applies to the single value immediately before `converted to`, and `<rate>` is a single value or bracketed expression.
  - `<rate>` must have type `number`; literal rates $\le 0$ are refused at compile time, and dynamic rates $\le 0$ raise recoverable `a bad number` (modeled as a failure path in System 3!).
  - Converting a currency to itself is refused at compile time (`That amount is already in USD.`).
  - `<amount> as a number`, `<number> as <currency>`, `<text> as <currency>` (accepting `"€12.50"`, `"12.50 EUR"`, `"12.50"`).
- **Integration everywhere values live:** `starts with`, fact tables, `Ask`, `Ask the model`, `Judge`, `the json of` / `from json as`, and System 3 (distinct exact rational types, with bilinear sign/bound support on `converted to ... at <rate>`).

#### B. Seeded, Replayable Randomness (`Use the random library.`)
Implemented with compiler syntax hooks (like `englishscript/libraries/_web_syntax.py`) so polymorphic `Pick from <list>` and `Shuffle <list>` are fully type-checked:
```englishscript
Use the random library.

Seed randomness with 42.                                      # whole number seed
Seed randomness from "battle-1".                              # text seed (hashed deterministically via SHA-256)
Draw a whole number from 1 to 6 and let roll be the result.   # returning verb -> (number), inclusive [lo, hi]
Draw a chance and let luck be the result.                     # returning verb -> (percent), in [0%, 100%]
Pick from the cards and let drawn be the result.              # returning verb -> (<item-type>, if any)
Shuffle the cards.                                            # shuffles a changeable list variable or property in place
```
- **Pure cross-platform PRNG:** Explicit 64-bit SplitMix64 arithmetic in pure Python (identical results on every Python version, OS, and Pyodide).
- **Seed management:** `Seed randomness with <whole number>.` / `Seed randomness from <text>.`, CLI `--seed <value>`, and `Program.run(..., seed=...)`. In `--test`, default seed is `0`; otherwise OS entropy recorded on `world.random_seed`.
- **Rollback:** PRNG state lives in `World` and rolls back on failed `Try:` and `Together as one change:`.
- **Effects & Purity:**
  - Counts as **world state mutation** (refused inside `This verb changes nothing.`, `This verb changes only ...`, `To work out`, and `(pure verb ...)` — guaranteeing `To work out` and pure transforms remain 100% deterministic!).
  - Has **zero external effects** (allowed inside `This verb produces no external effects.` and `Together as one change:`!).
- **Privacy:** `Pick from <protected-list>` produces a `protected` result.
- **System 3:**
  - `Draw a whole number from lo to hi`: if `lo` or `hi` is not proved whole or `lo <= hi` is not proved, forks a recoverable failure path (`a bad number`); on success binds a symbolic unknown with `is_whole(roll)` and `lo <= roll <= hi`.
  - `Draw a chance`: binds a symbolic unknown with `0% <= luck <= 100%` (never fails).
  - `Pick from <list>`: returns `nothing` when list length is 0, otherwise an unknown of `<item-type>` (never fails).
  - `Shuffle <list>`: preserves `the number of items in <list>` (never fails).

---

### 21. Version `1.0.0` Header & Compatibility Rules

- `__version__ = "1.0.0"`, `SYNTAX_VERSION = "1.0.0"`, `SYNTAX_MAJOR = 1`, `SYNTAX_MINOR = 0`.
- `python -m englishscript --version` prints `EnglishScript 1.0.0`.
- **Per-file header acceptance:**
  - `EnglishScript 1.0.` — accepted (canonical 1.0 header; future `1.y` compilers accept `1.0` through `1.y`).
  - `EnglishScript 0.1.` — accepted for backward compatibility with existing `0.1.0` programs (`apps/bouncer/policy.english` and existing tests).
  - Mixed chapters work seamlessly: a `1.0` main file may `Use` a `0.1` chapter (and vice versa), validated per file.
  - Three-part headers (`EnglishScript 1.0.0.`), leading zeros (`0.01`, `1.00`), and unsupported versions (`0.10`, `1.1`, `2.0`, `9.9`) are refused.
  - Files with no header continue to compile cleanly.

---

## Showcase EnglishScript 1.0 Program

Every single 1.0 feature working together in effortless, idiomatic English — zero lint warnings, zero privacy leaks, and 100% System 3 verified:

```englishscript
EnglishScript 1.0.
Use the random library.

A quantity is a whole number that is never negative.
A discount is a percent between 0% and 100%.
A positive amount is USD that is always positive.
A euro price is EUR that is never negative.
An email pattern looks like some letters or digits, "@", some letters or digits, ".", and at least 2 letters.
An email address is text matching an email pattern.

A bank account has a permanent account code (text),
  a balance (USD),
  and a private routing key (text).
A bank account's balance is provably never less than $0.
No two bank accounts may have the same account code.

A customer has a permanent identifier (text),
  a full title (text),
  an email (email address),
  a private password (text),
  and an account (bank account).
No two customers may have the same email.

A product is a record with:
  a sku (text).
  a title (text).
  a price (euro price).

A recommendation is a record with:
  a suggested discount (discount).
  a pitch (text).

A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).

A page of any item type is a record with:
  some entries (list of that type).
  a page index (number).
  a total count (number).

A payment provider must know how to:
  charge an amount (positive amount) from an account (bank account), giving (result of text).

A payment provider must promise that:
  For charge:
    This verb produces no external effects.
    This verb changes only the account's balance.
    On failure, the account's balance stayed the same.

Local Ledger is a payment provider:
  To charge an amount (positive amount) from an account (bank account), giving (result of text):
    This verb produces no external effects.
    This verb changes only the account's balance.
    On failure, the account's balance stayed the same.
    Together as one change:
      If the account's balance is less than the amount:
        The answer is failure whose reason is "Not enough balance.".
      Subtract the amount from the account's balance.
      The answer is success whose value is "PAID-{the account's account code}".

To work out the discounted price (USD) of a base (USD) with a cut (discount):
  This value works only when the base is at least $0.
  By the end, the answer is at least $0 and the answer is at most the base.
  The answer is the base - (the cut of the base).

To work out the loyalty steps (number) for a count (quantity):
  Each recursive call uses a smaller count.
  By the end, the answer is at least 0.
  If the count is 0:
    The answer is 0.
  The answer is 1 + (the loyalty steps for (the count - 1)).

To suggest the deal for a shopper (customer) on an item (product), giving (recommendation):
  This verb may ask a model.
  This verb uses no network.
  This verb changes nothing.
  By the end, the answer's suggested discount is between 0% and 25%.
  Try up to 3 times, waiting 1 second between attempts:
    Ask the model "Suggest a discount and short pitch for {the shopper's full title} buying {the item's title}."
      about the item
      and let drafted (recommendation) be the reply
      where drafted's suggested discount is between 0% and 25%
        and the length of drafted's pitch is at most 120.
    The answer is drafted.
  If that fails because of no model or a bad reply:
    The answer is a recommendation whose suggested discount is 10% and whose pitch is "Standard member offer.".

To check out a shopper (customer)
  for an item (product)
  at an exchange rate (number)
  through a gateway (payment provider), giving (result of text):
  This verb works only when the exchange rate is more than 0.
  This verb may ask a model.
  This verb uses no network.
  Suggest the deal for the shopper on the item and let deal be the result.
  Let base usd be the item's price converted to USD at the exchange rate.
  Let final usd be the discounted price of base usd with (deal's suggested discount).
  If final usd is more than $0:
    In the gateway, charge final usd from (the shopper's account) and let outcome be the result.
    The answer is outcome.
  The answer is success whose value is "FREE".

Seed randomness with 42.
Draw a whole number from 1 to 100 and let lucky ticket be the result.
In every case, lucky ticket is between 1 and 100.

There is a bank account called Alice Vault
  whose account code is "ACC-001",
  whose balance is $250,
  and whose routing key is "SECRET-999".
There is a customer called Alice
  whose identifier is "CUST-1",
  whose full title is "Alice Chen",
  whose email is "alice@example.com",
  whose password is "hunter2",
  and whose account is Alice Vault.

Let catalog be a list of
  (a product whose sku is "KB-1" and whose title is "Mechanical Keyboard" and whose price is 100 EUR)
  and (a product whose sku is "MS-1" and whose title is "Wireless Mouse" and whose price is 40 EUR).
Let premium be catalog where its price is at least 50 EUR.
Let first page (page of product) be a page of product
  whose entries are premium,
  whose page index is 1,
  and whose total count is the number of items in premium.

In every case, every bank account's balance is at least $0.

Let chosen item be item 1 of premium.
If chosen item is nothing:
  Fail because "Empty catalog.".
Let tier points be the loyalty steps for (first page's total count).
Check out Alice for chosen item at 1.1 through Local Ledger and let receipt be the result.
Depending on receipt:
  For success:
    Say "Order confirmed: {receipt's value} (ticket #{lucky ticket}, tier {tier points})."
  For failure:
    Say "Order declined: {receipt's reason}."
```
