"""docs/systems.html: System 0, System 1, System 2 and System 3, and how a program uses each.

Every example on the page is compiled and run when the site is built, with
answers written by hand standing in for a model, and what it said is printed
under it. If an example stops compiling or says something else, the build
stops: the page cannot describe what the language does not do.
"""
from __future__ import annotations

import html
import sys
from pathlib import Path

import pages

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Each example: (id, heading, system, prose before, program, replies, verdicts, prose after).
# Replies answer "Ask the model", in order; verdicts answer "Judge", in order.
EXAMPLES = [
    (
        "zero", "1. Only System 0", "System 0",
        "A refund that the rules can decide is decided by the rules. Nothing here is a matter of judgement, so no model is asked, and the answer is the same every time and on every computer.",
        '''A request has an amount (money) and an age (number).
A request is recent when its age is at most 30.
A request is small when its amount is at most $50.

There is a request called First whose amount is $40 and whose age is 12.
There is a request called Second whose amount is $400 and whose age is 12.
There is a request called Third whose amount is $40 and whose age is 90.

For each request:
  If the request is recent and the request is small:
    Say "{the request}: refunded at once."
  Otherwise:
    Say "{the request}: needs a look."''',
        [], [],
        "Most of a program should look like this. The cheapest, fastest and most trustworthy decision is the one that needs no model at all.",
    ),
    (
        "chance", "2. One question to System 1", "System 1",
        "Whether a customer is asking for a refund is a judgement about words, so it goes to the judge. The judge answers how likely it is, and the program decides what to do in three bands: act when the judge is sure, hold for a person when it is not, and leave it alone when it is unlikely.",
        '''A message has a wording (text).
There is a message called First whose wording is "The lamp came broken. Can I have my money back?".

Judge "Is the customer asking for a refund?" about First's wording and let the asking (percent) be the chance.

If the asking is at least 70%:
  Say "A refund request ({the asking})."
Otherwise if the asking is at most 30%:
  Say "Not a refund request ({the asking})."
Otherwise:
  Say "Held for a person ({the asking})."''',
        [], [0.94],
        "The thresholds are in the program, where anyone can read them and change them. TypeSafe's documentation suggests 70% and 30% as a place to start for a yes-or-no question, to be tuned on real data.",
    ),
    (
        "verdict", "3. A verdict from a set of choices", "System 1",
        "When the answer is one of several, the choices are a set the program defines, and each may be given a meaning for the judge. The verdict is the likeliest choice, and its likelihood says how sure the judge is of it.",
        '''A team is one of returns, billing or shipping.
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
  Say "Held for a person to decide."''',
        [], [{"returns": 0.05, "billing": 0.81, "shipping": 0.14}],
        "The judge is told about the letter as a whole: its kind, its name and each of its properties, one to a line. It cannot answer with a team that is not in the set: such an answer is a problem, not a fourth team.",
    ),
    (
        "grade", "4. A grade on a scale", "System 1",
        "When the choices are in order, low to high, the answer can be a grade. A verdict picks the likeliest choice. A grade is worked out from every chance at once, as TypeSafe's Score is: the choices are numbered in order, the chances weight the numbers, and the grade is the choice nearest the result. On a judge that cannot make up its mind between the ends, the two differ.",
        '''An urgency is one of low, middle or high.
A message has a wording (text).
There is a message called First whose wording is "The heating is off and it is very cold, but we can manage until Monday.".

Judge "How urgent is this?" about First's wording and let the level (urgency) be the grade and the sure (percent) be the likelihood.
Judge "How urgent is this?" about First's wording and let the top (urgency) be the verdict.

Say "The grade is {the level}, and the judge gave it {the sure}."
Say "The verdict would have been {the top}."''',
        [], [{"low": 0.45, "middle": 0.1, "high": 0.45}, {"low": 0.45, "middle": 0.1, "high": 0.45}],
        "The judge split between low and high. The verdict takes the first of the two likeliest, low; the grade takes the middle of the scale, which is what a split between the ends means. Which to ask for is the program's choice, and it is written in the sentence.",
    ),
    (
        "composite", "5. Small questions, combined in System 0", "System 0 and 1",
        "A broad question hides several judgements in one answer. TypeSafe's guide calls asking narrow questions the most important thing to get right. Here three narrow questions about a message are combined by the program into a measure of risk, with weights the program chooses.",
        '''A message has a wording (text).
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
  Say "Delivered."''',
        [], [0.97, 0.91, 0.62],
        "The weights are ordinary numbers in an ordinary sentence. Changing how much a promised prize counts is an edit to the program, not to a prompt. Three judgements in a row about the same message can be put to the judge together, as Jev is meant to be asked.",
    ),
    (
        "ask", "6. A question to System 2", "System 2",
        "Some work is writing, not deciding: a summary, a figure read out of a sentence. That goes to a model that writes. Its reply is read by the same strict reader as a person's typed reply, so a figure written in words is not quietly taken for a number.",
        '''A message has a wording (text).
There is a message called First whose wording is "The vase cost me forty dollars and it arrived in pieces.".

Ask the model "In one line, what does the customer want?" about First's wording and let the gist (text) be the reply.
Ask the model "How much does the customer say they paid?" about First's wording and let the price (money) be the reply.

Say "Gist: {the gist}"
Say "Paid: {the price}"''',
        ["A refund for a vase that arrived broken.", "forty dollars", "$40"], [],
        "The second question was answered first with “forty dollars”, which cannot be read as money. The model was told why, and asked again, and its second answer was used. A third failure would have been a problem the program could catch.",
    ),
    (
        "cascade", "7. A cascade: System 0, then 1, then 2, then a person", "All three",
        "Each layer does only what it is for. The rules come first and settle what they can. The judge is asked only about what is left. When the judge is unsure, a model that reasons is asked for a second opinion, and when the two disagree, a person decides.",
        '''A team is one of returns, billing or shipping.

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
      Say "Held for a person: one says {the pick}, the other {the second}."''',
        ["billing"], [{"returns": 0.05, "billing": 0.48, "shipping": 0.47}],
        "The letter is about a charge for something that never came, so the judge split between billing and shipping. The second opinion said billing. Because both agreed, the letter went to billing; had they differed, it would have waited for a person. The order of the layers is the order of their cost.",
    ),
    (
        "worked", "8. Questions given names", "System 1 and 2",
        "A question asked in several places can be given a name, as a worked-out value whose whole body is one question. It is then used like any other value. Because it asks a model, it may be used only where asking is allowed: never inside a rule or an adjective, so nothing the language checks by itself can ever ask a model.",
        '''A team is one of returns, billing or shipping.
A letter has a wording (text).
There is a letter called First whose wording is "The kettle arrived cracked. I want a refund.".
There is a letter called Second whose wording is "Where is my parcel? It is a week late.".

To work out the team (team) for a letter, judge "Which team should handle this letter?".
To work out the gist (text) of a note (text), ask the model "Say in one line what this customer wants.".

For each letter:
  Say "{the letter}: {the team for the letter}. {the gist of the letter's wording}"''',
        ["A refund for a cracked kettle.", "To know where a late parcel is."],
        [{"returns": 0.93, "billing": 0.04, "shipping": 0.03}, {"returns": 0.02, "billing": 0.03, "shipping": 0.95}],
        "In a run, the same question about the same thing is asked once and answered once, so a sentence still means one thing however often it is used.",
    ),
    (
        "fallback", "9. When nothing is listening", "System 0",
        "A program that asks a model must still run when no model is there: on a laptop with no key, in a test, in an outage. That is a problem like any other, and a program can catch it and fall back on what it can do alone.",
        '''A message has a wording (text).
There is a message called First whose wording is "Can I have my money back?".

Try:
  Judge "Is the customer asking for a refund?" about First's wording and let the asking (percent) be the chance.
  Say "Judged: {the asking}."
If that fails:
  If the problem is no model:
    Say "No model is listening, so the message waits for a person."
  Otherwise:
    Say "The judge's answer could not be used: {the problem}"''',
        None, None,
        "This one was run with nothing connected, as the page was built. A judge that answered with something unusable, such as a team not in the set or a chance above 100%, would be the second kind of problem, “a bad reply”.",
    ),
    (
        "promise", "10. A promise over what the judge says", "System 0, 1 and 3",
        "A test checks one answer. A promise — System 3 — checks every answer a judge could ever give, before the program runs. Here three narrow judgements are combined into a risk score, with a hard stop when asking for a password is at least 80%. The final sentence asks the compiler to prove that no combination of chances can let such a message be delivered.",
        '''An outcome is one of kept out, held or delivered.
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

Say "Outcome: {the result}."''',
        [], [0.97, 0.91, 0.62],
        "Without the first branch, the compiler refuses the program before it runs and gives a concrete counterexample: when the judge gives the asking 80%, the luring 0% and the hurrying 0%, the risk is 36% and the result is delivered. See <a href=\"proofs.html\">Proofs</a> for passing and failing demos, or run with <code>--prove</code> and <code>--write-case</code>.",
    ),
]


