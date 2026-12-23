# Larkspur support desk

Larkspur support is a customer support desk written in EnglishScript. It runs as a web page. Complaints arrive, are sorted and assigned, are worked on with replies and refunds, and end with a recorded outcome.

All people, orders, complaints, and recorded judge and model answers in this folder are made up and written by hand. See `cases.english`, `write_answers.py`, and `answers.jsonl`.

## How to run and build it

Build a single HTML file with the hand-written recorded answers:

```bash
python -m englishscript apps/support/desk.english --build-app desk.html --model replay:apps/support/answers.jsonl
```

Open `desk.html` in a browser. Pass `--pyodide PATH_OR_URL` to load Pyodide from a local folder instead of the default CDN.

Run the desk on your own computer with a live model so API keys stay on the server and never enter the HTML page:

```bash
python -m englishscript apps/support/desk.english --serve 8000 --model <listener>
```

Then open `http://127.0.0.1:8000/`.

Listeners supported by `--model` (from `englishscript/models.py`):

- `person` — you type model and judge answers in the terminal.
- `anthropic` or `anthropic:<model id>` — Claude answers `Ask the model` and `Judge` (needs the `anthropic` package and Anthropic credentials).
- `jev` or `jev:<model id>` — Jev answers `Judge` (`TYPESAFE_API_KEY`).
- `openai` or `openai:<model id>` — OpenAI Responses API answers `Ask the model` (`OPENAI_API_KEY`).
- `A+B` — combines two listeners, such as `jev+anthropic`, `jev+openai` or `jev+replay:<file>`.
- `replay:<file>` — replays recorded answers from a JSONL file.
- `record:<file>:<listener>` — asks `<listener>` and saves answers to `<file>`.

To let Jev judge for real and keep the recorded writing, use `--model jev+replay:apps/support/answers.jsonl`. New letters then get a real judgement, but no written reply.

If you omit `--model` with `--serve 8000`, no judge or model listens. Each complaint is sorted by single words and waits in `Needs a person`.

Check the proofs without running the desk:

```bash
python -m englishscript apps/support/desk.english --prove
```

## What the desk does at each stage

Every ticket moves through a fixed lifecycle: `arrived`, `checking`, `ready`, `working`, `waiting`, `solved`. Each case shows a track of five stages (`Came in`, `Sorted`, `Given to ...`, `Answered`, `Closed`) with their times.

The first page (`/`) has three parts: the letters, the open case, and `Who decided what`. The last part lists every step in one of four colors: green for a rule, amber for the judge, blue for the model and magenta for a person. Press a step to read the English sentence that did it. `/board` shows all cases in lanes.

1. **Arrival (`arrived`)**: A complaint enters from an envelope (`Next letter` or `Letters keep arriving`) or from `Write one`. The desk stamps the opening time and logs the arrival.
2. **Sorting (`checking` or `ready`)**:
   - The judge picks a team (`returns`, `billing`, `delivery`, `technical`), an urgency (`low`, `normal`, `high`, `critical`), and a mood (`calm`, `annoyed`, `angry`).
   - If the judge is at least 85% sure of the team, the ticket moves to `ready`.
   - If the judge is 50% to 84% sure, the model gives a second opinion. If both agree, the ticket moves to `ready`. If they disagree, it waits in `checking` (`Needs a person`).
   - Below 50% sure, or when no judge answers (keyword fallback), the ticket waits in `checking`.
   - During triage, the desk also checks for a duplicate open case, translates non-English letters while keeping numbers, extracts the order code and claim with source quotes, runs a three-seat advisory panel for claims over $40, runs enabled plain-word automations, notes any courier delivery disagreement, picks a suggested next step by testing each option on a copy of the desk, drafts a reply, and asks the judge to check the draft (rewriting once if below 80%).
   - If `Autopilot` is on, a clear refund up to $40 with at least 85% team certainty and an 80% draft check is paid, answered, and closed as `refunded` without a person.
   - In `checking`, a person confirms (`The sorting is right`) or changes the team (`Team` menu), which moves the ticket to `ready`.
