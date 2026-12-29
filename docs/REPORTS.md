# Reports on what a program guarantees and what it leaves unsaid

These commands tell a person or a coding agent more than whether a program compiled. None of them runs the program or uses a model. Each prints for a reader, or as data with `--json`, and the same program gives the same report.

| Command | Question it answers |
|---|---|
| `python -m englishscript FILE --missing-guarantees` | What has not been said about each verb that changes something? |
| `python -m englishscript FILE --unprotected-state` | What can change that no rule speaks for? |
| `python -m englishscript FILE --suggest-invariants` | Which rules does the prover show to hold, and what is a loop missing? |
| `python -m englishscript FILE --semantic-coverage` | What has been said, and how much of it was proved? |
| `python -m englishscript NEW --prove-changes-only OLD` | What could this change affect, and what got worse? |

## How they relate to the older commands

`--certificate` lists what is guaranteed. `--questions` looks for gaps inside sentences, such as a divisor that may be zero or a `Find` with nothing to do when it finds nothing. `--challenge` looks for a sequence of actions that breaks a promise. `--diff` compares what two versions answer. `--why` explains one line. `--mine-specs` proposes patterns from a record of events.

The reports here use the same compiler and prover. `--missing-guarantees` and `--unprotected-state` report what `--certificate` cannot list, because it was never written. `--suggest-invariants` reads the program, where `--mine-specs` reads a trace, and it proves each proposal or says that it could not.

## Evidence

Every claim carries one of these labels.

| Label | Meaning |
|---|---|
| proved | The prover showed it for every case. |
| proved under an assumption | The proof rests on something `--certificate` would list beside it. |
| checked approximately | It uses approximate real numbers. |
| checked statically | The compiler read it from the program. |
| checked while running | The sentence stops a bad change when it happens. It is not proved. |
| broken | The prover found a case where it fails. |
| unestablished, not proved | Nothing shows that it holds. |

## `--missing-guarantees`

For this verb:

```text
To withdraw an amount (money) from an account:
  Subtract the amount from the account's balance.
```

in a program where an account can be frozen, the report asks:

| Question | Sentence that settles it |
|---|---|
| May the amount be negative or zero? | `This verb works only when the amount is more than $0.` |
| May the account's balance go below $0? | `An account's balance is never less than $0.` To have it proved, also `This verb works only when the account's balance is at least the amount.` |
| May it be used when the account is frozen? | `This verb works only when the account is not frozen.` |
| Must it be recorded? | `This verb changes only the account's balance.`, or `An account also has a log (list of money).` with `Add the amount to the account's log.` |
| Who may withdraw? | `Only a supervisor may withdraw.`, with the role that is right for the program |

The command adds each suggested sentence to a copy of the program, compiles it, and reports whether the compiler accepts it and whether the question goes away. It never changes a file. A sentence can be refused, for example when a caller does not yet meet a new `works only when`; the report then gives the compiler's reason. A `may` rule is refused while a call has nobody acting, so the report also lists the calls to put inside `Acting as`.

Questions about frozen, closed or cancelled things are asked only when the kind has such a state. A record is not asked about when the verb already adds to a list, or makes or removes a thing. The questions come from the shape of the program, so some will not matter; a question is not a fault. The report also lists rules and promises that are written but not proved.

`--limit N` sets how many sentences are compiled, 40 unless given. The rest are marked as not tried, and `--limit 0` asks the questions without compiling any sentence. Each one is a full compile, so large programs take a while: proving `apps/support/desk.english` alone takes minutes.

When the answer is that nothing needs to change, say so in the program and the question is closed:

| Meant on purpose | Sentence |
|---|---|
| Anyone may do it | `Anyone may withdraw.` |
| The amount may go below zero | `An account's balance may be less than $0.` |
| There is no ceiling at an amount | `An account's balance may be more than $100.` |
| The case that looks wrong is allowed | `This verb works even when the account is frozen.` |

These sentences change nothing when the program runs. One that contradicts a rule is refused, and the certificate lists them under the choices made on purpose. [Section 8.7 of the syntax guide](SYNTAX.md) covers them, and the questions that have not been answered yet.

## `--unprotected-state`

