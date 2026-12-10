# EnglishScript 1.0.0 syntax

This document describes every sentence the EnglishScript 1.0.0 compiler accepts. Sections 1 to 11 and 15 to 18 describe the language as implemented in `englishscript/`. Sections 12 and 13 are proposed extensions that have been designed but not built; the parts of them that have since been built are described in sections 2 to 9, and 16 to 18, and sections 12 and 13 say which they are. Section 14 lists what has not been defined yet.

The examples are checked by the test suite:

- A block marked `englishscript` is compiled and run. A comment starting `#>` states a line the program says, and the test compares them.
- A block marked `refused` must be rejected by the compiler (or stopped while running).

In the sentence forms, `<angle brackets>` mark something you supply, `[square brackets]` mark an optional part, `a | b` is a choice, and `...` means the part before it may repeat.

Every example builds on this small world:

```englishscript
A dragon has an age (number).
A treasure has a worth (money) and an owner (dragon).
A knight has a purse (money) and a courage (number).

The hoard of a dragon is the total worth of its treasures.
A dragon is ancient when its age is at least 500.
A knight is brave when its courage is more than 5.
A knight's purse is never less than $0.

There is a dragon called Smaug whose age is 771.
There is a dragon called Norbert whose age is 1.
There is a treasure called Goblet whose worth is $3,000 and whose owner is Smaug.
There is a treasure called Cup whose worth is $500 and whose owner is Smaug.
There is a knight called Gawain whose purse is $300 and whose courage is 8.
There is a knight called Robin whose purse is $20 and whose courage is 2.
```

## 1. Layout

- **One sentence per line, or wrapped with indented continuations.** A sentence ends with a period. A long sentence that does not end with `.` or `:` may wrap onto further lines indented more deeply than its first line (section 18.1).
- **A colon opens a block.** The sentences that belong to it are indented further, with spaces. Tabs are refused. Any depth of indent works, but sentences in the same block must line up.
- **A closing quote may end a sentence**, so `Say "Hello."` needs no second period. That is the one exception to the period, and it stays: a sentence whose last word is a text ends at its closing quotation mark, and the examples in this document write no period after it.
- **`#` starts a comment** that runs to the end of the line. Blank lines are ignored.
- **Capitals don't matter.** `Say`, `say` and `SAY` are the same word, and so are `Smaug` and `smaug`. A name is shown the way it was first written. Text values, including fact-table keys, keep their case.
- Curly quotes (“ ” ’) are read as straight ones. Inside a quoted text, outside its fill-ins, a curly apostrophe ’ stays as it was written, so `"Oak’s lab"` says `Oak’s lab`.

```englishscript
# A comment on its own line.
Say "Hello, world!"              #> Hello, world!
If Smaug is ancient:
  say "Capitals don't matter."   #> Capitals don't matter.
  SAY smaug's AGE.               #> 771
Say “Curly quotes work.”         #> Curly quotes work.
Say “Smaug’s age is {Smaug’s age}.”    #> Smaug’s age is 771.
```

## 2. Values and types

Every value has one of these types. The compiler works out each type before the program runs. The words used in this document: a **type** is what sort of value something is; a **kind** is a type described by the program (`dragon`), whose values are **things**; a **property** belongs to a thing, and is stored or worked out (a **worked-out property**); an **adjective** is said of a thing, stored or worked out; a **worked-out value** is defined with `To work out`. The type of `10%` is written `percent`, and such a value is called a **percentage**.

| Type | Written | Said as |
|---|---|---|
| `number` | `7`, `1,000`, `2.5` | `7`, `1,000`, `2.5` |
| `money` | `$5`, `$1,000`, `$0.50` | `$5`, `$1,000`, `$0.50` |
| `percent` | `10%`, `2.5%` | `10%`, `2.5%` |
| `text` | `"Hello"` | `Hello` |
| `yes or no` | `yes`, `no` | `yes`, `no` |
| a fact-table row | `the base stats for "Nidorino"` | cannot be said; read its columns |
| a kind, such as `dragon` | the thing's name, `Smaug` | `Smaug` |
| `list of <plural type>`, such as `list of text` | `a list of 3, 8 and 5`; see "Lists" below | cannot be said yet; see `joined with` |

- A comma in a number must be followed by exactly three digits.
- There are no negative literals; write a minus sign in front: `-5`, `-$5`.
- Arithmetic is exact, so `0.1 + 0.2` is `0.3`. Rounding happens only when a value is said (or filled into a text), and it is done on the exact value, never through an approximation: a number is said to at most four places, money to the cent, and a percentage to at most four places of its percent figure. A half is rounded away from zero, so `0.00005` is said as `0.0001` and `$0.125` as `$0.13`. A value that rounds to nothing is said as `0` or `$0`, never `-0`. However many digits a value has, it is said in full: `123,456,789,012,345,678,901 + 0.5` is said as `123,456,789,012,345,678,901.5`.
- A condition produces a yes-or-no answer. That answer can steer `If`, `While` and definitions. To store it or say it, turn it into a `yes or no` value with `whether` (below).

```englishscript
Say 1,000 + 2.5.       #> 1,002.5
Say $1,000 + $0.50.    #> $1,000.50
Say 50%.               #> 50%
Say 0.1 + 0.2.         #> 0.3
Say 1 / 3.             #> 0.3333
Say $10 / 3.           #> $3.33
Say $0.125.            #> $0.13
Say -0.00001.          #> 0
Say 123,456,789,012,345,678,901 + 0.5.   #> 123,456,789,012,345,678,901.5
Say -$5.               #> -$5
Say Smaug.             #> Smaug
```

### Text

Text sits between double quotes. Anything inside `{braces}` is a value, worked out when the text is made: where the quoted text stands in the program, so `Let the note be "{the count}".` keeps the count as it was then, however the count changes later. Four things are written specially:

| Written | Means |
|---|---|
| `""` | one double quote |
| `{{` | one opening brace |
| `}}` | one closing brace |
| `{new line}` | a line break |

A fill-in cannot contain quotes of its own, because the first quote would end the text. Work such a value out with `Let` first.

```englishscript
Say "Smaug is {Smaug's age} and guards {the hoard of Smaug}."   #> Smaug is 771 and guards $3,500.
Say "Half of that is {50% of Smaug's hoard}."                   #> Half of that is $1,750.
Say "The ""Lonely"" Mountain"                                   #> The "Lonely" Mountain
Say "{{Smaug}} is written {Smaug}."                             #> {Smaug} is written Smaug.
```

Section 5.6 lists what can be done with text.

### Yes or no

```text
(yes or no)                  the type
yes | no                     its two values
whether <condition>          a condition, as a value
<value> is [not] yes | no    a value, as a condition
```

A `yes or no` value may be kept in a variable, a role or a worked-out value. A property cannot be yes or no: a yes-or-no fact about a thing is an adjective, written `A knight can be sworn.` (section 4.3).

`whether` takes one comparison, or a condition in brackets. A condition with `and` or `or` after `whether` must be in brackets, because `whether A and B` could mean `whether (A and B)` or `(whether A) and B`; it is refused with both readings.

```refused
Let the gate open be whether Gawain is brave or Robin is brave.
```

```englishscript
Let the gate open be whether (Gawain is brave or Robin is brave).
Say the gate open.                   #> yes
Let the alarm (yes or no) be no.
If the gate open is yes and the alarm is no:
  Say "Enter."                       #> Enter.
```

Refused, with a pointer to `A gate can be open.`:

```refused
A gate has a width (number) and an open (yes or no).
```

### Lists

A list holds values of one type, in order, numbered from 1.

```text
(list of <plural type>)                    the type
a list of <value>, <value> ... and <value> a list written out
an empty list of <plural type>             a list with no items
```

- The plural type is `numbers`, `percentages`, `money`, `text`, or the plural of a kind, such as `dragons`.
- A list may be kept in a variable, a role, a worked-out value or a property (`A knight has a trophy shelf (list of treasures).`). A list property that is not given when a thing is made starts empty.
- **A list written out may appear only as the whole value** of `Let`, `Set`, a `whose` part or `The answer is`, so that its commas and its `and` can't be taken for anything else. Its items must have one of the list item types above. `a list of 5` has one item.
- **A group given where a list is expected becomes a list** of the things in it at that moment: as the whole value of `Let`, `Set`, a `whose` part or `The answer is`, and as a role of a verb or a worked-out value whose type is a list. `Let the suspects be all poor dragons.` makes a list of dragons; making another poor dragon afterwards does not change it.
- Lists also come from `the words of`, `the lines of` and `the letters of` (section 5.6) and from reading a file (section 7.7).

Reading a list:

| Form | Gives |
|---|---|
| `the number of items in <list>` | a number |
| `item <number> of <list>` | the item, if any: nothing when there is no such item (a number that is not a whole number from 1 to the number of items) |
| `the first of <list>`, `the last of <list>` | an item, if any: nothing for an empty list |
| `the total of <list>` | a number or money: the items added up, 0 or $0 for an empty list |
| `<list> joined with <text>` | text: the items, each said as `Say` would say it, with the text between them. A list of text, numbers, money or percentages only. |
| `<value> is [not] in <list>` | a condition: is the value one of the items? |
| `For each <name> in <list>:` | goes through the items in order (section 8.2) |

- Each `<number>`, `<list>` and `<text>` here is a single value or a bracketed expression. `joined with`, like `as a number`, applies to the single value just before it.
- `item` and `joined` are not reserved: `item` is read this way only when a value and `of` follow it, and `joined` only after a list and before `with`. A variable may still be called `item`.
- `the first of`, `the last of` and `the total of` are told from `the first 3 letters of` and `the total worth of dragons` by the `of` straight after the word, and are read this way only when what follows `of` is a list. If a worked-out value or a property called `first`, `last` or `total` is also in view, such a phrase could be read two ways, and is refused.

Changing a list:

| Sentence | Does |
|---|---|
| `Add <value> to <list>.` | Puts the value at the end. |
| `Remove <value> from <list>.` | Takes out the first item equal to it. If there is none, nothing happens. |
| `Set item <number> of <list> to <value>.` | Replaces that item. If there is no such item, that is a problem a `Try` can recover from (section 8.5). |

- The list is a variable, or a list property of a thing (`Add Goblet to Gawain's trophy shelf.`). Whether `Add` puts an item on the end of a list or adds up a number is decided by the type of what is added to, which is always known. `Remove <value> from <list>.` is told from `Remove <thing>.` (section 7.5) by its `from`.
- These are changing sentences, like `Set`: a failed `Try` undoes them; they may not appear in `To work out` unless the list is a variable made in that block; and they count for reactions and for "settled" (section 9.5).
- `For each <name> in <list>:` goes through the list as it was when the loop began, whatever the block does to it.
- A thing that is removed (section 7.5) leaves every list property it is in. A variable that holds a list keeps it, as a variable may keep a removed thing.

```englishscript
Let the scores be a list of 3, 8 and 5.
Add 10 to the scores.
Say the number of items in the scores.         #> 4
Say the total of the scores.                   #> 26
Say the scores joined with ", "                #> 3, 8, 5, 10
Say item 2 of the scores.                      #> 8
Say item 9 of the scores.                      #> nothing
Set item 2 of the scores to 7.
Remove 3 from the scores.
Say the first of the scores or else 0.         #> 7
If 10 is in the scores and 3 is not in the scores:
  Say "ten, and no three"                      #> ten, and no three
Let the parts (list of text) be the words of "fire and smoke"
For each part in the parts:
  Say the length of the part.
#> 4
#> 3
#> 5
```

```englishscript
A shelf has a display (list of treasures) and a label (text).
There is a shelf called Mantel whose display is a list of Cup and whose label is "Prizes".
Add Goblet to Mantel's display.
For each shelf:
  For each prize in its display:
    Say the prize.
#> Cup
#> Goblet
Let the costly be all treasures whose worth is more than $1,000.
Say the number of items in Mantel's display.             #> 2
Say the number of items in the costly.                   #> 1
Let the none be an empty list of numbers.
Say the total of the none.                               #> 0
Try:
  Set item 5 of the none to 1.
If that fails:
  Say the problem.                                       #> There is no item 5 of the none: it has 0 items.
```

```refused
Say the words of "fire and smoke"
```

```refused
Say the number of items in a list of 1 and 2.
```

```refused
Let the scores be a list of 3, "eight" and 5.
```

### Nothing

Adding `, if any` to a type in brackets makes a value that may be missing. The missing value is written `nothing`.

```text
(<type>, if any)                       a type whose value may be missing
nothing                                the missing value
<thing> has a | an <property>          condition: the property is there
<thing> has no <property>              condition: the property is missing
<value> is [not] nothing               condition
<value> or else <value>                the first value, or the second if the first is nothing
<value> or else fail because <text>    the value, or a problem with that text if it is nothing
```

- `, if any` may be added to the type of a property, a role, a variable, or a worked-out value.
- `is in` a list is not a comparison of two values, and still needs the check.
- A property marked `if any` may be left out when a thing is created. It is then nothing.
- A property of something that may be nothing may itself be nothing: `Tom's mount's speed` is a number, if any.
- **A value that may be nothing is refused wherever a value is needed**: in arithmetic, in a comparison other than `is` and `is not`, as a role, or as the owner of a group. It may be said, and is said as `nothing`.
- **`is` and `is not` compare a value that may be nothing without a check**, because the comparison can't go wrong: `If Combat's outcome is win:` does not hold while there is no outcome, and `If Combat's outcome is not win:` does. The same goes for `is one of`. Two values that are both nothing are equal, as `is nothing` says. Inside an `If` whose `is` holds, the value is known to be there. `is more than`, `is at least` and the rest still need the check.
- `the total` leaves out things whose property is nothing.
- Because a property can be left out, a kind may have a property of its own kind.

The compiler stops refusing once the program has checked, or has itself put a value there. This is the whole list of what counts:

1. inside an `If` (or `Otherwise if`) whose condition shows the value is there (`is not nothing`, `has a`);
2. in the rest of that condition, after `and` (and, after `or`, what the earlier part showed missing);
3. in a later `Otherwise if` or `Otherwise` of an `If` whose earlier condition showed it missing;
4. after an `If` that showed it missing and whose every branch always leaves (section 8.4);
5. inside a `While` whose condition shows the value is there, each time round;
6. after `Let` or `Set` gives a variable or a stored property a value that cannot be nothing.

A check stops counting when that property or variable is changed, and when a verb is used, because a verb may change anything. In a program that has a `Whenever` (section 9.5), a check of a property or of a top-level variable also stops counting after any sentence that changes a thing, a top-level variable or a file, because a reaction may follow that sentence and change anything.

A loop's block is carried out again after its own last sentence, so what was known before a loop counts inside it only if no sentence of the block can change it (by the rules just given). After a `Try` and its `If that fails`, only what was known before the `Try` and still holds after both blocks counts.

```englishscript
A link has a label (text) and a next (link, if any).
There is a link called Tail whose label is "tail"
There is a link called Head whose label is "head" and whose next is Tail.
Let the spot (link, if any) be Head.
While the spot is not nothing:
  Say the spot's label.
  Set the spot to the spot's next.
#> head
#> tail
```

```englishscript
A horse has a speed (number).
A squire has a wage (money) and a mount (horse, if any).

There is a horse called Shadowfax whose speed is 40.
There is a squire called Wat whose wage is $3 and whose mount is Shadowfax.
There is a squire called Tom whose wage is $2.

Say Tom's mount.                          #> nothing
Say Tom's mount's speed or else 0.        #> 0
For each squire:
  If the squire has a mount:
    Say "{the squire} rides at {the squire's mount's speed * 2}."
  Otherwise:
    Say "{the squire} walks."
#> Wat rides at 80.
#> Tom walks.
If Wat has a mount and Wat's mount's speed is more than 30:
  Say "Wat is quick."                     #> Wat is quick.
Set Wat's mount to nothing.
If Wat's mount is nothing:
  Say "Wat walks now."                    #> Wat walks now.
```

Refused, because Tom may have no mount:

```refused
A horse has a speed (number).
A squire has a wage (money) and a mount (horse, if any).
There is a squire called Tom whose wage is $2.
Say Tom's mount's speed + 1.
```

**A value that must be there.** `or else fail because <text>` after a value that may be nothing gives the value, and stops with a problem if it is nothing, as `If ... is nothing:` followed by `Fail because <text>.` would. The problem is of the kind `a failure`, and a `Try` can recover from it (section 8.5). The value is then certain to be there.

- It may stand only at the end of the whole value of `Let` or `Set`. Anywhere else it is refused.
- The value before it must be one that may be nothing.
- `or else fail because of <kind>, saying <text>` raises a kind of problem the program names instead (section 8.5). The `, saying` belongs to the failure.

```englishscript
A horse has a speed (number).
A squire has a wage (money) and a mount (horse, if any).
A missing horse is a kind of problem.
There is a horse called Shadowfax whose speed is 40.
There is a squire called Wat whose wage is $3 and whose mount is Shadowfax.
There is a squire called Tom whose wage is $2.
Let the steed be Wat's mount or else fail because "Wat has no horse.".
Say the steed's speed + 1.                       #> 41
Try:
  Let the pony be Tom's mount or else fail because "{Tom} has no horse.".
If that fails:
  Say the problem.                               #> Tom has no horse.
Try:
  Let the pony be Tom's mount or else fail because of a missing horse, saying "{Tom} walks.".
If that fails because of a missing horse:
  Say the problem.                               #> Tom walks.
```

Refused, because it is not the whole value of `Let`:

```refused
A horse has a speed (number).
A squire has a wage (money) and a mount (horse, if any).
There is a squire called Tom whose wage is $2.
Let the speed be (Tom's mount or else fail because "No horse.")'s speed.
```

## 3. Names

A word is letters, digits and underscores, starting with a letter. A **letter** is a letter of any alphabet, accented or not (`Fáfnir`, `Größe`); a **digit** in a word is any digit, but a number is written only with the digits 0 to 9. Capitals are folded as Python folds them (`str.lower`). The plural rule, and `a` or `an` (section 4.1), look only at the unaccented English letters, so a kind spelt otherwise may need its plural stated, and `comes before` (section 6) orders letters by their character codes.

| What is named | Length |
|---|---|
| Adjective | one word |
| Kind, verb, pattern, property, variable, thing | one or more words |

Three rules apply to every name:

1. **Defined before use.** A sentence may only use kinds, things, adjectives, properties, verbs and variables introduced by an earlier sentence.
2. **One meaning in view.** A name cannot be reused while an earlier meaning is still visible. To change a variable, use `Set`, not a second `Let`. In a program of several files, what is "in view" is the file's own names and those shared by the chapters it uses (section 9.6).
3. **No reserved words.** None of the words below may be part of a new name.

A name of several words is found by its words, up to twelve of them: a name of more than twelve words can be made, but never found again, so it is of no use.

A name of several words is read **longest first**, except at known built-in phrase boundaries such as `starts with`, `in order of`, `is in` and `joined with`: when a longer name consumes the start of such a phrase and cannot continue, EnglishScript tries the shorter name so the built-in phrase reads cleanly. If both readings would form a complete valid sentence, it is refused with both readings.

```englishscript
Let the word be "apple"
Let the word starts be 1.
If the word starts with "a":
  Say the word starts.   #> 1
```

| Group | Reserved words |
|---|---|
| Articles and pronouns | `a` `an` `the` `it` `its` `they` `them` `their` |
| Built-in verbs | `let` `set` `add` `subtract` `multiply` `divide` `say` `if` `repeat` `while` `there` `stop` `skip` `end` `now` `remove` `ask` `write` `try` `fail` `use` `whenever` (and `for`, listed with the prepositions) |
| Types | `number` `money` `text` `percent` `yes` `no` `list` |
| Linking words | `of` `is` `are` `be` `has` `called` `whose` `when` `each` `all` `otherwise` `example` `name` `nothing` `any` `else` `answer` `whether` `can` `in` `new` `reply` `problem` `items` `becomes` |
| Logic and comparison | `not` `and` `or` `never` `always` `than` `less` `more` `greater` `least` `most` `divisible` |
| Arithmetic | `plus` `minus` `times` `divided` |
| Prepositions | `with` `to` `from` `against` `for` `by` `on` `at` `into` `onto` `about` `over` `under` `as` `through` `toward` `towards` `upon` |

**This list is frozen.** A new word in it would break every program that already uses that word in a name, so a new sentence form is recognised by where its words stand instead, wherever that can be done. Many words of the built forms are already free in this way, and may be part of names: `that`, `this`, `round`, `program`, `file`, `total`, `first`, `last`, `item`, `letter`, `letters`, `length`, `words`, `lines`, `upper`, `lower`, `case`, `chapter`, `book`, `library`, `shares`, `only`, `everything`, `settled`, `keep`, `either`, `way`, `again`, `because`, `joined`, `empty`, `remainder`, `rounded`, `nearest`, `raised`, `power`, `square`, `root`, `larger`, `smaller`, `absolute`, `value`, `does`, `contain`, `contains`, `starts`, `ends`, `comes`, `before`, `after`, `one`, `plural`, `done`, `fails`, `model`, `judge`, `chance`, `verdict`, `grade`, `likelihood`, `means`, `also`, `some`, `give`, `gives`, `next`, `choice`, `between`, `blank`, `line`, `looks`, `like`, `perhaps`, `start`, `matches`, `match`, `replaced`, `other`, `character`, `characters`, `digit`, `digits`, `space`, `spaces`, `capital`, `small`, `quote`, `mark`, `marks`, `break`, `breaks` and `anything`. Each is read as part of its form only where the form's other words stand around it (`the total of` a list, `Skip this round`, `the text of the file`), and as a name everywhere else.

**Plurals** are formed by rule: add `s`; add `es` after `s`, `x`, `z`, `ch` or `sh`; change a consonant plus `y` to `ies`. So `dragon` gives `dragons`, `fox` gives `foxes` and `pony` gives `ponies`. Another plural can be stated where the kind is described: `A child (plural children) has ...` (section 4.1). Every kind has its own name and its own plural: a kind whose name or plural is already another kind's name or plural is refused (`bus` and `buse` would both be `buses`; `ax` and `axe` both `axes`; a kind `dragons` beside `dragon`).

**Which names may share a word.** There are four sets of words:

| Set | What is in it | Reached |
|---|---|---|
| Names | kinds and their plurals, things, variables (of the top level and of blocks), roles, the names of loops' things, worked-out values | on their own, or after `the` |
| Adjectives | the adjectives of every kind | after `is`, or in front of a kind |
| Properties | the properties of each kind, stored or worked out | only after `'s`, `its`, `of` or `whose` |
| Verbs | the verbs taught with `To` | only first in a sentence |

- **A word is never both a name and an adjective**, whichever comes first, because `If Smaug is ancient` must read one way. An adjective's word may not be the name of a kind, a thing, a variable, a role or a loop's thing, nor begin one; and no such name may be made with, or begin with, a word that is an adjective. So `For each ancient rival in dragons:` is refused: a reader would take `ancient` as a filter, and `For each ancient dragon:` says that.
- A property belongs to its kind, and may be the same word as anything else, since it is only reached through a possessive, `of` or `whose`.
- A verb is told apart by standing first in its sentence, and may share its word with a name or a worked-out value.
- A choice is a name, but the same choice may belong to several sets of choices: the sentence says which set it is (section 4.6).

## 4. Describing the world

These sentence forms are definitions. They are allowed only at the top level, never inside a block.

### 4.1 Kinds

```text
A | An <kind> has a | an | some <property> (<type>) [, a | an | some <property> (<type>)]... .
A | An <kind> also has a | an | some <property> (<type>) [, a | an | some <property> (<type>)]... .
```

- The type in brackets is required. It is `number`, `money`, `text`, `percent`, or a kind that has already been described. Adding `, if any` lets the property be missing (section 2).
- Properties are separated by a comma, by `and`, or by both.
- **`some` is the article of a plural property**: `some moves (list of text)`, `some potions (number)`. It is accepted for a list, or for a name that looks plural (its last word ends in `s`, but not in `ss`, `us` or `is`); `some level (number)` is refused. `a` and `an` stay as they are, and the linter suggests `some` for a list (section 10). A property called `some`, or whose name starts with it, is written `a some ...`.
- **`also has`** adds properties to a kind described earlier in the same file, so that a kind with many properties need not sit on one line. It comes before any thing of the kind is made (by `There is`, or by a verb that makes one), and before the kind's starting values (section 4.2). The properties are in the order written, across the sentences. A kind is still described with `has` only once.
- `also` and `some` are not reserved. Before these forms, a kind's name could be followed only by `has`, `is`, `can be` or `'s`, so `A <kind> also has` can mean nothing else; and `some` is read as an article only where `a` or `an` would stand.
- Every thing also has a `name`, which is text and cannot be changed.

```englishscript
A wizard has a hat size (number) and a motto (text).
A tower has a height (number), a keeper (knight), and a prisoner (dragon).
```

```englishscript
A fighter has a species (text), a level (number) and an experience (number).
A fighter also has a health (number) and an attack (number).
A fighter also has some moves (list of text) and some pp (list of numbers).
There is a fighter called Pidgey whose species is "bird", whose level is 3, whose experience is 0, whose health is 15 and whose attack is 9.
Add "Gust" to Pidgey's moves.
Say "{Pidgey} is level {Pidgey's level}, with {the number of items in Pidgey's moves} move."   #> Pidgey is level 3, with 1 move.
```

Refused, because a wizard has already been made by then:

```refused
A wizard has a hat size (number).
There is a wizard called Merlin whose hat size is 7.
A wizard also has a motto (text).
```

A kind's plural is formed by rule (section 3). Another plural is stated in brackets after the kind's name, where the kind is described:

```text
A | An <kind> (plural <word>) has ...
```

- `<word>` is then the plural, and the plural formed by rule is not a word.
- The plural must differ from the kind's name: with `sheep` for both, `the sheep` would mean one sheep and all of them at once, so it is refused. It must not be any other kind's name or plural, or any other name (section 3).
- Writing a plural the kind does not have, such as `children` for a kind `child` described without one, is refused with this form as the way to state it.

```englishscript
A child (plural children) has an age (number).
There is a child called Ann whose age is 3.
Say the number of children.          #> 1
For each pupil in children:
  Say the pupil.                     #> Ann
```

```refused
A child has an age (number).
Say the number of children.
```

```refused
A sheep (plural sheep) has an age (number).
```

A kind can also extend another kind:

```text
A | An <kind> [(plural <word>)] is a kind of <kind>.
<thing> is [not] a | an <kind>          condition
```

- The new kind keeps every property, starting value, adjective, worked-out property and rule of the kind it extends. It may add its own properties in one `A <kind> has ...` sentence (and `also has` / `starts with`), and may not redefine any of its parent's.
- A thing of the new kind fits wherever its parent kind is expected: as a role, in a property, and in the parent kind's groups.
- Every kind extends the built-in root kind `thing` (`A ghost is a kind of thing.` makes a kind with no properties of its own). `thing` and `kind` are recognised only in these forms and as a type in brackets, so they remain free as ordinary names.
- Inside an `If` whose condition is `<thing> is a | an <kind>`, the thing counts as that kind (and `<thing>` may be an optional property or variable).

```englishscript
A person (plural people) has an age (number).
A squire is a kind of person.
A paladin is a kind of person.
A paladin has a title (text).
A person is grown when its age is at least 18.

There is a paladin called Roland whose age is 30 and whose title is "Marshal".
There is a squire called Wat whose age is 14.

Say the number of people.            #> 2
Say the number of grown people.      #> 1
For each person:
  If the person is a paladin:
    Say "{the person} is {the person's title}."     #> Roland is Marshal.
```

### 4.2 Things

```text
There is a | an [<adjective>]... <kind> called <name> [whose <property> is <expression>]... .
```

- Every property listed for the kind must be given, with a value of the right type. A property marked `if any`, and one with a starting value (below), may be left out.
- Further `whose` parts are joined by a comma, by `and`, or by both.
- The name must be new.
- An adjective written before the kind must be a stored one (section 4.3); the thing starts with it.
- This is the only way to make a thing that later sentences can mention by name. Things can also be made while the program runs (section 7.5).

```englishscript
A wizard has a hat size (number) and a motto (text).
There is a wizard called Merlin Ambrosius whose hat size is 7 and whose motto is "Never late"
Say Merlin Ambrosius's motto.         #> Never late
Say the name of merlin ambrosius.     #> Merlin Ambrosius
```

**Starting values.** A kind may give its properties values that every new thing of it starts with:

```text
A | An <kind> starts with a | an | some <property> of <value> [, a | an | some <property> of <value>]... .
```

- Each value is written out: a number, money, a percentage, a text without fill-ins, a choice (section 4.6), or `nothing` for a property marked `if any`. It must be of the property's type.
- `of` ends the property's name, because `of` is reserved and no name contains it.
- A property may be given a starting value once. A list property already starts empty, and a worked-out property has no value to start with.
- A `whose` part gives the property another value for one thing. The kind's rules (section 4.5) are checked on the values the thing ends up with, when it is made.
- Both named things and things made while the program runs (section 7.5) start with these values; each can then change on its own.
- It is written in the file that describes the kind, after all its properties are described (section 4.1), and before the first thing of the kind is made.

```englishscript
A temper is one of calm, wary or fierce.
A sentry has a post (text), a watch (number) and a temper (temper).
A sentry starts with a post of "the gate", a watch of 0 and a temper of calm.
There is a sentry called Hob.
There is a sentry called Nell whose temper is wary.
Say "{Hob} keeps {Hob's post}, {Hob's temper}."     #> Hob keeps the gate, calm.
Say "{Nell} is {Nell's temper}."                    #> Nell is wary.
```

Refused, because Hob is made before the sentry's starting values:

```refused
A sentry has a watch (number).
There is a sentry called Hob whose watch is 1.
A sentry starts with a watch of 0.
```

### 4.3 Adjectives

```text
A | An <kind> is <adjective> when <condition>.
```

Inside the condition, `it`, `its` and `the <kind>` all mean the thing being described. An adjective belongs to one kind; another kind may define the same word differently.

```englishscript
A dragon is young when its age is less than 100.
A dragon is rich when the dragon's hoard is at least $1,000 and the dragon is not young.
If Smaug is rich and Norbert is young:
  Say "As expected."     #> As expected.