def run(program, replies, verdicts):
    """What the program says, with the given answers standing in for a model (or none, if None)."""
    from englishscript import EnglishError, compile_source
    from englishscript.models import Canned

    said = []
    listeners = {}
    if replies is not None:
        canned = Canned(replies=replies, verdicts=verdicts)
        listeners = {"model": canned.model, "judge": canned.judge}
    try:
        compile_source(program).run(out=lambda text="": said.append(str(text)), **listeners)
    except EnglishError as error:
        raise SystemExit(f"An example on the systems page did not run:\n\n{program}\n\n{error.render()}") from None
    if replies is not None and (canned.replies or canned.verdicts):
        raise SystemExit(f"An example on the systems page did not use all its answers:\n\n{program}")
    return "\n".join(said)


def answers(replies, verdicts):
    if replies is None:
        return '<p class="given">Nothing was connected.</p>'
    rows = []
    for verdict in verdicts:
        if isinstance(verdict, dict):
            rows.append("The judge: " + ", ".join(f"{choice} {round(p * 100)}%" for choice, p in verdict.items()))
        else:
            rows.append(f"The judge: {round(verdict * 100)}%")
    rows += [f"The model: “{reply}”" for reply in replies]
    if not rows:
        return '<p class="given">No model was asked.</p>'
    items = "".join(f"<li>{html.escape(row, quote=False)}</li>" for row in rows)
    return f'<div class="given"><p>Answers given by hand, standing in for a model:</p><ul>{items}</ul></div>'


