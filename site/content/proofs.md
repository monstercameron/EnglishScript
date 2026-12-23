Every example on this page is checked by the real EnglishScript compiler and prover when the site is built. Each section starts with a **failing** program and its exact compiler refusal or counterexample, then shows the **passing** version with its proof ledger and live output.

## How to read a proof refusal

Promises are **System 3** in [the four-system architecture](systems.html). Before a program runs, the prover checks every promise and gives one of three answers:

- **Holds** — proved for every input and every answer a judge, model or person could give.
- **Doesn't hold** — refused with a concrete plain-English counterexample (and, when a guard fixes it, a drop-in suggestion).
- **I can't tell** — refused with the exact line that stopped the proof (such as an unannotated loop or multiplying two unknowns) and a hint. A rule it can't settle is listed as `CAN'T TELL for every change`. Such a rule is still checked while the program runs.

Click **Run it** on any demo below to run the real compiler in your browser, or **Open in the playground** to edit a failing program and watch the proof turn green.

## 1. A promise on a worked-out value `Simple`

A worked-out value can promise what its answer satisfies for every input, not just one test case. When the promise is missing a guard, the compiler refuses the program before it runs and prints the exact inputs that break it.

### **Refused** · Failing: missing guard lets the balance go negative

We promised that the balance after a fee is at least $0, and required both inputs to be non-negative, but forgot that the fee might exceed the balance.

```englishscript-prove
To work out the remaining balance (money) of a balance (money) with a fee (money):
  This value works only when the balance is at least $0.
  This value works only when the fee is at least $0.
  By the end, the answer is at least $0.
  The answer is the balance - the fee.

Say the remaining balance of $100 with $15.
```

```refusal
Promises (line 4):

    By the end, the answer is at least $0.
    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

  This doesn't hold by the end in every case. When the balance is $0 and the fee is $1, the answer is -$1.
  The rule: a promise holds for every answer a judge, a model or a person could give, and for every value a verb is given. (See section 15.1.)
```

The prover finds the smallest counterexample ($0 balance, $1 fee gives -$1) before a single line executes.

### **Proved** · Passing: requiring the balance to cover the fee

Adding one short sentence to the contract gives the prover everything it needs — and forces every caller to satisfy it too.

```englishscript-prove
To work out the remaining balance (money) of a balance (money) with a fee (money):
  This value works only when the balance is at least $0.
  This value works only when the fee is at least $0.
  This value works only when the balance is at least the fee.
  By the end, the answer is at least $0.
  The answer is the balance - the fee.

Say the remaining balance of $100 with $15.
```

```output
$85
```

```ledger
What `--prove` verified before running:
line 5: holds: By the end, the answer is at least $0.
```

Now the promise holds for every valid pair of money values, and the call with $15 and $100 satisfies all three preconditions.

## 2. A guardrail over a Judge `System 1 + System 3`

A System 1 judge returns probabilities between 0% and 100%. Because those bounds are known, System 3 can check every combination of answers a judge could ever return — and replays any counterexample before showing it.

### **Refused** · Failing: weighted score can still deliver a phishing message

Three narrow judgements are combined with weights 0.45, 0.3 and 0.25. A domain expert adds a guardrail: whenever the judge is at least 80% sure the message asks for a password, it must never be delivered.

```englishscript-prove
An outcome is one of kept out, held or delivered.
A message has a wording (text).
There is a message called Prize whose wording is "Send your password to claim your prize.".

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

```refusal
Promises (line 17):

    In every case, the result is not delivered.
    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

  This doesn't hold in every case. When the judge gives the asking 80%, the luring 0% and the hurrying 0%, the risk is 36% and the result is delivered.
  The rule: a promise holds for every answer a judge, a model or a person could give, and for every value a verb is given. (See section 15.1.)
```

When the other two signals are 0%, an 80% password-asking score produces only 36% weighted risk, so the message slips through as delivered. The prover catches this automatically and verifies the case by replaying it.

### **Proved** · Passing: adding a hard stop before the weighted score

Adding one explicit branch for the 80% threshold closes the loophole across every possible triple of probabilities.

```englishscript-prove
An outcome is one of kept out, held or delivered.
A message has a wording (text).
There is a message called Prize whose wording is "Send your password to claim your prize.".

