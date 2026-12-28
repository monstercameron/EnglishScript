# Promises: proofs in EnglishScript

> **Status: built** (Phases 0 to 5, with extensions). See [section 15 of docs/SYNTAX.md](SYNTAX.md#15-promises) for the full reference, [docs/RESEARCH.md](RESEARCH.md) for the central thesis and Lean 4 / Inform 7 design lessons, and "Left for later" below for what remains open. This document keeps the original design rationale alongside what was built.

## The idea

`For example` checks one case, while the program runs. A **promise** is checked for every case, before the program runs.

```text
For example, <condition>.        one case, checked while running
In every case, <condition>.      every case, checked before running
```

Like `For example`, a promise is about the moment its sentence is reached. To promise something about some cases only, put it inside an `If`, as anywhere else:

```text
If the asking is at least 80%:
  In every case, the result is not delivered.
```

"Every case" means every value the program can't know before it runs: what a judge, a model or a person answers, and what a verb is given. The compiler shows that the promise holds for all of them, or shows a case where it doesn't, or says what stopped it from telling. A promise can't be switched off. It may stop a program from being accepted, but it never changes what a program does once it runs.

When a promise holds, the stated condition holds for every answer the proof models. This checks the program's rule; it does not establish that a judge's or model's opinion is true. On the systems page, System 3 checks the rules the program applies to answers from Systems 1 and 2.

## Why it fits

EnglishScript already proves three things before a program runs, and calls none of them proofs:

| Already promised | Where |
|---|---|
| Every value has the right type. | section 2 |
| A value that may be nothing is never used until the program has shown it is there. | section 2, "Nothing" |
| Working something out changes nothing. | section 9.3 |

The check for nothing is the model. It refuses `Say Tom's mount's speed + 1.` until the program has shown, with an `If`, that Tom has a mount. Promises work the same way: **show it, and the compiler stops refusing.**

Two more things help:

- **Ordinary arithmetic is exact** (section 2). Some functions return an explicitly approximate `real`, including non-whole powers and square roots of numbers that are not written perfect squares (section 18.7); the square root of a written perfect square is exact. Promises about approximate values can be proved from their known output ranges (such as `sigmoid` between 0 and 1, `sine` and `cosine` between -1 and 1, and `square root` at least 0) when those bounds settle the condition. Otherwise, because `real` operations round at runtime, the prover returns `I can't tell`.
- **A judge's answer has a known shape.** Each chance is from 0% to 100%; a verdict is one of a set. Chances are checked independently and need not add up to 100%. Even an all-zero set of chances is valid, so a likelihood can be 0%. The prover covers that range without asking a model.

## The forms

The program is checked once it has all been read, chapters included, because a reaction or a kept value written later can change what an earlier verb does (section 9.5).

### 1. A promise at a point

```text
In every case, <condition>.
```

- Allowed wherever `For example` is.
- `In` is reserved and starts no sentence today, so the form can't be mistaken for anything else. `every` and `case` are not reserved; they are read this way only straight after `In`.
- The condition is an ordinary condition (section 6), ending at the period. Nothing new is added to the grammar of conditions.

The spam filter of the systems page, adapted to keep its outcome in a set of choices so that a promise can be made about it:

```text
An outcome is one of kept out, held or delivered.
A message has a wording (text).
There is a message called Prize whose wording is "You have won a prize! Send your password to claim it.".

Judge "Does the message ask for a password or a code?" about Prize's wording and let the asking (percent) be the chance.
Judge "Does the message promise something the reader did not ask for?" about Prize's wording and let the luring (percent) be the chance.
Judge "Does the message press the reader to act at once?" about Prize's wording and let the hurrying (percent) be the chance.

Let the risk be the asking * 0.45 + the luring * 0.3 + the hurrying * 0.25.
Let the result (outcome) be delivered.
If the risk is at least 60%:
  Set the result to kept out.
Otherwise if the risk is at least 40%:
  Set the result to held.

If the asking is at least 80%:
  In every case, the result is not delivered.
```

Refused, as the compiler marks any mistake (section 10):

```text
Promises (line 17):

      In every case, the result is not delivered.
      ^^^^^^^^^^^^^

  This doesn't hold in every case. When the judge gives
    the asking 85%, the luring 0% and the hurrying 0%,
  the risk is 38.25%, and the result is delivered.
  The rule: a promise holds for every answer a judge, a model or a person could give. (See section 15.1.)
```

The mend is one more rule in the program itself, before the weighted score:

```text
If the asking is at least 80%:
  Set the result to kept out.
Otherwise if the risk is at least 60%:
  ...
```

and the promise is then accepted.

### 2. What a verb needs, and what it gives

```text
This verb works only when <condition>.
This verb changes only <target>, <target> ... and <target>.
By the end, <condition>.
```

Several `works only when` sentences may open a verb or worked-out value block. A verb may then have at most one `This verb changes only` or `This verb changes nothing` sentence, followed by any number of `By the end` sentences. A `To work out` block may use `This value works only when` and `By the end` in the same order.

**`This verb works only when`** is what the verb needs.

- Inside the verb it may be relied on.
- **Every sentence that uses the verb must show it**, as the check for nothing does: with an `If`, or because it follows from what is known there. The mark reads: `Move works only when the giver's purse is at least the amount, and here it may not be.`
- A use inside a `Try` must show it too. A broken `works only when` is never a problem to recover from. A verb that should fail and be caught says so in its block, with `Fail because` (section 8.5).
- A worked-out value that works only when something holds can't be used in an adjective, a worked-out property, a rule or a kept value, because those are worked out whenever they are needed, and there is no sentence around them to show anything.

**`This verb changes only`** names what the verb may change.

- A target is a stored property of a role or of a named thing (`the giver's purse`, `Gawain's purse`), `each <kind>'s <property>`, a top-level variable, or `the file <text>`. In the opt-in `Use structured English.` front end, a known named thing or role can also be listed as a whole-object target; that covers its stored properties and adjectives. A chain such as `the giver's mount's speed` is not a target. The targets are separated by commas and `and`, which no name can contain.
- Anything else the verb changes is refused, naming the sentence that changes it, and the mark offers the target to add. In the regular syntax, stored adjective changes cannot be listed separately; the structured front end can cover them through a whole-object target. Neither form lets a target cover making or removing a thing.
- What counts is everything the verb sets off while it is carried out, once the whole program has been read: the verbs it uses, and the reactions to its changes, written anywhere, before or after it. So a `Whenever` added later can make an earlier verb's promise false. The program is then refused at the `Whenever`, naming the verb and the target to add. Where there is no such target, because the reaction changes a stored adjective or makes or removes a thing, the mark says so: `This verb changes only` in that verb can't cover the change, so either the sentence comes out of the verb, or the verb leaves out `This verb changes only`. That is the cost of a promise that means what it says: one reaction can mean editing several verbs.
- `This verb changes nothing.` promises no stored changes. `Directly change only` checks the verb's direct changes and intentionally excludes changes caused by reactions; use it only when that narrower promise is the one intended.
- Kept values and settled blocks (section 9.5) are carried out at the end of a turn, not inside the verb, so they belong to the turn and are not counted here.
- This is the same reckoning of reads and changes that section 12.7 needs for `At the same time`. It is built once, for both.

**`By the end`** is what is true when the verb ends, by any path, if it ends.

- `<value> as it was` is the value when the verb began. The three words are recognised only inside `By the end`, and only straight after a stored property of a role or of a named thing, or after a top-level variable. They bind as `as a number` does, to the value just before them: `the giver's purse as it was minus the amount` is the purse as it was, less the amount. After anything else they are refused: a thing, which is the same thing throughout; a worked-out property, an adjective, a bracketed sum, or `the answer`. After a property of a thing the verb removed, it is a problem to read, as any use of a removed thing is.
- In a worked-out value, `the answer` is the value it gives. `answer` is reserved, so this can mean nothing else. It is allowed only in `By the end`, which may not use the worked-out value itself.
- Kept values are put right only at the end of a turn (section 9.5), so `By the end` can't rely on them.

```text
A knight has a purse (money) and a courage (number).
A knight's purse is never less than $0.

To move an amount (money) from a giver (knight) to a taker (knight):
  This verb works only when the amount is more than $0 and the giver is not the taker.
  This verb changes only the giver's purse and the taker's purse.
  By the end, the giver's purse is the giver's purse as it was minus the amount.
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.
```

The promises are accepted, but the compiler can now also say, before anything runs, that the rule can be broken:

```text
Promises, a suggestion (line 8):

      Subtract the amount from the giver's purse.

  This can break "A knight's purse is never less than $0.": when the giver's purse
  is $0 and the amount is $1. It is checked while running, and a Try can catch it.
  To make sure it never happens, add to "works only when": the giver's purse is at least the amount.
```

With that added, a use of `Move` must show the purse is large enough, as `If Robin's purse is at least $500:` around it does.

**Names.** These forms are recognised only at the head of a verb's or a worked-out value's block. `By` is reserved and starts no sentence today, so `By the end` can mean nothing else. `This` is not reserved: where a program has its own verb `this`, a sentence starting `This verb` or `This value` there could be either, so it is refused and the verb must be renamed, as `Judge` is treated today (section 7.8). `This chapter shares` (section 9.6) differs at its second word.

### 3. Rules the compiler proves

A plain `never` or `always` rule (section 4.5) remains checked while the program runs. The compiler also checks whether each creation or change can preserve it, and `--prove` and the linter report what they found:

- a rule kept by every sentence that changes it is reported as proved (`Proved rule: "<rule>"`);
- a sentence that can break it gets a suggestion, with a case, as above;
- a rule that the prover cannot settle for every change (for example, a `No two ... may have the same ...` rule whose uniqueness it cannot decide statically) is listed by `--prove` as `CAN'T TELL for every change: "<rule>"`, never as proved.

A rule on a subkind also holds when a thing is changed through its parent kind (in a verb, a loop, or a `Keep` on the parent kind). Such a change is refused at runtime if it breaks the subkind's rule, and `--prove` checks those changes too instead of calling the rule proved.

For a mandatory compile-time guarantee, write `provably` in the rule. For example, `A knight's purse is provably never less than $0.` must be proved across every creation and reachable mutation; a counterexample or an unknown proof refuses the program. `Provably, no two members may have the same badge.` similarly requires proof that live instances keep distinct badges. These forms must appear in the kind's defining file before instances are created or changed. Runtime rule checks remain active as a backstop.

### 4. Loops

```text
Each time round, <condition>.
```

One or more of these sentences may open a `Repeat`, `While` or `For each` block. (`Each` is reserved and starts no sentence today.)

- It must hold when the loop starts, and at every point a round can end: its last sentence, `Skip this round` and `Stop repeating`.
- After a `While`, the program may rely on it, and on the `While`'s condition being false.
- In a `For each`, it may describe only what doesn't depend on how far the loop has gone, since there are no words yet for "the items so far".
- Without it, a promise that depends on what a loop did gets "I can't tell", naming the loop, with this sentence as the hint.
- To establish termination of a `While`, add `Each time round, <measure> gets smaller.` The verifier checks that the measure is nonnegative on entry and drops by at least 1 on every path that continues the loop. Recursive verbs and worked-out values can use `Each recursive call uses a smaller <measure>.` for numeric measures or a strict structural sub-part of an immutable record or choice. These are proofs for the declared cases, not general time bounds; a path that cannot be shown to decrease fails or remains unknown.

Euclid's own method (`examples/euclid.english`), with promises:

```text
To work out the common measure (number) of a left (number) with a right (number):
  This value works only when the left is more than 0 and the right is more than 0.
  By the end, the answer is more than 0 and the answer is at most the left.
  Let p be the left.
  Let q be the right.
  While p is not q:
    Each time round, p is more than 0 and q is more than 0 and p is at most the left and q is at most the right.
    If p is more than q:
      Subtract q from p.
    Otherwise:
      Subtract p from q.
  The answer is p.
```

That the answer divides both numbers is beyond what this plan can prove. The example file also uses `the common measure` inside `the common multiple` and `the lowest terms`, which must then show the same condition, by their own `This value works only when` or an `If`.

## What the compiler assumes

At each promise, the compiler knows:

- every `never` and `always` rule, for every thing of its kind;
- variables made with `always`;
- the range of each type: a chance from 0% to 100%, a choice of its set, `yes` or `no`; the prover does not add a positive lower bound to judge likelihoods;
- an approximate `real` is finite and follows runtime floating-point behavior; exact-number reasoning does not silently treat it as a fraction;
- the `works only when` of the verb or value it is in, and the `Each time round` of the loops around it;
- what the sentences before it did, on every path to it, including the failure path of a `Try`, after which the world is as it was (section 8.5);
- after a top-level sentence that changed something and ended without a problem, that every one-way kept value and settled block (section 9.5) has been carried out, with what they changed. After a problem, in `If that fails:`, the world is put back and nothing has settled. Inside a verb, a reaction or a loop, one-way kept values may be out of date, so nothing is assumed about them there. Two-way `Keep` links update at once, in verbs and reactions too, and the prover follows both directions.

Adjectives and worked-out properties are worked out from their definitions.

Each of these is **any value of its type**, unless the list above says more:

- a reply to `Ask` or `Ask the model`, which can be any number, not only one from 0 to 100;
- a judge's chances for a verdict or a grade, each from 0 to 1 and not required to add up to 1 (section 7.8). A verdict is the choice with the highest chance, the first on a tie, and that is used. A grade is worked out from all the chances and is any choice of its set. If every chance is 0, the reported highest chance is 0;
- a non-whole power, or an approximate calculation beyond its tracked bounds (the square root of a written perfect square is exact, and approximate functions such as `square root`, `sigmoid`, `exponential`, `sine` and `cosine` carry their known ranges);
- what a library gives back or changes;
- each use of a worked-out value, constrained only by its `By the end`, because it may read a file and give another answer next time (section 9.3). An equation or a table of cases reads nothing outside, so its cases are followed where it is used. One that calls itself is followed once, and one whose answer the prover can't work out is any value of its type.

**One answer per question.** The same question about the same thing gets one answer in a run (section 7.8), and the question and the thing are compared as text, after rounding. Two sentences whose questions differ once their fill-ins are known are different questions, whatever they are about, and get different unknowns. Two `Judge` sentences whose question and subject are written the same way, about values the compiler knows exactly, are given the same unknown. Where the question is the same but it or its subject depends on an unknown, two questions might or might not be the same once written out, so the compiler says "I can't tell" and names both sentences. It never assumes two answers are the same, or different, without knowing.

## Facts for AI-backed forms

These checks describe only what the compiler has modeled and tested. A proof about a judge or model's output does not prove the output is factually correct.

### Recognition and judge likelihoods

Each chance is an independent value from 0 to 1. The answers need not sum to 1, and an all-zero answer is valid. A returned likelihood can therefore be 0. For example, a recognition that reports the highest chance can return `0%` when every choice has chance zero.

For single-label recognition with an optional result and a reported likelihood, System 3 proves that a nonempty result meets the requested confidence threshold:

```text
A sentiment is one of positive, neutral or negative.
Let note be "Mixed feedback.".
Recognize the sentiment of note with at least 65% confidence and let mood be the result and let confidence be the likelihood.
If mood is not nothing:
  In every case, confidence is at least 65%.
```

The implication is conditional. A confidence margin can also cause abstention, so an empty result does not prove that confidence fell below the threshold. If the choice set includes the literal choice `unknown`, a low-confidence result can be that nonempty choice; the prover does not treat it as absence or apply the optional-result implication. A multi-label result has the declared choice-set type, so each member is from that set. The prover does not establish which topics the judge should have selected.

`Judge`, `Recognize`, and their likelihoods may fail when a judge is unavailable or returns a bad answer. A `This verb never fails` promise accounts for that possibility. A `Try` can catch it; the failure path has no new result value. A promised likelihood lower bound that contradicts a valid all-zero answer is refused.

This is valid at runtime and prints `0%`:

```text
A rating is one of low, medium or high.
Let note be "Mixed feedback.".
Judge "Rate it" about the note and let rating (rating) be the verdict and confidence (percent) be the likelihood.
Say confidence.
```

Failure handling uses the ordinary `Try` rules:

```text
A sentiment is one of positive, neutral or negative.
To inspect safely:
  This verb never fails.
  Let note be "Mixed feedback.".
  Try:
    Recognize the sentiment of note with at least 65% confidence and let mood be the result.
  If that fails:
    Say "no judge".
Inspect safely.
```

### Grounded extraction

`Extract` asks a model for values and quoted evidence. At runtime, EnglishScript checks that each nonempty quoted passage appears verbatim in the source and that supported typed values match the passage. It retries a bad reply up to three times, then raises a recoverable extraction error. These runtime checks establish the evidence for the particular reply; System 3 does not prove the text-to-value relationship by inspecting arbitrary text.

When a grounded field's value is present, System 3 tracks that its passage and offsets are present, the passage is nonempty, the start is at least 1, the start is at most the end, and the end is within the source text's length. Those bounds are conditional on the value being present:

```text
An invoice info is a record with:
  an amount (USD).
Let raw be "Invoice for $250.".
Extract an invoice info from raw and let found be the result.
If found's amount's value is not nothing:
  In every case, found's amount's start is at least 1.
  In every case, found's amount's start is at most found's amount's end.
  In every case, found's amount's end is at most the length of raw.
```

The prover does not derive a quote's contents from its offsets or prove the substring match itself. Unsupported extraction details stay unknown; the runtime grounding check remains in force.

### Semantic collection filters

A semantic filter combines ordinary pure conditions with judge decisions. System 3 can prove that each result item came from the source and passed the pure conditions. It bounds the result length by the source length and by `Keep the N most relevant` when that top-k limit is present. It does not prove judge decisions, that a result is nonempty, or an exact result count. `Judge at most N items` limits the work and can fail if too many items reach the judge.

For example, a pure rule can still be checked for every returned article:

```text
EnglishScript 1.13.
An article has a status (text).
There is an article called Alpha whose status is "published".
There is an article called Beta whose status is "draft".
Let matches be all articles where:
  The article's status is "published".
  According to a judge, the article is useful with at least 80% confidence.
  Judge at most 2 articles.
  Keep the 1 most relevant.
In every case, the number of items in matches is at most 1.
In every case, for every candidate in matches, candidate's status is "published".
```

The operation may fail if an item reaches the judge or the scan limit can be exceeded. If the prover can establish that the source is empty, or that all exact source items fail the pure conditions, it does not add a judge-failure path. Otherwise it stays conservative. A surrounding `Try` can catch a semantic filter failure.

### Verified rules and calculations

A verified rule or calculation is accepted only after its model-authored candidate compiles in isolation and its input bounds, no-failure obligation, and stated postconditions are proved. A verified call checks its inputs at runtime and makes the proved postcondition available to System 3. This proves the returned value satisfies the written contract; it does not prove that an external claim or a judge's opinion is true. Failure to establish the candidate leaves no verified value to call, and a verified call does not by itself satisfy a `never fails` promise.

```text
Ask the model for a verified rule called eligible for "eligibility":
  Inputs:
    The years (number, between 0 and 50).
  In every case, the answer is yes or the answer is no.
Let valid be eligible with years as 5.
Say valid.
```

For a shorter version of a calculation, the host can call `englishscript._evolution.verify_optimization`. It checks both versions against the same contract, then proves that they give the same answer for the same inputs and shared state. Two different fields or globals must stay distinct even if their starting values happen to match. This check covers pure calculations, including `If` branches, comparisons, text or choice answers, and non-recursive helper calculations. Acceptance also requires fewer symbolic operations (arithmetic, comparisons, branches, helper calls and local assignments). The result is a review decision. It neither installs the change nor predicts elapsed time.

## What the compiler says

Every promise gets one of three answers:

| Answer | When | What it shows |
|---|---|---|
| holds | proved for every case | nothing, or a note with `--explain` |
| doesn't hold | a case breaks it | the case, the values it leads to, and the line where it goes wrong |
| I can't tell | something stops the proof | what it is, and how to help: a `works only when`, an `Each time round`, an `If`, or `For example` to check it while running instead |

"I can't tell" refuses the program when it is run or tested. In the playground and the linter, while a program is being written, it is a warning, so that writing a promise doesn't stop the rest of the page from working. So a program can lint with no errors and still be refused when it runs; the linter's tally counts these warnings on their own (`2 promises I can't tell about`) to make that plain. A promise that might not hold promises nothing.

**Things the compiler can't tell about, at first:** arbitrary text contents beyond equality, known lengths, word counts (including `Summarize ... in at most N words`), `contains`, `starts with` and `ends with`; general collection contents beyond the tracked forms below, or exact results of a semantic judge; `is divisible by`, remainders and some rounding; uncertified operations on approximate `real` values; how many times `Repeat` goes round without a suitable measure; two unrelated unknowns multiplied together; anything inside a loop without `Each time round`; anything after a sentence that uses a library. Exact collection literals, finite membership, non-empty list tracking, ordering (`is in order of`), quantified index ranges and tracked permutations, semantic-filter bounds, and the specific extraction facts described above are handled where tested. Other unsupported cases remain `I can't tell` rather than being treated as true.

**A case is checked by running it.** It is written as a transcript (section 7.8, record and replay), and the program is run with it before the case is shown. Answers in the transcript are short decimals, because a judge's answer is read as one. A case that can't be written that way, or that doesn't break the promise when run, becomes "I can't tell". The same goes for a case found after a loop or a call to another verb, where the prover knows only what was promised: it is run, and it is called a failure only if the promise breaks. Rules (`never`, `may never`) and `This verb never fails` are treated the same way. If the first case breaks nothing, up to 60 are tried, with larger and smaller inputs and the numbers the program names, and at most 40,000 sentences are run for one promise. A case that the verb's own `works only when` rules out is never counted.

**A refused change is put back.** A change that breaks a rule stops there, so a sentence after it is checked only for the values that the rule allows, and the `If that fails:` part starts from what was true before the `Try`.

**Showing a case.** `--prove --write-case case.txt` keeps the transcript, so `--model replay:case.txt` shows the failure happen.

**A verb is proved as if it ends.** `By the end` says what holds if the verb ends, not that it does. At runtime, a `While` that passes 1,000,000 rounds ends with a program fault (section 8.3); a static termination proof does not remove that safety cap.

**The same answer every time.** The prover's limits are counted in the program's own terms, never in time or in solver steps: at most 1,024 paths before a promise and 10,000 unknown values at once. Past either limit, the answer is "I can't tell", naming the limit. A faster solver therefore cannot change which programs pass.

Promise failures use the **Promises** error category in section 10 and the `category` field of `--lint --json`.

### Why one promise holds, or where it was lost

`--prove --explain-proof LINE` takes one promise and shows the branches that the prover followed to it. Add `--json` for the same as data, and write `rules.english:10` for a line of a chapter. In a project, use `python -m englishscript prove . --explain-proof LINE`.

```text
  Branch 3: holds
    line 4: If the surplus is less than $0: no
    line 6: If the surplus is more than $13: no  [needed]
    line 8: The answer is the surplus.
    Known here: the answer is at least $0 and at most $13.
```

- `[needed]` marks a fact that the claim no longer follows without. The prover forgets that one fact and tries again.
- For a claim that fails or can't be told, it names the last sentence before which the claim was still established, and what is still known after it. It says this only when the prover recorded such a point.
- A failing claim comes with the case that `--write-cases` would write, and says whether that case broke the promise when it was run.
- An assumption is shown with the sentence that declares it. A promise that no path reaches is labelled so.
- An explanation can be cut short, and then says so. The verdict is always the one from the ordinary proof, and an explanation is never evidence for one.
- `--prover lean` gives only a verdict, so its branches are not made up. In a program with private properties, no values are shown.

## What a promise doesn't cover

- **It proves what is written, not what is meant.** A missing promise checks nothing.
- **It says nothing about whether a judge is right**, only what the program does with any answer it could give.
- **It doesn't guarantee every loop ends or say how long anything takes.** The declared numeric and structural termination measures above prove only loops and recursive calls that meet those checks; they provide no general time or resource bound.

## How the verifier works

The default prover uses Python's standard library and EnglishScript's own constraint solver; an external Lean prover is optional. The compiler builds executable steps and symbolic forms for proof checking side by side. The verifier follows those forms through symbolic states, splitting uncertain values into possible cases and keeping exact rational arithmetic where supported. Unsupported operations and exceeded limits stay `I can't tell`; they are not assumed true. A counterexample is run against the compiled program before it is reported.

The original phases 0–5 were delivery milestones, not a current feature backlog. All are complete, and the supported extensions described in this guide and in section 15 of `docs/SYNTAX.md` have their own tested boundaries.

### Testing the prover

A prover that is wrong is worse than none.

- Every case it shows is replayed, and must break the promise.
- Feature tests include promises that should hold and promises that should fail or remain unknown. Boundary cases such as 0% and 100% are tested where the feature requires them; test coverage is selected, not exhaustive.
- Runtime validation remains active for the behaviors the prover models, including the exact grounding checks for extracted evidence. A proof does not replace those checks or make a judge's answer more reliable.

### Additional fragments the prover checks

The original promise examples above are not the whole implemented proof surface. The following fragments are supported today, within the limits below; they still use `In every case` and the same three outcomes.

**Rewritable verbs.** `This verb may be rewritten.` opts a verb into a sealed contract. A candidate body is compiled in isolation and proved against the same input conditions, result bounds, no-failure promise, change limits and external-effect limits. The proof is of that contract for the new body; it is not a proof that the new body is equivalent to the previous one or that the contract states every business requirement. An unproved obligation, unsupported shape, effect, or failure is refused; an obligation the prover cannot settle is reported as `I can't tell` and fails closed. After installation, later calls use the checked body and the active revision number is not treated as a constant in promises:

```text
To calculate rate for a base (number), giving (number):
  This verb may be rewritten.
  This verb works only when the base is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least 0 and the answer is at most the base times 2.
  The answer is the base times 1.

Verify a revision called doubled rate for calculate rate:
  The answer is the base times 2.
Install doubled rate.
Calculate rate for 10 and let result be the result.
In every case, result is at most 20.
```

Here the candidate is accepted because it meets the sealed range, although it changes the answer from 10 to 20 for input 10. The bound holds after installation; a promise that the result is still 10 then fails. The tests also check rejection of an unproved original, unknown arithmetic, contract drift, effectful candidates and malformed input shapes. Rewritable verbs are not limited to pure straight-line arithmetic: a rewritable verb may also change stored properties (proved against its contract and the program's rules), call other verbs, and use bounded `Repeat` loops, and a revision can be tried on a share of calls with automatic rollback if a rule breaks. Even so, the proof checks only the declared contract, not general program equivalence or whether a model selected the intended policy. See [revision proof tests](../tests/test_revision_proofs.py) and [revision tests](../tests/test_revision.py).

**Finite decisions.** In `Use structured English.`, `Depending on ... , covering every case:` is expanded using the finite values declared for each subject. Every combination must appear exactly once: a gap, overlap, undeclared domain or unresolvable subject is rejected before compilation. The resulting ordinary branches refine a choice value, so System 3 can prove facts about the branch results. For example, this tested two-choice decision proves that its delay is at most 2; changing the bound to 0 makes the promise fail:

```text
Use structured English.
A priority is one of normal or urgent.
Let the level (priority) be urgent.
Let delay be 0.
Depending on the level, covering every case:
  For normal:
    Set delay to 2.
  For urgent:
    Set delay to 1.
In every case, delay is at most 2.
```

The same front end checks finite products of declared choices and bounded whole-number domains. It does not infer a domain from the arms or prove that a decision is wise; it proves properties of the exhaustive cases that were written. See [finite-choice tests](../tests/test_full_choices.py).

**Schema migrations.** An `Upgrade` is accepted only when its source version and SHA-256 schema pin match its declared old schema, every old field is copied once, every new field is supplied once, and System 3 proves the stated end-state invariant for each mapping or calculation. Supported mappings preserve field types, except an optional scalar may be lifted to a matching list when both present and absent cases are specified. Upgrades also support `money` fields, defaults, conditional calculations (`as ... if ..., otherwise ...`), kept totals and chains of versions, and can be applied to a JSON file with `python -m englishscript migrate`. Missing invariants, mismatched types, effects, unsupported calculations, or an unknown proof refuse the migration; no partial batch is returned. At application time, each input record is checked against the complete old schema and each result against the new schema. The migration is tied to the exact entity, version and schema pin, and the original dataset is not mutated.

```text
Upgrade invoice from version 1.0 to version 2.0 pinned "sha256:4abcc55de16ac3edb1cc9b6f023228be1debe827ffea468c2ca74d0eb5dc25c3":
  Previously, an invoice had permanent id (text) and amount (number).
  Now, an invoice has permanent id (text) and original amount (number) and amount (number).
  Copy the previous "permanent id" to the migrated "permanent id".
  Copy the previous "amount" to the migrated "original amount".
  Calculate the migrated "amount" as the previous "amount" * 100.
  By the end, the migrated "permanent id" is the previous "permanent id".
  By the end, the migrated "original amount" is the previous "amount".
  By the end, the migrated "amount" is the previous "amount" * 100.
```

A divide-by-an-expression that may be zero stays unproved and is refused. The staged API also makes activation a single checked world change: any intervening world change makes the proposal stale, and a proposal can be activated only once. These are tested runtime safeguards, not additional mathematical theorems. See [migration tests](../tests/test_migrations.py), [calculation tests](../tests/test_migration_calculations.py), and [staged migration tests](../tests/test_staged_migration.py).

Run `python -m englishscript check-upgrade current.english proposed.english --reaction 2` to check the second top-level reaction. The chapter must be self-contained. Only that reaction's body can change. Its trigger, sibling reactions, declarations and their order must stay fixed. The command checks initialization in isolation, shows the diff and both pins, and stops before activation. An accepted preview does not prove that a later live world still matches it.

**Ordered numeric guards.** A piecewise numeric value uses its first matching guard, even when guards overlap. A fully shadowed row is rejected as unreachable. If the guards prove a full partition of the input range, an `otherwise` row is unnecessary. If a property may be nothing, a numeric partition does not prove it is present. The lowered conditions refine the path, allowing `By the end` result bounds to be proved.

```text
EnglishScript 1.25.
A order is a record with a total (money).
The shipping cost of an order is:
  $0 when its total ≥ $50.
  $5 when its total ≥ $20.
  $8 otherwise.
```

For a total of $60, the result is $0 because the first guard wins; for $30, it is $5. The prover can establish a declared return range from lowered guarded branches, while an optional input still needs an explicit presence check. See [equation tests](../tests/test_equations.py) and [guard tests](../tests/test_equation_guards.py).

**Numeric intervals.** `from ... to ...` introduces one value whose bounds are exact. `is always` asks whether every represented value satisfies a comparison; `could` asks whether at least one does. The prover tracks shared affine sources, so a value minus itself is exactly zero, while two separately introduced ranges remain independent:

```text
Let estimate be from 8 to 12.
Let same estimate be estimate - estimate.
In every case, same estimate is always at least 0.
In every case, same estimate is always at most 0.
In every case, estimate is always at least 8.
In every case, estimate could be more than 11.
```

The bounds are sound even when an operation gives only an enclosure. A universal comparison can use a sufficient bound; an existential `could` claim needs the interval to describe attainable values closely enough. For example, multiplication of an interval by itself has a supported square bound, but general nonlinear expressions may only have a wider enclosure. If that enclosure cannot settle the requested comparison, the result is `I can't tell`; the prover does not treat the bounds as if every value between them were attainable. Division by an interval containing zero is refused at runtime. See [the interval tests](../tests/test_intervals.py) for correlated, independent, nonlinear, and money cases.

**Finite pair quantifiers.** A universal claim over a known finite list or set can bind two independent items. The current bounded form checks the ordered Cartesian product, including each item paired with itself:

```text
Let values be a list of 0 and 1.
In every case, ∀ a, b ∈ values, a is not b ⇒ a + b is at least 1.
```

The prover unrolls this only when it can follow the collection's exact members, and only up to 64 items; proof path limits still apply. Unknown collection contents, unsupported body conditions, or exceeded budgets produce `I can't tell`. A failed claim reports a pair witness. At runtime, the same quantifier means the condition must hold for every ordered pair; an empty collection makes the universal claim true. The English `for every a and b in values, ...` form is also available. The mathematical glyphs require the versioned math-notation opt-in. Conditions can also speak about list positions (`marks[2]`), quantified index ranges (`∀ i ∈ [1, |marks|), marks[i] ≤ marks[i + 1]`, or `for every i from 1 to ...`), and permutations (`is a permutation of`). The prover shows that a sorted answer is sorted and a permutation, and follows position and pair conditions through loops and additions. Unbounded domains, general existential quantifiers, and arbitrary multiset or permutation proofs remain outside this fragment.

**Answer multiplicity.** A value-returning verb or worked-out value can declare whether it gives one answer, at most one optional answer, at least one item in a list or set, or may give several. For example:

```text
To find values, giving (list of numbers):
  This verb gives at least one answer.
  The answer is a list of 1 and 2.
```

System 3 checks the declared result shape, the nonempty obligation for “at least one,” and the associated no-failure promise. An empty result fails the nonempty obligation. “May give several answers” permits a collection result but makes no nonempty claim. A failed call is not counted as an empty answer: failure and absence are separate outcomes.

**Cached empirical scores.** A judged adjective can explicitly store a judge's confidence as an optional percentage on the subject. Once present, System 3 knows the score lies between 0% and 100%:

```text
A message has a body (text), a judged suspicion (percent, if any).
A message is suspicious according to a judge when:
  "It asks for a password."
There is a message called Alpha whose body is "Send the password now.".
Judge whether Alpha is suspicious and set Alpha's judged suspicion to the assessment.
If Alpha has a judged suspicion:
  In every case, Alpha's judged suspicion is at least 0% and Alpha's judged suspicion is at most 100%.
```

The cache is written by the explicit `Judge` action, cannot be forged by an ordinary `Set`, and does not silently trigger another judge call when read. The proof establishes only the declared numeric range and program behavior; it does not establish that the judge's score is accurate, calibrated, or factually correct. See [the judged-adjective tests](../tests/test_judged_adjectives.py).

## What does reversing a patch prove?

The following program saves a reading, changes it, then restores the starting point. It asks whether applying the recorded change and its inverse leaves the world as it was.

```englishscript
Use structured English.
A dial has a reading (number).
There is a dial called Gauge whose reading is 0.
Let saved be a snapshot of the world.
Set Gauge's reading to 1.
Let change be the changes from saved to the world.
Restore the world to saved.
Apply change to the world.
Reverse change on the world.
In every case, the world is the same as saved.
```

The promise concerns paths that reach the last sentence. The runtime checks permission and conflicts before changing the stored fields. An unsuccessful operation can raise a recoverable problem. The proof depends on the identity of the saved state and the patch, the writer's authority, and the uninterrupted reversal. Replacing the snapshot or making a separate change can invalidate that reasoning. The [regressions](../tests/test_patch_proof.py) include an intervening edit that survives the reversal.

The runtime refuses to restore a world with reactive callbacks. For that case the checker reports `unknown`, even if the changes would cancel out on a plain record.

Run `python -m englishscript causes FILE` for a trace of observed mark changes and the nested changes they trigger. Add `--event 4` to follow only the effects reachable from the fourth event. The trace gives line numbers and event IDs. It omits values and refuses programs with imports, protected fields or external effects. An event without a recorded link may still depend on an earlier action. This trace alone cannot justify undoing an action.

If an action also caused other actions, the host can ask `englishscript._causal_repair.plan_repair` for a preview. The caller supplies the events and the evidence connecting them. Without an explicit statement that the history is complete, the planner supplies no reversal. Even with that statement, the preview remains unverified. It checks for conflicting writes and prepares inverse changes in reverse causal order. Applying a change still requires authorization and a check of the live rules. If any event in the chain had an irreversible effect, the result instead lists compensation tasks for review. It executes none of them.

Other forms have different limits. A tensor shape can be proved even though the elements are approximate. The checker treats a knowledge assumption as uncertain.

### What if the model never gives a usable answer?

```englishscript-dev
Propose until accepted, at most 2 times:
  Ask the model "How many seats?" and let seats (number) be the reply.
Accept when:
  seats is at least 1.
Otherwise:
  Set seats to 1.
In every case, seats is at least 1.
```

There are two ways to reach the promise. Either the reply passed the check or the program set the number of seats to 1. Change the fallback to 0 and the promise fails. A malformed reply can reach the fallback even when every correctly typed reply would pass. The checker represents that possibility separately. It does not predict the number of requests or the usefulness of an answer.

## What does Lean check?

With `--prover lean`, the compiler translates supported obligations into Lean theorems. A successful check establishes the translated claim. If Lean cannot finish the proof, the claim stays open. For instance, after `Let total be 3.`, Lean can confirm `In every case, total is 3.` Failure to prove `total is 4` by itself supplies no counterexample.

[Core.lean](../lean/Core.lean) is a small executable model of integer expressions, assignments, branches and promises, used by `build_native_lean` and its tests. [Semantics.lean](../lean/Semantics.lean) defines both the operational semantics (`EnglishScriptSemantics`) and a symbolic obligation checker (`EnglishScriptSymbolic`) for a larger fragment, using Lean's core library alone (no Mathlib, no `sorry`, no `native_decide`, and only Lean's three standard axioms `propext`, `Classical.choice` and `Quot.sound`): whole and fractional numbers, yes/no values, text equality, variable assignment, `If`/`Otherwise`, `Repeat <n> times`, `While` loops with an `Each time round` promise and a decreasing measure, calls to verbs and worked-out values with `works only when` and `By the end`, things with stored fields (including two names pointing to the same thing), and `Try`/`If that fails` rolling back variable and field changes.

**What Lean proves.**
- **Concrete runs:** `checker_sound_and_terminating` (and `every_run_sound`) proves that whenever the concrete checker accepts a program from an initial state, the program stops in a finite number of steps, no `works only when` fails, and every promise encountered (`In every case`, `Each time round`, and `By the end`) holds at the point where it appears. A later assignment cannot repair an earlier failed promise, and `Try` cannot catch a failed `works only when`. `while_inductive_sound` proves for all states that any `While` loop whose invariant holds on entry and is preserved while a nonnegative measure drops by at least 1 each round terminates with its promises intact.
- **Symbolic checking for every input:** `EnglishScriptSymbolic` models System 3's symbolic obligation checker over unknown numbers, yes/no values and thing parameters (splitting aliased vs distinct thing writes soundly), checking `works only when`, `By the end`, `In every case`, `If`/`Otherwise`, contract-based calls, `Repeat` and `While` loops (through their invariants and decreasing measures), and `Try`/`If that fails` rollback. Linear rational arithmetic is checked by `checkFarkasUnsat` using nonnegative rational Farkas-style multiplier certificates found outside Lean; anything the checker cannot decide returns "unknown" (`false`), never "holds". Inside Lean's kernel, `checkFarkasUnsat_sound`, `symCheckVerb_sound`, `symCheckWorkout_sound` and `symCheckProgram_sound` prove directly over `EnglishScriptSemantics.evalStmt` and `runProgram` that whenever the symbolic checker accepts, then for **every** starting state and **all** argument values meeting `works only when`, every completed run keeps every promise and `By the end`, and never fails a callee's `works only when`.

**What is only tested, and what stays outside the Lean model.** Lean proves properties of the Lean model, not of the Python codebase itself. [tests/test_lean_semantics.py](../tests/test_lean_semantics.py) translates compiled programs directly from the compiler's symbolic (`sym`) trees into `Semantics.lean` (refusing anything outside the fragment by name), generates exact-rational Farkas certificates in Python for Lean to verify, and runs differential tests comparing both concrete execution and symbolic verb verdicts (including seeded random verbs with unknown inputs, aliasing, contracts, loops and rollbacks) against the Python prover and concrete runs in the Python interpreter. [tests/test_lean_core.py](../tests/test_lean_core.py) keeps the smaller integer comparison for `Core.lean`. Both comparisons with Python are empirical tests, not machine-checked proofs of the Python interpreter, prover or translator. Features outside the Lean fragment today include reactive `Keep`/`Whenever` rules, kind `never`/`always` rules, `For each` and collections, arbitrary text operations, AI judges/models, approximate `real` values, and recursive verbs.

### Programs built through Lean

`native ... --backend lean` turns a program into Lean and builds it with Lean's own compiler:

```text
$ python -m englishscript native bank.english --backend lean -o bank
Built Lean program at bank.
Lean proved 1 of 2 checks. The program runs without the ones that are proved.
- Line 8, rule check: left out, proved. An account's balance is never less than 0.
- Line 13, rule check: still checked while it runs. An account's balance is never less than 0.
```

In the built program an account can't exist without a proof that its rules hold. A change to it needs a new proof. Where Lean finds that proof from the `If` around the change, what the verb works only when, and the rules that held before, no check is left in the program. Everywhere else the program makes the check as it runs, and stops with the same message as the interpreter. Checks for dividing by zero and for what a verb needs are treated in the same way. Lean checks the final program again before it is built, with only its three standard assumptions, so a check can't be left out by mistake.

The build accepts one file with kinds, named things, numbers, money, percentages, text, choices, stored adjectives, rules about a thing's own properties, verbs, values worked out in one step, `If`, `Repeat`, `While`, `For each <kind>` (over every thing of the kind; filtered loops such as `For each knight whose age is 5` are refused), `Say`, `Stop` and `Fail because`. It names anything else and refuses, such as reactions, `Try`, lists, asking, kinds of kinds, and things made after the start.

The translation from EnglishScript to Lean is tested, not proved: [the tests](../tests/test_native_lean_program.py) compare built programs with the interpreter. `By the end` and `Each time round` promises are proved by the built-in prover and not checked again here.

The older `build_native_lean` function in `englishscript.native.lean` accepts a smaller fragment. It translates closed integer assignments and assumption-free promises into that model. A Lake build must first prove that the model accepts the translated commands and that all their obligations hold. The resulting executable prints `verified` and each variable's final value in order of first assignment. The [native test](../tests/test_native_lean.py) starts a total at 3, adds 2 and checks the result against the interpreter. This does not prove that the translator itself preserves every program.

When Lean can't finish by itself, a model may suggest the steps of the proof. Add `--model` with any listener that answers `Ask the model`:

```text
python -m englishscript shifted.english --prove --prover lean --model anthropic
```

The model receives the theorem, the definitions it uses and Lean's complaint. Its steps replace the steps of the proof and never the theorem, and Lean checks the result. If Lean refuses it, the model sees the new complaint and may try again, three times for each promise. Time spent waiting for the model doesn't count against Lean's time limit. Without `--model`, nothing is sent anywhere. With `record:` and `replay:`, a proof found once can be checked again without asking.

Suggested steps are not trusted. They may use only a fixed list of proof words, the names in the theorem and the facts of Lean's core library, so they can't add a rule, run a command or leave a gap. After Lean accepts the steps, it is asked which assumptions the proof rests on. Anything beyond Lean's three standard ones and the assumptions your program states leaves the promise at `CAN'T TELL`. A wrong suggestion can therefore waste time and can't make a false promise hold.

A host can pass its own `model` callback to `check_with_lean`, or `proof_model` to `prove_source`. It returns `{"script": "..."}` with proof steps, or `{"tactic": "trivial"}` to choose one of the permitted names it was sent.

## Left for later

- Targets for `This verb changes only` that cover making or removing things. In the structured front end, a whole-object target already covers its stored adjectives and properties.
- General relationships among several things remain outside the prover's rule language. The special `No two <kind> may have the same <property>` invariant, including its mandatory `Provably` form, is supported.
- General promises about arbitrary text, collection contents and groups. The finite list, set, index-range and tracked ordering or permutation fragments above are supported; arbitrary contents, semantic results, and general multiset or permutation reasoning are not.
- A termination measure proves only the loop or recursive call patterns described above. The prover does not guarantee termination for all programs or establish execution-time bounds.

## Open questions

- Should `works only when` also be allowed in the heading: `To move ... to a taker (knight), only when ...:`? It would put the condition where a reader of the verb looks first, but makes headings long.
- Should a promise be allowed to say "at this point" outright (`At this point, in every case, ...`)? `In every case` alone may be read as "always".