SYSTEMS_TABLE = '''<div class="scroll">
<table class="systems">
  <thead><tr><th></th><th>System 0</th><th>System 1</th><th>System 2</th><th>System 3</th></tr></thead>
  <tbody>
    <tr><td>What it is</td><td>The program's own sentences</td><td>A model that only decides</td><td>A model that writes and reasons</td><td>The prover, checking every case before running</td></tr>
    <tr><td>In EnglishScript</td><td>Every sentence that is not a question to a model</td><td><code>Judge ... be the chance</code>, <code>... be the verdict</code></td><td><code>Ask the model ... be the reply</code></td><td><code>In every case</code>, <code>works only when</code>, <code>changes only</code>, <code>By the end</code>, <code>Each time round</code></td></tr>
    <tr><td>What comes back</td><td>Exact values</td><td>A chance, or a choice from a set, with how likely it is</td><td>Text, read as the type asked for</td><td>A proof for all inputs and answers, a counterexample, or what stopped it</td></tr>
    <tr><td>Good for</td><td>Rules, arithmetic, control flow, anything that can be stated</td><td>Small judgements about words or pictures: is it, which one, how much</td><td>Writing, reading figures out of prose, reasoning about a hard case</td><td>Guardrails, invariants, verb contracts and rules that must never break</td></tr>
    <tr><td>The same every time</td><td>Yes</td><td>Within a run; across runs, as the model is</td><td>Within a run; across runs, as the model is</td><td>Yes: checked before the program runs</td></tr>
    <tr><td>Can be wrong without saying so</td><td>No: what it cannot read, it refuses</td><td>Yes, but it says how sure it is</td><td>Yes, and it does not say</td><td>No: what it cannot prove, it refuses with a case or a reason</td></tr>
    <tr><td>Examples</td><td>This compiler</td><td>TypeSafe's Jev</td><td>Claude, GPT, and other language models</td><td>The built-in exact rational prover (<code>--prove</code>)</td></tr>
  </tbody>
</table>
</div>'''