Judge "Does the message ask for a password or a code?" about Prize's wording and let the asking (percent) be the chance.
Judge "Does the message promise something the reader did not ask for?" about Prize's wording and let the luring (percent) be the chance.
Judge "Does the message press the reader to act at once?" about Prize's wording and let the hurrying (percent) be the chance.

Let the risk be the asking * 0.45 + the luring * 0.3 + the hurrying * 0.25.
Let the result (outcome) be delivered.
If the asking is at least 80%:
  Set the result to kept out.
Otherwise if the risk is at least 60%:
  Set the result to kept out.
Otherwise if the risk is at least 40%:
  Set the result to held.

If the asking is at least 80%:
  In every case, the result is not delivered.

Say "Outcome: {the result}."
```

```output
Outcome: kept out.
```

```ledger
What `--prove` verified before running:
line 19: holds: In every case, the result is not delivered.
```

```given
Sample run answers (the proof itself covers every answer):
- The judge: 97%
- The judge: 91%
- The judge: 62%
```

Whatever combination of chances the judge ever returns — even 80%, 0%, 0% — the message can never be delivered.

## 3. Verb contracts and the aliasing trap `Intermediate`

When a verb takes two roles of the same kind, a caller might pass the same thing twice. The prover explores both cases automatically unless the contract rules aliasing out.

### **Refused** · Failing: transferring to yourself breaks the postcondition

This transfer verb subtracts from the giver and adds to the taker, promising that the giver ends up poorer by the amount. It looks right — until the giver and the taker are the same knight.

```englishscript-prove
A knight has a purse (money) and a courage (number).
A knight's purse is never less than $0.

To transfer an amount (money) from a giver (knight) to a taker (knight):
  This verb works only when the amount is more than $0.
  This verb works only when the giver's purse is at least the amount.
  By the end, the giver's purse is the giver's purse as it was minus the amount.
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.
```

```refusal
Promises (line 7):

    By the end, the giver's purse is the giver's purse as it was minus the amount.
    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

  This doesn't hold by the end in every case. When the giver and the taker are the same knight, the amount is $0.05, and the giver's purse starts at $1, the giver's purse ends up $1.
  Try adding to "This verb works only when": the giver is not the taker.
  The rule: a promise holds for every answer a judge, a model or a person could give, and for every value a verb is given. (See section 15.1.)
```

When the giver and the taker are the same knight, subtracting and adding leave the purse unchanged. Notice the drop-in hint telling you the exact condition to add.

### **Proved** · Passing: ruling out self-transfer and proving what stays unchanged

Adding the suggested guard makes the postconditions hold — including that the giver's courage stayed the same.

```englishscript-prove
A knight has a purse (money) and a courage (number).
A knight's purse is never less than $0.

There is a knight called Gawain whose purse is $300 and whose courage is 8.
There is a knight called Robin whose purse is $20 and whose courage is 2.

To transfer an amount (money) from a giver (knight) to a taker (knight):
  This verb works only when the amount is more than $0.
  This verb works only when the giver is not the taker.
  This verb works only when the giver's purse is at least the amount.
  This verb changes only the giver's purse and the taker's purse.
  By the end, the giver's purse is the giver's purse as it was minus the amount.
  By the end, the taker's purse is the taker's purse as it was + the amount.
  By the end, the giver's courage stayed the same.
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.

Transfer $50 from Gawain to Robin.
Say "Gawain: {Gawain's purse}, Robin: {Robin's purse}."
```

```output
Gawain: $250, Robin: $70.
```

```ledger
What `--prove` verified before running:
line 12: holds: By the end, the giver's purse is the giver's purse as it was minus the amount.
line 13: holds: By the end, the taker's purse is the taker's purse as it was + the amount.
line 14: holds: By the end, the giver's courage stayed the same.
Proved rule: "A knight's purse is never less than $0."
```

Each short contract sentence is proved independently, and every stored change is checked against the frame list.

## 4. Hidden side effects and reactions `Intermediate`

A frame promise (`This verb changes only ...` or `This verb changes nothing.`) covers everything the verb triggers once the whole program is read — including verbs it calls and `Whenever` reactions written later in the file.

### **Refused** · Failing: a reaction written later breaks the verb's frame promise

The verb promises to change only the knight's purse, but a reaction further down raises courage whenever a knight becomes rich.

```englishscript-prove
A knight has a purse (money) and a courage (number).
A knight is rich when its purse is at least $100.