```

An adjective can also be **stored** instead of worked out: a yes-or-no fact that the program sets.

```text
A | An <kind> can be <adjective>.
Now <thing> is [not] <adjective>.
```

- A stored adjective is used exactly like a defined one: after `is`, and in front of a kind in a group or a `For each`.
- It starts as "no", unless it is written in front of the kind when the thing is made: `There is a sworn knight called ...`.
- `Now` is the only way to change it. `Now` is refused for an adjective defined with `when`, for a thing that may be nothing, and inside `To work out` (section 9.3).
- A program can react when a thing becomes an adjective, stored or defined, with `Whenever` (section 9.5).

```englishscript
A knight can be sworn.
There is a sworn knight called Lancelot whose purse is $5 and whose courage is 9.
Say the number of sworn knights.     #> 1
Now Robin is sworn.
Now Lancelot is not sworn.
For each sworn knight:
  Say it.                            #> Robin
```

```refused
Now Smaug is ancient.
```

**An adjective may take roles**, written as a verb's are (section 9.1), each after a linking word of section 3:

```text
A | An <kind> is <adjective> <linking word> a | an <role> [<linking word> a | an <role>]... when <condition>.
<thing> is [not] <adjective> <linking word> <value> [<linking word> <value>]...
```

- Inside the condition, `it`, `its` and `the <kind>` mean the thing being described, and `the <role>` means a role. A role is never `it`.
- Where it is used, the roles follow the adjective, in the order of its definition, each with its linking word. Each is one value or a bracketed expression. `is not` turns it round.
- It is worked out each time, and changes nothing. So it can't be stored (`can be`), can't stand in front of a kind (`For each senior dragon` would not say whom it is senior to), can't be kept, and can't be watched by `Whenever`.
- In a `whose` filter that is a role of a verb, a linking word after such an adjective could start the verb's next role. Where the verb has a role with one of the adjective's linking words, the sentence is refused with both readings: name the group first with `Let`.

```englishscript
A dragon is senior to a rival (dragon) by a margin (number) when its age is more than the rival's age + the margin.
A knight is ready for a treasure when its purse is at least the treasure's worth.
If Smaug is senior to Norbert by (700 + 50):
  Say "Much older."                            #> Much older.
If Gawain is not ready for Goblet:
  Say "Not yet."                               #> Not yet.
```

Refused, because nothing says whom the dragons are senior to:

```refused
A dragon is senior to a rival (dragon) when its age is more than the rival's age.
For each senior dragon:
  Say it.
```

### 4.4 Worked-out properties

```text
The <property> of a | an <kind> is <expression>.
```

A worked-out property is read like any other property, but it is computed each time and cannot be changed directly.

```englishscript
The tax of a dragon is 10% of its hoard.
The bravery bonus of a knight is the knight's courage * $10.
Say the tax of Smaug.            #> $350
Say Gawain's bravery bonus.      #> $80
```

### 4.5 Rules

```text
A | An <kind>'s <property> is never | always <comparison>.
```

The comparison is anything that may follow `is` in a condition (section 6). A rule must be about a stored property.

- **A rule holds from its sentence on**, not before. When the sentence is carried out, every thing of that kind there is already is checked; if one breaks the rule, the program stops there, after the sentences before it have been carried out.
- From then on it is checked when a thing of that kind is made, and whenever one of that thing's stored properties changes (by `Set`, `Add` and the like, by `Remove` clearing an `if any` property, or by an event from a library). A change that would break a rule is undone and the program stops, unless a `Try` catches it (section 8.5).
- **A rule may depend only on what cannot change behind its back**, because it is checked only when the thing's own stored properties change. After `never` or `always` it may use values written out (`5`, `$0`, `10%`, `"none"`, `nothing`), variables made with `always` (section 7.1), and the thing's own stored properties (`its purse`, `the knight's debt`). It may not use a variable that can change, another thing, a property of another thing, a worked-out property, an adjective, a worked-out value, a count or a total: those are refused when the rule is compiled.
- A rule that uses another of the thing's own stored properties (`A knight's debt is never more than its purse.`) is checked when either of them changes.
- A rule may be about an `if any` property. It then holds whenever the property is nothing (`A squire's wage is never more than $9.` says nothing about a squire with no wage), except a rule about being nothing itself (`A squire's mount is never nothing.`).

```englishscript
A dragon's age is always at least 0.
A treasure's worth is never more than $1,000,000.
Let the cap always be $10,000.
A knight's purse is never more than the cap.
```

```refused
A dragon's age is always at least 0.
Subtract 5 from Norbert's age.
```

Refused, because the variable can change without the rule being checked:

```refused
Let the cap be $10,000.
A knight's purse is never more than the cap.
```

Refused, because Smaug's age can change without the treasure's rule being checked:

```refused
A treasure's owner is always ancient.
```

Stopped at the rule's own sentence, after `Say "before"` has been carried out, because Norbert is already younger:

```refused
Say "before"
A dragon's age is always at least 100.
```

### 4.6 A fixed set of choices

```text
A | An <name> is one of <choice>, <choice> ... or <choice>.
```

- This defines a type, written in brackets like any other: `(mood)`. Each choice is one or more words, and there are at least two. The choices are separated by commas, with `or` before the last.
- A choice is a name: it may not be the name of a kind, a thing, a variable or a worked-out value. It may be the same word as an adjective, because the left side of `is` always says which is meant: a thing on the left takes an adjective, and a value of the set takes a choice.
- Choices are compared with `is` and `is not` only. A choice is said as its words, as they were written in the definition.
- A word that is not one of the choices, where one of them is expected, is refused before the program runs.
- A set keeps its choices in the order they were written. That order means nothing to `is`, but it makes a set usable as a scale (`low, middling or high`): a model may be asked for a choice, and a judge for the likeliest one, where a tie goes to the choice written first (section 7.8).
- **`<choice> as a number`** is its place in its set, counting from 1. It may be nothing exactly when the choice may be. `as a number` applies to the single value before it, as it does to text (section 5.6).
- **"Not yet" is `nothing`.** A property, variable or role of a set may be marked `if any`, and is then nothing until it is given a choice (section 2, "Nothing").
- **`the next choice after <value>`** and **`the choice before <value>`** give the next or the previous choice of the value's set, in its order, or nothing at either end or when the value is nothing, so going round is `or else`: `Set the cursor to the next choice after the cursor or else fight.` The value is one value or a bracketed expression, and the set is never named. Where a name `next choice` or `choice before` is in view, it keeps its meaning.
- Still proposed: lists of choices (section 13.7). A person can't yet be asked for a choice with `Ask` (section 13.15); a model can.

**A choice word may belong to several sets.** Which set is meant is known from the other side of the sentence: the value on the left of `is` or `is one of`, the target of `Set`, the subject of `Depending on` or `Choose the answer by`, the type of a `whose` property, of a variable made with a type, of a role, of a worked-out value's answer, of a fact table's column, or the value before `or else`. A choice on the left of `is` is read from the value on the right (`If caught is Dawn's outcome:`). Where nothing says which set (`Say caught.`, `Let the last be caught.`), the sentence is refused, and the mend is to name the set: `Let the last (outcome) be caught.`

```englishscript
An outcome is one of won, fled or caught.
A result is one of caught, fled or full.
A hunt has an outcome (outcome, if any) and a result (result).
There is a hunt called Dawn whose result is full.
Say Dawn's outcome.                          #> nothing
Set Dawn's outcome to caught.
If caught is Dawn's outcome and Dawn's result is one of caught or full:
  Say "A good hunt."                         #> A good hunt.
Let the last (result) be fled.
Say the last as a number.                    #> 2
Say Dawn's outcome as a number.              #> 3
```

Refused: `caught` is an outcome and a result, and nothing says which.

```refused
An outcome is one of won, fled or caught.
A result is one of caught, fled or full.
Let the last be caught.
```

```englishscript
A mood is one of sleepy, grumpy or very cross.
A beast has a mood (mood).
A beast is grumpy when its mood is very cross.
There is a beast called Grendel whose mood is sleepy.
Set Grendel's mood to very cross.
If Grendel's mood is very cross and Grendel is grumpy:
  Say "Tread softly."       #> Tread softly.
Say "{Grendel} is {Grendel's mood}."    #> Grendel is very cross.
```

```refused
A mood is one of sleepy or grumpy.
Let the feeling be sleepy.
If the feeling is happy:
  Say "Strange."
```

```englishscript
A command is one of fight, bag, run or swap.
Let the cursor be run.
Set the cursor to the next choice after the cursor or else fight.
Say the cursor.                                          #> swap
Set the cursor to the next choice after the cursor or else fight.
Say the cursor.                                          #> fight
Say the choice before the cursor or else swap.           #> swap
```

### 4.7 Fact tables

A fact table names a set of columns and gives one row for each text key:

```text
The <table> are <column> [(<set of choices>)], <column> ... and <column>, in that order:
  "<key>" has <value>, <value> ... and <value>.
```

Each key is literal text and must be unique in an ordinary table. The rows give values in the declared column order. The first row establishes each column's type; table values are number, money, percent or text literals. A table is a definition, and its columns are read-only. A chapter can share a table by name (section 9.6).

A column may hold choices of a set (section 4.6). It names its set in brackets in the heading, as a property does: `effect (effect)`. Its rows write the choices without quotes. A column without brackets holds what it holds today, and quoted text is never taken for a choice.

Look up a row with `the <table> for <expression>`, where the expression gives text. A table may also be looked up by several keys of other types; see "Keys of more than one part" below. Keys match exactly, including capitalisation. The result is a record that may be nothing when the key is absent; its columns may be read as properties. Check the record first, or use `or else` for a missing column value (section 2, "Nothing").

```englishscript
The base stats are health, attack and defense, in that order:
  "Nidorino" has 61, 72 and 57.
  "Nidorina" has 70, 62 and 67.
Let the profile be the base stats for "Nidorino".
If the profile is not nothing:
  Say the profile's attack.                  #> 72
Let the missing be the base stats for "nidorino".
Say the missing's health or else 0.          #> 0
```

```englishscript
An effect is one of burn, sleep or flinch.
The battle moves are power and effect (effect), in that order:
  "Ember" has 40 and burn.
  "Hypnosis" has 0 and sleep.
Let the move be the battle moves for "Ember".
If the move is not nothing and the move's effect is burn:
  Say "It burns."                            #> It burns.
```

Refused, because a choice is written without quotes:

```refused
An effect is one of burn, sleep or flinch.
The battle moves are power and effect (effect), in that order:
  "Ember" has 40 and "burn".
```

A row can name its columns instead of giving their values in order. Each declared column must appear exactly once; the fields may be in any order. Their values are the same kinds of literals as in a compact row, and text literals cannot contain fill-ins. Compact and named rows may be mixed in one table.

```englishscript
The people are voice and home, in that order:
  "Oak" has:
    Home is "Pallet Town".
    Voice is "Welcome!".
  "Misty" has "Hello!" and "Cerulean City".
Let the person be the people for "Oak".
Say the person's home or else "unknown"       #> Pallet Town
```

A table can instead give rows from numeric literal thresholds. Every row in such a table must have `from`; the same key may appear at different thresholds, but not twice at the same threshold. Look it up with `the <table> for <text> at <number>`. For that key, the result is the row with the greatest threshold no greater than the number, regardless of the order the rows were written. It is nothing if no threshold qualifies or the key is absent. A table cannot mix threshold and ordinary rows; threshold rows can use either compact or named fields.

```englishscript
The evolutions are result, in that order:
  "Nidoran M" from 32 has "Nidoking".
  "Nidoran M" from 16 has "Nidorino".
Let the evolution be the evolutions for "Nidoran M" at 20.
Say the evolution's result or else "none"      #> Nidorino
Let the early be the evolutions for "Nidoran M" at 10.
Say the early's result or else "none"          #> none
```

**Keys of more than one part.** A table may instead be headed by what it gives and what it is looked up by, with its keys written as a verb's roles are (section 9.1):

```text
The <table> give | gives a <column> (<type>), ... and a <column> (<type>) for a <key> (<type>) [<linking word> a <key> (<type>)]...:
  <key> [<linking word> <key>]... gives <value>, <value> ... and <value>.
  <key> [<linking word> <key>]... gives:
    <Column> is <value>.
the <table> for <value> [<linking word> <value>]...
```

- The heading names the columns after `give`, each with its type in brackets, and then the keys after `for`, each with its type and, after the first, a linking word of section 3. A type is number, money, percent, text or a set of choices. `give` and `gives` are both accepted, as a table's name may be plural or not.
- A row writes its keys with the same linking words, in the same order as the heading, then `gives` and the values, or `gives:` and a named field for each column, as in a table of today's form. Each key and value is written out, and fits its type; choices are written without quotes. The same keys may not be given twice.
- A lookup writes the keys the same way, each one value or a bracketed expression. It gives the row, or nothing when no row has those keys. Text keys match exactly.
- A row is said as its keys, with the heading's linking words: `"a" with 1`.
- Such a table has no thresholds, so `at` in it is always a key's linking word. A table in today's form keeps `has` in its rows.

```englishscript
A type is one of fire, water or grass.
The type matchups give a multiplier (number) for an attacking type (type) against a defending type (type):
  fire against water gives 0.5.
  water against fire gives 2.
The people give an occupant (text) for a place (text) at a column (number) by a row (number):
  "Oak's Lab" at 5 by 2 gives "Oak".
  "Pallet Town" at 3 by 8 gives:
    Occupant is "Girl".
Let the matchup be the type matchups for fire against water.
Say the matchup's multiplier or else 1.        #> 0.5
Let the other be the type matchups for grass against fire.
Say the other's multiplier or else 1.          #> 1
Let the column be 2.
Let the spot be the people for "Pallet Town" at (the column + 1) by 8.
If the spot is not nothing:
  Say the spot's occupant.                     #> Girl
```

Refused, because the keys are written in the heading's order:

```refused
The people give an occupant (text) for a place (text) at a column (number) by a row (number):
  "Oak's Lab" by 2 at 5 gives "Oak".
```

## 5. Expressions

### 5.1 Referring to something

| Form | Meaning |
|---|---|
| `Smaug` | A named thing. |
| `the total`, `total` | A variable made with `Let`. `the` is optional. |
| `the dragon` | The dragon in view: a role of the current verb, or the noun of an enclosing `For each`. |
| `the rival` | The name given to the thing of an enclosing `For each rival in ...` (section 8.2). |
| `it`, `they`, `them` | The one thing in view. |
| `its ...`, `their ...` | A property of the one thing in view. |

A thing is **in view** inside a definition about it, inside a verb that has it as a role, and inside a `For each` over it. Named things and variables are not in view for this purpose.

- `the <noun>` is refused unless something of that name is in view.
- A pronoun is refused unless exactly one thing is in view.
- Inside a block, a variable, a role or a loop's thing may have a kind's name only when it holds a thing of that kind, as in `Let the card be a new card ...`: `the card` then means a card either way. `Let the dragon be 5.` and `Let the dragon be Gawain.` (a knight) are refused. At the top level a kind's name is never a variable's name (section 3).

```englishscript
Let the best knight be Gawain.
Say the best knight.           #> Gawain
Say best knight's purse.       #> $300
For each dragon:
  Say "{it} is {its age}, and the dragon's hoard is {the dragon's hoard}."
#> Smaug is 771, and the dragon's hoard is $3,500.
#> Norbert is 1, and the dragon's hoard is $0.
```

```refused
Say the dragon's age.
```

```refused
For each dragon:
  For each treasure of the dragon:
    Say its worth.
```

### 5.2 Properties

A property can be reached in three ways, and they can be chained:

```text
<thing>'s <property>
the <property> of <thing>
its | their <property>
```

```englishscript
Say Goblet's worth.                    #> $3,000
Say the worth of Goblet.               #> $3,000
Say Goblet's owner's age.              #> 771
Say the age of the owner of Goblet.    #> 771
Say Goblet's name.                     #> Goblet
```

`the <property> of <owner>` is decided by the owner alone, never by what other files happen to define:

- If the owner's kind has a property (stored or worked out) of that name, it is the property, unless a variable, role or loop's thing of that name is also in view: then it could be read two ways, and it is refused with both, `<owner>'s <property>` for the property and `(the <name>) of ...` for the value.
- If the owner is not a thing, or its kind has no such property, and a value of that name is in view, it is that value, and the `of` belongs to what follows (as in `the pick at the month of the month row`, a worked-out value with roles `at` and `of`).

```refused
A knight has a rank (number).
To review a rank (number):
  Say the rank of Gawain.
```

### 5.3 Arithmetic

| Operation | Symbol | Words |
|---|---|---|
| Add | `+` | `plus` |
| Subtract | `-` | `minus` |
| Multiply | `*` | `times` |
| Divide | `/` | `divided by` |
| Negate | `-` in front | |

Order of working, tightest first: brackets and property access; the forms that apply to the single value just before them (`as a number`, `in upper case`, `in lower case`, `joined with`, `rounded ... to the nearest` and `raised to the power of`); a leading minus and `% of`; multiplying and dividing; adding and subtracting. Operations of the same strength go left to right. A minus sign may stand in front of any single value, wherever one may stand: `the double of -3`.

`or else` (section 2) stands outside all of these, and never beside them: `"12" as a number or else 0 + 1` could mean `("12" as a number or else 0) + 1` or `"12" as a number or else (0 + 1)`, so a sum, a difference, a product or a quotient on either side of `or else` must be in brackets. Such a sentence is refused with both readings. In the same way, the value at the end of a group's `whose` filter (section 5.5) may not be followed by `+ - * /` without brackets.

```englishscript
Say 2 + 3 * 4.            #> 14
Say 2 plus 3 times 4.     #> 14
Say (2 + 3) * 4.          #> 20
Say 10 divided by 4.      #> 2.5
Say 10 - 4 - 3.           #> 3
Say -(2 + 3).             #> -5
```

Types decide what is allowed. Any combination not listed here is refused.

| Operation | Allowed | Result |
|---|---|---|
| Add, subtract | number and number | number |
| | money and money | money |
| | percent and percent | percent |
| Multiply | number by number | number |
| | money by number, in either order | money |
| | percent by number, in either order | percent |
| Divide | number by number | number |
| | money by number | money |
| | money by money | number |
| | percent by number | percent |
| | percent by percent | number |
| `% of` | percent of number | number |
| | percent of money | money |
| Negate | number, money or percent | the same |

```englishscript
Say 10% + 5%.             #> 15%
Say 10% * 3.              #> 30%
Say -10%.                 #> -10%
Let the rate be 5%.
Add 1% to the rate.
Say the rate.             #> 6%
```

```refused
Say $5 + 5.
```

```refused
Say "12" as a number or else 0 + 1.
```

#### More arithmetic

| Form | Example | Gives |
|---|---|---|
| `the remainder of <value> divided by <value>` | `the remainder of 17 divided by 5` | `2` |
| `<value> rounded to the nearest <value>` | `$3.14159 rounded to the nearest $0.01` | `$3.14` |
| `<value> rounded up to the nearest <value>` | `17 rounded up to the nearest 5` | `20` |
| `<value> rounded down to the nearest <value>` | `17 rounded down to the nearest 5` | `15` |
| `<number> rounded`, `<number> rounded up`, `<number> rounded down` | `(7 / 2) rounded down` | `3` |
| `<value> raised to the power of <value>` | `2 raised to the power of 10` | `1,024` |
| `the square root of <value>` | `the square root of 81` | `9` |
| `the larger of <value> and <value>` | `the larger of $5 and $8` | `$8` |
| `the smaller of <value> and <value>` | `the smaller of 3 and 7` | `3` |
| `the absolute value of <value>` | `the absolute value of -4` | `4` |

- Each `<value>` is a single value or a bracketed expression: `2 + 17 rounded to the nearest 5` is `2 + 15`. A leading minus works after them, as the order of working says: `-17 rounded up to the nearest 5` is `-(17 rounded up to the nearest 5)`, which is `-20`; write `(-17) rounded up to the nearest 5` for `-15`.
- Remainders, powers and square roots work on plain numbers. **The remainder has the sign of the divisor** (it is what is left after taking away the divisor a whole number of times, rounding down): the remainder of `-7` divided by `2` is `1`, and of `7` divided by `-2` is `-1`. So the remainder of a number divided by a positive number is never negative. A remainder of a division by zero is a problem.
- Rounding works on a number, money or a percentage, with a step of the same type that is more than nothing. Rounding "to the nearest" takes a value exactly halfway away from zero; `up` goes towards more, and `down` towards less. Without `to the nearest`, a plain number is rounded to a whole number; money and percentages always say their step, and are refused without one. The linter suggests leaving out `to the nearest 1` after a plain number.
- A power with a whole exponent is exact. Any other power, and a square root that does not come out exactly, is worked out to twelve decimal places from the exact fraction (a half away from zero), never through an approximation. A negative number has no square root, and is raised only to a whole power; zero raised to a negative power would divide by zero. Each of these is a problem a `Try` can recover from (section 8.5).
- `the larger of` and `the smaller of` take two numbers, two amounts of money or two percentages; `the absolute value of` takes one.
- The words `remainder`, `rounded`, `nearest`, `raised`, `power`, `square`, `root`, `larger`, `smaller` and `absolute` are recognised only in these phrases, and stay free for names. If a worked-out value of the program is called `the remainder`, `the square root`, `the larger`, `the smaller` or `the absolute value`, the phrase could be read two ways, and is refused.

```englishscript
Say the remainder of 17 divided by 5.      #> 2
Say the remainder of -7 divided by 2.      #> 1
Say $3.14159 rounded to the nearest $0.01. #> $3.14
Say 17 rounded up to the nearest 5.        #> 20
Say (7 / 2) rounded down.                  #> 3
Say (7 / 2) rounded.                       #> 4
Say 2 raised to the power of 10.           #> 1,024
Say the square root of 2.                  #> 1.4142
Say the larger of $5 and $8.               #> $8
Say the absolute value of -4.              #> 4
Try:
  Say the square root of -1.
If that fails:
  Say the problem.                         #> A negative number, -1, has no square root.
```

### 5.4 Percentages

A percentage followed by `of` takes that share of a number or of money. The percentage may be a literal or a variable.

```englishscript
Say 10% of $250.           #> $25
Say 10% of $250 + $5.      #> $30
Let the discount be 20%.
Say the discount of $50.   #> $10
```

### 5.5 Groups, counting and adding up

A group is some of the things of one kind. It can be written three ways:

```text
[all] [<adjective>]... <kinds> [of <thing>] [whose <property> <comparison> [and whose ...]...]
its | their [<adjective>]... <kinds> [whose <property> <comparison> [and whose ...]...]
<thing>'s [<adjective>]... <kinds> [whose <property> <comparison> [and whose ...]...]
```

- The kind is plural.
- Each adjective must be defined for that kind.
- `of <thing>`, and the two possessive forms, keep the things that belong to the owner. This works only when the kind has **exactly one** property whose type is the owner's kind. With none, or with two, the sentence is refused.
- `whose` keeps the things that pass a comparison on one of their properties. Several filters may be joined with `and whose`, and a thing must pass them all (`For each cell whose row is 1 and whose column is 2:`).
- Inside a `whose` part of a thing being made (`There is ... whose wage is ...`), a group takes one filter only, because a following `and whose` could belong to the group or to the new thing: such a sentence is refused with both readings, and the correction puts the group in brackets.
- When a group is part of a value (`the number of ...`, `the total ... of ...`), the value at the end of its last filter may not be followed by `+ - * /` without brackets: `the number of knights whose courage is more than 5 + 1` is refused, with `(the number of knights whose courage is more than 5) + 1` and `the number of knights whose courage is more than (5 + 1)`.

Two expressions take a group:

```text
the number of <group>
the total <property> of <group>
```

`the total` needs a property that is a number or money.

**Finding without a search.** When the first filter of a group (with no adjective in front of the kind) is a stored property being equal to a value, `whose place is the spot`, the things are found through an index kept for that kind and property, not by looking at every thing. It is built the first time it is needed and kept up to date through every change: to the property, by making and removing things, and when a failed `Try` puts things back. Nothing about the result changes: the same things, in the order they were made. Only the time does: looking up one thing among thousands takes about as long as among ten.

```englishscript
Say the number of dragons.                                           #> 2
Say the number of ancient dragons.                                   #> 1
Say the number of treasures of Smaug.                                #> 2
Say the number of Smaug's treasures.                                 #> 2
Say the number of treasures whose worth is more than $1,000.         #> 1
Say the number of treasures of Smaug whose worth is at most $500.    #> 1
Say the total worth of all treasures.                                #> $3,500
Say the total age of dragons.                                        #> 772
For each dragon:
  Say "{its name}: {the number of its treasures}"
#> Smaug: 2
#> Norbert: 0
```

```refused
A duel has a challenger (dragon) and a defender (dragon).
Say the number of duels of Smaug.
```

```englishscript
A duel has a challenger (dragon) and a defender (dragon).
Say the number of duels whose challenger is Smaug.    #> 0
Say the number of knights whose courage is more than 1 and whose purse is less than $100.   #> 1
```

```refused
Say the number of knights whose courage is more than 5 + 1.
```

```refused
A horse has a speed (number).
A squire has a wage (money) and a speed (number).
There is a squire called Wat whose wage is $3 and whose speed is 1.
There is a squire called Sum whose wage is the total wage of squires whose wage is more than $2 and whose speed is 2.
```

### 5.6 Text

Joining text is done with fill-ins: `"{the first name} {the last name}"`.

| Form | Gives |
|---|---|
| `the length of <text>` | the number of characters |
| `<text> in upper case`, `<text> in lower case` | text |
| `the first <number> letters of <text>`, `the last <number> letters of <text>` | text |
| `the words of <text>` | a list of text, split at any run of spaces, tabs or line breaks, with none empty |
| `letter <number> of <text>` | text, if any: that letter, numbered from 1; nothing when there is no such letter |
| `the lines of <text>` | a list of text, split at line breaks, with no empty last line |
| `the letters of <text>` | a list of text, one letter for each character, in order |
| `<text> as a number` | a number, if any: nothing when the text is not a number written the usual way (below). For a choice, its place in its set (section 4.6) |

- Each `<text>` and `<number>` after `of` is a single value or a bracketed expression.
- `in upper case`, `in lower case` and `as a number` apply to the whole value before them, so `the length of the title in upper case` is refused: it asks to upper-case a number. Write `the length of (the title in upper case)`.
- Asking for more letters than there are gives the whole text. A negative count, or a fraction, is a problem (section 8.5).
- `the length of` means this only when what follows is text. A thing may still have a property called `length`. Where a property called `letters` is in view, `the letters of` a text could be read two ways, and is refused; the words `length`, `words`, `lines`, `letters`, `first`, `last`, `upper`, `lower` and `case` stay free for names.

Text conditions are in section 6.

```englishscript
Let the title be "The ""Lonely"" Mountain"
Say the length of the title.                         #> 21
Say the title in upper case.                         #> THE "LONELY" MOUNTAIN
Say the first 3 letters of the title.                #> The
Say the last 100 letters of "Smaug"                  #> Smaug
Say the number of items in the words of the title.   #> 3
For each letter in the letters of "Ice":
  Say letter.
#> I
#> c
#> e
Say ("12" as a number or else 0) + 1.                #> 13
Say "twelve" as a number.                            #> nothing
```

```refused
Say "12" as a number + 1.
```

**Text on several lines.** A text too long for one line, such as a question for a model, is written with `these lines:`, its lines indented under it:

```text
Let | Set ... be | to these lines:
The answer is these lines:
For <case>, use these lines:
  "<text>"
  "<text>"
```

- `these lines:` is only the whole value of `Let`, `Set`, `The answer is` or a `use` row of `Choose`, at the end of the sentence. Each line of its block is one quoted text, with fill-ins, and may end with a period; `""` is an empty line. The texts are joined with line breaks.
- `these` is not reserved. Where a name `these lines` is in view, `these lines` means it, as before.

```englishscript
Let the speaker be "Smaug".
Let the instructions be these lines:
  "Write one short sentence as {the speaker}."
  ""
  "Speak plainly.".
Say the number of items in the lines of the instructions.   #> 3
Say item 1 of the lines of the instructions.
#> Write one short sentence as Smaug.
```

```refused
Say these lines:
  "Too far."
```

`as a number` accepts, after taking away spaces, tabs and line breaks at either end: an optional minus sign (`"-5"`); then the digits 0 to 9, either all together (`"007"` is 7) or in groups of three after commas, the first group not starting with 0 (`"1,000"`, but not `"0,123"` or `"1,00"`); then, if there is one, a point and digits (`"2.5"`). Nothing else is a number: not `"+5"`, `"5."`, `".5"`, `"1e3"`, `"$5"`, `"5%"`, nor digits of another script such as `"٥"`.

