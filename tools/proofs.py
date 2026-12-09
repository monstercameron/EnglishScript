"""docs/proofs.html: Passing and failing proof demos, from simple to complex."""
from __future__ import annotations

import html
import sys
from pathlib import Path

import pages

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SECTIONS = [
    (
        "value",
        "1. A promise on a worked-out value",
        "Simple",
        "A worked-out value can promise what its answer satisfies for every input, not just one test case. When the promise is missing a guard, the compiler refuses the program before it runs and prints the exact inputs that break it.",
        [
            (
                "refused",
                "Failing: missing guard lets the balance go negative",
                "We promised that the balance after a fee is at least $0, and required both inputs to be non-negative, but forgot that the fee might exceed the balance.",
                '''To work out the remaining balance (money) of a balance (money) with a fee (money):
  This value works only when the balance is at least $0.
  This value works only when the fee is at least $0.
  By the end, the answer is at least $0.
  The answer is the balance - the fee.

Say the remaining balance of $100 with $15.''',
                None,
                None,
                "The prover finds the smallest counterexample ($0 balance, $1 fee gives -$1) before a single line executes.",
            ),
            (
                "ok",
                "Passing: requiring the balance to cover the fee",
                "Adding one short sentence to the contract gives the prover everything it needs — and forces every caller to satisfy it too.",
                '''To work out the remaining balance (money) of a balance (money) with a fee (money):
  This value works only when the balance is at least $0.
  This value works only when the fee is at least $0.
  This value works only when the balance is at least the fee.
  By the end, the answer is at least $0.
  The answer is the balance - the fee.

Say the remaining balance of $100 with $15.''',
                [],
                [],
                "Now the promise holds for every valid pair of money values, and the call with $15 and $100 satisfies all three preconditions.",
            ),
        ],
    ),
    (
        "judge",
        "2. A guardrail over a Judge",
        "System 1 + System 3",
        "A System 1 judge returns probabilities between 0% and 100%. Because those bounds are known, System 3 can check every combination of answers a judge could ever return — and replays any counterexample before showing it.",
        [
            (
                "refused",
                "Failing: weighted score can still deliver a phishing message",
                "Three narrow judgements are combined with weights 0.45, 0.3 and 0.25. A domain expert adds a guardrail: whenever the judge is at least 80% sure the message asks for a password, it must never be delivered.",
                '''An outcome is one of kept out, held or delivered.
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
  In every case, the result is not delivered.''',
                None,
                None,
                "When the other two signals are 0%, an 80% password-asking score produces only 36% weighted risk, so the message slips through as delivered. The prover catches this automatically and verifies the case by replaying it.",
            ),
            (
                "ok",
                "Passing: adding a hard stop before the weighted score",
                "Adding one explicit branch for the 80% threshold closes the loophole across every possible triple of probabilities.",
                '''An outcome is one of kept out, held or delivered.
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

Say "Outcome: {the result}."''',
                [],
                [0.97, 0.91, 0.62],
                "Whatever combination of chances the judge ever returns — even 80%, 0%, 0% — the message can never be delivered.",
            ),
        ],
    ),
    (
        "aliasing",
        "3. Verb contracts and the aliasing trap",
        "Intermediate",
        "When a verb takes two roles of the same kind, a caller might pass the same thing twice. The prover explores both cases automatically unless the contract rules aliasing out.",
        [
            (
                "refused",
                "Failing: transferring to yourself breaks the postcondition",
                "This transfer verb subtracts from the giver and adds to the taker, promising that the giver ends up poorer by the amount. It looks right — until the giver and the taker are the same knight.",
                '''A knight has a purse (money) and a courage (number).
A knight's purse is never less than $0.

To transfer an amount (money) from a giver (knight) to a taker (knight):
  This verb works only when the amount is more than $0.
  This verb works only when the giver's purse is at least the amount.
  By the end, the giver's purse is the giver's purse as it was minus the amount.
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.''',
                None,
                None,
                "When the giver and the taker are the same knight, subtracting and adding leave the purse unchanged. Notice the drop-in hint telling you the exact condition to add.",
            ),
            (
                "ok",
                "Passing: ruling out self-transfer and proving what stays unchanged",
                "Adding the suggested guard makes the postconditions hold — including that the giver's courage stayed the same.",
                '''A knight has a purse (money) and a courage (number).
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
Say "Gawain: {Gawain's purse}, Robin: {Robin's purse}."''',
                [],
                [],
                "Each short contract sentence is proved independently, and every stored change is checked against the frame list.",
            ),
        ],
    ),
    (
        "effects",
        "4. Hidden side effects and reactions",
        "Intermediate",
        "A frame promise (<code>This verb changes only ...</code> or <code>This verb changes nothing.</code>) covers everything the verb triggers once the whole program is read — including verbs it calls and <code>Whenever</code> reactions written later in the file.",
        [
            (
                "refused",
                "Failing: a reaction written later breaks the verb's frame promise",
                "The verb promises to change only the knight's purse, but a reaction further down raises courage whenever a knight becomes rich.",
                '''A knight has a purse (money) and a courage (number).
A knight is rich when its purse is at least $100.

To reward a knight:
  This verb changes only the knight's purse.
  Add $50 to the knight's purse.

Whenever a knight becomes rich:
  Add 1 to the knight's courage.''',
                None,
                None,
                "The compiler checks the whole program after all reactions are read, refusing the silent side effect and naming the exact target to add.",
            ),
            (
                "ok",
                "Passing: declaring every target the verb and its reactions can change",
                "Listing both properties makes the contract honest for every reader and caller.",
                '''A knight has a purse (money) and a courage (number).
A knight is rich when its purse is at least $100.

There is a knight called Robin whose purse is $60 and whose courage is 2.

To reward a knight:
  This verb changes only the knight's purse and each knight's courage.
  Add $50 to the knight's purse.

Whenever a knight becomes rich:
  Add 1 to the knight's courage.

Reward Robin.
Say "Robin: {Robin's purse}, courage {Robin's courage}."''',
                [],
                [],
                "Now the contract matches what actually happens when the reaction fires.",
            ),
        ],
    ),
    (
        "callers",
        "5. Callers must prove preconditions — even inside Try",
        "Intermediate",
        "A <code>works only when</code> condition is never a runtime error to swallow with <code>Try</code>. Every call site must show that the condition holds before the program is accepted.",
        [
            (
                "refused",
                "Failing: calling a verb inside Try without proving its precondition",
                "Robin only has $20, and wrapping the call in <code>Try:</code> does not bypass a compile-time contract.",
                '''A knight has a purse (money).
There is a knight called Robin whose purse is $20.

To spend an amount (money) for a knight:
  This verb works only when the amount is more than $0.
  This verb works only when the knight's purse is at least the amount.
  Subtract the amount from the knight's purse.

Try:
  Spend $50 for Robin.
If that fails:
  Say "Not enough."''',
                None,
                None,
                "The compiler refuses the call at compile time. A verb that should fail at runtime uses <code>Fail because</code> inside its body instead.",
            ),
            (
                "ok",
                "Passing: checking the condition with If before calling",
                "Once the caller checks that the purse is large enough, the prover knows the precondition holds inside the branch.",
                '''A knight has a purse (money).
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
  Say "Robin only has {Robin's purse}, so the $50 charge was skipped."''',
                [],
                [],
                "Inside the <code>If</code> branch, <code>Robin's purse is at least the cost</code> is known, so the call is accepted.",
            ),
        ],
    ),
    (
        "rules",
        "6. Impossible preconditions and proved domain rules",
        "Intermediate–Advanced",
        "A contradictory precondition could make any postcondition hold vacuously, so the compiler refuses impossible <code>works only when</code> clauses outright. Meanwhile, every <code>never</code> and <code>always</code> rule is checked across every assignment in the program and reported as proved when no path can break it.",
        [
            (
                "refused",
                "Failing: contradictory preconditions are refused, never silently proved",
                "No amount can be both more than $10 and less than $5, so this contract can never be satisfied.",
                '''To apply an amount (money):
  This verb works only when the amount is more than $10.
  This verb works only when the amount is less than $5.
  Say "{the amount}".''',
                None,
                None,
                "Refusing vacuous preconditions prevents broken specs from pretending to prove impossible postconditions.",
            ),
            (
                "ok",
                "Passing: a never rule proved across every change in the program",
                "Because every mutation to a knight's purse preserves the non-negative rule, <code>--prove</code> certifies the rule itself as proved.",
                '''A knight has a purse (money).
A knight's purse is never less than $0.

There is a knight called Gawain whose purse is $100.

To pay an amount (money) from a knight:
  This verb works only when the amount is more than $0.
  This verb works only when the knight's purse is at least the amount.
  By the end, the knight's purse is at least $0.
  Subtract the amount from the knight's purse.

Pay $40 from Gawain.
Say "Gawain has {Gawain's purse} left."''',
                [],
                [],
                "The runtime check still stays on as a safety net, while the prover certifies that no change in the program can ever trigger it.",
            ),
        ],
    ),
    (
        "loops",
        "7. Loops and invariants — Euclid's greatest common measure",
        "Complex",
        "A loop can run arbitrarily many times, so the prover never unrolls it blindly. Without an <code>Each time round</code> invariant, it refuses with an honest “I can't tell”; with a wrong invariant, it finds the exact round that breaks it; with the right invariant, it proves the loop for every input.",
        [
            (
                "refused",
                "Failing (I can't tell): a While loop without Each time round",
                "Euclid's method promises a positive answer at most the first input, but gives the prover no loop invariant.",
                '''To work out the common measure (number) of a left (number) with a right (number):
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
  The answer is p.''',
                None,
                None,
                "Instead of guessing, the prover tells you exactly which loop stopped the proof and suggests adding <code>Each time round</code>.",
            ),
            (
                "refused",
                "Failing (broken invariant): an Each time round claim that fails on the last step",
                "Here <code>n</code> starts at 1, enters the loop, and drops to 0 — violating <code>Each time round, n is more than 0.</code>",
                '''Let n be 1.
While n is more than 0:
  Each time round, n is more than 0.
  Subtract 1 from n.''',
                None,
                None,
                "An invariant must hold both before the loop starts and at the end of every round (including <code>Skip this round</code> and <code>Stop repeating</code>).",
            ),
            (
                "ok",
                "Passing: proving Euclid's loop for every pair of positive numbers",
                "Two short <code>Each time round</code> sentences establish that both variables stay positive and never exceed the starting inputs — proving both postconditions for all positive numbers.",
                '''To work out the common measure (number) of a left (number) with a right (number):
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

Say "Common measure of 48 and 18: {the common measure of 48 with 18}."''',
                [],
                [],
                "Both invariants hold on entry, are preserved by both branches of the loop, and together with <code>p is q</code> on exit prove both <code>By the end</code> promises.",
            ),
        ],
    ),
    (
        "workflow",
        "8. All four systems together: a promotion guardrail across roles",
        "Complex · Multi-Role",
        "Here a domain analyst writes one salary-protection promise, an AI engineer wires a System 1 review judge, and an engineer (or AI coding agent) implements the promotion verb. If the implementation can ever cut someone's salary, the compiler rejects it before deployment.",
        [
            (
                "refused",
                "Failing: a bad adjustment formula can cut an employee's salary",
                "Suppose an edit replaces a capped raise with a fixed adjustment that subtracts a fee whenever the review score is low. The analyst's promise catches it immediately.",
                '''An employee has a salary (money) and a level (number).
An employee's salary is never less than $0.

To award a raise (money) to an employee:
  This verb works only when the raise is at least -$500.
  This verb changes only the employee's salary.
  By the end, the employee's salary is at least the employee's salary as it was.
  By the end, the employee's level stayed the same.
  Add the raise to the employee's salary.''',
                None,
                None,
                "The analyst does not need to inspect every formula: the prover finds a negative raise that breaks the no-pay-cut guarantee.",
            ),
            (
                "ok",
                "Passing: System 0 rules + System 1 judgement + System 3 guarantee in one source",
                "Requiring non-negative raises and computing bonuses in System 0 makes every promise and the salary rule hold for every employee and every judge score.",
                '''An employee has a salary (money) and a level (number).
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
Say "Maya: {Maya's salary}, level {Maya's level}."''',
                [],
                [0.88],
                "Every role sees its own dimension of the same file: policy guarantees, exact accounting, probabilistic review bands, and compile-time verification.",
            ),
        ],
    ),
]