To reward a knight:
  This verb changes only the knight's purse.
  Add $50 to the knight's purse.

Whenever a knight becomes rich:
  Add 1 to the knight's courage.
```

```refusal
Promises (line 8):

    Whenever a knight becomes rich:
    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

  This reaction sets off a change to each knight's courage (line 9), which breaks "This verb changes only" in "reward" (line 5).
  Add "each knight's courage" to "This verb changes only" in "reward" (line 5).
  The rule: a verb with "This verb changes only" may change only the targets it lists, including through verbs it uses and reactions it sets off. (See section 15.2.)
```

The compiler checks the whole program after all reactions are read, refusing the silent side effect and naming the exact target to add.

### **Proved** · Passing: declaring every target the verb and its reactions can change

Listing both properties makes the contract honest for every reader and caller.

```englishscript-prove
A knight has a purse (money) and a courage (number).
A knight is rich when its purse is at least $100.

There is a knight called Robin whose purse is $60 and whose courage is 2.

To reward a knight:
  This verb changes only the knight's purse and each knight's courage.
  Add $50 to the knight's purse.

Whenever a knight becomes rich:
  Add 1 to the knight's courage.

Reward Robin.
Say "Robin: {Robin's purse}, courage {Robin's courage}."
```

```output
Robin: $110, courage 3.
```

Now the contract matches what actually happens when the reaction fires.

## 5. Callers must prove preconditions — even inside Try `Intermediate`

A `works only when` condition is never a runtime error to swallow with `Try`. Every call site must show that the condition holds before the program is accepted.

### **Refused** · Failing: calling a verb inside Try without proving its precondition

Robin only has $20, and wrapping the call in `Try:` does not bypass a compile-time contract.

```englishscript-prove
A knight has a purse (money).
There is a knight called Robin whose purse is $20.

To spend an amount (money) for a knight:
  This verb works only when the amount is more than $0.
  This verb works only when the knight's purse is at least the amount.
  Subtract the amount from the knight's purse.

Try:
  Spend $50 for Robin.
If that fails:
  Say "Not enough."
```

```refusal
Promises (line 10):

    Spend $50 for Robin.
    ^^^^^^^^^^^^^^^^^^^^

  Spend works only when the knight's purse is at least the amount, and here that may not hold. Here Robin's purse is $20 and the amount is $50.
  Check it first with an "If" sentence.
  The rule: every use of a verb or worked-out value that has "works only when" must show that its condition holds. (See section 15.2.)
```

The compiler refuses the call at compile time. A verb that should fail at runtime uses `Fail because` inside its body instead.

### **Proved** · Passing: checking the condition with If before calling

Once the caller checks that the purse is large enough, the prover knows the precondition holds inside the branch.

```englishscript-prove
A knight has a purse (money).
There is a knight called Robin whose purse is $20.

To spend an amount (money) for a knight:
  This verb works only when the amount is more than $0.
  This verb works only when the knight's purse is at least the amount.
  Subtract the amount from the knight's purse.

Let the cost be $50.
If Robin's purse is at least the cost:
  Spend the cost for Robin.
  Say "Paid."
Otherwise:
  Say "Robin only has {Robin's purse}, so the $50 charge was skipped."
```

```output
Robin only has $20, so the $50 charge was skipped.
```

Inside the `If` branch, `Robin's purse is at least the cost` is known, so the call is accepted.

## 6. Impossible preconditions and proved domain rules `Intermediate–Advanced`

A contradictory precondition could make any postcondition hold vacuously, so the compiler refuses impossible `works only when` clauses outright. Meanwhile, every `never` and `always` rule is checked across every assignment in the program and reported as proved when no path can break it.