#### Regular forms, and the exceptions

The language tries to say one thing one way. Where it does not, it is on purpose, and these are the places:

- **A verb's roles take expressions; a worked-out value's roles take single values.** `Move $10 + $5 from Gawain to Robin.` is fine, but `the change from ($10 + $10) for $12.50` needs its brackets, because a worked-out value is itself part of an expression, and `the bounty for Smaug + $5` must not be read as `the bounty for (Smaug + $5)`. A verb stands at the start of its own sentence, so nothing follows its last role.
- **`called` takes a bare name when a thing is described, and a text when one is made while running.** `There is a dragon called Smaug ...` gives a name the program can say; `There is a new dragon called "{the dragon}'s chick" ...` makes a name while running, which is text and can be built with fill-ins, and so `the dragon called "Smaug"` finds a thing by a text.
- **`the` is optional before a variable, and not used before a thing's name.** `the total` and `total` are the same variable; `Smaug` is never `the Smaug`, as in English, where a name takes no article. Inside a definition or a loop, `the <kind>` means the thing in view.
- **The text tests are written without `is`**: `contains`, `starts with`, `ends with`, `comes before`, and their opposites `does not contain`, `does not start with`, `does not end with`, alongside `not ... contains`.
- **A sentence that ends in a closing quotation mark needs no period** (section 1).

### 5.7 Finding a thing by name

```text
the <kind> called <text>
```

This finds the first thing of that kind with that name, ignoring capitals. It is `if any`, because there may be none. Removed things are not found.

```englishscript
Let the found be the dragon called "SMAUG"
If the found is not nothing:
  Say the found's age.                      #> 771
Say the dragon called "Puff"                #> nothing
```

### 5.8 Patterns in text

A pattern says what a piece of text looks like, once, and is then used by its name.

```text
A | An <name> looks like <piece>, <piece> ... and <piece>.
```

The pieces are matched one after another, in the order written, and are listed as a list is.

| Piece | Matches |
|---|---|
| a quoted text | exactly that text, capitals included |
| `a letter`, `a capital letter`, `a small letter` | one letter of any alphabet, or one of each case |
| `a digit` | one of 0 to 9 |
| `a space`, `a line break`, `a quote mark` | one space or tab; one line break; one `"`, `“` or `”` |
| `a character`, `any character` | any one character |
| `one of the characters of <text>` | any one of the characters of a quoted text |
| `a character other than <piece>` | any one character that a piece of one character does not match |
| `a letter or a digit`, `some letters or spaces` | either kind of character, in one place |
| `one of <piece>, <piece> or <piece>` | the first of the pieces that lets the rest match |
| another pattern, with `a` or `an` | that pattern |
| `the start`, `the end` | the start or the end of the text, matching no characters |
| `some letters`, `any number of spaces` | one or more, or none or more, as many as there are short of what the rest needs |
| `perhaps <piece>` | the piece if the rest still matches, or nothing |
| `3 digits`, `2 to 4 digits`, `at least 2 letters`, `at most 3 spaces` | that many, up to 10,000 |
| `any text` | any characters, as few as let the rest match |

- Only a piece of one character is counted, and its plural is its words with `s`: `letters`, `capital letters`, `digits`, `spaces`, `characters`, `quote marks`, `line breaks`.
- A pattern may use only the patterns described before it, named with `a` or `an`, never `the`, so `the start` and `the end` are always the pieces.
- **Naming a part.** `called the <name>` after a piece names the text it matched; `(number)` after the name reads it as a whole number, and is allowed only after digits. A part inside `perhaps` may match nothing, and is then nothing, so it is checked as any value that may be nothing. The parts of a pattern used inside another are not named in it. `called` after `one of ...` names what the whole `one of` matched.
- A pattern's name is new, and may not be a kind's, a variable's or a role's while it is in view, so `the <pattern>` always means the pattern, or, in a replacement or a case, the match.

| Use | Gives |
|---|---|
| `<text> matches a <pattern>` | yes if the whole text is one |
| `<text> contains a <pattern>`, `starts with a <pattern>`, `ends with a <pattern>` | yes if a part of it is one |
| `does not match`, `does not contain`, `does not start with`, `does not end with` | the opposites |
| `the <pattern> in <text>` | the first match from the left (the one that starts first), or nothing |
| `the <patterns> in <text>` | a list of every match, left to right, none overlapping |
| `<text> with each <pattern> replaced by <text>` | a new text, every match replaced; in the replacement, `the <pattern>` is the match being replaced |

- A quoted text may stand where a pattern is used, matching exactly itself: `the name with each "é" replaced by "e"`.
- A match is used where text is wanted as the text it matched, and its parts are reached with `'s`. It stays a match as the whole value of `Let`, or as the list of `For each`.
- `with each ... replaced by` applies to the whole value before it, as `in upper case` does. The replacement is one value or a bracketed expression.
- **A search never takes long.** Looking for a pattern reads the text once, from the left, and never goes back over it, whatever the text holds. So a program that looks through a long letter, a file or a model's reply for a pattern can't be made to hang by what the text happens to say. A pattern that would make each character too costly to read is refused when the program is read, as too large to search with: most often a large count, such as `at most 100 letters`, where `some letters` would do. Nothing in a program is ever read as the syntax of a regular expression, so a quoted text in a pattern always means just those characters.
- `a letter` is a letter of any alphabet, not a digit, a fraction or a numeral such as `½`, `²` or `Ⅷ`. After a count of 1 the piece may be written in the singular: `1 digit`, `at least 1 space`, `1 space or line break`. `0 digits` and `at most 0 digits` are refused, since they match nothing.
- A part may not be named after a kind (`called the knight`), as a role may not, since `the knight` would read as the kind.
- `the words of`, `the lines of`, `the letters of` and `the length of` keep their meaning (section 5.6) beside a pattern called `word` or `line`, whose matches are `the words in <text>`.

**A pattern as a type.** A pattern's name in brackets is a type wherever a type may be written: a property, a role, a variable, a worked-out value, and a reply asked for (`Ask`, `Ask the model`, section 7.8). Its values are matches.

```text
<text> as a | an <pattern>        the match, if the whole text is one, or nothing
```

- A text becomes a match only by matching. Where a match is wanted, a quoted text is checked when the program is read, and refused there if it does not match; any other text is refused, and is written `<text> as a <pattern>`, which may be nothing.
- A match is compared with a text, or with another match, by the whole text it matched.

```englishscript
An order code looks like "#" and 6 digits called the figures (number).
A ticket has an order (order code).
There is a ticket called Parcel whose order is "#123456".
Say Parcel's order's figures + 1.            #> 123,457
Let the code be "#654321".
Set Parcel's order to the code as an order code or else fail because "That is not an order code.".
Say Parcel's order.                          #> #654321
If Parcel's order is "#654321":
  Say "found"                                #> found
Say whether ("#12" as an order code is nothing).    #> yes
```

```refused
An order code looks like "#" and 6 digits.
A ticket has an order (order code).
There is a ticket called Parcel whose order is "#12".
```

```englishscript
A placeholder looks like "[", some letters or spaces called the label, and "]".
A location looks like some letters or spaces called the place, ":", some digits called the column (number), ",", and some digits called the row (number).
A greeting looks like the start, one of "hi", "hello" or "hey", and the end.

Let the spot be the location in "Pallet Town:5,2".
If the spot is not nothing:
  Say the spot's column + 1.                 #> 6
  Say the spot.                              #> Pallet Town:5,2
Let the line be "Hello [trainer], meet [rival starter]."
For each found in the placeholders in the line:
  Say the found's label.
#> trainer
#> rival starter
Say the line with each placeholder replaced by (the placeholder's label in upper case).
#> Hello TRAINER, meet RIVAL STARTER.
If "hey" matches a greeting and "hey you" does not match a greeting:
  Say "greeted"                              #> greeted
```

### 5.9 Reading a value as another type

Write `<value> as <type>` to read a value as another type. The conversion applies to the value immediately before `as`.

- Text can be read as a number, money, a percent, yes or no, a choice, or a pattern. Money may have a `$`; percentages have `%`. Yes or no accepts `yes`, `no`, `y` and `n`, without regard to capitals; choices also ignore capitals. A pattern must match the whole text. An unsuccessful reading gives nothing, so check it or use `or else` (section 2).
- A number and money can be read as each other, keeping the value. A choice can be read as its place in its set as a number; a number can be read as a choice at that place, or nothing if there is none.
- `as text` gives what `Say` would say, including a thing's name. Lists cannot be read as text. A number and a percent cannot be read as each other: use arithmetic to make the intended scale clear.

`<text> can be read as <type>` is a condition that holds when the reading would give a value. `cannot be read as` is its opposite.

```englishscript
Say "$5" as money or else $0.    #> $5
Say $5 as a number.              #> 5
Say "5%" as a percent or else 0%. #> 5%
If "hello" cannot be read as a number:
  Say "That is not a number."    #> That is not a number.
If "12" can be read as a number:
  Say "It is a number."          #> It is a number.
```

## 6. Conditions

A comparison starts with an expression and continues in one of these ways. `are` may be used in place of `is`, and `not` may follow either.

| Form | True when |
|---|---|
| `is <expression>` | The two are equal. Both sides must have the same type. |
| `is less than <expression>` | |
| `is more than <expression>`, `is greater than <expression>` | |
| `is at least <expression>` | |
| `is at most <expression>` | |
| `is divisible by <expression>` | Dividing leaves no remainder. Plain numbers only. |
| `is between <expression> and <expression>` | The value is at least the first and at most the second: both ends count. |
| `is <adjective>` | The adjective's definition holds. The left side must be a thing. An adjective that takes roles is followed by them (section 4.3). |
| `is nothing` | The value is missing (section 2). |
| `is [not] one of <value>, <value> or <value>` | A text or choice value matches one of the listed values, or does not. |
| `has a <property>`, `has no <property>` | The property is there, or is missing. Written without `is`. |
| `=`, `<`, `>`, `<=`, `>=` | The same comparisons as symbols. |
| `contains <text>` | The text on the left has the other inside it. Written without `is`. |
| `starts with <text>`, `ends with <text>` | |
| `comes before <text>`, `comes after <text>` | Order letter by letter, after folding capitals, by each character's code: alphabetical for the unaccented English letters, but not for accented letters, digits and marks, which fall where their codes put them. |

- Ordering comparisons work on numbers, money and percentages, and both sides must be the same type.
- `is` between two texts is exact, capitals included, and so are `contains`, `starts with` and `ends with`. All five text tests need text on both sides.
- `does not contain`, `does not start with` and `does not end with` are the opposites of the first three, as `not ... contains` is.
- A `yes or no` value is tested with `is yes` or `is no` (section 2).
- `between` is read this way only where it can't begin a name after `is`, and the `and` after its first value belongs to it: `If the row is between 26 and 29 and the column is 3:`. Where `between` is an adjective of the thing on the left, it is the adjective, as before; `If Gawain is between 2 and 5:` is then refused, with both readings.
- Ends written the wrong way round are not swapped: `is between 29 and 26` is simply never so.
- The linter suggests `between` for `is at least 26 and ... is less than 30` on one value, where both ends are whole numbers. It never mends it by itself, because for a fraction `less than 30` and `at most 29` differ.
- `is one of` compares text exactly, including capitals, or compares values of the same named set of choices. The listed values have the same type as the value being tested.
- Lists cannot be compared yet.
- Comparisons are joined with `and` or with `or`. `and` and `or` stop as soon as the answer is known: after a false part of `and`, or a true part of `or`, the rest is not worked out (so it may rely on what the earlier parts checked, section 2).
- **`and` and `or` cannot be mixed** in one condition unless brackets show which belong together.
- `not` in front reverses the one comparison, or the bracketed condition, that follows it. A `not` followed by `and` or `or` could turn round just its comparison or the whole chain, so it needs brackets: `If not Robin is brave and Gawain is brave:` is refused, with `(not Robin is brave) and Gawain is brave` and `not (Robin is brave and Gawain is brave)`. A `not` in front of the last comparison of a chain needs none: `If A and B and not C:`.

```englishscript
If Smaug is ancient and Norbert is not ancient:
  Say "adjectives"       #> adjectives
If Goblet's owner is Smaug and Gawain's purse is at least $300:
  Say "comparisons"      #> comparisons
If 12 is divisible by 4 and 12 is not divisible by 5:
  Say "divisible"        #> divisible
If Robin's courage is between 2 and 5 and Gawain's courage is not between 2 and 5:
  Say "between"          #> between
If (Smaug is ancient and Robin is brave) or Gawain is brave:
  Say "brackets"         #> brackets
If not Robin is brave:
  Say "not"              #> not
If 2 + 2 = 4 and 3 < 4 and 4 >= 4:
  Say "symbols"          #> symbols
If "apple" comes before "Banana" and "Smaug" starts with "Sm":
  Say "text"             #> text
If "Oak" is one of "Oak", "Misty" or "Brock":
  Say "known"            #> known
```

```refused
If Smaug is ancient and Robin is brave or Gawain is brave:
  Say "Which way?"
```

```refused
If not Robin is brave and Gawain is brave:
  Say "Which way?"
```

## 7. Actions

### 7.1 Variables

```text
Let [the] <name> [(<type>)] [always] be <expression>.
```

- A variable takes the type of its first value and keeps it.
- A type in brackets says what the variable may hold. It is needed when the first value is `nothing`, and optional otherwise.
- A variable made with `always` cannot be changed afterwards.
- A variable made at the top level lasts for the rest of the program; one made inside a block lasts to the end of that block.
- The value may be a new thing: `Let the chick be a new dragon ...` (section 7.5).

```englishscript
Let the tax rate always be 10%.
Let the winner (knight, if any) be nothing.
Say the tax rate of $50.       #> $5
Say the winner.                #> nothing
Set the winner to Gawain.
Say the winner's purse.        #> $300
```

```refused
Let the tax rate always be 10%.
Set the tax rate to 12%.
```

### 7.2 Changing things

```text
Set <target> to <expression>.
Add <expression> to <target>.
Subtract <expression> from <target>.
Multiply <target> by <expression>.
Divide <target> by <expression>.
```

A target is a variable made with `Let`, or a stored property of a thing. The new value must have the target's type. These cannot be changed: a worked-out property, a `name`, a role of a verb, the noun of a `For each`, and a variable made with `always`. A stored adjective is changed with `Now` (section 4.3).

A `Set` can choose an exception to its base value:

```text
Set <target> to <base>, except:
  Use <result> for <key> [when <condition>].
  ...
```

The base is worked out once. The cases are considered in order against that original value; the first matching key whose condition, if present, holds supplies the result. If none matches, the base is used. Each key is worked out only when its case is reached, its condition only when the key matches, and its result only when that case is selected. The selected value is assigned once, using the usual `Set` rules. Keys must be comparable with the base, and results must fit the target's type. The target can also be a list item (`Set item 1 of the scores to ...`).

```englishscript
Let the score be 0.
Set the score to 10, except:
  Use 20 for 10 when the score is 0.
  Use 30 for 10.
Say the score.                     #> 20
```

`Add <text> to the file <text>.` is a different sentence (section 7.7). Text cannot be added up, so the two are never confused. When the target is a list, `Add` puts the value at its end, and `Remove <value> from <list>.` takes one out (section 2, "Lists").

```englishscript
Let the total be 10.
Add 5 to the total.
Subtract 1 from the total.
Multiply the total by 2.
Divide the total by 4.
Say the total.                    #> 7
Set the total to 0.
Add $100 to Robin's purse.
Say Robin's purse.                #> $120
Set Goblet's owner to Norbert.
Say the hoard of Norbert.         #> $3,000
```

```refused
Set Smaug's hoard to $5.
```

```refused
Let the total be 1.
Let the total be 2.
```

### 7.3 Saying

```text
Say <expression>.
Say a blank line.
```

Says one line. A thing is said as its name. `Say a blank line.` says an empty line, as `Say ""` does. It is read this way only as the whole sentence; where a name `blank line` is in view, it is refused with both readings.

```englishscript
Say "Before."             #> Before.
Say a blank line.         #>
Say "After."              #> After.
```

### 7.4 Examples

```text
For example[,] <condition>.
```

An example is a test. If the condition is false when the sentence is reached, the program stops. For a single comparison, the message also gives the actual value of the left side.

To check a file's examples apart from its other work:

```text
python -m englishscript my_program.english --test
```

- The program is carried out with nothing said, nothing asked (an `Ask` finds that input has ended, so the program ends quietly there, section 7.6), no model listening (every `Ask the model` and `Judge` is the problem `no model`, so a program with a fallback in `If that fails:` goes on, and one without stops there; section 7.8), and no file written (`Write` and `Add ... to the file` do nothing; files are still read). A library is not left running afterwards.
- Every `For example` that is reached is reported with its line and whether it held. One that does not hold shows its "In fact" line, and the run goes on to the next, instead of stopping.
- It ends with a count, and with status 1 if any example did not hold, or if a problem stopped the program; otherwise 0.
- A program, a page or a tool can do the same with `Program.test()` (`englishscript.compile_source(...).test()`), which gives back the examples reached, in order, each with `file`, `line`, `sentence`, `held` and `fact`.

```englishscript
For example, the hoard of Smaug is $3,500.
For example Norbert is not ancient.
```

```refused
For example, the hoard of Smaug is $1.
```

### 7.5 Making and removing things

```text
There is a new [<adjective>]... <kind> [called <text>] [whose <property> is | are <expression>]... .
Let [the] <name> be a new [<adjective>]... <kind> [called <text>] [whose ...]... .
Inside <thing>:
Remove <thing>.
Remove <thing> and everything inside it.
```

- `whose <property> are <expression>` is accepted for a plural `some` property (such as `whose words are a list of "A" and "B"`). After a singular property, `is` is required.
- **`Inside <thing>:`** opens a block in which each thing created (`There is ...` or `Let ... be a new ...`) automatically sets its unique property of `<thing>`'s kind (or an ancestor kind) to `<thing>`. `Inside` blocks may nest, and `Inside` does not leak into called verbs or reactions.
- **`Remove <thing> and everything inside it.`** removes every thing whose property points at `<thing>` (recursively, innermost first) together with `<thing>`, atomically: if a rule or an outside reference refuses any removal, nothing is removed.

- `There is a new` may be used anywhere except inside `To work out`, including inside verbs and loops.
- `a new <kind>` may only be the whole value of a `Let`. To use a new thing afterwards, make it that way.
- The name is a text value, so it can be built with fill-ins. If no name is given, it is the kind and a number counting every thing of that kind made so far, such as `dragon 3`. Names of new things need not be different; find one with `the <kind> called` (section 5.7).
- The `whose` parts follow the rules of section 4.2, and the kind's rules are checked.
- `Remove` takes a thing out of the world. It leaves every group and every list property. A property marked `if any` that pointed at it becomes nothing.
- `Remove <value> from <list>.` is another sentence, told apart by its `from`: it takes an item out of a list (section 2).
- **`Remove` is refused while a required property of another thing points at the thing.** This is a problem (section 8.5) that names what still depends on it.
- A removed thing can still be said and compared, but using its properties or adjectives, changing it, making something point at it, or using it as the owner of a group (`the saddles of h`) is a problem.
- A variable, a role or a list may go on holding a thing that has been removed: it does not become `nothing` as an `if any` property does. Using it is then found only while running, as the problem `a removed thing` (section 8.5).
- A `For each` that has already started does not visit a thing removed before its turn (section 8.2).
- Like using a verb, `Remove` cancels every check for nothing that relied on a property (section 2), because it may have made one nothing.

```englishscript
To hatch for a dragon:
  Let the chick be a new dragon called "{the dragon}'s chick" whose age is 0.
  Say "{the chick} hatches."

Hatch for Smaug.                              #> Smaug's chick hatches.
There is a new dragon whose age is 5.
Say the number of dragons.                    #> 4
Let the found be the dragon called "dragon 4"
If the found is not nothing:
  Remove the found.
Remove Norbert.
Say the number of dragons.                    #> 2
```

Refused while running, because two treasures belong to Smaug:

```refused
Remove Smaug.
```

### 7.6 Asking

```text
Ask <text> and let [the] <name> (<type>) be the reply.
```

- The type may be `text`, `number`, `money`, `percent` or `yes or no`. It is required.
- This makes a variable, as `Let` does, so the name must be new.
- If the reply cannot be read as that type, a short message says what is wanted and the question is asked again. Numbers are read as they are written in a program (`1,000`, `2.5`); money with or without `$`; a percentage with `%`; `yes`, `no`, `y` or `n` in any capitals. Text is kept exactly as typed.
- The question is shown followed by a space, and the reply is read from the keyboard. If there is nothing more to read, the program ends quietly, as `End the program.` does.
- `Ask` is refused inside `To work out`.

```text
Ask "How old is the dragon?" and let the age (number) be the reply.
Ask "Shall we go on?" and let ready (yes or no) be the reply.
```

### 7.7 Files

```text
the text of the file <text>          the whole file, as text
the lines of the file <text>         a list of text, split at line breaks, with no empty last line
Write <text> to the file <text>.     replaces what the file held
Add <text> to the file <text>.       puts exactly that text at the end; write {new line} to end a line
```

- The name of a file is text. A name without a folder means the folder the program is run from.
- Files are read and written as UTF-8.
- A file that cannot be read or written is a problem (section 8.5).
- `Write` and `Add` are refused inside `To work out`; reading is allowed there.

```text
Write "eggs{new line}" to the file "shopping.txt"
Add "milk{new line}" to the file "shopping.txt"
For each item in the lines of the file "shopping.txt":
  Say "- {the item}"
```

### 7.8 Asking a model, and judging

```text
Ask the model <text> [about <value>] and let [the] <name> (<type>) be the reply.
Judge <text> about <value> and let [the] <name> (percent) be the chance.
Judge <text> about <value> and let [the] <name> (<set of choices>) be the verdict.
Judge <text> about <value> and let [the] <name> (<set of choices>) be the verdict
      and [the] <name> (percent) be the likelihood.
Judge <text> about <value> and let [the] <name> (<set of choices>) be the grade
      [and [the] <name> (percent) be the likelihood].
For a | an <set of choices>, <choice> means <text>.
```

A running program may ask a model, as it may ask a person with `Ask` (section 7.6). There are two sorts of model, and a sentence for each:

- **A model that writes** answers `Ask the model`. What it writes is read as the type in brackets, by the same reader that reads a person's reply.
- **A model that judges** answers `Judge`. It writes nothing: it gives how likely something is, or how likely each of a set of choices is, and the program decides what to do with that in ordinary sentences, with `If`.

**What this changes, and what it does not.** The compiler is as deterministic as before, and has no model in it: every sentence still has exactly one meaning, and the same program is compiled the same way every time. A model is something the program asks while it runs, and what comes back is checked against the type asked for, or is a problem a `Try` can recover from. A program that asks a model is as repeatable as the model, exactly as a program that asks a person is as repeatable as the person.

Who answers is decided by whoever runs the program, never by the program: `python -m englishscript program.english --model SPEC` (the listeners that come with EnglishScript are described in `englishscript/models.py`), or `Program.run(..., model=..., judge=...)` from Python. When nothing is listening, which is the case by default and always with `--test` (section 7.4), every question to a model is the problem `no model`, whose text is `No model is listening.`; a program can catch it and ask a person instead.

**Waiting for a reply in a browser.** A Python host can use `await program.run_async(model=listener, on_world=ready)`. The host supplies an awaitable listener with the same four arguments as the synchronous model listener. The `ready` callback receives the world before the first sentence runs. When a direct, top-level `Ask the model` is waiting, the host can deliver input through `world.event`. The reply resumes execution at that question and retains earlier changes and output. This runner refuses model questions inside blocks, verbs or worked-out values. Other sentences, including loops and calls to a synchronous judge, run synchronously.

**Asking a model**

Both `Ask the model` and `Judge` accept `about the image in the file <text>`. The program loads a local PNG or JPEG (up to 16 MiB) when the question runs. The Jev, OpenAI and Anthropic listeners send the image itself. A Python listener receives an `ImageState` with `format`, `data` and `name`. Ordinary text paths and a page library picture still have their usual text and object meanings. A transcript identifies an image by format and SHA-256 digest.

- `the model` is recognised by its place, straight after `Ask`; `model` is not reserved. While a name in view starts with the word `model` (a variable, a role, a thing, a worked-out value or a kind), `Ask the model ...` is refused, because it could also ask a person about what that name holds. Rename it.
- The question is text, with fill-ins as in any text.
- `about <value>` hands over what the question is about: a text, or a thing. A thing is handed over written out, in this layout: a first line `<kind> called <name>`, then one line `<property>: <value>` for each stored property, in the order the kind lists them. Each value is said as `Say` says it; a property that is a thing is given by its name; a missing value is `nothing`; a list is written as a list is written in a program, `a list of 3, 8 and 5`, or `an empty list`. Its adjectives and worked-out properties are not handed over: to hand one over, fill it into the question.
- The type may be `text`, `number`, `money`, `percent`, `yes or no`, a set of choices (section 4.6), a pattern (section 5.8), or a list of text, numbers, money or percentages. It may not be a kind: ask for a name as text, and find the thing with `the <kind> called` (section 5.7). With `, if any`, the model may answer `nothing`, and the variable is then nothing.
- **A reply typed by a pattern** must match the whole pattern, once spaces and line breaks at either end are taken away; the value is a match, whose parts are reached with `'s`. A reply that doesn't match is asked for again, and the model is told, in the pattern's own words: `It should look like "#" and 6 digits.` After the third try it is `a bad reply`. With `, if any`, a reply of `nothing` gives nothing, even where the pattern could match it. Whoever listens is told what the reply should look like: the question's shape still says `text`, with one more entry, `pattern`, holding the pattern's pieces as the program writes them. Every other question is sent and recorded as before, so recorded transcripts still replay.
- A long question is written with `these lines:` (section 5.6) in a `Let`, and asked by its name.
- The reply is read as a person's reply is (section 7.6): a number as section 2 writes them, money with or without `$`, a percentage with `%`, `yes`, `no`, `y` or `n`. A choice is one of the choices as they were written, whatever its capitals. A list is one item to a line; blank lines are passed over. Text is kept as it came.
- If the reply cannot be read as the type, the model is asked again, and told what was wrong, up to two more times. After that it is the problem `a bad reply`, whose text says what was wanted and quotes the reply: `The model's reply could not be read as a number, such as 7 or 2.5: "about seven"`.
- A model that refuses to answer, or whose answer is cut short, gives no reply. That is `a bad reply` too: `The model gave no reply: it refused to answer, or its answer was cut short.`
- Like `Ask`, it makes a variable, so the name must be new, and it is refused inside `To work out`: asking is not working out.

**Judging**

- `about` is required: a judgement takes text, a thing, or an image from a file as described above.
- With `the chance`, the question is a statement or a yes-or-no question, and the value is how likely it is to be so, from 0% to 100%.
- **Bands on a chance.** A chance or a likelihood straight from a `Judge`, and not changed since, is known to lie from 0% to 100%, as a value is known to be there after a check for nothing (section 2). So cases on it in a `Depending on` (section 8.1) that cover 0% to 100% need no `Otherwise`: `For less than 30%`, `For 30% to 70%` and `For more than 70%` cover every chance, since cases are compared on exact values and 70.5% is `more than 70%`. Bands that leave a gap, such as `30% to 70%` then `at least 71%`, are allowed, and the linter names the gap: `No case takes a chance of more than 70% and less than 71%.` Any other percentage has no bounds, and its cases need `Otherwise` as numbers do.
- With `the verdict`, the question is one whose answer is one of the choices of the set in brackets, and the value is the likeliest choice. If two are equally likely, the one written first in the set wins. `the likelihood`, if it is asked for, is how likely that choice is: the judge's own figure for it, not a second opinion.
- With `the grade`, the set of choices is a scale, in the order it was written (section 4.6), and the value is worked out from the chances, not picked: the choices are numbered 0, 1, 2 ... in the order written, the mean of those numbers is taken, each weighted by its choice's chance, and the grade is the choice whose number is nearest that mean. A mean exactly halfway between two choices goes to the higher one. `the likelihood`, if asked for, is the chance of the choice given as the grade. Whoever judges is told that the set is a scale.
- A verdict and a grade differ on a split answer. With `A level is one of low, middle or high.` and the chances `low` 0.45, `middle` 0.10, `high` 0.45, the verdict is `low` (a tie goes to the choice written first), and the grade is `middle` (the mean is 1), with a likelihood of 10%.
- What comes back is checked. A chance must be a number from 0 to 1. A verdict or a grade must give a chance from 0 to 1 to every choice of the set and to nothing else; the chances need not add up to exactly 1, but for a grade they may not all be 0. Anything else is `a bad reply`. A judgement is not asked for again.
- `Judge`, `the chance`, `the verdict`, `the grade` and `the likelihood` are recognised by their places; none of them is reserved. If the program has taught a verb `judge`, a sentence that starts with `Judge` and ends with `be the chance`, `be the verdict`, `be the grade` or `be the likelihood` could be either, and is refused. Rename the verb.
- **Judgements put together.** Consecutive `Judge` sentences in the same block, about the same state written the same way (capitals and spaces aside), may be put to the judge together, in one request, when whoever runs the program has connected a judge that takes several at once (`judges`, section 10). A sentence that reads a name set by an earlier one of them (in its question or what it is about) starts a new group. This never changes the result: the questions are independent, and each gets the answer it would have got alone. The answers are checked in the order of the sentences, and the first that can't be used is the problem, at its own sentence, after the sentences before it have kept their answers; `no model` arises at the first sentence. With no such judge connected, each sentence is put to the judge by itself, in order.