def format_ledger(results, proved_rules):
    lines = []
    for item in results:
        if item.rule_text is not None:
            continue
        if item.status == "holds":
            where = f"line {item.line.number}" if item.line is not None else "program"
            sentence = item.line.text.strip() if item.line is not None else ""
            tail = f": {sentence}" if sentence else ""
            lines.append(f"{where}: holds{tail}")
    for rule_text in proved_rules:
        lines.append(f"Proved rule: {rule_text}")
    return "\n".join(lines)


def check_demo(expect, program, replies, verdicts):
    from englishscript import EnglishError, compile_source, prove_source
    from englishscript.models import Canned

    if expect == "refused":
        try:
            compile_source(program)
        except EnglishError as error:
            if error.category != "promises":
                raise SystemExit(
                    f"A refused demo on the proofs page failed with {error.category}, not promises:\n\n{program}\n\n{error.render()}"
                ) from None
            return error.render(), None
        raise SystemExit(f"A refused demo on the proofs page compiled cleanly:\n\n{program}")

    results, proved_rules, _ = prove_source(program)
    bad = [r for r in results if r.rule_text is None and r.status != "holds"]
    if bad:
        raise SystemExit(f"A passing demo on the proofs page failed to prove:\n\n{program}\n\n{bad[0].message}")
    compiled = compile_source(program)
    said = []
    listeners = {}
    if replies is not None and verdicts is not None:
        canned = Canned(replies=list(replies), verdicts=list(verdicts))
        listeners = {"model": canned.model, "judge": canned.judge}
    try:
        compiled.run(out=lambda text="": said.append(str(text)), **listeners)
    except EnglishError as error:
        raise SystemExit(f"A passing demo on the proofs page failed to run:\n\n{program}\n\n{error.render()}") from None
    return "\n".join(said), format_ledger(results, proved_rules)