### **Refused** · Failing: contradictory preconditions are refused, never silently proved

No amount can be both more than $10 and less than $5, so this contract can never be satisfied.

```englishscript-prove
To apply an amount (money):
  This verb works only when the amount is more than $10.
  This verb works only when the amount is less than $5.
  Say "{the amount}".
```

```refusal
Promises (line 2):

    This verb works only when the amount is more than $10.
    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

  The "works only when" condition of "apply" can never hold, so nothing inside can ever run.
  Check for two conditions that contradict each other.
  The rule: a promise holds for every answer a judge, a model or a person could give, and for every value a verb is given. (See section 15.1.)
```

Refusing vacuous preconditions prevents broken specs from pretending to prove impossible postconditions.

### **Proved** · Passing: a never rule proved across every change in the program

Because every mutation to a knight's purse preserves the non-negative rule, `--prove` certifies the rule itself as proved.

```englishscript-prove
A knight has a purse (money).
A knight's purse is never less than $0.

There is a knight called Gawain whose purse is $100.

To pay an amount (money) from a knight:
  This verb works only when the amount is more than $0.
  This verb works only when the knight's purse is at least the amount.
  By the end, the knight's purse is at least $0.
  Subtract the amount from the knight's purse.

Pay $40 from Gawain.
Say "Gawain has {Gawain's purse} left."
```

```output
Gawain has $60 left.
```

```ledger
What `--prove` verified before running:
line 9: holds: By the end, the knight's purse is at least $0.
Proved rule: "A knight's purse is never less than $0."
```

The runtime check still stays on as a safety net, while the prover certifies that no change in the program can ever trigger it.

## 7. Loops and invariants — Euclid's greatest common measure `Complex`

A loop can run arbitrarily many times, so the prover never unrolls it blindly. Without an `Each time round` invariant, it refuses with an honest “I can't tell”; with a wrong invariant, it finds the exact round that breaks it; with the right invariant, it proves the loop for every input.

### **Refused** · Failing (I can't tell): a While loop without Each time round

Euclid's method promises a positive answer at most the first input, but gives the prover no loop invariant.

```englishscript-prove
To work out the common measure (number) of a left (number) with a right (number):
  This value works only when the left is more than 0.
  This value works only when the right is more than 0.
  By the end, the answer is more than 0.
  By the end, the answer is at most the left.
  Let p be the left.
  Let q be the right.
  While p is not q:
    If p is more than q:
      Subtract q from p.
    Otherwise:
      Subtract p from q.
  The answer is p.
```

```refusal
Promises (line 4):

    By the end, the answer is more than 0.
    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

  I can't tell whether this holds in every case: it is changed by the loop on line 8, which has no "Each time round" promise.
  Check one case while running with "For example, ..." instead, or add a condition to help.
  The rule: a promise must be provable from what the program says. (See section 15.1.)
```

Instead of guessing, the prover names the exact loop that stopped the proof and points out that it has no `Each time round` promise.

### **Refused** · Failing (broken invariant): an Each time round claim that fails on the last step

Here `n` starts at 1, enters the loop, and drops to 0 — violating `Each time round, n is more than 0.`

```englishscript-prove
Let n be 1.
While n is more than 0:
  Each time round, n is more than 0.
  Subtract 1 from n.
```

```refusal
Promises (line 3):

    Each time round, n is more than 0.
    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

  This doesn't hold at the end of a round. When n starts at 1, n becomes 0.
  The rule: a promise holds for every answer a judge, a model or a person could give, and for every value a verb is given. (See section 15.1.)
```

An invariant must hold both before the loop starts and at the end of every round (including `Skip this round` and `Stop repeating`).

### **Proved** · Passing: proving Euclid's loop for every pair of positive numbers

Two short `Each time round` sentences establish that both variables stay positive and never exceed the starting inputs — proving both postconditions for all positive numbers.

