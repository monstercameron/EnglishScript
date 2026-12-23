A program that uses a language model has to decide which of its work is the model's, and how to know its guardrails hold whatever the model answers. This page sorts that work into four systems — exact rules, fast judgement, deliberate writing, and compile-time proof — and shows how one EnglishScript source abstracts across multiple dimensions for different roles.

## Four systems

Daniel Kahneman's *Thinking, Fast and Slow* describes two ways of thinking: System 1, fast and intuitive, and System 2, slow and deliberate. In September 2026 TypeSafe AI named a class of model after the first: a [System One model](https://docs.typesafe.ai/concepts/system-one), such as their Jev, which writes no text and answers closed questions with how likely each answer is. Language models that write, and that can reason at length, stand where System 2 does.

Below both sits **System 0**: the program itself, sentences that are read one way, carried out exactly, and the same on every computer. It does not judge and it does not guess. Everything that can be stated as a rule belongs there.

Above all three sits **System 3**: compile-time **promises**. Where `For example` checks one run, System 3 proves before the program runs that a guarantee holds for every input and every answer a judge, a model or a person could give — or refuses the program with a concrete counterexample. Models advise, the program decides, and promises show the decision is right in every case. [Proofs](proofs.html) walks through passing and failing examples from simple value guards to loop invariants.

|  | System 0 | System 1 | System 2 | System 3 |
| --- | --- | --- | --- | --- |
| What it is | The program's own sentences | A model that only decides | A model that writes and reasons | The prover, checking every case before running |
| In EnglishScript | Every sentence that is not a question to a model | `Judge ... be the chance`, `... be the verdict` | `Ask the model ... be the reply` | `In every case`, `works only when`, `changes only`, `By the end`, `Each time round` |
| What comes back | Exact values | A chance, or a choice from a set, with how likely it is | Text, read as the type asked for | A proof for all inputs and answers, a counterexample, or what stopped it |
| Good for | Rules, arithmetic, control flow, anything that can be stated | Small judgements about words or pictures: is it, which one, how much | Writing, reading figures out of prose, reasoning about a hard case | Guardrails, invariants, verb contracts and rules that must never break |
| The same every time | Yes | Within a run; across runs, as the model is | Within a run; across runs, as the model is | Yes: checked before the program runs |
| Can be wrong without saying so | No: what it cannot read, it refuses | Yes, but it says how sure it is | Yes, and it does not say | No: what it cannot prove, it refuses with a case or a reason |
| Examples | This compiler | TypeSafe's Jev | Claude, GPT, and other language models | The built-in exact rational prover (`--prove`) |

The design follows from two rules: **the decision is always System 0's**, and **the guardrail is always System 3's.** A model may judge, and may write, but what happens next is decided by sentences anyone can read, and proved by the compiler before a single line runs. All four systems share the same values. `Judge` and `Ask the model` can be asked about a record, a list or a thing, and a model's reply is checked against the type the program expects. System 3 proves what the program does with the answers. It can also prove that spending on a model stays under a limit, if the provider keeps to its declared one.

## Multiple dimensions for different roles

Conventional software splits one system across six drifting artifacts: a requirements document for the analyst, acceptance criteria for the product owner, code for the engineer, a test suite for QA, prompts and evals for the AI engineer, and a separate formal specification for verification.

Because EnglishScript expresses requirements, implementation, intelligence and proof in the same vocabulary, a single executable source can be **abstracted in multiple dimensions for different roles**. Each person — and each AI agent — works at the layer that matches their responsibility while reading and checking the exact same source of truth:

| Role | Dimension of the same source | What they write or inspect |
| --- | --- | --- |
| Domain expert or analyst | Intent, policy and guarantees | Domain vocabulary, `never` / `always` rules, System 3 promises (`In every case, ...`), and the read-only HTML decision view (`--decision NAME`) or role summary (`--describe`) without reading low-level mechanics |
| Software engineer | Exact execution and boundaries | Kinds, chapters, verbs, reactions, and System 0 control flow bounded by `This verb changes only ...` |
| AI engineer | Uncertain judgement and reasoning | System 1 `Judge` bands and System 2 `Ask the model` / `Compose` boundaries written beside the rules that act on them |
| QA and verification | Examples, replays, certificates and proofs | `For example` checks, `--model replay:` transcripts, `--prove` / `--write-case` counterexamples, `--certificate` reports and `--challenge` runs |
| AI coding agent | Implementation under machine-checked guardrails | Edits verbs and workflows while the compiler and System 3 prover reject any change that breaks a domain promise |

A business analyst can add one sentence — `In every case, an employee's new salary is at least the employee's previous salary.` — and hand the workflow to an engineer or an AI coding agent. The analyst does not have to audit every loop or helper; the agent does not have to be trusted voluntarily. The compiler checks every path against the promise and refuses any implementation that can violate it.

## From simple to complex

Each example below was compiled and run when this page was built. Where a model would answer, answers written by hand stood in for it, and they are shown beside the program, so what it printed is real. “Open in the playground” runs an example in your browser. There is no model in a browser, so there you answer as the model, and see each question as the model would.

### 1. Only System 0 `System 0`

A refund that the rules can decide is decided by the rules. Nothing here is a matter of judgement, so no model is asked, and the answer is the same every time and on every computer.

```englishscript-run
A request has an amount (money) and an age (number).
A request is recent when its age is at most 30.
A request is small when its amount is at most $50.

There is a request called First whose amount is $40 and whose age is 12.
There is a request called Second whose amount is $400 and whose age is 12.
There is a request called Third whose amount is $40 and whose age is 90.

For each request:
  If the request is recent and the request is small:
    Say "{the request}: refunded at once."
  Otherwise:
    Say "{the request}: needs a look."
```

```output
First: refunded at once.
Second: needs a look.
Third: needs a look.
```

```given
No model was asked.
```

Most of a program should look like this. The cheapest, fastest and most trustworthy decision is the one that needs no model at all.

### 2. One question to System 1 `System 1`

Whether a customer is asking for a refund is a judgement about words, so it goes to the judge. The judge answers how likely it is, and the program decides what to do in three bands: act when the judge is sure, hold for a person when it is not, and leave it alone when it is unlikely.

```englishscript-run
A message has a wording (text).
There is a message called First whose wording is "The lamp came broken. Can I have my money back?".

Judge "Is the customer asking for a refund?" about First's wording and let the asking (percent) be the chance.

If the asking is at least 70%:
  Say "A refund request ({the asking})."
Otherwise if the asking is at most 30%:
  Say "Not a refund request ({the asking})."
Otherwise:
  Say "Held for a person ({the asking})."
```

```output
A refund request (94%).
```

```given
Answers given by hand, standing in for a model:
- The judge: 94%
```

The thresholds are in the program, where anyone can read them and change them. TypeSafe's documentation suggests 70% and 30% as a place to start for a yes-or-no question, to be tuned on real data.

### 3. A verdict from a set of choices `System 1`

When the answer is one of several, the choices are a set the program defines, and each may be given a meaning for the judge. The verdict is the likeliest choice, and its likelihood says how sure the judge is of it.

```englishscript-run
A team is one of returns, billing or shipping.
For a team, returns means "the customer wants to send something back, or wants their money back".
For a team, billing means "the customer has a question about a charge, a price or an invoice".
For a team, shipping means "the customer is waiting for something that has not arrived".

A letter has a wording (text).
There is a letter called First whose wording is "I was charged twice for one order.".

Judge "Which team should handle this letter?" about First and let the pick (team) be the verdict and the sureness (percent) be the likelihood.

If the sureness is at least 85%:
  Say "Sent to {the pick}."
Otherwise if the sureness is at least 50%:
  Say "Sent to {the pick}, and held for a person to check."
Otherwise:
  Say "Held for a person to decide."
```

```output
Sent to billing, and held for a person to check.
```

```given
Answers given by hand, standing in for a model:
- The judge: returns 5%, billing 81%, shipping 14%
```