Lists each stored property or top-level variable that a verb changes and that no rule, constrained type or life cycle limits, the verbs that change it, and those that anyone may use. For an amount it suggests a rule and says whether the prover proves it. Top-level variables cannot have rules; a verb's promise has to speak for them.

## `--suggest-invariants`

Tries `never less than`, `never more than` a number the program compares with, `may provably never decrease` and `may provably never increase` for each changing amount. A rule is listed as proved only when the prover proves it with that one rule added. Proved means that the program as written keeps it, not that it is a rule you want: a balance that no verb raises yet will be shown never to increase. `--limit N` sets how many are tried.

The command also looks for missing `Each time round` sentences. The prover can't settle the last line of this program, because nothing says what each round keeps:

```text
Let packed be 0.
Let remaining be 10.
While remaining is more than 0:
  Add 1 to packed.
  Subtract 1 from remaining.
In every case, packed + remaining is 10.
```

`python -m englishscript packing.english --suggest-invariants` answers:

```text
Proved. Add after line 3, in the loop on line 3 (While remaining is more than 0:)
  Each time round, packed + remaining is 10.
    This is what the promise says; it is true when the loop starts, and no round breaks it.
  With that, the prover settles:
    line 6: In every case, packed + remaining is 10.
```

Each suggestion was added to a copy of the program and proved there, and the promise was proved with it. A sentence that isn't proved is never suggested, and neither is one that leaves another promise worse off. The file isn't changed. Any assumption the proof rests on is listed with it.

If each round added 2 to `packed`, there would be nothing to suggest. The report then says why, and where the loop is simple enough to follow it shows the round that breaks the promise: `packed goes from 0 to 2, remaining goes from 10 to 9`.

- It settles `In every case` and `By the end`, for loops in the program's own top level, verbs and worked-out values. It doesn't look for loop sentences that would settle a `never` rule. Run it on a chapter to see that chapter's loops.
- It tries what the promise says, sums that every round keeps the same, limits taken from the loop's condition and the starting values, and whole numbers. When a round multiplies two changing values or uses an answer from outside, the report names that as the limit.
- `--limit N` also sets how many proofs this search may make, 40 unless given. If it runs out, it says so. The same file always gives the same answer.

## `--semantic-coverage`

Lists every verb and worked-out value with the sentences said about it and the evidence for each, and every changing property with its rules. The totals count what was said and proved. They do not measure whether the sentences say the right things. State changed only by top-level sentences or by libraries is not listed.

## `--prove-changes-only`

Proves both versions and reports each guarantee of the new one, what it was before, what it is now, and why the change could or could not affect it. A change can affect a block that shares a declared name with a changed block, directly or through other blocks. Guarantees that are gone or reworded are listed, so deleting a rule does not pass unnoticed. The exit status is 1 if a guarantee fails or got worse.

