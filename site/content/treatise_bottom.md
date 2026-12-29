## The evidence

A language is tested by what can be written in it. Three programs were written to push this one, and each is in the repository.

### A to-do list

An ordinary small application: it asks for commands, makes and removes tasks, marks them done, and keeps the list in a file between runs. It is in the playground above. Its first run has no saved file, and it handles that with a sentence most people could read aloud: `Try:` to load the list, and `If that fails:` to start a new one.

### SHA-256, from first principles

EnglishScript has no bit operators and no fixed-size arrays, and this program was written without remainders or lists. It builds what it needs from whole numbers and things. A number's lowest bit is whether it is divisible by two, halving it shifts every bit one place to the right, and an array is a kind of thing with a place and a value. The algorithm's 72 constants are not typed in: the program finds the first 64 primes and takes their cube and square roots by bisection on whole numbers about 105 bits long.

It gives the same answers as Python's own `hashlib`, including for messages several blocks long. It is also slow, at about 300 bytes a second. It is in the playground too.

### A triangle on a graphics card

A program can say `Use the vulkan library.` and then draw with sentences such as `Draw Hello on Canvas.` Each sentence stands for a handful of calls to the real Vulkan API. This picture was drawn that way by an ordinary graphics card and read back:

A browser has no access to Vulkan, so that program is not in the playground. The playground's “A shaded triangle” draws the same shape in characters, by doing the card's work in EnglishScript.

### The reference is tested

Every example in [the grammar](reference.html) is run by the test suite, and so is every example on this page. If the compiler changes and the documents do not, a test fails.

---

## What it costs

- **You still have to learn which sentences are accepted.** This is the old weakness of English-like languages, and it is not gone. The error messages are the defence against it, and whether they are enough is an open question that only people who did not write the compiler can answer.
- **Arithmetic reads worse in words.** For this reason sums are written in symbols, as English writing has done for centuries.
- **It is slow.** Each sentence becomes a Python closure and numbers are exact fractions. That suits bookkeeping, interactive pages and teaching, and it does not suit heavy computation. For that, a program can be [built into an executable](native.html), and some loops can run as machine code.
- **Some of it covers only part of the language.** An executable can't ask a model or a judge, show a page, read files and the web, or run named background work; the builder refuses such a program and names the line. A program can be [written in Spanish](languages.html), but only with the sentences that have been translated so far, and it can't be made into an executable yet.
- **Strictness is sometimes tedious.** In a nested loop the compiler makes you write “the treasure's worth” where a person would have understood “its worth”.

---

## Where a language model belongs

The first column of the table above is still “No”. EnglishScript does not accept loose English, and a parser never will.

A language model can. The arrangement this thesis points to has two steps. A model rewrites what you said into strict sentences like the ones on this page. The compiler then accepts the result or refuses it and says why. The model does the part that needs judgement, and the compiler does the part that needs to be certain. Neither is asked to do the other's job. Because the strict form is English, a person can read what the model wrote and see whether it is what they meant.

That step is not built here for whole programs. What is built is the half that had to come first: a form of English precise enough to be worth translating into. Two small steps in that direction exist. A model can propose the body of one verb (`--synthesize`), and it is accepted only when every promise is proved. A model can also propose the steps of a proof, and Lean checks each one.

There is one more thing to say plainly. Most of this compiler was itself written by language models, under a person's direction, with one model reviewing another's work. That fits the thesis. The models were useful because a strict checker, and a test suite of more than 6,000 tests, stood behind everything they wrote.

---

## Agents, and what a program means

The last chapter spoke of a model as a translator: a person says something loose, and the model writes the strict form. That is no longer the usual arrangement. A person now describes a task, and an agent, which is a language model working in a loop with tools, writes the program, runs it, reads what went wrong and tries again. The person writes very little. What is left to them is to read.

### The reader is the narrow place

An agent can write a thousand lines in the time it takes a person to read fifty. Code that is approved without being understood has not been reviewed, and most people who are asked to approve an agent's work are being asked to read a notation that was made for writing in, and often one they do not know well. The honest choices are to trust the agent or to slow it down to the speed of its reader.

A language made of sentences changes who can do the reading, and how fast. Here is the kind of thing an agent might be asked for, and might hand back:

```englishscript-run
An account has a balance (money).
An account's balance is never less than $0.
There is an account called Ada whose balance is $40.

To withdraw an amount (money) from an account:
  Subtract the amount from the account's balance.

Try:
  Withdraw $50 from Ada.
If that fails:
  Say "Refused. {the problem}"
Say "Ada still has {Ada's balance}."
```

```output
Refused. That would break a rule: "An account's balance is never less than $0."
Ada still has $40.
```

The person who asked for it can check the second sentence against what they wanted without knowing what a setter is. And that sentence is not a comment beside the code. It is the rule, and the attempt below it was stopped by it.

### Two kinds of understanding

People say that a language model understands a sentence, and in a useful sense it does. It will nearly always pick the dragon you meant by “its hoard”. But its understanding is a likelihood. It cannot tell you which of its readings were certain and which were guesses, because to the model they are the same kind of thing.

The compiler's understanding is narrower, and of another kind. It knows what each word refers to and what kind of value each phrase has, and nothing more. It has no idea whether taxing dragons is wise. But within those limits it either has one reading, and can show it, or has two, and shows both. The Explain button in [the playground](playground.html) prints, under each sentence, how that sentence was read. That printout is common ground: the person, the agent and the machine are all looking at the same statement of what the sentence means.