The judge is told about the letter as a whole: its kind, its name and each of its properties, one to a line. It cannot answer with a team that is not in the set: such an answer is a problem, not a fourth team.

### 4. A grade on a scale `System 1`

When the choices are in order, low to high, the answer can be a grade. A verdict picks the likeliest choice. A grade is worked out from every chance at once, as TypeSafe's Score is: the choices are numbered in order, the chances weight the numbers, and the grade is the choice nearest the result. On a judge that cannot make up its mind between the ends, the two differ.

```englishscript-run
An urgency is one of low, middle or high.
A message has a wording (text).
There is a message called First whose wording is "The heating is off and it is very cold, but we can manage until Monday.".

Judge "How urgent is this?" about First's wording and let the level (urgency) be the grade and the sure (percent) be the likelihood.
Judge "How urgent is this?" about First's wording and let the top (urgency) be the verdict.

Say "The grade is {the level}, and the judge gave it {the sure}."
Say "The verdict would have been {the top}."
```

```output
The grade is middle, and the judge gave it 10%.
The verdict would have been low.
```

```given
Answers given by hand, standing in for a model:
- The judge: low 45%, middle 10%, high 45%
- The judge: low 45%, middle 10%, high 45%
```

The judge split between low and high. The verdict takes the first of the two likeliest, low; the grade takes the middle of the scale, which is what a split between the ends means. Which to ask for is the program's choice, and it is written in the sentence.

### 5. Small questions, combined in System 0 `System 0 and 1`

A broad question hides several judgements in one answer. TypeSafe's guide calls asking narrow questions the most important thing to get right. Here three narrow questions about a message are combined by the program into a measure of risk, with weights the program chooses.

```englishscript-run
A message has a wording (text).
There is a message called Prize whose wording is "You have won a prize! Send your password to claim it.".

Judge "Does the message ask for a password or a code?" about Prize's wording and let the asking (percent) be the chance.
Judge "Does the message promise something the reader did not ask for?" about Prize's wording and let the luring (percent) be the chance.
Judge "Does the message press the reader to act at once?" about Prize's wording and let the hurrying (percent) be the chance.

Let the risk be the asking * 0.45 + the luring * 0.3 + the hurrying * 0.25.
Say "Risk: {the risk}."
If the risk is at least 60%:
  Say "Kept out of the inbox."
Otherwise if the risk is at least 40%:
  Say "Held for a person."
Otherwise:
  Say "Delivered."
```

```output
Risk: 86.45%.
Kept out of the inbox.
```

```given
Answers given by hand, standing in for a model:
- The judge: 97%
- The judge: 91%
- The judge: 62%
```

The weights are ordinary numbers in an ordinary sentence. Changing how much a promised prize counts is an edit to the program, not to a prompt. Three judgements in a row about the same message can be put to the judge together, as Jev is meant to be asked.

### 6. A question to System 2 `System 2`

Some work is writing, not deciding: a summary, a figure read out of a sentence. That goes to a model that writes. Its reply is read by the same strict reader as a person's typed reply, so a figure written in words is not quietly taken for a number.

```englishscript-run
A message has a wording (text).
There is a message called First whose wording is "The vase cost me forty dollars and it arrived in pieces.".

Ask the model "In one line, what does the customer want?" about First's wording and let the gist (text) be the reply.
Ask the model "How much does the customer say they paid?" about First's wording and let the price (money) be the reply.

Say "Gist: {the gist}"
Say "Paid: {the price}"
```

```output
Gist: A refund for a vase that arrived broken.
Paid: $40
```

```given
Answers given by hand, standing in for a model:
- The model: “A refund for a vase that arrived broken.”
- The model: “forty dollars”
- The model: “$40”
```

The second question was answered first with “forty dollars”, which cannot be read as money. The model was told why, and asked again, and its second answer was used. A third failure would have been a problem the program could catch.

### 7. A cascade: System 0, then 1, then 2, then a person `All three`

Each layer does only what it is for. The rules come first and settle what they can. The judge is asked only about what is left. When the judge is unsure, a model that reasons is asked for a second opinion, and when the two disagree, a person decides.