**One answer per question**

The meanings attached to the choices are part of a judgment's identity. Two chapters may have private choices with identical names and different meanings. Each gets its own judgment. A choice word shared by two sets keeps the meaning given for each set. In the same way, a reply typed by a pattern is told apart by which pattern it is, its file and name, not by its words: two patterns written alike are two questions. Recorded questions also distinguish reply types, verdicts and ordered grades. A recording preserves recoverable provider errors and their order, so repeating a failed question inside a fallback replays the same branch. Transcripts written before typed request metadata was introduced can still be replayed in their original order.

Within one run, the same question to a model about the same state, wanting the same type of reply, is asked once: a later asking gets the earlier answer, and the model is not asked again. The same holds for a judgement: the same question, about the same state, with the same choices and of the same sort (chance, verdict or grade). The question and the state are compared as they were worked out, after the fill-ins. A reply that could not be read and was asked for again is not kept; only the answer that was finally read. A failed `Try` does not forget an answer: like a file written, an answer is outside the world. One sentence means one thing, and a question asked twice about the same thing should not get two answers in one run. A program that wants a fresh answer asks a different question, or about a different state.
- A choice may be given a meaning for the judge, at the top level, after its set is described: `For a team, returns means "the customer wants to send something back".` Each choice may have one meaning, in plain text without braces; each is optional. The meanings are handed to whoever judges, with the choices. They change nothing else.

One question per judgement, and ordinary code around it: that is the whole design. A judgement gives a figure; the program decides, in sentences anyone can read, what is likely enough to act on, what a person should look at, and what to hand over. With nothing listening, as when this document is checked, each of these takes its `If that fails:` way:

```englishscript
A team is one of sales, support or returns.
For a team, returns means "the customer wants to send something back".
A letter has a wording (text) and a sender (text).
There is a letter called Ticket whose wording is "The jug came broken. I want my money back." and whose sender is "Ann".

To route a letter:
  Try:
    Judge "Which team should handle this?" about the letter and let the team (team) be the verdict and the certainty (percent) be the likelihood.
    If the certainty is at least 90%:
      Say "{the letter} goes to {the team}."
    Otherwise if the certainty is at least 60%:
      Ask "Send {the letter} to {the team}?" and let the agreed (yes or no) be the reply.
      If the agreed is yes:
        Say "{the letter} goes to {the team}."
      Otherwise:
        Say "{the letter} goes to a person to sort."
    Otherwise:
      Say "{the letter} goes to a person to sort."
  If that fails:
    Say "{the letter} goes to a person to sort, because: {the problem}"

To screen a letter:
  Try:
    Judge "The writer is angry." about the letter and let the anger (percent) be the chance.
    Judge "Does the writer want money back?" about the letter and let the refund (percent) be the chance.
    Let the urgency be (the anger + the refund) / 2.
    If the urgency is at least 75%:
      Say "Call {the letter's sender} today."
  If that fails because of no model:
    Say "No one to judge {the letter}; it waits its turn."
  If that fails because of a bad reply:
    Say "{the letter} goes to a person to sort."

To weigh a letter:
  Try:
    Judge "Is the writer asking for a refund?" about the letter and let the asking (percent) be the chance.
    Depending on the asking:
      For less than 30%:
        Say "{the letter}: not a refund."
      For 30% to 70%:
        Say "{the letter}: held for a person."
      For more than 70%:
        Say "{the letter}: a refund request."
  If that fails because of no model:
    Say "{the letter} waits for a judge."

Route Ticket.      #> Ticket goes to a person to sort, because: No model is listening.
Screen Ticket.     #> No one to judge Ticket; it waits its turn.
Weigh Ticket.      #> Ticket waits for a judge.
```

A reply in a shape the program can check, with nothing listening:

```englishscript
An order code looks like "#" and 6 digits called the figures (number).
A letter has a wording (text).
There is a letter called Query whose wording is "Where is order #123456?"
Let the question be these lines:
  "What is the order number in this letter?"
  "Answer with the order number alone."
Try:
  Ask the model the question about Query and let the order (order code, if any) be the reply.
  If the order is not nothing:
    Say "Looking up order {the order's figures}."
If that fails because of no model:
  Say "No one to read {Query}."            #> No one to read Query.
```

Asking a model, with a person as the fallback:

```englishscript
A letter has a wording (text) and a sender (text).
There is a letter called Ticket whose wording is "Where is my order?" and whose sender is "Ann".
Try:
  Ask the model "Write one line of thanks to the sender." about Ticket and let the thanks (text) be the reply.
  Say the thanks.
If that fails:
  Say "Thank you, {Ticket's sender}."     #> Thank you, Ann.
```

```text
Ask the model "How many items does this order have?" about the order and let the count (number) be the reply.
Ask the model "Which mood is this letter in?" about the letter and let the feeling (mood) be the reply.
Ask the model "List the dates in this text." about the letter and let the dates (list of text, if any) be the reply.
```

Refused: a reply can't be a kind.

```refused
Ask the model "Which dragon is oldest?" and let the eldest (dragon) be the reply.
```

Refused: a judgement is always about something.

```refused
Judge "Is it raining?" and let the rain (percent) be the chance.
```

A grade and a verdict on the same scale, with nothing listening:

```englishscript
A level is one of low, middle or high.
Try:
  Judge "How hungry is this dragon?" about Smaug and let the guess (level) be the verdict.
  Judge "How hungry is this dragon?" about Smaug and let the hunger (level) be the grade and the sureness (percent) be the likelihood.
  Say "{the guess}, {the hunger}, {the sureness}"
If that fails:
  Say the problem.                  #> No model is listening.
```

Refused: a likelihood goes with a verdict or a grade.

```refused
Judge "Is Smaug angry?" about Smaug and let the anger (percent) be the chance and the sureness (percent) be the likelihood.
```

Refused: `calm` is not one of the choices.

```refused
A team is one of sales, support or returns.
For a team, calm means "nothing to do".
```

Refused: a variable called `model` is in view, so the sentence could ask a person the question it holds.

```refused
Let the model be "Which colour?"
Ask the model "Which colour?" and let the colour (text) be the reply.
```

## 8. Blocks

### 8.1 If

```text
If <condition>:
Otherwise if <condition>:
Otherwise:
```

Any number of `Otherwise if` parts may follow an `If`, and at most one plain `Otherwise`, which comes last. Only the first part whose condition holds is carried out.

```englishscript
Let the score be 7.
If the score is more than 9:
  Say "high"
Otherwise if the score is more than 5:
  Say "middling"     #> middling
Otherwise:
  Say "low"
```

### Choosing an action by value

```text
Depending on <subject>:
  For <case>, <case> or <case>:
    <sentences>
  Otherwise:
    <sentences>
```

EnglishScript reads the subject once. If it is text, use quoted cases with the exact spelling and capitalization. If it is a named choice, use members of its set. EnglishScript runs the block of the first case that holds, then continues after the whole statement. A final `Otherwise` block handles unmatched values. Without it, an unmatched value skips all the blocks.

- **Several subjects.** `Depending on <value> and <value> [and <value>]:` reads each once. Each case writes one value for each subject, joined by `and`, in the same order. Where a list has more than one such case, each goes in brackets: `For (win and "Brock") or (win and "Misty"):`. Without them, `and` beside `or` could be heard more than one way, so the case is refused.
- **`anything`** stands for any value of its subject. It is read this way only as a case's value; where `anything` is one of the subject's choices, it is that choice.
- **Numbers.** A subject may be a number, money or a percentage. A case is one written out, `<number> to <number>` (both ends counted), or `more than`, `less than`, `at least` or `at most` and a number written out.
- **Patterns.** A text subject may be matched against a pattern (section 5.8): `For a placeholder:` holds when the whole text matches, and inside the block `the placeholder` is the match. A case names its match only when it has one pattern: `For a placeholder or a location:` names neither.
- **A condition.** `, when <condition>` after a case's values adds a test: the case is taken only when its values match and its condition holds.
- **Order.** Cases are tried from the top, and the first that holds is taken. A case that can never be taken is refused, naming the case above that takes it: the same values twice with no `when` between, values under an `anything` or a range above, the same pattern twice, or a text that a pattern above matches. Whether one pattern takes everything another would is not checked.

```englishscript
A mood is one of sleepy, grumpy or cheerful.
Let the feeling be sleepy.
Depending on the feeling:
  For sleepy or grumpy:
    Say "Good morning".                 #> Good morning
  Otherwise:
    Say "Hello!".
Depending on "Misty":
  For "Oak" or "Red":
    Say "Pallet Town".
Say "Done".                             #> Done
```

```englishscript
An outcome is one of win, fainted or caught.
To report an outcome (outcome) against a challenger (text):
  Depending on the outcome and the challenger:
    For (win and "Brock") or (win and "Misty"):
      Say "You earned a badge!".
    For win and anything:
      Say "You won!".
    For fainted and anything, when Robin's courage is more than 1:
      Say "Choose your next knight.".
    Otherwise:
      Say "You blacked out!".
Report win against "Misty".             #> You earned a badge!
Report win against "Oak".               #> You won!
Report fainted against "Oak".           #> Choose your next knight.
Depending on Gawain's courage:
  For less than 3:
    Say "timid".
  For 3 to 7:
    Say "steady".
  Otherwise:
    Say "bold".                         #> bold
```

```refused
An outcome is one of win, fainted or caught.
To report an outcome (outcome) against a challenger (text):
  Depending on the outcome and the challenger:
    For win and "Brock" or win and "Misty":
      Say "You earned a badge!".
```

```refused
Depending on Gawain's courage:
  For 1 to 10:
    Say "any".
  For 5:
    Say "never reached".
```

### 8.2 For each

```text
For each [<adjective>]... <kind> [of <thing>] [whose <property> <comparison> [and whose ...]...]:
```

This is a group (section 5.5) written in the singular. Inside the block the current thing is `the <kind>`, and it is in view for pronouns. Things are visited in the order they were created, and the group is settled when the loop starts. A thing removed (section 7.5) before its turn comes is not visited.

A `For each` is refused when its kind is already in view, because `the <kind>` would then mean two things.

```englishscript
For each brave knight:
  Say the knight.
#> Gawain
For each treasure of Smaug whose worth is less than $1,000:
  Say "{its name} is small."
#> Cup is small.
```

The loop's thing can also be given a name of its own:

```text
For each <name> in <group, in the plural>:
For each <name> in <list>:
```

- The group is written as in section 5.5, in the plural. Inside the block the current thing is `the <name>`, and it is in view for pronouns. This lets a loop run over a kind that is already in view. As above, a thing removed before its turn comes is not visited.
- Over a list (section 2), the items are visited in order, each one as `the <name>`. An item that is a thing is in view for pronouns.
- The name must be new.

```englishscript
To greet a dragon:
  For each rival in dragons whose age is more than 0:
    If the rival is not the dragon:
      Say "{the dragon} glares at {the rival}."

Greet Norbert.                   #> Norbert glares at Smaug.
For each word in the words of "fire and smoke":
  Say the word in upper case.
#> FIRE
#> AND
#> SMOKE
```

```refused
To greet a dragon:
  For each dragon in dragons:
    Say "Hello."
```

### 8.3 Repeat and While

```text
Repeat <expression> times:
While <condition>:
```

`Repeat` needs a whole number that is not negative. `While` is stopped after 1,000,000 rounds.

```englishscript
Repeat 2 times:
  Say "Again."
#> Again.
#> Again.
Let the fuse be 3.
While the fuse is more than 0:
  Subtract 1 from the fuse.
Say the fuse.      #> 0
```

### 8.4 Stopping early

```text
Stop.                  ends the verb, or the reaction, being carried out
Stop repeating.        ends the loop around this sentence
Stop at this <noun>.   ends the named For each loop
Skip this <noun>.      goes on to the next thing in a For each
Skip this round.       goes on to the next round of a Repeat or While
End the program.
```

- `Stop.` is refused outside a verb or a reaction (section 9.5). Inside `To work out` (section 9.3), use `The answer is`.
- `Stop at this <noun>.` ends the `For each` named by its own noun or name, even from a nested loop: in `For each rival in knights:`, `Stop at this rival.` ends that loop. Leaving a `Try` this way is not a failure; its `Either way:` still runs. It is refused inside `For each ... at the same time`, whose strands do not run one after another.
- `Skip this <noun>.` names its loop by the loop's noun, or by the name given in `For each <name> in ...`, so it is clear in nested loops.
- `Stop repeating.` and `Skip this round.` are refused when more than one loop is around the sentence, because they could mean either. Move the inner loop into its own verb and use `Stop.` there.
- A loop written outside a verb is not "around" the sentences inside that verb, nor around the sentences of a reaction.

A block that ends in one of these sentences, in `The answer is` (section 9.3), or in `Fail because` (section 8.5), **always leaves**; so does a block that ends in an `If` with an `Otherwise` whose every branch always leaves, or in a `Try` whose two blocks both always leave. An `If` whose block always leaves works as a guard: the sentences after it can rely on its condition having been false (section 2, "Nothing").

A round of a loop can end at a `Skip`, and the loop itself at a `Stop repeating`, part way through the block. A check for nothing is only relied on in the next round, or after the loop, if it held at every such point.

```englishscript
To check a knight:
  If the knight is not brave:
    Say "{the knight} stays home."
    Stop.
  Say "{the knight} rides out."

Check Robin.                     #> Robin stays home.
Check Gawain.                    #> Gawain rides out.

For each treasure:
  If the treasure's worth is less than $1,000:
    Skip this treasure.
  Say the treasure.
#> Goblet

Let the count be 0.
Repeat 10 times:
  Add 1 to the count.
  If the count is 3:
    Stop repeating.
Say the count.                   #> 3

Say "Goodbye."                   #> Goodbye.
End the program.
Say "This is never said."
```

```refused
For each dragon:
  For each treasure of the dragon:
    Stop repeating.
```

```refused
Stop.
```

### 8.5 Recovering from a problem

```text
Try:
Try within <time> [while <condition>]:
Try while <condition>:
If that fails because of a | an <kind of problem> [or a | an <kind of problem>]...:
If that fails:
Either way:
A | An <name> is a kind of problem.
Fail because <text>.
Fail because of a | an <kind of problem>[, saying <text>].
Fail again.
the problem
the problem is [not] a | an <kind of problem>
```

