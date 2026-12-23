---

## The thesis

> Programming in English works when ambiguity is a compile error.

English is easy to read because it leaves things unsaid. We say “its” and “the dragon” and “the treasures of the dragon” without spelling out which thing, which dragon or which link between them. That is safe exactly when the unsaid part can be recovered in one way only.

So the compiler's job is not to guess what a sentence means. Its job is to check that there is only one thing it could mean, and to refuse the sentence, with an explanation, when there is more than one. Three claims follow from that, and the rest of this page argues for them.

1. **Readable and strict are not opposites.** A program can read as plain English and still mean exactly one thing.
1. **The refusal is the interface.** A writer learns the language from what the compiler declines and why.
1. **A language model belongs in front of such a compiler, not in place of it.**

Here is a small program. The output under it was produced by the compiler. Press *Run it* to produce it again yourself.

```englishscript-run
A dragon has an age (number).
A treasure has a worth (money) and an owner (dragon).

The hoard of a dragon is the total worth of its treasures.
A dragon is poor when its hoard is less than $1,000.

There is a dragon called Smaug whose age is 771.
There is a treasure called Goblet whose worth is $3,000 and whose owner is Smaug.
There is a treasure called Cup whose worth is $500 and whose owner is Smaug.

Say "{Smaug} is {Smaug's age} and sits on {Smaug's hoard}."
If Smaug is not poor:
  Say "Smaug is doing well."
```

```output
Smaug is 771 and sits on $3,500.
Smaug is doing well.
```

### English with room to grow

The language has grown by following the long programs that use it. A kind may `start with` property values, then `also has` more properties; a plural property is introduced with `some`. Choice words can belong to more than one set, and an adjective can say what a thing is in relation to another: `A fighter is protected from an effect (effect) when ...` A table can give a value *for* several typed keys, and a required lookup can say `or else fail because` when no row exists.

Text can be described as a pattern, found, and replaced: `A date looks like a day, "/", a month, "/" and a year.` Branches can `Depending on` several values, ranges or patterns, and answers can be chosen with `Choose the answer by`. A list can be worked out from another: `the list of price * 2 for each price in prices where price is at least $20`. Units can be declared, as in `A metre is a unit of length.`, and lengths never mix with times. A program can also be [written in Spanish](languages.html). A program can give failures names of their own kind, ask for `these lines:`, and wait or do work at once with `Wait`, `Meanwhile` and `Whichever finishes first`. The [grammar](reference.html) shows the accepted forms; [the refinements](REFINEMENTS.md) explain why they read this way.

---

## Two ways this has failed before

**Formal languages dressed as English.** COBOL, HyperTalk and AppleScript were designed to read like English, and they do. Writing them is another matter. The parser accepts a narrow set of phrasings, and the English look of the language promises a freedom it does not have. You are left guessing which English it wants.

**Prompts to a language model.** Here any English is accepted, which is the opposite failure. The same request can produce different programs on different days, and nothing tells you when the model has guessed. This project began that way, in 2023, as a notebook that asked a language model to turn sentences into JavaScript under a list of written rules. The model ignored the rules and wrote sensible JavaScript anyway. The rules meant nothing, because nothing enforced them.

|  | Accepts loose English | Means the same every time | Says when it is unsure |
| --- | --- | --- | --- |
| English-like formal languages | No | Yes | Only as a syntax error |
| A language model as translator | Yes | No | No |
| EnglishScript | No | Yes | Yes, by design |

EnglishScript gives up the first column on purpose. What it adds is the third.

---

## Implicit is not the same as ambiguous

The word “its” is implicit. It does not name the thing it belongs to. Inside a loop over dragons there is only one thing it could belong to, so it is allowed.

```englishscript-run
A dragon has an age (number).
There is a dragon called Smaug whose age is 771.
There is a dragon called Norbert whose age is 1.

For each dragon:
  Say "{its name} is {its age}."
```

```output
Smaug is 771.
Norbert is 1.
```

Put a second loop inside the first and the same word becomes ambiguous. A person would probably guess the nearer thing. The compiler does not guess.

```englishscript-refused
A dragon has an age (number).
A treasure has a worth (money) and an owner (dragon).
There is a dragon called Smaug whose age is 771.
There is a treasure called Goblet whose worth is $3,000 and whose owner is Smaug.

For each dragon:
  For each treasure of the dragon:
    Say its worth.
```

```refusal
Meaning (line 8):

    Say its worth.
        ^^^

  "its" can be read two ways here:
    (1) the treasure's worth
    (2) the dragon's worth
  Say which one, such as "the treasure's worth".
  The rule: a pronoun (it, its, they, them, their) points at the one thing in view, so there has to be exactly one. (See section 5.1.)
```

That message is the second claim in practice. It names the two readings and shows the sentence that removes the doubt. The language is learned from messages like it.

---

## The rules that make English strict

Each rule takes a habit of ordinary English and adds the condition under which it has one meaning.

### A glossary comes first

English depends on shared vocabulary. Here the vocabulary is written down: every kind of thing, adjective and verb is defined before it is used, as in the definitions section of a contract. A word that has not been defined is refused, and the message shows how to define it.

```englishscript-refused
A dragon has an age (number).
There is a dragon called Smaug whose age is 771.

If Smaug is sleepy:
  Say "Shh."
```

```refusal
Vocabulary (line 4):

    If Smaug is sleepy:
                ^^^^^^

  I don't know what "sleepy" means for a dragon.
  Define it first: "A dragon is sleepy when ...".
  No adjective has been defined for a dragon yet.
  The rule: an adjective is defined for a kind before it is used. (See section 4.3.)
```