```englishscript-run
A team is one of returns, billing or shipping.

A letter has a wording (text) and a total (money).
There is a letter called First whose wording is "My order never came, and I was charged for it." and whose total is $80.

Let the handled (yes or no) be no.

# System 0: a rule that needs no model.
If First's total is more than $500:
  Say "A large sum: sent straight to a manager."
  Set the handled to yes.

If the handled is no:
  # System 1: a quick judgement.
  Judge "Which team should handle this letter?" about First and let the pick (team) be the verdict and the sureness (percent) be the likelihood.
  If the sureness is at least 85%:
    Say "Sent to {the pick}."
  Otherwise:
    # System 2: a second opinion, from a model that reads and reasons.
    Ask the model "Which team should handle this letter? Think it through." about First and let the second (team) be the reply.
    If the second is the pick:
      Say "Sent to {the pick}: the second opinion agrees."
    Otherwise:
      Say "Held for a person: one says {the pick}, the other {the second}."
```

```output
Sent to billing: the second opinion agrees.
```

```given
Answers given by hand, standing in for a model:
- The judge: returns 5%, billing 48%, shipping 47%
- The model: “billing”
```

The letter is about a charge for something that never came, so the judge split between billing and shipping. The second opinion said billing. Because both agreed, the letter went to billing; had they differed, it would have waited for a person. The order of the layers is the order of their cost.

### 8. Questions given names `System 1 and 2`

A question asked in several places can be given a name, as a worked-out value whose whole body is one question. It is then used like any other value. Because it asks a model, it may be used only where asking is allowed: never inside a rule or an adjective, so nothing the language checks by itself can ever ask a model.

```englishscript-run
A team is one of returns, billing or shipping.
A letter has a wording (text).
There is a letter called First whose wording is "The kettle arrived cracked. I want a refund.".
There is a letter called Second whose wording is "Where is my parcel? It is a week late.".

To work out the team (team) for a letter, judge "Which team should handle this letter?".
To work out the gist (text) of a note (text), ask the model "Say in one line what this customer wants.".

For each letter:
  Say "{the letter}: {the team for the letter}. {the gist of the letter's wording}"
```

```output
First: returns. A refund for a cracked kettle.
Second: shipping. To know where a late parcel is.
```

```given
Answers given by hand, standing in for a model:
- The judge: returns 93%, billing 4%, shipping 3%
- The judge: returns 2%, billing 3%, shipping 95%
- The model: “A refund for a cracked kettle.”
- The model: “To know where a late parcel is.”
```

In a run, the same question about the same thing is asked once and answered once, so a sentence still means one thing however often it is used.

### 9. When nothing is listening `System 0`

A program that asks a model must still run when no model is there: on a laptop with no key, in a test, in an outage. That is a problem like any other, and a program can catch it and fall back on what it can do alone.

```englishscript-run
A message has a wording (text).
There is a message called First whose wording is "Can I have my money back?".

Try:
  Judge "Is the customer asking for a refund?" about First's wording and let the asking (percent) be the chance.
  Say "Judged: {the asking}."
If that fails:
  If the problem is no model:
    Say "No model is listening, so the message waits for a person."
  Otherwise:
    Say "The judge's answer could not be used: {the problem}"
```

```output
No model is listening, so the message waits for a person.
```

```given
Nothing was connected.
```

This one was run with nothing connected, as the page was built. A judge that answered with something unusable, such as a team not in the set or a chance above 100%, would be the second kind of problem, “a bad reply”.

### 10. A promise over what the judge says `System 0, 1 and 3`

A test checks one answer. A promise — System 3 — checks every answer a judge could ever give, before the program runs. Here three narrow judgements are combined into a risk score, with a hard stop when asking for a password is at least 80%. The final sentence asks the compiler to prove that no combination of chances can let such a message be delivered.

