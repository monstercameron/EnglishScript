<h1 align="center">EnglishScript</h1>

<p align="center"><em>or, English made strict enough to compile</em></p>

<p align="center">
A programming language made of English sentences, and a compiler that accepts a sentence<br>
only if it has exactly one meaning. Anything that could be read two ways is refused,<br>
with a message that says what is unclear and how to mend it.
</p>

<p align="center">
  <a href="https://monstercameron.github.io/EnglishScript/playground.html"><img alt="Write a program in your browser" src="https://img.shields.io/badge/Write_a_program_in_your_browser-%E2%96%B6-8f1d14?style=for-the-badge&labelColor=8f1d14"></a>
  <a href="https://monstercameron.github.io/EnglishScript/support.html"><img alt="Open the support desk" src="https://img.shields.io/badge/Open_the_support_desk-%E2%96%B6-3a45c4?style=for-the-badge&labelColor=3a45c4"></a>
</p>

<p align="center">
  <a href="https://monstercameron.github.io/EnglishScript/"><b>Read the treatise</b></a> &nbsp;·&nbsp;
  <a href="https://monstercameron.github.io/EnglishScript/demos.html"><b>Live demos &amp; new syntax</b></a> &nbsp;·&nbsp;
  <a href="https://monstercameron.github.io/EnglishScript/async_demo.html"><b>Async &amp; components app</b></a> &nbsp;·&nbsp;
  <a href="https://monstercameron.github.io/EnglishScript/reference.html"><b>The grammar</b></a> &nbsp;·&nbsp;
  <a href="https://monstercameron.github.io/EnglishScript/compare.html"><b>Beside JavaScript and Java</b></a>
</p>

<p align="center">❦</p>