ROLES_TABLE = '''<div class="scroll">
<table class="roles">
  <thead><tr><th>Role</th><th>Dimension of the same source</th><th>What they write or inspect</th></tr></thead>
  <tbody>
    <tr><td>Domain expert or analyst</td><td>Intent, policy and guarantees</td><td>Domain vocabulary, <code>never</code> / <code>always</code> rules, and System 3 promises (<code>In every case, ...</code>) without having to read low-level mechanics</td></tr>
    <tr><td>Software engineer</td><td>Exact execution and boundaries</td><td>Kinds, chapters, verbs, reactions, and System 0 control flow bounded by <code>This verb changes only ...</code></td></tr>
    <tr><td>AI engineer</td><td>Uncertain judgement and reasoning</td><td>System 1 <code>Judge</code> bands and System 2 <code>Ask the model</code> boundaries written beside the rules that act on them</td></tr>
    <tr><td>QA and verification</td><td>Examples, replays and universal proofs</td><td><code>For example</code> checks, <code>--model replay:</code> transcripts, and <code>--prove</code> / <code>--write-case</code> counterexamples</td></tr>
    <tr><td>AI coding agent</td><td>Implementation under machine-checked guardrails</td><td>Edits verbs and workflows while the compiler and System 3 prover reject any change that breaks a domain promise</td></tr>
  </tbody>
</table>
</div>'''