An agent needs both kinds. It needs judgement to get from an intention to a draft, and it needs something certain to tell it that the draft says one thing. A second model cannot be that something, because it is guessing as well.

### What an agent needs from a language

- **Refusals it can act on.** Every problem comes with its place, its reason and, where it is certain, the corrected sentence. The linter gives all of them at once, as data, with `--lint --json`. That is a loop an agent can run with nobody watching: write, check, mend, run.
- **No silent choices.** The dangerous line in an agent's work is the one that is plausible and wrong. A language that picks a reading for you lets that line through. A language that refuses to pick turns some of those lines into errors before anything has run.
- **The intention kept in the program.** “Never” and “for example” are sentences of the language, and they run. An agent that changes the program cannot drop one quietly. The change shows as an English sentence taken out, and that is a thing a reviewer notices.
- **A judge that is not a model.** The same program means the same thing every time, so what passed yesterday still passes today.

### A program that asks a model

The other way round is also allowed. A program may hand a question to a model while it runs, as it may hand one to a person with `Ask`. It does so in two ways, and neither puts a model inside the compiler.

A model that writes is asked with `Ask the model "Say in one line what this customer wants." about the letter and let the gist (text) be the reply.` Its reply is read by the same strict reader that reads a person's typed answer, so a reply that is not a number where a number was asked for is not quietly taken for one: the model is told what was wrong and asked again, and after that it is a problem the program can catch.

A model that only decides is asked with `Judge "Which team should handle this letter?" about the letter and let the pick (team) be the verdict and the sureness (percent) be the likelihood.` This is the manner of TypeSafe's Jev, a model that writes nothing and answers closed questions with how likely each answer is. The answer is a choice from a set the program defined and a percentage, and what to do with them is decided in ordinary sentences: act when the judge is sure, ask a person to check when it is not, and hand the letter to a person when it is unlikely to be right. The judgement is the model's; the decision is the program's, and anyone can read it.

The same question about the same thing gets one answer in a run, so a sentence still means one thing. Answers can be recorded and played back, so a program that asks a model can be tested without one. When nothing is listening, that too is a problem the program can catch: `examples/triage.english` keeps every letter for a person, and goes on. Above all three layers sit compile-time promises (`In every case, ...`) that prove a guardrail holds whatever a judge or a model answers — letting a single executable source be abstracted in multiple dimensions for different roles, from domain analysts and engineers to AI agents and verifiers. [Four systems](systems.html) shows the whole arrangement, from a single rule to a proved guardrail.

### What has been tried, and what has not

This repository is a small trial of the idea, in one direction only. Its example programs were written by a model working from [the grammar](reference.html). The first drafts were often refused: a reserved word used in a name, a preposition the language does not have, a variable given the name of one already in view. One program claimed that sorting eight numbers took thirteen swaps. The compiler ran it and answered that it took fourteen. Each was put right from the message alone.

What has not been tried with people is the claim that matters most. Nobody has measured whether a person reviewing an agent's work catches more mistakes in these sentences than in Python. There is now a [reader study](study/index.html) that anyone can take. It asks readers who don't know EnglishScript to predict a decision, find the line that makes it and change a limit. So far only two language models have answered it, and [their results](reader-study.html) are not results from people. There is a real danger on the other side, too: a sentence that reads easily may be read carelessly, and looking right is not the same as being right. The language is also wordier than code, which costs an agent time, and no model has been trained on it. And there is no agent here. There is only the language it would write in, and the checker that would stand behind it.

---

## Read more

- [The playground](playground.html), to write a program of your own.
- [Demos & new syntax](demos.html): live runnable examples of maps, sets, dates, tagged unions, cleanup blocks, JSON, encapsulated components, keyed lists, and Pyodide async ([open the standalone async app](async_demo.html)).
- [A page](todo.html): a to-do list for the web, written in these sentences, with every element of the page a thing in the program.
- [Play Pokémon Red through Brock](red/index.html), an EnglishScript campaign from Pallet Town to the Boulder Badge.
- [FizzBuzz, every way](fizzbuzz.html): one small program in EnglishScript, beside the same program in each of its rivals.
- [Four systems](systems.html): how a program divides its work between exact sentences (System 0), a model that judges (System 1), a model that writes (System 2) and compile-time promises (System 3), abstracting one source in multiple dimensions for different roles.
- [Proofs](proofs.html): passing and failing proof demos from simple value guards to Judge guardrails, aliasing, hidden reactions and loop invariants, checked live by the compiler.
- [The opposition](opposition.html): the English-like languages since 1955, and the new languages that ask a model, set beside this one.
- [Compared](compare.html): the same programs in JavaScript and in Java, and where the three part company.
- [The grammar](reference.html): every sentence the compiler accepts, and the parts that are designed but not built.
- [The machinery](how.html): how a compiler written in Python runs in a browser.
- [The vulkan library](vulkan.html): each English sentence beside the Vulkan calls it makes.
- [In an editor](editors.html): a language server that marks a program as you write it, and a rename that the compiler checks.
- [Risks and open questions](concerns.html): forty-two concerns raised about the language, each measured against the compiler and given a verdict.
- [Building an executable](native.html): how to turn a program into one file that needs no Python, and what is refused.
- [Other languages](languages.html): programs written in Spanish, and translating them to English and back.
- [The reader study](reader-study.html): whether people can read these programs and change them, and what is known so far.
- [The page library](page.html): the thirty-four kinds of thing that are elements of a page, and how they are bound.
- [The source](https://github.com/monstercameron/EnglishScript), which needs only Python 3, and [the example programs](https://github.com/monstercameron/EnglishScript/tree/main/examples).