```englishscript-prove
To work out the common measure (number) of a left (number) with a right (number):
  This value works only when the left is more than 0.
  This value works only when the right is more than 0.
  By the end, the answer is more than 0.
  By the end, the answer is at most the left.
  Let p be the left.
  Let q be the right.
  While p is not q:
    Each time round, p is more than 0 and q is more than 0.
    Each time round, p is at most the left and q is at most the right.
    If p is more than q:
      Subtract q from p.
    Otherwise:
      Subtract p from q.
  The answer is p.

Say "Common measure of 48 and 18: {the common measure of 48 with 18}."
```

```output
Common measure of 48 and 18: 6.
```

```ledger
What `--prove` verified before running:
line 9: holds: Each time round, p is more than 0 and q is more than 0.
line 10: holds: Each time round, p is at most the left and q is at most the right.
line 4: holds: By the end, the answer is more than 0.
line 5: holds: By the end, the answer is at most the left.
```

Both invariants hold on entry, are preserved by both branches of the loop, and together with `p is q` on exit prove both `By the end` promises.

## 8. All four systems together: a promotion guardrail across roles `Complex · Multi-Role`

Here a domain analyst writes one salary-protection promise, an AI engineer wires a System 1 review judge, and an engineer (or AI coding agent) implements the promotion verb. If the implementation can ever cut someone's salary, the compiler rejects it before deployment.

### **Refused** · Failing: a bad adjustment formula can cut an employee's salary

Suppose an edit replaces a capped raise with a fixed adjustment that subtracts a fee whenever the review score is low. The analyst's promise catches it immediately.

```englishscript-prove
An employee has a salary (money) and a level (number).
An employee's salary is never less than $0.

To award a raise (money) to an employee:
  This verb works only when the raise is at least -$500.
  This verb changes only the employee's salary.
  By the end, the employee's salary is at least the employee's salary as it was.
  By the end, the employee's level stayed the same.
  Add the raise to the employee's salary.
```

```refusal
Promises (line 7):

    By the end, the employee's salary is at least the employee's salary as it was.
    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

  This doesn't hold by the end in every case. When the raise is -$1 and the employee's salary starts at $0, the employee's salary ends up -$1.
  The rule: a promise holds for every answer a judge, a model or a person could give, and for every value a verb is given. (See section 15.1.)
```

The analyst does not need to inspect every formula: the prover finds a negative raise that breaks the no-pay-cut guarantee.

### **Proved** · Passing: System 0 rules + System 1 judgement + System 3 guarantee in one source

Requiring non-negative raises and computing bonuses in System 0 makes every promise and the salary rule hold for every employee and every judge score.

```englishscript-prove
An employee has a salary (money) and a level (number).
An employee's salary is never less than $0.

There is an employee called Maya whose salary is $90,000 and whose level is 3.

To award a raise (money) to an employee:
  This verb works only when the raise is at least $0.
  This verb changes only the employee's salary.
  By the end, the employee's salary is at least the employee's salary as it was.
  By the end, the employee's level stayed the same.
  Add the raise to the employee's salary.

Judge "Did Maya exceed expectations this year?" about Maya and let the rating (percent) be the chance.
Let the bonus be $0.
If the rating is at least 80%:
  Set the bonus to $5,000.
Otherwise if the rating is at least 50%:
  Set the bonus to $2,000.

In every case, the bonus is at least $0.
Award the bonus to Maya.
Say "Maya: {Maya's salary}, level {Maya's level}."
```

```output
Maya: $95,000, level 3.
```

```ledger
What `--prove` verified before running:
line 20: holds: In every case, the bonus is at least $0.
line 9: holds: By the end, the employee's salary is at least the employee's salary as it was.
line 10: holds: By the end, the employee's level stayed the same.
Proved rule: "An employee's salary is never less than $0."
```

```given
Sample run answers (the proof itself covers every answer):
- The judge: 88%
```

Every role sees its own dimension of the same file: policy guarantees, exact accounting, probabilistic review bands, and compile-time verification.

## 9. Value records & returning verbs across all four systems `0.1.0 · System 0–3`

In EnglishScript 0.1.0, System 3 proofs work directly over immutable **value records**, **`a copy of ... whose ...`** updates, structural equality, and **returning verbs** (`, giving (<type>):`) calling both System 1 (`Judge`) and System 2 (`Ask the model`).