- `Try:` carries out its block. If a problem arises, the rest of the block is abandoned and the clause that catches it is carried out. At least one `If that fails` clause follows the `Try` directly: any number of `If that fails because of ...:`, then perhaps one plain `If that fails:`, which comes last.
- **Catching one kind of problem.** `If that fails because of <kind>:` catches only problems of that kind, and `or` joins more kinds: `If that fails because of a missing file or a bad reply:`. As many of these clauses as needed follow the `Try`, one after another, and at most one plain `If that fails:` comes last, for every other kind. The first clause whose kind fits is carried out, and only that one. A problem that no clause catches goes on out of the `Try` unchanged, as `Fail again.` would pass it on, after the world is put back. A kind named twice is refused, and so is a kind of the program's own named after `a failure`, which already catches it: the later clause could never be carried out.
- **A program's own kinds.** `A missing move is a kind of problem.`, at the top level of a file, names a kind of problem of the program's own. Its name is words, with `a` or `an` before it, and it is used with the same article. `Fail because of a missing move, saying "..."` raises one, with that text as `the problem` (without `saying`, the text is the kind's name: `A missing move.`). Each such kind is a kind of `a failure`: `the problem is a failure` holds for it, and a clause for `a failure` catches it. Only a program's own kinds can be raised: the language's own kinds in the table below are raised only by the language. A kind of problem is shared between chapters like any other name (section 9.6).
- These names are set aside for kinds of problem the language will raise, so no program can name a kind of problem so: `no web`, `a missing page`, `a refused request` and `a failed request`. Nor can a program's own kind start with `no`, or take a name of the table below.
- **A time limit.** `Try within 20 seconds:` is a `Try` whose block is abandoned, at the wait it has reached, once the time is up; the problem is `a timeout`. `Try while <condition>:` tests the condition when the block starts and each time its work comes back from a wait (section 12.2), and abandons the block there once the condition no longer holds; the problem is `an interruption`. The condition is not watched in between: a long `Wait`, or a person slow to answer, is not cut short. It reads the world as other strands see it. The two go together: `Try within 20 seconds while Talk's phase is waiting:`. If the time is up at the same wait at which the condition fails, the problem is `an interruption`. These two problems belong to the `Try` that raised them: a `Try` inside its block does not catch them, though its `Either way:` still runs. `within` is not reserved: it is read so only straight after `Try`.
- **Held changes.** In a program that starts strands (section 12: `Meanwhile`, `At the same time`, `Whichever` or `Every`, or a library that keeps the program going, as a page does), a `Try` whose block may wait holds its changes: its own sentences see them, and no other strand does until the block ends well. They are then applied at once, as one step: the rules are checked, and the reactions run. If a rule would be broken, nothing is applied, and the `Try` has failed with `a broken rule`. If the block fails, or is abandoned, its held changes are dropped. A held `Add` is kept as the amount added, so another strand's change in between is not lost; a held `Set` writes its value. A `Try` inside a held block keeps its changes in the outer block's held set. A `Try` whose block can't wait, or in a program with no other strands, works as described above.
- `Either way:` may follow the `If that fails:` block, at the same indent. Its block is carried out after the `Try` and its `If that fails:`, whether the `Try` failed or not, and however they end: normally, by a problem that goes on out of `If that fails:`, or by `Stop.`, `Skip`, `Stop repeating.` or `The answer is` leaving them. It is not carried out when the program is ending (`End the program.`, or a problem that always ends the program). A problem inside `Either way:` is an ordinary problem at that point. `either` is not reserved: it is read this way only at the start of a sentence followed by `way`.
- **A failed `Try` leaves the world as it was.** Every change its block made is undone: to properties, to stored adjectives, to variables that existed before the `Try`, and to which things exist, including changes made by verbs it used and by reactions it set off (section 9.5). What was said, asked or written to a file stays. Putting things back does not set off reactions.
- Inside `If that fails:`, `the problem` is text saying what went wrong. It means nothing anywhere else.
- A problem also has a **kind**, which `the problem is a broken rule` (or `is not`) tests, inside `If that fails:`. The kinds are in the table below.
- `Fail because <text>.` raises a problem of the program's own, of the kind `a failure`.
- `Fail again.`, inside any `If that fails` block, passes the same problem on, with its kind and its text unchanged, to the `Try` around this one, or ends the program if there is none.
- `Stop.`, `Skip`, `Stop repeating.`, `The answer is` and `End the program.` leaving a `Try` are not failures. They leave as usual, and the changes stay.
- For checks for nothing, the two blocks count like the branches of an `If`: after the `Try`, nothing that either block may have changed is relied on.

These problems can be recovered from. The text is what `the problem` holds, with `...` where a name, a number or a rule is filled in:

| Kind | When | `the problem` |
|---|---|---|
| `a broken rule` | a change, a new thing or a removal would break a `never` or `always` rule | `That would break a rule: "..."`, `... would break a rule: "..."` (a new thing), `Removing ... would break a rule: "..."` |
| `a division by zero` | dividing by zero; testing for being divisible by zero; a remainder of a division by zero; zero raised to a negative power | `I can't divide by zero.`, `Nothing is divisible by zero.`, `I can't divide by zero, so there is no remainder.`, `Nothing raised to a negative power: that would divide by zero.` |
| `a missing file` | a file that cannot be read or written | `I couldn't read the file ...: ...`, `I couldn't write to the file ...: ...` |
| `a refused removal` | `Remove` of a thing that a property that is not `if any` points at | `I can't remove ... while ...'s ... still points at it.` |
| `a removed thing` | using a removed thing's properties or adjectives, changing it, or making something point at it | `... has been removed, so it can't be used any more.` |
| `a bad count` | `Repeat` with a fraction or a negative number; a negative or fractional number of letters | `I can't repeat something ... times.`, `I can't take ... letters of a text.` |
| `a missing item` | `Set item` of an item that isn't there | `There is no item ... of ...: it has ... items.` |
| `a bad number` | the square root of a negative number; a negative number raised to a power that isn't whole; rounding to a step that is not more than nothing | `A negative number, ..., has no square root.`, `A negative number, ..., can't be raised to a power that is not whole.`, `A value is rounded to the nearest step of more than nothing, not ....` |
| `a bad reply` | a model's reply that can't be read as the type asked for, after three tries; no reply; a judgement that is not well-formed; a problem the listener reports (section 7.8) | `The model's reply could not be read as ...: "..."`, `The model gave no reply: it refused to answer, or its answer was cut short.`, `The model's judgement could not be used: ...` |
| `no model` (written without `a`: `the problem is no model`) | `Ask the model` or `Judge` with nothing listening (section 7.8) | `No model is listening.` |
| `a timeout` | the time of a `Try within` is up | `This took longer than ....` |
| `an interruption` | the condition of a `Try while` no longer holds | `This stopped because "..." no longer held.` |
| `a library problem` | a problem a library reports (section 9.4), unless it is one of the kinds above | the library's own words |
| `a failure` | `Fail because <text>.`, `or else fail because <text>`, and every kind the program names | the text |
| a kind the program names, such as `a missing move` | `Fail because of a missing move, saying <text>.` | the text, or the kind's name |

These always end the program, because they are faults in the program rather than events in the world: a `For example` that does not hold, a `While` passing 1,000,000 rounds, a verb or worked-out value using itself more than 200 levels deep, and reactions setting off reactions more than 200 levels deep.

```englishscript
To move an amount (money) from a giver (knight) to a taker (knight):
  If the giver is the taker:
    Fail because "a knight cannot pay himself"
  Add the amount to the taker's purse.
  Subtract the amount from the giver's purse.

Try:
  Move $500 from Robin to Gawain.
If that fails:
  Say "No payment: {the problem}"
#> No payment: That would break a rule: "A knight's purse is never less than $0."
Say Gawain's purse.          #> $300
Try:
  Move $5 from Robin to Robin.
If that fails:
  Say "No payment: {the problem}"
#> No payment: a knight cannot pay himself
```

Gawain's purse was raised to $800 before the rule on Robin's purse was broken, and the failed `Try` put it back.

```englishscript
To pay a fee (money) for a knight:
  Try:
    Subtract the fee from the knight's purse.
  If that fails:
    If the problem is a broken rule:
      Say "{the knight} can't pay."
    Otherwise:
      Fail again.
  Either way:
    Say "The clerk closes the book."

Pay $50 for Robin.
#> Robin can't pay.
#> The clerk closes the book.
Try:
  Say $1 / (Robin's purse - $20).
If that fails:
  Say whether (the problem is a division by zero).    #> yes
```

A program's own kinds, each caught by its own clause:

```englishscript
A missing move is a kind of problem.
A full move list is a kind of problem.
A fighter has some moves (list of text).
There is a fighter called Newcomer whose moves is a list of "Tackle", "Growl", "Bide" and "Ember".

To teach a move (text) to a fighter (fighter):
  If the move is not one of "Tackle", "Growl", "Bide" or "Ember":
    Fail because of a missing move, saying "No battle data for {the move}.".
  If the number of items in the fighter's moves is 4:
    Fail because of a full move list, saying "{the fighter} already knows 4 moves.".
  Add the move to the fighter's moves.

To offer a move (text):
  Try:
    Teach the move to Newcomer.
  If that fails because of a full move list:
    Say "Forget a move to make room?"
  If that fails because of a missing move:
    Say "Something went wrong: {the problem}"
  Either way:
    Say "The battle screen is drawn."

Offer "Bide".
#> Forget a move to make room?
#> The battle screen is drawn.
Offer "Splash".
#> Something went wrong: No battle data for Splash.
#> The battle screen is drawn.
```

```refused
A missing move is a kind of problem.
Try:
  Say "Ready."
If that fails because of a failure:
  Say "Caught."
If that fails because of a missing move:
  Say "Never reached."
```

```refused
Fail because of a division by zero.
```

```refused
A timeout is a kind of problem.
```

```refused
Either way:
  Say "Too soon."
```

```refused
Try:
  Say "Nothing can go wrong."
Say "Done."
```

## 9. Verbs

### 9.1 Teaching a verb

```text
To <verb> [a | an <role>] [<preposition> a | an <role>]... :
```

A role is written in one of two ways:

```text
<kind>               the role is called by the kind's name
<name> (<type>)      the role has its own name and any type
```

- The first role, if it has no preposition, is the verb's object.
- Each further role is introduced by a preposition from the list in section 3, and each preposition may be used once.
- Two roles cannot share a name. Two knights must be told apart as, say, `a giver (knight)` and `a taker (knight)`.
- Inside the block, a role is referred to as `the <role>`. Roles that are things are in view for pronouns.
- The block can also use named things and top-level variables defined before the verb. It cannot see the variables of whoever uses the verb.
- A verb does not produce a value. It may use itself, to a depth of 200.
- **A verb may be several words**: every word after `To` up to the first `a`, `an`, linking word or colon (`To pick up a treasure for a knight:`). It may go on with `the` and plain words that name what it does (`To draw the battle screen:`); those words are part of the verb, not a role, and the sentence that uses it writes them the same way. They have no `'s` and no `of`, because `the rival's name` and `the moves of Gawain` are values, and, like every name, no reserved word: `To name the rival` and `To list the moves` are refused. Where two verbs would both fit a sentence, such as `To draw the battle screen:` and `To draw a screen:` with a variable `the battle screen`, the sentence is refused with both readings.
- **A verb may have several shapes.** The same verb may be taught again with other linking words: `To send a knight against a dragon:` and `To send a treasure to a knight:` are two shapes of `send`. Having a direct object or not counts as a difference, so `To send:` is a third. Two shapes with the same linking words are refused, whatever their kinds (`To greet a knight:` and `To greet a dragon:`): which verb a sentence uses must never depend on looking at its values. All the shapes of a verb are taught in one file.
- A verb, like a worked-out value, must be taught before it is used, so two verbs cannot use each other. The way round it is one verb with a role that says which work to do, or a worked-out value that both use.

### 9.2 Using a verb

```text
<Verb> [<expression>] [<preposition> <expression>]... .
```

The object comes first. The other roles may come in any order, because the prepositions say which is which. Every role must be given, with a value of the right type.

```englishscript
To send a knight against a dragon:
  If the knight is brave:
    Say "{the knight} rides out against {the dragon}."
  Otherwise:
    Say "{the knight} stays home."

To move an amount (money) from a giver (knight) to a taker (knight):
  Subtract the amount from the giver's purse.
  Add the amount to the taker's purse.

To count from a start (number):
  If the start is more than 0:
    Say the start.
    Count from the start - 1.

To cheer:
  Say "Hurrah!"

Send Gawain against Smaug.          #> Gawain rides out against Smaug.
Send Robin against Smaug.           #> Robin stays home.
Move $100 from Gawain to Robin.
Move $10 to Gawain from Robin.
Say Robin's purse.                  #> $110
Count from 2.
#> 2
#> 1
Cheer.                              #> Hurrah!

To pick up a treasure for a knight:
  Say "{the knight} picks up {the treasure}."
To count the hoards:
  Say "Two hoards."

Pick up Cup for Gawain.             #> Gawain picks up Cup.
Count the hoards.                   #> Two hoards.
```

```refused
To send a knight against a dragon:
  Say "Off they go."
Send Smaug against Gawain.
```

```refused
To send a knight against a dragon:
  Say "Off they go."
Send Gawain.
```

### 9.3 Working out a value

A verb does something. To get a value, define something that is worked out.

```text
To work out the <name> (<type>) [<preposition> a | an <role>]... :
The answer is <expression>.
```

It is then used as a value:

```text
the <name> [<preposition> <value>]...
```

- The type of the answer goes in brackets after the name. It may be `if any`.
- Roles are written as for verbs (section 9.1), except that every role has a preposition, and `of` may be one of them. When it is used, the roles may come in any order.
- `The answer is ...` ends the work and gives the value. Every path through the block must reach one, or end with `Fail because` (section 8.5).
- **Working out changes nothing.** The block may make and change its own variables, loop, use other worked-out values, read files, and use `Try` and `Fail because`. It may not change a thing or an outside variable, use `Now`, make or remove a thing, say or ask anything, write to a file, or use a verb.
- It may, however, read what can change outside it: a file, or what a library remembers. So the same worked-out value, asked for twice with the same roles, may give two answers. "Changes nothing" is promised; "gives the same answer each time" is not.
- Like a verb, a worked-out value must be defined before it is used, so two cannot use each other. The way round it is one worked-out value with a role that says which answer is wanted.
- Because of that, a worked-out value may be used anywhere a value may, including in the definition of an adjective.
- Each role takes a single value. Arithmetic in a role needs brackets: `the change from ($10 + $10) for $12.50`.
- A worked-out value takes every role written after it. Brackets end it early: `(the bounty for Smaug) + $5`.
- A worked-out value cannot share its name with a property, a variable or a thing.
- It may use itself, to a depth of 200.

Several cases can share one answer in a worked-out value.

```text
Choose the answer by <subject>:
  For <case>, <case> or <case>, use <expression>.
  Otherwise, use <expression>.
```

The rows take the same cases as `Depending on`: several subjects, `anything`, numbers and ranges, patterns, and `, when <condition>` before `, use`. Text, numbers, money and percentages need a final `Otherwise` row. For named sets of choices, you can omit `Otherwise` when the rows without `when` cover every choice, or every combination of choices of several subjects.

EnglishScript reads the subject once and evaluates the answer on the matching row. If no case matches, it evaluates the `Otherwise` answer. Each answer must fit the declared result type and returns immediately, just like `The answer is`.

```englishscript
A mood is one of sleepy, grumpy or cheerful.
To work out the greeting (text) for a feeling (mood):
  Choose the answer by the feeling:
    For sleepy or grumpy, use "Good morning".
    For cheerful, use "Hello!".
Say the greeting for sleepy.             #> Good morning
If cheerful is not one of sleepy or grumpy:
  Say the greeting for cheerful.         #> Hello!

To work out the town (text) for a visitor (text):
  Choose the answer by the visitor:
    For "Oak", "Red" or "Blue", use "Pallet Town".
    Otherwise, use "unknown".
Say the town for "Oak".                 #> Pallet Town
Say the town for "Misty".               #> unknown

To work out the size (text) of a hoard (money):
  Choose the answer by the hoard:
    For less than $100, use "small".
    For $100 to $999.99, use "middling".
    Otherwise, use "great".
Say the size of $500.                   #> middling
```

A worked-out property (section 4.4) remains the short form for one thing and one expression.

```englishscript
To work out the bounty (money) for a dragon:
  If the dragon is ancient:
    The answer is $1,000.
  The answer is 10% of the dragon's hoard.

To work out the change (money) from an amount (money) for a price (money):
  The answer is the amount - the price.

To work out the eldest (dragon, if any):
  Let the best (dragon, if any) be nothing.
  Let the top be 0.
  For each dragon:
    If the dragon's age is more than the top:
      Set the best to the dragon.
      Set the top to the dragon's age.
  The answer is the best.

Say the bounty for Smaug.               #> $1,000
Say the bounty for Norbert.             #> $0
Say the change from $20 for $12.50.     #> $7.50
Say the change for $1 from $5.          #> $4
Say the eldest.                         #> Smaug

A dragon is costly when the bounty for the dragon is at least $500.
Say the number of costly dragons.       #> 1
```

Refused, because a score under 50 reaches no answer:

```refused
To work out the grade (text) for a score (number):
  If the score is at least 50:
    The answer is "pass"
```

Refused, because working out cannot say anything:

```refused
To work out the census (number):
  Say "Counting."
  The answer is the number of dragons.
```

#### A value worked out by a model

A worked-out value may instead be one question to a model (section 7.8). It has no block: its heading ends with a comma and the question, and with a period.

```text
To work out the <name> (<type>) [<preposition> a | an <role>]..., ask the model <text>.
To work out the <name> (percent | <set of choices>) <preposition> a | an <role> [...], judge <text>.
To work out the <name> (<set of choices>) <preposition> a | an <role> [...], grade <text>.
```

- The first is `Ask the model ... about ...` and the second `Judge ... about ...`: a chance when the type is `percent`, a verdict (the likeliest choice, with no likelihood) when it is a set of choices. The third is a grade on that set as a scale (section 7.8). The types are those of section 7.8.
- The roles are what the question is about. One role is handed over as `about` hands it over: a text as it is, a thing written out. Several are handed over as one `<role>: <value>` line each, in the order written, each said as `Say` says it (a thing by its name). A judgement needs at least one role.
- The question may fill in the roles: `ask the model "Say what {the letter} wants."`.
- It is told from the usual heading by the comma: a heading has no comma outside brackets. A heading with the comma and a block under it is refused.
- It is used like any worked-out value, and its problems (`no model`, `a bad reply`) arise where it is used, as problems a `Try` there can catch.
- Because it asks, it may be used only where `Ask` may be: in a verb, a reaction or a sentence of the program, never in a `To work out` block, an adjective, a worked-out property, a rule or a kept value, which are worked out whenever they are needed.

```englishscript
A team is one of sales, support or returns.
A letter has a wording (text).
There is a letter called Ticket whose wording is "The jug came broken.".
To work out the gist (text) of a note (text), ask the model "Say what this note wants, in one line.".
To work out the team (team) for a letter, judge "Which team should handle this?".
Try:
  Say "{Ticket} goes to {the team for Ticket}."
If that fails:
  Say "{Ticket} waits: {the problem}"        #> Ticket waits: No model is listening.
```

Refused, because an adjective is worked out whenever it is needed, and so may not ask:

```refused
A team is one of sales, support or returns.
To work out the team (team) for a dragon, judge "Which team should feed this dragon?".
A dragon is fed when the team for it is sales.
```

### 9.4 Using a library

A library gives a program words whose work is done by Python code: drawing on a screen, say, or talking to a device.

```text
Use the <name> library.
```

- This is allowed only at the top level. Its name is one word. A file may use a library only once; in a program of several files (section 9.6), each file that wants its words says so, and the library is loaded once, at the first.
- The library's own sentences are read at that point, as if they were written there. The kinds, things, adjectives, rules, verbs and worked-out values it describes join the program's vocabulary from then on. A name in the library that the program has already given a meaning is refused, as any reused name is (section 3).
- Its verbs and worked-out values are used like any others (sections 9.2 and 9.3). Some of them are carried out by the library's Python code, but the rules are the same: a verb may not be used inside `To work out`, and using one means checks for nothing no longer count (section 2); a worked-out value changes nothing.
- A library may report a problem, such as a device that is not there. A `Try` can recover from it (section 8.5). A failed `Try` undoes the changes the library made to things in the world, but it cannot undo what the library did outside the world, such as what it showed on a screen.
- If a library fails in a way it did not expect, the program stops with a message naming the library. That is a fault in the library, and `Try` does not recover from it.
- When the program ends, for any reason, each library it used is told, so that it can let go of what it holds.
- A library may go on working after the program's last sentence, as a page does that waits for clicks. It starts only when the sentences ran to their end, not after `End the program.` or a problem. What then happens outside, such as a click, comes in as a change to things, and is treated as one sentence: the rules are checked, and it sets off reactions (section 9.5) as a sentence would. If the change breaks a rule, or a reaction to it meets a problem, all of it is undone, as by a failed `Try`. A reaction that says `End the program.` ends the program, and nothing more comes in.
- Only the libraries that come with EnglishScript can be used, from the folder `englishscript/libraries`. Naming any other is refused, and the message lists the libraries there are.
- Three libraries come with EnglishScript today: `vulkan`, which draws shaded triangles on the graphics card (its words are described in [VULKAN.md](VULKAN.md), and `examples/gpu_triangle.english` uses it), `page`, which shows a program as a web page of panels, fields and buttons that the person can click (its words are described in [PAGE.md](PAGE.md)), and `web`, which reads from and sends to web addresses (below).

#### Asking the web

```text
Use the web library.
For a | an <kind>, <property> is written "<key>".
Ask the web for <address> and let [the] <name> (<type>) be the reply.
Send <value> to <address> [and let [the] <name> (<type>) be the reply].
```

- `Ask the web` performs an HTTP `GET` and reads the reply as `<type>` (text, a number, money, a percentage, yes or no, a choice, a pattern, a kind, or a list of one of those). With `, if any`, HTTP 404 or 410 gives `nothing` instead of `a missing page`.
- `Send` performs an HTTP `POST`, sending text as plain text or a thing or list as JSON. Numbers, money, percentages and yes-or-no values cannot be sent directly.
- JSON keys match properties ignoring case and punctuation (`feels_like`, `feelsLike`, `feels-like` all match `feels like`), unless renamed with `For a <kind>, <property> is written "<key>".`. Replies that make things are checked whole before any thing is created; any rule violation rolls them all back and raises `a bad reply`.
- Every `{fill-in}` in a quoted address is percent-encoded as one piece, except a fill-in at the very start of the address (`"{the site}/today?city={the city}"`).
- Four problem kinds belong to web requests: `no web` (without `a`, like `no model`), `a missing page` (HTTP 404 or 410), `a refused request` (HTTP 401 or 403), and `a failed request` (any other non-2xx answer, disallowed redirect, or connection failure). A request times out after 30 seconds (or sooner inside `Try within`) with `a timeout`.
- Whoever runs the program decides what hosts are open: `--web host1 host2` opens those exact hosts, `--web` alone opens public addresses, and `--web-key HOST=ENVVAR` sends a bearer token from an environment variable without exposing it to the program. Without `--web`, every request raises `no web`.

```englishscript
Use the web library.

A forecast has a summary (text) and a feels like (number).
For a forecast, feels like is written "apparent_temperature".

Try:
  Ask the web for "https://weather.example/today" and let the report (forecast) be the reply.
  Say the report's summary.
If that fails because of no web:
  Say "Web is closed."   #> Web is closed.
```

```text
Use the paint library.
Splash "red" on Easel.
Say the pixel count of Easel.
```

```refused
Use the nonesuch library.
```

#### Writing a library

A library is a Python module in `englishscript/libraries`. It holds its sentences as ordinary EnglishScript text, and in that text, and only there, a verb or a worked-out value may be declared without a block:

```text
To splash a colour (text) on a canvas is done by the library.
To work out the pixel count (number) of a canvas is done by the library.
```

The part before `is done by the library` is exactly the first line of a verb (section 9.1) or of a worked-out value (section 9.3), without its colon. The work is then done by a Python function of the library. A library's sentences may not say `Use`. The full interface, for people writing a library, is described in `englishscript/libraries/__init__.py`.

A program cannot declare work to be done by a library:

```refused
To splash a colour (text) on a dragon is done by the library.
```

### 9.5 Reactions

```text
Whenever a | an <kind> becomes [not] <adjective>:
Whenever <thing> becomes [not] <adjective>:
Whenever a | an <kind> is <adjective>:
Whenever <thing> is <adjective>:
Whenever <trigger> or <trigger>:
```

A reaction is a block that is carried out when a thing comes to fit an adjective, or, with `not`, stops fitting it. For momentary library adjectives (such as `pressed`, `entered` or `released` in the page library), `is` may be written in place of `becomes`. Several triggers may share one block with `or`; `the <kind>` and pronouns are in view when every trigger names the same kind.

- This is a definition, allowed only at the top level. It applies from that sentence on: changes made before it is reached set nothing off.
- The adjective may be stored (`A knight can be sworn.`) or defined (`A knight is broke when ...`), and must belong to the kind.
- The second form watches one thing, named when the reaction is written. It must have been made, with `There is ... called`, by an earlier sentence.
- Inside the block, the thing is `the <kind>`, and it is in view for pronouns, as in a verb. A thing watched by name may also be called by its name.
- A thing **becomes** an adjective when a sentence leaves it fitting the adjective and it did not fit before that sentence. It **becomes not** the adjective when the sentence leaves it no longer fitting. The block is carried out at once, after that sentence and before the next one, wherever the sentence is: at the top level, in a verb, in a loop, in a `Try`, or in another reaction.
- A thing made by the sentence does not "become" anything, even if it fits when it is made. A thing removed by the sentence becomes nothing, and nor does a thing removed by an earlier reaction before its turn comes.
- **The order is fixed.** When one sentence makes several things become, they are taken in the order they were made. For each one, the reactions that match are carried out in the order they were written. All of them are carried out, even if an earlier reaction has changed the thing back.
- A reaction may set off further reactions, to a depth of 200. Beyond that the program stops (section 8.5).
- The block is like a verb's, without roles: `Stop.` leaves it; `Stop repeating.` and `Skip` are refused unless a loop inside the block is around them, because a loop outside a reaction is not around its sentences. It may use top-level variables and named things defined before it, and verbs.
- Nothing changes inside `To work out`, so nothing is set off there. Putting things back after a failed `Try` sets nothing off either.
- **A problem in a reaction is a problem in the sentence that set it off.** A `Try` around that sentence recovers from it, and undoes everything the sentence and its reactions changed. `never` and `always` rules hold inside reactions as everywhere.
- If an adjective that is watched can't be worked out for some thing (it divides by zero, say), that is a problem in the sentence being carried out.
- Only sentences that change a thing, a top-level variable or a file can make a thing become something, so only around those does the program look. A program without `Whenever` does no looking at all. In a program with one, checks for nothing do not survive such a sentence (section 2).

```englishscript
A knight is broke when its purse is $0.
A knight can be sworn.

Whenever a knight becomes broke:
  Say "{the knight} is out of money."

Whenever a knight becomes not broke:
  Say "{it} has money again."

Whenever Gawain becomes sworn:
  Say "Gawain kneels."
  Add $10 to the knight's purse.

Subtract $20 from Robin's purse.     #> Robin is out of money.
Now Gawain is sworn.                 #> Gawain kneels.
Say Gawain's purse.                  #> $310
Add $5 to Robin's purse.             #> Robin has money again.
Now Robin is sworn.
There is a new knight whose purse is $0 and whose courage is 1.
Remove Robin.
```

Making the new knight, who is broke from the start, and removing Robin set nothing off.

When one sentence changes several things, they are taken in the order they were made, and the reactions to each in the order written. A reaction's own changes are reacted to at once:

```englishscript
Let the poverty line be $10.
A knight is poor when its purse is less than the poverty line.
A knight can be pitied.

Whenever a knight becomes poor:
  Say "{the knight} is poor now."
  Now the knight is pitied.

Whenever a knight becomes pitied:
  Say "Alms for {the knight}."

Whenever a knight becomes poor:
  Say "The herald notes it."

Set the poverty line to $500.
#> Gawain is poor now.
#> Alms for Gawain.
#> The herald notes it.
#> Robin is poor now.
#> Alms for Robin.
#> The herald notes it.
```

A problem in a reaction is a problem in the sentence that set it off:

```englishscript
A knight is broke when its purse is $0.

Whenever a knight becomes broke:
  Say "{the knight} is broke."
  If the knight is brave:
    Fail because "{the knight} would rather fight"

Try:
  Set Robin's purse to $0.
  Set Gawain's purse to $0.
  Say "Both have paid."
If that fails:
  Say "No: {the problem}."
Say "{Robin's purse} and {Gawain's purse}"
#> Robin is broke.
#> Gawain is broke.
#> No: Gawain would rather fight.
#> $20 and $300
```

Refused, because "ancient" is said of dragons, not knights:

```refused
Whenever a knight becomes ancient:
  Say "A venerable knight."
```

Refused, because a reaction is a definition:

```refused
If Smaug is ancient:
  Whenever a dragon becomes young:
    Say "Strange."
```

Refused, because nothing is called Puff:

```refused
Whenever Puff becomes ancient:
  Say "Puff is old."
```

#### When everything has settled

```text
Whenever everything has settled:
```

A reaction to a whole **turn**, rather than to one thing. A turn is one top-level sentence of the program, or of a chapter being read (section 9.6), with everything it sets off: the verbs it uses and the reactions to it. An event a library brings in, such as a click on a page, is a turn of its own (section 9.4).

- This is a definition, allowed only at the top level, and it applies from its sentence on. There may be several; they are carried out in the order written.
- At the end of a turn in which at least one sentence changed a thing, a top-level variable or a file, each settled block is carried out once. A turn that changed nothing settles nothing.
- What a settled block changes sets off ordinary reactions as usual, but never another settling: a settled block is carried out at most once in a turn.
- No thing is in view in the block. `Stop.` leaves it.
- A problem in a settled block is a problem of the turn. For an event, the whole event is undone, as for any problem in an event. For a top-level sentence, the program stops there, and the message names the settled block and the sentence that formed the turn. A `Try` that formed the turn does not catch it, because the `Try` had already finished.
- A program with no settled block pays nothing for it.

```englishscript
Whenever everything has settled:
  Say "Robin has {Robin's purse}."

Say "Nothing changes here."          #> Nothing changes here.
Add $5 to Robin's purse.             #> Robin has $25.
Repeat 3 times:
  Add $1 to Robin's purse.
#> Robin has $28.
```

Refused, because a settled block is a definition:

```refused
If 1 is 1:
  Whenever everything has settled:
    Say "Strange."
```

#### Kept values

```text
Keep each <kind>'s <property> as <expression>.
Keep <thing>'s <property> as <expression>.
Keep each <kind> <stored adjective> when <condition>.
```

A stored property or a stored adjective that is kept in step with something else, rather than changed by hand.

- This is a definition, allowed only at the top level, and it applies from its sentence on. In the `each` forms the thing is in view as `the <kind>` and `its`. In the form with a named thing, nothing is in view.
- **At the end of every turn in which something changed**, before the settled blocks, each kept property is worked out and set if it differs, and each kept adjective is stored or cleared to match its condition. If that changed anything, they are all worked out again, up to ten rounds; if they are still changing after that, the program stops with a problem that names the ones that would not settle. The sentence that says `Keep` is a turn of its own, so the value is kept from then.
- A change made this way sets off reactions as any change does, and the kind's rules still hold for it.
- A kept property or adjective can't be changed any other way: `Set`, `Add` and the rest, and `Now`, are refused when the program is compiled, with the `Keep` sentence named. For the form with a named thing, that is a change written with the thing's name; a change made through a variable that holds the thing is put right at the end of the turn.
- A kept property may still be given when a thing is made, which it must be if it is not `if any`; it is put right at the end of the turn.
- `keep` is not reserved: a sentence is read as a kept value only when it is `Keep each ...`, or `Keep <thing>'s ... as ...`. If the program has a verb `keep` and the sentence could be either, it is refused.

```englishscript
A card has a wording (text) and a line (text).
A card can be open.
A card can be done.
There is a card called Milk whose wording is "milk" and whose line is ""
Keep each card's line as "- {its wording}"
Keep each card open when the card is not done.
Say Milk's line.                          #> - milk
Set Milk's wording to "eggs"
Say Milk's line.                          #> - eggs
Now Milk is done.
Say whether (Milk is open).               #> no
```

```refused
A card has a line (text).
There is a card called Milk whose line is ""
Keep each card's line as "- milk"
Set Milk's line to "- eggs"
```

### 9.6 Chapters and books

A program can be split over several files. A **chapter** is a file `<name>.english`, and a **book** is a folder of chapters.

```text
Use the <name> chapter.
Use the <name> chapter of the <book> book.
Use the <name>, <name> and <name> chapters [of the <book> book].
Use the <name>, <name> and <name> libraries.
Use the <name> library and the <name> chapter [of the <book> book].
Use the <name> library and the <name>, <name> and <name> chapters [of the <book> book].
This chapter shares only <name>, <name> and <name>.
This chapter shares nothing.
```

**Finding the file.**

- `Use the calendar chapter.` reads `calendar.english` in the same folder as the file that says it.
- `Use the calendar chapter of the almanac book.` reads `almanac/calendar.english`, where the folder `almanac` is in the same folder as the file that says it, or, if there is none there, in the same folder as the program that was run. So a chapter in one book can use another book that sits beside the program. If there is a folder of that name in both places, the sentence is refused, naming both.
- Nothing else is searched. A chapter in a book uses the other chapters of its book with the first form.
- A name is one or more words of letters only. In the file's name the words are written in lower case and joined by underscores: `Use the roman numerals chapter.` reads `roman_numerals.english`. A path, a dot or a slash can't be written.
- Files are read as UTF-8. A chapter that is not there is refused at the `Use` sentence, and the message gives the file that was looked for and the chapters that are there.

**What using a chapter does.**

- `Use` is allowed only at the top level. A file may use a chapter only once. A grouped sentence uses each named chapter in order, as though it had a separate `Use` sentence for each; the same duplicate and visibility rules apply. Names may be separated by commas, a final `and`, or an Oxford comma before `and`. Without a book, every chapter is found beside the file that says it; with `of the <book> book`, every chapter is found in that book.
- A chapter is read **once** in a program, at the first `Use` that reaches it. Its sentences are carried out then, in order, before the file that uses it goes on: it is an ordinary program, read aloud once. Its things are made, its variables set, its `Say` and `For example` sentences carried out, and its rules and reactions apply from then on, to the whole world. A later `Use` of the same chapter, by another file, reads nothing again.
- Chapters that use each other in a circle are refused, and the message names the circle: `calendar -> feasts -> calendar`.

For example, inside a chapter in `examples/almanac`, either of these uses the other two chapters of the same book, provided the program is beside `almanac`:

```text
Use the calendar, numerals chapters.
Use the calendar and numerals chapters of the almanac book.
```

Each line is an alternative; writing both in one file would use both chapters twice. Grouped libraries work the same way, for example `Use the paint and page libraries.`

**Private names, shared names.** A name a file defines at its top level (a kind, a thing, an adjective of a kind, a worked-out property, a verb, a worked-out value, a variable) is either shared or private.

- A name the file shares (section "What a file may say", below) has one meaning in the whole program: no other file may share the same word, whether or not any one file uses both. The second is refused, and the message names the file that shares it first.
- A name the file does **not** share is private to it. Another file may give the same word a meaning of its own, so chapters can be written apart, each with its own helpers.
- In any one file, the names in view are its own, private and shared, and the names shared by the chapters and libraries it uses. Two of those may not be the same word: the file is refused at the `Use` that would bring the second into view, or at the definition, whichever comes second, and the message names both. A private name of a chapter the file uses is never in view there, so it never clashes.
- A file with no `shares` sentence shares everything, so all its names are shared names. This is the case of most programs.

The world is still one world. Two private kinds spelt the same way in two chapters are two different kinds: their things are made, counted, gone through and found by name separately, each chapter seeing only its own, and a rule or a reaction belongs to the kind it was written for. A message that has to mention a private kind of another file names its file, as in `a cell of the life chapter`. A thing's name need only be new among the names in view in the file that makes it (and among shared names), and `the <kind> called <text>` (section 5.7) looks only among the things of the kind in view.

The calendar chapter keeps its variable `month row` to itself, so this file may have one of its own; but `roman` is shared by the numerals chapter, so it is in view and can't be given another meaning:

```englishscript
Use the calendar chapter of the almanac book.
Let the month row be 3.
Say the month row.                             #> 3
Say the month title of 3.                      #> March
```

```refused
Use the numerals chapter of the almanac book.
Let the roman be "MMXXVI"
```

**What a file may say.** In a file, a name may be used if it was defined in that file, or in a chapter that this file itself uses, and that chapter shares it. What a chapter uses is not passed on: a file that wants a chapter's words uses that chapter itself.

- A chapter with no `shares` sentence shares everything it defines.
- `This chapter shares only A, B and C.` shares just those. `This chapter shares nothing.` shares none. Either must be the first sentence of its file (comments may come before it). A program may say it too, so that one file can be both a program and a chapter.
- The names are written as they were defined, without an article, separated by commas and `and`. Each must be defined at the top level of the chapter by its end, and must be one thing: a name that is both a kind and a verb, say, is refused, because it would not be clear which is shared.
- A set of choices is shared as a kind is, by its name, and its choices go with it. A shared kind brings with it the sets of choices of its stored properties, so that `Set Combat's result to loss.` can be written in a file that uses the duel chapter, even when the chapter does not list `result`.
- A shared kind brings its stored properties with it. Its adjectives, its worked-out properties and its things are names of their own, and are shared only if they are listed. So two chapters may each give a shared kind a private adjective or worked-out property spelt the same way.
- A property has one type for each kind: a kind's stored properties are listed once, where it is described, and a worked-out property of a kind may not be defined twice in one file. Another kind may have a property of the same name and another type.
- A worked-out value that is shared may take or give back a thing of a kind that is not shared. The thing can then be passed around, compared and said, but its kind can't be named, so its properties can't be read, nothing can be made of it, and it can't be removed: `Remove` is refused for a thing whose kind the file cannot name.
- Rules (`never`, `always`) and reactions (`Whenever`) are not names. They belong to the kind they were written for, and hold wherever things of that kind are changed, from any file.
- Roles and the variables of a block belong to their block, as always. Another file may use the same names for its own.

A name that exists elsewhere, but may not be said here, is refused with a message that says why: the chapter does not share it, or the file does not use that chapter.

**Libraries.** `Use the ... library.` is likewise said once in each file that wants the library's words. `Use the ... libraries.` groups library names with the same separators and processes them in order, as separate uses; each file may use each library only once. The library is loaded once for the whole program, at the first `Use`, and it is told when the program goes on working and when it ends once (section 9.4).

The examples in this document use the book in `examples/almanac`, whose chapters are `calendar`, `numerals` and `feasts`. `calendar` shares `leapness`, `month length`, `month title` and `weekday`; `numerals` shares `roman` and `reading`; `feasts` shares the kind `feast`, the adjective `wintry`, the worked-out value `falling` and the thing `Michaelmas`, and uses `calendar` itself.

```englishscript
Use the numerals and feasts chapters of the almanac book.

Say the roman of 1666.                         #> MDCLXVI
Say the reading of "MMXXVI"                    #> 2,026
Say the number of wintry feasts.               #> 3
Say the falling of Michaelmas for 2027.        #> Wednesday
For example, Michaelmas's month is 9.
```

The feasts chapter uses the calendar chapter, but that does not let this file say `weekday`. It must use the calendar itself:

```refused
Use the feasts chapter of the almanac book.
Say the weekday of 1 at 1 for 2000.
```

Refused, because the numerals chapter does not share its kind `numeral`:

```refused
Use the numerals chapter of the almanac book.
Say the number of numerals.
```

Refused, because there is no such chapter:

```refused
Use the moons chapter of the almanac book.
```

**Checking.** The linter (section 10) checks the file it is given. The problems inside a chapter it uses are given as one error, at the `Use` sentence, with the number of problems and the first of them. A name listed in `This chapter shares only` counts as used, so linting a chapter on its own does not warn that what it shares is never used. A problem in a chapter, before or while running, names the chapter's file and line, and the place it was used from.

## 10. How a sentence can go wrong

Problems are reported at two stages.

**Before anything runs**, the whole program is compiled. A sentence is refused if any word has no meaning yet, if a phrase could be read more than one way, or if the types don't fit.

Each problem is marked the way a teacher marks a paper:

```text
Spelling (line 14):

    Say "{the number of dragns}"
                        ^^^^^^
                        dragons

  I don't know the word "dragns". Did you mean "dragons"?
  The rule: a kind is described with "A ... has ..." before it is used. (See section 4.1.)
```

- The first line names the **category** of the mistake and where it is: Spelling, Punctuation, Capital letters, Grammar, Vocabulary (a word with no meaning yet, or with one already), Meaning (a phrase that reads more than one way, or points at nothing), Kinds of value, Layout, From another language, Style, Promises, or While running. A warning says `, a suggestion` after it.
- Then the sentence, with the words in question underlined. When the correction is certain and changes only those words, it is written under them; when it is certain but changes more, it is given as `Write: ...`.
- Then what is wrong, how to mend it, and the **rule** to remember, the same each time it is broken, with the section of this document that teaches it.
- A misspelt word (one letter off for a word of up to four letters, two for a longer one, two neighbouring letters swapped counting as one) gets "Did you mean ...?" when exactly one word of the right sort is that close: a kind where a kind belongs, a property of that kind after `'s`, an adjective of that kind, a verb at the start of a sentence, and the fixed words of a sentence form. Words of one or two letters get no such guess. Otherwise the words that would fit are listed, at most eight.

**While running**, the program stops if:

- a change would break a `never` or `always` rule;
- a `For example` does not hold;
- something is divided by zero, or tested for being divisible by zero;
- `Repeat` is given a fraction or a negative number;
- a negative or fractional number of letters is asked for;
- `Set item` names an item that isn't there, or a square root, a power, a remainder or a rounding has no answer (section 5.3);
- a file cannot be read or written;
- `Remove` is refused, or a removed thing is used;
- `Fail because` is reached;
- `Ask the model` or `Judge` finds no model listening, or gets a reply it can't read or a judgement that is not well-formed (section 7.8);
- a `While` passes 1,000,000 rounds, a verb or a worked-out value uses itself more than 200 levels deep, or reactions set off reactions more than 200 levels deep (the message then names the reactions that repeat, if they go round in a circle);
- a library reports a problem, or fails in a way it did not expect (section 9.4), or what is connected as the model fails in a way it did not expect (section 7.8).

All of these except a `For example`, the 1,000,000 rounds, the 200 levels and an unexpected failure of a library or of what is connected as the model are problems that a `Try` can recover from (section 8.5). When input runs out during `Ask`, the program ends quietly; that is not a problem.

A sentence of a chapter that can't be read, or a problem while running one, is reported with the chapter's file and line, such as `almanac/calendar.english, line 12`, followed by where the chapter is used from (section 9.6).

A sentence of a library that can't be read is reported at the program's `Use` sentence, as the library's fault, with the library's own sentence shown underneath. A problem while running inside a verb that a library wrote in English gives the library's line, as `line 5 of the paint library`.

### Sentences from other languages

A sentence that starts the way another programming language would, or that uses one of its symbols, is refused with a note on how EnglishScript says it. A suggested sentence repeats the writer's own words only where it is certain to be accepted: a quoted text, a number or money, or a new name where any name will do. Anywhere else it leaves a gap, `...`, to fill in. A few of them:

| Written | What the mark says | What it offers |
|---|---|---|
| `print("Hello")`, `show x`, `display x` | EnglishScript shows things with "Say", not "print". | `Write: Say "Hello".` |
| `x = 5` | A sentence starts with a verb, so a variable is made with "Let". | `Write: Let x be 5.`, and `Set x to ...` to change it later |
| `var x = 5`, `int x = 5` | A variable is made with "Let", and needs no type word. | `Write: Let x be 5.` |
| `Smaug is 771 years old.` | A sentence starts with a verb, so a fact can't be stated on its own. | `Let the age be 771.` for a variable, `Set Smaug's age to 771.` for a property, `Now Smaug is sleepy.` for a stored adjective |
| `else:` | EnglishScript writes "else" as "Otherwise". | `Otherwise:`, straight after the If block |
| `else if ...:`, `elif ...:` | EnglishScript writes "else if" as "Otherwise if". | `Otherwise if ...:` |
| `return x` | "return" isn't part of EnglishScript. | `The answer is ...` inside `To work out`, or `Stop.` to leave a verb |
| `If ... then` | EnglishScript doesn't use "then". | end the condition with a colon |
| `for x in ...:` | A loop over things is written "For each". | `For each x in ...:` |
| `for i = 1 to 10:` | EnglishScript has no counting loop of this kind. | `Repeat 10 times:`, with a variable to count |
| `end if`, `endif` | "end if" isn't needed in EnglishScript. | nothing: a block ends where the indentation ends |
| `}` | EnglishScript doesn't use "}" outside quotes. | nothing: a block ends where the indentation ends |
| `break`, `continue`, `exit` | "break" isn't part of EnglishScript. | `Stop repeating.`, `Skip this round.`, `End the program.` |
| `==`, `!=`, `&&`, `\|\|`, `!` | EnglishScript doesn't use "==". | `is`, `is not`, `and`, `or`, `not` |
| `true`, `false`, `null` | EnglishScript has no "true". | `yes`, `no`, `nothing` |
| `'single quotes'` | Text goes between double quotes, not single ones. | `"double quotes"` |
| `;` | EnglishScript doesn't use ";". | one sentence per line |

These are only advice: such sentences are still refused. A word the program has given a meaning of its own is never treated this way.

```refused
print("Hello")
```

```refused
Let the total be 1.
the total = 2.
```

### Following a run

```text
python -m englishscript my_program.english --trace
```

- Says each sentence as it is carried out, on the error stream, with its file (for a chapter or a library) and line, indented by how deep it is: the blocks it is in, and the verbs, worked-out values and reactions being carried out.
- The `Whenever` sentence of a reaction is said when the reaction is set off, with what set it off: `(because Robin became broke)`. A settled block is said with `(because everything settled after line 12)`.
- What happens in an event that a library brings in (section 9.4), such as a click, is traced in the same way.
- `Program.run(out, ask, trace=fn)` gives a library, a page or a tool the same thing as data: `fn(depth, file, line, sentence, cause)` before each sentence, where `file` is `None` for the program's own file and `cause` is `None` except as above. Without a trace, a run does nothing extra.

### The linter

The compiler stops at the first sentence it can't read. The linter reads on, and reports every problem in the program at once:

```text
python -m englishscript my_program.english --lint
python -m englishscript my_program.english --lint --json
```

- It only compiles; it never runs the program or asks anything.
- After a sentence it can't read, it goes on with the next sentence, in the same block where it can. A problem with the layout, such as a missing period or a line that doesn't line up, does not stop it either.
- The block of a sentence it can't read is not compiled, so nothing there is reported except problems with the layout and the advice above for sentences from other languages.
- When a definition is refused, the mistakes that follow only because its name is now unknown are left out, so one mistake in a kind's description gives one error, not ten. At most one error is given for each line.
- It also gives **warnings**, for sentences that are allowed but are probably a mistake:
  - a variable (made with `Let` or `Ask`), a verb, a worked-out value, an adjective, or a role of a verb or worked-out value, that is never used;
  - a sentence that can never be reached, because the one before it in the same block always leaves (section 8.4);
  - a sentence that starts with a small letter;
  - `a` before a vowel sound or `an` before any other (`a egg`, `an weight`). Only words whose sound the spelling makes plain are judged, with a list of the usual exceptions (`an hour`, `a unit`, `a one`); for other words, such as most that start with `u`, and words that start with a letter outside unaccented English (`élan`), nothing is said;
  - `are` after one thing in a comparison (`If Gawain's purse are $300:`). When the last word of the thing ends in `s`, nothing is said;
  - `a` or `an` before a list property (`a moves (list of text)`, `a pp (list of numbers)`), with `some` as the fix (section 4.1).
  - `to the nearest 1` after `rounded`, `rounded up` or `rounded down` of a plain number, which it rounds to a whole number already, with the words taken out as the fix (section 5.3).
  - cases on a judge's chance that leave a gap between 0% and 100%, naming it: `No case takes a chance of more than 70% and less than 71%.` (section 7.8).