def body():
    parts = [f'''<p class="opening">A program that uses a language model has to decide which of its work is the model's, and how to know its guardrails hold whatever the model answers. This page sorts that work into four systems — exact rules, fast judgement, deliberate writing, and compile-time proof — and shows how one EnglishScript source abstracts across multiple dimensions for different roles.</p>

<h2 id="names">Four systems</h2>

<p>Daniel Kahneman's <em>Thinking, Fast and Slow</em> describes two ways of thinking: System 1, fast and intuitive, and System 2, slow and deliberate. In September 2026 TypeSafe AI named a class of model after the first: a <a href="https://docs.typesafe.ai/concepts/system-one">System One model</a>, such as their Jev, which writes no text and answers closed questions with how likely each answer is. Language models that write, and that can reason at length, stand where System 2 does.</p>

<p>Below both sits <strong>System 0</strong>: the program itself, sentences that are read one way, carried out exactly, and the same on every computer. It does not judge and it does not guess. Everything that can be stated as a rule belongs there.</p>

<p>Above all three sits <strong>System 3</strong>: compile-time <strong>promises</strong>. Where <code>For example</code> checks one run, System 3 proves before the program runs that a guarantee holds for every input and every answer a judge, a model or a person could give — or refuses the program with a concrete counterexample. Models advise, the program decides, and promises show the decision is right in every case. <a href="proofs.html">Proofs</a> walks through passing and failing examples from simple value guards to loop invariants.</p>

{SYSTEMS_TABLE}

<p>The design follows from two rules: <strong>the decision is always System 0's</strong>, and <strong>the guardrail is always System 3's.</strong> A model may judge, and may write, but what happens next is decided by sentences anyone can read, and proved by the compiler before a single line runs.</p>

<h2 id="roles">Multiple dimensions for different roles</h2>

<p>Conventional software splits one system across six drifting artifacts: a requirements document for the analyst, acceptance criteria for the product owner, code for the engineer, a test suite for QA, prompts and evals for the AI engineer, and a separate formal specification for verification.</p>

<p>Because EnglishScript expresses requirements, implementation, intelligence and proof in the same vocabulary, a single executable source can be <strong>abstracted in multiple dimensions for different roles</strong>. Each person — and each AI agent — works at the layer that matches their responsibility while reading and checking the exact same source of truth:</p>

{ROLES_TABLE}

<p>A business analyst can add one sentence — <code>In every case, an employee's new salary is at least the employee's previous salary.</code> — and hand the workflow to an engineer or an AI coding agent. The analyst does not have to audit every loop or helper; the agent does not have to be trusted voluntarily. The compiler checks every path against the promise and refuses any implementation that can violate it.</p>

<h2 id="examples">From simple to complex</h2>

<p>Each example below was compiled and run when this page was built. Where a model would answer, answers written by hand stood in for it, and they are shown beside the program, so what it printed is real. “Open in the playground” runs an example in your browser. There is no model in a browser, so there you answer as the model, and see each question as the model would.</p>
''']
    for ident, heading, system, before, program, replies, verdicts, after in EXAMPLES:
        output = run(program, replies, verdicts)
        parts.append(f'''<h3 id="{ident}">{html.escape(heading, quote=False)} <span class="which">{html.escape(system, quote=False)}</span></h3>
<p>{before}</p>
<figure class="snippet">
<pre class="program" data-expect="ok">{html.escape(program, quote=False)}</pre>
<pre class="output">{html.escape(output, quote=False)}</pre>
</figure>
{answers(replies, verdicts)}
<p>{after}</p>
''')
    parts.append('''<h2 id="testing">Testing and proving a program that asks a model</h2>

<p>A program whose answers come from a model is only as repeatable as the model. Four things make it testable and provable all the same.</p>

<ul>
  <li><strong>Compile-time promises (System 3).</strong> Write <code>In every case, ...</code>, <code>works only when</code>, <code>changes only</code>, <code>By the end</code> and <code>Each time round</code>, and run <code>--prove</code> to verify every path before running, or <code>--write-case</code> to save a failing counterexample.</li>
  <li><strong>Record and replay.</strong> Run it once with a model and keep what was said: <code>--model record:answers.txt:anthropic</code>. Replay it as often as you like with no model at all: <code>--model replay:answers.txt</code>. <code>examples/triage.english</code> comes with answers to replay.</li>
  <li><strong>One answer per question.</strong> In a run, the same question about the same thing is asked once, so two sentences cannot be given two different answers to one question.</li>
  <li><strong>The examples run alone.</strong> <code>--test</code> runs a program's <code>For example</code> sentences with nothing connected, so a test never depends on a model being there, and a program with a fallback goes on.</li>
</ul>

<h2 id="connecting">Connecting a model</h2>

<p>The compiler never loads a model. Whoever runs a program chooses who answers:</p>

<pre class="form">python -m englishscript program.english --model person          you answer, as the model would
python -m englishscript program.english --model anthropic       a Claude model writes and judges
python -m englishscript program.english --model jev             TypeSafe's Jev judges
python -m englishscript program.english --model jev+anthropic   Jev judges, Claude writes
python -m englishscript program.english --model jev+openai:gpt-6-luna   Jev judges, GPT-6 Luna writes
python -m englishscript program.english --model replay:answers.txt</pre>

<p>Jev supplies judgments. Used alone, it raises “no model” for a writing request. The maintenance desk combines Jev with GPT-6 Luna for written handoffs and second opinions. Both connections have been checked against their live services with the six-ticket sample and with an image question. Automated tests also check the OpenAI and Anthropic request and reply formats. Claude can estimate probabilities.</p>

<h2 id="cautions">What to be careful of</h2>

<ul>
  <li><strong>A probability is not a promise.</strong> TypeSafe's documentation says that its confidence describes how concentrated an answer is, not the chance that it is right, and that calibration holds over many answers, not one. Choose thresholds by trying them on real cases, and use System 3 promises to prove that your rules handle every answer a judge could give.</li>
  <li><strong>Speed and price are the vendor's figures.</strong> Jev's claims of answers in a tenth of a second, at a fraction of a language model's cost, come from TypeSafe's own measurements.</li>
  <li><strong>A model can be misled.</strong> A judgement about a customer's message is a judgement about text the customer wrote. Keep what a judgement can make happen small, and keep a person in the loop where the cost of being wrong is high.</li>
</ul>

<p><a href="reference.html#s7-8">Section 7.8 of the grammar</a> gives every model form, and <a href="reference.html#s15">section 15</a> gives every promise form. <a href="opposition.html">The opposition</a> sets this beside Jac, DSPy, BAML, TypeChat and the rest.</p>
''')
    return "\n".join(parts)