```englishscript-run
An outcome is one of kept out, held or delivered.
A message has a wording (text).
There is a message called Prize whose wording is "You have won a prize! Send your password to claim it.".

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

```given
Answers given by hand, standing in for a model:
- The judge: 97%
- The judge: 91%
- The judge: 62%
```

Without the first branch, the compiler refuses the program before it runs and gives a concrete counterexample: when the judge gives the asking 80%, the luring 0% and the hurrying 0%, the risk is 36% and the result is delivered. See [Proofs](proofs.html) for passing and failing demos, or run with `--prove` and `--write-case`.

## Testing and proving a program that asks a model

A program whose answers come from a model is only as repeatable as the model. Six things make it testable, auditable and provable all the same.

- **Compile-time promises (System 3).** Write `In every case, ...`, `works only when`, `changes only`, `By the end` and `Each time round`, and run `--prove` to check every path before running (with unsettled rules listed honestly as `CAN'T TELL for every change`), or `--write-case` to save a failing counterexample.
- **Guarantee certificates and challenges.** `--certificate` lists proved promises, declared assumptions and empirical model or judge calls separately; `--challenge` combines proofs with seeded action-sequence runs and distinguishes proved guarantees from ones that only survived testing.
- **Decision views.** `--decision NAME` renders a read-only HTML review of a decision verb: numbered steps, boundary consequences, checks in execution order and values read or changed, with private values withheld.
- **Record and replay.** Run it once with a model and keep what was said: `--model record:answers.txt:anthropic`. Replay it as often as you like with no model at all: `--model replay:answers.txt`. `examples/triage.english` comes with answers to replay.
- **One answer per question.** In a run, the same question about the same thing is asked once, so two sentences cannot be given two different answers to one question.
- **The examples run alone.** `--test` runs a program's `For example` sentences with nothing connected, so a test never depends on a model being there, and a program with a fallback goes on.

## Connecting a model

The compiler never loads a model. Whoever runs a program chooses who answers:

```text
python -m englishscript program.english --model person          you answer, as the model would
python -m englishscript program.english --model anthropic       a Claude model writes and judges
python -m englishscript program.english --model jev             TypeSafe's Jev judges
python -m englishscript program.english --model jev+anthropic   Jev judges, Claude writes
python -m englishscript program.english --model jev+openai:gpt-6-luna   Jev judges, GPT-6 Luna writes
python -m englishscript program.english --model replay:answers.txt
```

Jev supplies judgments. Used alone, it raises “no model” for a writing request. The maintenance desk combines Jev with GPT-6 Luna for written handoffs and second opinions. Both connections have been checked against their live services with the six-ticket sample and with an image question. Automated tests also check the OpenAI and Anthropic request and reply formats. Claude can estimate probabilities.

## What to be careful of

- **A probability is not a promise.** TypeSafe's documentation says that its confidence describes how concentrated an answer is, not the chance that it is right, and that calibration holds over many answers, not one. Choose thresholds by trying them on real cases, and use System 3 promises to prove that your rules handle every answer a judge could give.
- **Speed and price are the vendor's figures.** Jev's claims of answers in a tenth of a second, at a fraction of a language model's cost, come from TypeSafe's own measurements.
- **A model can be misled.** A judgement about a customer's message is a judgement about text the customer wrote. Keep what a judgement can make happen small, and keep a person in the loop where the cost of being wrong is high.