### “Of” must mean one thing

“The treasures of Smaug” works because a treasure is tied to a dragon in exactly one way, through its owner. When there are two ways, the phrase is refused until the program says which.

```englishscript-refused
A dragon has an age (number).
A duel has a challenger (dragon) and a defender (dragon).
There is a dragon called Smaug whose age is 771.

Say the number of duels of Smaug.
```

```refusal
Meaning (line 5):

    Say the number of duels of Smaug.
                      ^^^^^

  "duels of Smaug" can be read two ways, because a duel is tied to a dragon by its challenger and defender:
    (1) duels whose challenger is Smaug
    (2) duels whose defender is Smaug
  Say which, such as "duels whose challenger is Smaug".
  The rule: "Of" between two kinds needs exactly one property that links them. (See section 5.5.)
```

### Prepositions name a verb's roles

English already has named arguments: “send the knight *against* the dragon”. A verb is taught with its prepositions and the kind of thing each one takes. Every role is then checked wherever the verb is used.

```englishscript-refused
A dragon has an age (number).
A knight has a purse (money).
There is a dragon called Smaug whose age is 771.
There is a knight called Gawain whose purse is $300.

To send a knight against a dragon:
  Say "{the knight} rides out against {the dragon}."

Send Smaug against Gawain.
```

```refusal
Kinds of value (line 9):

    Send Smaug against Gawain.
         ^^^^^

  "Send" wants a knight here, but Smaug is a dragon.
  It goes: Send <a knight> against <a dragon>.
  The rule: a property, variable, role or answer holds only the kind of value it was described with. (See section 2.)
```

### Brackets carry the type, and units do not mix

Whatever is not obvious from a name goes in brackets after it: `(money)`, `(number)`, `(horse, if any)`. Money, plain numbers and percentages are different things, as they are in speech. Nobody adds “five” to “three hundred dollars” without saying five what.

```englishscript-refused
A knight has a purse (money).
There is a knight called Gawain whose purse is $300.

Add 5 to Gawain's purse.
```

```refusal
Kinds of value (line 4):

    Add 5 to Gawain's purse.
        ^^^^^^^^^^^^^^^^^^^

  I can't add a plain number to money.
  If you meant money, write $5.
  The rule: arithmetic needs values that go together: money with money, and plain numbers with plain numbers or money. (See section 5.3.)
```

### “And” with “or” needs brackets

Most programming languages settle this with a rule of precedence that the reader has to remember. English has no such rule, so the sentence is refused until brackets show which reading is meant.

```englishscript-refused
Let the day be 3.
If the day is 1 and the day is 2 or the day is 3:
  Say "Which way?"
```

```refusal
Meaning (line 2):

    If the day is 1 and the day is 2 or the day is 3:
                                     ^^

  This mixes "and" with "or", so it can be read two ways:
    (1) (the day is 1 and the day is 2) or the day is 3
    (2) the day is 1 and (the day is 2 or the day is 3)
  Put brackets round the part that belongs together.
  The rule: "And" and "or" are not mixed without brackets, and a "not" before "and" or "or" needs brackets to say how much it turns round. (See section 6.)
```

### What may be missing must be checked

A knight may have no horse. Writing `(horse, if any)` says so, and from then on the compiler will not let the horse be used until the program has checked that it is there.

```englishscript-refused
A horse has a speed (number).
A knight has a purse (money) and a mount (horse, if any).
There is a knight called Robin whose purse is $20.

Say Robin's mount's speed + 1.
```

```refusal
Meaning (line 5):

    Say Robin's mount's speed + 1.
        ^^^^^^^^^^^^^^^^^^^^^

  Robin's mount's speed may be nothing.
  Check first with "If Robin has a mount:", or give a stand-in with "or else".
  The rule: a value that may be nothing is checked before it is used. (See section 2.)
```

With the check, the same sentence is accepted:

```englishscript-run
A horse has a speed (number).
A knight has a purse (money) and a mount (horse, if any).
There is a horse called Shadowfax whose speed is 40.
There is a knight called Gawain whose purse is $300 and whose mount is Shadowfax.
There is a knight called Robin whose purse is $20.

For each knight:
  If the knight has a mount:
    Say "{the knight} rides at {the knight's mount's speed + 1}."
  Otherwise:
    Say "{the knight} walks."
```

```output
Gawain rides at 41.
Robin walks.
```

### “Never” and “for example” are part of the language

A sentence with “never” or “always” is a rule, checked every time the thing changes. A sentence starting “For example” is a test that runs with the program. Both are things people write anyway, in comments and in separate test files.

```englishscript-refused
A knight has a purse (money).
A knight's purse is never less than $0.
There is a knight called Robin whose purse is $20.

For example, Robin's purse is $20.
Subtract $500 from Robin's purse.
```

```refusal
While running (line 6):

    Subtract $500 from Robin's purse.

  That would break a rule: "A knight's purse is never less than $0."
  (Robin's purse is $20 and would become -$480.)
  The rule: a change that would break a "never" or "always" rule is refused, and the program stops unless a "Try" catches it. (See section 4.5.)
```

---

## Try it

This is the real compiler, not a copy written for the web. It is Python, running in your browser as WebAssembly through [Pyodide](https://pyodide.org); [the machinery](how.html) explains how. Nothing you type leaves this page. The first run downloads Python, which is large and takes a moment.

Change any sentence and run it again. *Explain* shows what the compiler filled in for each sentence, such as which thing an “its” was taken to mean. A program that writes a file keeps it until you reload the page.

To write a program of your own, [open the playground](playground.html). It has a larger editor that checks your sentences as you type, and a list of how to say things.