def page():
    contents = ('<nav class="contents" aria-label="Contents">\n<h2>Contents</h2>\n<ol>\n'
                '<li><a href="#names">Four systems</a></li>\n'
                '<li><a href="#roles">Multiple dimensions for different roles</a></li>\n'
                '<li><a href="#examples">From simple to complex</a><ol>\n'
                + "".join(f'<li><a href="#{ident}">{html.escape(heading.split(". ", 1)[1], quote=False)}</a></li>\n'
                          for ident, heading, *_ in EXAMPLES)
                + '</ol></li>\n<li><a href="#testing">Testing and proving</a></li>\n<li><a href="#connecting">Connecting a model</a></li>\n'
                  '<li><a href="#cautions">What to be careful of</a></li>\n</ol>\n</nav>')
    text = pages.document(
        title="System 0, 1, 2 and 3 in EnglishScript",
        description="How an EnglishScript program divides its work between exact sentences, a model that judges, a model that writes, and compile-time proofs — abstracting one source across multiple dimensions for different roles.",
        current="systems.html",
        heading="System 0, 1, 2 and 3",
        standfirst="Exact sentences, a model that judges, a model that writes, and compile-time proofs: four systems in one vocabulary, abstracted across multiple dimensions for different roles.",
        body=body(),
        contents=contents,
        runnable=True,
        colophon='Printed by <code>tools/systems.py</code>. Every example was compiled and run when this page was built.',
    )
    style = '''<style>
  h3 .which { font: 0.9rem var(--caps); letter-spacing: 0.1em; text-transform: lowercase; color: var(--accent); margin-left: 0.4rem; white-space: nowrap; }
  .given { margin: -0.9rem 0 1rem; padding: 0.55rem 0.9rem; border-left: 3px solid var(--gilt); background: var(--panel); font: italic 1rem/1.45 var(--fell); color: var(--muted); }
  .given p { margin: 0; }
  .given ul { margin: 0.2rem 0 0; padding-left: 1.2rem; }
  table.systems td:first-child, table.roles td:first-child { font: 0.95rem var(--caps); letter-spacing: 0.06em; text-transform: lowercase; color: var(--muted); white-space: nowrap; }
  table.systems th:nth-child(n+2) { width: 21%; }
  table.roles th:nth-child(2) { width: 28%; }
  .contents ol ol { margin: 0.3rem 0 0.4rem 0.8rem; font-size: 0.95em; }
</style>
</head>'''
    return text.replace("</head>", style, 1)