Nothing to install: **[the playground](https://monstercameron.github.io/EnglishScript/playground.html)** runs a browser build, underlines what it cannot read as you write, and offers a correction. A hosted build may have a different feature set from this checkout.

This is a whole program, [`examples/goblin_heist.english`](examples/goblin_heist.english):

```
# Three goblins, one sleeping dragon, and a plan.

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

# First, only in their heads.

Suppose:
  Pinch 20 for Nib.
  Say "Nib imagines {Nib's loot} coins.".
Say "Nib really has {Nib's loot}.".

# The greedy plan breaks the rule, so nothing of it stays.

Try, pinch 21 for Grub.
If that fails, say "Too greedy: {the problem}".

# Whoever gets up first takes the ruby. The others never touched it.

Let the ruby be "under a claw".

To sneak up as a goblin:
  Wait for the goblin's nap * 1 second.
  Set the ruby to "in {the goblin's name}'s pocket".

Whichever succeeds first:
  Sneak up as Nib.
  Sneak up as Pock.
  Sneak up as Grub.
Say "The ruby is {the ruby}.".

# Pock is clumsy and wakes the dragon. A bat starts a lullaby, and Grub keeps trying the chest.
# Each attempt starts clean, so what the failed ones took is back in the hoard.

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

# Grub grabs nine more, thinks better of it, and the other two take one each for luck.

Do as a step called "the grab":
  Pinch 9 for Grub.
Say "Grub has {Grub's loot} and a bad feeling.".
Undo "the grab".
For each goblin among Nib and Pock, pinch 1 for the goblin.

For each goblin, say "{the goblin}: {the goblin's loot}".
Say "The three carry {the total loot of goblins}. Smaug counts {Smaug's hoard} and rolls over. Scares: {the scares}.".
```

`python -m englishscript examples/goblin_heist.english` prints:

```console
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

The compiler is plain Python (3.10 or newer) with no third-party dependencies, and it uses no AI. Its reading of the source is deterministic. A program that calls a model still depends on the model's reply.

Run `python -m englishscript` from the checkout or install the development package in a virtual environment with `python -m pip install .`. The installed command is `englishscript`. The wheel includes the native runtime sources and the Lean model. The site, example projects and study tools stay in the checkout.

Optional Python backends have separate dependencies. Install only the one you need, for example `python -m pip install ".[mlir]"` for the [vector calculation](docs/SYNTAX.md#check-tensor-shapes). The `gpu` extra provides WebGPU for approximate calculations that a program asks to run on a graphics card. The `llvm` extra compiles rewritable verbs with loops, and with `mlir` also tensor calculations and long simulations, to machine code while the program runs. These experiments require a compatible Python environment and, for GPU execution, an available adapter.

The last release recorded in [`CHANGELOG.md`](CHANGELOG.md) is 1.13.0. This checkout is newer, and `python -m englishscript --version` prints `EnglishScript 1.41.0`. That is the newest syntax header the compiler accepts, not a release.

## The idea

English is easy to read because it leaves things unsaid. The compiler allows that only where the unsaid part has exactly one possible reading. Anywhere else it stops and says what is unclear.

| English habit | The rule that makes it strict |
|---|---|
| Shared vocabulary | Every noun, adjective and verb must be defined before it is used. |
| "its", "it" | Allowed only when exactly one thing is in view. |
| "the dragon" | Must point at one dragon in the sentence's context. |
| "treasures of the dragon" | Works only if a treasure is tied to a dragon by exactly one property. |
| "send X against Y" | Prepositions name the verb's roles; each role is typed and required. |
| "A and B or C" | Refused until brackets say which reading is meant. |
| "$5", "10%" | Money, numbers and percentages are different kinds of value and do not mix. |
| "never", "always" | A rule checked every time the property changes (and proved where the compiler can). |
| "For example, ..." | A test that runs with the program. |
| "In every case, ..." | A promise submitted to the prover. It proves supported cases under stated assumptions and reports when it cannot establish the claim. |
| "if any" | A value that may be missing cannot be used until the program has checked it is there. |

Things can belong to one another, and a value can be worked out from what belongs to it:

```
A dragon has an age (number).
A treasure has a worth (money) and an owner (dragon).

The hoard of a dragon is the total worth of its treasures.

There is a dragon called Smaug whose age is 771.
There is a treasure called Goblet whose worth is $3,000 and whose owner is Smaug.

To tax a dragon:
  For each treasure of the dragon:
    Subtract 10% of the treasure's worth from the treasure's worth.

Tax Smaug.
Say "{Smaug's name} now sits on {Smaug's hoard}."
For example, the hoard of Smaug is $2,700.
```

It says `Smaug now sits on $2,700.` The argument at length is **[the treatise](https://monstercameron.github.io/EnglishScript/)**.

The [development examples](docs/SYNTAX.md#1810-single-use-values-generators-attributed-accounts-and-time-bounded-knowledge) show how programs distinguish a current fact, a person's account and a model's proposal. Each can lead to a different decision. The program names the variable, the acceptance test and the action that changes stored state. The [proof guide](docs/PROOFS.md#what-does-reversing-a-patch-prove) shows how to check that an action leaves the world as it was.

## A compact tour of the working language

Start with a small project that already passes its own checks, and follow the first edit in its `GUIDE.md`:

```bash
python -m englishscript new my-desk --example service
python -m englishscript test my-desk
python -m englishscript prove my-desk
```

`python -m englishscript help "try a change without saving it"` finds a checked example or the right command from a description of the task ([docs/HELP.md](docs/HELP.md)). `python -m englishscript doctor my-desk` says which compiler, manifest, chapters, lock and limits are in use, without running the program.

Run `python -m englishscript` for the guided tour. The current checkout also has an experimental project book in [apps/red-syntax](apps/red-syntax/README.md). From the repository root, check its locked dependency and run its examples with:

```bash
python -m englishscript install apps/red-syntax
python -m englishscript test apps/red-syntax
```

It also draws [the story as a state machine](apps/red-syntax/progress.md).

For a business decision, try `python -m englishscript apps/maintenance/desk.english --decision assess`. It prints an HTML review of the [ticket assessment](apps/maintenance/desk.english#L47). The page starts with the numbered steps. Then it says what happens just below, at and above each limit: at exactly $200 the ticket continues, and at $200.01 the assessment stops before the first judge call. If another sentence tests the same limit, the page lists it.

The reference has longer examples of [relationships and recorded history](docs/SYNTAX.md#named-relationships-and-event-history), [a review panel that votes](docs/SYNTAX.md#ask-several-perspectives-to-review-one-proposal), [a fallback when a model gives no usable answer](docs/PROOFS.md#what-if-the-model-never-gives-a-usable-answer) and [a confirmed answer used again](docs/SYNTAX.md#remember-a-confirmed-answer-during-this-run).

Each project has a plain-English `project.english` manifest. It names entry programs, dependencies, settings, JSON data files and file/network permissions. A shared glossary can define the application's types once, and chapters hold the rules and actions. `Use structured English.` opts a chapter into some more fixed patterns. [Manifest details](docs/SYNTAX.md#what-belongs-to-the-project).

For a business reader, a question can state a domain decision directly:

```english
Who guards this square in Viridian Forest?
  Answer with a forest guard, if any.
  If Journey's place is not "Viridian Forest", answer nothing.
  Let the column be Journey's column.
  Let the row be Journey's row.
  Let the watchers be the forest guards where it is watching at the column by the row.
  Let the candidates be the watchers where it is undefeated.
  The answer is the only one of the candidates, if any.
```

The question returns a typed optional answer and reads state without changing it. Its caller is `whoever guards this square in Viridian Forest`. Names such as `forest guard` and `undefeated` are defined in the glossary and chapters.

### Move things, take turns and change your mind

Several things can be made in a table. `Transfer` moves an amount as one change, so either both sides change or neither does. A reaction can be limited to the first time. Work that goes on by itself can have a name, so that other sentences can stop it or wait for it. A retry can count its attempts and give up early on a problem that another attempt can't mend.

```english
A jam is a kind of problem.
A dragon has a hoard (number).
A dragon's hoard is never less than 0.
There is a dragon called Smaug whose hoard is 20.

A goblin has a loot (number) and a nap (number).
A goblin's loot is never more than 10.
There are goblins with a loot and a nap, in that order:
  Nib has 0 and 3.
  Pock has 0 and 1.

Whenever a goblin's loot changes, only the first time for each goblin:
  Say "{the goblin} is a thief now.".

Transfer 5 from Smaug's hoard to Nib's loot.
Transfer 2 from Smaug's hoard to Nib's loot.
Try, transfer 8 from Smaug's hoard to Nib's loot.
If that fails, say the problem.
Say "Smaug has {Smaug's hoard} and Nib has {Nib's loot}.".

Meanwhile, as "the lullaby":
  Wait for 10 seconds.
  Say "The song is over.".

Try up to 3 times, waiting the attempt * 1 second between attempts:
  Say "Knock {the attempt}.".
  If the attempt is 2, fail because of a jam.
  Fail because "nobody came".
If that fails because of a jam, without trying again:
  Say "The door is jammed.".
If that fails:
  Say "Nobody is in.".
Stop "the lullaby".
```

It prints:

```console
Nib is a thief now.
That would break a rule: "A goblin's loot is never more than 10."
Smaug has 13 and Nib has 7.
Knock 1.
Knock 2.
The door is jammed.
```

What the losers of a race changed is dropped, but what stopped work did stays. [Time, and doing things at once](docs/SYNTAX.md#12-time-and-doing-things-at-once) has the details.

**Trying before doing.** `Suppose:` carries out its block and puts everything back. `Consider these possibilities:` tries several plans from the same beginning, and the next sentence carries out one of them. `Do as a step called "the grab":` really happens, and `Undo "the grab".` takes back that step alone. A verb that says `This verb may be rewritten.` can be [replaced on evidence](docs/SYNTAX.md#replay-past-calls-before-installing-a-revision): `Install bikes first only when, replaying the last 1,000 calls:` makes the past calls again with both versions, and installs the new one only if your conditions hold. A model's draft can be held to conditions in the same way, with `Propose until accepted` and `Accept when:`.

**What may decide what.** A private value can't reach a model, the web or a file, and a program where it could is refused before it runs. An opinion from a judge and an imagined value are followed in the same way. A rule can name what must have no part in a decision:

```english
An applicant has a nickname (text) and a private income (money).
A loan has an amount (money).
A loan can be approved.
There is an applicant called Alice whose nickname is "Al" and whose income is $900.
There is a loan called Home whose amount is $50.
Whether a loan is approved may never depend on the applicant's nickname, an imagined outcome or an unconfirmed opinion.
If Alice's income is more than $500, say "Alice can be asked in.".
```

Add `If Alice's nickname is "Al", now Home is approved.` and the program is refused: `Whether a loan is approved depends on the applicant's nickname, which it "may never depend on"`. The message names the line.

**Changing a program while it runs.** Verbs, reactions, `Keep` sentences and the properties of a kind [can be upgraded](docs/SYNTAX.md#upgrading-reactions-properties-and-chapters-while-the-program-runs) without stopping, and the things that exist change with them. `Replace the fares chapter with "late_fares.english".` in [`examples/candle_rock.english`](examples/candle_rock.english) swaps a whole chapter, or nothing at all if the new one would break a rule.

**One program, several places.** `A catalog lives on the server.` and `On the server:` say where things are kept and where sentences run. A crossing has to say what happens in `a network outage`, and `may never leave` keeps a value at home. The compiler builds [one part for each place](docs/SYNTAX.md#run-one-program-in-several-places), holding only the sentences that place needs:

```bash
python -m englishscript examples/auction.english --build-places built
```

**Asking the program.** These work on any program file:

```bash
python -m englishscript examples/goblin_heist.english --ask "Why is Pock's loot 4?"
python -m englishscript examples/goblin_heist.english --describe
python -m englishscript debug examples/goblin_heist.english
python -m englishscript rename examples/goblin_heist.english pinch lift
```

The first answers with the lines that made the value what it is:

```console
Pock's loot is 4.
  Line 19, "Add the coins to the goblin's loot.", raised it 3 times, in "Repeat 3 times, pinch 1 for Pock" (line 51):
    0 to 1, 1 to 2, 2 to 3.
  3 to 4: line 19, "Add the coins to the goblin's loot.", in "For each goblin among Nib and Pock, pinch 1 for the goblin" (line 70).
```

`--describe` lists the kinds, rules and verbs, and every word the program defines with what each verb changes. `debug` steps through a recorded run. `rename` prints the changed program, or writes it with `--write`.

### Bound model work and review revisions

A thinking profile sets per-block limits on model calls and generated tokens, with an optional time limit and effort level. Nested profiles all apply, and each use of `With` starts a fresh budget. The configured model listener must declare its maximum reply size and report actual usage for these limits to be enforced. A budget does not establish that a model's answer is correct. [Profile syntax and limits](docs/SYNTAX.md#limit-a-group-of-model-calls).

```english
Quick consideration is a thinking profile with:
  at most 2 model calls.
  at most 100 generated tokens.
  within 5 seconds.
  effort low.

With quick consideration:
  Ask the model "Summarize the delivery delay." and let response (text) be the reply.
```

The [revision lab example](examples/revision_lab.english) shows a different boundary: a verb states its promises, a revision is installed only if it is proved to keep them, and `Restore ... to revision 1` returns to the original. [The revision reference](docs/SYNTAX.md#verify-and-install-a-procedure-revision-141) says what can be proved.

The four-system model connects exact rules with AI and proof. System 0 applies typed rules, permissions and state changes. System 1 can judge a label with explicit confidence and margin thresholds:

```english
A sentiment is one of positive, neutral or negative.
Let note be "The parcel arrived late, and the charge was wrong.".
Recognize the sentiment of note with at least 65% confidence and a margin of at least 10% and let mood be the result.
If mood is nothing:
  Say "Ask a person to review the note.".
Otherwise:
  Say "The sentiment is {mood}.".
```

The result remains a judge's opinion. System 2 can propose typed text or an extraction with source evidence. A verified calculation can state input bounds and a result promise:

```english
Ask the model for a verified calculation (money) called loyalty cut for "tiered loyalty discount":
  Inputs:
    The subtotal (money, at least $0).
    The years (number, between 0 and 50).
  In every case, the answer is between $0 and 25% of the subtotal.

Let saved be loyalty cut with subtotal as $600 and years as 5.
```

System 0 checks the model's candidate against the declared shape and promise. System 3 can prove only propositions expressible in its supported logic and under the stated assumptions. Examples check particular runs. The prover reports when it cannot establish a promise. See [Four systems](https://monstercameron.github.io/EnglishScript/systems.html), [proof examples](https://monstercameron.github.io/EnglishScript/proofs.html), and the project book's [scope guide](apps/red-syntax/README.md#one-assertion-five-scopes).

## The site

| | |
|---|---|
| **[The treatise](https://monstercameron.github.io/EnglishScript/)** | The argument for the language, with examples that run where they stand, and a chapter on agents and what a program means. |
| **[The playground](https://monstercameron.github.io/EnglishScript/playground.html)** | An editor that marks your program as a teacher would, with corrections you can accept, thirty-three examples (including a self-hosted mini expression compiler, 4-system provable guardrails, value records, maps, sets, tagged unions, dates, reusable components, and Pyodide async), and a list of how to say things. |
| **[Demos & new syntax](https://monstercameron.github.io/EnglishScript/demos.html)** | Public runnable walkthrough of records, recursive tagged unions, returning verbs, typed maps and sets, dates, cleanup, JSON, chapter aliases, components, keyed lists, and debounced async. The hosted examples may lag this development checkout. |
| **[Support desk](https://monstercameron.github.io/EnglishScript/support.html)** | A customer service desk for a shop, in about 4,300 lines of EnglishScript. A judge sorts the complaints, a model writes the replies, exact rules decide the money, and those rules are proved. Each case shows who decided each step and the English sentence that did it. You can change a refund rule and see which cases would end another way, or write a letter that fools the AI to see how little it gets. The answers of the judge and the model are recorded, so nothing is sent anywhere. Source: [`apps/support`](apps/support/README.md). |
| **[Async & components app](https://monstercameron.github.io/EnglishScript/async_demo.html)** | A standalone single-HTML Pyodide WebAssembly app demonstrating debounced search with automatic cancellation, live browser fetch (`pyfetch`), background clock ticks, dates, tagged unions, and encapsulated keyed components. |
| **[EnglishScript Studio](https://monstercameron.github.io/EnglishScript/studio.html)** | A standalone single-HTML web application written entirely in EnglishScript — markup, palettes, looks, hash routing, dialogs, and System 3 proofs. |
| **[A page](https://monstercameron.github.io/EnglishScript/todo.html)** | A to-do list for the web written in EnglishScript, as a book of four chapters, with its files and the things behind the page shown beside it. |
| **[Pokémon Red through Brock](https://monstercameron.github.io/EnglishScript/red/)** | Play the campaign in your browser, from Pallet Town to the Boulder Badge. |
| **[Four systems](https://monstercameron.github.io/EnglishScript/systems.html)** | Exact sentences (System 0), a model that judges in the manner of TypeSafe's Jev (System 1), a model that writes (System 2), and compile-time promises (System 3): which work belongs to which, how one program abstracts across multiple dimensions for different roles, and ten runnable examples from a single rule to a proved guardrail. |
| **[Proofs](https://monstercameron.github.io/EnglishScript/proofs.html)** | Passing and failing proof demos checked live by the compiler, from simple value guards to Judge guardrails, aliasing, hidden reactions, and Euclid's loop invariants, with exact counterexamples and `--prove` ledgers. |
| **[The opposition](https://monstercameron.github.io/EnglishScript/opposition.html)** | Seventy years of programming in English, from FLOW-MATIC to Inform 7, and the new languages that ask a model: what each did with a sentence that could mean two things, and what EnglishScript should borrow or fear. |
| **[FizzBuzz, every way](https://monstercameron.github.io/EnglishScript/fizzbuzz.html)** | FizzBuzz in EnglishScript, kept beside FizzBuzz in each rival, from COBOL and AppleScript to Inform 7 and the languages that ask a model. Each sample says how far it was checked. |
| **[Compared](https://monstercameron.github.io/EnglishScript/compare.html)** | The same programs in JavaScript and in Java, and where the three part company. |
| **[The grammar](https://monstercameron.github.io/EnglishScript/reference.html)** | Every sentence the compiler accepts. Its examples run in the page, and the test suite runs them too. |
| **[The machinery](https://monstercameron.github.io/EnglishScript/how.html)** | How a compiler written in Python runs in a browser, and what that costs. |
| **[Risks and open questions](https://monstercameron.github.io/EnglishScript/concerns.html)** | Forty-two concerns about the design, each measured against the compiler and given a verdict. |
| **[The page library](https://monstercameron.github.io/EnglishScript/page.html)**, **[Web apps](https://monstercameron.github.io/EnglishScript/web.html)** and **[In an editor](https://monstercameron.github.io/EnglishScript/editors.html)** | How to write a web page, style it and publish it, and how to use the language server. |
| **[Building an executable](https://monstercameron.github.io/EnglishScript/native.html)** | How to turn a program into one file that runs without Python, and what is refused. |
| **[Other languages](https://monstercameron.github.io/EnglishScript/languages.html)** | Programs written in Spanish, and translating them to English and back. |
| **[The proof guide](https://monstercameron.github.io/EnglishScript/proofs-spec.html)** and **[Research](https://monstercameron.github.io/EnglishScript/research.html)** | What the prover can and can't settle, and the work this design draws on. |
| **[The reader study](https://monstercameron.github.io/EnglishScript/study/)** | Twenty minutes of reading and changing short programs. It measures whether people who don't know EnglishScript can do it. [How it works and what is known so far](https://monstercameron.github.io/EnglishScript/reader-study.html). |

The site is dressed as a printed English book: blackletter, the Fell types and Garamond.

## Run it on your own computer

**Pokémon Red through Brock** is a playable EnglishScript campaign. Name your trainer and rival, pick a starter at Oak’s lab, deliver the parcel from Viridian City, and take the forest route to Pewter Gym. Defeating Brock awards the Boulder Badge, prize money and TM34. EnglishScript chapters implement the story, map collisions, battle turns, party, item bag, procedural artwork, and musical score. The browser hosts a 160×144 canvas and a Pyodide worker. [Campaign entry point](docs/red/main.english)

Play the campaign on the [project site](https://monstercameron.github.io/EnglishScript/red/), or run `python tools/serve_red.py --port 8769` from the repository root for the local service. The first load downloads Pyodide. Use the arrow keys to walk, Z to interact, X to back out and Enter to open the field menu. Your progress resumes in the same browser. Choose **Watch the badge run** for a controller replay through Brock. The source tabs below the handheld show the chapters that drive it. [Open the local game](http://127.0.0.1:8769/red/)

Face a character and press **Talk** in the sidebar or **Shift** on the keyboard to speak to them. On the project site the replies are local. The local service can ask live models instead, with keys entered under **Companion replies → API keys** or set as `JEV_API_KEY` (or `TYPESAFE_API_KEY`) and `OPENAI_API_KEY` in its environment. Entered keys stay in the server's memory for up to one hour.

Run `python -m unittest tests.test_red_campaign` for the controller replay and `python tools/build_site.py` after changing chapter imports. The map layouts draw on the [Pokémon Red disassembly](https://github.com/pret/pokered). The art, battle mechanics, timing and sound still differ from the Game Boy original.

**Boulder Badge Field Lab** is the earlier calibration room. It tests movement and pixel updates during a recorded asynchronous model request. [Play the Field Lab](https://monstercameron.github.io/EnglishScript/boulder/) · [Read the benchmark plan](apps/boulder/EnglishScript%20-%20The%20Boulder%20Badge%20benchmark%20plan.md)

**[Maintenance Desk](apps/maintenance/README.md)** is a complete application written in EnglishScript. It takes a facilities inbox, gets a trade and urgency from System 1, asks System 2 for handoffs and second opinions, and applies System 0 budget and crew limits to produce a shift plan. Its Windows launcher includes a replayable six-ticket demo.

```bash
python -m englishscript
```

That is a guided tour: a program about dragons, what it says, how the compiler read it, and eleven sentences it refuses. To run a program of your own:

```bash
python -m englishscript examples/invoices.english
```

`--help` lists the main commands by task, `help "what you want to do"` finds one, and `help --all` lists every flag. An option that starts with `--` asks about the program file before it, as in `examples/invoices.english --prove`. A place in a file is `LINE` or `LINE:COLUMN`. Add `--json` to a report to get it as data. The exit status of a check is 0 when nothing is wrong, 1 when the answer is no or it couldn't be done, 2 when the command wasn't understood, 3 when something isn't settled either way, and 4 when a person has to decide.

| Option | What it does |
|---|---|
| `--version` | Prints the parser version in this checkout. The syntax-header ceiling can move during development. |
| `--pin` | Prints the content pin of a chapter file, for `Use the <name> chapter (pinned "sha256:...").` |
| `--outline` | Lists the program's chapters, sections, imports, actions and relationships as JSON without running it. |
| `--context NAME [--direction forward\|reverse\|both] [--depth N] [--since FILE] [--json]` | Says what a declaration reads, changes, calls and sets off, and what can do the same to it, without running anything. It says when the answer is incomplete. See [docs/EDITORS.md](docs/EDITORS.md#what-a-change-reaches). |
| `--` | Passes the remaining command-line arguments to `the command line arguments` in `Use the system library.`. |
| `--explain` | Shows how each sentence was read, and runs nothing. |
| `--check` | Compiles only. |
| `--connect SOURCE TARGET [--adapter FILE] [--choice SENTENCE] [--json]` | Compares pairs of operations with matching parameter types and positions. It checks whether the sender's guarantees meet the receiver's requirements and can show input values that fail. A match says nothing about shared intent or permission to act. With `--adapter`, writes a proved chapter that joins the two programs. |
| `--simplify FILE [--json]` | Suggests shorter numeric expressions for self-contained files, and calculations or closed policies without unused `Let` values, repeated checks or unreachable branches. Each suggestion needs a symbolic equivalence check. The command leaves the file untouched. |
| `--diff OLD NEW --baseline-pin sha256:…` | Checks the earlier program and its chapters against the supplied digest before comparing behavior. A changed or inconclusive result exits with a nonzero status. |
| `--check-amendment CURRENT PROPOSED` | Checks whether the proposed constitution preserves supported rules, including those from imported chapters. |
| `--describe --role KIND` | Lists operations available to a role and shows public conditions without disclosing private details. Add `--ask "What may a customer do?"` to ask one question. |
| `--decision NAME` | Prints an HTML page about one verb: its steps, limits, checks, reactions and failures, each with its line. |
| `--certificate` | Prints what the program guarantees, sorted into proved, proved under an assumption, and only tested or judged. |
| `--questions` | Lists what the program leaves open, such as a subtraction nobody checked, and gives each [undecided question](docs/SYNTAX.md) a case where the answer changes the result, when it finds one. |
| `--missing-guarantees` | For each verb that changes something, asks what has not been said about it and prints the sentence that would settle it. See [docs/REPORTS.md](docs/REPORTS.md). |
| `--unprotected-state` | Lists the properties and variables that change and that no rule speaks for, with who can change them. |
| `--suggest-invariants` | Proposes `never` rules, and reports one as holding only when the prover proves it. For a promise that a loop leaves unproved, it also gives the `Each time round` sentences that settle it. See [docs/REPORTS.md](docs/REPORTS.md). |
| `--semantic-coverage` | Shows, for every action and piece of changing state, what has been said about it and whether that was proved. |
| `NEW --prove-changes-only OLD` | Proves the new version and says which guarantees the change could affect, why, and which got worse or are gone. |
| `--challenge` | Looks for a series of actions that breaks a promise. |
| `--why LINE` and `--what-if-removed LINE` | Say why a line is there, and what would change without it. |
| `--describe [--json]` | Lists what the program can do and every word it defines, and runs nothing. |
| `--ask "Why is Ada's balance not 15?"` | Runs the program once and says what made a value or an adjective what it is. |
| `--report-perf` | Says how each loop runs, what slows it and what to change. |
| `--synthesize FILE --target VERB` | Checks proposed steps for a verb that so far only has promises. The steps come from `--candidate FILE` or from a model with `--model SPEC`. |
| `--eval --model SPEC` | Tests taught concepts against the cases kept back for that. |
| `native FILE -o PROGRAM` | Builds an executable that needs no Python. See [docs/NATIVE.md](docs/NATIVE.md). |
| `migrate UPGRADES DATA --to VERSION --output FILE` | Applies checked upgrades to a JSON file of records and writes a new file. |
| `--build-app`, `--build-static`, `--build-web`, `--build-hybrid`, `--build-places` | Build a web page or site, or one program for each place that a program runs in. See [docs/WEB.md](docs/WEB.md). |
| `--language en` or `--language es` | Reads the shared English and Spanish subset. Add `--glossary FILE.json` for project names or `--translate-to en` or `--translate-to es` to print a checked translation without running the program. |
| `debug FILE [--example NAME]` | Records one run, as `--test` does it, and steps through it by sentence: into and out of verbs and reactions, forwards and back, with what changed, what was put back and what was only imagined. Private values stay hidden. |
| `targets FILE [--for NAMES]` | Says whether the source fits the interpreter, native C11 and LLVM, a web app or a static site, and which sentences stop it. Builds and runs nothing. |
| `reduce FILE --output FOLDER` | Finds a small program that still fails the same way, and writes it to a new folder with a map to the original lines. `--crash` reduces a crash of the compiler, and `--prints TEXT` a wrong line of output. Runs offline and changes no original file. |
| `causes FILE [--event N] [--json]` | Runs a self-contained program and reports observed links between a change and the reactions it triggered. Omits state values. |
| `check-upgrade CURRENT CANDIDATE --reaction N [--pin DIGEST] [--json]` | Checks a proposed change to one reaction body in isolation. Shows both chapter pins and the changed lines. Leaves files and live programs alone. |
| `--revision-ledger PATH` | Saves verified verb changes between runs. Read the [ledger settings](docs/SYNTAX.md) before relying on a file supplied by someone else. |
| `improve ORIGINAL CANDIDATE --spec SPEC.json` | Checks and measures a proposed replacement for a pure calculation, including one with `If` branches, comparisons, text or choice answers, and helper calculations. Both versions must give the same answer for every allowed input. To apply it, repeat the command with `--accept` and the review digest. The command rechecks the sources and specification before writing. |
| `--lint` | Lists every problem at once, with advice and warnings, and runs nothing. The exit status is 1 if there is an error. |
| `--lint --json` | The same, as data, for an editor or an agent. `--check --json` and `--prove --json` give problems in the same shape, and `[]` when nothing is wrong. |
| `rename FILE OLD NEW [--write]` | Renames a word wherever it is used, or says why not. |
| `--test` | Carries the program out with nothing said, asked or written, and reports every `For example`, going on past one that does not hold. |
| `--prove` | Checks every promise (`In every case`, `works only when`, `By the end`, `Each time round`) and every `never`/`always` rule before running, and prints a ledger of what held, failed or could not be told. A rule it can't settle is listed as `CAN'T TELL for every change` and is still checked while the program runs. |
| `--prove --write-case FILE` | Also writes the first failing case to `FILE` (a replayable JSON transcript for `Judge` failures, or plain-English case notes for verb and value failures). |
| `--prove --write-cases FILE` | Also writes every failed or undecided promise to `FILE`, with typed inputs that can be run again. |
| `--recheck-cases FILE [--json \| --as-examples]` | Runs those cases against the program as it is now and says which still fail. `--as-examples` prints them as examples to review and keep. |
| `review FILE [--answer ID=CHOICE] [--json]` | Asks each thing the program leaves open as a choice on a small case, and keeps [the answers](docs/REPORTS.md#reviewing-what-was-left-unsaid) as drafts until a person adds them to the program. |
| `check-tests FILE [--limit N] [--json]` | Makes small mistakes in a copy held in memory and says which ones the promises and examples notice. Changes no file. |
| `try-verb FILE --verb NAME --inputs FILE [--json]` | Tries one verb or worked-out value on typed inputs without running the program. `--draft ROW` previews a row as an example to keep. |
| `--trace` | Says each sentence as it is carried out, indented by depth, and what set off each reaction. |
| `--write-referrals FILE` | After a run, writes as JSON each case an [undecided question](docs/SYNTAX.md) sent to `Until decided`, and why. |

The [calculation and grammar examples](docs/SYNTAX.md#1813-measured-calculations-and-text-grammars) cover measured inputs, approximate slopes and structured text. The [decision examples](docs/SYNTAX.md#1814-policies-and-decisions) show how to vary a policy, compare conflicting reports and decide whether a question is worth its cost.

### Propose patterns from a trace

`--mine-specs` reads strict JSONL records with exactly three fields: a string or integer `cycle`, a non-empty `event`, and a `state` object whose values are finite numbers. Field names are simple identifiers. For example, `warehouse.jsonl` can contain:

```jsonl
{"cycle":"R1","event":"ordered","state":{"demand":2,"replenished":3}}
{"cycle":"R1","event":"shipped","state":{"demand":2,"replenished":3}}
{"cycle":"R2","event":"ordered","state":{"demand":4,"replenished":4}}
{"cycle":"R2","event":"shipped","state":{"demand":4,"replenished":4}}
{"cycle":"R3","event":"ordered","state":{"demand":1,"replenished":2}}
{"cycle":"R3","event":"shipped","state":{"demand":1,"replenished":2}}
```

Run `python -m englishscript --mine-specs warehouse.jsonl --min-support 3 --json` to propose fixed-template patterns such as `demand <= replenished` and `"ordered" precedes "shipped"`. In a trace that records them, it can also propose sums such as `opening + received == closing`. A proposal requires 100% support among its observed rows or eligible cycles; it remains an empirical candidate, never a promise or an installed rule.

Add `--against warehouse.english` to check numeric candidates against matching top-level variables. For assignments, questions and `If` branches, the prover checks a candidate after each assignment that can affect it. For other programs the report states when only the final state was checked. An observed pattern is a suggestion. It cannot prove event order or behavior outside the checked states.

Add `--draft proposal.english` to write what was found to a new file for a person to review. The file passes `--check`, but nothing in it is in force until someone moves it into a program. An existing file is never replaced.

Project commands read the fixed-English `project.english` manifest and accept a project folder or manifest path. For example, `python -m englishscript check apps/red-syntax`, `python -m englishscript outline apps/red-syntax`, and `python -m englishscript test apps/red-syntax` check, inspect, or run the declared test program. `install` creates a dependency lock when absent and checks it when present; `update` refreshes it. `build` creates a project bundle. These are project subcommands, not flags for an arbitrary `.english` file. See `python -m englishscript --help` for the current public project-command list.

A source file can pin a compatible syntax with a first line such as `EnglishScript 1.41.`

From Python, `englishscript.compile_file(path).run()` runs a program and `englishscript.lint(source)` gives its problems as a list.

**In an editor.** `python -m englishscript language-server` marks a program as you write it, offers each certain correction, explains a sentence when you hover over it, completes names and sentence forms, and renames. `python -m englishscript rename` does the same from the command line. Both refuse a rename that would give the compiler a new complaint. [docs/EDITORS.md](docs/EDITORS.md) has the details and what has not been tried.

## What a program can say

The full reference is [docs/SYNTAX.md](docs/SYNTAX.md). In brief:

A group can be narrowed where it is named: `the first 3 of all goblins`, `goblins except Nib`, `the scores except 0`, and `For each goblin among Nib and Pock:` for a few by name. A kind can be given more properties with `also has`; plural properties take `some`, as in `A fighter also has some moves (list of text).` After all of its properties come their defaults, as in `A fighter starts with a level of 1 and a status of ready.` A fact table can name several keys (`The matchups give a multiplier (number) for an attacking type (type) against a defending type (type):`), and a lookup that must exist can say `or else fail because ...`. Choice words can be shared by several choice sets, and adjectives can take roles: `A fighter is protected from an effect (effect) when ...`.

Text patterns describe and find structure without a letter-by-letter loop: `A date looks like a day, "/", a month, "/" and a year.`, `the date in the line`, and `the line with each date replaced by "today"`. `Depending on` and `Choose the answer by` can branch on several values, ranges and patterns. A named problem kind lets a program recover from one particular failure with `If that fails because of ...`.

Programs can ask for multi-line text with `these lines:`, wait with `Wait for 2 seconds.`, or do several things at once with `At the same time`, `Meanwhile`, `Whichever succeeds first` and `Try within` or `Try while`, in Python and in the browser. Values may be checked and read as another type with `can be read as`, `as money` or `as text`; `Stop at this card.` leaves just the loop over cards. Small improvements include `rounded down`, `the letters of`, `between`, `clamped between`, `Say a blank line.`, and multi-word verbs such as `To type the rival nickname:`. The canvas library names its shades (`as black`), lets a program place the pen (`Move the pen to`) and draw a picture by row (`Draw the row`).

For whole web applications there are typed maps and sets, tagged unions, calendar dates, sorting and statistics, JSON, components with their own private parts, lists that follow the things they show, and handlers that wait for stillness and stop an earlier run. The table below gives a form for each. See [docs/SYNTAX.md](docs/SYNTAX.md) (§16), [docs/WEB.md](docs/WEB.md) (§5), and [live demos](https://monstercameron.github.io/EnglishScript/demos.html).

<details>
<summary><b>The sentence forms</b></summary>

| Purpose | Form |
|---|---|
| Describe a kind | `A dragon has an age (number) and a lair (text).`, and with a plural of its own, `A person (plural people) has an age (number).` |
| Define an adjective | `A dragon is ancient when its age is at least 500.` |
| Store an adjective | `A task can be done.` then `Now the task is done.` |
| Define a worked-out property | `The tax of a dragon is 10% of its hoard.` |
| State a rule | `A knight's purse is never less than $0.` |
| Make a thing | `There is a dragon called Smaug whose age is 771.` |
| Make, find and remove things while running | `There is a new task called the title whose position is 1.`, `Let the chick be a new dragon whose age is 0.`, `the dragon called "Smaug"`, `Remove the task.` |
| Teach a verb | `To send a knight against a dragon:`, and the same word in another shape, `To send a sum (money) to a knight:` |
| Use a verb | `Send Gawain against Smaug.` |
| Variables | `Let the total be 0.` then `Set`, `Add ... to`, `Subtract ... from`, `Multiply ... by`, `Divide ... by` |
| Fixed variables | `Let the tax rate always be 10%.` |
| Values that may be missing | `a mount (horse, if any)`, `nothing`, `If Wat has a mount:`, `Wat's mount's speed or else 0` |
| Work out a value | `To work out the bounty (money) for a dragon:` with `The answer is ...`, used as `the bounty for Smaug` |
| Leave early | `Stop.`, `Stop repeating.`, `Skip this treasure.`, `End the program.` |
| Say | `Say "{its name} is {its age}."` |
| Ask | `Ask "Age?" and let the age (number) be the reply.` |
| Files | `the text of the file "notes.txt"`, `the lines of the file ...`, `Write ... to the file ...`, `Add ... to the file ...` |
| Text | `the length of`, `in upper case`, `the first 3 letters of`, `the words of`, `as a number`, `contains`, `starts with`, `comes before`; `""` and `{new line}` inside quotes |
| Yes or no | `Let done (yes or no) be no.`, `whether Smaug is ancient`, `If done is yes:` |
| Branch | `If ...:`, `Otherwise if ...:`, `Otherwise:` |
| Compare | `is`, `is not`, `is less than`, `is more than`, `is at least`, `is at most`, `is divisible by` |
| Loop | `For each poor dragon:`, `For each rival in dragons:`, `For each word in the words of the line:`, `Repeat 3 times:`, `While ...:` |
| Count and add up | `the number of ancient dragons`, `the total worth of Smaug's treasures`, `the number of items in the words` |
| Lists | `Let the scores be a list of 3, 8 and 5.`, `an empty list of numbers`, `Add 10 to the scores.`, `item 2 of the scores`, `Set item 2 of the scores to 9.`, `the total of the scores`, `the scores in order`, `schedule in order of due`, `the label of each item in schedule`, `the smallest of scores or else 0`, `the names joined with ", "`, `If 10 is in the scores:`, and as a property, `a shelf (list of treasures)` |
| Maps & sets | `an empty map from text to number`, `Set the entry for "lantern" in stock to 5.`, `the entry for "lantern" in stock or else 0`, `the keys of stock`, `a set of "a", "b"`, `Add "c" to tags.` |
| Dates | `the date "2026-03-01"`, `today`, `14 days after kickoff`, `3 days before launch`, `the days from kickoff to launch`, `the weekday of kickoff`, `If freeze comes before launch:` |
| Tagged unions | `A loadstate is one of:` then `ready with a count (number).`, `ready whose count is 4`, narrowed automatically in `Depending on state:` |
| Inline conditional & JSON | `"yes" if n is more than 0, otherwise "no"`, `x clamped between 0 and 100`, `the json of stock`, `encoded from json as (map from text to number)` |
| Components & keyed lists | `Inside each taskrow:` (private DOM children, `Keep`, `Whenever`), `Keep a taskrow, dressed as Card, for each open task in order of priority:` |
| Async & web fetch | `Wait for 120 milliseconds.`, `Whenever Query is changed, after 250 milliseconds of stillness, stopping any earlier run:`, `Meanwhile:` with `Every 500 milliseconds until the rounds is 3:`, `Ask the web for "status.json" and let the report (status) be the reply.` |
| Arithmetic | `the remainder of 17 divided by 5`, `17 rounded up to the nearest 5`, `2 raised to the power of 10`, `the square root of 81`, `the larger of $5 and $8`, `the absolute value of -4` |
| A fixed set of choices | `A mood is one of sleepy, grumpy or content.` then `a mood (mood)` |
| Recover from a problem | `Try:` then `If that fails:` with `the problem`, and `Either way:` for what must be done in any case; `Fail because "..."`, `Fail again.`; `If the problem is a broken rule:` |
| Ask a model | `Ask the model "In one line, what does the customer want?" about the letter and let the gist (text) be the reply.` |
| Ask a model to judge | `Judge "Which team should handle this?" about the letter and let the pick (team) be the verdict and the sureness (percent) be the likelihood.` |
| React to a change | `Whenever a knight becomes broke:`, `Whenever Adder becomes pressed:`, `Whenever a card becomes not ticked:`, and once when a turn is over, `Whenever everything has settled:` |
| Keep something true | `Keep Tally's wording as "{the number of open cards} left".`, `Keep each card's order as the standing of the card.`, `Keep each card hidden when the card is ticked.` |
| Use a library | `Use the vulkan library.`, `Use the page library.` |
| Use another file | `Use the calendar chapter.`, `Use the billing chapter as billing.`, `Use the calendar chapter of the almanac book.`, and in the chapter, `This chapter shares only leapness and weekday.` |
| Test | `For example, the hoard of Smaug is $12,000.` |
| Rules about the past | `A patient's chart version may never decrease.`, `Once an order is shipped, it may never become cancelled.`, `An order may never become shipped before it is paid.` |
| Relations between things | `A junior (clinician) reports to a senior (clinician) when:`, used as `If Ana reports to Lin:` |
| A value for each item | `the list of n * 2 for each n in the numbers where n is more than 4`, also `the set of`, `the total of` and `the product of` |
| Values worked out before running | `Let the squares (list of numbers) always be worked out before running:` |
| Search for an answer | `Find whole numbers x and y at least 0 where:`, with `Maximize`, `Minimize`, `Prefer:` and `If none exists:` |
| Try something without doing it | `Suppose:`, `Consider these possibilities:` |
| Undo a step | `Do as a step called "new chart":`, then `Undo "new chart".` |
| Give values one at a time | `To count the evens up to a limit (number), giving each (number):` with `Give the next value n.` |
| Domains and intervals (needs the header `EnglishScript 1.35.` or later) | `A probability belongs to [0, 1].`, `A quantity is ℕ₀.` |
| Another language | `Este programa está escrito en español.` as the first line |
| Promise | `In every case, ...`, `This verb works only when ...`, `This verb changes only ...` (or `This verb changes nothing.`), `By the end, ...`, `Each time round, ...` |

</details>

Types are `number`, `money`, `text`, `percent`, `yes or no`, `date`, `time`, measures whose units the program describes (`A kilometre is 1,000 metres.`), any kind or tagged union you describe, `list of ...`, `map from ... to ...`, and `set of ...`. Comments start with `#`. Layout carries the nesting: one sentence to a line, a colon and an indent for a block.

**Chapters and books.** A program can be split over files. A chapter is a file, a book is a folder of them, chapters can be imported under Go-style aliases (`Use the billing chapter as billing.`), and a chapter says in its first sentence which of its words other files may use.

**Libraries.** A program asks for a library by name, as in `Use the page library.`

| Library | What it adds |
|---|---|
| [`page`](docs/PAGE.md) | Web pages: markup, palettes, looks, components, keyed lists, addresses, and [one-file web apps](docs/WEB.md). |
| `web` | Typed requests to other sites and `fetch` in the browser. |
| `service` | Reads typed requests from a host program and replies to them. |
| `system` | The command line, environment values, folders, file names and checksums. |
| `random` | Seeded, repeatable randomness. |
| `calculus`, `dynamics` and `tensors` | Slopes, integrals, simulations and neural networks. |
| `decisions` | Waiting for a person's decision. |
| `sandbox` | The compiler and prover inside a page. |
| [`vulkan`](docs/VULKAN.md) | Shaded triangles on a real graphics card. |

## Examples

<details>
<summary><b>Programs that show the language at work</b></summary>

| Program | What it shows |
|---|---|
| `examples/helloworld.english` | One sentence. |
| `examples/fizzbuzz.english` | Loops, branches and `is divisible by`. |
| `examples/civilization.english` | Two settlements over 50 generations: proved conservation of food, votes tried out before they are adopted, and a spending limit on model advice. |
| `examples/dragons.english` | Kinds, adjectives, worked-out properties, verbs and rules. The tour uses it. |
| `examples/goblin_heist.english` | The program at the top of this page. |
| `examples/invoices.english` | The same structures in a business setting. |
| `examples/tournament.english` | Values that may be missing, worked-out values, and leaving early. |
| `examples/todo.english` | A to-do list at the command line that saves to a file: asking, files, `Try`, making and removing things. |
| `examples/web_todo.english` | A to-do list for the web, with tags, stars, editing in place, finding, and putting back what was removed. Its work is divided among four chapters of the book in `examples/tasks/`, and what the page shows is kept true by sentences beginning `Keep`. |
| `examples/almanac.english` | A program put together from the chapters of a book: `examples/almanac/` holds a calendar, Roman numerals and the feasts of the year. |
| `examples/night_market.english` | Two evenings at a market, told by five chapters: gusts that set off reactions, a race paid for from an allowance, a reading corrected a day late, a forecast, an undo and a question left for a person. |
| `examples/candle_rock.english` | A lighthouse and its ferry, one evening for each run: the log in `candle_rock.log` carries the oil, the fares and the weather over to the next. It has a chapter in Spanish, a worker that tries again, a chapter replaced while a passenger waits, and a chance counted from the log. Delete the log to start again. |
| `examples/web_candle_rock.english` | The same chapters worked by hand on a page, with the log kept in the browser. |
| `examples/seed_library.english` | A Saturday at a seed library: seed weighed in grams, two ways of judging a jar that nobody has chosen between, and a loan that only a librarian can take back. Its chapters and their checks are in `examples/seed_library/`. |
| `examples/seed_desk.english` | The library's loan book on a server and a tablet that writes in it, built into two programs that talk over HTTP. |
| `examples/auction.english` | An evening of sealed bids. The bids never leave the auction house, only the winning price is read out, and two callers race for the last lot. The till keeps its own total, the porter hears of every lot that is called, and a bidder's address is forgotten on request. It can be built into a program for the telephone and one for the house. |
| `examples/clinic.english` | A clinic's night rota: two ways of covering for a sick nurse are tried before one is carried out, and a change can be taken back only by a nurse who may still make it. It can be built for the front desk and the ward tablet. |
| `examples/tool_shed.english` | A tool library whose rule for late tools changes while it is open, with a notice board in another place. |
| `examples/refund_notice.english` | A notice that states only what the refund decision says: a model may pick the opening from a fixed set, and nothing else. |
| `examples/web_almanac.english` | The same chapters set out as a web page: a menu of years, a table of feasts and a link. |
| `examples/triage.english` | Sorting the post: a model judges which team each letter belongs to and how upset the customer is, and the program decides in three bands. It replays recorded answers with `--model replay:examples/triage_answers.txt`, and with no model it keeps every letter for a person. |
| `examples/web_counters.english` | Three counters on one page, built by one verb: how to make several of something, and keep what a program is about apart from how it is shown. |
| `examples/state_machine.english` | Typed maps, sets, tagged unions with exhaustive flow narrowing, catchless `Try:`/`Either way:` cleanup, inline conditionals, and JSON round-tripping. |
| `examples/release_calendar.english` | Exact calendar dates, date arithmetic, sorting things by property, projection, and list statistics. |
| `examples/web_components.english` | Encapsulated `Inside each` UI components with private state and declarative `Keep a ... for each` keyed list reconciliation. |
| `examples/web_async_demo.english` | Live Pyodide async web app: debounced search with cancellation, browser `fetch`, background clock ticks, dates, tagged unions, and keyed components. |
| `examples/web_studio.english` | Single-HTML EnglishScript web app with palettes, looks, hash routing, dialogs, and live System 3 proofs. |
| `examples/web_harbour.english` | Run a small harbour with a tide: a policy that decides who may moor, a harbour master who looks three hours ahead, a recursive relation for which berth lies behind which, a life cycle for each ship, fact tables, a drawn scene that follows dark mode, and a clock that can run by itself. |
| `examples/web_skylark.english` | Launch a model rocket: a policy that may refuse the launch, a prediction by looking ahead, a flight in small steps of time, a drawn scene and a flight log. |
| `apps/support/desk.english` | A support desk: a judge with three bands of confidence, a second opinion, facts read from a letter with the words that support them, a review panel, automations in plain words, a suggested next step found with `Look ahead`, forecasts with `Imagine`, a refund policy, a signature that works once, undo, proved money rules, a panel that shows the sentence behind each step, and a workflow in English that the page rewrites, rehearses and proves. See [its README](apps/support/README.md). |
| `examples/web_basecamp.english` | Pack a bag for a walk: restricted types, a pattern for what you type, kinds of problem, a component for each thing, undo, a solver that plans the food, and a walk that goes on by itself. |
| `examples/triangle.english` | A shaded triangle drawn in characters, following the steps of a Vulkan program without a graphics card. |
| `examples/gpu_triangle.english` | The same triangle on a real graphics card, through the Vulkan API. |
| `examples/four_systems.english` | A claim handled by exact rules, a judge, a model and a proof in one file. |
| `examples/revision_lab.english` | Two proved rewrites of a verb while the program runs, and a return to the first version. |
| `examples/mini_compiler.english` | A small compiler for arithmetic, written in EnglishScript. |
| `examples/showcase_1_0.english` | Named value types, privacy, retries, several currencies, randomness and proofs. |
| `examples/tienda_es.english` and `examples/gremio_es.english` | Programs in Spanish. `tienda_en` and `gremio_en` are the same programs in English. |
| `examples/sha256.english` | SHA-256 from first principles, using only whole numbers, halving and `is divisible by`. It agrees with other implementations. |

</details>

<details>
<summary><b>Smaller programs, each about one piece of arithmetic or one classic method</b></summary>

| Program | What it shows |
|---|---|
| `examples/primes.english` | Testing for primes, listing them, factoring, and perfect numbers. |
| `examples/euclid.english` | The greatest common measure two ways, and fractions in lowest terms. |
| `examples/fibonacci.english` | A loop, a definition that uses itself, and a number of twenty-one digits. |
| `examples/roots.english` | Square roots by Heron's method and by halving, and pi by Machin's formula, in exact fractions. |
| `examples/sorting.english` | A row of things sorted by swapping neighbours, then searched by halving. |
| `examples/hanoi.english` | The Tower of Hanoi: a verb that uses itself. |
| `examples/collatz.english` | `While`, `Skip this round.` and `Stop repeating.` |
| `examples/caesar.english` | A cipher, a palindrome test and counting words: text taken apart a letter at a time. |
| `examples/roman.english` | Roman numerals, both ways, with a table made of things. |
| `examples/bank.english` | Money, percentages, a rule that is never broken, and `Try`. |
| `examples/life.english` | Conway's Game of Life on forty-nine cells, each a thing. |

</details>

## Scope and limits

- **EnglishScript is controlled English.** Each sentence must match a declared language form. `Use structured English.` adds fixed front-end patterns, not arbitrary paraphrases.
- **Model features need a provider.** A `Recognize` result is a judge's opinion. `Extract` checks evidence against its source. Other model replies need their own declared validation before the program can rely on them.
- **Proofs cover a defined fragment.** System 3 proves stated propositions within the logic it supports and under visible assumptions. An example tests one execution. Neither discovers missing requirements.
- **Native builds cover part of the language.** `python -m englishscript native program.english -o program` builds one executable that needs no Python. It takes things, rules, verbs, `Try`, `Whenever`, `Keep`, waiting and libraries written in English. It refuses models, judges, web pages, files, the web, work with a name, undoing a named step and live upgrades, and names the first sentence it can't translate. See [docs/NATIVE.md](docs/NATIVE.md).
- **Physical units carry their dimensions.** Declare `A speed is length per time.` and the compiler can check a calculation in kilometres per hour. It rejects an attempt to add a distance to a time. See the [worked example](docs/SYNTAX.md#188-integrated-examples-from-development-milestones-120136).
- **Plurals follow a rule.** An irregular form must be declared, as in `A child (plural children) has ...`.
- **No general external package registry.** A project can use the built-in libraries and libraries in its own folder.
- **Whether people read it well is not yet known.** The [reader study](docs/READER_STUDY.md) has answers from models and none from people.

Where the design will strain has been looked at properly. Forty-two concerns were measured against the compiler one by one, and an adversarial review of the reference found twenty-four more things to settle. The verdicts, the figures and what matters most are in **[docs/CONCERNS.md](docs/CONCERNS.md)**.

## The repository

| Path | What is there |
|---|---|
| `englishscript/` | The compiler: `lexer.py` splits the source into sentences, `compiler.py` reads, checks and compiles each one into a Python function in a single pass, `prover.py` checks promises and rules with exact rational linear arithmetic, `runtime.py` holds what exists while a program runs, `linter.py` reports every problem at once, and `tour.py` is the guided tour. `server.py` and `rename.py` are the editor tools. |
| `englishscript/native/`, `runtime/` | The builder for executables, and the C code that every built program shares. |
| `lean/` | Models of the language in Lean, with proofs about them. |
| `apps/` | Larger programs: the [Maintenance Desk](apps/maintenance/README.md), the [Notification Bouncer](apps/bouncer/README.md), [Grand English](apps/grand-english/README.md) and the [Red campaign project](apps/red-syntax/README.md). |
| `site/` | The website's own source, written in EnglishScript and Markdown. |
| `englishscript/libraries/` | The libraries a program can `Use`. Its `__init__.py` explains how to write one. |
| `examples/` | The example programs. `examples/almanac/` and `examples/tasks/` are books of chapters. |
| `tests/` | The test suite. |
| `docs/` | The reference and the other documents, and the site that GitHub Pages serves. |
| `tools/` | `build_site.py` builds what the site loads, `reader_study.py` runs and scores the reader study, and `research/` holds the scripts behind `docs/CONCERNS.md`. |

```bash
python -m unittest discover -s tests
```

The tests that need a graphics card, Lean, Clang or Zig skip themselves where it is missing.

After changing the compiler, an example or one of the Markdown documents in `docs`, rebuild what the site loads. Tests fail if any of it is out of date.

```bash
python tools/build_site.py
```

To look at the site on your own computer:

```bash
python -m http.server --directory docs
```

## History

This repository began in June 2023 as a notebook that asked GPT-3.5 to translate English sentences into JavaScript. That experiment's files have been removed; they are in the history at commit `90340fd`.

The present compiler takes the opposite approach. It uses no language model, and it refuses what it cannot read in exactly one way. A language model's natural place is in front of it: rewriting loose English into this strict form, with the compiler as the judge of whether the result is unambiguous. For the steps of a single verb that exists: `--synthesize` takes a model's proposal and accepts it only if every promise is proved. Rewriting a whole loose text is not built.

Most of the code here was written by AI models (Claude) under a person's direction, with one model reviewing another's changes to the compiler.

<p align="center">❦</p>

<p align="center">
  <a href="https://monstercameron.github.io/EnglishScript/playground.html"><b>Open the playground and write a sentence the compiler refuses.</b></a>
</p>