- A warning is never given for a sentence that is refused, nor for anything that comes from a library. A warning never stops a program compiling or running.
- With `--json`, the problems are printed as a list of objects with the fields `line`, `col`, `width`, `kind` (`"error"` or `"warning"`), `message`, `hint`, `sentence`, `file` (the file of a chapter, or `null` for the file being linted), `category` (`"spelling"`, `"punctuation"`, `"capitals"`, `"grammar"`, `"vocabulary"`, `"meaning"`, `"kinds"`, `"layout"`, `"borrowed"`, `"style"`, `"promises"` or `"running"`), `rule` (the rule to remember), `see` (the section of this document, such as `"4.1"`) and `fix`. `fix` is `null`, or, when the correction is certain, `{"line": <number>, "text": <the whole line as it should be>}`; the line may be another one than the problem's, as when the sentence under an empty block should be indented. A fix is only ever offered, never applied.
- It ends with a tally, such as `2 things to mend: 1 of vocabulary, 1 of kinds of value. 1 suggestion.`, or `Nothing to mend: every sentence reads one way.`, and with status 1 if there is an error, and 0 otherwise, warnings included. When the only warnings are promises the compiler could not tell about, the tally says so (`No errors, but 1 promise I can't tell about (the program won't run until it can be proved).`).

### For tools

An editor, a language server or a page can use the compiler from Python:

| Call | Gives |
|---|---|
| `englishscript.lint(source, folder=None, name=None)` | the list of problems, as above |
| `englishscript.prove_source(source, folder=None, name=None)` | `(results, proved_rules, compiler)` — checks every promise and rule; each result has `status` (`"holds"`, `"fails"`, `"unknown"`), `message`, `hint`, `line`, and `rule_text` |
| `lint(..., notes=True)` | `(problems, notes)`: the notes are `(line, text)`, how each sentence was read (as `--explain` shows it), for every line of the file that has no error, so one mistake does not hide the explanations of the good lines |
| `englishscript.names(source, folder=None, name=None)` | the table of names: `{"names": [...], "chapters": [...]}`. Each name has `name`, `what` (`kind`, `plural of a kind`, `property`, `worked-out property`, `thing`, `adjective`, `verb`, `worked-out value`, `variable`, `role`, `loop name`, `reaction` (a settled block too), `set of choices`, `choice`, `pattern` or `kind of problem`), `of` (the kind it belongs to, or the set of a choice), `file` (`None` for the file itself), `line`, `col` and `width` of where it is defined; `type`, its type as written in brackets (`"number"`, `"dragon, if any"`, `"list of text"`), or `None` where it has none; `scope`, `None` for the top level, or `{"from": <line>, "to": <line>}`, the block it belongs to (for a role, its verb's or worked-out value's block; for a loop name, the loop's block); `by_kind`, `true` for a role called by its kind (`To greet a dragon:`) rather than by a name of its own; and `library`, the library a word comes from, or `None`. A word a library brings has `line`, `col` and `width` `None`. A verb and a worked-out value also have `roles`, a list of `{"link": <linking word, or None for the direct object>, "name", "type"}`. Each chapter has `file`, `name` and `shares` (a list, or `None` for everything). A program with errors gives what its readable sentences define. If the table could not be finished, it has an `"error"` key saying why, with what had been read so far. |
| `Program.run(..., judges=None)` | `judges(requests)` answers several judgements at once (section 7.8, "Judgements put together"): each request is `{"question": text, "state": text or ImageState, "choices": [...] or None, "meanings": {...} or None, "scale": True for a grade}`, and it returns a list of what `judge` would return for each, in the same order. A list of another length is a fault in it. An `EnglishError` it raises is a problem at the first sentence of the group. When only `judges` is connected, a single judgement is put to it as a list of one; when only `judge` is, a group is put to it one question at a time, and a grade is asked for as a verdict is (the scale is a hint for `judges`). The answers of a run are kept in `world.answers`. `--model SPEC` passes the `judges` attribute of what `connect` returns, if it has one. |
| `Program.run(out=print, ask=None, trace=None, model=None, judge=None, testing=False, *, judges=None)` | carries out a compiled program (`compile_source(...)`). `model(question, state, shape, complaint)` answers `Ask the model`: `question` is text. `state` is `None` without `about`, an `ImageState` for an image, or text (including a thing written out as section 7.8 shows), `shape` is `{"type": "text" \| "number" \| "money" \| "percent" \| "yes or no" \| "choice" \| "list", "choices": [...] or None, "items": the item type of a list or None, "optional": True or False}`, with one more entry, `"pattern"`, the pattern's pieces as written, when the reply is typed by a pattern (its `"type"` is then `"text"`); `complaint` is `None` the first time and, on a second or third asking, says what was wrong; it returns the reply as text, or `None` for no reply. `judge(question, state, choices, meanings)` answers `Judge`: with `choices` `None` it returns a chance from 0 to 1, otherwise `{choice: chance}`; `meanings` is `{choice: text}` for the choices given a meaning. Either may raise `EnglishError(..., stage="run", recoverable=True)` for a problem of its own, which is `a bad reply` unless it says otherwise; anything else it raises ends the program as its fault. Without them nothing is listening. `Program.test()` connects neither. |
| `python -m englishscript program.english --model SPEC` | runs the program with `englishscript.models.connect(SPEC)` listening; that module is imported only then |
| `read=fn` (to `lint`, `names` and `compile_source`) | `fn(path)` gives the text of a chapter that is open and unsaved, or `None` to read the file from the disk |
| `englishscript.KEYWORDS` | the reserved words of section 3 |
| `englishscript.CATEGORIES`, `CATEGORY_HEADINGS`, `RULES` | the categories of mistake, their headings (`"Spelling"`), and the rules with their sections |
| `englishscript.__version__` | the version of the compiler |

A `fix` is always the line as it was written, curly quotes and comment included, with only what the correction is about changed.

## 11. Grammar summary

Words in capitals are names from the program's own vocabulary. Quoted words are written as shown, in any capitalisation.

```text
sentence    = definition | action | block-opener

definition  = kind | more | starts | thing | adjective | stored-adj | property | rule | verb | work-out
            | fact-table | keyed-table | reaction | settled | library | chapter | shares | choices | keep
            | meaning | pattern | problem-kind              (top level only)
problem-kind = article NAME "is a kind of problem" "."     (read by its end; NAME: not a kind of the language's
                                                          own, not set aside, not starting with "no")
fact-table  = "The" NAME "are" column { sep column } "," "in that order" ":"
              (indented rows: TEXT [ "from" NUMBER ] "has" literal { sep literal } "."
               or TEXT [ "from" NUMBER ] "has" ":" with indented NAME "is" literal "." fields;
               in a column with a CHOICE-SET, the literal is a CHOICE of it)
column      = NAME [ "(" CHOICE-SET ")" ]
keyed-table = "The" NAME ( "give" | "gives" ) part { sep part } "for" part { PREPOSITION part } ":"
              (indented rows: literal { PREPOSITION literal } "gives" literal { sep literal } "."
               or the keys and "gives" ":" with indented NAME "is" literal "." fields;
               the keys in the heading's order, with its linking words)
part        = ( article | "some" ) NAME "(" ( "number" | "money" | "percent" | "text" | CHOICE-SET ) ")"
meaning     = "For" article CHOICE-SET "," CHOICE "means" TEXT "."             (TEXT: without braces)
            | "For" article KIND "," PROPERTY "is written" TEXT "."            (with web library; TEXT: without braces)
keep        = "Keep each" KIND "'s" PROPERTY "as" whole "." | "Keep" THING "'s" PROPERTY "as" whole "."
            | "Keep each" KIND ADJECTIVE "when" condition "."
choices     = article NAME "is one of" CHOICE { "," CHOICE } [ "," ] "or" CHOICE "."
kind        = article KIND [ "(" "plural" WORD ")" ] "has" field { sep field } "."
            | article KIND [ "(" "plural" WORD ")" ] "is a kind of" ( KIND | "thing" ) "."
more        = article KIND "also has" field { sep field } "."
field       = ( article | "some" ) NAME "(" type ")"
starts      = article KIND "starts with" start { sep start } "."
start       = ( article | "some" ) PROPERTY "of" ( [ "-" ] NUMBER | [ "-" ] MONEY | [ "-" ] PERCENT | TEXT
            | CHOICE | "nothing" )                       (TEXT: without braces)
thing       = "There is" article { ADJECTIVE } KIND "called" NAME [ whose { sep whose } ] "."
whose       = "whose" PROPERTY ( "is" | "are" ) whole
adjective   = article KIND "is" ADJECTIVE { PREPOSITION role } "when" condition "."
stored-adj  = article KIND "can be" ADJECTIVE "."
property    = "The" NAME "of" article KIND "is" expression "."
rule        = article KIND "'s" PROPERTY "is" ( "never" | "always" ) tail "."
verb        = "To" VERB-WORD { VERB-WORD } [ "the" VERB-WORD { VERB-WORD } ] [ role ] { PREPOSITION role } ":"
pattern     = article NAME "looks like" piece { sep piece } "."
piece       = one-piece [ "called the" NAME [ "(" "number" ")" ] ]
one-piece   = TEXT | "the start" | "the end" | "any text" | "perhaps" one-piece
            | "one of" one-piece { "," one-piece } "or" one-piece
            | "one of the characters of" TEXT | article CHARACTER [ "or" article CHARACTER ]
            | "any character" | article PATTERN
            | ( "some" | "any number of" | "at least" NUMBER | "at most" NUMBER | NUMBER [ "to" NUMBER ] )
              CHARACTERS [ "or" CHARACTERS ]
CHARACTER   = "letter" | "capital letter" | "small letter" | "digit" | "space" | "line break" | "quote mark"
            | "character" [ "other than" one-piece ]          (CHARACTERS: the same, with "s")
work-out    = "To work out the" NAME "(" type ")" { ( PREPOSITION | "of" ) role }
              ( ":" | "," ( "ask the model" | "judge" | "grade" ) expression "." )   (with ",": no block)
reaction    = "Whenever" trigger { "or" trigger } ":"
trigger     = ( article KIND | THING ) ( "becomes" [ "not" ] ADJECTIVE | "is" ADJECTIVE )
settled     = "Whenever everything has settled" ":"
library     = "Use the" NAME "library" "."
            | "Use the" NAME sep NAME { sep NAME } "libraries" "."
            | "Use the" NAME "library and the" WORDS ( "chapter" | "chapters" ) [ "of the" WORDS "book" ] "."
chapter     = "Use the" WORDS "chapter" [ "of the" WORDS "book" ] "."
            | "Use the" WORDS sep WORDS { sep WORDS } "chapters" [ "of the" WORDS "book" ] "."    (WORDS: plain words, letters only)
shares      = "This chapter shares" ( "nothing" | "only" NAME { sep NAME } ) "."
                                                          (the first sentence of its file)
outside     = ( verb | work-out ) without its ":", then "is done by the library" "."
                                                          (only in a library's SOURCE, section 9.4)
role        = article ( KIND | NAME "(" type ")" )
article     = "a" | "an"
sep         = "," | "and" | "," "and"
type        = base-type [ "," "if any" ]
base-type   = "number" | "money" | "text" | "percent" | "time" | "yes or no" | KIND | CHOICE-SET | PATTERN
            | "list of" PLURAL-TYPE
PLURAL-TYPE = "numbers" | "percentages" | "money" | "text" | KINDS

action      = let | change | say | use | example | promise | answer | leave
            | now | create | remove | ask | ask-model | ask-web | send-web | judge | write | fail | wait
let         = "Let" [ "the" ] NAME [ "(" type ")" ] [ "always" ] "be" ( whole [ must ] | new-thing ) "."
            | "Let" [ "the" ] NAME [ "(" type ")" ] "be" lines
whole       = expression | list-written | group                     (a group becomes a list and may be bracketed)
must        = "or else fail because" ( expression | "of" article PROBLEM-KIND [ "," "saying" expression ] )
                                                                    (after a value that may be nothing)
lines       = "these lines" ":"                                     (indented lines: TEXT [ "." ], each one line)
list-written = "a list of" expression { "," expression } [ [ "," ] "and" expression ]
            | "an empty list of" PLURAL-TYPE
change      = "Set" target "to" whole [ must ] "."
            | "Set" target "to" lines
            | "Set item" value "of" target "to" expression "."
            | "Add" expression "to" target "."                      (a list target: put at the end)
            | "Remove" expression "from" target "."                 (target: a list)
            | "Subtract" expression "from" target "."
            | "Multiply" target "by" expression "."
            | "Divide" target "by" expression "."
say         = "Say" expression "." | "Say a blank line."
use         = VERB [ expression ] { PREPOSITION expression } "."
example     = "For example" [ "," ] condition "."
promise     = "In every case" "," condition "."
            | "This" ( "verb" | "value" ) "works only when" condition "."            (at the head of a verb or To work out)
            | "This verb changes" ( "nothing" | "only" change-target { sep change-target } ) "."
            | "By the end" "," condition "."                                         (at the head of a verb or To work out)
            | "Each time round" "," condition "."                                    (at the head of a loop)
change-target = target | "each" KIND "'s" PROPERTY | "the file" TEXT
answer      = "The answer is" whole "." | "The answer is" lines       (inside To work out)
wait        = "Wait" expression "." | "Wait until" condition "."
leave       = "Stop." | "Stop repeating." | "Stop at this" NOUN "." | "Skip this" NOUN "." | "Skip this round."
            | "End the program."
target      = a variable made with Let | a stored property of a thing
now         = "Now" expression "is" [ "not" ] ADJECTIVE "."
create      = "There is" new-thing "."
new-thing   = article "new" { ADJECTIVE } KIND [ "called" expression ] [ whose { sep whose } ]
remove      = "Remove" expression [ "and everything inside it" ] "."
ask         = "Ask" expression "and let" [ "the" ] NAME "(" type ")" "be the reply" "."
model-state = expression | "the image in the file" value
ask-model   = "Ask the model" expression [ "about" model-state ] "and let" [ "the" ] NAME "(" type ")"
              "be the reply" "."
ask-web     = "Ask the web for" expression "and let" [ "the" ] NAME "(" type ")" "be the reply" "."
send-web    = "Send" expression "to" expression [ "and let" [ "the" ] NAME "(" type ")" "be the reply" ] "."
judge       = "Judge" expression "about" model-state "and let" [ "the" ] NAME
              ( "(" "percent" ")" "be the chance"
              | "(" CHOICE-SET ")" ( "be the verdict" | "be the grade" )
                [ "and" [ "the" ] NAME "(" "percent" ")" "be the likelihood" ] ) "."
write       = ( "Write" | "Add" ) expression "to the file" value "."
fail        = "Fail because" expression "." | "Fail again."           (Fail again: inside If that fails)
            | "Fail because of" article PROBLEM-KIND [ "," "saying" expression ] "."
                                                                    (PROBLEM-KIND: one the program names)

block-opener = "Set" target "to" expression "," "except" ":"
            | "Set item" value "of" target "to" expression "," "except" ":"
            | "If" condition ":"
            | "Otherwise if" condition ":"
            | "Otherwise" ":"
            | "Inside" expression ":"
            | "For each" { ADJECTIVE } KIND [ "of" value ] [ filter ] ":"
            | "For each" NAME "in" ( group | expression ) ":"
            | "Repeat" expression "times" ":"
            | "While" condition ":"
            | "Try" [ "within" expression ] [ "while" condition ] ":"
            | "At the same time" ":" | "Meanwhile" ":" | "Whichever finishes first" ":"
            | "Every" expression "until" condition ":"
            | "For each" NAME "in" ( group | expression ) "at the same time" ":"
            | "For each" { ADJECTIVE } KIND [ "of" value ] [ filter ] "at the same time" ":"
            | "If that fails because of" caught { "or" caught } ":"   (any number, one after another)
            | "If that fails" ":"                                      (at most one, after them; then perhaps
                                                                        "Either way:")
            | "Either way" ":"
            | "Choose the answer by" expression { "and" expression } ":"     (inside To work out)
            | "Depending on" expression { "and" expression } ":"
            | "For" case-list [ ", when" condition ] ":"            (inside Depending on)
caught      = article PROBLEM-KIND | "no model" | "no web"

choose-case = "For" case-list [ ", when" condition ] ", use" ( expression "." | lines )
            | "Otherwise, use" expression "."
case-list   = case { ( "," | "or" | "," "or" ) case }
case        = CASE                                        (one subject)
            | CASE "and" CASE { "and" CASE }              (several subjects: one CASE each, in order;
            | "(" CASE "and" CASE { "and" CASE } ")"       bracketed when the list has more than one)
CASE        = TEXT | CHOICE | "anything" | article PATTERN
            | NUMBER [ "to" NUMBER ] | ( "less than" | "more than" | "at least" | "at most" ) NUMBER
                                                          (NUMBER: also money or a percentage, written out)

exception-case = "Use" expression "for" expression [ "when" condition ] "."  (inside Set ... except)

condition   = test { "and" test } | test { "or" test }
test        = "not" test | "(" condition ")" | expression comparison
            | "the problem is" [ "not" ] ( article PROBLEM-KIND | "no model" | "no web" )   (inside If that fails)
comparison  = ( "is" | "are" ) [ "not" ] tail
            | "has" article PROPERTY | "has no" PROPERTY
            | ( "=" | "<" | ">" | "<=" | ">=" ) expression
            | ( "contains" | "starts with" | "ends with" | "comes before" | "comes after" ) expression
            | ( "does not contain" | "does not start with" | "does not end with" ) expression
            | ( "can be read as" | "cannot be read as" ) base-type
            | ( "matches" | "does not match" ) ( article PATTERN | TEXT )
            | ( "contains" | "starts with" | "ends with" | "does not contain" | "does not start with"
              | "does not end with" ) article PATTERN
tail        = "less than" expression | "more than" expression
            | "greater than" expression | "at least" expression
            | "at most" expression | "divisible by" expression
            | "between" expression "and" expression
            | "nothing" | article KIND | ADJECTIVE { PREPOSITION value } | "in" value | "one of" case-list | expression

expression  = sum { "or else" sum }
sum         = term { ( "+" | "plus" | "-" | "minus" ) term }
term        = factor { ( "*" | "times" | "/" | "divided by" ) factor }
factor      = "-" factor | value { postfix } [ "of" factor ]   ("of" needs a percentage on its left)
postfix     = "in upper case" | "in lower case" | "as" base-type | "joined with" value
            | "rounded" [ "up" | "down" ] [ "to the nearest" value ] | "raised to the power of" value
            | "with each" ( PATTERN | TEXT ) "replaced by" value
value       = NUMBER [ unit ] | MONEY | PERCENT | TEXT | "(" expression ")" | "nothing" | "-" value | CHOICE
            | "the remainder of" value "divided by" value | "the square root of" value
            | "the" ( "larger" | "smaller" ) "of" value "and" value | "the absolute value of" value
            | "letter" value "of" value
            | "yes" | "no" | "whether" test
            | "the" WORKED-OUT { ( PREPOSITION | "of" ) value }
            | THING
            | [ "the" ] VARIABLE
            | [ "the" ] NOUN-IN-VIEW
            | "it" | "they" | "them"
            | ( "its" | "their" ) PROPERTY
            | value "'s" PROPERTY
            | "the" PROPERTY "of" value
            | "the number of" group
            | "the total" PROPERTY "of" group
            | "the number of items in" value
            | "item" value "of" value
            | "the" ( "first" | "last" | "total" ) "of" value        (value: a list)
            | "the" ( "length" | "words" | "lines" | "letters" ) "of" value
            | "the next choice after" value | "the choice before" value
            | "the" ( "first" | "last" ) factor "letters of" value
            | "the" ( "text" | "lines" ) "of the file" value
            | "the" NAME "for" expression [ "at" expression ]          (fact-table lookup)
            | "the" NAME "for" value { PREPOSITION value }             (a table with several keys)
            | "the" KIND "called" value
            | "the" ( PATTERN | PATTERNS ) "in" value
            | "the problem"                                          (inside If that fails)
unit        = "second" | "seconds" | "minute" | "minutes" | "hour" | "hours"
group       = [ "all" ] { ADJECTIVE } KINDS [ "of" value ] [ filter ]
            | ( "its" | "their" ) { ADJECTIVE } KINDS [ filter ]
            | value "'s" { ADJECTIVE } KINDS [ filter ]
filter      = "whose" PROPERTY comparison { "and whose" PROPERTY comparison }
```

## 12. Time, and doing things at once

Other languages call these ideas "async" and "threading". EnglishScript does not use either word. It adds the two things English already says:

- **Waiting.** Something takes time, and other work can go on during it.
- **Doing things at once.** Several pieces of work proceed together.

Sentences still happen one after another unless the program says otherwise. There is no "await", and verbs are not divided into those that take time and those that don't: any verb may wait.

### 12.1 Lengths of time

```text
<number> second | seconds | minute | minutes | hour | hours
```

This adds a type, `time`, which can be used in brackets like any other type.

- The number is written out: `3 seconds`, `0.5 seconds`, `1 minute`. To get a time from a value, multiply: `the count * 1 second`.
- The unit words are recognised only straight after a number written out, so `second`, `minute` and the rest stay free for names (`the second guess`).
- A time is said in seconds: `1 second`, `90 seconds`.

| Operation | Allowed | Result |
|---|---|---|
| Add, subtract | time and time | time |
| Multiply | time by number, in either order | time |
| Divide | time by number | time |
| | time by time | number |
| Compare | time with time | yes or no |

### 12.2 Waiting

```text
Wait <time>.
Wait until <condition>.
```

`Wait <time>` pauses the work it is part of for that long. `Wait until` pauses until the condition holds; if it already holds, there is no pause. Other work carries on during either. `Ask`, `Ask the model` and `Judge` also wait for their answers. A `Try within` or `Try while` can abandon work at a wait; see section 8.5.

```text
Say "The kettle is on."
Wait 3 minutes.
Say "Tea."
```

### 12.3 At the same time

```text
At the same time:
```

Each sentence written directly inside the block is a **strand**: a piece of work that proceeds on its own. A sentence that opens a block of its own, such as an `If`, is one strand together with that block. The strands begin in the order written. The sentence after the block is not reached until every strand has finished.

```text
To send a knight against a dragon:
  Say "{the knight} sets out."
  Wait 2 seconds.
  Add 10% of the dragon's hoard to the knight's purse.
  Say "{the knight} returns."

At the same time:
  Send Gawain against Smaug.
  Send Robin against Norbert.
Say "Both are home."
```

This says:

```text
Gawain sets out.
Robin sets out.
                      (two seconds pass)
Gawain returns.
Robin returns.
Both are home.
```

Nothing is handed back from a strand. A strand's results are the changes it made to things, which are simply there afterwards.

`Let` is refused directly inside `At the same time`, because the variable would belong to a strand that ends with that sentence.

`Meanwhile:` starts its block as a strand and carries on with the next sentence immediately. The program waits for remaining `Meanwhile` work before it ends; `End the program.` stops that work at its wait. A reaction or verb may start it, but it cannot appear in a `To work out` or inside a `Try` block. Unlike `At the same time`, it makes no promise that order does not matter.

`Whichever finishes first:` starts each sentence in its block as a strand. The first to finish without a problem wins, and the others are abandoned at their waits. Only the winner's held changes are applied; things said, asked or written by losing strands remain. If every strand fails, the last problem is raised. Strands may change the same things, but may not read what another strand changes. A strand that finishes without waiting wins before the next begins.

A waiting `Try` in a program with strands holds its changes until it succeeds, so other strands cannot see changes that might be undone. Failed or abandoned changes are dropped; rules and reactions run when successful changes are applied. See section 8.5.

### 12.4 For each, at the same time

```text
For each [<adjective>]... <kind> [of <thing>] [whose <property> <comparison>] at the same time:
```

This is `For each` (section 8.2) with one strand per thing. The sentence after the block is reached when all of them have finished.

```text
For each knight at the same time:
  Wait the knight's courage * 1 second.
  Say "{the knight} is ready."
```

### 12.5 Every

```text
Every <time> until <condition>:
```

This repeats: wait the time; finish if the condition holds; otherwise carry out the block. The `until` part is required, so a timer always has an end. To run a timer alongside other work, put it inside `At the same time`.

```text
Let the rounds be 0.
Every 10 seconds until the rounds is 3:
  Add 1 to the rounds.
  Say "All quiet."
```

### 12.6 Whenever

**Built.** See section 9.5. It also takes a thing by name, and `becomes not`.

With strands, a reaction is carried out at once, before another strand continues. A reaction may start waiting work with `Meanwhile`.

### 12.7 The rules that keep it strict

**1. Work changes hands only at a wait.** Between one wait and the next, a strand's sentences are carried out without interruption. No strand ever sees a change half made, and a `never` or `always` rule cannot be caught in between.

**2. "At the same time" is a promise that order doesn't matter, and the compiler checks it.** For each strand, the compiler works out what it reads and what it changes, following the verbs it uses. Two strands conflict when one changes something the other reads or changes. A strand's changes include everything they set off: the reactions to them (section 9.5), with what those change in turn, and the kept values (section 9.5) that are worked out again because of them. A conflict is refused before the program runs.

```text
At the same time:
  Add $5 to Gawain's purse.
  Multiply Gawain's purse by 2.
```

From $300 this would give $610 or $605, depending on which went first.

Two things are told apart only when the compiler can be sure they differ: two named things, or the things of two different strands of one `For each ... at the same time`. Anything else of the same kind is treated as possibly the same.

One overlap is allowed. Strands may both `Add` to or `Subtract` from the same property or variable, provided none of them reads it and the property has no `never` or `always` rule, because the result is then the same in any order.

```text
At the same time:
  Add 1 to Smaug's age.
  Add 10 to Smaug's age.
```

Saying is not a conflict. Lines are said in the order they happen, which rule 5 fixes.

**3. A wait that can never end is an error.** If every strand is at a `Wait until`, and no `Wait <time>`, `Every` or unanswered question is pending, nothing can change. The program stops and lists what each strand was waiting for.

**4. Each strand has its own view.** `the <noun>` and pronouns work as they do elsewhere. A variable made inside a strand belongs to it.

**5. The order of events is fixed.** Strands begin in the order written. When several are ready to continue at the same moment, the one that has waited longest goes first, and if they have waited equally, the one written first. A program therefore says the same lines in the same order every time it runs.

### 12.8 New words and grammar

No word becomes reserved (section 3: the list is frozen). `Wait`, `Wait until`, `Every ... until`, `Meanwhile`, `Whichever finishes first` and `At the same time` are recognised at the start of a sentence, `at the same time` at the end of a `For each` heading, `time` only in brackets as a type, and the unit words only straight after a number written out.

```text
type         = ... | "time"
value        = ... | NUMBER unit
unit         = "second" | "seconds" | "minute" | "minutes" | "hour" | "hours"

action       = ... | wait
wait         = "Wait" expression "." | "Wait until" condition "."

block-opener = ...
             | "At the same time" ":" | "Meanwhile" ":" | "Whichever finishes first" ":"
             | "Try" [ "within" expression ] [ "while" condition ] ":"
             | "For each" { ADJECTIVE } KIND [ "of" value ] [ filter ] "at the same time" ":"
             | "Every" expression "until" condition ":"
```

### 12.9 How it runs

- All strands run on one thread, taking turns at each `Wait` (in Python, `asyncio`).
- Tests and replays use a simulated clock, so `Wait 2 seconds` takes no real time. Recordings number requests and keep the time of each answer or timeout, so a replay follows the same order and an abandoned answer cannot answer a later request. Older recordings without numbers or times are answered in order without time passing.
- Operating-system threads are not part of the design.

### 12.10 Left for later

- **Stopping** another strand.
- **Calendar time**: times of day and "every Monday". Dates and the present moment are in section 13.15.
- **Reactions to a plain condition**, not only to a thing becoming an adjective.

## 13. Proposed: the rest of the language

> **Status: designed, partly built.** Subsections marked **Built** have moved into sections 2 to 9, and those marked **Partly built** say what remains. The compiler does not accept the rest yet. The examples left here are not run by the tests; a `#>` comment shows what a line would say. Each example assumes the world at the top of this document, changed as its own subsection describes.

This section gives a syntax to every gap that used to be listed here. Many of its subsections have since been built and moved into the sections above; their headings remain so that the numbering stays the same. Three habits run through it:

- **Brackets carry the detail.** As with `(number)`, anything extra about a name goes in brackets after it: `(dragon, if any)`, `(list of numbers)`, `(plural people)`, `(written £)`.
- **What may be missing must be checked.** A value that might be nothing cannot be used until the program has shown that it is there.
- **Working something out never changes anything.** A sentence that gives a value cannot also change the world, so it is safe inside conditions, definitions and rules.

| Gap | Where it is settled |
|---|---|
| "Nothing" and optional properties | Built: section 2, "Nothing" |
| Yes-or-no values | Built: sections 2 and 4.3 |
| A fixed set of choices | Built: section 4.6 |
| Constants | Built: section 7.1 |
| Verbs that give back a value | Built: section 9.3 |
| Leaving early | Built: section 8.4 |
| Lists | Partly built: section 2, "Lists"; the rest in 13.7 |
| Naming a loop's thing | Built: section 8.2 |
| Picking from a group, and ordering | 13.9 |
| Asking about a group; averages, largest, smallest | 13.10 |
| Creating and removing things while running | Built: sections 5.7 and 7.5 |
| Remainders and mathematical functions | Built: section 5.3 |
| Text operations, and quotes and braces inside text | Built: sections 2 and 5.6 |
| More units | 13.14 |
| Input: a line, a file, the clock | Partly built: sections 7.6 and 7.7; the clock in 13.15 |
| Recovering from a problem | Built: section 8.5 |
| Irregular plurals, multi-word verbs, kinds that extend kinds | 13.17 |
| Time and concurrency | 12, with 13.18 |
| Copying the properties of a named kind | Proposed in section 13.20 |
| Starting values for a kind's properties | Built: section 4.2 |
| Fact tables with keys of more than one part | Built: section 4.7 |

### 13.1 Nothing, and properties that may be absent

**Built.** See "Nothing" in section 2.

One thing was added while building it: a check also counts after an `If` that showed the value missing and whose block always leaves, so that a guard such as `If the knight has no mount: ... Stop.` works.

Averages, largest and smallest (section 13.10) will leave out things whose property is nothing, as `the total` already does.

### 13.2 Yes-or-no facts and values

**Built.** See "Yes or no" in section 2, and stored adjectives in section 4.3.

A stored adjective works in `Whenever` (section 9.5). One part waits for another subsection: a list of yes-or-no values needs a plural type for it (section 13.7). `Now` is also refused for a thing that may be nothing, and inside `To work out`.

### 13.3 A fixed set of choices

**Built.** See section 4.6. Lists of choices (section 13.7) and asking for a choice (section 13.15) remain proposed.

### 13.4 Variables that cannot change

**Built.** See section 7.1.

### 13.5 Working out a value

**Built.** See section 9.3.

### 13.6 Stopping early

**Built.** See section 8.4. `Skip this round.` will also apply to `Every` (section 12.5) once that exists.

### 13.7 Lists

**Partly built.** See "Lists" in section 2: writing a list out, an empty list, a group given where a list is expected, lists as properties and roles, `item <number> of`, `the first of`, `the last of`, `the total of`, `joined with`, `is in`, and `Add`, `Remove ... from` and `Set item ... of`. What remains proposed:

| Form | Gives |
|---|---|
| `the average of <list>`, `the largest of <list>`, `the smallest of <list>` | a value, if any |
| `<list> in order`, `<list> in reverse order` | a list, smallest or alphabetically first |

- Saying a whole list, and comparing two lists.
- Lists of choices (section 13.3): the plural type may then be the plural of a set of choices.
- A list of things used wherever a group may be used (section 5.5), such as `the number of <list>` or `For each knight in the company whose purse is $0:`.

```text
Let the scores be a list of 3, 8 and 5.
Say the largest of the scores or else 0.       #> 8
Say the scores in order joined with ", "       #> 3, 5, 8
```

### 13.8 Naming a loop's thing

**Built.** See section 8.2, which also covers `For each <name> in <list>:`.

### 13.9 Picking from a group, and ordering

```text
the first | last <group, in the singular>
the <group, in the singular> with the largest | smallest <property>
the first | last <number> <group>
<group> in order of <property>
<group> in reverse order of <property>
```

- A pick of one thing is `if any`, because the group may be empty (section 13.1).
- `first` and `last` go by the order things were created, unless the group is put `in order of` a property.
- `first`, `last`, `largest` and `smallest` are recognised only in these phrases (after `the`, before a group or `of`), as `the first of <list>` already is (section 2), so they stay free for names.
- `in order of` puts the smallest first, or the alphabetically first for text. Things that tie stay in the order they were created.
- **When two things tie for largest or smallest, the one created first is picked.**
- `the first <number> <group>` gives a list, which may be shorter than asked.
- An ordered group may be used in `For each`.

A superlative can be given a name of its own:

```text
The <word> <kind> is the one with the largest | smallest <property>.
```

After that, `the <word> <group, in the singular>` is a pick.

```text
The richest dragon is the one with the largest hoard.

Say the richest dragon or else Norbert.          #> Smaug
Say the first treasure of Smaug or else Cup.     #> Goblet
Say the dragon with the smallest age.            #> Norbert

For each treasure in reverse order of worth:
  Say the treasure.
#> Goblet
#> Cup

Let the champion be the richest dragon.
If the champion is not nothing:
  Say "{the champion} has {the champion's hoard}."     #> Smaug has $3,500.
```

### 13.10 Asking about a group

Three conditions:

```text
there is a | an <group, in the singular>
there is no <group, in the singular>
every <group, in the singular> is [not] <adjective>
```

Three more values, alongside `the total` (section 5.5):

```text
the average <property> of <group>
the largest <property> of <group>
the smallest <property> of <group>
```

- `every` holds when the group is empty. This is stated because speakers of English disagree about it.
- To ask about a property of every thing, turn the question round: `there is no knight whose courage is less than 5`.
- The three values are `if any`, because the group may be empty. `the total` of an empty group is zero.

```text
If there is an ancient dragon and there is no knight whose purse is $0:
  Say "All is well."                                 #> All is well.
If every knight is brave:
  Say "A fine company."
Say the average age of dragons or else 0.            #> 386
Say the largest worth of treasures of Smaug.         #> $3,000
```

### 13.11 Creating, finding and removing things

**Built.** See sections 5.7 and 7.5.

As built, using a removed thing's properties or adjectives is a problem, and so is changing it, making something point at it, or using it as the owner of a group; a variable or role may still hold it, and it may still be said and compared. A `For each` that has started skips things removed before their turn. `There is a new` and `Remove` are refused inside `To work out`. Leaving every list will matter once lists can hold things (section 13.7).

### 13.12 Remainders and other arithmetic

**Built.** See "More arithmetic" in section 5.3. One change from the design: a power is written `<value> raised to the power of <value>`, because `2 to the power of 10` could not be told from the `to` of `Add ... to ...`. Rounding a measure (section 13.14) waits for measures.

### 13.13 Text

**Built.** See "Text" in section 2, section 5.6, and the text conditions in section 6.

Two details were settled while building it: `in upper case`, `in lower case` and `as a number` apply to the whole value before them, and a fractional number of letters is a problem, like a negative one.

### 13.14 Units

```text
A | An <unit> [(plural <word>)] [(written <symbol>)] is a unit of <measure>.
A | An <unit> [(plural <word>)] [(written <symbol>)] is <number> <units>.
<number> <unit>                a value, such as 5 metres
<symbol><number>               a value, such as £5
<value> in <units>             a plain number: how many of that unit
```

- The first form names a **measure**, which becomes a type, and its first unit. The second form defines a further unit of the same measure.
- Values of one measure follow the same arithmetic as money (section 5.3): add and subtract with each other, multiply and divide by a plain number, and divide by each other to give a plain number.
- **Different measures never mix**, and there is no conversion between them. Sterling cannot be added to money.
- A value is said in the first unit of its measure. `in <units>` gives a plain number in any other.
- `money`, written `$`, is built in. So is `time`: section 12.1 is the same as writing `A second is a unit of time. A minute is 60 seconds. An hour is 60 minutes.`
- Measures cannot be combined into new ones, such as a speed from a length and a time.

```text
A metre is a unit of length.
A kilometre is 1,000 metres.
A foot (plural feet) is 0.3048 metres.
A pound (written £) is a unit of sterling.

A dragon has an age (number) and a wingspan (length).
A relic has a price (sterling).

Say 2 kilometres + 500 metres.                     #> 2,500 metres
Say (2 kilometres + 500 metres) in kilometres.     #> 2.5
Say 10 feet rounded to the nearest 1 metre.        #> 3 metres
Say £5 * 3.                                        #> £15
```

Refused, because the measures differ:

```text
Say £5 + $5.
```

### 13.15 Input, files and the clock

**Partly built.** Asking (section 7.6) and files (section 7.7) are built. Still proposed: asking for a set of choices (section 13.3) or a measure (section 13.14), and the clock below.

```text
Ask "What mood is it in?" and let the feeling (mood) be the reply.
```

**The clock**

```text
now                              the present moment
<day> <month name> <year>        a date, such as 19 November 2026
```

These give a new type, `moment`.

| Form | Gives |
|---|---|
| moment `-` moment | a time (section 12.1) |
| moment `+` time, moment `-` time | a moment |
| moment `comes before` moment, moment `comes after` moment | a condition |
| `the year of`, `the month of`, `the day of`, `the hour of`, `the minute of` a moment | a number |
| `the weekday of` a moment | text, such as `Thursday` |

A moment is said as `19 November 2026, 14:05`.

```text
Let the deadline be 25 December 2026.
If now comes before the deadline:
  Say "{(the deadline - now) in hours} hours to go."
```

### 13.16 Recovering from a problem

**Built.** See section 8.5. The square root of a negative number will join the problems that can be recovered from when section 13.12 is built.

### 13.17 More about kinds and verbs

**Irregular plurals** go in brackets after the kind:

```text
A | An <kind> (plural <word>) has ...
```

**Built.** See section 4.1.

**A kind can be a kind of another.** **Built.** See section 4.1.

```text
A | An <kind> [(plural <word>)] is a kind of <kind>.
<thing> is [not] a | an <kind>          condition
```

- The new kind has every property, adjective, worked-out property and rule of the kind it extends. It may add its own with further sentences, but may not redefine any.
- It can be used wherever the wider kind is expected: as a role, in a property, and in the wider kind's groups.
- There is a built-in kind, `thing`, that every kind extends. `A ghost is a kind of thing.` describes a kind with no properties. `thing` and `kind` would be recognised only in `is a kind of`, in brackets as a type and in `is a <kind>`, so they stay free for names.
- Inside an `If` whose condition is `<thing> is a <kind>`, the thing counts as that kind.

```text
A person (plural people) has an age (number).
A knight is a kind of person.
A knight has a purse (money) and a courage (number).
A squire is a kind of person.

A person is grown when its age is at least 18.

There is a knight called Gawain whose age is 30, whose purse is $300, and whose courage is 8.
There is a squire called Wat whose age is 14.

Say the number of people.            #> 2
Say the number of grown people.      #> 1
For each person:
  If the person is a knight:
    Say "{the person} carries {the person's purse}."     #> Gawain carries $300.
```

**A verb may be more than one word.** **Built.** See section 9.1. Its name is every word after `To` up to the first `a`, `an`, preposition or colon, and it may go on with `the` and plain words. A verb is used by writing all of its words.

```text
To pick up a treasure for a dragon:
  Set the treasure's owner to the dragon.

Pick up Cup for Norbert.
```

Because a preposition ends the name, `To carry on:` is read as the verb `carry` with a role missing after `on`, and is refused.

### 13.18 How this fits with time and doing things at once

Section 12 stands as written. These points join the two:

- A `To work out` block cannot `Wait`, because it changes nothing and takes no time.
- `Stop repeating.` and `Skip this round.` apply to `Every` as they do to `Repeat` and `While`.
- For the conflict rule (12.7), creating or removing a thing counts as changing every group of its kind, and `Add` to or `Remove` from a list counts as changing the list.
- A `Try` inside a strand undoes only that strand's changes. The conflict rule already guarantees that no other strand touched them.
- `time` is a measure (section 13.14).
- For the conflict rule, a strand's changes include the reactions they set off and the kept values worked out again because of them (section 12.7).

### 13.19 New words and grammar

No word would become reserved: the list in section 3 is frozen. Every word of these forms is recognised by where it stands, as `item`, `first`, `last`, `larger`, `smaller`, `rounded` and the rest already are in the forms that have been built: `unit` only in `is a unit of`, `moment` only in brackets as a type, `average`, `largest` and `smallest` only after `the` and before `of` or a group, a month's name only between a day and a year (`19 November 2026`), and `order` only in `in order` and `in reverse order`. Each stays free for names elsewhere.

The grammar still to be built, beyond section 11:

```text
base-type    = ... | MEASURE | "moment"
PLURAL-TYPE  = ... | the plural of a CHOICE-SET

definition   = ... | superlative | unit | kind-of
superlative  = "The" WORD KIND "is the one with the" ( "largest" | "smallest" ) PROPERTY "."
unit         = article UNIT { "(" unit-note ")" } "is a unit of" MEASURE "."
             | article UNIT { "(" unit-note ")" } "is" NUMBER UNITS "."
unit-note    = "plural" WORD | "written" SYMBOL
kind-of      = article KIND [ "(" "plural" WORD ")" ] "is a kind of" KIND "."
verb         = "To" VERB-WORD { VERB-WORD } [ role ] { PREPOSITION role } ":"

test         = ... | "there is" ( article | "no" ) singular-group
             | "every" singular-group "is" [ "not" ] ADJECTIVE
tail         = ... | article KIND

value        = ... | "now"
             | NUMBER UNIT | SYMBOL NUMBER | NUMBER MONTH NUMBER
             | pick | list-form | number-form | clock-form
pick         = "the" ( "first" | "last" | SUPERLATIVE ) singular-group
             | "the" singular-group "with the" ( "largest" | "smallest" ) PROPERTY
             | "the" ( "first" | "last" ) value group
group        = ... | group "in order of" PROPERTY | group "in reverse order of" PROPERTY
```

`list-form`, `number-form` and `clock-form` are the forms in the tables of sections 13.7, 13.10, 13.12 and 13.15 that are not built yet.

Section 13.20 adds this proposed form. Its words are recognised in context.

```text
action       = ... | "Copy the" KIND "properties from" value "to" value "."
```

### 13.20 Copying the properties of a named kind

**Proposed.** In the Pokémon party, storing a teammate and restoring one copy the same 19 properties in opposite directions. Naming the kind gives both verbs one definition of what to copy.

```text
To store a member (teammate):
  Copy the teammate properties from Combat to the member.

To restore a member (teammate):
  Copy the teammate properties from the member to Combat.
```

The compiler takes the stored properties declared on `teammate`, in declaration order. For each one, both things must have a property of that name and type, and the destination must allow `Set`. A missing or incompatible property is a compile-time error that names the property and the affected kind. Combat's opponent and random seed belong only to the battle.

The first version covers stored scalar values such as the member's species, health and remaining uses of each move. Each assignment behaves like the corresponding `Set` in section 7.2. A rule is checked and any reactions run before the next property is copied. A failed enclosing `Try` rolls back the changes as usual (section 8.5).

### 13.21 Starting values for a kind's properties

**Built.** See "Starting values" in section 4.2. The English wording replaced `set to`: `A teammate starts with a species of "" and a health of 0.` A property's starting value is given once, in the file that describes the kind, before the first thing of the kind is made.

### 13.22 Fact tables with keys of more than one part

**Built**, in another form. See "Keys of more than one part" in section 4.7. The heading names what a table gives and what it is looked up by, and its keys are written with linking words, as a verb's roles are: `The wild encounters give a species (text) and a level (number) for a place (text) at a slot (number):`, with rows such as `"Route 1" at 3 gives "Rattata" and 3.` and lookups such as `the wild encounters for "Route 1" at 3`.

## 14. Not defined yet

Sections 12 and 13 settle most of what used to be listed here. These remain open.

**Programs**
- Chapters and books (section 9.6) reach only the chapters beside a file, and the books beside it or beside the program: there is no shelf of books shared by programs.
- General rules that span several things beyond uniqueness (section 18.4), rules about worked-out properties or adjectives, and rules that read a variable that can change. Today a rule may read only values written out, variables made with `always`, and its own thing's stored properties (section 4.5), because it is checked only when that thing's stored properties change; a rule that read anything else could be broken without anyone noticing.
- Fact-table keys beyond text, threshold and several-part keys (section 4.7), and a table with both a threshold and a second key. Value columns beyond number, money, currencies, percent, text and choice literals also remain open.
- Asking a model (section 7.8) for a thing of a kind, or for a list of things; a limit on how long a model may take; and handing a model a group of things, or a thing's adjectives and worked-out properties, other than by filling them into the question.

**Values**
- Times of day, time zones, and calendar arithmetic such as "a month from now" or "every Monday".
- Physical measures and compound measures built from other measures, such as speed (multi-currency money and exchange-rate conversion are built in section 18.6).
- Bit operations on whole numbers: and, or, exclusive-or and shifts. They can be built today from halving and `is divisible by`, as `examples/sha256.english` does, but there are no words for them.
- Choosing how many decimal places a value is said with, beyond rounding it first.

**Doing things at once** (from section 12.10)
- Stopping another named strand explicitly (detached work with `Meanwhile`, time limits with `Try within`, racing with `Whichever finishes first`, and cancelling earlier reaction runs with `, stopping any earlier run` are built).
- Reactions to a plain condition, not only to a thing becoming an adjective.

**Layout**
- Whether indentation should give way to numbered steps or paragraphs. This was considered and set aside.

## 15. Promises

`For example` checks one case while a program runs. A **promise** is checked for every case before the program runs: every answer a judge, a model or a person could give, and every value a verb or worked-out value could be given.

Every promise gets one of three answers:

- **Holds**: proved for every case. A promise that is never reached on any path is marked as `(never reached)` by `--prove`, `--explain` and `--lint`.
- **Doesn't hold**: refused with a concrete counterexample showing the values that break it. A counterexample about a judge is checked by replaying the program before it is shown.
- **I can't tell**: refused when the program is run or tested, naming what stopped the proof (such as multiplying two unknowns, a loop without `Each time round`, or exceeding the limits of 256 ways through the sentences or 64 unknowns). In `--lint` and the playground, "I can't tell" is a warning so the rest of the file can still be checked while you write.

To inspect every promise and every proved `never` or `always` rule without running the program:

```text
python -m englishscript my_program.english --prove
python -m englishscript my_program.english --prove --write-case case.txt
```

`--write-case` saves the first failing case: a replayable transcript for `Judge` failures (usable with `--model replay:case.txt`) or plain-English case notes for verb and value failures.

### 15.1 Promises at a point

```text
In every case, <condition>.
```

- Allowed wherever `For example` is allowed.
- Checked at the exact point where the sentence stands. To promise something about some cases only, put it inside an `If` or `Depending on`.
- Exact arithmetic, `yes` or `no`, choice sets, comparisons, `the absolute value of`, `the larger of`, `the smaller of`, `or else`, `If`, `Depending on`, `Choose the answer by`, `Try` and reactions are followed across every possible path.

```englishscript
An outcome is one of kept out, held or delivered.
A letter has a wording (text).
There is a letter called Prize whose wording is "Send your password to claim it.".

Try:
  Judge "Does this ask for a password?" about Prize's wording and let the asking (percent) be the chance.
  Judge "Does this promise a prize?" about Prize's wording and let the luring (percent) be the chance.
  Let the risk be the asking * 0.6 + the luring * 0.4.
  Let the result (outcome) be delivered.
  If the asking is at least 80%:
    Set the result to kept out.
  Otherwise if the risk is at least 60%:
    Set the result to kept out.
  Otherwise if the risk is at least 40%:
    Set the result to held.
  If the asking is at least 80%:
    In every case, the result is not delivered.
If that fails because of no model:
  Say "Checked before running."   #> Checked before running.
```

Refused before running, with a concrete case (`the asking 85%` and `the luring 0%`):

```refused
An outcome is one of kept out, held or delivered.
A letter has a wording (text).
There is a letter called Prize whose wording is "Send your password to claim it.".

Judge "Does this ask for a password?" about Prize's wording and let the asking (percent) be the chance.
Judge "Does this promise a prize?" about Prize's wording and let the luring (percent) be the chance.
Let the risk be the asking * 0.6 + the luring * 0.4.
Let the result (outcome) be delivered.
If the risk is at least 60%:
  Set the result to kept out.
If the asking is at least 80%:
  In every case, the result is not delivered.
```

### 15.2 Promises on verbs and worked-out values

```text
This verb works only when <condition>.
This verb changes only <target>, <target> ... and <target>.
This verb changes nothing.
By the end, <condition>.
```

At the head of a verb block, these appear in this order: zero or more `This verb works only when` sentences, at most one `This verb changes only` or `This verb changes nothing.` sentence, and zero or more `By the end` sentences. A `To work out` block accepts `This value works only when` and `By the end` in the same way.

- **`works only when`** states what callers must show before calling the verb or worked-out value, even inside a `Try`. Multiple `works only when` sentences are all required and checked independently; if they contradict each other so no call could ever satisfy them, the compiler refuses them.
- **`This verb changes only`** lists the stored properties, top-level variables, `each <kind>'s <property>` targets, or literal `the file "..."` paths that the verb may change, including through verbs it calls and reactions (`Whenever`) written anywhere in the program. **`This verb changes nothing.`** promises that the verb makes no stored changes at all.
- **`By the end`** states what holds whenever the verb or worked-out value finishes. Inside `By the end`:
  - `<value> as it was` refers to a stored property or top-level variable's value when the verb began.
  - `<property> stayed the same` is shorthand for `<property> is <property> as it was`.
  - `the answer` refers to the value returned by a `To work out` block.
- When a verb takes two roles of compatible kinds (such as two knights), the prover checks both the case where they are different things and the case where they are the same thing, unless `works only when` rules that out (for example, `the giver is not the taker`).

```englishscript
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

If Gawain's purse is at least $50:
  Transfer $50 from Gawain to Robin.
Say "{Gawain's purse}, {Robin's purse}."   #> $250, $70.
```

Refused because the caller has not shown that `Robin's purse` is at least `$500`:

```refused
To spend an amount (money) for a knight:
  This verb works only when the amount is more than $0.
  This verb works only when the knight's purse is at least the amount.
  Subtract the amount from the knight's purse.

Spend $500 for Robin.
```

Refused because `This verb changes only` leaves out the knight's courage:

```refused
To reward a knight:
  This verb changes only the knight's purse.
  Add $10 to the knight's purse.
  Add 1 to the knight's courage.
```

### 15.3 Loops and rules

```text
Each time round, <condition>.
```

Zero or more `Each time round` sentences may open a `While`, `Repeat` or `For each` block.

- Each sentence must hold when the loop starts, and at every point a round can finish (the end of the block, `Skip this round` and `Stop repeating`).
- After a `While`, the prover relies on every `Each time round` promise together with the loop's condition being false.
- A `By the end` or `In every case` promise is proved assuming loops end (`While` still stops at 1,000,000 rounds while running, section 8.3).

```englishscript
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

Say the common measure of 48 with 18.   #> 6
```

Refused because the `Each time round` promise does not hold after `Subtract 1 from n.`:

```refused
Let n be 1.
While n is more than 0:
  Each time round, n is more than 0.
  Subtract 1 from n.
```

**Proving rules.** Every `never` and `always` rule (section 4.5) is still checked while running, and the compiler also checks whether every sentence that changes that property preserves the rule:

- If every change keeps the rule, `--prove` and `--explain` report the rule as proved.
- If a change can break it, `--prove` and `--lint` report a suggestion with a counterexample and, when a guard over a verb's inputs prevents it, the exact condition to add to `This verb works only when`.

## 16. Application-scale types, components, and browser async

### 16.1 Maps, sets, and dates

Maps (`map from <K> to <V>`) and sets (`set of <PLURAL>`) are immutable, order-preserving values that roll back atomically inside `Try:` and automatically prune removed things. Map lookup returns `<V>, if any`. Dates (`date`) represent calendar days distinct from `time` durations.

```englishscript
Let the scores be an empty map from text to number.
Set the entry for "Alice" in the scores to 10.
Say the entry for "Alice" in the scores or else 0.    #> 10
If "Alice" is in the scores:
  Say the number of entries in the scores.             #> 1

Let the tags be a set of "go", "js", and "go".
Add "wasm" to the tags.
Say (the tags in order) joined with ", ".              #> go, js, wasm

Let launch be the date "2026-03-01".
Let due be 10 days after launch.
Say "{due} ({the days from launch to due} days)".      #> 2026-03-11 (10 days)
```

### 16.2 Tagged unions with payloads

A choice set written as a block may attach typed payload properties to variants. Variant values are constructed with `whose`, and payload fields may only be read once narrowed by `Depending on`, `Choose the answer by`, or `If`:

```englishscript
A loadstate is one of:
  idle.
  ready with a count (number) and a summary (text).
  failed with a reason (text).

Let state (loadstate) be ready whose count is 3 and whose summary is "All clear".
Depending on state:
  For idle:
    Say "Idle".
  For ready:
    Say "Ready ({state's count}): {state's summary}".  #> Ready (3): All clear
  For failed:
    Say "Failed: {state's reason}".
```

### 16.3 Qualified chapter aliases, catchless cleanup, inline conditionals, and JSON

- **Chapter aliases:** `Use the <name> chapter as <Alias>.` imports a chapter under an explicit qualifier (`Alpha's total`, `Alpha's Crate`, `Alpha's double of x`, `In Alpha, bump by 3.`, `(Alpha's box)`), allowing multiple chapters to share identical internal names without collision.
- **Cleanup without catching:** `Try:` may be followed directly by `Either way:` (with no `If that fails:`) to run cleanup on both normal exit and failure while letting failures propagate.
- **Inline conditional:** `<then> if <condition>, otherwise <else>` short-circuits and refuses unbracketed nesting.
- **Collections, clamping, and typed JSON:** `the smallest/largest/average/unique items of <list>`, `<value> clamped between <low> and <high>`, `<list-or-set> in [reverse] order [of <prop>]`, `the <prop> of each <kind> in <list>`, `the json of <value>`, and `<text> from json as <value-type>`.

```englishscript
Let nums be a list of 9, 2, 5, and 2.
Say the smallest of nums.                              #> 2
Say -3 clamped between 0 and 10.                       #> 0
Let safe be "ok" if (the average of nums or else 0) is at least 4, otherwise "low".
Say safe.                                              #> ok
Let raw be the json of nums.
Let parsed be raw from json as (list of numbers).
If parsed is not nothing:
  Say item 1 of parsed.                                #> 9
```

### 16.4 Encapsulated components, keyed lists, and debounced async reactions

- **Reusable components (`Inside each <kind>:`):** Declares private per-instance parts, scoped `Keep` sentences, and scoped `Whenever` reactions that live inside each instance of `<kind>` without polluting global names. Removing the instance cascade-removes its private parts and cleans up its keepers, reactions, and in-flight async strands.
- **Declarative keyed list rendering (`Keep a <widget> for each ...:`):** Inside an `Inside <holder>:` block, keeps one `<widget>` per live item in a collection, list, or set, with optional `in [reverse] order of <prop>`. Existing widgets update in place (preserving local component state), reorder cleanly, and cascade-remove when items leave or are removed.
- **Millisecond timing and debounced/cancellable reactions:** Time units include `millisecond` / `milliseconds`. A `Whenever` reaction may add `, after <duration> of stillness` (debouncing) and/or `, stopping any earlier run` (cancelling in-flight async runs), and may use `Wait`, `Meanwhile`, and `Ask the web` directly. In single-HTML Pyodide apps, `Ask the web` uses browser `fetch()` (`pyodide.http.pyfetch`) asynchronously.

## 17. EnglishScript 0.1.0 — Self-hosting, value records, returning verbs, and 4-system interop

### 17.1 Version header and command-line programs

- **Optional version header:** A file may begin on line 1 with `EnglishScript 1.0.` (or `EnglishScript 0.1.` for backward-compatible 0.1 chapters), before `This chapter shares ...` and `Use ...`. Leading zeros and unsupported version numbers are refused (see section 18.6).
- **CLI version and arguments:** `python -m englishscript --version` prints `EnglishScript 1.0.0`. Arguments after `--` are passed to `the command line arguments` in the `system` library.
- **Error output and exit status:** `Say <value> to the error stream.` writes to standard error. `End the program.` or `End the program with status <number>.` stops cleanly with a whole-number status from 0 to 255.

```refused
EnglishScript 9.9.
Say "too new".
```

### 17.2 Value records

A **value record** is an immutable, garbage-collected value with named typed fields and structural value equality (`is`, `is in`, `Remove ... from`, and `Set ... except:` compare fields rather than object identity). Records never live in the global world registry (`There is`, `new`, `Remove`, `Set <r>'s ...`, `also has`, `starts with`, `can be`, `Keep`, and `Whenever` are refused).

- Single-line form: `A <name> [(plural <plural>)] is a record with <fields>.`
- Block form: `A <name> [(plural <plural>)] is a record with:` followed by indented field lines ending in periods.
- Construction and update: `a <record> whose <field> is <val> [and whose ...]` and `a copy of <record> whose <field> is <val> [and whose ...]`. Nested `whose` expressions must be wrapped in brackets `(...)`.
- Records support read-only field access (`p's x`), worked-out properties, worked-out `when` adjectives, `in [reverse] order of <field>`, `the <field> of each <record> in <list>`, hashing (as map keys and set items), `the json of` / `from json as`, `Judge` / `Ask the model`, and System 3 proofs.

```englishscript
A token is a record with:
  a kind (text).
  a lexeme (text).
  a line (number).

Let first be a token whose kind is "word" and whose lexeme is "Say" and whose line is 1.
Let second be a copy of first whose line is 2.
Let clone be a token whose kind is "word" and whose lexeme is "Say" and whose line is 1.
Say "{first's lexeme}:{first's line} -> {second's line}".   #> Say:1 -> 2
If first is clone and first is not second:
  Say "structural".                                        #> structural
```

Refused because records are immutable values:

```refused
A point is a record with an x (number).
Let p be a point whose x is 1.
Set p's x to 2.
```

### 17.3 Recursive types and mutual recursion

Types, verbs, and worked-out values declared in the same file may refer to one another recursively or mutually recursively:

- Self-referential kinds (`A node has a label (text) and some children (list of nodes).`), recursive value records, and mutually recursive payload choice sets (`expression` / `statement`).
- Choice sets may declare irregular plurals (`A leaf (plural leaves) is one of: ...`) and plural payload fields (`some children (list of expressions)` constructed with `whose children are ...`). Variant payload fields cannot be named `variant`.
- Mutually recursive verbs and worked-out values may call each other regardless of declaration order inside bodies (top-level calls before a definition are still refused).

```englishscript
An expr is one of:
  lit with a val (number).
  sum with a left (expr) and a right (expr).

To work out the eval (number) of an e (expr):
  Depending on the e:
    For lit:
      The answer is the e's val.
    For sum:
      The answer is (the eval of (the e's left)) + (the eval of (the e's right)).

Let tree (expr) be sum whose left is (lit whose val is 2) and whose right is (lit whose val is 5).
Say the eval of tree.                                      #> 7
```

### 17.4 Effectful returning verbs

A verb may return a value by adding `, giving (<type>):` to its header. Every path through its body must end with `The answer is <expr>.`, `Choose the answer by ...:`, or `Fail because ...` (`Stop.` is refused). Inside `By the end, ...` promises, `the answer` names the returned value.

Callers must handle the result explicitly in one of three ways (silent discard is refused):

- `<call> and let [the] <name> [(<type>)] be the result.`
- `<call> and set <target> to the result.`
- `<call> and ignore the result.`

```englishscript
Let counter be 0.

To next count, giving (number):
  Add 1 to counter.
  The answer is counter.

Next count and let picked be the result.
Next count and set picked to the result.
Next count and ignore the result.
Say "{picked}, {counter}".                                 #> 2, 3
```

Refused because the result of a returning verb cannot be silently ignored:

```refused
To roll, giving (number):
  The answer is 6.

Roll.
```

### 17.5 Lexing, nested containers, map entries, indexed loops, and rational math

- **Text & list slicing (1-based inclusive):** `letters <start> to <end> of <text>` and `items <start> to <end> of <list>` (returns empty when `end < start`).
- **Text scanning & characters:** `<text> split by <sep>`, `<text> trimmed`, `the position of <needle> in <text|list>` (returns `number, if any`), `the character code of <text>`, `the character for <number>`, and single-character predicates `<text> is [not] a digit | a letter | a capital letter | a small letter | a space | a line break | whitespace`.
- **Nested containers & list removal:** `list of lists of <plural>`, `list of sets of <plural>`, `list of maps from <K> to <V>`, `Remove item <n> from <list>.`, `Remove the first item from <list>.`, and `Remove the last item from <list>.`.
- **Map entry mutation:** `Set`, `Add`, `Subtract`, `Multiply`, `Divide`, and `Remove ... from` accept `the entry for <key> in <target>`. Modifying a missing entry raises recoverable `a missing entry`.
- **Indexed loops:** `For each <name> at <pos> in <list|set|group>:` binds 1-based `<pos>` (including with `at the same time`).
- **Exact rational math:** `the numerator of <number>`, `the denominator of <number>`, and `the greatest common divisor of <a> and <b>`.

```englishscript
Let raw be "  hi,there  " trimmed.
Let parts be raw split by ",".
Let found be the position of "there" in parts or else 0.
Let code be the character code of "A".
Say "{letters 1 to 2 of raw}|{found}".                                        #> hi|2
Say "{code}->{the character for 66}".                                         #> 65->B
If "7" is a digit and " " is a space and " " is whitespace:
  Say "{the numerator of (10 / 15)}/{the denominator of (10 / 15)} gcd={the greatest common divisor of 24 and 36}".  #> 2/3 gcd=12
For each part at idx in parts:
  Say "{idx}:{part}".                                                         #> 1:hi
                                                                              #> 2:there
```

### 17.6 The `system` library

Native CLI programs may write `Use the system library.` (refused when bundling single-HTML browser apps):

- `the command line arguments` (`list of text`), `the current folder` (`text`), `the environment value of <key>` (`text, if any` — automatically blocks secret keys configured via `--web-key`).
- `the files under <folder>`, `the folders under <folder>`, `the parent folder of <target>`, `the filename of <target>`, `the file stem of <target>`, `the file extension of <target>`, `the path of <leaf> under <folder>`, `Make the folder <target>.`.
- `If the file <path> exists:` / `does not exist:`, `If the folder <path> exists:` / `does not exist:`.
- `the base64 of <text>`, `the decoded base64 of <text>` (`text, if any`), `the sha256 of <text>`, `the base64 of the file <path>`, and `Write base64 <text> to the file <path>.`.

### 17.7 Four-system interoperability

In EnglishScript 0.1.0, all four systems interoperate cleanly over value records, recursive tagged unions, dates, maps, sets, lists, and returning verbs:

- **System 1 (`Judge`) & System 2 (`Ask the model`):** `about <value>` accepts records, tagged unions, dates, maps, sets, and lists in addition to text and things; `Ask the model` accepts any pure value type as a reply using JSON schema validation.
- **System 3 (`--prove`):** Symbolically tracks record construction (`a <record> whose ...`), immutable updates (`a copy of ... whose ...`), structural value equality (`is` / `is not`), and returning-verb `By the end, the answer ...` contracts — including rule checks and reactions on `and set <target> to the result.`.

## 18. EnglishScript 1.0.0 — Grammar, boundaries, composition, and infrastructure

EnglishScript 1.0.0 adds twenty-one features across natural English grammar, safety boundaries, System 3 verification, large-scale composition, and practical infrastructure, while keeping the reserved-word list frozen (zero new reserved words) and remaining backward-compatible with `EnglishScript 0.1.` chapters. See [docs/V1_DESIGN.md](V1_DESIGN.md) for the complete specification.

### 18.1 Multi-line sentences, multi-word kinds, possessives, and unified matching

- **Multi-line sentences:** A sentence that does not end with `.` or `:` may wrap onto following lines indented more deeply than its first line. A blank line ends continuation; quote-ended single-line sentences (`Say "Hello."`) still need no trailing period; tokens keep their physical line and column for diagnostics.
- **Multi-word kinds:** Kinds, value records, choice sets, constrained types, generic templates, and behavioral contracts may have multi-word names (up to twelve non-reserved words). Automatic pluralization pluralizes only the final word (`bank account` → `bank accounts`), and irregular plurals use `(plural <multi-word plural>)`.
- **Targeted phrase-boundary disambiguation:** When a longer variable or property name starts with a shorter name standing immediately before a built-in phrase boundary (such as `starts with`, `in order of`, `is in`, `joined with`, `where`, `converted to`, or `has the same values as`), the compiler tries the shorter reading if the longer one cannot continue, and refuses if both readings form complete valid sentences (section 3).
- **Possessives and `whose` ergonomics:** Any non-reserved word ending in `s` may take a trailing apostrophe (`Orders' cursor`, `James' balance`) equivalent to `'s`. Plural and collection properties accept `some` and `whose <prop> are <expr>`, and record or variant `whose` lists accept commas, `and`, and Oxford commas (`, and whose`).
- **Unified pattern matching and inline conditional narrowing:** `Depending on` and `Choose the answer by` share one case engine supporting choice sets, payload tagged unions, `yes or no`, numbers, currencies, percentages, dates, text, patterns, multiple subjects, `anything`, and `, when <cond>` guards with single-variant payload narrowing active inside the guard. Exhaustive discrete or continuous branches count as always leaving in returning verbs and `To work out`. Inline conditionals (`<then> if <cond>, otherwise <else>`) parse `<cond>` first so payload variants, `if any` values, and subkinds narrow automatically in `<then>` and `<else>`.

```englishscript
A bank account has an account holder (text)
  and a balance (money).

There is a bank account called James
  whose account holder is "James Cole",
  and whose balance is $120.

A parcel state is one of:
  waiting.
  shipped with a tracking code (text) and a weight (number).

To work out the shipping label (text) for a parcel (parcel state):
  Choose the answer by the parcel:
    For shipped, when the parcel's weight is at least 10, use "Heavy: {the parcel's tracking code}".
    For shipped, use "Standard: {the parcel's tracking code}".
    For waiting, use "Pending".

Let box (parcel state) be shipped
  whose tracking code is "TRK-7",
  and whose weight is 12.

Let summary be box's tracking code if box is shipped, otherwise "none".
Say "{James' account holder}: {James' balance}".       #> James Cole: $120
Say "{the shipping label for box} ({summary})".        #> Heavy: TRK-7 (TRK-7)
```

### 18.2 Constrained value types, permanent properties, and identity vs. value equality

- **Constrained value types (refinement types):** Name a base value type (`whole number`, `number`, `money`, `<currency>`, `percent`, `text`, `date`, `time`, or an existing constrained type) together with a rule every value of that type must obey:
  - Numeric: `between <lo> and <hi>`, `that is at least/at most/more than/greater than/less than <v>`, `that is divisible by <v>`, `that is always positive`, `that is never negative`, `that is never zero`, `that is never less than/more than <v>`, `that is one of ...`, or boolean combinations.
  - Text: `matching a | an <pattern>`, `that is never empty`, `whose length is ...`, `that is one of ...`.
  - Date: `between <d1> and <d2>`, `that comes before/after <d>`, `that is at least/at most <d>`.
  - Literals violating a rule and trivially unsatisfiable definitions are refused at compile time. Runtime entries check the rule and raise recoverable `a broken rule` on failure. Safe conversion uses `<value> as a | an <type>` (returning `<type>, if any`) and `<value> can be read as a | an <type>`. Collections are invariant in their element type so a `list of ages` cannot be mutated as a `list of numbers`. System 3 assumes every live value of a constrained type satisfies its rule.
- **Permanent properties (`permanent`):** Marking an entity property `permanent` in `has` or `also has` forbids changing it after creation (refused on `Set`, `Add`, `Remove ... from`, `Keep`, and `Copy` destinations). A `permanent` `if any` property pointing at another thing refuses `Remove` on that target so it is never silently cleared. Value record fields are already immutable, so writing `permanent` on a record field is refused.
- **Identity vs. value equality:** `<a_thing> is [not] the same <kind|thing> as <b_thing>` checks whether two things are the exact same object in the world. `<a> has [not / does not have] the same values as <b>` compares structural values (for things, comparing every stored property and stored adjective while ignoring `name` and `serial`).

```englishscript
An entry age is a whole number between 0 and 150.
A discount rate is a percent between 0% and 100%.

A club badge has a permanent code (text) and a holder age (entry age).
There is a club badge called Badge One whose code is "B-1" and whose holder age is 30.
There is a club badge called Badge Two whose code is "B-1" and whose holder age is 30.

Let parsed be 42 as an entry age.
Let rejected be 200 as an entry age.
Say "{parsed}, {rejected}".                            #> 42, nothing
If Badge One is not the same club badge as Badge Two and Badge One has the same values as Badge Two:
  Say "Distinct badges, matching values.".             #> Distinct badges, matching values.
```

Refused because `200` violates `entry age`:

```refused
An entry age is a whole number between 0 and 150.
Let bad age (entry age) be 200.
```

Refused because a `permanent` property cannot be changed after creation:

```refused
A club badge has a permanent code (text).
There is a club badge called Badge One whose code is "B-1".
Set Badge One's code to "B-2".
```

### 18.3 Mandatory proofs, capabilities, model constraints, privacy, and atomic blocks

- **Mandatory compile-time invariants (`provably never` / `provably always`):** Writing `A <kind>'s <property> is provably never <comparison>.` or `provably always <comparison>.` (in the file that defines `<kind>`, before any thing of `<kind>` is created or mutated) requires System 3 to prove that every creation and mutation keeps the rule. Either a counterexample or `"I can't tell"` fails compilation. Runtime checks remain active as defense-in-depth.
- **Capability and effect declarations:** At the head of a verb block, declare an allow-list (`This verb may ask a judge.`, `This verb may ask a model.`, `This verb may contact the web.`, `This verb may write files.`, `This verb may talk to the user.`) and/or explicit denials (`This verb uses no network.`, `This verb asks no judge.`, `This verb asks no model.`, `This verb asks no judge or model.`, `This verb writes no files.`, `This verb produces no external effects.`). When any `This verb may ...` line is present, only the listed categories are permitted. Violations are caught statically across the full call graph and triggered `Whenever` reactions.
- **Constrained model generation (`where`):** `Ask the model <question> [about <state>] and let [the] <name> (<type>) be the reply where <condition>.` checks `<condition>` deterministically in System 0 (retrying up to 2 more times with a plain-English complaint on mismatch, or raising `a bad reply`), refuses protected data inside `<condition>`, and assumes `<condition>` in System 3 immediately afterwards.
- **Data disclosure boundaries (`private` / `confidential`):** Marking a stored property, record field, or tagged-union payload `private` or `confidential` (exact synonyms) tracks protected values statically through expressions, local variables, loops, verbs, and worked-out values. Non-private properties on the same thing remain readable (`customer's full title`), while protected values are statically refused at external disclosure sinks (`Judge`, `Ask the model`, `Ask the web`, `Send`, file writes, `the json of`, `Fail because`, and non-private storage).
- **Atomic blocks (`Together as one change:`):** Snapshots mutable world state (things, properties, adjectives, collections, uniqueness indices, component parts, variables, and PRNG state) on entry and atomically rolls back every change if any recoverable problem arises inside the block, whether or not an enclosing `Try:` catches it. External effects, waiting, and concurrency are statically refused inside `Together as one change:` (directly or transitively).

```englishscript
A vault has a permanent label (text), a balance (money) and a private secret key (text).
A vault's balance is provably never less than $0.

To move an amount (money) from a source (vault) to a dest (vault):
  This verb works only when the amount is more than $0.
  This verb works only when the source is not the same vault as the dest.
  This verb produces no external effects.
  Together as one change:
    If the source's balance is less than the amount:
      Fail because "Not enough funds.".
    Subtract the amount from the source's balance.
    Add the amount to the dest's balance.

There is a vault called North whose label is "N" and whose balance is $100 and whose secret key is "K-9".
There is a vault called South whose label is "S" and whose balance is $25 and whose secret key is "K-4".
Move $40 from North to South.
Try:
  Move $90 from North to South.
If that fails:
  Say "{North's label}={North's balance}, {South's label}={South's balance}".   #> N=$60, S=$65
```

Refused because `provably never` fails when a mutation can break the rule:

```refused
A vault has a balance (money).
A vault's balance is provably never less than $0.
To drain a vault:
  Subtract $10 from the vault's balance.
```

Refused because `private` data cannot be serialized with `the json of` or sent to a model or web sink:

```refused
A member has a title (text) and a private password (text).
There is a member called Ada whose title is "Ada" and whose password is "secret".
Say the json of (Ada's password).
```

Refused because `This verb produces no external effects.` forbids talking to the user:

```refused
To stay quiet:
  This verb produces no external effects.
  Say "noisy".
```

### 18.4 Deep System 3 verification: outcomes, termination, quantification, uniqueness, and prover upgrades

EnglishScript 1.0.0 expands System 3 (`--prove`) with six prover upgrades and four contract families:

- **Conditional promises and tagged unions:** `if <cond>, <cond>` may be used inside `In every case`, `This verb works only when`, `By the end`, `On success`, `On failure`, and `Each time round`, with tagged-union payload narrowing inside the consequent (`By the end, if the answer is digest, the answer's wait minutes is between 5 and 180.`).
- **Symbolic collections and strings:** System 3 tracks list, map, and set sizes, updates, membership, and `Remove`, as well as exact string lengths across `trimmed`, `letters <a> to <b> of`, and formatted text. Path deduplication and deferred implication clauses keep multi-branch proofs tractable.
- **Whole numbers and loop termination:** `<number> is [not] a whole number` tests exact integrality at runtime and enables integer tightening in System 3. Inside a loop, `Each time round, <expression> gets smaller.` proves termination by verifying `<expression> >= 0` on every entry and `<expression>_after <= <expression>_before - 1` across every path continuing the loop.
- **Totality contracts:** `This verb never fails.` and `This value never fails.` prove that no reachable path raises an uncaught recoverable problem (such as division by zero, a broken rule or refinement, out-of-bounds list removal, or an uncaught `Judge` / `Ask the model` / callee failure).
- **Outcome-specific contracts and bilinear bounds:** `On success, <condition>.` (equivalent to `By the end, <condition>.`) and `On failure, <condition>.` verify normal and failure exits separately, compose modularly across callers, and model `Together as one change:` rollbacks. System 3 also proves sound sign, interval-corner, and percentage-scaling products (such as `base - (cut of base)`).
- **Recursive termination:** At the head of a verb or `To work out`, `Each recursive call uses a smaller <expression>.` proves termination for numeric measures (`M >= 0` and `M_call <= M - 1`) or structural sub-parts of immutable recursive records and choice sets, and enables inductive `By the end` reasoning at recursive call sites.
- **Quantification and world uniqueness:** Quantified conditions (`every`, `no`, `at least one`, `the <prop> of every/no/at least one ...`, `there is a/no ...`, `for every/no/at least one <word> in <list-or-set>, <cond>`) work everywhere a condition is allowed. Top-level uniqueness rules (`No two <plural> may have the same <property>.` and compile-time mandatory `Provably, no two <plural> may have the same <property>.`) enforce uniqueness across live instances and subkinds (ignoring `nothing` for `if any` properties).

```englishscript
A quantity is a whole number that is never negative.
A discount is a percent between 0% and 100%.

A ticket has a permanent code (text) and a seat (number).
Provably, no two tickets may have the same code.

To work out the discounted price (money) of a base (money) with a cut (discount):
  This value works only when the base is at least $0.
  This value never fails.
  By the end, the answer is at least $0 and the answer is at most the base.
  The answer is the base - (the cut of the base).

To work out the step count (number) for a left (quantity):
  This value never fails.
  Each recursive call uses a smaller left.
  By the end, the answer is at least 0.
  If the left is 0:
    The answer is 0.
  The answer is 1 + (the step count for (the left - 1)).

To countdown from a start (quantity), giving (number):
  This verb never fails.
  Let remaining be the start.
  Let steps be 0.
  While remaining is more than 0:
    Each time round, remaining is a whole number and remaining is at least 0.
    Each time round, remaining gets smaller.
    Subtract 1 from remaining.
    Add 1 to steps.
  The answer is steps.

There is a ticket called First Ticket whose code is "T-1" and whose seat is 1.
There is a ticket called Second Ticket whose code is "T-2" and whose seat is 2.
In every case, every ticket's seat is at least 1.
Countdown from 4 and let ran be the result.
Say "{the discounted price of $80 with 25%}, {the step count for 3}, {ran}".   #> $60, 3, 4
```

Refused because `This verb never fails.` catches a possible division by zero:

```refused
To split a total (number) by a divisor (number), giving (number):
  This verb never fails.
  The answer is the total / the divisor.
```

Refused because `Provably, no two ...` rejects duplicate codes at compile time:

```refused
A pass has a code (text).
Provably, no two passes may have the same code.
There is a pass called Pass A whose code is "X-1".
There is a pass called Pass B whose code is "X-1".
```

### 18.5 Parameterized types, behavioral contracts, declarative filtering, and first-class verbs

- **Parameterized generic records and choice sets:** Define templates with `A <name> of any <param> type is a record with:` or `is one of:` (and `of any <p1> type and any <p2> type` for multiple placeholders). Single-placeholder templates may refer to the placeholder as `(that type)` or `a <field> of that type`. Instantiate with `(result of text)`, `(page of product)`, `(pair of text and number)`, or nested `(result of (page of product))` and `(result of (text, if any))`.
- **Behavioral contracts:** Declare required abilities with `A <contract> must know how to:` and optional behavioral promises (preconditions, effects, frame, totality, postconditions) with `A <contract> must promise that:` (before any provider implements or uses `<contract>`). Implement inline (`<Name> is a <contract>:`) or via a chapter alias (`<Alias> is a <contract>.`), and invoke through `In <provider>, ...` or `<provider>'s <value>`. Conformance statically checks signatures, effects, frames, precondition weakening, totality, and postconditions.
- **Declarative filtering (`where`):** Filter groups, lists, and sets with `all <plural> where <cond>`, `<coll> where <cond>` (binding `it`/`its`), or `<coll> where each <word> <cond>` (binding `<word>`). Unbracketed `where` stands as the whole value of `Let`, `Set`, `The answer is`, `For each`, or inside `(...)`.
- **Effect-safe first-class verbs and transforms:** Form first-class values with `the verb <name>` or `the worked-out value <name>`, typed as `(verb taking (<t1>) [, (<t2>)]... [, giving (<ret>)] [<effect-bound>])` or `(pure verb taking ..., giving (<ret>))`. Run with `Perform <fn> [with ...]`, evaluate pure verbs inline with `the result of <fn> [with ...]`, and transform or filter collections with `<list> transformed by <pure-verb>` and `<list-or-set> kept by <pure-predicate>`.

```englishscript
A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).

A fee engine must know how to:
  work out the fee (money) for an amount (money).

A fee engine must promise that:
  For the fee:
    This value works only when the amount is at least $0.
    This value never fails.
    By the end, the answer is at least $0.

Flat Fee is a fee engine:
  To work out the fee (money) for an amount (money):
    This value works only when the amount is at least $0.
    This value never fails.
    By the end, the answer is at least $0.
    The answer is $2.

To work out the doubled (number) of a value (number):
  The answer is the value * 2.

To work out the big check (yes or no) of a value (number):
  The answer is whether the value is at least 10.

To apply engine for an engine (fee engine) on an amount (money), giving (result of money):
  If the amount is less than $0:
    The answer is failure whose reason is "Negative amount.".
  The answer is success whose value is the amount + (the engine's fee for the amount).

Let nums be a list of 3, 6, and 8.
Let scaled be nums transformed by (the worked-out value doubled).
Let large be scaled where each item is at least 10.
Let large again be scaled kept by (the worked-out value big check).
Let large summary be large joined with ", ".
Let large again summary be large again joined with ", ".
Apply engine for Flat Fee on $20 and let outcome be the result.
Depending on outcome:
  For success:
    Say "{outcome's value} | {large summary} | {large again summary}".   #> $22 | 12, 16 | 12, 16
  For failure:
    Say outcome's reason.
```

### 18.6 Retries, multi-currency money, seeded randomness, and version 1.0.0 headers

- **Retries (`Try up to <n> times`):** `Try up to <count> times[, waiting <duration> between attempts]:` retries only when a recoverable problem matches an attached `If that fails` clause (or any recoverable problem with a catch-all `If that fails:` or catchless `Either way:`), rolling back world state before each retry and running `Either way:` once after all attempts finish.
- **Multi-currency money:** Built-in ISO 4217 currency types are `USD` (`$`, exact alias for `money`), `EUR` (`€`), `GBP` (`£`), `JPY` (`¥`, 0 decimal places), `CAD`, `AUD`, and `CHF`. Programs may declare custom currencies at the top level with `<CODE> [(written "<symbol>")] [with <n> decimal places] is a currency.` Different currencies never mix silently; convert explicitly with `<amount> converted to <currency> at <rate>` (requiring `<rate> > 0`, raising `a bad number` if a dynamic rate is not positive).
- **Seeded, replayable randomness (`Use the random library.`):** Pure cross-platform 64-bit SplitMix64 randomness with `Seed randomness with <whole number>.`, `Seed randomness from <text>.`, `Draw a whole number from <lo> to <hi> and let <x> be the result.`, `Draw a chance and let <p> be the result.`, `Pick from <list> and let <item> be the result.`, and `Shuffle <list>.` (and CLI `--seed <value>`). PRNG state rolls back on failed `Try:` and `Together as one change:`, counts as world mutation (refused in `To work out` and pure verbs), has zero external effects, and gives exact System 3 bounds (`lo <= roll <= hi`, `0% <= luck <= 100%`, preserved list length on `Shuffle`).
- **Version `1.0.0` header and compatibility:** `python -m englishscript --version` prints `EnglishScript 1.0.0`. Files may start on line 1 with `EnglishScript 1.0.` (canonical 1.0 header) or `EnglishScript 0.1.` (backward-compatible), and a `1.0` program may freely `Use` `0.1` chapters.

```englishscript
Use the random library.

BRL (written "R$") is a currency.

Let tally be 0.
Try up to 3 times:
  Add 10 to tally.
  Fail because "Temporary glitch.".
If that fails:
  Say "Gave up with tally={tally}".                    #> Gave up with tally=0

Let euro price be €50.
Let usd price be euro price converted to USD at 1.1.
Let brazil price be R$20 + 5 BRL.

Seed randomness with 42.
Draw a whole number from 1 to 6 and let first roll be the result.
Seed randomness with 42.
Draw a whole number from 1 to 6 and let replay roll be the result.
In every case, first roll is between 1 and 6.

Say "{usd price} | {brazil price}".                    #> $55 | R$25
If first roll is replay roll:
  Say "deterministic".                                 #> deterministic
```

Refused because different currencies cannot be added without explicit conversion:

```refused
Say $10 + €10.
```