Nothing is skipped: every guarantee is proved again, without [kept proofs](#fast-rechecks), and the report says so. The explanation of what a change affects is a reading of shared names and is not used to leave out any proof.

## Reviewing what was left unsaid

`python -m englishscript review bank.english` takes each gap that `--missing-guarantees` finds, and each lookup or `Find` with nothing to do when it finds nothing, and asks it as a choice. Where it can, it makes up a small public case, such as an account holding $30 and a request for $35, and shows how each choice ends. `--json` gives the same as data.

A person records a choice with `--answer ID=A`, using the ID and letter shown. `ID=B:100` gives a choice its limit. `ID=open` puts the question off and `ID=dismiss` drops it. Answering again replaces the choice. After reading what changed in a reopened one, `ID=keep` says it still stands. `--because TEXT` keeps the reason. Choices go into `bank.decisions.json` beside the program, or into the file named by `--record`. `review` never edits the program and never asks a model, so no model advice becomes a decision.

A recorded choice has a status, worked out again on every run:

| Status | What it means |
|---|---|
| `open` | Nothing is recorded. |
| `draft` | A choice was made, and its sentences are not all in the program. It changes nothing and proves nothing. |
| `accepted` | A person has put its sentences into the program, and its example, if it has one, still holds. Each rule says how far it is proved. |
| `deferred` | Put off. |
| `dismissed` | Dropped. |
| `closed` | It was put off or dropped, and the program no longer raises it. |
| `reopened` | The verb, the kinds it is given, who may use it or a rule about them changed. The report names which, and the command ends with status 1. |

Comments, blank lines and changes elsewhere in the program reopen nothing. Sentences that a recorded choice drafted do not count as changes.

For refusing or allowing a change to an amount, the draft is a rule together with an `Example` that expects the refusal and the unchanged amounts, so a verb that does nothing and reports success does not pass it. When the choice is a `works only when`, the doubted call is refused when the program is compiled, so no example can contain it. The draft then has an `Example` of a permitted call, and each later `review` checks that the doubted call is still refused. Choices about who may act, what must be recorded and what to do when nothing is found have no case yet, and say so.

In a program of several files, each sentence to add is shown with its file. A case is tried in the file that teaches the verb, so a verb that a chapter keeps to itself can be reviewed, and its `Example` belongs in that file.

## Fast rechecks

| Command | What it does |
|---|---|
| `python -m englishscript FILE --prove --proof-cache DIR` | Reuses the proofs kept in `DIR` that still fit the program, and keeps the new ones there. |
| `python -m englishscript FILE --prove --no-proof-cache` | Proves everything from the start. |
| `python -m englishscript FILE --prove --explain-cache` | Also says which proofs were reused, and why each other one was made again. |
| `python -m englishscript FILE --prove --watch` | Proves again after each change to the files, with proofs kept in memory only. Add `--explain-cache` for the reasons. |

A program is proved in parts: the top level, each verb, each worked-out value, each reaction, and the kept values together. Every run reads and compiles the whole project. A part is reused only if everything that its verdict can depend on is the same: its sentences, the bodies and promises of all it calls, every kind, rule, unit, assumption and reaction of the program, the prover's limits, the version of Python and the source of the compiler itself. Notes and blank lines make no difference, unless they move a reaction: the compiler records some changes as "a reaction on line 74", so what depends on it is proved again.

In a program whose reactions call most of its verbs, a change to one of those verbs is a change to nearly every part. Such an edit costs about as much as a first proof.

**What is kept.** Only that every promise in a part held. A failure, a "can't tell", a promise that rests on an assumption, a result with its own wording (such as one about a lifecycle) and a proof by Lean are always worked out again. So are the program's examples, and programs with promises about pages or about groups.

**What it relies on.** A kept proof isn't checked step by step when it is reused. It is trusted because it is signed with a secret that only your user account can read, and because its key was made from the same inputs. The secret stays in your own cache folder, never in `DIR`, so a shared or committed `DIR` can't vouch for anything on another computer. To share `DIR` between jobs that trust each other, give each the same `ENGLISHSCRIPT_PROOF_SECRET`, of at least 32 characters. Anyone who has the secret can make an entry that passes. An entry that is damaged, copied or unsigned counts as missing.

**What is stored.** One SQLite file with signed digests and positions. It holds no words or values of the program, and at most 20,000 entries. If `DIR` can't be written or others can change it, the program is proved as usual and `--explain-cache` says why nothing was kept.

## `--proof-profile`

`python -m englishscript FILE --prove --proof-profile` prints the usual answer, then where the work went. One unit of work is one sentence visited with one possible state. Each `If` that doesn't depend on the last one can double the number of states. This program, saved as `score.english`, has three:

```text
To score a first (number) with a second (number) against a third (number), giving (number):
  By the end, the answer is at least 0.
  Let found be 0.
  If the first is more than 1:
    Add 1 to found.
  If the second is more than 1:
    Add 1 to found.
  If the third is more than 1:
    Add 1 to found.
  The answer is found.
```

The report counts the work of each verb, lists the sentences that cost the most, and names the `If` that added most states:

```text
"score", score.english line 1: 23 units, at most 8 states at once.
The largest increase, from 4 to 8 states, comes from line 8: If the third is more than 1:
```

Counts belong to the sentence and to the part of the proof that visited it, so the units of all parts add up to the total. What is inside a block is counted separately from the block's first line. With `--json` the same report is data. Everything but its `timing` is the same on every run and computer.

`--proof-work-limit N` stops after `N` units. The report says where it stopped and which promises are left, each of those counts as "can't tell", and the exit status is 1. Profiling always proves from the start and keeps nothing.