def judge_note(replies, verdicts):
    if not replies and not verdicts:
        return ""
    rows = []
    for verdict in verdicts or []:
        if isinstance(verdict, dict):
            rows.append("The judge: " + ", ".join(f"{choice} {round(p * 100)}%" for choice, p in verdict.items()))
        else:
            rows.append(f"The judge: {round(verdict * 100)}%")
    rows += [f"The model: “{reply}”" for reply in (replies or [])]
    items = "".join(f"<li>{html.escape(row, quote=False)}</li>" for row in rows)
    return f'<div class="given"><p>Sample run answers (the proof itself covers every answer):</p><ul>{items}</ul></div>'


def body():
    parts = [
        '''<p class="opening">Every example on this page is checked by the real EnglishScript compiler and prover when the site is built. Each section starts with a <strong>failing</strong> program and its exact compiler refusal or counterexample, then shows the <strong>passing</strong> version with its proof ledger and live output.</p>

<h2 id="how-to-read">How to read a proof refusal</h2>

<p>Promises are <strong>System 3</strong> in <a href="systems.html">the four-system architecture</a>. Before a program runs, the prover checks every promise and gives one of three answers:</p>

<ul>
  <li><strong>Holds</strong> — proved for every input and every answer a judge, model or person could give.</li>
  <li><strong>Doesn't hold</strong> — refused with a concrete plain-English counterexample (and, when a guard fixes it, a drop-in suggestion).</li>
  <li><strong>I can't tell</strong> — refused with the exact line that stopped the proof (such as an unannotated loop or multiplying two unknowns) and the smallest hint to unblock it.</li>
</ul>

<p>Click <strong>Run it</strong> on any demo below to run the real compiler in your browser, or <strong>Open in the playground</strong> to edit a failing program and watch the proof turn green.</p>
'''
    ]
    for ident, heading, level, intro, demos in SECTIONS:
        parts.append(
            f'<h2 id="{ident}">{html.escape(heading, quote=False)} '
            f'<span class="which">{html.escape(level, quote=False)}</span></h2>\n'
            f'<p>{intro}</p>'
        )
        for expect, subheading, before, program, replies, verdicts, after in demos:
            output, ledger = check_demo(expect, program, replies, verdicts)
            badge_cls = "fail" if expect == "refused" else "pass"
            badge_text = "Refused" if expect == "refused" else "Proved"
            out_cls = "output refused" if expect == "refused" else "output"
            ledger_html = (
                f'<div class="ledger"><p>What <code>--prove</code> verified before running:</p>'
                f'<pre>{html.escape(ledger, quote=False)}</pre></div>'
                if ledger
                else ""
            )
            parts.append(
                f'<h3><span class="verdict-badge {badge_cls}">{badge_text}</span> '
                f'{html.escape(subheading, quote=False)}</h3>\n'
                f'<p>{before}</p>\n'
                f'<figure class="snippet">\n'
                f'<pre class="program" data-expect="{expect}">{html.escape(program, quote=False)}</pre>\n'
                f'<pre class="{out_cls}">{html.escape(output, quote=False)}</pre>\n'
                f'</figure>\n'
                f'{ledger_html}'
                f'{judge_note(replies, verdicts)}'
                f'<p>{after}</p>'
            )
    parts.append(
        '''<h2 id="cli">Running the prover yourself</h2>

<pre class="form">python -m englishscript program.english --prove
python -m englishscript program.english --prove --write-case case.txt
python -m englishscript program.english --model replay:case.txt</pre>

<p><code>--prove</code> checks every promise and rule without running the program and prints a complete ledger. <code>--write-case</code> saves the first failing case — a replayable JSON transcript for <code>Judge</code> failures or plain-English case notes for verb and value failures.</p>

<p>Read <a href="reference.html#s15">section 15 of the grammar</a> for every promise form, or <a href="systems.html">Four systems</a> to see how System 3 fits with exact rules, judges, models and multiple team roles.</p>
'''
    )
    return "\n".join(parts)