3. **Assignment (`ready` to `working`)**:
   - The desk picks the best person: an agent whose skill matches the team with the fewest working cases under their limit, or a lead as a last resort. Full agents are refused.
   - People can `Take it`, assign with `Give it to`, press `Share out the work` on `Board`, or turn on `Give every sorted case to the best person` on `Automations` (`Dispatch`) for automatic assignment.
   - `Pass it to a lead` escalates a working ticket to a lead with room.
4. **Working and waiting (`working`, `waiting`)**:
   - A person can press `Do this` to follow the suggested step in one atomic change (pay or voucher or escalate, send reply, and close or park), or act step by step.
   - Replies can be shortened (`Shorter`), warmed (`Warmer`), or filled from `Ready-made replies`.
   - A reply guard stops any reply that mentions money (`paid`, `devuelto`, `voucher`, `$`) while nothing has been paid or credited, or that uses `guarantee` or `promise`.
   - `Wait for the customer` moves a working ticket to `waiting` and records the pause time.
   - `Check for an answer` (and the desk's clock tick after 15 minutes) reads any waiting customer reply. If the judge is at least 80% sure that all is well, the ticket closes as `confirmed`.
   - If a waiting customer is silent for two days (2,880 minutes), the sweep closes the ticket as `lapsed`.
5. **Closing, merging, and reopening (`solved`)**:
   - `Close it` checks that the ticket is sorted, assigned, being worked on, and answered. It records the ending: `refunded` (money paid), `credited` ($10 voucher given), or `explained` (reply only).
   - `Merge` folds a duplicate ticket into its twin, adds notes to both histories, and closes the duplicate as `repeated`.
   - `Open it again` reopens a solved ticket for the current worker, clears its ending and closing time, and clears any `automatic` mark.

## Which system does what

Every history entry is tagged with one of four systems:

- **rule**: Enforces money limits, voucher limits, deadlines, reply guard, closing checklist, agent capacity, lead-only countersigning, two-day lapse sweeps, and autopilot payments. Gives the same answer every time.
- **judge**: Scores team, urgency, mood, duplicate matches, non-English detection, plain-word automations, the three-seat advisory panel, expected satisfaction for each candidate next step, draft quality, and whether a customer follow-up says all is well.
- **model**: Gives second opinions on uncertain teams, extracts order codes and claims with quotes, translates foreign letters, summarizes each complaint, drafts and rewrites replies, writes shorter or warmer versions, and writes the summary of the day.
- **person**: Checks uncertain tickets, changes team or urgency, assigns or shares work, edits and sends replies, signs refunds above an agent's limit, merges duplicates, adds internal notes, and reopens closed cases.

## Features and the EnglishScript sentences behind them

| Feature | EnglishScript sentence | File |
| --- | --- | --- |
| Ticket lifecycle | `A stage is one of arrived, checking, ready, working, waiting or solved.` and `A stage may move from ... to ...` | `apps/support/tickets.english` |
| Proved money and voucher bounds | `A desk's fund is provably never less than $0.`, `A purchase's refunded is provably never more than its total.`, `A purchase's refunded may provably never decrease.`, `A ticket's voucher is provably never more than $10.` | `apps/support/tickets.english` |
| Temporal guarantees | `Once a ticket is solved, it may never become arrived.`, `Once a ticket is ready, it may never become checking.` | `apps/support/tickets.english` |
| Restricted writes and authority | `Only pay back may change a purchase's refunded after creation.`, `Only a lead may countersign.` | `apps/support/tickets.english` |
| Single-use refund permits | `A signature is a single-use record with: ...` and `consuming signature` | `apps/support/tickets.english` |
| Private customer card numbers | `A client has a title (text), a plan (plan) and a private card (text).` | `apps/support/tickets.english` |
| Refund and voucher policies | `Policy for the refund leave (yes or no) of a purchase ...` and `Policy for the voucher leave (yes or no) of a ticket ...` | `apps/support/tickets.english` |
| Atomic balance updates and steps | `Together as one change:` | `apps/support/tickets.english`, `apps/support/desk.english` |
| Deadline and keyword tables | `The promised waits give a wait (count) for an urgency (urgency) on a plan (plan):` | `apps/support/tickets.english`, `apps/support/triage.english` |
| Judge sorting, mood, and automations | `Judge "Which team should handle this complaint?" about the ticket's wording and let the pick (team) be the verdict and the certainty (percent) be the likelihood.` | `apps/support/triage.english` |
| Duplicate detection | `If according to a judge, the ticket's wording means the same as the earlier's wording with at least 80% confidence:` | `apps/support/triage.english` |
| Grounded order extraction | `It is understood from a message (text), grounded in its passages, where: ...` and `Understand the ticket's wording as a complaint ...` | `apps/support/triage.english` |
| Translation and summary | `Translate the ticket's wording into "English" preserving all numbers ...` and `Summarize the ticket's wording in at most 14 words ...` | `apps/support/triage.english` |
| Three-seat advisory panel | `Assess the question with the review panel requiring at least 2 of 3 in agreement ...` | `apps/support/triage.english` |
| Constrained drafts and rewrites | `Ask the model "..." about ... and let the letter (text) be the reply where the length of the letter is at most 400 and the letter does not contain "$".` | `apps/support/triage.english` |
| Customer vs courier disagreement | `According to the customer, the parcel is not delivered.` and `If the customer and Swift Post disagree about whether the parcel is delivered:` | `apps/support/triage.english`, `apps/support/cases.english` |
| Safe next-step suggestion | `Look 1 step ahead, giving the first step (text, if any) and the outlook (percent, if any):` | `apps/support/foresight.english` |
| Look-ahead slider on a copy | `Imagine idle (number): ...` and `Adapt idle to reality ...` | `apps/support/desk.english` |
| 30-day refund fund planner | `Look 30 days ahead for cash, giving ...:` | `apps/support/desk.english` |
| Staff optimizer | `Find an agent count ... and a lead count ... where: ... Minimize ...` | `apps/support/desk.english` |
| Undoable desk actions | `Do as a step called "move {the moves}": ...` and `Undo the step called "move {the moves - 1}".` | `apps/support/desk.english` |
| Live views, lanes, and routing | `Keep a ticket card, dressed as Ticket, for each wanted ticket whose stage is its stage in order of due:` and `At "/case/{case code (text)}":` | `apps/support/desk.english` |
| The sentence behind each step | `Let the body be the bundled wording of the chapter or else "".` and `To work out the origin line (citation, if any) of a remark (text):` | `apps/support/sources.english` |
| Visual palette and layout rules | `A look called ...` and contrast/label checks | `apps/support/looks.english` |
| Workflow pipeline | Sorting, assignment, dispatch, escalation, reply send, park, closing checklist, merge, reopen, lapse sweep | `apps/support/pipeline.english` |

## What is proved and what is not proved

Running `--prove` checks 2 temporal rules and proves 8 rules (0 did not hold, 0 couldn't tell):

- `A desk's fund is provably never less than $0.`
- `A purchase's refunded is provably never more than its total.`
- `A purchase's refunded may provably never decrease.`
- `A ticket's voucher is provably never more than $10.`
- `A desk's clock may never decrease.`
- `Once a ticket is solved, it may never become arrived.`
- `Once a ticket is ready, it may never become checking.`
- Three heading-level bounds from the page library (divisible by 1, at least 1, at most 6).

Enforced by the compiler before running:

- Only `pay back` may change a purchase's `refunded` after creation.
- Only a `lead` may `countersign`.
- A `signature` is a single-use record and cannot be reused.
- A client's `card` is `private`, so it cannot reach public properties, page elements, models, or judges.

Not proved:

- The judge's and model's answers are never proved right. A judge can pick the wrong team, urgency, mood, duplicate, or automation match. A model can miss a detail or write a poor reply or day summary.
- People still need to review cases in `Needs a person`, read replies before sending, and sign refunds above an agent's limit.
- The keyword fallback used when no judge answers only matches single words.

## Known limits

- The panel finds a sentence by comparing the words of a step with the sentences in the program. It shows where the step was written down, not every sentence that led to it.
- Nothing is saved. Reloading the page resets every ticket, note, voucher, and refund.
- One refund per ticket. Once a ticket has paid back an amount, the refund panel marks it settled.
- The clock is a pretend one. It starts at 9:00 and advances only when letters arrive or complaints are submitted.
- `answers.jsonl` only covers the ten sample letters, their shorter and warmer rewrites, Bo Tanner's reply on `CASE-4`, and the day summary. New complaints written with `Write one`, chained rewrites, or new automations taught on `Automations` find no recorded answer unless a live model is connected.
