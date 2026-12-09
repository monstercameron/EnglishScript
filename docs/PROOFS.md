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

The selling point is one sentence: **whatever a judge or a model says, this decision holds.** On the systems page that would be a fourth layer under Systems 0, 1 and 2: models advise, the program decides, and promises show the decision is right in every case.

## Why it fits

EnglishScript already proves three things before a program runs, and calls none of them proofs:

| Already promised | Where |
|---|---|
| Every value has the right type. | section 2 |
| A value that may be nothing is never used until the program has shown it is there. | section 2, "Nothing" |
| Working something out changes nothing. | section 9.3 |

The check for nothing is the model. It refuses `Say Tom's mount's speed + 1.` until the program has shown, with an `If`, that Tom has a mount. Promises work the same way: **show it, and the compiler stops refusing.**

Two more things help:

- **Arithmetic is exact** (section 2), except square roots and powers that aren't whole, which section 5.3 approximates. A proof about the rest of the arithmetic is a proof about what the program actually does.
- **A judge's answer has a known shape.** A chance is from 0% to 100%; a verdict is one of a set. So "whatever the judge says" is a range the compiler can cover completely, without asking any model.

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

These may open the block of a verb, in this order, each at most once. The block of a `To work out` may open with `This value works only when` and `By the end`.

**`This verb works only when`** is what the verb needs.

- Inside the verb it may be relied on.
- **Every sentence that uses the verb must show it**, as the check for nothing does: with an `If`, or because it follows from what is known there. The mark reads: `Move works only when the giver's purse is at least the amount, and here it may not be.`
- A use inside a `Try` must show it too. A broken `works only when` is never a problem to recover from. A verb that should fail and be caught says so in its block, with `Fail because` (section 8.5).
- A worked-out value that works only when something holds can't be used in an adjective, a worked-out property, a rule or a kept value, because those are worked out whenever they are needed, and there is no sentence around them to show anything.

**`This verb changes only`** names what the verb may change.

- A target is a stored property of a role or of a named thing (`the giver's purse`, `Gawain's purse`), `each <kind>'s <property>`, a top-level variable, or `the file <text>`. A chain such as `the giver's mount's speed` is not a target. The targets are separated by commas and `and`, which no name can contain.
- Anything else the verb changes is refused, naming the sentence that changes it, and the mark offers the target to add. A verb that changes a stored adjective (`Now`), or makes or removes a thing, can't have this sentence yet: there are no targets for those in this plan.
- What counts is everything the verb sets off while it is carried out, once the whole program has been read: the verbs it uses, and the reactions to its changes, written anywhere, before or after it. So a `Whenever` added later can make an earlier verb's promise false. The program is then refused at the `Whenever`, naming the verb and the target to add. Where there is no such target, because the reaction changes a stored adjective or makes or removes a thing, the mark says so: `This verb changes only` in that verb can't cover the change, so either the sentence comes out of the verb, or the verb leaves out `This verb changes only`. That is the cost of a promise that means what it says: one reaction can mean editing several verbs.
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

A `never` or `always` rule (section 4.5) stays exactly as it is: checked while running. The compiler also tries to prove that each sentence that changes a stored property keeps it, and the linter says what it found:

- a rule kept by every sentence that changes it is reported as proved;
- a sentence that can break it gets a suggestion, with a case, as above.

The check while running is never left out. A library, an event from a page, a reply or a file can change a property in ways no proof sees, and a mistake in the prover must stop the program, not let it go on broken.

### 4. Loops

```text
Each time round, <condition>.
```

The first sentence of a `Repeat` or `While` block. (`Each` is reserved and starts no sentence today.)

- It must hold when the loop starts, and at every point a round can end: its last sentence, `Skip this round` and `Stop repeating`.
- After a `While`, the program may rely on it, and on the `While`'s condition being false.
- A `For each` may have it too, but only about what doesn't depend on how far the loop has gone, since there are no words yet for "the items so far".
- Without it, a promise that depends on what a loop did gets "I can't tell", naming the loop, with this sentence as the hint.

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
- the range of each type: a chance from 0% to 100%, a choice of its set, `yes` or `no`;
- the `works only when` of the verb or value it is in, and the `Each time round` of the loops around it;
- what the sentences before it did, on every path to it, including the failure path of a `Try`, after which the world is as it was (section 8.5);
- after a top-level sentence that changed something and ended without a problem, that every kept value and settled block (section 9.5) has been carried out, with what they changed. After a problem, in `If that fails:`, the world is put back and nothing has settled. Inside a verb, a reaction or a loop, kept values may be out of date, so nothing is assumed about them there.