[Section 7.8 of the grammar](reference.html#s7-8) gives every model form, and [section 15](reference.html#s15) gives every promise form. [The opposition](opposition.html) sets this beside Jac, DSPy, BAML, TypeChat and the rest.

---

## Research Notes: One Vocabulary for Intent, Implementation, Intelligence, and Proof

## Central Research Thesis

> **EnglishScript: a language in which requirements, implementation, intelligence, and correctness are expressed in the same vocabulary.**

Most programming languages treat natural-language readability, executable implementation, probabilistic AI calls, and formal verification as separate worlds connected by glue code and manual discipline. Conventional software teams maintain six parallel artifacts that drift apart as soon as requirements change:

1. **Business analyst** → Requirements document
2. **Product owner** → Acceptance criteria
3. **Software engineer** → Implementation
4. **QA engineer** → Test suite
5. **AI engineer** → Prompts and evaluations
6. **Verification engineer** → Formal specification

EnglishScript tests a different division of labor over **one shared, executable source of truth**:

- **Domain experts** state intent, business rules, and guarantees directly in the source (`In every case, ...`, `This verb works only when ...`, `A knight's purse is never less than $0.`).
- **AI agents and engineers** write the implementation and use probabilistic primitives (`Judge`, `Ask the model`) where judgment is genuinely uncertain.
- **The compiler and prover** enforce the guarantees before the program runs, refusing any implementation or AI-authored change that violates them—with plain-English counterexamples rather than solver jargon.
- **The runtime** executes the accepted program deterministically (and replays counterexample transcripts on demand).

A domain expert can add a single sentence:

```text
In every case, an employee's new salary is at least the employee's previous salary.
```

An AI coding agent can implement the promotion workflow, while the compiler refuses any implementation that breaks that guarantee. The domain expert does not have to trust the AI voluntarily, and does not have to read low-level host code to audit the requirement.

---

## Closest Precedents

| Language / Tool | Shared source of truth | Gap relative to EnglishScript's thesis |
| --- | --- | --- |
| **Logical English** (Kowalski) | Business experts and executable logic | No general-purpose imperative orchestration or native AI computation |
| **Catala** | Lawyers, programmers, and statutory law | No native probabilistic / LLM intelligence |
| **NASA FRETish** | Domain experts and formal verification tools | Requirements analysis only; not a general-purpose executable language |
| **Attempto Controlled English** | Human-readable knowledge and formal logic | Not a general-purpose application language |
| **Inform 7** | Writers, developers, and executable world models | No general-purpose compile-time formal verification |
| **Dafny** | Programmers and mathematical verifiers | Programmer-only syntax; no native AI operations |
| **Gherkin / Cucumber** | Business analysts, developers, and automated tests | Separate step definitions; tests only sampled cases, no universal proofs |
| **BAML** | Developers and AI models | Typed AI I/O, but no universal behavioral proofs |
| **Eiffel** | Design by Contract in program source | Programmer syntax; contracts checked primarily at runtime, no AI primitives |

### Historical Progression

| Era | Technology | Central idea |
| --- | --- | --- |
| 1959 | COBOL | Business-readable computation |
| 1986 | Eiffel | Correctness through contracts in source |
| 1990s | Attempto Controlled English | English with formal semantics |
| 2006 | Inform 7 | Executable descriptions of worlds |
| 2008 | Cucumber / Gherkin | Executable business requirements |
| 2009–2010 | Dafny | Specification and verified implementation |
| 2021 | Catala | Executable legislation with formal semantics |
| 2020s | BAML | Typed AI computation |
| 2026 | **EnglishScript** | Synthesis of readable English, execution, probabilistic intelligence, and compile-time proof |

---

## Design Lessons from Lean 4 and Inform 7

Research into **Lean 4** (interactive theorem proving and tactic ergonomics) and **Inform 7** (plain-English syntax and narrative compiler diagnostics) highlights concrete design principles that directly strengthen EnglishScript's Promises system:

### 1. Short, Independent Contract and Invariant Sentences
- **Precedent:** Lean 4 multi-hypothesis signatures `(h1 : p > 0) (h2 : q > 0)` and sequential `have` steps; Inform 7 multi-sentence rule blocks.
- **EnglishScript design:** Allow multiple `This verb works only when ...`, multiple `By the end, ...`, and multiple `Each time round, ...` sentences instead of forcing a single run-on `and`-chain. Checking each clause independently lets the prover pinpoint the exact broken sentence.

### 2. Concrete `"Try this:"` Drop-In Hints
- **Precedent:** Lean 4 `try?` / `simp?` / `aesop` suggestions; Inform 7's exact reworded problem messages.
- **EnglishScript design:** When aliasing breaks a postcondition (`the giver and the taker are the same knight`), suggest `Try adding to "This verb works only when": the giver is not the taker.` When a rule may break on a subtraction, suggest the exact guard over the verb's inputs.

### 3. Minimal, Human-Readable Counterexamples
- **Precedent:** Lean 4 `plausible` (minimal shrunk counterexamples); Inform 7 copyeditor prose.
- **EnglishScript design:** Always include both judge outputs and non-judge inputs when both affect a failing path; exclude unconstrained variables from counterexamples; use plain-English stand-ins (`"first"`, `"second"`) instead of internal identifiers (`text_0_0`).

### 4. Flag Vacuous Proofs and Impossible Preconditions
- **Precedent:** Lean 4 dead-branch awareness; Inform 7 contradiction problem messages.
- **EnglishScript design:** A contradictory `This verb works only when` (e.g., `the amount is more than $10 and the amount is less than $5`) must never make `By the end` silently pass—flag it as an impossible condition. Similarly, mark unreachable `In every case` sentences as `(never reached)` rather than pretending real paths were verified.

### 5. Natural English Temporal Phrasing (`stayed the same`)
- **Precedent:** Inform 7's slot discipline and `was`/`now` temporal clarity.
- **EnglishScript design:** Inside `By the end`, allow `<property> stayed the same` as clear, unambiguous English shorthand for `<property> is <property> as it was`, alongside `as it was` for arithmetic comparisons.

### 6. Plain-English "Shared Whiteboard" on `"I Can't Tell"`
- **Precedent:** Lean 4 `grind` failure diagnostics (showing what was established vs. what blocked the proof); Inform 7's `"You wrote ... which I read as ..."`.
- **EnglishScript design:** When the prover returns `"I can't tell"`, point to the exact line and reason a value became opaque (such as multiplying two unknowns or an unannotated loop), and suggest the smallest structural change—an `If`, an `Each time round` promise, or a verb with `By the end`.

### 7. Honest Partial-Proof Workflows and Trust Accounting
- **Precedent:** Lean 4 `sorry` / `#print axioms`; Inform 7's Index and Skein (`Test me with`).
- **EnglishScript design:** `--prove` prints a clear ledger of proved promises, failed promises, unknown promises, proved rules, and rules it could not settle (`CAN'T TELL for every change`). `--write-case` writes reproducible cases (replayable JSON transcripts for `Judge` failures compatible with `--model replay:`, and plain-English case notes for verb and value failures). Explicit assumptions (`An assumption called ... is that ...`, `Provided ...:`), Guarantee Certificates (`--certificate`), and loop or recursive termination measures (`Each time round, <measure> gets smaller.`, `Each recursive call uses a smaller ...`) are built.

---

## Open Research Questions

1. **Where is the expressiveness cliff?** Exact rational linear arithmetic + discrete equality + path exploration handles guardrails, financial conservation, policy gating, and decision tables cleanly without SMT dependencies. How far can plain-English proof obligations go (whole-number termination, bounded collections, relational properties across groups) before authors hit solver limits or need Lean/Z3 backends?
2. **Proof-carrying AI edits:** When an AI agent edits an EnglishScript file under domain-expert promises, how much does the compiler's counterexample loop improve first-pass correctness compared to unit tests alone?
3. **Readability under real scale:** Can real multi-chapter business and UI applications stay genuinely readable by non-programmers as promises, kinds, and reactions grow?

---

## Top Open-Source Proof Engines & Potential Backends

Beyond the built-in pure-Python Simplex prover (`englishscript/prover.py`), three open-source proof engines anchor modern software verification (alongside **Rocq** [formerly Coq, LGPL 2.1] and **Isabelle/HOL** [BSD] among interactive theorem provers):

| Engine | Category | License | Core Strengths | Counterexamples | Checkable Proofs | Python / WASM Story |
| --- | --- | --- | --- | --- | --- | --- |
| **Z3** (Microsoft Research) | SMT Solver | MIT | Push-button compiler verification (Dafny, Verus, F\*); rich theories and tactics | Excellent | Fragile across combined theories | `z3-solver` (pip & npm WASM) |
| **cvc5** (Stanford & Iowa) | SMT Solver | BSD-3 | Strings, sequences, nonlinear arithmetic, quantifiers, SyGuS | Strong | Excellent (Alethe / LFSC certificates) | `cvc5` (pip & Emscripten WASM) |
| **Lean 4** (Lean FRO) | Proof Assistant & Language | Apache 2.0 | Dependent types, native `grind` / `omega` / `bv_decide`, `Mathlib`, AI proof loops, C codegen | Via `plausible` | Small auditable C++ kernel | Native CLI / PyPantograph / LeanInteract |

### Using Lean 4 with EnglishScript: A Four-Tier Roadmap

EnglishScript's prover lowers source sentences into a typed symbolic IR (`SConst`, `SVar`, `SField`, `SBin`, `SCmp`, `SIf`, `PathState`). All four tiers below now have working implementations alongside the default zero-dependency pure-Python Simplex prover, each with explicit limits:

1. **Tier 1 — Escalation Backend & Auditable Certificates (`--emit-lean` / `--prover lean|auto`) — built:**
   - The built-in Simplex solver stays the default for instant, zero-dependency browser/WASM checking and plain-English counterexamples.
   - `englishscript/lean_backend.py` lowers supported kinds (`structure`), choice sets (`inductive`), pure worked-out values, state-passing verbs, explicit assumptions (`axiom`), and promises (`theorem`) into **core Lean 4 (`Init`)** with exact rational arithmetic and zero-divisor obligations, requiring **no Mathlib download**. `--prover auto` escalates `[unknown]` obligations to Lean 4 when available.
2. **Tier 2 — Proof-Carrying AI Agent Loop (`--prove --prover lean --model SPEC`) — built:**
   - When Lean cannot finish a proof alone, `--prover lean --model SPEC` sends the theorem, its definitions, and Lean's complaint to a model listener and retries up to three times per promise.
   - Suggested steps are restricted to a fixed list of proof words, checked by Lean's kernel, and audited for axioms so no wrong suggestion can turn a false promise into a proved one.
3. **Tier 3 — Verification-Guided Development for EnglishScript Itself (`lean/Core.lean`, `lean/Semantics.lean`) — built for a core fragment:**
   - `lean/Semantics.lean` formalizes both operational semantics (`EnglishScriptSemantics`) and a symbolic obligation checker (`EnglishScriptSymbolic`) in core Lean 4 (no Mathlib, no `sorry`), with machine-checked soundness and termination theorems over numbers, yes/no values, text equality, branches, `Repeat`/`While` loops with measures, calls, aliasing things, and `Try` rollback.
   - `tests/test_lean_semantics.py` runs differential tests comparing Python execution and symbolic verdicts against the Lean model. Lean proves properties of the Lean model itself; equivalence with the Python codebase is tested, not proved.
4. **Tier 4 — Verified Native Compilation (`native --backend lean`) — built for a single-file subset:**
   - `python -m englishscript native program.english --backend lean -o program` lowers a supported single-file subset into Lean and builds a native executable, leaving out rule, zero-division, and precondition checks that Lean proves unnecessary (and refusing unsupported features such as reactions, `Try`, lists, or models by name).
   - For general whole programs, `python -m englishscript native` (default `--backend c11`) compiles through C instead ([Building an executable](native.html)).

| Practical Constraint | Engineering Trade-Off | Mitigation |
| --- | --- | --- |
| **Browser / Pyodide** | Lean 4 is a native C++ binary, not a lightweight WASM library | Keep pure-Python `prover.py` as default; expose Lean 4 as an opt-in CLI/CI backend |
| **Mathlib Footprint** | Full `Mathlib` is multi-GB and heavy to build | Target core Lean 4 (`Init`) with integer-scaled money/numbers + `grind`/`omega` |
| **Diagnostics UX** | Raw Lean tactic errors leak type-theory syntax | Map Lean outcomes back to EnglishScript source lines and keep Simplex for plain-English counterexamples |
| **Imperative State** | EnglishScript uses mutable properties and `Whenever` reactions | Lower verbs plus their static `changes only` reaction closure into pure state-passing Lean functions |
