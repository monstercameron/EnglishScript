EnglishScript pairs strict, single-meaning English with the day-to-day ergonomics of Go and JavaScript: typed maps and sets, tagged unions with flow narrowing, calendar dates, sorting and projection, catchless cleanup blocks, JSON serialization, qualified module aliases, encapsulated UI components, declarative keyed lists, and live Pyodide `async`/`await` with debouncing and browser fetch.

The numbered examples below run live in your browser with the real compiler, and the newest of them, [the goblin heist](playground.html#goblin_heist), is in the playground too — press **Run** or **Open in playground** on any card, or launch the standalone single-HTML web apps:

- **[Open the support desk](support.html)** — a customer service desk for a shop. Complaints come in, are sorted, given to somebody, worked on and closed. The desk suggests the next step for every case. Press any step in its history to read the English sentence that did it. Exact rules decide the money, and those rules are proved. On the Rules page you can change a refund rule and see what would happen. The desk promises an answer in time and shows how many of these promises it keeps. The Workflow page makes the team's workflow shorter, one proved change at a time, until a busy day keeps them too. On the Fool it page the AI believes every lie, and you see how little money that gets. The judge's and model's answers are recorded, so nothing is sent anywhere.
- **[Open Live Async, Fetch & Components App](async_demo.html)** — live debounced search with automatic cancellation, browser `fetch` via Pyodide, background clock ticks, dates, tagged unions, and keyed components in one standalone HTML file.
- **[Open EnglishScript Studio](studio.html)** — complete expense tracker with palettes, looks, modal dialogs, hash routing, and System 3 proofs.
- **[Open the Playground](playground.html)** — load `EnglishScript 1.0 showcase`, `Maps, sets, tagged unions & JSON`, `Release calendar (dates & ordering)`, `Reusable components & keyed lists`, or `Async, fetch & components in Pyodide` from the menu and click **Run**, **Prove**, or **Mount page**.

## 1. Typed Maps and Sets

Maps (`map from K to V`) and sets (`set of T`) replace boilerplate lookup tables. Missing keys always yield an optional value, so `or else` makes every lookup safe before the program runs.

```englishscript-run
Let stock be an empty map from text to number.
Set the entry for "lantern" in stock to 5.
Set the entry for "compass" in stock to 2.
Set the entry for "lantern" in stock to (the entry for "lantern" in stock or else 0) - 2.

Let tags be a set of "fragile", "priority" and "fragile".
Add "insured" to tags.
Add "priority" to tags.

Let lanterns be the entry for "lantern" in stock or else 0.
Let missing be the entry for "rope" in stock or else 0.
Let tag summary be (tags in order) joined with ", ".
Let keys summary be (the keys of stock) joined with ", ".

Say "Lanterns: {lanterns}, rope: {missing} (keys: {keys summary})."
Say "Tags ({the number of items in tags}): {tag summary}."
For example, lanterns is 3.
For example, the number of items in tags is 3.
```

```output
Lanterns: 3, rope: 0 (keys: lantern, compass).
Tags (3): fragile, insured, priority.
```

## 2. Tagged Unions with Exhaustive Narrowing

Like TypeScript discriminated unions or Go sum-type patterns, a multi-line `is one of:` declares variants that carry their own typed payloads. Inside each `For <variant>:` branch of `Depending on`, the compiler narrows the value so payload fields are statically verified.

```englishscript-run
A loadstate is one of:
  idle.
  loading.
  ready with a count (number) and a summary (text).
  failed with a reason (text).

To report a current (loadstate):
  Depending on the current:
    For idle:
      Say "Idle."
    For loading:
      Say "Loading..."
    For ready:
      Say "Ready ({the current's count}): {the current's summary}."
    For failed:
      Say "Failed: {the current's reason}."

Let state (loadstate) be idle.
Report state.
Set state to ready whose count is 12 and whose summary is "12 issues matched".
Report state.
Set state to failed whose reason is "server timed out".
Report state.
```

```output
Idle.
Ready (12): 12 issues matched.
Failed: server timed out.
```

## 3. Dates, Ordering, Projection and Statistics

Calendar dates are a first-class type with arithmetic (`days after`, `days before`, `the days from ... to ...`, `the weekday of`) and comparisons (`comes before`, `comes after`). Collections can be sorted by any property (`in order of`), projected (`the label of each ... in ...`), and summarized (`the smallest of`, `the largest of`, `the average of`).

```englishscript-run
A milestone has a label (text), a due (date), and a score (number).

Let kickoff be the date "2026-03-01".
Let beta be 14 days after kickoff.
Let launch be 28 days after kickoff.
Let freeze be 3 days before launch.

There is a milestone called PublicLaunch whose label is "Public Launch" and whose due is launch and whose score is 95.
There is a milestone called CodeFreeze whose label is "Code Freeze" and whose due is freeze and whose score is 80.
There is a milestone called PrivateBeta whose label is "Private Beta" and whose due is beta and whose score is 70.

Let schedule be a list of PublicLaunch, CodeFreeze, and PrivateBeta.
Let ordered be schedule in order of due.
Let labels be the label of each milestone in ordered.
Let timeline be labels joined with " -> ".
Let scores be the score of each milestone in ordered.

Say "Kickoff: {kickoff} ({the weekday of kickoff})."
Say "Timeline: {timeline}."
Say "Span: {the days from kickoff to launch} days."
Say "Scores: min {the smallest of scores or else 0}, max {the largest of scores or else 0}, avg {the average of scores or else 0}."
For example, the days from kickoff to beta is 14.
```

```output
Kickoff: 2026-03-01 (Sunday).
Timeline: Private Beta -> Code Freeze -> Public Launch.
Span: 28 days.
Scores: min 70, max 95, avg 81.6667.
```

## 4. Catchless Cleanup, Inline Conditionals and JSON

`Try: ... Either way:` guarantees cleanup runs on both success and failure (like Go's `defer` or JS `try ... finally`) while preserving transactional rollback on outer `If that fails:` recovery. Inline conditionals, `clamped between`, and typed `the json of` / `from json as` complete everyday data handling.

```englishscript-run
Let stock be an empty map from text to number.
Set the entry for "lantern" in stock to 5.

To reserve a sku (text) with a quantity (number):
  Let available be the entry for the sku in stock or else 0.
  Try:
    If the quantity is more than available:
      Fail because "only {available} left for {the sku}".
    Let remaining be (available - the quantity) clamped between 0 and 100.
    Set the entry for the sku in stock to remaining.
  Either way:
    Say "Checked {the sku}."

Reserve "lantern" with 2.
Try:
  Reserve "lantern" with 9.
If that fails:
  Say "Refused: {the problem}"

Let left be the entry for "lantern" in stock or else 0.
Let status be "in stock" if left is more than 0, otherwise "sold out".
Let encoded be the json of stock.
Let restored be encoded from json as (map from text to number).

Say "Lanterns: {left} ({status})."
Say "JSON: {encoded}"
If restored is not nothing:
  For example, (the entry for "lantern" in restored or else 0) is 3.
```

```output
Checked lantern.
Checked lantern.
Refused: only 3 left for lantern
Lanterns: 3 (in stock).
JSON: {"lantern": 3}
```

## 5. Qualified Chapter Aliases

Large projects can import two chapters that define overlapping names without conflict, using Go-style aliases:

```text
Use the billing chapter as billing.
Use the shipping chapter as shipping.

Let subtotal be billing's quote for 3 items.
Let postage be shipping's quote for 3 items.
Say "Total: {subtotal + postage}."
```

See [the grammar](reference.html) (§16) for full namespace qualification rules for kinds, adjectives, verbs, and worked-out properties.

## 6. Encapsulated Components and Declarative Keyed Lists

UI components are declared with `Inside each <kind>:` so every widget owns its private DOM elements, reactive `Keep` rules, and scoped `Whenever` event handlers. Pair them with `Keep a <widget> for each ...:` for automatic keyed reconciliation — sorting, filtering, adding, and removing items without losing local component state.

```englishscript
A taskrow is a kind of panel.
A taskrow has a task (task), a caption (text), and a hits (number).
A taskrow starts with a hits of 0.

Inside each taskrow:
  There is a note called Display whose wording is its caption.
  There is a button called Bump whose label is "Bump (0)".
  There is a button called Drop whose label is "Remove".
  Keep Display's wording as "{its caption} (bumps: {its hits})".
  Keep Bump's label as "Bump ({its hits})".
  Whenever Bump is pressed:
    Add 1 to its hits.
  Whenever Drop is pressed:
    Remove its task.

Inside TaskItems:
  Keep a taskrow, dressed as Card Box, for each open task in order of priority:
    task is the task.
    caption is its title.
```

Load **Reusable components & keyed lists** in [the playground](playground.html) and press **Mount page**, or try it live in **[the Async & Components Demo](async_demo.html)**.

## 7. Live Pyodide Async, Debouncing and Browser Fetch

Single-HTML apps run on Pyodide's live browser event loop (`run_async`). Handlers support `after <N> milliseconds of stillness` debouncing, `stopping any earlier run` automatic task cancellation, `Wait for <N> milliseconds.`, background `Meanwhile:` / `Every <N> milliseconds` loops, and non-blocking `Ask the web for ...` calls backed by `pyodide.http.pyfetch`:

```englishscript
Whenever Query is changed, after 250 milliseconds of stillness, stopping any earlier run:
  Set current state to loading.
  Show the current state.
  Wait for 120 milliseconds.
  Let term be Query's wording.
  Set current state to ready whose count is runs and whose summary is "matched {term}".
  Show the current state.

Whenever PingServer is pressed, stopping any earlier run:
  Try:
    Ask the web for "status.json" and let the report (status) be the reply.
    Set FetchOut's wording to "Server: {the report's server} v{the report's version}".
  If that fails:
    Set FetchOut's wording to "Fetch error: {the problem}".

Meanwhile:
  Every 500 milliseconds until ticks is 10000:
    Add 1 to ticks.
    Set ClockNote's wording to "Ticks: {ticks}".
```

Try all three running together in real WebAssembly right now: **[Open Live Async, Fetch & Components App](async_demo.html)**, or read the full web specification in **[Unified Web Language](web.html)**.

## 7. EnglishScript 0.1.0 — Value Records, Returning Verbs & Self-Hosting

EnglishScript **0.1.0** adds the language primitives needed to write compilers, tools, and verified 4-system applications cleanly in plain English:

- **Version header & CLI:** optional line-1 `EnglishScript 0.1.`, `--version`, `--` CLI arguments, `Say ... to the error stream.`, `End the program with status <n>.`, and `Use the system library.` for native filesystem, base64, and SHA-256 access.
- **Immutable value records (`is a record with`):** structural value equality, `a copy of ... whose ...` updates, zero global-world overhead, and full support across JSON, System 1, System 2, and System 3 proofs.
- **Recursive types & mutual recursion:** self-referential kinds, recursive records, mutually recursive tagged unions, and mutually recursive verbs / worked-out values.
- **Effectful returning verbs (`, giving (<type>):`):** explicit result handling (`and let ... be the result`, `and set ... to the result`, or `and ignore the result`) with `By the end, the answer ...` contracts checked by System 3.
- **Lexing, nested containers & rational math:** 1-based inclusive `letters ... to ... of` / `items ... to ... of`, `split by`, `trimmed`, `the position of ... in ...`, `the character code of` / `the character for`, character predicates (`is a digit`, `is whitespace`, ...), indexed `For each ... at pos in ...`, and `numerator` / `denominator` / `greatest common divisor`.

```englishscript-run
EnglishScript 0.1.

A token is a record with:
  a kind (text).
  a lexeme (text).
  a position (number).

An expr is one of:
  lit with a value (number).
  sum with a left (expr) and a right (expr).

To work out the eval (number) of an e (expr):
  Depending on the e:
    For lit:
      The answer is the e's value.
    For sum:
      The answer is (the eval of (the e's left)) + (the eval of (the e's right)).

To tag a source (text), giving (list of tokens):
  Let parts be (the source trimmed) split by " ".
  Let out be an empty list of tokens.
  For each word at pos in parts:
    Let k be "number" if (letter 1 of word or else "") is a digit, otherwise "word".
    Add (a token whose kind is k and whose lexeme is word and whose position is pos) to out.
  The answer is out.

Tag "  42 plus 8  " and let stream be the result.
For each tok in stream:
  Say "{tok's position}: {tok's kind}({tok's lexeme})"

Let tree (expr) be sum whose left is (lit whose value is 42) and whose right is (lit whose value is 8).
Say "Eval: {the eval of tree}, gcd(24, 36) = {the greatest common divisor of 24 and 36}."
```

```output
1: number(42)
2: word(plus)
3: number(8)
Eval: 50, gcd(24, 36) = 12.
```

Try the full 120-line recursive-descent **[Mini Expression Compiler](playground.html#mini_compiler)** or the **[Four Systems 0.1.0 Guardrail](playground.html#four_systems)** directly in the playground, or read **[Section 17 of the grammar](reference.html#s17)**.

## 8. EnglishScript 1.0.0 — Refinements, Generics, Contracts, Privacy, Multi-Currency & Seeded Randomness

EnglishScript **1.0.0** consolidates the natural-English grammar and closes the loop across all four systems with zero new reserved words:

- **Natural English grammar:** multi-line indented sentences, multi-word kinds (`bank account`, `purchase order`), targeted phrase-boundary disambiguation, plural possessives (`Orders' cursor`), and unified exhaustive pattern matching with inline conditional narrowing.
- **Refinement types, immutability & privacy:** constrained value types (`A discount is a percent between 0% and 100%.`), `permanent` entity properties, explicit `is the same ... as` vs. `has the same values as`, `private` / `confidential` static dataflow protection, `Together as one change:` atomic blocks, and `provably never` / `provably always` mandatory compile-time invariants.
- **Generics, behavioral contracts & transforms:** parameterized records and tagged unions (`result of any value type`, `page of any item type`), behavioral contracts (`must know how to:` / `must promise that:`), declarative `where` filtering, and effect-bounded first-class verbs (`transformed by`, `kept by`).
- **Four-system boundaries & infrastructure:** explicit verb capability declarations (`This verb may ask a model.`, `This verb uses no network.`), `Ask the model ... where ...` validation, `On success` / `On failure` contracts, recursive termination (`Each recursive call uses a smaller ...`), world and collection quantification (`every`, `no`, `at least one`) + `No two ... may have the same ...` uniqueness, `Try up to <n> times` retries, isolated multi-currency money (`USD`, `EUR`, `GBP`, `JPY`, custom currencies + `converted to ... at ...`), and seeded replayable randomness (`Use the random library.`).

```englishscript-run
EnglishScript 1.0.
Use the random library.

A discount is a percent between 0% and 100%.
A positive amount is USD that is more than 0 USD.
A euro price is EUR that is at least 0 EUR.

A bank account has a permanent account code (text),
  a balance (USD),
  and a private routing key (text).
A bank account's balance is provably never less than $0.

A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).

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

Seed randomness with 42.
Draw a whole number from 1 to 100 and let ticket be the result.

There is a bank account called Ada Vault
  whose account code is "ACC-01",
  whose balance is $200,
  and whose routing key is "SECRET-99".

Let item price (euro price) be €100.
Let cut (discount) be 10%.
Let base usd be item price converted to USD at 1.1.
Let final usd be base usd - (cut of base usd).

Try up to 3 times:
  If final usd is more than $0:
    In Local Ledger, charge final usd from Ada Vault and let receipt be the result.
    Depending on receipt:
      For success:
        Say "Confirmed: {receipt's value} for {final usd} (ticket #{ticket}, left {Ada Vault's balance})."
      For failure:
        Say "Declined: {receipt's reason}"
If that fails:
  Say "Retry failed: {the problem}"
```

```output
Confirmed: PAID-ACC-01 for $99 (ticket #14, left $101).
```

Load **`EnglishScript 1.0 showcase`** in [the playground](playground.html#showcase_1_0) and press **Run** or **Prove** to explore the full 1.0.0 checkout program, or see live 1.0.0 verification demos in [Proofs](proofs.html).

## 9. Lists from Lists, Units, Spanish and Executables

### A value for each item

`the list of`, `the set of`, `the total of` and `the product of` work out a value for each item. A `where` at the end chooses the items.

```englishscript-run
Let prices be a list of $10, $25, $40 and $15.
Let doubled be the list of price * 2 for each price in prices where price is at least $20.
Let distinct be the set of price for each price in prices where price is at least $20.
Let total large be the total of price for each price in prices where price is at least $20.
Let summary be doubled joined with ", ".
Say "Doubled: {summary}."
Say "Total at least $20: {total large} ({the number of items in distinct} distinct)."
```

```output
Doubled: $50, $80.
Total at least $20: $65 (2 distinct).
```

### Units

A program can declare units and combine them. Adding a distance to a time is refused before the program runs.

```englishscript-run
A metre (plural metres) is a unit of length.
A kilometre (plural kilometres) is 1,000 metres.
A speed is a length per time.

Let distance be 1.5 kilometres.
Let elapsed be 5 minutes.
Let pace (speed) be distance / elapsed.
Say "Distance: {distance in metres} m, pace: {pace} m/s."
```

```output
Distance: 1,500 m, pace: 5 m/s.
```

### Spanish

A file whose first line is `Este programa está escrito en español.` is checked, proved and run like an English one. Its problems are shown in Spanish, and `--translate-to en` prints the same program in English. See [Other languages](languages.html).

```englishscript-run
Este programa está escrito en español.

Un libro tiene un precio (dinero).
El precio de un libro nunca es menor que $0.00.
Hay un libro llamado Quijote cuyo precio es $18.00.

Diga "{Quijote}: {el precio de Quijote}".
Por ejemplo, el precio de Quijote es $18.00.
```

```output
Quijote: $18
```

### Many at the same time

`For each ... at the same time:` starts a strand of work for each thing. In an executable, the strands share the computer's cores when the result provably stays the same.

```englishscript-run
A parcel has a weight (number).
There is a parcel called BoxA whose weight is 3.
There is a parcel called BoxB whose weight is 5.
Let total be 0.
For each parcel at the same time:
  Add the parcel's weight to total.
Say "Total weight: {total}."
```

```output
Total weight: 8.
```

On your own computer, `python -m englishscript native FILE -o OUT` [builds an executable](native.html), and `python -m englishscript FILE --decision NAME` prints a page that explains one verb: its steps, its limits, what it checks and what it changes.

## 10. The goblin heist

Three goblins, one sleeping dragon and a plan, in one program. It tries a plan only in thought, puts a greedy plan back whole, lets whoever wakes first take the ruby, keeps trying the chest while a lullaby plays in the background, and takes one step back by name. It waits for real, so it takes a few seconds.

```englishscript-run
A dragon has a hoard (number) and a temper (number).
A dragon is awake when its temper is at least 3.
A dragon's hoard is never less than 0.
A goblin has a loot (number) and a nap (number).

There is a dragon called Smaug whose hoard is 20 and whose temper is 0.
There is a goblin called Nib whose loot is 0 and whose nap is 3.
There is a goblin called Pock whose loot is 0 and whose nap is 1.
There is a goblin called Grub whose loot is 0 and whose nap is 2.

Let the scares be 0.
Whenever Smaug becomes awake, add 1 to the scares.

To pinch some coins (number) for a goblin:
  Subtract the coins from Smaug's hoard.
  Add the coins to the goblin's loot.
  Add 1 to Smaug's temper.

Suppose:
  Pinch 20 for Nib.
  Say "Nib imagines {Nib's loot} coins.".
Say "Nib really has {Nib's loot}.".

Try, pinch 21 for Grub.
If that fails, say "Too greedy: {the problem}".

Let the ruby be "under a claw".

To sneak up as a goblin:
  Wait for the goblin's nap * 1 second.
  Set the ruby to "in {the goblin's name}'s pocket".

Whichever succeeds first:
  Sneak up as Nib.
  Sneak up as Pock.
  Sneak up as Grub.
Say "The ruby is {the ruby}.".

Repeat 3 times, pinch 1 for Pock.
Meanwhile:
  Wait for 2 seconds.
  Say "A bat hums a lullaby.".
  Set Smaug's temper to 0.
Try up to 5 times, waiting 1 second between attempts:
  Say "Grub reaches into the chest.".
  Add 6 to Grub's loot.
  Subtract 6 from Smaug's hoard.
  If Smaug is awake, fail because "Smaug is watching".
If that fails, say "Grub gives up: {the problem}.".
Say "Grub has {Grub's loot}.".

Do as a step called "the grab":
  Pinch 9 for Grub.
Say "Grub has {Grub's loot} and a bad feeling.".
Undo "the grab".
For each goblin among Nib and Pock, pinch 1 for the goblin.

For each goblin, say "{the goblin}: {the goblin's loot}".
Say "The three carry {the total loot of goblins}. Smaug counts {Smaug's hoard} and rolls over. Scares: {the scares}.".
```

```output
Nib imagines 20 coins.
Nib really has 0.
Too greedy: That would break a rule: "A dragon's hoard is never less than 0."
The ruby is in Pock's pocket.
Grub reaches into the chest.
Grub reaches into the chest.
A bat hums a lullaby.
Grub reaches into the chest.
Grub has 6.
Grub has 15 and a bad feeling.
Nib: 1
Pock: 4
Grub: 6
The three carry 11. Smaug counts 9 and rolls over. Scares: 1.
```

On your own computer the program can also be asked about its own run, or stepped through sentence by sentence:

```text
python -m englishscript examples/goblin_heist.english --ask "Why did Smaug become awake?"
python -m englishscript debug examples/goblin_heist.english
```

## 11. Moving, undoing, trying again and working in the background

`Transfer` moves an amount from one property to another as one change. Both rules are looked at after both sides have changed.

```englishscript-run
A dragon has a hoard (number).
A goblin has a loot (number).
A goblin's loot is never more than 10.
There is a dragon called Smaug whose hoard is 20.
There is a goblin called Nib whose loot is 0.

Transfer 5 from Smaug's hoard to Nib's loot.
Try:
  Transfer 8 from Smaug's hoard to Nib's loot.
If that fails:
  Say the problem.
Say "Smaug {Smaug's hoard}, Nib {Nib's loot}.".
```

```output
That would break a rule: "A goblin's loot is never more than 10."
Smaug 15, Nib 5.
```

A step with a name can be taken back with `Undo`, also after other things have changed. Inside `Suppose:`, the same sentence shows what would change.

```englishscript-run
A goblin has a loot (number).
There is a goblin called Nib whose loot is 0.

Do as a step called "theft":
  Add 10 to Nib's loot.
Suppose:
  Undo "theft".
  Say "It would be {Nib's loot}.".
Say "It is {Nib's loot}.".
Undo "theft".
Say "Now it is {Nib's loot}.".
```

```output
It would be 0.
It is 10.
Now it is 0.
```

`Try up to` starts each attempt clean, and `the attempt` says which one it is.

```englishscript-run
Try up to 3 times, waiting the attempt * 1 second between attempts:
  Say "Attempt {the attempt}.".
  If the attempt is less than 3, fail because "the door is stuck".
If that fails:
  Say "Gave up: {the problem}.".
Say "Through.".
```

```output
Attempt 1.
Attempt 2.
Attempt 3.
Through.
```

Work that goes on by itself can have a name, to be waited for or stopped. What stopped work did stays.

```englishscript-run
A singer has a verse (number).
There is a singer called Lark whose verse is 0.

Meanwhile, as "the lullaby":
  Repeat 5 times:
    Wait for 1 second.
    Add 1 to Lark's verse.
Meanwhile, as "the kettle":
  Wait for 2.5 seconds.
  Say "The kettle boils."

Wait for "the kettle" to finish.
Stop "the lullaby".
Say "Lark got to verse {Lark's verse}."
```

```output
The kettle boils.
Lark got to verse 2.
```

## 12. What may not get out, and what is only imagined

A private value can be used but not shown. The compiler refuses this before anything runs.

```englishscript-refused
A patient has a private fever (number).
There is a patient called Ada whose fever is 39.
Say "{Ada's fever}".
```

A value from `Imagine` may be looked at and compared, and may not be stored in the real world.

```englishscript-refused
A goblin has a loot (number).
There is a goblin called Nib whose loot is 0.
Imagine lucky (number):
  The answer is 100.
Set Nib's loot to lucky.
```

An answer from a model is only a proposal until it passes checks written in plain sentences. Here the model is asked again, up to twice, and then the program sets the value itself. In [the playground](playground.html) you answer as the model.

```englishscript
Propose until accepted, at most 2 times:
  Ask the model "Propose a monthly schedule." about "the loan" and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  Set plan to "officer-reviewed".
Say "{plan}".
```