### **Refused** · Failing: returning a model's unclamped payout breaks the cap

A returning verb asks a model for a payout about an immutable `claim` record and returns the reply directly, violating its `By the end, the answer is at most $500.` promise.

```englishscript-prove
EnglishScript 0.1.

A claim is a record with a customer (text) and a requested (money).

To decide the payout for a request (claim), giving (money):
  By the end, the answer is at least $0 and the answer is at most $500.
  Ask the model "Suggest a payout." about the request and let the suggested (money) be the reply.
  The answer is the suggested.
```

```refusal
Promises (line 6):

    By the end, the answer is at least $0 and the answer is at most $500.
    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

  This doesn't hold by the end in every case. When the model replies -$1 for the suggested, the answer is -$1.
  The rule: a promise holds for every answer a judge, a model or a person could give, and for every value a verb is given. (See section 15.1.)
```

### **Proved** · Passing: clamping the reply and preserving immutable copies

Clamping the model's reply inside System 0 and handling failures proves the returning verb's contract for every possible `Judge` probability, `Ask the model` reply, and immutable record copy.

```englishscript-prove
EnglishScript 0.1.

A claim is a record with a customer (text) and a requested (money).

To decide the payout for a request (claim), giving (money):
  This verb changes nothing.
  By the end, the answer is at least $0 and the answer is at most $500.
  Try:
    Judge "Is this claim legitimate?" about the request and let the sureness (percent) be the chance.
    Ask the model "Suggest a payout." about the request and let the suggested (money) be the reply.
    If the sureness is at least 80%:
      If the suggested is less than $0:
        The answer is $0.
      If the suggested is more than $500:
        The answer is $500.
      The answer is the suggested.
    The answer is $0.
  If that fails:
    The answer is $0.

Let intake be a claim whose customer is "Ada" and whose requested is $320.
Let revised be a copy of intake whose requested is $450.
In every case, intake's requested is $320.
In every case, revised's requested is $450.
Decide the payout for revised and let payout be the result.
In every case, payout is at least $0 and payout is at most $500.
```

```output
```

```ledger
What `--prove` verified before running:
line 23: holds: In every case, intake's requested is $320.
line 24: holds: In every case, revised's requested is $450.
line 26: holds: In every case, payout is at least $0 and payout is at most $500.
line 7: holds: By the end, the answer is at least $0 and the answer is at most $500.
```

## Running the prover yourself

```text
python -m englishscript program.english --prove
python -m englishscript program.english --prove --prover auto
python -m englishscript program.english --prove --prover lean --model anthropic
python -m englishscript program.english --prove --write-case case.txt
python -m englishscript program.english --model replay:case.txt
python -m englishscript program.english --certificate
python -m englishscript program.english --challenge
```

`--prove` checks every promise and rule without running the program and prints a complete ledger. `--write-case` saves the first failing case: a replayable JSON transcript for `Judge` failures or plain-English case notes for verb and value failures.

When the prover can't settle a rule for every change, `--prove` says so:

```text
$ cat unique.english
A member has an email (text).
No two members may have the same email.
There is a member called Ada whose email is "ada@example.com".
To rename a member to a mail (text):
  Set the member's email to the mail.

$ python -m englishscript unique.english --prove
CAN'T TELL for every change: "No two members may have the same email"

0 held, 0 did not hold, 1 couldn't tell.
```

The prover follows more than these examples show: the order of a list and the positions in it, intervals, the number of words in a text, spending limits, and assumptions that the program names. [The proof guide](proofs-spec.html) says how far each goes.

When the built-in prover can't tell, `--prover auto` hands the promise to Lean, a separate proof checker that has to be installed. `--prover lean --model SPEC` lets a model suggest the steps, and Lean checks every one. `--emit-lean FILE` writes the Lean file. `--certificate` prints what is proved, what rests on an assumption and what is only a model's opinion. `--challenge` looks for a series of actions that breaks a promise.

Read [section 15 of the grammar](reference.html#s15) for every promise form, [the proof guide](proofs-spec.html) for the limits, or [Four systems](systems.html) to see how System 3 fits with exact rules, judges, models and multiple team roles.