def page():
    contents = (
        '<nav class="contents" aria-label="Contents">\n<h2>Contents</h2>\n<ol>\n'
        '<li><a href="#how-to-read">How to read a refusal</a></li>\n'
        + "".join(
            f'<li><a href="#{ident}">{html.escape(heading, quote=False)}</a></li>\n'
            for ident, heading, *_ in SECTIONS
        )
        + '<li><a href="#cli">Running the prover</a></li>\n</ol>\n</nav>'
    )
    text = pages.document(
        title="Proofs in EnglishScript",
        description="Live demos of EnglishScript's compile-time proof system (System 3): passing and failing proofs from simple value guards to Judge guardrails, aliasing, reactions, and loop invariants.",
        current="proofs.html",
        heading="Proofs",
        standfirst="Passing and failing proofs, from simple value guards to Judge guardrails, aliasing, hidden side effects, and loop invariants — each checked live by the compiler.",
        body=body(),
        contents=contents,
        runnable=True,
        colophon='Printed by <code>tools/proofs.py</code>. Every passing proof, counterexample and refusal was produced by the real compiler when this page was built.',
    )
    style = '''<style>
  h2 .which { font: 0.9rem var(--caps); letter-spacing: 0.1em; text-transform: lowercase; color: var(--accent); margin-left: 0.45rem; white-space: nowrap; }
  .verdict-badge { display: inline-block; font: 0.82rem var(--caps); letter-spacing: 0.1em; text-transform: lowercase; padding: 0.1rem 0.45rem; border-radius: 3px; margin-right: 0.4rem; vertical-align: 0.08em; }
  .verdict-badge.fail { background: var(--bad-bg); color: var(--bad); border: 1px solid var(--bad); }
  .verdict-badge.pass { background: color-mix(in srgb, var(--good) 12%, transparent); color: var(--good); border: 1px solid var(--good); }
  .ledger { margin: -1.1rem 0 1rem; padding: 0.65rem 0.95rem; border-left: 3px solid var(--good); background: var(--panel); }
  .ledger p { margin: 0 0 0.35rem; font: italic 0.98rem/1.4 var(--fell); color: var(--muted); }
  .ledger pre { margin: 0; font: 0.8rem/1.5 var(--mono); white-space: pre-wrap; overflow-wrap: anywhere; }
  .given { margin: -0.6rem 0 1rem; padding: 0.55rem 0.9rem; border-left: 3px solid var(--gilt); background: var(--panel); font: italic 1rem/1.45 var(--fell); color: var(--muted); }
  .given p { margin: 0; }
  .given ul { margin: 0.2rem 0 0; padding-left: 1.2rem; }
</style>
</head>'''
    return text.replace("</head>", style, 1)