Adjectives and worked-out properties are worked out from their definitions.

Each of these is **any value of its type**, unless the list above says more:

- a reply to `Ask` or `Ask the model`, which can be any number, not only one from 0 to 100;
- a judge's chances for a verdict or a grade, which need not add up to 1 (section 7.8). A verdict is the choice with the highest chance, the first on a tie, and that is used. A grade is worked out from all the chances and is any choice of its set;
- a square root, or a power that isn't whole;
- what a library gives back or changes;
- each use of a worked-out value, constrained only by its `By the end`, because it may read a file and give another answer next time (section 9.3).

**One answer per question.** The same question about the same thing gets one answer in a run (section 7.8), and the question and the thing are compared as text, after rounding. Two sentences whose questions differ once their fill-ins are known are different questions, whatever they are about, and get different unknowns. Two `Judge` sentences whose question and subject are written the same way, about values the compiler knows exactly, are given the same unknown. Where the question is the same but it or its subject depends on an unknown, two questions might or might not be the same once written out, so the compiler says "I can't tell" and names both sentences. It never assumes two answers are the same, or different, without knowing.

## What the compiler says

Every promise gets one of three answers:

| Answer | When | What it shows |
|---|---|---|
| holds | proved for every case | nothing, or a note with `--explain` |
| doesn't hold | a case breaks it | the case, the values it leads to, and the line where it goes wrong |
| I can't tell | something stops the proof | what it is, and how to help: a `works only when`, an `Each time round`, an `If`, or `For example` to check it while running instead |

"I can't tell" refuses the program when it is run or tested. In the playground and the linter, while a program is being written, it is a warning, so that writing a promise doesn't stop the rest of the page from working. So a program can lint with no errors and still be refused when it runs; the linter's tally counts these warnings on their own (`2 promises I can't tell about`) to make that plain. A promise that might not hold promises nothing.

**Things the compiler can't tell about, at first:** text beyond being equal to other text; lists, groups and counts; `is divisible by`, remainders and rounding; how many times `Repeat` goes round; two unknowns multiplied together; anything inside a loop without `Each time round`; anything after a sentence that uses a library.

**A case is checked by running it.** It is written as a transcript (section 7.8, record and replay), and the program is run with it before the case is shown. Answers in the transcript are short decimals, because a judge's answer is read as one. A case that can't be written that way, or that doesn't break the promise when run, becomes "I can't tell". `--prove --write-case case.txt` keeps the transcript, so `--model replay:case.txt` shows the failure happen.

**A verb is proved as if it ends.** `By the end` says what holds if the verb ends, not that it does. A `While` that never ends is stopped after 1,000,000 rounds (section 8.3), as now.

**The same answer every time.** The prover's limits are counted in the program's own terms, never in time or in the solver's steps: at most so many ways through the sentences before a promise, and so many unknowns. Past either, the answer is "I can't tell", naming the limit. Because the limits are counted in the program, a faster solver can't change which programs are accepted, and every computer, the playground included, gives the same answers. The figures are stated in section 15.

A new category of mistake, **Promises**, is added to section 10 and to the `category` field of `--lint --json`.

## What a promise doesn't cover

- **It proves what is written, not what is meant.** A missing promise checks nothing.
- **It says nothing about whether a judge is right**, only what the program does with any answer it could give.
- **It doesn't say a loop ends**, or how long anything takes.

## How to build it

### The prover

**No dependencies.** The compiler runs in a browser (Pyodide) and promises "nothing to install". So a small solver of our own: exact fractions (`fractions.Fraction`, as the runtime uses), linear arithmetic by the simplex method with strict comparisons handled exactly, and a case split for `or`, `is not` and choices.

### Reading the program

The compiler turns each sentence straight into Python closures (`Expr.fn`), with no tree to reason about afterwards. There are two ways to give the prover something to read.

**1. Run the real closures on unknowns.** This is tried first.

- A judge's answer becomes a symbolic value, whose arithmetic builds a term instead of a number. When the program has to decide something about a symbolic value, the solver says which answers are possible, and the program is run again from the start down each one, with the real things, properties and rules. So what is proved is what runs.
- This goes through the ways one by one, so it is limited by how many ways there are: twelve `If`s in a row about unknowns may be 4,096. The limit on ways (above) applies, and past it the answer is "I can't tell".
- It runs only for a program with at least one promise, after the whole program is compiled, so other programs pay nothing.

Python decides many things silently, and each must be found and made safe before this way is trusted. An audit of the compiler and runtime comes first, and covers at least:

- **Yes or no, and equality.** A symbolic value asked `if x`, `x == y`, `x in (...)`, or used in `all(...)` must go down each possible way, never take Python's own answer. `isinstance(x, Fraction)` and the like must not misjudge it.
- **Things.** A verb's roles are unknown things. The prover makes them from a small world it builds, and goes through each way they could be the same or different things (the giver is the taker, or is not), since `is` compares real objects.
- **Text.** A symbolic value written into text (`Say`, a fill-in, `fmt`) gives unknown text, so that no later comparison is decided on a stand-in.
- **Problems.** Dividing by an unknown goes both ways: it is zero, and the problem `a division by zero` follows; or it is not. A Python error from a symbolic value that isn't supported is "I can't tell", never taken for a problem of the language.
- **`Try`.** A failed `Try` puts the world back, but keeps what the run has learnt about the unknowns.
- **Answers kept for a run.** A question that depends on an unknown is "I can't tell", as above, never looked up in the run's answers.
- **Libraries.** A library's state can't be made again for each way, so the prover stops at a library's first sentence.
- **Loops.** A loop with `Each time round` is not run round by round. The prover enters its closure, sets everything the block may change, its own variables included, to unknowns, assumes the `Each time round`, runs the block once, and checks it at each way the round can end. It then goes on after the loop with the `Each time round` and, for a `While`, its condition being false. This needs the loop closures to let the prover in, and the reckoning of changes from phase 0, widened to a block's own variables.

**2. A second, symbolic form beside each closure.** This is the fallback if (1) can't be made safe. It costs a second version of every sentence form, roughly 70 kinds of value and as many steps, which will drift from the first unless each test runs both. In return, values can be merged where the ways meet ("if the risk is at least 60%, kept out, otherwise ..."), so the work grows with the program, not with the number of ways.

Phase 1 starts with a prototype of (1). It is kept if it proves and refuses the spam filter and the `Move` verb as shown here, and proves `the common measure` with its `Each time round` as above, with no change to how any value is compiled (`Expr` and the sentence forms), and passes the audit above. Otherwise phase 1 builds (2).

### Phases

Each ends with something the compiler must accept or refuse (`AGENTS.md`). No program without promises may change in meaning or speed.

0. **`This verb changes only`.** It needs no solver: only the reckoning of reads and changes, which section 12 needs too. Done when a verb that changes a property it doesn't list is refused, naming the sentence and offering the target, including a change made by a reaction written after the verb.
1. **`In every case`**, outside loops, over judges', models' and people's answers, with numbers, money, percentages, yes or no, choices and linear arithmetic. Done when the spam filter is refused with that case, the mended one is accepted, a promise after a `While` gets "I can't tell" naming the loop, and every case in the tests replays to a real failure.
2. **`works only when` and `By the end`**, with `as it was` and `the answer`. Done when the `Move` example behaves as shown, a use inside a `Try` that doesn't show the condition is refused, and a `Whenever` added after `Move` that changes a knight's courage is refused, naming `Move`.
3. **Rules proved, as a report.** Done when the linter reports a rule as proved where every change keeps it, and suggests the condition to add for `Move`.
4. **`Each time round`.** Done when the Euclid promises above are proved, and the same `By the end` without the `Each time round` gets "I can't tell" naming the loop.
5. **The site.** Section 15 of `docs/SYNTAX.md`, with its examples run by the tests; promises on the systems page; the playground showing a case under the promise it breaks.

### Testing the prover

A prover that is wrong is worse than none.

- Every case it shows is replayed, and must break the promise.
- Every promise the tests prove is also run many times with answers chosen at the edges: 0%, 100%, and each number written in the program, a little each side. None may break it.
- Each new kind of sentence the prover follows gets a test of both kinds: a promise it must prove and one it must refuse.

## Left for later

- A rule that must be proved, not only checked. `A knight's purse is provably never less than $0.` reads well and is recognised by place (after `is`, only `never` or `always` can follow today). It waits until phase 3 shows how often rules can be proved.
- Targets for `This verb changes only` that are stored adjectives, new things and removed things.
- Rules about several things, from section 14. These need reasoning about whole groups, which this plan doesn't cover.
- Promises about text, lists and groups.
- Promises that a loop ends.

## Open questions

- Should `works only when` also be allowed in the heading: `To move ... to a taker (knight), only when ...:`? It would put the condition where a reader of the verb looks first, but makes headings long.
- Should a promise be allowed to say "at this point" outright (`At this point, in every case, ...`)? `In every case` alone may be read as "always".
