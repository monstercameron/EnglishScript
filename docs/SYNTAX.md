# EnglishScript syntax reference

This guide covers the EnglishScript 1.0.0 reference and the compiler in this checkout. Section 18.7 onward describes what has been added since the 1.0.0 release. Section 12 describes the implemented time and concurrency forms. Section 13 retains design notes and marks each subsection as built, partly built, or still proposed. Section 14 lists open gaps.

The examples are checked by the test suite:

- A block marked `englishscript` is compiled and run. A comment starting `#>` states a line the program says, and the test compares them.
- A block marked `english` is source for the opt-in `Use structured English.` front end. It is compiled or checked by its feature tests, which lower these readable forms into ordinary EnglishScript constructs before the compiler checks them.
- A block marked `englishscript-ai` is direct EnglishScript that needs a judge or model callback. Its example states the callback result used for the check.
- A block marked `englishscript-dev` uses forms added since the 1.0.0 release. Examples that need a listener or a tool are checked through the public compiler and the named feature tests.
- A block marked `refused` must be rejected by the compiler (or stopped while running).

The standard documentation test runs `englishscript` blocks with the small world above. AI examples are compiled and run with the listener described beside each example. Structured examples are checked by their focused feature tests.

Section 12 is built apart from the open items in section 12.10; section 13 marks each subsection with what the compiler accepts today and what remains proposed. The newer structured forms in section 18.7 are implemented behind `Use structured English.` and are checked by the focused tests for those forms. Their concise spelling is a front-end convention, not a promise that arbitrary natural-language paraphrases are accepted.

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

### Reading the same rules in English and Spanish

The ordinary compiler reads EnglishScript. With `--language en` or `--language es`, the command instead reads a shared subset with explicit types, named values, fields, dates, negative and decimal numbers, arithmetic, verbs with several roles, loops over things, output and promises. For example, save these four sentences in `price.english`.

```text
Un producto tiene un precio (dinero).
Hay un producto llamado Widget cuyo precio es $19.95.
Diga el precio de Widget.
En todos los casos, el precio de Widget es $19.95.
```

Run `python -m englishscript price.english --language es` to see `$19.95`. Add `--prove` to check the last sentence. For English names, put `{"product":{"en":"product","es":"producto"},"price":{"en":"price","es":"precio"}}` in `terms.json`. Use `--glossary terms.json --translate-to en` with the original command. Translation compiles the input and checks that reading the output recovers the same declarations and expressions. It does not run the program. Supply the same glossary when reading either version. A Spanish noun needs its gender before a program can be translated into Spanish: `{"box":{"en":"box","es":"caja","gender":"f"}}`. A glossary names concepts. It cannot add grammar or change a rule.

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
- A list, set, map or record is a value: `Let kept be haul.` gives `kept` its own, and adding to `haul` afterwards leaves `kept` as it was. A thing is itself: `Let friend be Nib.` is another way of saying the same thing.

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
Say "Smaug is {Smaug's age} and guards {Smaug's hoard}."   #> Smaug is 771 and guards $3,500.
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

- The plural type is `numbers`, `percentages`, `money`, `text`, `dates`, or the plural of a kind, a choice set, a value record, or a measure (such as `dragons`, `moods`, `lengths`), as well as nested containers. A list of verbs says how they are used: `verbs taking (seat)`, or `pure verbs taking (number), giving (number)` (section 18.5).
- A list may be kept in a variable, a role, a worked-out value or a property (`A knight has a trophy shelf (list of treasures).`). A list property that is not given when a thing is made starts empty.
- **A list written out may appear only as the whole value** of `Let`, `Set`, a `whose` part or `The answer is`, so that its commas and its `and` can't be taken for anything else. Its items must have one of the list item types above. `a list of 5` has one item.
- **A group given where a list is expected becomes a list** of the things in it at that moment: as the whole value of `Let`, `Set`, a `whose` part or `The answer is`, and as a role of a verb or a worked-out value whose type is a list. `Let the suspects be all poor dragons.` makes a list of dragons; making another poor dragon afterwards does not change it. With `the`, a group needs an adjective, and `the poor dragons` means `all poor dragons`.
- **One thing picked by size:** `the <kind> with the largest <property>`, or `smallest`, with any adjectives before the kind and `of <owner>` or `whose ...` after it: `the waiting patient with the largest score`, `the treasure of Smaug with the smallest worth`. It is nothing when no such thing exists, so check it or give an `or else`. Things whose property is nothing are passed over, and **among things that tie, the one created first is picked**. Which ones are meant goes before `with`: `with the largest score of patients` would mean the largest score itself (section 13.10).
- Lists also come from `the words of`, `the lines of` and `the letters of` (section 5.6) and from reading a file (section 7.7).

Reading a list:

| Form | Gives |
|---|---|
| `the number of items in <list>` | a number |
| `item <number> of <list>` | the item, if any: nothing when there is no such item (a number that is not a whole number from 1 to the number of items) |
| `the first of <list>`, `the last of <list>` | an item, if any: nothing for an empty list (no stand-in needed once the list is known to have at least one item, section 18.9) |
| `the first <number> of <list>`, `the last <number> of <list>` | a list of that many items, or of all there are when there are fewer. A number below 0 or with a fraction is a problem |
| `the total of <list>` | a number, money, or a measure: the items added up, 0 or $0 for an empty list |
| `the average of <list>`, `the largest of <list>`, `the smallest of <list>` | a value, if any (no stand-in needed when the list is known to have at least one item): works on numbers, money, percentages, and measures |
| `<list> in order`, `<list> in reverse order` | a new list, smallest or alphabetically first (or reversed) |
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
| `Add each of <list> to <list>.` | Puts the items of the first at the end of the second, one at a time, in order. It is the same as `For each` over the first with `Add` inside, so the same privacy and other checks apply. |
| `Remove <value> from <list>.` | Takes out the first item equal to it. If there is none, nothing happens. |
| `Remove each of <list> from <list>.` | Takes each item of the first out of the second, one at a time. It is the same as `For each` over the first with `Remove` inside. |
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
Say the average of the scores or else 0.       #> 7.3333
Say the largest of the scores or else 0.       #> 10
Say the smallest of the scores or else 0.      #> 5
Say the scores in order joined with ", "       #> 5, 7, 10
Say the scores in reverse order joined with ", "   #> 10, 7, 5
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
2. **One meaning in view.** A name cannot be reused while an earlier meaning is still visible. This holds for every sentence that names something: `and let ... be the result`, `giving the ...`, a reply, a verdict, a loop's thing or position, and the word for each item of a list. To change a variable, use `Set`, not a second `Let`, or `and set ... to the result`. A role may share the name of a thing. Then `the speaker` is the role, `Speaker` is the thing, and `speaker` alone is refused. In a program of several files, what is "in view" is the file's own names and those shared by the chapters it uses (section 9.6).
3. **No reserved words.** None of the words below may be part of a new name.

A thing made with `There is` may have a title for its name: `There is a band called The Tin Whistles.` The capital `The` and a capital on every word after it mark it. `The Tin Whistles`, `the Tin Whistles` and `Tin Whistles` all mean that band, and it is said as `The Tin Whistles`.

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

- The type in brackets is required. It is `number`, `whole number`, `money`, `text`, `percent`, or a kind that has already been described. `(whole number)` is a number with no fraction, and `(list of whole numbers)` a list of them: storing a number with a fraction is refused, as for a value type made with `A count is a whole number.` (section 18.2). Adding `, if any` lets the property be missing (section 2). A property named after a kind or a set of choices needs no brackets: `A chore has a stall.` says `a stall (stall)`. A kind's own name still needs them.
- Properties are separated by a comma, by `and`, or by both.
- **`some` is the article of a plural property or of an amount**: `some moves (list of text)`, `some loot (number)`. It is accepted for a list, for a number, money, a percentage, a time or a measure, or for a name that looks plural (its last word ends in `s`, but not in `ss`, `us` or `is`); `some title (text)` is refused. `a` and `an` stay as they are, and the linter suggests `some` for a list (section 10). A property called `some`, or whose name starts with it, is written `a some ...`.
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
- A rule about a kind also holds when one of its things is changed through the parent kind: `Hurt a creature` can't break a rule about knights.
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
- The name must be new, and a thing's name never changes.
- An adjective written before the kind must be a stored one (section 4.3); the thing starts with it.
- This is the only way to make a thing that later sentences can mention by name. Things can also be made while the program runs (section 7.5).

```englishscript
A wizard has a hat size (number) and a motto (text).
There is a wizard called Merlin Ambrosius whose hat size is 7 and whose motto is "Never late"
Say Merlin Ambrosius's motto.         #> Never late
Say the name of merlin ambrosius.     #> Merlin Ambrosius
```

**Several at once.** A table makes one thing on each row:

```text
There are [<adjective>]... <kinds> with a | an | some <property>:
There are [<adjective>]... <kinds> with a | an | some <property> [, ...] and a <property>, in that order:
  <name> has <value> [, <value> ... and <value>].
```

A row means the `There is` sentence with those values for those properties, and `--explain` shows that sentence. The rows are made from the top down, so a row may use the names of the rows above it, and no sentence before the table may use them. A property that has no column takes its starting value. A row gives a value for every column. A table with one column has no order to say, so its heading ends after the property: `There are goblins with a loot:`. A list written out in a row goes in brackets unless it is the last value. Like `There is`, a table stands at the top level or in an `Inside` block.

```englishscript
A goblin has a loot (number), a nap duration (time) and a friend (goblin, if any).
There are goblins with a loot, a nap duration and a friend, in that order:
  Nib has 0, 3 seconds and nothing.
  Pock has 2, 5 seconds and Nib.
Say Pock's friend's nap duration.     #> 3 seconds
```

**Starting values.** A kind may give its properties values that every new thing of it starts with:

```text
A | An <kind> starts with a | an | some <property> of <value> [, a | an | some <property> of <value>]... .
```

- Each value is written out, as after `whose`: a number, money, a percentage, a length of time (`2 seconds`), a date (`the date "2026-12-09"`), a measure (`3 kilograms`), a rate (`$2 per second`), a text without fill-ins, a choice (section 4.6), or `nothing` for a property marked `if any`. It must be of the property's type. A revision's `starting as` (section 18.9) takes the same values.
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

#### Relations between things

```text
A | An <kind> (<letter>) <words> a | an <kind> (<letter>) when <condition>.
A | An <name> (<kind>) <words> a | an <name> (<type>) when:
  <condition>.
  or there is a <name> (<kind>) where <condition> and <condition>.
```

A relation says how one thing stands to another. It may use itself, so it can follow a chain of any length.

```englishscript-standalone
EnglishScript 1.36.
A clinician has a supervisor (clinician, if any).
A clinician also has some certifications (set of text).

A junior (clinician) reports to a senior (clinician) when:
  the junior's supervisor is the senior.
  or there is a manager (clinician) where the junior's supervisor is the manager and the manager reports to the senior.

A clinician (c) can cover a specialty (text) when:
  the specialty is in c's certifications.
  or there is a clinician (s) where c reports to s and the specialty is in s's certifications.

There is a clinician called Lin.
There is a clinician called Rin whose supervisor is Lin.
There is a clinician called Maya whose supervisor is Rin.
Add "ICU" to Lin's certifications.

If Maya reports to Lin:
  Say "Lin is in Maya's reporting chain."
If Lin does not report to Maya:
  Say "The chain runs one way."
Let ICU staff be all clinicians where each c can cover "ICU".
Say the number of items in ICU staff.
#> Lin is in Maya's reporting chain.
#> The chain runs one way.
#> 3
```

- The left side is a thing. The right side is a thing or a plain value. Each has a short name, such as `(c)`, or a name with its type, such as `a junior (clinician)`.
- Write every way the relation can hold in one description. Lines after the first begin with `or`.
- The opposite of `reports to` is `does not report to`. The opposite of `can cover` is `cannot cover`.
- A circle in the facts is harmless: every pair is settled once. If a relation depends on its own opposite, directly or through another relation, it is refused when the program is compiled.
- A relation reads facts and cannot depend on a judge or a model. If it reads a private property, its answer is private too.
- Answers are kept until something in the world changes. A question that needs more than 100,000 pairs stops with a problem that a `Try` can catch.
- A relation cannot be watched with `Whenever`, and the prover treats its answer as unknown.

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

A limit has one spelling in a rule: `is never less than 0` and `is never more than 9`. `always at least`, `at most`, `not less than` and `never negative` are refused with the words to write. For a lower and an upper limit, write `is always between 1 and 9` or two rules.

- **A rule holds from its sentence on**, not before. When the sentence is carried out, every thing of that kind there is already is checked; if one breaks the rule, the program stops there, after the sentences before it have been carried out.
- From then on it is checked when a thing of that kind is made, and whenever one of that thing's stored properties changes (by `Set`, `Add` and the like, by `Remove` clearing an `if any` property, or by an event from a library). A change that would break a rule is undone and the program stops, unless a `Try` catches it (section 8.5).
- **A rule may depend only on what cannot change behind its back**, because it is checked only when the thing's own stored properties change. After `never` or `always` it may use values written out (`5`, `$0`, `10%`, `"none"`, `nothing`), variables made with `always` (section 7.1), and the thing's own stored properties (`its purse`, `the knight's debt`). It may not use a variable that can change, another thing, a property of another thing, a worked-out property, an adjective, a worked-out value, a count or a total: those are refused when the rule is compiled.
- A rule that uses another of the thing's own stored properties (`A knight's debt is never more than its purse.`) is checked when either of them changes.
- A rule may be about an `if any` property. It then holds whenever the property is nothing (`A squire's wage is never more than $9.` says nothing about a squire with no wage), except a rule about being nothing itself (`A squire's mount is never nothing.`).

```englishscript
A dragon's age is never less than 0.
A treasure's worth is never more than $1,000,000.
Let the cap always be $10,000.
A knight's purse is never more than the cap.
```

```refused
A dragon's age is never less than 0.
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
A dragon's age is never less than 100.
```

#### Rules about what came before

```text
A | An <kind>'s <property> may [provably] never decrease | increase.
Once a <kind> is <adjective>, its <property> may never decrease | increase.
Once a <kind> is <adjective>, it may never become <adjective>.
A | An <kind> may never become <adjective> before it is <adjective>.
```

These rules compare a thing with its own past. The program remembers what each rule needs, starting when the thing is made or when the rule is stated, whichever is later.

```englishscript-standalone
EnglishScript 1.13.
An order has a total (money).
An order can be paid.
An order can be shipped.
An order can be cancelled.
An order's total may never increase.
An order may never become shipped before it is paid.
Once an order is shipped, it may never become cancelled.

There is an order called First whose total is $20.
Try:
  Now First is shipped.
If that fails:
  Say "First is not paid yet."
Now First is paid.
Now First is shipped.
Try:
  Now First is cancelled.
If that fails:
  Say "First has already left."
#> First is not paid yet.
#> First has already left.
```

- `Once` looks at the whole past: the rule stays in force after the adjective stops holding. `before it is paid` is satisfied by an order that was paid at any earlier time.
- The property is a stored amount that can be put in order. While an `if any` property is nothing, the last value it had still counts.
- An adjective is a stored one, or one worked out only from the thing's own properties. Any other is refused when the rule is compiled.
- Where the kind has a lifecycle, `Once a request is shipped, it may never become cancelled.` is about its states (section 18.8). A state that is also an adjective of the kind could be read two ways, so the rule is refused until one of them has another word. The same goes for two states that are both choices of another property.
- Like other rules, these are checked at every change. A broken rule undoes the change, and a `Try` can catch it. A change undone by a failed `Try` leaves no memory behind.
- `may provably never decrease` asks for a proof that no sentence in the program can break the rule, as in section 18.3. The other forms are checked only while the program runs.
- Undoing a reversible step puts earlier values back, so such a proof is refused when a step can change that property. A step that changes only other things does not affect it.
- When both words in a `Once` rule are states of a declared lifecycle, the rule is checked against the lifecycle itself, before the program runs.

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
- Lists of choices are built (section 2, "Lists"). A person still can't be asked for a choice with `Ask` (section 13.15); a model can.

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

A column may hold choices of a set (section 4.6). It names its set in brackets in the heading, as a property does: `effect (effect)`. Its rows write the choices without quotes. A column without brackets holds what it holds today, and quoted text is never taken for a choice. A column of verbs says how they are used, as in `action (verb taking (seat))`, and its rows name them: `the verb book` (section 18.5).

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

A table with one column also gives that column's value wherever a value is wanted, so the column needn't be named. It may still be, and a name given to the row with `Let` keeps the row. A missing key gives nothing, as with any row.

```englishscript
A size is one of small or large.
The prices are cost, in that order:
  "small" has $2.
  "large" has $3.
Let the total be $0.
Add the prices for "large" or else $0 to the total.
Say the total.                               #> $3
Let the row be the prices for "small".
If the row is not nothing:
  Say the row's cost.                        #> $2
  Say the row.                               #> $2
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
- When every key is a set of choices, or a type of up to 257 whole numbers such as `A turn is a whole number between 1 and 4.`, and there is a row for every combination, a lookup by values of those types always gives a row, so it needs no check. A plain number may lie outside the range, so a lookup by one still needs the check. A check written anyway is allowed. When only a few combinations have no row (no more than have one), a use that needs a check and has none is refused at the table, which is named with what is missing: this is what happens when a choice is added to a set and not to the table. A table with fewer rows than that is meant to be partial, and the use is refused where it is.
- A row of a table with several columns is said as its keys, with the heading's linking words: `"a" with 1`. With one column, it is said as that column's value.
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
| `it`, `they`, `them` | The one thing in view. Always one thing: there is no word for a group mentioned before. |
| `its ...`, `their ...` | A property of the one thing in view. |

A thing is **in view** inside a definition about it, inside a verb that has it as a role, and inside a `For each` over it. Named things and variables are not in view for this purpose.

- `the <noun>` is refused unless something of that name is in view.
- A pronoun is refused unless exactly one thing is in view.
- `it`, `they` and `them` are refused as well where a role, or the item of a loop, that is a text, a number or another plain value is in view beside the thing: say `the goblin` or `the deed`. `it is scared` is accepted, because only the thing can be scared, and `Frighten it` where `Frighten` takes a goblin. `its` always means the thing, because a plain value has no properties.
- Nothing refers back to an earlier sentence or its answer: name the value with `Let`.
- `the loot` is a variable, a role or a loop's thing called `loot`, never the loot of the goblin in view. For that, write `its loot` or `the goblin's loot`.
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

Write a property with `'s`, or with `its` or `their` for a thing already in view. They can be chained. `the <property> of <thing>` means the same as `<thing>'s <property>` and is accepted too.

```text
<thing>'s <property>
its | their <property>
```

```englishscript
Say Goblet's worth.                    #> $3,000
Say Goblet's owner's age.              #> 771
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
| `<number> rounded [up \| down] to <n> decimal places` | `(7 / 3) rounded up to 2 decimal places` | `2.34` |
| `<value> raised to the power of <value>` | `2 raised to the power of 10` | `1,024` |
| `the square root of <value>` | `the square root of 81` | `9` |
| `the larger of <value> and <value>` | `the larger of $5 and $8` | `$8` |
| `the smaller of <value> and <value>` | `the smaller of 3 and 7` | `3` |
| `the absolute value of <value>` | `the absolute value of -4` | `4` |

- Each `<value>` is a single value or a bracketed expression: `2 + 17 rounded to the nearest 5` is `2 + 15`. A leading minus works after them, as the order of working says: `-17 rounded up to the nearest 5` is `-(17 rounded up to the nearest 5)`, which is `-20`; write `(-17) rounded up to the nearest 5` for `-15`.
- Remainders, powers and square roots work on plain numbers. **The remainder has the sign of the divisor** (it is what is left after taking away the divisor a whole number of times, rounding down): the remainder of `-7` divided by `2` is `1`, and of `7` divided by `-2` is `-1`. So the remainder of a number divided by a positive number is never negative. A remainder of a division by zero is a problem.
- `to <n> decimal places` is another way to write a step for a number: `to 2 decimal places` is `to the nearest 0.01`, for an exact number and an approximate one alike, with `up` and `down` too. Money, percentages and measures say their step (`to the nearest $0.01`, `0.1%`, `0.5 metres`), and a refusal writes the step out.
- Rounding works on a number, money, a percentage or a measure, with a step of the same type that is more than nothing. Rounding "to the nearest" takes a value exactly halfway away from zero; `up` goes towards more, and `down` towards less. Without `to the nearest`, a plain number is rounded to a whole number; money and percentages always say their step, and are refused without one. The linter suggests leaving out `to the nearest 1` after a plain number.
- A power with a whole exponent is exact. Any other power, and a square root that does not come out exactly, is worked out to twelve decimal places from the exact fraction (a half away from zero), never through an approximation. A negative number has no square root, and is raised only to a whole power; zero raised to a negative power would divide by zero. Each of these is a problem a `Try` can recover from (section 8.5).
- `the larger of` and `the smaller of` take two numbers, two amounts of money or two percentages; `the absolute value of` takes one. In `the smaller of A and B + C`, C is added to whichever is smaller, and in `the square root of A + B`, B is added to the root. The linter suggests brackets for every phrase in the table that begins with `the`: `(the smaller of A and B) + C`.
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
[all] [<adjective>]... <kinds> [of <thing>] [except <thing>] [<filter>]
its | their [<adjective>]... <kinds> [except <thing>] [<filter>]
<thing>'s [<adjective>]... <kinds> [except <thing>] [<filter>]
```

- The kind is plural.
- Each adjective must be defined for that kind.
- `of <thing>`, and the two possessive forms, keep the things that belong to the owner. This works only when the kind has **exactly one** property whose type is the owner's kind. With none, or with two, the sentence is refused.
- The owner may also have a list, set or map with the plural of the kind as its name: `A dragon has some treasures (list of treasures).` When a treasure has a dragon as its owner too, `treasures of Smaug`, `the treasures of Smaug` and `the number of its treasures` could each mean the list or the things, and are refused with both sentences: `treasures whose owner is Smaug` for the things, `Smaug's treasures` for the list. A possessive as a value of its own is always the property (`Add Cup to its treasures.`).

- `except <thing>` leaves out one thing of the kind: a name (`dragons except Smaug`), or one in view, as in a loop over goblins (`goblins except the goblin`). It comes straight after the kind and before any filter. When the value may be nothing and is, nobody is left out. `where it is not Smaug` is refused with `except`. For more than one, write `where each other is not Smaug and the other is not Norbert`.
- A list or a set takes `except` in the same way, whatever it holds: `the team except Nib`, `the scores except 0`. It gives everything in it that isn't that one, in the same order, so `the scores except 0` leaves out every 0. It comes before any filter there too, and `where each score is not 0` is refused with `except`. Brackets go round what could be read two ways: `the loot of each goblin in (team except Nib)`, `the total of (scores except 3) + 1`.
- Part of a group is taken with `the first 3 of all goblins` or `the last 3 of all goblins`, which is a list. A filter goes with the group (`the first 3 of all goblins that are scared`). To put them in order, brackets say which comes first: `the first 3 of (goblins in reverse order of loot)` are the three with the most.

#### Filtering a group

A filter keeps some of the things. There are three, and they are the same wherever a group stands.

| Filter | Keeps the things | Example |
|---|---|---|
| `whose <property> <comparison>` | whose property passes the comparison | `treasures whose worth is more than $100` |
| `where <condition>` | for which the condition is so | `treasures where its worth is more than the cap` |
| `that is`, `that are`, with or without `not`, and one adjective of the kind | the adjective is, or is not, true of | `stalls that are not lit` |

- Several `whose` filters are joined with `and whose`, and a thing must pass them all (`For each cell whose row is 1 and whose column is 2:`). `and` joins filters of different sorts as well: `whose worth is more than $1 and that are lit`, `that are lit and whose worth is more than $1`. For either of two, write `where`.
- `whose` asks about a property of the thing itself. To go on from it, write `where`: `where the customer's sponsor's balance is more than $1`.
- Inside `where`, `it`, `its` and `the <kind>` mean the thing being tried. Where a loop, a verb or a definition already has a thing of that kind in view, `the <kind>` could be either, and is refused with both readings, as `it` and `its` are where anything is in view. Name the one tried (`goblins where each other's loot is more than 3`), or name the one in view first (`Let the chosen be the goblin.`). In `where each <word> <condition>` the condition begins with the word, which names the thing (`where each c's balance is more than $1`), and a loop or a `for each` that names its thing uses that name.
- Inside `whose`, `its` could be of the thing tried or of the one already in view. When both have the property, it is refused with both readings: in a loop over goblins, `goblins whose loot is more than the goblin's nap` or `goblins where each other's loot is more than the other's nap`. `whose tribe is its tribe` is accepted, because the thing's own tribe would always be the same.
- `and` and `or` after a `where` filter join another condition to the filter. `or` after `whose` or `that is` doesn't, and `there is a goblin whose loot is 9 or Nib is sleeping` is refused with both readings. So is a joined condition after `there is no ... where` that says nothing of the thing tried. Brackets say which: `(there is no goblin whose loot is 9) or Nib is sleeping`, `there is no goblin where (its loot is 9 or Nib is sleeping)`. After `where each <word>`, everything joined belongs to the filter.
- Where one thing at a time is meant (`For each`, `every`, `no`, `at least one`, `there is a`, `each` after `of`), write `that is`. Where several are meant, write `that are`. The other is refused with the right one.
- A group takes these filters in `the number of`, in the `total`, `average`, `largest`, `smallest` and `median` of a property, in `the <property> of each <kind>`, before `with the largest`, after `in order of` in either order, after `the first of` and `the last of`, where a list is wanted, in every form of `For each`, after `every`, `no`, `at least one` and `there is a`, in `Keep a ... for each`, in the cases of an `Example`, in `Pick from`, in the limits of `Find`, and after a relationship phrase such as `the number of devices Alice owns`.
- The trigger of `Whenever` takes no filter: name the kind, and test the rest underneath with `If`. One thing is picked with `of`, as in `the first of all stalls that are lit`, not `the first stall`.
- A count of one or more is written `at least one` or `there is a`, not `any`. A promise about a quantifier with a filter is checked while running; the compiler can't prove it yet.
- Inside a `whose` part of a thing being made (`There is ... whose wage is ...`), a group takes one `whose` only, because a following `and whose` could belong to the group or to the new thing: such a sentence is refused with both readings, and the correction puts the group in brackets.
- When a group is part of a value (`the number of ...`, `the total ... of ...`), the value at the end of its last filter may not be followed by `+ - * /` without brackets: `the number of knights whose courage is more than 5 + 1` is refused, with `(the number of knights whose courage is more than 5) + 1` and `the number of knights whose courage is more than (5 + 1)`.
- `or else` after a filter's last value belongs to that value. To stand in for the whole, put it in brackets: `(the average price of stalls where its price is more than $4) or else $0`.

Two expressions take a group:

```text
the number of <group>
the total <property> of <group>
```

`the total` needs a property that is a number or money.

**Finding without a search.** When the first filter of a group (with no adjective in front of the kind) is a stored property being equal to a value, `whose place is the spot`, the things are found through an index kept for that kind and property, not by looking at every thing. It is built the first time it is needed and kept up to date through every change: to the property, by making and removing things, and when a failed `Try` puts things back. Nothing about the result changes: the same things, in the order they were made. Only the time does: looking up one thing among thousands takes about as long as among ten.

```englishscript
Say the number of dragons.                                           #> 2
Say the number of dragons except Smaug.                              #> 1
Say the number of items in (the first 5 of all dragons).             #> 2
Say the number of ancient dragons.                                   #> 1
Say the number of treasures of Smaug.                                #> 2
Say the number of Smaug's treasures.                                 #> 2
Say the number of treasures whose worth is more than $1,000.         #> 1
Say the number of treasures of Smaug whose worth is at most $500.    #> 1
Say the total worth of treasures.                                    #> $3,500
Say the total age of dragons.                                        #> 772
Say the number of dragons that are ancient.                          #> 1
Say the number of dragons that are not ancient.                      #> 1
Say the number of treasures where its worth is more than $1,000.     #> 1
Say the total of (the worth of each treasure).                       #> $3,500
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
| `the number of words in <text>`, and the same for `letters` and `lines` | how many there are |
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
Say the first of the lines of the instructions.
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

This finds the thing of that kind with that name, ignoring capitals. It is `if any`, because there may be none. Removed things are not found. When two have the name, the sentence stops with a problem that `Try` can catch: `More than one dragon is called "Smaug".` Find one of them by a property instead, as in `the first of all dragons whose age is 771`.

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
- `the words of`, `the lines of`, `the letters of` and `the length of` keep their meaning (section 5.6) beside a pattern called `word` or `line`, whose matches are `the words in <text>`. `the number of words in <text>` then counts the matches.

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
| `is more than <expression>` | not `is greater than`, which is refused with these words |
| `is at least <expression>` | |
| `is at most <expression>` | |
| `is divisible by <expression>` | Dividing leaves no remainder. Plain numbers only. |
| `is between <expression> and <expression>` | The value is at least the first and at most the second: both ends count. |
| `is <adjective>` | The adjective's definition holds. The left side must be a thing. An adjective that takes roles is followed by them (section 4.3). |
| `is nothing` | The value is missing (section 2). |
| `is empty` | A list, set, map or queue holds nothing, or a text is `""`. Where something is named `empty`, the word means that. |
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
- `is one of` lists values of the same type as the value being tested: texts (compared exactly, capitals included), choices of one set, numbers, money, percentages, dates or `yes` and `no`. `If n is one of 1, 2 or 3:`. `or` before a whole comparison ends the values and starts another condition: `If n is one of 1, 2 or the limit is 7:` holds when n is 1 or 2, and also when the limit is 7.
- After a comparison, `and` or `or` can go straight on to another comparison of the same value: `is at least 2 and at most 4`, `is less than 2 or more than 9`, `is more than 2 and less than 9`. It means what the sentence with the value said twice means. It is refused where that could be two things: after `not` or `never` (`is not at least 2 or more than 9`, unless each part says `not`), and where `and` and `or` would mix. A second value is not a comparison: write `the mood is "red" or the mood is "blue"`.
- Write a range with `between`. `is 26 to 29` is accepted too and means `is between 26 and 29`; it is read where `to` cannot belong to the rest of the sentence: in `If`, `While`, `Otherwise if`, `Let`, `Say`, `Expect` and `Require`, with both ends written out.
- `is` between two lists of the same type is true when they hold equal items in the same order: `If the errands is (a list of "post" and "shop"):`. Lists cannot be put in order.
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
Say Norbert's hoard.              #> $3,000
```

```refused
Set Smaug's hoard to $5.
```

```refused
Let the total be 1.
Let the total be 2.
```

**Moving an amount.** `Transfer` moves a number, money, a time, a percentage or a measure from one stored property to another:

```text
Transfer <expression> from <thing>'s <property> to <thing>'s <property>.
```

```englishscript-standalone
A dragon has a hoard (number).
A dragon's hoard is never less than 0.
A goblin has a loot (number).
A goblin's loot is never more than 10.
There is a dragon called Smaug whose hoard is 20.
There is a goblin called Nib whose loot is 0.
Whenever Smaug's hoard changes:
  Say "Smaug has {Smaug's hoard} and Nib has {Nib's loot}".
Transfer 5 from Smaug's hoard to Nib's loot.   #> Smaug has 15 and Nib has 5
Try:
  Transfer 8 from Smaug's hoard to Nib's loot.
If that fails:
  Say the problem.               #> That would break a rule: "A goblin's loot is never more than 10."
Say Smaug's hoard.               #> 15
```

- It is one change. Both properties change or neither does, the rules are looked at once, after both changes, and a reaction sees the two together. The two things and the amount are worked out before anything changes, so `Transfer Smaug's hoard from Smaug's hoard to Nib's loot.` moves all of it.
- Too little on one side is a problem only if a rule says so.
- An amount below 0 is refused where it is written out, and a problem (`a failure`) while running. An amount of 0 changes nothing. The same property of the same thing on both sides is refused; where two roles turn out to be the same thing, nothing changes.
- The two properties and the amount have to go together, as for `Add` and `Subtract`: not two currencies, nor a length and a number.
- Everything that holds for a change to one property holds for each side: who may change it, private data, and what `This verb changes only` lists. A value that is kept in both directions can't be transferred.
- The two things can't live in different places ([below](#run-one-program-in-several-places)), because one of the places could be out of reach. Take it out at one place and add it at the other, and say what happens in `a network outage`.
- The proof system knows that the sum of the two properties stays the same.
- A variable, a list or an entry is changed with `Subtract` and `Add`. `--build-web` builds a transfer; a native build refuses it.

`transfer` is not reserved. A program's own verb `transfer` is used wherever only the verb fits, such as `Transfer $50 from Gawain to Robin.`; a sentence that fits both is refused with both readings.

### 7.3 Saying

```text
Say <expression>.
Say a blank line.
```

Says one line. A thing is said as its name. A value inside a record, a choice that carries values, a set, a map or a list is said as it is said on its own: money in a record keeps its sign. A record is said as `coin (value is $3, share is 5%)`, a list it holds as `(1, 2)`, a set as `1, 2` and a map as `{a: 1}`. `Say a blank line.` says an empty line, as `Say ""` does. It is read this way only as the whole sentence; where a name `blank line` is in view, it is refused with both readings.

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

#### Named examples, and one example over many cases

```text
Example "<title>":
Example "<title>" for each <name> in <list> [and each <set of choices>]...:
Example "<title>" for each <kind> [and each ...]...:
Example "<title>" for each <kind of record> in the file "<path>" [and each ...]...:
  Report <number or amount>.
  Report whether <condition>.
  The model replies:
  The judge replies:
  The person replies:
  Expect what is said to be <text>.
  Expect what is said to contain <text>.
  <sentence> Expect that to fail [because <text> | because of <kind of problem> [or ...]].
```

- An `Example` runs only with `--test`. Each one starts the program again in a fresh world, and so does each of its cases. `Expect` and `For example` inside it are checked as they are elsewhere.
- An example of the program begins after the program's own sentences, `When the program starts:` included. If that block asks a person something, the example begins before the block. A question among the other sentences keeps every example of the program from beginning, and each is reported as not held.
- An example in a chapter begins after that chapter's sentences and those of the chapters it uses. What the program or another chapter does later, and the rules and reactions they add, play no part in it. So it finds the same world in every program that uses the chapter.
- An example meets the same checks as the program, when the program is compiled: `works only when`, single-use values, private data, who may, promises and allowances. It is checked as if its sentences came after the ones it begins after. A value the heading gives a case is not known until it runs, so a call that needs a condition on it goes under an `If`. The same holds for a value made by `For N generated cases`, in an example or outside one. An open question asked in an example runs its `Until decided` steps.
- `for each` in the heading makes one case of every item, and `and each` pairs it with every item of another list or every choice of a set. `for each dragon` and `for each sleepy dragon` take the things of that kind there are once the program has started, as `For each dragon:` does. A `For each` inside the block is an ordinary loop: its rounds share one world.
- A file of cases is a JSON list of objects, one for each record. It is read only by `--test`, from the chapter's own folder. Every row is read and checked first. A missing, unknown or wrongly typed field, or a wrong currency, is refused with its file, row and line, and no case is run.
- A case is called by its `id` if it has one. Otherwise a thing is called by its name, and a record by its place in the list. Two cases may not be called the same. An example may have at most 10,000 cases.
- `Report` puts a figure in the test report. Numbers and amounts are added up exactly, and `Report whether` counts how often the condition is so. A case that never comes to the sentence is not applicable and is left out of the rate; with no applicable case there is no rate. A value of nothing is counted as missing, and a case that stopped first as not reached.
- The report gives each case, then a summary for each choice and for all cases. `--json` gives the same results as data. A case that stops doesn't stop the others.
- `--test --case A-2 --case strict` runs only the cases called by all of those names. The report says how many were left out.
- `Report` and the replies below are refused outside an `Example`, unless the program has a verb of its own called `report`, and a case may not be called by private information.

```englishscript
A policy is one of strict or generous.
A claim is a record with an id (text), an amount (USD), a day (number) and a deadline (number, if any).
Let the samples be a list of a claim whose id is "early" and whose amount is $10 and whose day is 3 and whose deadline is 5, a claim whose id is "late" and whose amount is $7 and whose day is 40.
To work out the refund (USD) of a claim (claim) under a policy (policy):
  If the policy is strict and the claim's day is more than 30:
    The answer is $0.
  The answer is the claim's amount.

Example "Refunds" for each request in the samples and each policy:
  Expect the refund of the request under the policy to be at most the request's amount.
  Report the refund of the request under the policy.
  If the request's deadline is not nothing:
    Report whether the request's day is at most the request's deadline.
```

`python -m englishscript claims.english --test` ends with:

```text
Summary: Refunds — policy strict: 2 cases, 2 passed; 0 of 2 expectations failed
  the refund of the request under the policy: $10
  the request's day is at most the request's deadline: 1/1 (1 not applicable)
Summary: Refunds — policy generous: 2 cases, 2 passed; 0 of 2 expectations failed
  the refund of the request under the policy: $17
  the request's day is at most the request's deadline: 1/1 (1 not applicable)
Summary: Refunds — all cases: 4 cases, 4 passed; 0 of 4 expectations failed
  the refund of the request under the policy: $27
  the request's day is at most the request's deadline: 2/2 (2 not applicable)
```

**Replies for the model, the judge and a person.** An `Example` can list what the model or the judge (section 7.8) replies, and what a person types when the program asks with `Ask` (section 7.6), one line for each call or question, in order. No real model is ever asked, and nobody is asked.

| Line | What the call gets |
|---|---|
| a text | that reply, read and checked as a model's is; for a person, as what was typed is |
| `Nothing.` | no reply; for a person, there is nothing more to read, so the program ends |
| `A timeout.` | the listener took too long to answer |
| `No model.` | nothing is listening |
| `40%.` (judge) | that chance; `140%.` or a text is a malformed one |
| `80% calm and 20% angry.` (judge) | a chance for each choice |

```englishscript
To count the days late, giving (text):
  Try:
    Ask the model "How many days late is it?" and let the days (number) be the reply.
    The answer is "{the days} days".
  If that fails:
    The answer is "Someone will write to you.".

Example "The second reply can be read":
  The model replies:
    "quite a few".
    "3".
  Count the days late and let notice be the result.
  Expect notice to be "3 days".

Example "The model does not answer":
  The model replies:
    A timeout.
  Count the days late and let notice be the result.
  Expect notice to be "Someone will write to you.".
```

The list says how many calls there are. One call more fails the example, even if the program recovers from the problem, and so does a reply that was never used. A question answered from the same run's earlier answer is not a call; a new attempt of `Try up to <n> times` asks again, so it takes the next reply. If an example lists replies for one of the three, a call to another fails it unless that one's replies are listed too. Two things done at once may not both use the list, because the order of their calls isn't settled. A call after `At the same time:` or `Whichever succeeds first:` has ended comes after the calls made inside it, so it may use the list too.

A person's line is a text or `Nothing.`; the other lines of the table are for a model or a judge. A text that is not what the question needs, such as `"many"` where a number is asked for, is turned down as it would be at the keyboard, and the question is asked again, which takes the next line.

```englishscript
To count loaves, giving (text):
  Ask "How many loaves?" and let the loaves (number) be the reply.
  The answer is "{the loaves} loaves".

Example "A word is turned down and the question asked again":
  The person replies:
    "a couple".
    "2".
  Count loaves and let slip be the result.
  Expect slip to be "2 loaves".
```

An example that the program ends before it is finished, with `End the program.` or with nothing more to read, has not checked what was left. Each `Expect` or `For example` it did not come to does not hold.

A reply may come from the case, as in `The request's reply.`

```refused
Record 5.
```

#### What is said, and a sentence that should fail

`Expect what is said to be ...`, `to contain` and `not to` check the words an example says. What is said is every line said since the example's first sentence, in the order it was said, joined by line breaks: by the example's own sentences, by verbs of this file and of its chapters, by reactions and by strands. What the program said before the example began doesn't count, and each case starts with nothing said. A line said before a failure stays said.

`Expect that to fail.` checks that the one sentence just above it fails. That sentence is carried out as in a `Try`, so whatever it changed is put back. If it doesn't fail, the example doesn't hold. `because "<text>"` also checks the problem's words, and `because of a missing file` its kind (section 8.5).

```englishscript
Let the balance be 100.

To withdraw an amount (number):
  If the amount is more than the balance, fail because "too much".
  Subtract the amount from the balance.
  Say "Took {the amount}.".

To pay an amount (number):
  This verb works only when the amount is at most the balance.
  Subtract the amount from the balance.

Example "One more than there is":
  Withdraw 101.
  Expect that to fail because "too much".
  Expect the balance to be 100.
  Withdraw 100.
  Expect what is said to be "Took 100.".

Example "A call that its condition refuses":
  Pay 101.
  Expect that to fail.
```

- A call whose `works only when` condition is plainly false counts as the expected failure. Everywhere else such a call is refused before the program runs. If the compiler can't settle the condition, the call is refused here too. Such a refusal has no words of its own, so it doesn't go with `because`.
- Only a failure can be expected, not a sentence that breaks a rule of the language, such as one that shows private data or uses an imagined value. That is still refused before anything runs.
- `that` is one sentence that is carried out. After a `Let`, a block or another check there is nothing it could mean, so it is refused.
- An open question is not a failure unless it is named: `Expect that to fail because of an open question.`

Both are only for an `Example`:

```refused
Withdraw 101.
Expect that to fail.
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

A sentence that names what it gets back with `be the reply`, `be the decision` or `be the consensus` also reads `be the result`, the words a verb's result uses. The verdict, grade, chance and likelihood of a judgement keep their own names, which say which of them is meant.

A short question names the expected answer directly. `Ask "Width?" for width (number).` and
`Ask "Width?" and let width (number) be the reply.` perform the same checks. Add `as JSON`
to the short form for structured input, as in `Ask "Readings?" for samples (list of numbers) as JSON.`
An invalid reply prompts again. An empty list is valid.

#### Receiving a request without asking questions

The service library binds a group of variables from one named source supplied by the host.
Use it for a request, session or stored records that already exist when a program runs.

```englishscript-dev
EnglishScript 1.41.
Use the service library.
A shipment is a record with a label (text), a price (money) and a quantity (number).

From the request:
  Name as label (text).
  Price (money).
  Quantity (number) or 1.

Let parcel be a shipment whose label is label, price is price, and quantity is quantity.
Save parcel in shipments.
Reply with parcel.
```

The host supplies `request` as a mapping. Field names use lower case with spaces replaced by
underscores. `Name as label` reads the field `name` and gives it the local name `label`.
A default applies only when a field is absent. Missing required fields and invalid values
stop the run. Inputs retain unverified provenance. A type check cannot authenticate a caller.

In a record constructor or copy, the first field uses `whose`. After a comma later fields can
omit it. The usual duplicate, type and completeness checks apply. Explicit updates to a
lifecycle field in a record copy must follow a declared transition. Copying an unrelated
field leaves the lifecycle untouched.

In Python, run the program inside `with service.exchange(request=fields) as outputs:`,
where `service` comes from `englishscript.libraries`. A service program can also read
`From the context:` or any other named mapping passed to the exchange. The host controls
which sources exist and which outputs it accepts.

Each output is a tuple of operation, destination, action and JSON-compatible value.
`Save parcel in shipments.` emits a record for storage. `Submit parcel to dispatch for collection.`
requests a named operation with a record. `Reply with parcel.` emits a response value.
Unused tuple positions contain Python's `None`. A failure escaping the exchange clears its
outputs. The host must validate destinations, enforce permissions and commit accepted changes
together. The library itself opens no sockets and persists nothing.

```text
Ask <text> and let [the] <name> (<type>) be the reply.
```

- The type may be `text`, `number`, `money`, `percent`, `yes or no`, `date` or a set of choices (section 4.6) whose choices carry no values. It is required.
- This makes a variable, as `Let` does, so the name must be new.
- If the reply cannot be read as that type, a short message says what is wanted and the question is asked again. Numbers are read as they are written in a program (`1,000`, `2.5`); money with or without `$`; a percentage with `%`; `yes`, `no`, `y` or `n` in any capitals; a date as `YYYY-MM-DD` (such as `2026-11-19`); a choice by its words, in any capitals, and any other reply is told the choices and asked again. Text is kept exactly as typed.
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
- A private name may be used to read a file or to ask whether it exists. What the file holds and whether it was there are then as private as the name, and the problem says `I couldn't read the file (private).`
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
- The type may be `text`, `number`, `money`, `percent`, `yes or no`, a set of choices (section 4.6), a pattern (section 5.8), a range such as `interval of money` (section 18.9), or a list of text, numbers, money or percentages. It may not be a kind: ask for a name as text, and find the thing with `the <kind> called` (section 5.7). With `, if any`, the model may answer `nothing`, and the variable is then nothing.
- **A reply typed by a pattern** must match the whole pattern, once spaces and line breaks at either end are taken away; the value is a match, whose parts are reached with `'s`. A reply that doesn't match is asked for again, and the model is told, in the pattern's own words: `It should look like "#" and 6 digits.` After the third try it is `a bad reply`. With `, if any`, a reply of `nothing` gives nothing, even where the pattern could match it. Whoever listens is told what the reply should look like: the question's shape still says `text`, with one more entry, `pattern`, holding the pattern's pieces as the program writes them. Every other question is sent and recorded as before, so recorded transcripts still replay.
- A long question is written with `these lines:` (section 5.6) in a `Let`, and asked by its name.
- The reply is read as a person's reply is (section 7.6): a number as section 2 writes them, money with or without `$`, a percentage with `%`, `yes`, `no`, `y` or `n`. A choice is one of the choices as they were written, whatever its capitals. A list is one item to a line; blank lines are passed over. Text is kept as it came.
- If the reply cannot be read as the type, the model is asked again, and told what was wrong, up to two more times. After that it is the problem `a bad reply`, whose text says what was wanted and quotes the reply: `The model's reply could not be read as a number, such as 7 or 2.5: "about seven"`.
- A model that refuses to answer, or whose answer is cut short, gives no reply. That is `a bad reply` too: `The model gave no reply: it refused to answer, or its answer was cut short.`
- Like `Ask`, it makes a variable, so the name must be new, and it is refused inside `To work out`: asking is not working out.

**Judging**

- `about` is required: a judgement takes text, a thing, or an image from a file as described above.
- With `the chance`, the question is a statement or a yes-or-no question, and the value is how likely it is to be so, from 0% to 100%.
- **Bands on a chance.** A chance or a likelihood straight from a `Judge`, and not changed since, is known to lie from 0% to 100%, as a value is known to be there after a check for nothing (section 2). So cases on it in a `Depending on` (section 8.1) that cover 0% to 100% need no `Otherwise`: `For less than 30%`, `For 30% to 70%` and `For more than 70%` cover every chance, since cases are compared on exact values and 70.5% is `more than 70%`. Bands that leave a gap, such as `30% to 70%` then `at least 71%`, are allowed, and the linter names the gap: `No case takes a chance of more than 70% and less than 71%.` Any other percentage has no bounds, so, as with any number, its cases need `Otherwise` unless they cover every value from the lowest to the highest there could be, such as `For less than 30%` with `For at least 30%`.
- With `the verdict`, the question is one whose answer is one of the choices of the set in brackets, and the value is the likeliest choice. If two are equally likely, the one written first in the set wins. `the likelihood`, if it is asked for, is how likely that choice is: the judge's own figure for it, not a second opinion.
- With `the grade`, the set of choices is a scale, in the order it was written (section 4.6), and the value is worked out from the chances, not picked: the choices are numbered 0, 1, 2 ... in the order written, the mean of those numbers is taken, each weighted by its choice's chance, and the grade is the choice whose number is nearest that mean. A mean exactly halfway between two choices goes to the higher one. `the likelihood`, if asked for, is the chance of the choice given as the grade. Whoever judges is told that the set is a scale.
- A verdict and a grade differ on a split answer. With `A level is one of low, middle or high.` and the chances `low` 0.45, `middle` 0.10, `high` 0.45, the verdict is `low` (a tie goes to the choice written first), and the grade is `middle` (the mean is 1), with a likelihood of 10%.
- What comes back is checked. A chance must be a number from 0 to 1. A verdict or a grade must give a chance from 0 to 1 to every choice of the set and to nothing else; the chances need not add up to exactly 1, but for a grade they may not all be 0. Anything else is `a bad reply`. A judgement is not asked for again.
- `Judge`, `the chance`, `the verdict`, `the grade` and `the likelihood` are recognised by their places; none of them is reserved. If the program has taught a verb `judge`, a sentence that starts with `Judge` and ends with `be the chance`, `be the verdict`, `be the grade` or `be the likelihood` could be either, and is refused. Rename the verb.
- **Judgements put together.** Consecutive `Judge` sentences in the same block, about the same value, however it is written (`the letter` or `letter`), may be put to the judge together, in one request, when whoever runs the program has connected a judge that takes several at once (`judges`, section 10). A sentence that reads a name set by an earlier one of them (in its question or what it is about) starts a new group. This never changes the result: the questions are independent, and each gets the answer it would have got alone. The answers are checked in the order of the sentences, and the first that can't be used is the problem, at its own sentence, after the sentences before it have kept their answers; `no model` arises at the first sentence. With no such judge connected, each sentence is put to the judge by itself, in order.

**One answer per question**

The meanings attached to the choices are part of a judgment's identity. Two chapters may have private choices with identical names and different meanings. Each gets its own judgment. A choice word shared by two sets keeps the meaning given for each set. In the same way, a reply typed by a pattern is told apart by which pattern it is, its file and name, not by its words: two patterns written alike are two questions. Recorded questions also distinguish reply types, verdicts and ordered grades. A recording preserves recoverable provider errors and their order, so repeating a failed question inside a fallback replays the same branch. Transcripts written before typed request metadata was introduced can still be replayed in their original order.

Within one run, the same question to a model about the same state, wanting the same type of reply, is asked once: a later asking gets the earlier answer, and the model is not asked again. The same holds for a judgement: the same question, about the same state, with the same choices and of the same sort (chance, verdict or grade). The question and the state are compared as they were worked out, after the fill-ins. A reply that could not be read and was asked for again is not kept; only the answer that was finally read. A failed `Try` does not forget an answer: like a file written, an answer is outside the world. One sentence means one thing, and a question asked twice about the same thing should not get two answers in one run. A program that wants a fresh answer asks a different question, or about a different state. When two things done at once ask the same question before either has an answer, both calls are made, and the answer that is kept first is the one that every later asking gets.

The exception is `Try up to <n> times`. A new attempt is made because the last one didn't do, so a question that an earlier attempt used is asked again and gets a new answer. That call counts towards allowances and limits as any other does, and a recording keeps each answer in order. Within one attempt a question is still asked once, and `If that fails:` and the sentences after the block use the newest answer. A recording made before attempts asked again has only one answer for such a question, and a replay uses it for each attempt, as the recorded run did.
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

**One sentence after a comma.** Where a block's sentences are carried out one after another, a single sentence may follow the opening words after a comma, and means what the block means; a block that defines something, names a place or lists things side by side is written with a colon and its lines. So `If the score is 1, say "low".`, `Otherwise, say "high".`, `For each dragon, say the dragon.` and `Try, pay the bill.` with `If that fails, say "no".` under it are accepted, as are `Otherwise if`, `Repeat`, `While`, `Whenever`, `Every`, `Meanwhile`, `Either way`, `Suppose`, `Inside`, `Within an allowance`, `When the program starts` and the rows of `Depending on`. `To`, `At the same time`, `Together`, `Whichever succeeds first` and `On the server` take a block. The sentence after the comma is any ordinary sentence that doesn't open a block, so not another `If`, `For each` or `Try`. Programs in Spanish always write the block. `answer 5` there is short for `the answer is 5`. Where the comma could also belong to the condition or to a list of cases, and both readings make sense, the line is refused and both are named.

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
- **One-line rows.** A case with one thing to do may keep it on its own line, after a comma (section 8.1): `For 2, 3 or 4, say "few".` and `Otherwise, stop.`
- **`anything`** stands for any value of its subject. It is read this way only as a case's value; where `anything` is one of the subject's choices, it is that choice.
- **Numbers.** A subject may be a number, money or a percentage. A case is one written out, `<number> to <number>` or `between <number> and <number>` (both ends counted), or `more than`, `less than`, `at least` or `at most` and a number written out.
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

This is a group (section 5.5) written in the singular, with any of its filters. Inside the block the current thing is `the <kind>`, and it is in view for pronouns. Things are visited in the order they were created, and the group is settled when the loop starts. A thing removed (section 7.5) before its turn comes is not visited.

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

Either heading over a group can end with an order, `in [reverse] order of <property>`. Several properties are written as in section 18.8:

```text
For each [<adjective>]... <kind> [whose ...] in [reverse] order of <property>:
For each <name> in <group, in the plural> in [reverse] order of <property>:
```

- The group is written as in section 5.5, in the plural. Inside the block the current thing is `the <name>`, and it is in view for pronouns. This lets a loop run over a kind that is already in view. As above, a thing removed before its turn comes is not visited.
- Over a list (section 2), the items are visited in order, each one as `the <name>`. An item that is a thing is in view for pronouns. The loop goes through the items the list had when it started: one added meanwhile is not visited, and one taken out still is.
- Values written out in the heading come after `among`: `For each size among 3, 5 and 8:`. `in` goes through a list that is held somewhere, as in `For each size in sizes:`, and `For each size in a list of ...` is refused with the `among` sentence to write. After the values may come `in order` or `in reverse order`, of a property when they are things. A set is still written `in a set of ...`, and goes in brackets when more follows it.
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

`Repeat` needs a whole number that is not negative. `Repeat 1 time:` can be written too, as can `Try up to 1 time:`. `While` is stopped after 1,000,000 rounds.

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
Try up to <n> times[, waiting <time> between attempts]:
If that fails because of a | an <kind of problem> [or a | an <kind of problem>]...[, without trying again]:
If that fails[, without trying again]:
Either way:
A | An <name> is a kind of problem.
Fail because <text>.
Fail because of a | an <kind of problem>[, saying <text>].
Fail again.
the problem
the problem is [not] a | an <kind of problem>
the attempt
```

- `Try:` carries out its block. If a problem arises, the rest of the block is abandoned and the clause that catches it is carried out. At least one `If that fails` clause follows the `Try` directly: any number of `If that fails because of ...:`, then perhaps one plain `If that fails:`, which comes last.
- **Catching one kind of problem.** `If that fails because of <kind>:` catches only problems of that kind, and `or` joins more kinds: `If that fails because of a missing file or a bad reply:`. As many of these clauses as needed follow the `Try`, one after another, and at most one plain `If that fails:` comes last, for every other kind. The first clause whose kind fits is carried out, and only that one. A problem that no clause catches goes on out of the `Try` unchanged, as `Fail again.` would pass it on, after the world is put back. A kind named twice is refused, and so is a kind of the program's own named after `a failure`, which already catches it: the later clause could never be carried out.
- **A program's own kinds.** `A missing move is a kind of problem.`, at the top level of a file, names a kind of problem of the program's own. Its name is words, with `a` or `an` before it, and it is used with the same article. A kind of thing can't have the same name. `Fail because of a missing move, saying "..."` raises one, with that text as `the problem` (without `saying`, the text is the kind's name: `A missing move.`). Each such kind is a kind of `a failure`: `the problem is a failure` holds for it, and a clause for `a failure` catches it. Only a program's own kinds can be raised: the language's own kinds in the table below are raised only by the language. A kind of problem is shared between chapters like any other name (section 9.6).
- These names are set aside for kinds of problem the language raises (section 9.4), so no program can name a kind of problem so: `no web`, `a missing page`, `a refused request` and `a failed request`. Nor can a program's own kind start with `no`, or take a name of the table below.
- **A time limit.** `Try within 20 seconds:` is a `Try` whose block is abandoned, at the wait it has reached, once the time is up; the problem is `a timeout`. `Try while <condition>:` tests the condition when the block starts and each time its work comes back from a wait (section 12.2), and abandons the block there once the condition no longer holds; the problem is `an interruption`. The condition is not watched in between: a long `Wait`, or a person slow to answer, is not cut short. It reads the world as other strands see it. The two go together: `Try within 20 seconds while Talk's phase is waiting:`. If the time is up at the same wait at which the condition fails, the problem is `an interruption`. These two problems belong to the `Try` that raised them: a `Try` inside its block does not catch them, though its `Either way:` still runs. If that `Try` doesn't handle them itself, they are ordinary problems for a `Try` around it. `within` is not reserved: it is read so only straight after `Try`.
- **Trying again.** `Try up to 3 times:` starts its block again when it fails, after the world is put back, and gives up after the third attempt; section 18.6 says when. `, waiting 1 second between attempts` puts a wait between them. A clause that ends in `, without trying again` is for problems that another attempt can't mend: it is carried out at once, and no attempt follows. Every other clause is carried out only after the last attempt.
- **Which attempt it is.** Inside the block of `Try up to`, and in its delay, `the attempt` is the number of the attempt, from 1. It is a number that can't be changed. It means nothing in an `If that fails`, in a verb the block uses or outside, so give it to a verb as a value. In a `Try up to` inside another one, it is the inner one's; keep the outer one's with `Let the round be the attempt.` A program may still have an `attempt` of its own, but `the attempt` inside `Try up to` is then refused, because it could mean either.
- **Held changes.** In a program that starts strands (section 12: `Meanwhile`, `At the same time`, `Whichever` or `Every`, or a library that keeps the program going, as a page does), a `Try` whose block may wait holds its changes: its own sentences see them, and no other strand does until the block ends well. A reaction set off inside the block behaves as if its sentences were written there: it runs at once, what it changes is held with the rest, what it reads is read by the `Try`, and what it says or does outside stays. A reaction that asks, waits or needs stillness is the exception: it starts only after the changes of the outermost held block are applied, sees them as applied, and never starts if a block on the way fails. A kept value is worked out again each time the block goes on after a wait, so the block sees what its own changes make of it. A `Whenever everything has settled:` block does not run for what is only held: it runs once the changes are applied, and never for changes that are dropped. Held changes are applied at once, as one step, and the rules are checked. No reaction that has already run for a thing runs for it again then; one that only the block's changes and another strand's together set off runs at that point. What sets a reaction off counts as read: if another strand made the same change meanwhile, so that applying the block alters nothing the reaction watches, that strand has run it already, and the numbers the reaction added inside the block are left out (what it said stays said, and what it only `Set` is written); where it did anything else that can't be taken out again, the `Try` fails, saying it could clash over that thing. A value that really changes again when the block is applied keeps what the reaction did. If a rule would be broken, nothing is applied, and the `Try` has failed with `a broken rule`. If the block fails, or is abandoned, its held changes are dropped. A held change to part of a value is kept as what it did, so it joins what other strands did in between: an `Add` or `Subtract` of a number as the amount; an `Add` or `Remove` on a list, set or queue, `Set item`, `Set the entry`, `Add ... to the entry` and `Remove the entry` as that item or entry. This holds for properties and for top-level variables. A held `Set` of a whole value writes its value, and of two `Set`s of the same item or entry the later wins. Where the two changes can't both be kept, the `Try` fails, saying it could clash over that property or variable, and nothing of it is applied: an entry one changed and the other removed; an item taken by position (`Remove the first item`, `Take the first of`, `Remove item 2`) or a record that is no longer there; a `Set item` whose item has been removed or moved; a property that a `Simulate` in the block worked out and another strand has changed since, as it was worked out from what was there; a change to a thing another strand removed, or putting such a thing in a list. `Remove "a" from` a list or set that another strand has already removed it from does nothing, as it would without the wait. Obligations and histories join entry by entry: the obligations of both strands stand, and an event or historical entry that both recorded alike is kept once; a reused event identity, two events at the same time and sequence, or another new historical entry for the same thing is a clash. A `Try` inside a held block keeps its changes in the outer block's held set, and so do the strands that block starts: they see what it has changed, a race's winner adds its changes to the block's, and all of them are applied or dropped with it. Anything said or done outside stays, and so does the charge of a verb that said or did it. A `Try` whose block can't wait, or in a program with no other strands, works as described above; there too, a reaction that goes on by itself never does if the block fails. A deadline that passes while a `Try` waits is not part of the block: the obligation made before the `Try` stays overdue, and what `Whenever an obligation becomes overdue:` changed stays, when the block fails too, so the reaction runs once. A program that records obligations holds a waiting `Try`'s changes even if it starts no strands, so the clock and its reactions don't see what may be dropped. An obligation the block itself makes is dropped with it.
- `Either way:` may follow the `If that fails:` block, at the same indent. Its block is carried out after the `Try` and its `If that fails:`, whether the `Try` failed or not, and however they end: normally, by a problem that goes on out of `If that fails:`, or by `Stop.`, `Skip`, `Stop repeating.` or `The answer is` leaving them. It is also carried out when the work it belongs to is given up at a wait, as a strand that loses a race is, but then only up to its own first wait; a problem in it is reported, and the program goes on. It is not carried out when the program is ending (`End the program.`, or a problem that always ends the program). A problem inside `Either way:` is an ordinary problem at that point. `either` is not reserved: it is read this way only at the start of a sentence followed by `way`.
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
| `an open question` | a sentence needs the answer to a question that is still undecided (section 8.7) | `It is undecided whether ....` |
| `a failure` | `Fail because <text>.`, `or else fail because <text>`, and every kind the program names | the text |
| a kind the program names, such as `a missing move` | `Fail because of a missing move, saying <text>.` | the text, or the kind's name |

These always end the program, because they are faults in the program rather than events in the world: a `For example` that does not hold, a `While` passing 1,000,000 rounds, a verb or worked-out value using itself more than 2,000 levels deep, and reactions setting off reactions more than 200 levels deep.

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

### 8.6 Undoing a named step

`Do as a step called "...":` carries out its block and remembers exactly what it changed. `Undo "...".` puts those things back, also when other things have changed in between. A step's name can't hold private data, since whether there is a step by a name can be seen.

```englishscript-standalone
A seat can be taken.
A seat has a holder (text, if any).
There is a seat called FrontRow.
There is a seat called BackRow.
Let bookings be 0.

Whenever a seat becomes taken:
  Add 1 to bookings.

To book a seat for a guest (text):
  Now the seat is taken.
  Set the seat's holder to the guest.

To compensate for booking a seat for a guest (text):
  Say "Told {the guest} that the booking is cancelled.".

Do as a step called "first booking":
  Book FrontRow for "Ada".
Set BackRow's holder to "Grace".
Undo "first booking".     #> Told Ada that the booking is cancelled.
Say "{bookings}".                         #> 0
Say FrontRow's holder.                    #> nothing
Say BackRow's holder.                     #> Grace
```

- **What a reaction changed belongs to the step.** A `Whenever` that the step sets off is undone with it. Putting things back doesn't set reactions off again. `Keep` sentences are worked out again afterwards.
- **What can't be taken back needs a compensation.** `To compensate for <verb>ing ...:` says what to do for one use of the verb. Its roles are those of the verb, with the values they had. Compensations run after the changes are put back, the last use first. A step that says, asks, waits or writes something without a compensation is refused before the program runs, also when a reaction does it. A reaction may use a verb that has a compensation, which then runs for that use too, also when the reaction was set off inside another compensated verb.
- **A trial runs no compensation that reaches outside.** Inside `Suppose:`, `Imagine` or `Look ahead`, an `Undo` whose step has a compensation that asks, writes or sends is refused before the program runs.
- **Nothing newer is overwritten.** If something the step changed has changed again since, or a thing the step made has, `Undo` is a problem and changes nothing. The problem names what changed, both values and the line of the later change, as in `I can't undo the step called "the theft", because Nib's loot was 10 when the step ended and is 5 now (line 14).` A private value is not shown. A `Try` can recover from it. The same goes for undoing a step twice.
- `Undo` can't be used inside a step. A `Whenever` can use it when it answers something a person does, such as `Whenever Take Back is pressed:`, so a page can have an undo button. Other reactions can't.
- **Who may undo.** Inside `Acting as ...:`, someone may undo a step only if they are allowed every call in it that an `Only ... may ...` or similar rule governs, including the verb the step is written in. A rule's condition is asked of the world as the undo leaves it, no delegated limit is spent, and a rule that depends on private information counts as not allowing it. A model can't undo a step. To let only some people undo, put `Undo` in a verb and write a rule for that verb.
- **A step can be done again** once it has been undone, for example when a person presses the same button twice. The name still belongs to one sentence of the program.
- **Forgotten data stays forgotten.** After `Forget`, the steps done before it can no longer be undone, because their records would hold what was forgotten.
- A step that makes an obligation, records an event or an assessment, or changes a historical value is refused before the program runs, also when a verb or a reaction does it, because none of these can be taken back. Discharging, waiving or escalating an obligation can be undone.
- What a `Whenever everything has settled:` block does comes after the step, so it stays. It is refused when the block changes something that the step changes too.

To see what an undo would change without doing it, undo inside `Suppose:` and say what you want to see. Nothing is kept:

```englishscript-standalone
A goblin has a loot (number).
There is a goblin called Nib whose loot is 0.

Do as a step called "theft":
  Add 10 to Nib's loot.
Suppose:
  Undo "theft".
  Say Nib's loot.     #> 0
Say Nib's loot.       #> 10
```

There is no sentence for doing an undo again: run the `Do as a step` sentence once more, from a verb if two places need it. An `Undo` takes back its own step and no other, so steps done later stay as they are, and it is refused if they changed the same things. It puts values back and never works out an amount to take off. To go back to how everything was, rather than take back one step, save a snapshot first and restore it.

`causes FILE --event N --propose-repair` shows, without running anything again, which changes an undo would have to put back.

### 8.7 Undecided questions

A program can be written before every choice has been made. An **undecided question** is a yes-or-no with a name, which the program asks with an `If`, or a choice between named [ways of working something out](#two-or-more-ways-of-working-something-out). Only what needs the answer waits for it.

```englishscript-standalone
A request has an age (number).
A request can be approved.
A request can be refused.
A request can be referred.

It is undecided whether:
  Weekends count toward the deadline.
Until decided:
  Now the request is referred.
  Say "A person must decide.".

To judge a request:
  If the request's age is at most 30:
    Now the request is approved.
  Otherwise:
    If weekends count toward the deadline:
      Now the request is refused.
    Otherwise:
      Now the request is approved.

Let early be a new request whose age is 10.
Let late be a new request whose age is 31.
Judge early.
Judge late.                                 #> A person must decide.
If late is referred and early is approved:
  Say "Only the late one waits.".           #> Only the late one waits.
```

- **Declaring.** `It is undecided whether:` lists the questions, one sentence each, and `Until decided:` follows it straight away with what to do meanwhile.
- **Asking.** `If <question>:` or `Otherwise if <question>:`. The question's own words are the whole condition: nothing is joined to it with `and`, `or` or `not`. Put one `If` inside another, and use `Otherwise:` for the answer no.
- **Deciding.** Replace the question's line with `It is decided that weekends count toward the deadline.` or `It is decided that weekends do not count toward the deadline.` The `If` sentences stay as they are. A question can't be both undecided and decided, or decided twice.
- **While it is open**, asking is a problem of the kind `an open question`. Everything the action changed is put back, and the problem goes up through verbs and worked-out values. A `Try:` can handle it. Otherwise it reaches the outermost sentence, one round of an outermost `For each`, or the outside event that began the work. That much is put back, the steps under `Until decided` are carried out, and the program goes on. Undecided is not a failure: a plain `If that fails:` lets it pass, and only `If that fails because of an open question:` catches it.
- **Hypotheticals.** A question can't be asked inside `Suppose:`, `Imagine` or `Consider these possibilities:`, directly or through a verb. Nothing there is real, but the `Until decided` steps would be. Inside `Look ahead`, an option that needs the answer is not taken.
- **The thing in view.** In `Until decided`, `the request` is the request in view where the question was asked. A sentence that asks with no such thing in view is refused.
- **What can't be put back** comes after the question. A sentence that writes a file or contacts the web before it asks is refused, and so is a reaction that does either while a question is open. What `Say` has already printed stays printed.
- **Names.** A sentence that may be put back can't be the one that makes a name with `Let`.
- **Reactions.** A reaction may ask. The sentence or event that set it off is then put back with it, so proofs allow for that sentence's changes being undone. While some reaction asks, a `Let` that calls a verb or works something out may count as one that could set a reaction off. A reaction that waits, or that calls a verb that waits, can't ask.
- **Privacy.** A question asked only when something private holds would reveal it through `Until decided`, so it is refused.
- **What the steps depend on.** What decides that a question is asked, or that ways disagree, also decides what `Until decided` changes and what is put back. So `may never depend on`, `Changing only`, `No model's opinion alone may establish` and the rules for imagined values see it. Where the age decides whether a request waits, `Whether a request is referred may never depend on the request's age.` is refused. A question that a `Try` handles carries out no such steps.
- **Other work.** Put a wait after the question, not before it, when a `Meanwhile` or a `Whenever` that waits is part of the program: what it did during the wait would be put back too. The question can't be asked inside `Meanwhile` either, unless a `Try` there handles it.
- **Proofs.** A promise is proved only if it holds whichever way each question is answered, and while it is open. A failure says which answer breaks it. `This verb never fails.` can't be proved of a verb that asks an open question.
- **`--questions`** shows, for each open question, a case on which the two answers lead to different results, or says that none was found and how far it looked. A case it does not find may still exist.

#### Two or more ways of working something out

Sometimes the open point is how to work a value out. Write every way you are considering. The program tries them all, and waits only when they would lead it to do different things.

```englishscript-standalone
A return has a calendar count (number) and a working count (number).
A return can be timely.
A return can be late.
A return can be referred.

It is undecided how to work out the age (number) of a return:
  By calendar days, use the return's calendar count.
  By working days, use the return's working count.
Until decided, if they disagree:
  Now the return is referred.
  Say "A reviewer must look at this one.".

To judge a return:
  If the age of the return is at most 30:
    Now the return is timely.
  Otherwise:
    Now the return is late.

Let near be a new return whose calendar count is 25 and whose working count is 19.
Let close be a new return whose calendar count is 31 and whose working count is 23.
Judge near.
Judge close.                                #> A reviewer must look at this one.
If near is timely and close is referred:
  Say "Only the close one waits.".          #> Only the close one waits.
```

- **Declaring.** `It is undecided how to work out ...:` takes the head of a `To work out` (section 9.3), followed by two or more ways. Write each as `By <name>, use <value>.`, or as `By <name>:` with steps that end in `The answer is ...`. `Until decided, if they disagree:` follows straight away.
- **Using it.** It is used like any worked-out value, as in `the age of the return`.
- **Agreeing.** A condition is tried once for each way. If it holds under all of them, or under none, the program carries on: 25 and 19 are both at most 30. A value used anywhere else, such as in `Say` or `Let`, has to be the same under every way. A way that fails where another does not is a disagreement.
- **Disagreeing** is an open question, treated as above. In `Until decided`, `the return` is the return the ways were working on. The steps may speak only of the roles in the heading.
- **Deciding.** Add `It is decided that the age of a return is worked out by working days.` at the top level of the same file. The program then uses that way everywhere, and the `Until decided` steps may stay or go.
- **No outside effects.** A way may not use a file, the web, a model or chance, and nor may a condition that uses one. Ways may not read private information, since whether they disagree would reveal it.
- **Watching.** `Whenever` can't watch something that depends on an undecided way, because it could not tell when to react. Ask with an `If` inside an action.
- **Promises.** `This value works only when ...` and `By the end, ...` may be written above the ways, as in any `To work out`. While the question is open, every way is proved to keep them, and a message about one that doesn't begins by naming it: `If the fee is worked out by flat: ...`. Once it is decided, only the chosen way has to keep them. Such a promise may not read private information, and the other promises of section 9.3 wait for a single way.
- **Proofs** of what uses the value know only what `By the end` promises, so none rests on which way ran. Every open way is also proved to meet the conditions of whatever it uses.
- **Bound.** At most 64 combinations of open ways are compared for one condition. Past that, the case waits.

#### Finding the ways from examples

A few examples can be met by several calculations that disagree elsewhere. `python -m englishscript discover tariff.english` looks for them and asks about one amount they differ on. It uses no model and writes no file.

```text
To work out the fee (money) for an order (money):
  By the end, the answer is at least $0 and the answer is at most $5.
  The answer is $0.

For example, the fee for $20 is $5.
For example, the fee for $50 is $3.
For example, the fee for $100 is $0.
For example, the fee for $75 is not $4.
For example, for every n from 0 to 99, the fee for (n * $1 + $1) is at most the fee for (n * $1).
```

```text
  Calculations that fit disagree. For $75, should the fee be $3 (lower steps, nearest steps), $0 (upper steps) or $1.50 (straight lines)?
```

- **What it reads.** One worked-out value that takes one number or one amount of money and gives a number or money. Its promises and every example in the file are what a calculation has to meet. A sentence about many inputs, such as the last one above, is how to say what holds everywhere. The steps written under `To work out` are not used.
- **What it tries.** Four calculations through the examples that say what the answer is: `lower steps` (the answer of the nearest example below, changing at the next one), `upper steps` (of the nearest one above), `nearest steps` (changing halfway between) and `straight lines` between neighbouring examples. All are level beyond the first and last. To try calculations of your own instead, declare the value with `It is undecided how to work out ...:` and write each as a way.
- **What it checks.** Every whole amount from 0 to 100, or up to the largest example, or the range given by `This value works only when the order is at least $20 and the order is at most $100.` `--up-to 500` moves the top. A calculation is refused if a promise can't be proved of it, or if an example doesn't hold. Calculations with the same answer at every amount checked count as one. Answers are compared as they are said, money to the cent.
- **Answering.** Put the sentence for the answer you want under `Example "reviewed answers":` at the end of the file, and run it again. A `For example` outside an `Example` is a case the calculations are built from; one inside only rules calculations out.
- **Leaving it open.** The report ends with a draft. While calculations disagree, the draft declares them with `It is undecided how to work out`, so `--questions` shows what hangs on the choice once something uses the value, and `It is decided that the fee for an order (money) is worked out by straight lines.` settles it. The draft keeps `This value works only when` and `By the end` above the ways, and the report names any other promise it has to leave out until there is a single way.
- **What it never says.** That there is no other calculation. It says which of those it tried fit. `--limit N` tries fewer, and then it does not say there is only one answer.

It exits with 0 when one answer is left, 4 when a person has to choose, 3 when the limit cut the search short, and 1 when nothing fits or two examples contradict each other. `--json` gives the report as data.

#### Why a case waited

`python -m englishscript returns.english --write-referrals referrals.json` runs the program and writes each case that went to `Until decided`: the question, the line, what it was about, the reason, and for ways, what each one gave. From Python, the same list is `world.referrals`.

**Deliberate answers.** `--missing-guarantees` and `--unprotected-state` ask about things a program has not said. An author who means to leave one open can say so. These sentences change nothing when the program runs. `--certificate` lists them as choices, never as guarantees, and each is refused where it contradicts a rule.

| Sentence | Where | Refused when |
|---|---|---|
| `Anyone may withdraw.` | top level | `Only ... may withdraw` or `Nobody may withdraw` is written |
| `Anyone who reaches the front desk may act there.` ([places](#run-one-program-in-several-places)) | top level | nothing is at a place of that name |
| `An account's balance may be less than $0.` | top level | a rule or a constrained type keeps the balance from going that low |
| `An account's balance may be more than $100.` | top level | a rule or a constrained type keeps the balance from going that high |
| `This verb works even when the account is frozen.`, or `This value works even when ...` | head of a verb, or of a `To work out` block | its `works only when` leaves no such case |

### 8.8 What is put back, and what stays

Several sentences undo or drop what a block did. They agree on what is in the program and differ only on what has left it.

| What puts it back | Things, their properties and adjectives, new and removed things, variables | Charges against an allowance | Obligations, events and recorded histories | What was said or asked | Files, the web and other places |
|---|---|---|---|---|---|
| A `Try` that fails, and each failed attempt of `Try up to <n> times` | put back | given back; kept if the verb also did something outside | dropped | stays | stays |
| `Together as one change:` when something in it fails | put back | given back | dropped | refused inside the block | refused inside the block |
| `Suppose:`, `Imagine`, `Consider these possibilities:` | put back | never charged | dropped | stays | refused, unless a mock stands in |
| `Undo "...".` | put back | given back; kept if the verb did something outside, until its compensation has run | a step that would make one is refused | refused in a step unless the verb has a compensation | refused in a step unless the verb has a compensation |
| `Restore the world to <snapshot>.` | put back | given back; kept if the verb also did something outside | refused: the snapshot or the restore fails | stays | stays |
| A strand that loses a race (`Whichever succeeds first:`) | never applied | given back; kept if the verb also did something outside | dropped | stays | stays |

`Look ahead` only recommends and carries nothing out. A step (`Do as a step called "...":`) keeps what it did until it is undone.

The table holds at every depth. An inner block puts back or drops only what it did, and the one around it everything it did, the inner block included. A problem no inner `Try` catches goes outward, and so what it leaves behind is decided by the first block around it that catches it. A step can't be done or undone inside another step.

`Restore` writes only what a sentence written there could: it is refused in a program with `Whenever` or `Keep`, and when something changed that may not be written there, such as a private property or one only certain verbs may change.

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

As with a property, a role whose name looks plural takes `some`: `To wait some days (number):`.

- The first role, if it has no preposition, is the verb's object.
- After a typed role, `within` can introduce another role, as in `To review a quote (number) within a period (time):`. It stays available in names such as `the cost within budget`.
- Each further role is introduced by a preposition from the list in section 3, and each preposition may be used once.
- Two roles cannot share a name. Two knights must be told apart as, say, `a giver (knight)` and `a taker (knight)`.
- Inside the block, a role is referred to as `the <role>`. Roles that are things are in view for pronouns.
- The block can also use named things and top-level variables defined before the verb. It cannot see the variables of whoever uses the verb.
- A verb does not produce a value. It may use itself, to a depth of 200.
- **A verb may be several words**: every word after `To` up to the first `a`, `an`, linking word or colon (`To pick up a treasure for a knight:`). It may go on with `the` and plain words that name what it does (`To draw the battle screen:`); those words are part of the verb, not a role, and the sentence that uses it writes them the same way. They have no `'s` and no `of`, because `the rival's name` and `the moves of Gawain` are values, and, like every name, no reserved word: `To name the rival` and `To list the moves` are refused. Where two verbs would both fit a sentence, such as `To draw the battle screen:` and `To draw a screen:` with a variable `the battle screen`, the sentence is refused with both readings.
- **A verb may have several shapes.** The same verb may be taught again with other linking words: `To send a knight against a dragon:` and `To send a treasure to a knight:` are two shapes of `send`. Having a direct object or not counts as a difference, so `To send:` is a third. Two shapes with the same linking words are refused, whatever their kinds (`To greet a knight:` and `To greet a dragon:`): which verb a sentence uses must never depend on looking at its values. All the shapes of a verb are taught in one file.
- Two verbs may call each other inside their bodies regardless of which is defined first (section 17.3). Calling a verb at the top level before its definition is still refused.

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
- Two worked-out values may call each other inside their bodies regardless of which is defined first (section 17.3). Using one at the top level before its definition is still refused.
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

A row that needs more than one sentence takes a block, `For <case>:`, and every row then ends by giving its answer, with `The answer is <expression>.`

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
- These libraries come with EnglishScript: `vulkan`, which draws shaded triangles on the graphics card (its words are described in [VULKAN.md](VULKAN.md), and `examples/gpu_triangle.english` uses it), `page`, which shows a program as a web page of panels, fields and buttons that the person can click (its words are described in [PAGE.md](PAGE.md)), `web`, which reads from and sends to web addresses (below), `service`, which answers requests from a host program (section 7.6), `system`, for files, folders and the command line (section 17.6), `random`, for repeatable randomness (section 18.6), `calculus`, `dynamics` and `tensors`, for slopes, simulations and neural networks (sections 18.12 and 18.13), `decisions`, for waiting for a person's decision (section 18.8), and `sandbox`, which runs the compiler inside a page.

**What the sandbox library isolates.** A program it runs is given its own text, and nothing else. It cannot read or write a file, make a folder, read an environment value or the command line, reach the web or another program, ask a model, a judge or a person, use a chapter, or see what the program around it remembers; each is refused with a problem. Only the library operations named in `englishscript/_sandbox.py` work inside it, so a new one is refused until it is added there. It is stopped after 1,000,000 steps, 200,000 characters of output, 20 seconds of work (or 60 seconds in all), a number, text or list that grows too large, or programs run more than 3 deep. It runs on a clock of its own, so `Wait` takes no real time.

The program around it may lend it a folder of chapters with `Lend the shelf "examples".`. It can then use the chapters in that folder, and still reads nothing else there or elsewhere.

`Mount <source> into <panel>.` runs a program on the page under the same refusals, the same lent shelf and the same limits. The limits apply afresh to its start and to each thing that then happens: a press, a key, a timer. It stays inside the panel it is mounted in. It has a memory and a route of its own, and hears keys only while the reader is in the panel. It cannot set the title, description, theme or styles of the page around it, copy to the clipboard or download a file, and it can focus or scroll only within the panel. A dialog opens in place without blocking the page, a link to another address opens in a new tab, a picture must be written into the program as `data:image/...`, and a style cannot name an address to fetch. What it remembers lasts while the page around it is open, and not after a reload.

Memory is not limited in full: one step can ask for more than the machine has. The sandbox runs inside the same process as its host, so for text from strangers on a shared machine, run the host under the operating system's own limits too.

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
Whenever a | an <kind>'s <property> changes:
Whenever <thing>'s <property> changes:
Whenever a | an <kind>'s <property> becomes more than | less than | at least | at most <expression>:
Whenever <thing>'s <property> becomes more than | less than | at least | at most <expression>:
Whenever a | an <kind> is <adjective>:
Whenever <thing> is <adjective>:
Whenever <trigger> or <trigger>:
Whenever a | an <kind> has been <adjective> for <time>:
Whenever <thing> has been <adjective> for <time>:
Whenever <thing> ..., only the first time:
Whenever a | an <kind> ..., only the first time for each <kind>:
Whenever ..., after <time> of stillness[, stopping any earlier run]:
Whenever ..., stopping any earlier run:
```

A reaction is a block that is carried out when a thing comes to fit an adjective, or, with `not`, stops fitting it. For momentary library adjectives (such as `pressed`, `entered` or `released` in the page library), `is` may be written in place of `becomes`. Several triggers may share one block with `or`; `the <kind>` and pronouns are in view when every trigger names the same kind.

- This is a definition, allowed only at the top level. It applies from that sentence on: changes made before it is reached set nothing off.
- The adjective may be stored (`A knight can be sworn.`) or defined (`A knight is broke when ...`), and must belong to the kind.
- The second form watches one thing, named when the reaction is written. It must have been made, with `There is ... called`, by an earlier sentence.
- Inside the block, the thing is `the <kind>`, and it is in view for pronouns, as in a verb. A thing watched by name may also be called by its name.
- A thing **becomes** an adjective when a sentence leaves it fitting the adjective and it did not fit before that sentence. It **becomes not** the adjective when the sentence leaves it no longer fitting. The block is carried out at once, after that sentence and before the next one, wherever the sentence is: at the top level, in a verb, in a loop, in a `Try`, or in another reaction.
- With `changes`, the block is carried out when a sentence leaves the stored property with a different value than before. Setting a property to the value it already has sets nothing off. A property that is worked out can't be watched this way: define an adjective from it instead.
- With a limit, the block is carried out when a sentence takes the property across it. After `Whenever Gawain's purse becomes less than $4:`, a purse that goes from $9 to $3 sets it off, and from $3 to $2 doesn't.
- A thing made by the sentence does not "become" anything, even if it fits when it is made. A thing removed by the sentence becomes nothing, and nor does a thing removed by an earlier reaction before its turn comes.
- **The order is fixed.** When one sentence makes several things become, they are taken in the order they were made. For each one, the reactions that match are carried out in the order they were written. All of them are carried out, even if an earlier reaction has changed the thing back.
- A reaction may set off further reactions, to a depth of 200. Beyond that the program stops (section 8.5).
- The block is like a verb's, without roles: `Stop.` leaves it; `Stop repeating.` and `Skip` are refused unless a loop inside the block is around them, because a loop outside a reaction is not around its sentences. It may use top-level variables and named things defined before it, and verbs.
- Nothing changes inside `To work out`, so nothing is set off there. Putting things back after a failed `Try` sets nothing off either.
- **A problem in a reaction is a problem in the sentence that set it off.** A `Try` around that sentence recovers from it, and undoes everything the sentence and its reactions changed. `never` and `always` rules hold inside reactions as everywhere.
- A reaction that asks, or has `, after <time> of stillness`, `, stopping any earlier run` (section 16.4) or `has been ... for ...`, runs on its own, after that sentence. The last three may also `Wait`. If such a reaction fails, the program says `That could not be done:` with the problem and goes on. What the reaction changed since its last wait is put back; what it changed before that wait stays, because others may have seen it, and so does what it said. To put back all of it, write its sentences in a `Try`. Where private data can decide whether it fails, it may not make a public change that would show it.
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

**Every sentence counts**, also inside `Try:` and `Together as one change:`. A thing that comes to fit and stops fitting within one block has become the adjective, and the reaction has run. If the block then fails, what the reaction changed is put back with the rest; what it said stays said:

```englishscript-standalone
A door is a kind of thing.
A door can be locked.
There is a door called Den.
Let the clicks be 0.

Whenever Den becomes locked:
  Add 1 to the clicks.

Together as one change:
  Now Den is locked.
  Now Den is not locked.
Say the clicks.
Try:
  Now Den is locked.
  Say the clicks.
  Fail because "the key is lost".
If that fails:
  Say the clicks.
#> 1
#> 2
#> 1
```

To react only to where things end up, look at them in `Whenever everything has settled:` (below).

**How long it has lasted.** `has been <adjective> for <time>` carries the block out once a thing has fitted the adjective for the whole of that time:

```englishscript-standalone
A dragon has a hoard (number).
A dragon can be asleep.
There is a dragon called Smaug whose hoard is 20.

Whenever Smaug becomes asleep, only the first time:
  Say "Smaug yawns.".
Whenever Smaug has been asleep for 5 seconds:
  Say "Smaug snores.".

Now Smaug is asleep.
Wait for 3 seconds.
Now Smaug is not asleep.
Now Smaug is asleep.
Wait for 3 seconds.
Say "Six seconds have passed.".
#> Smaug yawns.
#> Six seconds have passed.
#> Smaug snores.
```

- The time begins when the thing comes to fit. If it stops fitting, even for one sentence, the time begins again the next time it fits. The block is carried out once for each time it comes to fit.
- For a thing that fits already, the time begins at the `Whenever` sentence, or, if it is made later, when it is made. This is unlike `becomes`, which would say nothing about it.
- The block runs on its own, like that of a reaction with `, after <time> of stillness`, and what is said above about failing holds for it. Once it has begun, it goes on when the thing stops fitting. The program doesn't end while a time is still running.
- If a `Try` fails, a time that began in it is dropped, and a time that ended in it goes on as if it had not ended.
- A state of a choice property may be watched too: `Whenever Dale's sky has been rainy for 5 seconds:`. For `has not been`, define the opposite adjective. It stands alone, without `or`, and not inside `Inside each ...:`, in a page of a route or with `called`.

**Only the first time.** With `, only the first time` the block is carried out once in the whole run. A reaction to a kind says `, only the first time for each <kind>`, because without that it could mean once for each or once in all. A time that was put back, by a failed `Try` or by `Suppose:`, doesn't count. If a `Try` that waits and other work both bring the first time, the `Try` fails.

`, only the first time` works in a native build and in a page built with `--build-web` too. `has been ... for ...`, `, after <time> of stillness` and `, stopping any earlier run` don't: both refuse them.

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
Keep <thing> <stored adjective> when <condition>.
```

A stored property or a stored adjective that is kept in step with something else, rather than changed by hand.

- This is a definition, allowed only at the top level, and it applies from its sentence on. In the `each` forms the thing is in view as `the <kind>` and `its`. In the form with a named thing, nothing is in view.
- **At the end of every turn in which something changed**, before the settled blocks and again after them if they changed something, each kept property is worked out and set if it differs, and each kept adjective is stored or cleared to match its condition. If that changed anything, they are all worked out again, up to ten rounds; if they are still changing after that, the program stops with a problem that names the ones that would not settle. The sentence that says `Keep` is a turn of its own, so the value is kept from then.
- The compiler also refuses certain cycles before the program runs. It recognizes a chain of kept numeric properties where each is another property's value plus or minus exact constants, and the constants around the cycle add up to a nonzero amount. It names the cycle. This check applies to files without a version header and to `EnglishScript 1.14.` or later; files with an earlier version retain the runtime check. It does not analyze every expression or every kind of dependency. A cycle it cannot decide still uses the ten-round runtime limit. A cycle that can settle is allowed, as are two-way keeps.
- A change made this way sets off reactions as any change does, and the kind's rules still hold for it.
- A kept property or adjective can't be changed any other way unless it is a two-way `Keep` (`flowing in both directions` or with a `When ... is changed: Adjust ...` clause, section 18.9): otherwise `Set`, `Add` and the rest, and `Now`, are refused when the program is compiled, with the `Keep` sentence named. For the form with a named thing, that is a change written with the thing's name; a change made through a variable that holds the thing is put right at the end of the turn.
- A kept property may still be given when a thing is made, which it must be if it is not `if any`; it is put right at the end of the turn.
- **A kept value that is out of date can't be read.** After something a `Keep` reads has changed, a sentence of the same turn that reads the kept property or adjective is refused, naming the sentence that made the change. That holds for the next sentence, a verb used afterwards, a reaction, the next round of a loop, and another `Keep` that reads the first. Read it in a later turn, work it out again where you are, or, if the old value is the one you want, save it in a `Let` before the change. A wait works kept values out again, so a read after one is allowed, as is a read in or after `At the same time`, `Whichever succeeds first` or `Every`. A read of another thing, and a change that is only supposed or imagined, are not refused. The kept property of a thing made in this turn may be read, and holds what the thing was made with until the turn ends. A kept variable, a two-way `Keep` and every kept value linked with it (section 18.9) are worked out at once, and may be read. A reaction to a kept value's own change, such as `Whenever a lamp's tint changes:`, runs once that value is worked out, so it may read it. It may also read a `Keep each` value written above that one, if nothing that value is worked out from comes below it and no other reaction changes what is read while kept values are being worked out. A value written below has not been worked out yet, and is refused.
- `keep` is not reserved: a sentence is read as a kept value only when it is `Keep each ...`, `Keep <thing>'s ... as ...` or `Keep <thing> ... when ...`. If the program has a verb `keep` and the sentence could be either, it is refused.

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

```refused
A card has a wording (text) and a line (text).
There is a card called Milk whose wording is "milk" and whose line is ""
Keep each card's line as "- {its wording}"
To reword:
  Set Milk's wording to "eggs"
  Say Milk's line.
Reword.
```

### 9.6 Chapters and books

#### What belongs to the project?

An optional `project.english` beside the entry file describes the whole project. Each line declares a fact. A section groups related facts for readers. The manifest cannot call actions or shell commands.

```english
Project Reports.
Version 1.0.0.
Requires EnglishScript 1.13.0 or later.

The main program is Main.
Use the glossary.
The author is text, initially "Ada".
The maximum is 5.
The rates come from "data/rates.json".
Allow reading the data folder.
Deny network access.
```

Put shared vocabulary in `glossary.english`. Begin with `Use structured English.` and `Glossary.` on separate lines, followed by definitions such as `A rating is one of low or high.` Each structured chapter in the program receives the same definitions. Keep actions and mutable objects in chapters.

For a file containing `{"standard":{"fee":3}}`, the chapter owns the types and the file supplies the values.

```english
Use structured English.
Chapter Main.

The rates give a fee (number) for a service (text):
  Read from rates.

Let the rate be the rates for "standard".
Say the author argument.
Say the maximum setting.
Say the rate's fee or else 0.
```

A single text key can index a JSON object. For composite keys use an array of objects with named key and value fields. Duplicate keys, undeclared columns and wrongly typed cells are errors. JSON text is literal. Embedded expressions and line breaks are rejected. For numeric arrays in a named resource, write `Let the points be the list of numbers at "outline" in shapes.` or assign to an existing list with `Set`. The compiler reads these inputs when compiling the chapter. Runtime file access has separate grants. Ordinary project reads and writes require their respective folder grants. Network denial covers the language's web operations. Native libraries and the host process remain trusted.

Run `python -m englishscript run . --author Sam` in the project folder. Arguments support text, bounded numbers, percentages, optional files and on/off switches. Settings are fixed. The commands `check`, `outline` and `prove` select the main program. `test` uses the test program when declared. `run . --program browser` selects a declared browser program.

Declare a bundled dependency with `Use the Random library.` or a local source dependency with `Use the Commerce library version 1.4.0 or later.` under `libraries/commerce`. The command `add random` validates and appends a declaration. Run `install` to write or verify `dependencies.lock` and `update` to accept changed sources. Resolution is offline. The `build` command compiles declared entries and writes a portable source ZIP with imported chapters, declared resources, the manifest and any lock and local sources. The destination still needs EnglishScript and the declared native libraries.

#### Reading a structured program

Files beginning with `Use structured English.` also accept a short form for imports and optional headings. These examples describe an entry file called `main.english` and a chapter called `sales/billing.english`.

```text
Use structured English.
Chapter Main.
From Sales, use Billing.

When the program starts:
  Issue the receipt.
```

```text
Use structured English.
Chapter Billing.
This chapter shares only issue the receipt.

Section Receipts.

To issue the receipt:
  Say "Receipt issued".
```

Run the entry to issue one receipt. A file may have one top-level `When the program starts` block. It runs after the entry's ordinary top-level setup, even when written near the top of the file. An imported file's startup block is checked but does not run. Its ordinary top-level sentences still run on first import. Place any work intended only for direct execution in the startup block.

| Write in structured English | Locate |
| --- | --- |
| `Use Billing.` | `billing.english` beside this file |
| `Use Billing and Taxes.` | Two sibling chapters in order |
| `From Sales, use Billing and Tax Rates.` | `sales/billing.english` and `sales/tax_rates.english` |
| `Use Billing from Sales as Bills.` | The same billing chapter, qualified as in `In Bills, issue the receipt.` |
| `From the Sales book of the Commerce library, use Billing.` | `libraries/commerce/sales/billing.english` under the entry folder |

Capitalize each chapter name in the bare `Use` form. A source library is a folder of books. Name its chapters explicitly. Native libraries such as `Use the page library.` keep their original syntax. Both spellings of a chapter import use the same visibility, cycle, duplicate and ambiguity checks.

`Chapter` names the file and must match its stem when known. It can be omitted. A `Section` is a top-level reading heading with a unique name in its file. It creates no scope. Each top-level construct and its indented body form a paragraph. Paragraphs and sentences need no extra keywords.

`python -m englishscript main.english --outline` prints JSON without running the program. The same information is available from `program.outline()`. It lists the entry, files, direct imports, aliases, sharing, original section and paragraph line spans in structured sources, and action relationships. The read and change lists summarize stored targets found by the compiler. They can include effects of calls and are not proof that a particular path executes. Use explicit permissions and proof obligations to state what must hold.

`python -m englishscript main.english --context "approve refund"` follows one declaration instead: what it changes, what those changes set off, and what can set it off, across chapters and without running anything. See [What a change reaches](EDITORS.md#what-a-change-reaches).

#### Standard chapter imports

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

**Pinning a chapter.**

- `Use the dosing chapter (pinned "sha256:...").` accepts the chapter only while its sentences are the ones that were reviewed. A pin is `sha256:` and 64 hexadecimal digits.
- `python -m englishscript dosing.english --pin` prints the pin.
- Comments, blank lines and the depth of indentation don't affect a pin. Any other change does, and so does a different version of EnglishScript.
- A chapter that no longer matches is refused where it is used. The message gives the pin for the chapter as it is now, so that it can be replaced after a review.
- A pin covers the one file. Pin the chapters that it uses in the same way, inside that chapter.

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
- a `While` passes 1,000,000 rounds, a verb or a worked-out value uses itself more than 2,000 levels deep, or reactions set off reactions more than 200 levels deep (the message then names the reactions that repeat, if they go round in a circle);
- a library reports a problem, or fails in a way it did not expect (section 9.4), or what is connected as the model fails in a way it did not expect (section 7.8).

All of these except a `For example`, the 1,000,000 rounds, the limits on levels and an unexpected failure of a library or of what is connected as the model are problems that a `Try` can recover from (section 8.5). When input runs out during `Ask`, the program ends quietly; that is not a problem.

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

### Stepping through a run

```text
python -m englishscript debug desk.english --example "Duplicate charge"

> Stop when Ada's balance changes.
> Continue.
> Step into the next reaction.
> Back one sentence.
> Continue to the next failed expectation.
```

- The program runs once from start to end, as `--test` runs it, and is recorded. Every command then looks at the recording, so stepping changes nothing, and going back undoes nothing and asks no model again. `Help.` lists the commands.
- `Stop at line 12.`, `Stop when credit is used.` and `Stop when the account's balance changes.` set stops. The last one stops after the sentence that made the change, and shows the reactions it queued. What a reaction changes is shown as the reaction's own.
- A change inside a `Try` is `tentative` until the block ends. A change that a failure takes back is shown again as `put back`, and one made in a `Suppose` or a search as `only imagined`. `Show the state.` keeps the three apart.
- `Watch Ada's balance is more than 5.` reads a stored property or a variable of the whole program, and may compare it with one value. A watch that would need to run part of the program is refused.
- `--model replay:FILE` gives the recorded answers of a model or judge. Without it, no model is listening.
- The recording ends early, and says why, at a question with no recorded answer, at an effect outside the program, or after `--limit` sentences (20,000).
- If a program holds private data, the debugger shows only what that data can't decide: a sentence of the program's own, outside any block, verb or reaction; a sentence that changes something public or asks a model; and the sentences that lead to those. Other sentences are left out, so that neither their number nor their order tells anything. Private properties, variables, output, answers and problems are shown as `(private)`. `--show-private` shows everything on this screen only: a file written by `--output` never has it.
- `record-run` keeps to the same rule. It records no place or words for a problem, and it can't be told from the record which private change was made. Whether the run finished or stopped is still shown, as running the program would show it.
- A program that waits, or does several things at once, is recorded in the order things happened, and each sentence keeps its own callers. Waits take no real time. What a waiting `Try` or one of `Whichever succeeds first` changes is `tentative` until it is kept or put back, and a branch that loses is put back.
- Programs that rewrite their own verbs, or that keep going after their last sentence, are refused for now.
- With `--json`, each command is answered by one line of JSON, for an editor.

### Ask why a value is what it is

```text
python -m englishscript examples/goblin_heist.english --ask "Why did Smaug become awake?"
python -m englishscript examples/goblin_heist.english --ask "Why is Grub's loot not 15?"
python -m englishscript examples/goblin_heist.english --ask "Why is the ruby not \"in Grub's pocket\"?"
```

- The program runs once, as `debug` runs it, and the question is answered from the recording: the program's own sentences, their line numbers and the values. No model is asked. The same question can be typed in `debug`; before the first step it is about the whole run, and after that about the run up to where you are.
- `Why did <thing> become <adjective>?` mirrors `Whenever <thing> becomes <adjective>`, and `not` goes before the adjective in both. `Why is <condition>?` takes a property of a thing or a variable of the whole program, and then a value, `more than`, `less than`, `at least` or `at most` a value, or an adjective of a thing, each with `not` before it if you like.
- A question that expects what isn't so is told that first: `Why is Grub's loot 15?` begins `Grub's loot is not 15. It is 6.` A value that was reached only in a `Suppose`, or in a block that was put back, is said to have been.
- An answer about a value shows each change that stayed, with its step and its attempt; an attempt that was put back is said with its reason. A branch that was stopped is named when it would have set the value asked about.
- An adjective is answered when working it out reads only stored values. One that needs a verb, a model or outside information is refused.
- A question worded another way (`wake up`, `doesn't`, `15 coins`) is refused with the question that works.
- With private data, a question whose answer depends on it is refused in the same words whatever happened, and `--show-private` answers it. The rest is told as `debug` tells it.
- `--ask` takes `--json`, `--seed`, `--show-private` and `--model replay:FILE`. `--why LINE` asks something else: why a line is in the source.

### Making a failing program smaller

```text
python -m englishscript reduce desk.english --output repro
python -m englishscript reduce desk.english --example "Duplicate charge" --output repro
python -m englishscript reduce desk.english --prints "Total: 0" --keep 14 --output repro
python -m englishscript reduce desk.english --crash --output repro
python -m englishscript reduce --replay-folder repro
```

- Looks for a failure as `--check` does, then as `--test` does, then in a run. `--phase` looks in one place only, `--list` shows what was found, and `--line` or `--example` chooses one. `--write-failure selected.json` writes the choice down, and `--failure selected.json` reduces it later.
- It then takes out sentences, blocks and chapters, and shortens numbers and texts. A smaller program counts only when it fails in the same phase, with the same kind of problem, at the same original sentence, for the same reason.
- A crash of the compiler itself is reduced only with `--crash`.
- A wrong result can't show which sentence matters. So with a failed example or `--prints`, every sentence that names what the result shows is kept. `--keep LINE` keeps another, and `--drop-related` tries removing those too.
- A refusal may be right about the smaller program even when it was wrong about yours. Then give `--keep LINE` for each line that makes the program right.
- Each trial runs in a temporary folder, with no network, no live model and no writes outside it. A program that asks a model needs `--model replay:FILE`, or `--reply TEXT` for one fixed answer.
- A failure that changes from run to run is refused before anything is removed. `--seed` steadies random choices.
- After `--limit` trials (150), it stops with the best program found so far, marked `incomplete`.
- The new folder holds the program, `failure.json` and `reduction.json`. The second lists the files it needs, the files it could not find, and the original line of each line. `--redact TEXT` hides a text in all of them, as is done for anything that looks like a key, and the failure is then checked again.
- For a program whose words speak of private information, it only looks at what the compiler says without running it. To reduce a failure of a run, add `--show-private`: what is shown and written may then hold private values, or what they decide.

### The linter

The compiler stops at the first sentence it can't read. The linter reads on, and reports every problem in the program at once:

```text
python -m englishscript my_program.english --check
python -m englishscript my_program.english --lint
python -m englishscript my_program.english --lint --json
python -m englishscript my_program.english --lint --style ascii-only
python -m englishscript my_program.english --strict-a11y
```

- `--check` compiles and proves the program without running it. `--lint` only compiles; it never runs the program or asks anything. `--style {mixed,english-only,ascii-only}` with `--lint` checks notation style. `--strict-a11y` turns accessibility warnings into errors without running the program.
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
- **Every refusal and every check answers in that shape with `--json`.** `--check`, `--prove` and `--lint` print `[]` when nothing is wrong, and `--prove` lists each promise that doesn't hold, with the category `"proof"`. A refusal, of a run or of any other question, is the same list. A problem that isn't at a place in a program has `null` for `line`, with the category `"usage"` for a command that wasn't understood (status 2) and `"refusal"` for anything else, such as a file that couldn't be opened. The list is printed on standard output, or on standard error when something had already been said, such as by a program that stopped while running. A report that itself says it was refused, such as that of `--check --partial` or `check-merge`, keeps its own form, with this list under `problems`.
- It ends with a tally, such as `2 things to mend: 1 of vocabulary, 1 of kinds of value. 1 suggestion.`, or `Nothing to mend: every sentence reads one way.`, and with status 1 if there is an error, and 0 otherwise, warnings included.
- **Whatever would stop the program is an error.** A promise that is broken or that the compiler can't tell about, a verb or value with no steps yet, and a broken accessibility requirement the program states are errors here as they are in `--check`. When unprovable promises are all that is wrong, the tally says so (`1 promise I can't tell about (the program won't run until it can be proved).`). A program may still be refused by one check and have other errors that only show once it is mended.

### For tools

These commands answer questions about one place in a program, or change a name in all of it. A `PLACE` is `LINE` or `LINE:COLUMN`, both counted from 1.

| Command | Does |
|---|---|
| `python -m englishscript FILE --read-at PLACE` | says how the sentence there was read, phrase by phrase, or where its reading stopped |
| `python -m englishscript FILE --scope-at PLACE` | says what may be named there, what is known there and what is refused there |
| `python -m englishscript FILE --continue-at PLACE` | says what may be written next there, each word checked by compiling, and says so when the list is incomplete |
| `python -m englishscript FILE --repair-name PLACE` | plans another name for the refused name declared there, with every use that is certainly it, and writes nothing; `--new-name NAME` says which name you want |
| `python -m englishscript FILE --apply-plan PLAN` | makes the changes of a plan saved from `--repair-name --json`, if the file is still the same |
| `python -m englishscript rename FILE OLD NEW` | prints the program with a name changed wherever it is used, or says why not; `--write` changes the file, and `--only verb` or `--only name` chooses when a word is both |
| `python -m englishscript language-server` | serves an editor: marks, hover, completion and rename ([EDITORS.md](EDITORS.md)) |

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

definition  = kind | more | starts | thing | things | adjective | stored-adj | property | rule | verb | work-out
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
            | "Keep each" KIND ADJECTIVE "when" condition "." | "Keep" THING ADJECTIVE "when" condition "."
choices     = article NAME "is one of" CHOICE { "," CHOICE } [ "," ] "or" CHOICE "."
kind        = article KIND [ "(" "plural" WORD ")" ] "has" field { sep field } "."
            | article KIND [ "(" "plural" WORD ")" ] "is a kind of" ( KIND | "thing" ) "."
more        = article KIND "also has" field { sep field } "."
field       = ( article | "some" ) NAME "(" type ")"
starts      = article KIND "starts with" start { sep start } "."
start       = ( article | "some" ) PROPERTY "of" ( [ "-" ] NUMBER | [ "-" ] MONEY | [ "-" ] PERCENT | TEXT
            | CHOICE | "nothing" )                       (TEXT: without braces)
thing       = "There is" article { ADJECTIVE } KIND "called" NAME [ whose { sep whose } ] "."
things      = "There are" { ADJECTIVE } KINDS "with" column-of { sep column-of } [ "," "in that order" ] ":"
              (indented rows: NAME "has" whole { sep whole } "."; "in that order" with two columns or more)
column-of   = ( article | "some" ) PROPERTY
whose       = "whose" PROPERTY ( "is" | "are" ) whole
adjective   = article KIND "is" ADJECTIVE { PREPOSITION role } "when" condition "."
stored-adj  = article KIND "can be" ADJECTIVE "."
property    = "The" NAME "of" article KIND "is" expression "."
rule        = article KIND "'s" PROPERTY "is" ( "never" | "always" ) tail "."
                                                          (a limit: "never less than", "never more than";
                                                          "always at least" and "always at most" are refused)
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
reaction    = "Whenever" ( trigger { "or" trigger } | ( article KIND | THING ) "has been" ADJECTIVE "for" expression )
              [ ", only the first time" [ "for each" KIND ] ] [ ", after" expression "of stillness" ]
              [ ", stopping any earlier run" ] ":"        (not all together: section 9.5)
trigger     = ( article KIND | THING ) ( "becomes" [ "not" ] ADJECTIVE | "is" ADJECTIVE )
                                                          ("is": only what is over at once, such as "pressed")
            | ( article KIND | THING ) "'s" PROPERTY ( "changes"
              | "becomes" ( "more than" | "less than" | "at least" | "at most" ) expression )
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
base-type   = "number" | "whole number" | "money" | "text" | "percent" | "time" | "yes or no" | KIND | CHOICE-SET | PATTERN
            | "list of" PLURAL-TYPE
PLURAL-TYPE = "numbers" | "whole numbers" | "percentages" | "money" | "text" | KINDS

action      = let | change | say | use | example | promise | answer | leave
            | now | create | remove | ask | ask-model | ask-web | send-web | judge | write | fail | wait
            | stop-work | undo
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
            | "Transfer" expression "from" target "to" target "."   (both targets: a property of a thing)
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
wait        = "Wait for" expression "." | "Wait until" condition "." | "Wait for" value "to finish."
stop-work   = "Stop" value "."                                         (work that goes on under that name)
undo        = "Undo" value "."                                         (a step done under that name)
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
            | "For each" NAME "among" expression { "," expression } "and" expression
              [ "in order" | "in reverse order" ] ":"                  (values written out)
            | "Do as a step called" value ":"
            | "Repeat" expression "times" ":"
            | "While" condition ":"
            | "Try" [ "within" expression ] [ "while" condition ] ":"
            | "Try up to" expression "times" [ ", waiting" expression "between attempts" ] ":"
            | "At the same time" ":" | "Meanwhile" [ ", as" value ] ":" | "Whichever succeeds first" ":"
            | "Every" expression "until" condition ":"
            | "For each" NAME "in" ( group | expression ) "at the same time" ":"
            | "For each" { ADJECTIVE } KIND [ "of" value ] [ filter ] "at the same time" ":"
            | "If that fails because of" caught { "or" caught } [ ", without trying again" ] ":"
                                                                       (any number, one after another)
            | "If that fails" [ ", without trying again" ] ":"         (at most one, after them; then perhaps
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
            | "at least" expression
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
            | "the" ( "first" | "last" ) factor [ "letters" ] "of" value     (without "letters": a list or a group)
            | ( "letters" | "items" ) value "to" value "of" value       (not from 1: that is "the first ... of")
            | value "except" value                                   (value: a list or a set)
            | "the" ( "text" | "lines" ) "of the file" value
            | "the" NAME "for" expression [ "at" expression ]          (fact-table lookup)
            | "the" NAME "for" value { PREPOSITION value }             (a table with several keys)
            | "the" KIND "called" value
            | "the" ( PATTERN | PATTERNS ) "in" value
            | "the problem"                                          (inside If that fails)
            | "the attempt"                                          (inside Try up to, and in its delay)
unit        = "millisecond" | "milliseconds" | "second" | "seconds" | "minute" | "minutes"
            | "hour" | "hours" | "day" | "days" | "week" | "weeks"
group       = [ "all" ] { ADJECTIVE } KINDS [ "of" value ] [ "except" value ] [ filter ]
            | ( "its" | "their" ) { ADJECTIVE } KINDS [ filter ]
            | value "'s" { ADJECTIVE } KINDS [ filter ]
filter      = "whose" PROPERTY comparison { "and whose" PROPERTY comparison }
            | "where" [ "each" WORD ] condition
            | "that" ( "is" | "are" ) [ "not" ] ADJECTIVE [ "and whose" PROPERTY comparison ]
```

## 12. Time, and doing things at once

> **Status: built.** Everything in sections 12.1 to 12.9 is accepted by the compiler today. Section 12.10 lists what remains unbuilt.

Other languages call these ideas "async" and "threading". EnglishScript does not use either word. It adds the two things English already says:

- **Waiting.** Something takes time, and other work can go on during it.
- **Doing things at once.** Several pieces of work proceed together.

Sentences still happen one after another unless the program says otherwise. There is no "await", and verbs are not divided into those that take time and those that don't: any verb may wait.

### 12.1 Lengths of time

```text
<number> millisecond | milliseconds | second | seconds | minute | minutes | hour | hours | day | days | week | weeks
```

This adds a type, `time`, which can be used in brackets like any other type.

A day lasts 24 hours and a week lasts seven days. These are fixed durations. Use a `date` for a calendar day.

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
Wait for <time>.
Wait until <condition>.
Wait for <text> to finish.
```

`Wait for <time>` pauses the work it is part of for that long. The time is written out or worked out: `Wait for 2 seconds.`, `Wait for the goblin's nap.`, `Wait for the attempt * 1 second.` The last form waits for work with a name; see section 12.3. `Wait until` pauses until the condition holds; if it already holds, there is no pause. Kept values (section 9.5) are worked out before the condition is first looked at, so a condition that names one is never true of an old value. Other work carries on during either. `Ask`, `Ask the model` and `Judge` also wait for their answers. A `Try within` or `Try while` can abandon work at a wait; see section 8.5.

```text
Say "The kettle is on."
Wait for 3 minutes.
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
  Wait for 2 seconds.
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

`Let` is refused directly inside `At the same time` and `Whichever succeeds first`, because the variable would belong to a strand that ends with that sentence.

`Meanwhile:` starts its block as a strand and carries on with the next sentence immediately. The program waits for remaining `Meanwhile` work before it ends; `End the program.` stops that work at its wait. A reaction or verb may start it, but it cannot appear in a `To work out`, inside a `Try` block or inside `Whichever succeeds first`: its work goes on after those have ended, when its changes can no longer be kept or put back with theirs. `At the same time` can, because its work ends with the block. A `Try` block that doesn't wait may use a verb, or set off a reaction, that starts `Meanwhile` work. If the `Try` fails, that work never starts. A `Try` block that waits, and `Whichever succeeds first`, may not. A reaction that waits for stillness is dropped in the same way when the change that set it off is put back, unless an earlier change had set it off too. Unlike `At the same time`, it makes no promise that order does not matter.

`Whichever succeeds first:` starts each sentence in its block as a strand. The first to finish without a problem wins, and the others are abandoned at their waits. Only the winner's held changes are applied; things said, asked or written by losing strands remain. If every strand fails, the problem of the one that failed last is raised. To take the first result even if it is a failure, catch the failure in each sentence: a `Try` whose `If that fails` ends well has succeeded. A strand that comes to `Stop.`, `Skip`, `Stop repeating.`, `The answer is` or `End the program.` has finished, and wins; that sentence then does what it says outside the race too. Strands may change the same things, but may not read what another strand changes. A strand that finishes without waiting wins before the next begins.

**Work with a name.** `Meanwhile, as "the lullaby":` gives the work a name, which other sentences can use:

```text
Meanwhile, as <text>:
Wait for <text> to finish.
Stop <text>.
```

- `Wait for "the lullaby" to finish.` waits until that work has ended, and goes on at once if it has ended already. If the work failed, was stopped or was never started, that is a problem that `Try` can catch. So is waiting for work that waits for this sentence in turn, because neither could go on.
- `Stop "the lullaby".` ends the work at the wait it has reached. Its `Either way:` blocks still run, up to their first wait. If it has ended already, nothing happens. `Stop.` alone still leaves the block or verb it stands in, and work ends itself that way, not by its name.
- **What stopped work did stays.** Everything it changed, said or sent before it was stopped is left as it is, except the changes of a `Try` that it is still in, which are put back. The sentences that lose a race (`Whichever succeeds first:`) are different: their changes are dropped. A race asks for one result, so nothing may show what the others tried. Named work is work of its own, and others may have seen and used what it did long before it was stopped.
- A name is a text, and may be worked out, as in `Meanwhile, as "nap of {the goblin}":`. It can't hold private data, since whether work goes by a name can be seen. It has one run at a time: starting it again while its work goes on is a problem that `Try` can catch, and the message says to stop it or wait for it first. After it has ended, the name can be used again. A name written out that no work has is refused before the program runs.
- Named work may stand where `Meanwhile:` may. `Stop "the lullaby".` is refused inside a `Try`, a race or `Suppose:`, because work that has been stopped can't be put back. Work can be waited for only in the place where it goes on (`On the server:`).
- When work ends can tell something private. So work whose length private data decides can't be waited for, or started again under its name.
- `native`, `--build-web` and proofs of what a verb leaves behind don't cover named work yet, and say so.

```englishscript-standalone
A singer has a verse (number).
There is a singer called Lark whose verse is 0.

Meanwhile, as "the lullaby":
  Repeat 5 times:
    Wait for 1 second.
    Add 1 to Lark's verse.
Meanwhile, as "the kettle":
  Wait for 2.5 seconds.
  Say "The kettle boils."

Wait for "the kettle" to finish.
Stop "the lullaby".
Say "Lark got to verse {Lark's verse}."
#> The kettle boils.
#> Lark got to verse 2.
```

A waiting `Try` in a program with strands holds its changes until it succeeds, so other strands cannot see changes that might be undone. Failed or abandoned changes are dropped. A reaction runs as the change that sets it off is made; one that asks or waits starts when successful changes are applied. See section 8.5.

### 12.4 For each, at the same time

```text
For each [<adjective>]... <kind> [of <thing>] [whose <property> <comparison>] at the same time:
```

Each thing gets a strand of its own. The next sentence waits until every strand has finished. If a list names the same thing twice, the entire loop runs in list order so one visit can see what the previous visit changed. Two different things with equal fields still get separate strands.

```text
For each knight at the same time:
  Wait for the knight's courage * 1 second.
  Say "{the knight} is ready."
```

To limit the number of unfinished iterations, put the limit beside the collection.

```text
Before running, let the window always be 2.
Let documents be a list of "A", "B", "C", and "D".
For each document in documents, at most the window at a time:
  Ask the model "Review {the document}" and let note (text) be the reply.
  Say "{the document}: {note}".
```

The first two reviews can start together. As soon as either finishes, the third can start. The program prints the replies in list order. A limit can be a positive whole literal, a known constant, or a value whose type guarantees a positive whole number. The limit controls simultaneous work. A spending allowance still applies to the calls.

### 12.5 Every

```text
Every <time> until <condition>:
```

This repeats: wait the time; finish if the condition holds; otherwise carry out the block. The `until` part is required, so a timer always has an end. The time must be longer than 0 seconds. To run a timer alongside other work, put it inside `At the same time`.

```text
Let the rounds be 0.
Every 10 seconds until the rounds is 3:
  Add 1 to the rounds.
  Say "All quiet."
```

Within an `Every` block, `the value of <value> at the start of this tick` reads a snapshot from the start of the current tick, before that tick's block runs. The first tick sees the initial value. Repeated reads during the tick see the same snapshot, even after changes or a wait; separate timers keep their own snapshots.

```englishscript
Let ticks be 0.
Every 1 second until ticks is 2:
  Add 1 to ticks.
  Say the value of ticks at the start of this tick.  #> 0
  #> 1
```

The value must be a non-optional scalar variable that existed before the `Every` block, or a stored scalar property of a thing available at the start of the tick. Supported scalar types are number, money, percent, text, time, date and yes or no. The form is allowed inside the block, not in its `until` condition or outside an `Every` block. A thing that did not yet exist at the start of the tick cannot be read from its snapshot. Privacy rules still apply; the proof system treats a value at the start of the tick as unknown.

### 12.6 Whenever

**Built.** See section 9.5. It also takes a thing by name, and `becomes not`.

With strands, a reaction is carried out at once, before another strand continues. A reaction may start waiting work with `Meanwhile`. One that asks, or that has `, after ... of stillness`, `, stopping any earlier run` or `has been ... for ...`, goes on as a strand of its own, and only the last three may `Wait`; inside a `Try` that holds its changes, it starts when they are applied (section 8.5).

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

**3. A wait that can never end is an error.** If every strand is at a `Wait until`, and no `Wait for <time>`, `Every` or unanswered question is pending, nothing can change. The program stops and lists what each strand was waiting for.

**4. Each strand has its own view.** `the <noun>` and pronouns work as they do elsewhere. A variable made inside a strand belongs to it.

**5. The order of events is fixed.** Strands begin in the order written. When several are ready to continue at the same moment, the one that has waited longest goes first, and if they have waited equally, the one written first. A program therefore says the same lines in the same order every time it runs.

### 12.8 New words and grammar

No word becomes reserved (section 3: the list is frozen). `Wait`, `Wait until`, `Every ... until`, `Meanwhile`, `Whichever succeeds first` and `At the same time` are recognised at the start of a sentence, `at the same time` at the end of a `For each` heading, `time` only in brackets as a type, and the unit words only straight after a number written out.

```text
type         = ... | "time"
value        = ... | NUMBER unit
unit         = "millisecond" | "milliseconds" | "second" | "seconds" | "minute" | "minutes"
             | "hour" | "hours" | "day" | "days" | "week" | "weeks"

action       = ... | wait | stop-work
wait         = "Wait for" expression "." | "Wait until" condition "." | "Wait for" value "to finish."
stop-work    = "Stop" value "."

block-opener = ...
             | "At the same time" ":" | "Meanwhile" [ ", as" value ] ":" | "Whichever succeeds first" ":"
             | "Try" [ "within" expression ] [ "while" condition ] ":"
             | "For each" { ADJECTIVE } KIND [ "of" value ] [ filter ] "at the same time" ":"
             | "Every" expression "until" condition ":"
```

### 12.9 How it runs

- Strands take turns: one runs at a time, until its next `Wait`.
- Tests and replays use a simulated clock, so `Wait for 2 seconds` takes no real time. Recordings number requests and keep the time of each answer or timeout, so a replay follows the same order and an abandoned answer cannot answer a later request. Older recordings without numbers or times are answered in order without time passing.
- On a Python without the global lock (3.13t, 3.14t), a `For each ... at the same time` that doesn't wait can use several of the computer's cores. The compiler has to show first that the rounds can't affect each other. The output, the problems and the random draws are the same with any number of threads. An ordinary Python runs the same rounds one after another.
- Each round of such a loop draws its own random numbers, so what one round draws doesn't depend on the others.

### 12.10 Left for later

- **Calendar time**: times of day and "every Monday". Calendar dates (`date`, `today`, `tomorrow`, `yesterday`) are built (section 16.1).
- **Reactions to an arbitrary plain condition** across things (`Whenever` already reacts to an adjective, a stored property `changes`, a threshold crossing such as `becomes more than`, expiry with `is no longer current`, and retroactive corrections with `is retroactively changed`).

## 13. Proposed: the rest of the language

> **Status: mostly built.** Most subsections below are now built or partly built; each subsection says what the compiler accepts today and what remains proposed. Examples marked `text` below include unbuilt syntax and are not run by the tests; a `#>` comment shows what a line would say. Each example assumes the world at the top of this document, changed as its own subsection describes.

This section gives a syntax to every gap that used to be listed here. Most of its subsections have since been built and moved into the sections above; their headings remain so that the numbering stays the same. Three habits run through it:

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
| Picking from a group, and ordering | Partly built: `in [reverse] order of` in 13.9 and 18.8, the largest and smallest picks in section 2, `the first of` and `the last of` in section 5.5; superlative names still in 13.9 |
| Asking about a group; averages, largest, smallest | Built: `there is`, `every` and the group summaries (13.10) |
| Creating and removing things while running | Built: sections 5.7 and 7.5 |
| Remainders and mathematical functions | Built: section 5.3 |
| Text operations, and quotes and braces inside text | Built: sections 2 and 5.6 |
| More units | Mostly built: sections 13.14, 18.6, and 18.8 |
| Input: a line, a file, the clock | Partly built: sections 7.6, 7.7, and 16.1; `moment` clock still in 13.15 |
| Recovering from a problem | Built: section 8.5 |
| Irregular plurals, multi-word verbs, kinds that extend kinds | Built: sections 4.1, 9.1, and 13.17 |
| Time and concurrency | Built: section 12, with 13.18 |
| Copying the properties of a named kind | Proposed in section 13.20 |
| Starting values for a kind's properties | Built: section 4.2 |
| Fact tables with keys of more than one part | Built: section 4.7 |

### 13.1 Nothing, and properties that may be absent

**Built.** See "Nothing" in section 2.

One thing was added while building it: a check also counts after an `If` that showed the value missing and whose block always leaves, so that a guard such as `If the knight has no mount: ... Stop.` works.

`the total` of a group skips things whose property is nothing; group averages, largest and smallest are built (section 13.10).

### 13.2 Yes-or-no facts and values

**Built.** See "Yes or no" in section 2, and stored adjectives in section 4.3.

A stored adjective works in `Whenever` (section 9.5). One part remains unbuilt: a list of yes-or-no values is still refused. `Now` is also refused for a thing that may be nothing, and inside `To work out`.

### 13.3 A fixed set of choices

**Built.** See section 4.6. Lists of choices are also built (section 2, "Lists"). Asking a person for a choice with `Ask` remains proposed (section 13.15).

### 13.4 Variables that cannot change

**Built.** See section 7.1.

### 13.5 Working out a value

**Built.** See section 9.3.

### 13.6 Stopping early

**Built.** See section 8.4. Both `Skip this round.` and `Stop repeating.` work inside `Every` (section 12.5).

### 13.7 Lists

**Partly built.** Built in section 2 ("Lists"): writing a list out, an empty list, a group given where a list is expected, lists as properties and roles, lists of things, lists of choices, lists of dates, records, and measures, `item <number> of`, `the first of`, `the last of`, `the total of`, `the average of`, `the largest of`, `the smallest of`, `<list> in order`, `<list> in reverse order`, `joined with`, `is in`, `the number of <list of things>`, and `Add`, `Remove ... from` and `Set item ... of`.

What remains proposed:

- Saying a whole list directly, and comparing two lists with `is`.
- Lists of yes-or-no values (`list of yes or no`).
- Filtering a list of things directly with `whose` on a `For each` heading (`For each knight in the company whose purse is $0:`).

### 13.8 Naming a loop's thing

**Built.** See section 8.2, which also covers `For each <name> in <list>:`.

### 13.9 Picking from a group, and ordering

**Partly built.** `<group> in order of <property>` and `<group> in reverse order of <property>` are built as list expressions (for example, `Let ordered be treasures in reverse order of worth.`), and multi-key sorting is in section 18.8. The pick `the <group, in the singular> with the largest | smallest <property>` is built too (section 2, "Lists"). The first or last of a group is taken with `of`, as in `the first of all dragons` and `the last 2 of all dragons` (section 5.5); `the first dragon` and `the last 2 dragons` are refused with that form. Still proposed: superlative definitions (`The richest dragon is the one with the largest hoard.`). A `For each` heading can end with `in order of` too (section 8.2).

```text
the <group, in the singular> with the largest | smallest <property>
the first | last of <group>
the first | last <number> of <group>
<group> in order of <property>
<group> in reverse order of <property>
```

- A pick of one thing is `if any`, because the group may be empty (section 13.1).
- `first` and `last` go by the order things were created, unless the group is put `in order of` a property.
- `first`, `last`, `largest` and `smallest` are recognised only in these phrases (after `the`, before a group or `of`), as `the first of <list>` already is (section 2), so they stay free for names.
- `in order of` puts the smallest first, or the alphabetically first for text. Things that tie stay in the order they were created.
- **When two things tie for largest or smallest, the one created first is picked.**
- `the first <number> of <group>` gives a list, which may be shorter than asked.
- An ordered group may be used in `For each`.

A superlative can be given a name of its own:

```text
The <word> <kind> is the one with the largest | smallest <property>.
```

After that, `the <word> <group, in the singular>` is a pick.

```text
The richest dragon is the one with the largest hoard.

Say the richest dragon or else Norbert.          #> Smaug
Say the first of all treasures of Smaug.         #> Goblet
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

**Partly built.** The three conditions (`there is a | an <group, in the singular>`, `there is no <group, in the singular>`, and `every <group, in the singular> is <adjective>`) are built. The group summary values `the average <property> of <group>`, `the largest <property> of <group>`, `the smallest <property> of <group>` and `the median <property> of <group>` are built too, and so are `the largest of <value> for each <name> in <list>` and its `smallest`, `average` and `median` forms. Each may be nothing.

Three conditions (built):

```text
there is a | an <group, in the singular>
there is no <group, in the singular>
every <group, in the singular> is <adjective>
```

Three more values, alongside `the total` (section 5.5):

```text
the average <property> of <group>
the largest <property> of <group>
the smallest <property> of <group>
```

- `every` holds when the group is empty. This is stated because speakers of English disagree about it.
- `every knight is not brave` could mean none or not all, and is refused with both: `no knight is brave` and `not every knight is brave`.
- A property of every thing is asked about in the same way: `every knight's courage is more than 5`, `no knight's courage is 5`, `not every knight's courage is 5`.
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

As built, using a removed thing's properties or adjectives is a problem, and so is changing it, making something point at it, or using it as the owner of a group; a variable or role may still hold it, and it may still be said and compared. A `For each` that has started skips things removed before their turn. `There is a new` and `Remove` are refused inside `To work out`. A removed thing leaves every list property of other things, while a variable holding a list keeps it (section 2, "Lists").

### 13.12 Remainders and other arithmetic

**Built.** See "More arithmetic" in section 5.3. One change from the design: a power is written `<value> raised to the power of <value>`, because `2 to the power of 10` could not be told from the `to` of `Add ... to ...`. Measures are built (section 13.14), and round to a step of the same measure.

### 13.13 Text

**Built.** See "Text" in section 2, section 5.6, and the text conditions in section 6.

Two details were settled while building it: `in upper case`, `in lower case` and `as a number` apply to the whole value before them, and a fractional number of letters is a problem, like a negative one.

### 13.14 Units

**Mostly built.** Declaring measures and units (`A metre is a unit of length.`, `A kilometre is 1,000 metres.`, `A foot (plural feet) is 0.3048 metres.`), unit arithmetic, `in <units>`, `shown in <units>`, lists and `total`/`average`/`larger of`/`smaller of`/`clamped between` on measured values, compound units (`square`, `cubic`, `per`, square roots of square units, and money rates such as `$20 per hour`), and affine units such as Celsius (section 18.8) are built. Built-in currencies (`$`, `€`, `£`, `¥`, `CAD`, `AUD`, `CHF`) and custom currencies (`<CODE> (written "<symbol>") is a currency.`) are built in section 18.6.

Three details differ from the original proposal below:

- `(written <symbol>)` is not supported on non-currency measure declarations; use `is a currency.` (section 18.6) for currency symbols.
- `Say` prints a measured value as its plain number in the base unit (`2,500`), written as any number is where four decimal places hold it, and as an exact fraction such as `25/18` where they don't; use `shown in <units>` to include the unit name (`(2 kilometres + 500 metres) shown in metres` says `2,500 metres`).

```text
A | An <unit> [(plural <word>)] is a unit of <measure>.
A | An <unit> [(plural <word>)] is <number> <units>.
<number> <unit>                a value, such as 5 metres
<value> in <units>             a plain number: how many of that unit
<value> shown in <units>       text with the unit name, such as "2.5 kilometres"
```

- The first form names a **measure**, which becomes a type, and its first unit. The second form defines a further unit of the same measure.
- A unit's plural is formed by the rule for kinds (section 3): `inch` gives `inches` and `century` gives `centuries`. State any other plural: `A foot (plural feet)`.
- Values of one measure can be added and subtracted with each other, multiplied and divided by a plain number, divided by each other to give a plain number, and combined by multiplication or division into compound units such as `square metres`, `cubic metres`, `metres per second`, or `$20 per hour`.
- **Different measures never mix** in addition or subtraction, and different currencies require explicit `converted to ... at ...` (section 18.6).
- `money`, written `$`, is built in. So is `time` (section 12.1).

```englishscript-standalone
A metre is a unit of length.
A kilometre is 1,000 metres.
A foot (plural feet) is 0.3048 metres.

A runner has a stride (length).
There is a runner called Lin whose stride is 10 feet.

Say 2 kilometres + 500 metres.                         #> 2,500
Say (2 kilometres + 500 metres) in kilometres.         #> 2.5
Say (2 kilometres + 500 metres) shown in metres.       #> 2,500 metres
Say the square root of 9 square metres.                #> 3
Say $20 per hour * 3 hours.                            #> $60
Say £5 * 3.                                            #> £15
```

Refused, because the measures differ:

```refused
A metre is a unit of length.
A gram is a unit of mass.
Say 5 metres + 5 grams.
```

### 13.15 Input, files and the clock

**Partly built.** Asking (section 7.6, including `date`), files (section 7.7), calendar `date` values (`today`, `tomorrow`, `yesterday`, `the date "YYYY-MM-DD"`, section 16.1), and `time` durations (section 12.1) are built. Still proposed: asking a person for a set of choices (section 13.3) or a custom measure (section 13.14), and the `moment` clock below (`now`, `19 November 2026`, `comes before`/`comes after`, and `the year/month/day/hour/minute/weekday of`).

```text
Ask "What mood is it in?" and let the feeling (mood) be the reply.
```

**The clock (proposed)**

```text
now                              the present moment
<day> <month name> <year>        a date, such as 19 November 2026
```

These would give a new type, `moment`.

| Form | Gives |
|---|---|
| moment `-` moment | a time (section 12.1) |
| moment `+` time, moment `-` time | a moment |
| moment `comes before` moment, moment `comes after` moment | a condition |
| `the year of`, `the month of`, `the day of`, `the hour of`, `the minute of` a moment | a number |
| `the weekday of` a moment | text, such as `Thursday` |

A moment would be said as `19 November 2026, 14:05`.

```text
Let the deadline be 25 December 2026.
If now comes before the deadline:
  Say "{(the deadline - now) in hours} hours to go."
```

### 13.16 Recovering from a problem

**Built.** See section 8.5. The square root of a negative number raises `a bad number`, which `Try` can catch.

### 13.17 More about kinds and verbs

**Built.** Irregular plurals, subkinds (`is a kind of`, including `thing`), and multi-word verbs are all built (sections 4.1 and 9.1).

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
- There is a built-in kind, `thing`, that every kind extends. `A ghost is a kind of thing.` describes a kind with no properties. `thing` and `kind` are recognised only in `is a kind of`, in brackets as a type and in `is a <kind>`, so they stay free for names.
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

**Built.** Section 12 stands as written, and these points are implemented:

- A `To work out` block cannot `Wait`, because it changes nothing and takes no time.
- `Stop repeating.` and `Skip this round.` apply to `Every` as they do to `Repeat` and `While`.
- For the conflict rule (12.7), creating or removing a thing counts as changing every group of its kind, and `Add` to or `Remove` from a list counts as changing the list.
- A `Try` inside a strand undoes only that strand's changes. The conflict rule already guarantees that no other strand touched them.
- `time` is a measure (section 13.14).
- For the conflict rule, a strand's changes include the reactions they set off and the kept values worked out again because of them (section 12.7).

### 13.19 New words and grammar

No word becomes reserved: the list in section 3 is frozen. Every word of these forms is recognised by where it stands, as `item`, `first`, `last`, `larger`, `smaller`, `rounded` and the rest already are: `unit` only in `is a unit of`, `moment` only in brackets as a type, `average`, `largest` and `smallest` only after `the` and before `of` or a group, a month's name only between a day and a year (`19 November 2026`), and `order` only in `in order` and `in reverse order`. Each stays free for names elsewhere.

Units (`13.14`), subkinds (`13.17`), multi-word verbs (`13.17`), `there is` and `every ... is` (`13.10`), `<group> in [reverse] order of <property>` (`13.9`), and list `average`, `largest`, `smallest`, `in order`, and `in reverse order` (`13.7`) are built. The grammar still to be built, beyond section 11:

```text
base-type    = ... | "moment"

definition   = ... | superlative
superlative  = "The" WORD KIND "is the one with the" ( "largest" | "smallest" ) PROPERTY "."

value        = ... | "now" | pick | clock-form
pick         = "the" SUPERLATIVE singular-group
```

`clock-form` stands for the unbuilt forms in section 13.15 (`moment` arithmetic and fields). A date is written `the date "2026-11-19"` (section 16.1).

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
- General rules that span several things beyond uniqueness (section 18.4), rules about worked-out properties or adjectives, and rules that read a variable that can change. Today a rule may read only values written out, variables made with `always`, and its own thing's stored properties (including rules about a thing's past in section 4.5 and domain intervals in section 18.8), because it is checked only when that thing's stored properties change; a rule that read anything else could be broken without anyone noticing.
- Fact-table keys beyond text, threshold and several-part keys (section 4.7), and a table with both a threshold and a second key. Value columns beyond number, money, currencies, percent, text and choice literals also remain open.
- Asking a model with `Ask the model` (section 7.8) for a thing of a kind, or for a list of things; and handing `Ask the model` a group of things, or a thing's adjectives and worked-out properties, other than by filling them into the question. (Time limits on model calls are built with `Try within` in section 8.5 and thinking profile `within` limits in section 18.8; `Compare` and `Rank` pass a thing's stored properties to the judge and `Rank` accepts a whole kind, section 18.8.)

**Values**
- Times of day, time zones, and calendar arithmetic such as "a month from now" or "every Monday".
- Bit operations on whole numbers: and, or, exclusive-or and shifts. They can be built today from halving and `is divisible by`, as `examples/sha256.english` does, but there are no words for them.
- Choosing how many decimal places a value is said with, beyond rounding it first.

**Doing things at once** (from section 12.10)
- Reactions to an arbitrary plain condition across things (`Whenever` already handles adjectives, stored property `changes`, threshold crossings such as `becomes more than`, expiry with `is no longer current`, and retroactive corrections with `is retroactively changed`).

**Layout**
- Whether indentation should give way to numbered steps or paragraphs. This was considered and set aside.

## 15. Promises

`For example` checks one case while a program runs. A **promise** is checked for every case before the program runs: every answer a judge, a model or a person could give, and every value a verb or worked-out value could be given.

Every promise gets one of three answers:

- **Holds**: proved for every case. A promise that is never reached on any path is marked as `(never reached)` by `--prove`, `--explain` and `--lint`.
- **Doesn't hold**: refused with a concrete counterexample showing the values that break it. A counterexample about a judge is checked by replaying the program before it is shown.
- **I can't tell**: refused when the program is run or tested, naming what stopped the proof (such as dividing by an unknown, a loop without `Each time round`, or exceeding the limits of 1,024 ways through the sentences or 10,000 unknowns). `--lint` reports it as an error too, and still checks the rest of the file.

To inspect every promise and every proved `never` or `always` rule without running the program:

```text
python -m englishscript my_program.english --prove
python -m englishscript my_program.english --prove --write-case case.txt
python -m englishscript my_program.english --prove --write-cases failures.json
python -m englishscript my_program.english --recheck-cases failures.json
python -m englishscript my_program.english --recheck-cases failures.json --as-examples
python -m englishscript my_program.english --prove --prover auto
python -m englishscript my_program.english --prove --prover lean --model SPEC
python -m englishscript my_program.english --emit-lean my_program.lean
python -m englishscript my_program.english --certificate --format markdown
```

- `--write-case` saves the first failing case: a replayable transcript for `Judge` failures (usable with `--model replay:case.txt`) or plain-English case notes for verb and value failures.
- `--write-cases` saves every promise that failed or couldn't be decided, in order. Each case has the promise, where it stands, the typed inputs and starting values that break it, the replies of the judge, the model or a person, and what was seen when it was run. A person's replies are not kept when the program holds private data. Fractions, currencies and missing values are kept exactly. `assumed` lists the inputs the proof left open, which are filled with plain values. The case's `status` is `reproduced` when running it broke the promise, `symbolic only` when it couldn't be run or didn't break it, `inconclusive` when the prover couldn't tell, and then no inputs are given, or `private` when it would show private data, which is left out.
- `--recheck-cases` runs those cases against the program as it is now, with nothing asked, sent or written. A kept reply goes to the same question. A question the case has no reply for makes it `skipped`. When a case is about a verb, any questions the program's own sentences ask before it get plain replies, such as `0`. A case `still fails`, `holds`, is `unmatched` because its promise, verb or roles are gone or different, is `skipped` with a reason, or is `inconclusive` because it didn't finish. A case that holds is one input, not a proof. The exit status is 0 when every case holds, 1 when any still fails or the program or the file of cases can't be read, and 3 when none fails but some couldn't be judged. Add `--json` for data.
- `--recheck-cases FILE --as-examples` prints each reproduced case as an `Example` (section 7.4) to review and add to the program. A promise among the program's own sentences becomes one too, when verbs are called just before it: the example sets back what the program had changed by then, repeats those sentences and checks the promise. Otherwise the reason is printed. A person's replies are written under `The person replies:`. An example's replies go only to what is under it, so a case is not written when the program's own sentences ask a person before it could begin. It changes no file. The exit status is 0 when it printed any.
- `--prover {simplex,lean,auto}` selects the built-in simplex prover (default), Lean 4, or automatic Lean 4 escalation for obligations the built-in prover cannot settle. `--emit-lean FILE` writes a self-contained core Lean 4 module for the program's definitions and promises. With `--prover lean` or `--prover auto`, `--model SPEC` lets a model suggest proof steps that Lean could not find; Lean checks every suggestion, and steps outside a fixed list of proof words never reach Lean.
- `--certificate` emits a tiered Guarantee Certificate (with `--format markdown`, `json`, `openapi`, or `mcp-tools`). Add `--strict-guarantees` (with `--prove` or `--certificate`) to exit non-zero if any guarantee relies on an assumption or declassification, and `--allow-assumptions [FILE]` to allow all assumptions or only those listed in `FILE`.

**Trying one verb.** `try-verb` calls one verb that gives an answer, or one worked-out value, on inputs from a file. The program's own sentences are not carried out:

```text
python -m englishscript try-verb desk.english --verb budget --inputs boundaries.json [--json]
python -m englishscript try-verb desk.english --verb budget --inputs boundaries.json --draft 4 --expect '$13'
python -m englishscript try-verb desk.english --verb budget --inputs boundaries.json --draft 4 --expect '$13' --accept REVIEW
```

- The file is a JSON list with an object for each try, naming every role: `[{"surplus": "-$1"}, {"surplus": "$14"}]`. Roles may be numbers, money, percents, text, yes or no, and plain choices.
- Each row says `answered`, `invalid input`, `precondition not met`, `unsupported`, `failed` or `unfinished`. An answer comes with the sentence that gave it and the heading it stands under. One wrong row doesn't stop the others.
- A verb that says, asks, writes, judges or changes anything is refused. A row that needs something made when the program starts, such as a variable or a thing, says what it needs. A value written out once for good (`Let the cap always be $13.`) is used.
- An answer is about one input. How the verb's own promises were proved is reported apart from the rows.
- `--draft ROW` shows that row as an `Example`, as a change to the program, and writes nothing. Give the answer you worked out for yourself with `--expect`. Without it the answer is copied from the run and the example is named `(unreviewed)`. `--accept` with the code shown adds the example, unless the program, the row or the expected answer has changed since.
- The exit status is 0 when every row answered, and 1 when one didn't or nothing could be tried.
- The playground has the same under "Try one verb": press `Find what can be tried`, choose a verb, type its inputs and press Enter. When the program changes, its rows say so until they are tried again. An example there always needs the answer you expect, and nothing is added until you accept the change shown.

**Checking the checks.** `check-tests` makes small mistakes in a copy held in memory, one at a time, and says whether the promises and examples would notice:

```text
python -m englishscript check-tests counter.english --limit 20 --json
python -m englishscript check-tests counter.english --only 8f14350777ca
```

- Every promise and example must pass first. The changes are to verbs, worked-out values, reactions, adjectives defined with `when`, and `never` and `always` rules, in the program and in every chapter it uses: an amount one larger, a comparison one step off or turned round, `and` for `or`, and a step or a rule left out. Promises, conditions for working, examples and test data are never changed. In structured English, a sentence that the compiler rewrites before reading it is left as it is. No file is written, nothing is sent and no model is asked.
- `caught by a promise`, `caught by a rule` and `caught by an example` name the line that noticed. `same behavior` means a proof shows the answer is the same for every input the verb accepts. `survived` means an example reached the line and nothing differed. `unreached` means no example reached it. An adjective or a rule that nothing noticed always says `survived`, because it isn't known which examples used it. A rule left out is noticed only by an example that expects a refusal. `invalid edit` was refused by the compiler. `timeout` and `unknown` say nothing either way.
- Each change has an id made from the exact program and its chapters. `--only ID` tries it again, and says so when the program has changed. The same `--seed` chooses the same changes.
- For a program with private information the examples are not run, because which lines they reach can follow from it. `--show-private` runs them.
- Work stops after `--max-seconds` (60 unless given). The exit status is 0 when every change tried was caught or harmless, 1 when one survived or was unreached or there is no passing program to start from, and 3 when none was missed but some were not settled, or none was caught.

What to do about a change that survived:

- **Add a stronger promise** when the change breaks something that must be true for every input, such as a maximum. A promise covers the inputs nobody thought of.
- **Add an example** when the right answer at that point is a decision, such as which side of $13 a boundary falls on. Use an input at the boundary, and work out the answer yourself instead of copying it.
- **Change nothing** when both versions are acceptable, such as the wording of a note or the order of two independent steps. If a line can be changed freely, also ask whether it is needed.
- For `unreached`, first add an example that gets there.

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
- **`This verb changes only`** lists the stored properties, top-level variables, `each <kind>'s <property>` targets, or literal `the file "..."` paths that the verb may change, including through verbs it calls and reactions (`Whenever`) written anywhere in the program. A reaction written `Whenever a <kind>'s <property> changes:` counts only when the verb can change that property. **`This verb changes nothing.`** promises that the verb makes no stored changes at all. Neither promise counts what the steps under `Until decided` change when the verb meets an [open question](#87-undecided-questions): the verb's own work has been put back by then, and those steps are carried out in its place. So calling such a verb can still change something. To limit what those steps may change, use a rule such as `may never depend on` or `Changing only`.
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
- A loop without `Each time round` is checked from any state that a round could start in. The prover knows only what the loop doesn't change and what the sentences inside check. In a `For each` over a chosen group, such as `For each ship whose stage is waiting:`, it also knows that the thing still fits the choice, unless another round may change that. If that isn't enough, it says that the loop has no `Each time round` promise.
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
- Any rule the prover cannot settle (including a `No two ... may have the same ...` uniqueness rule it cannot verify) is listed as `CAN'T TELL for every change`.
- When the prover can't follow a sentence, it leaves unsettled only the rules that the sentences beside it could break. It knows what the page library's own sentences change, so `Title the page` or `Remember` unsettles nothing.
- `For each ... at the same time` is checked as an ordinary loop is, and `At the same time:` as the same sentences one after another, because strands can't clash (section 12.7).
- `Wait` changes nothing, and `Every ... until` is checked as a loop, so it can start with `Each time round`. After `Wait until`, the prover relies on the condition.
- After `Whichever succeeds first:`, any of its sentences may have won.
- Other work may go on during a wait. In a program with `Meanwhile:`, `Keep`, `Whenever everything has settled:`, a reaction that waits, a supervisor or a page, the prover takes it that anything may have changed after a wait, an answer from a person or a model, or a verb that waits. Only the variables of the verb itself are kept. Test again what you rely on, for example with `If`.
- The block of `Meanwhile:` is checked in the same way, from whatever state the rest of the program may have made by then. So are the block of a supervised worker, which may also find what its last attempt left, and the one after `If the restarts run out:`.

### 15.4 See how loops run

```text
python -m englishscript my_program.english --report-perf
```

This lists every loop without running the program. For each one it says how it goes through its items, which `Whenever` and `Keep` sentences it sets off, and which checks it makes every time. A line that starts with `Try this:` names a change:

```text
Line 7: For each order:
  It goes through the items one at a time, in order.
  "Whenever an order's price changes" (line 3) runs again after each item it applies to.
  Try this: Change "Whenever an order's price changes" (line 3) to "Whenever everything has settled:", so it runs once after the loop.
```

It suggests this only when running the reaction once gives the same result. A reaction that counts, says something, or needs to know which item changed has to stay as it is, and the report says why. The report has no timings.

`python -m englishscript native` builds a program into a standalone executable with Clang or Zig (see [NATIVE.md](NATIVE.md)):

```text
python -m englishscript native my_program.english -o my_program
python -m englishscript native my_program.english -o my_program --backend lean
python -m englishscript native my_program.english -o my_program --report-perf
```

| Option | What it does |
|---|---|
| `-o`, `--output PATH` | path for the native executable |
| `--backend {c11,llvm,lean}` | `c11` (default) builds whole programs through C; `llvm` builds scalar numeric programs; `lean` builds through Lean and leaves out every rule check Lean proves unnecessary (filtered `For each` loops that it cannot translate are refused) |
| `--workers WORKERS` | use up to 64 workers for eligible C11 counted sums |
| `--compiler COMPILER` | Clang or Zig compiler name or executable path |
| `--target TARGET` | Clang or Zig target triple |
| `--optimize {O0,O1,O2,O3,Os,Oz}` | C/LLVM optimization level (default `O0`) |
| `--emit-source PATH` | write generated C11 or LLVM source |
| `--emit-object PATH` | write a host native object file directly via optional `llvmlite` |
| `--report-perf` | report native IR facts, removed checks, and compiler optimization remarks |

The C11 build translates whole programs with things, rules, verbs, `Try`, `Whenever`, `Keep`, keyboard `Ask`, waits, strands, time limits, English libraries, seeded randomness, and the working-out parts of the `system` and `dynamics` libraries. Output, problems and exit codes match the interpreter; unsupported sentences are refused with their line number. When a program loops over many things of one kind with scalar properties, properties are stored in columns with money in exact cents, and eligible `For each ... at the same time:` loops share work across cores when the result provably stays the same.

The native `--report-perf` output also has a part named `Checks removed using proofs`. Machine code normally checks every division for zero and every sum for numbers too large for 64 bits. Where a promise, an `If`, a constrained type, a proved `works only when` condition, a permanent property rule, a `Repeat` count, or a `While` loop with a proved measure proves that neither can happen, the check is left out, and the report names the line and the sentence that allowed it:

```text
Checks removed using proofs
- Line 6 (division): Removed the zero-divisor check because the divisor is proved non-zero, allowed by line 4 ("Each time round, total is at least 0 and d is at least 1."), line 3 ("Repeat 10 times:").
```

A promise that is not proved removes nothing.

Three read-only analysis commands help tighten and check existing programs:

```text
python -m englishscript --simplify my_program.english
python -m englishscript improve original.english candidate.english --spec spec.json
python -m englishscript --mine-specs trace.jsonl --min-support 3 --against my_program.english --draft draft.english
```

- `--simplify FILE` reports symbolically checked simplifications (unused `Let` values, repeated checks, redundant policy rules, and simpler arithmetic) without editing the file.
- `improve ORIGINAL CANDIDATE --spec JSON [--accept REVIEW_SHA256] [--json]` proves equivalence and benchmarks a pure calculation rewrite (including `If` branches, comparisons, text or choice answers, and helpers) before applying an accepted review digest.
- `--mine-specs TRACE.jsonl [--min-support N] [--json] [--against FILE.english] [--draft FILE.english [--model SPEC]]` proposes candidate rules from a JSONL trace (including checks inside `If` branches and sums such as `opening + received == closing`), optionally checks them against a program with `--against`, and writes candidates to a new review file with `--draft`.

### 15.5 Connect two programs

```text
python -m englishscript --connect shop.english courier.english --adapter link.english --choice "Convert pound to kilogram by 0.45359237."
```

This looks for a verb of the first program whose result meets what a verb of the second one needs, and writes a chapter that joins them:

```text
To bridge complete collect a sale (Source's sale):
  This verb changes nothing.
  This verb works only when the sale's weight is at least 1 pound and the sale's weight is at most 40 pounds.
  By the end, the sale's weight is at most 40 pounds.
  In Source, complete the sale.
  Let the adapted mass (mass) be (the sale's weight * 45359237) / 100000000.
  Let the adapted shipment (Target's shipment) be a Target's shipment whose mass is the adapted mass, fee is the sale's price, and recipient is the sale's buyer.
  In Target, collect the adapted shipment.
```

- The file is written only when every promise in it is proved, and never over a file that exists. It pins both programs, so a change in either one stops it until you connect them again.
- Nothing is guessed that could be read two ways. A missing unit factor, two properties that could both fit, or a value that may be nothing is refused, and the report shows the sentence that settles it. Give those with `--choice`, or one on each line in a file with `--choices FILE`: `Match subtotal to amount.`, `Omit tax.`, `When note is nothing, use "none" for note.`
- When the names differ and only the types agree, the report says so. Read those lines: a proof can't tell whether `price` and `fee` mean the same.
- Private properties, permissions, and verbs that use a model, a judge, the web or files are refused. Each chapter joins one verb to one other. Longer exchanges, in which the programs wait for each other, are not worked out.

Without `--adapter`, `--connect` only reports.

### What something may never depend on

A rule may name a result and say what may never have a part in deciding it:

```englishscript
An applicant has a nickname (text) and a spend (money).
A loan has a status (text).
A loan can be approved.
There is an applicant called Alice whose nickname is "Al" and whose spend is $5.
There is a loan called Home whose status is "new".

A loan's status may never depend on the applicant's nickname.
Whether a loan is approved may never depend on:
  The applicant's nickname.
  An imagined outcome.
  An unconfirmed opinion.

If Alice's spend is more than $1:
  Set Home's status to "big".
  Now Home is approved.
```

Before `may never depend on` write one result:

- a property of a kind, such as `A loan's status`
- `Whether a loan is approved`
- a variable of the program, such as `The total`
- `The answer`, at the head of a verb or a worked-out value

After it name one or more of these, joined by commas, `and` or `or`, on the same line or one to a line in a block:

- a property of a kind, such as `the applicant's nickname`
- a variable of the program
- a value given to the verb whose head holds the rule
- `an imagined outcome`
- `an unconfirmed opinion`

The program is refused before it runs if what you named can reach the result by any route. It need not be copied there. Choosing which branch runs, how many times a loop goes round, the order of a loop, how many things there are, how long a wait is, whether a verb stops early or fails, and what a reaction does all count. The message names the sentences the value goes through.

The rule is about reading, so it is stricter than `Changing only` below: a branch on the nickname is refused even if both sides do the same.

A rule is about every thing of a kind, not one named thing. The compiler does keep things apart where a sentence writes and reads them by name: what `Set Alice's tier to ...` puts there is not read by `Bea's tier`. Through a role, a loop, a list or `Let`, every thing of the kind counts together, and so does every call of a verb. A program that keeps two apart only that way can be refused although it is safe.

Where the compiler has no record of what a sentence reads or changes, such as the text of a file, it says that it can't tell and refuses the program.

### Changing one input may never change what is named

A verb or a worked-out value may say, at its head, that changing one input makes no difference to what you name:

```englishscript
A customer has a nickname (text) and a total (number).

To work out the price (number) of a customer:
  Changing only the customer's nickname may never change the answer.
  The answer is the customer's total.
```

After `Changing only` name one or more properties of what is given, or a plain value given to it, joined by `and`. After `may never change` name what must stay the same, joined by commas, `and` or `or`, on the same line or one to a line in a block:

- `the answer`
- a property of what is given, such as `the customer's total`
- `whether the customer is approved`
- a variable of the program, such as `the total`
- `the number of notices`
- `what is said`

The claim is about two runs that differ in nothing but what you named: the same other inputs, the same state, the same draws. Whether the run goes through is always compared as well, so a failure on one side is a difference, and so is ending the program on one side.

This is about what happens, not about what is read. A branch on the nickname that gives the same answer both ways is allowed here. `The answer may never depend on the customer's nickname.` is the stricter rule that refuses the reading itself, and a private property stays private whatever this rule finds.

The result is one of three:

- **Holds.** Nothing the program does can carry the change to what is named, or every path of a verb that only decides its answer was compared.
- **Doesn't hold.** Two cases were run and differed. The message gives both, unless the program holds private data, when no value of either case is shown. `--write-cases` saves the pair and `--recheck-cases` runs both again.
- **I can't tell.** For example, no two different inputs are allowed, the verb asks a model or a person, or it loops or changes things so that its paths can't all be compared, or an `Install`, `Restore` or `Replace` may put other code in place of what the claim was checked against. Trying many pairs and finding no difference is not taken as proof.

The sentences are read first, and the program is run to look for two such cases only when reading can't settle the claim, or when it isn't plain that two different inputs are allowed. The search stops after 150 pairs or 100,000 sentences carried out, never after a length of time, so one program always gets one answer.

A program that loads a library, `random` included, or that reaches outside itself is never run for this. If reading settles the claim but a rule or a condition might forbid two different inputs, the result is Holds, and the certificate says that it takes for granted that two exist.

Comparing path by path works within one definition. A branch on the nickname that gives the same answer both ways is shown to hold when it is written in the verb or worked-out value that makes the claim. The same branch inside a helper gives I can't tell.

Time taken and memory used are not compared.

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
- **Collections, clamping, and typed JSON:** `the smallest of`, `the largest of` and `the average of <list>`, `the unique items of <list>`, `<value> clamped between <low> and <high>`, `<list-or-set> in [reverse] order [of <prop>]`, `the <prop> of each <kind> in <list>`, `the json of <value>`, and `<text> from json as <value-type>`.

```englishscript
Let nums be a list of 9, 2, 5, and 2.
Say the smallest of nums.                              #> 2
Say -3 clamped between 0 and 10.                       #> 0
Let safe be "ok" if (the average of nums or else 0) is at least 4, otherwise "low".
Say safe.                                              #> ok
Let raw be the json of nums.
Let parsed be raw from json as (list of numbers).
If parsed is not nothing:
  Say the first of parsed.                             #> 9
```

### 16.4 Encapsulated components, keyed lists, and debounced async reactions

- **Reusable components (`Inside each <kind>:`):** Declares private per-instance parts, scoped `Keep` sentences, and scoped `Whenever` reactions that live inside each instance of `<kind>` without polluting global names. Removing the instance cascade-removes its private parts and cleans up its keepers, reactions, and in-flight async strands.
- **Declarative keyed list rendering (`Keep a <widget> for each ...:`):** Inside an `Inside <holder>:` block, keeps one `<widget>` per live item in a collection, list, or set, with optional `in [reverse] order of <prop>`. Several properties can be given, as in `in order of urgency descending then due ascending`. Things whose property is missing come last. Existing widgets update in place (preserving local component state), reorder cleanly, and cascade-remove when items leave or are removed.
- **Millisecond timing and debounced/cancellable reactions:** Time units include `millisecond` / `milliseconds`. A `Whenever` reaction may add `, after <duration> of stillness` (debouncing) and/or `, stopping any earlier run` (cancelling in-flight async runs). It may use `Meanwhile` and `Ask the web` directly, and with one of these two, or with `has been ... for ...` (section 9.5), also `Wait`. Any other reaction is carried out at once, so `Wait` is refused in it. In single-HTML Pyodide apps, `Ask the web` uses browser `fetch()` (`pyodide.http.pyfetch`) asynchronously.

## 17. EnglishScript 0.1.0 — Self-hosting, value records, returning verbs, and 4-system interop

### 17.1 Version header and command-line programs

- **Optional version header:** A file may begin on line 1 with `EnglishScript 1.0.` (or `EnglishScript 0.1.` for backward-compatible 0.1 chapters, or any syntax version up to `EnglishScript 1.41.`), before `This chapter shares ...` and `Use ...`. Leading zeros and unsupported version numbers are refused (see section 18.6).
- **CLI version and arguments:** `python -m englishscript --version` prints `EnglishScript 1.41.0` in this checkout. Arguments after `--` are passed to `the command line arguments` in the `system` library.
- **Error output and exit status:** `Say <value> to the error stream.` writes to standard error. `End the program.` or `End the program with status <number>.` stops cleanly with a whole-number status from 0 to 255.

```refused
EnglishScript 9.9.
Say "too new".
```

### 17.2 Value records

A **value record** is an immutable, garbage-collected value with named typed fields and structural value equality (`is`, `is in`, `Remove ... from`, and `Set ... except:` compare fields rather than object identity). Records never live in the global world registry (`There is`, `new`, `Remove`, `Set <r>'s ...`, `also has`, `starts with`, `can be`, `Keep`, and `Whenever` are refused).

- Single-line form: `A <name> [(plural <plural>)] is a record with <fields>.`
- Block form: `A <name> [(plural <plural>)] is a record with:` followed by indented field lines ending in periods.
- Construction and update: `a <record> whose <field> is <val> [and whose ...]` and `a copy of <record> whose <field> is <val> [and whose ...]`. Nested `whose` expressions must be wrapped in brackets `(...)`. Either form can be written wherever a value can stand, with or without brackets: after `Let`, `Set`, `Add ... to` and `Remove ... from`, in a list, set or map, as an input of a verb or a worked-out value, in an answer and on either side of a comparison. A thing is not a value of this kind: it is made only by `There is a new ...` or as the whole value of `Let`.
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

- **Text & list slicing (1-based inclusive):** `letters <start> to <end> of <text>` and `items <start> to <end> of <list>` (returns empty when `end < start`). From the first item on, write `the first <number> of <list>` (section 2) and `the first <number> letters of <text>`: `items 1 to 3 of` and `letters 1 to 3 of` are refused with them. One letter is `letter 1 of <text>`, which may be nothing.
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
Say "{the first 2 letters of raw}|{found}".                                        #> hi|2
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
- **Unified pattern matching and inline conditional narrowing:** `Depending on` and `Choose the answer by` share one case engine supporting choice sets, payload tagged unions, `yes or no`, numbers, currencies, percentages, dates, text, patterns, multiple subjects, `anything`, and `, when <cond>` guards with single-variant payload narrowing active inside the guard. Cases that cover every choice of a set, both `yes` and `no`, or every number (`For less than 3` with `For at least 3`) count as always leaving in returning verbs and `To work out`; where the bands leave any number out, such as one between `at most 3` and `at least 4`, or the values are dates or text, say `Otherwise`. Inline conditionals (`<then> if <cond>, otherwise <else>`) parse `<cond>` first so payload variants, `if any` values, and subkinds narrow automatically in `<then>` and `<else>`.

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
  - Numeric: `between <lo> and <hi>`, `that is at least/at most/more than/less than <v>`, `that is divisible by <v>`, `that is never zero`, `that is one of ...`, or boolean combinations. A limit is written one way: `never less than`, `never negative` and `positive` are refused with the words to write.
  - Text: `matching a | an <pattern>`, `that is never empty`, `whose length is ...`, `that is one of ...`.
  - Date: `between <d1> and <d2>`, `that comes before/after <d>`, `that is at least/at most <d>`.
  - Literals violating a rule and trivially unsatisfiable definitions are refused at compile time. Runtime entries check the rule and raise recoverable `a broken rule` on failure. Safe conversion uses `<value> as a | an <type>` (returning `<type>, if any`) and `<value> can be read as a | an <type>`. Collections are invariant in their element type so a `list of ages` cannot be mutated as a `list of numbers`. System 3 assumes every live value of a constrained type satisfies its rule.
  - A constrained type limits a value and does not keep two quantities apart: an entry age and a page count, both whole numbers, can still be added. To keep them apart, make each a unit (section 13.14), as in `A coin is a unit of wealth.`
- **Permanent properties (`permanent`):** Marking an entity property `permanent` in `has` or `also has` forbids changing it after creation (refused on `Set`, `Add`, `Remove ... from`, `Keep`, and `Copy` destinations). A `permanent` `if any` property pointing at another thing refuses `Remove` on that target so it is never silently cleared. Value record fields are already immutable, so writing `permanent` on a record field is refused. A permanent property may hold a stage of a life cycle, such as the stage that a column of a board shows. It is only a label, so it can start at any stage.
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
- **What happens only because of private data:** Whether something happens can tell as much as a value, so it counts as private too. A reaction to a private change, to an adjective worked out from private data, or to private knowledge expiring, may change only private data. `Keep` can't store a private condition in an adjective. A `never` or `always` rule about a private property, and `No two ... may have the same` private property, make it private whether a change succeeds. So does a step that can fail on private data, such as dividing by it, wherever it is written: in the block, or in a verb, a worked-out value, an adjective, a reaction or a `Continuously` sentence that the block uses. A `Try:` that could fail that way may not change public data or send anything, in its block or in `If that fails:`, and what `Look ahead` picks among options that could is private. Two things are still allowed, because every run does the same whatever the private data is. A change inside a `Suppose:` never lasts. A send written directly in the `Try:`, before anything that can fail on private data, is always made. This holds only when the `Try:` keeps its failure: `If that fails:` handles every kind of problem, and its handlers have no `Fail`, ending or stopping sentence, run no verb and use nothing that can fail on private data. It does not hold for a send inside a loop, or when the `Try:` is repeated, has a condition, or has a private time limit. A failure with no `Try:` stops the program, so what would have been sent afterwards shows whether it happened. A send that comes after something that can fail on private data is therefore refused, as it is after `If Ann's code is 0: End the program.`, also when a verb or a reaction ends the program, when private data decides whether a verb is called that can end the program or fail, and after `Wait until <something private>.` or `Every <time> until <something private>:` with no time limit, which may never go on. One case is not refused: a `While` whose condition is private and which never ends keeps what follows from being sent too. Give such a loop an end that doesn't depend on private data. In a program that does things at once, a send in one strand is refused if a failure or an end in another may come first. A public change is only refused where the program can go on without it, since nothing outside sees what a program that has ended had stored. The same holds for a sentence that leaves a block early, such as `Stop.`, `Skip`, `Stop repeating.` or `The answer is`, inside a `Try:`, a race or `At the same time:`: what it skips after that block tells the reason. This counts a broken private rule, a verb or reaction that can fail, and an earlier round of a loop. Put the step in a `Try:` whose `If that fails:` carries on, so the same is sent either way. A step is not counted when what is known rules the failure out: a division or wait inside an `If` or after an `Otherwise` that excludes the failing value, after a `works only when`, or under a rule on the property, with nothing in between that could change it; a change that no rule can refuse, such as adding to an amount that is never less than $0; and a wait on a stored time that is only ever given lengths written out. A call under a private condition to a verb that can fail still counts. Using itself can fail too: when private data decides whether or how deeply a verb or a `To work out` uses itself, what would be sent afterwards is refused. A role that was handed private data may not decide whether a call does something that would show, and a private number of attempts in `Try up to` counts like a private failure. A `Whenever everything has settled:` block runs only at the end of a turn that changed something. When such a block changes public data or sends, private data may not decide whether, or when, anything changes in a turn. In a verb, first make a change that always happens, and the block runs either way.
- **What random numbers tell of private data:** Each draw moves the random numbers on, so a later draw can tell that an earlier one happened and what it was drawn from. The random numbers therefore count as one variable that every `Draw`, `Pick`, `Shuffle` and `Seed` changes. They become private when private data is a bound or the seed, when it decides whether or how often such a sentence runs, when it can make a `Try:` around one fail, and when a private list is shuffled or picked from, because its length decides how many numbers are used. As with any variable, this holds for the whole program, wherever the sentence is written, and a new `Seed` doesn't undo it. What is drawn may then be stored only where private data may be. A public draw may always be stored in a private property.
- **Which one private data picked:** Changing a thing tells which thing it was. So a thing picked by private data, such as the first of the members ordered by a private property, can't be changed, marked or removed (except for its private properties), and can't be stored in a property that isn't private, even a property that holds things with private properties. A thing you name, such as `Ann`, is as before. A simulation length or step that comes from private data is refused, since what changes shows it. A failed `Expect` or `For example` about private data shows no value in a test report. A property of a thing that may never leave its place may be worked out from itself.
- **What a tool shows of private data:** A tool shows only what private data cannot decide. In a program with private information, a run's own problem, a test report and a record hide the values and quoted text taken from the run, and keep the names of verbs, kinds and properties, the program's own sentences and line numbers. A reason written out in full, with no hole in it, as in `fail because "More than 60 days old."`, is shown as written, numbers and all. A proof's counterexample names a private property or variable and says "(private)" where its value would be. `--show-private` shows them. A record, and `--test --json`, do not say whether a run or a case stopped when private data can decide that. `challenge` runs verbs from the program's own values, so it needs `--show-private` unless `--runs 0` is given. The digest that names a version of such a source is keyed with the secret that signs kept proofs, so nobody can test guesses against it; machines that must agree set `ENGLISHSCRIPT_PROOF_SECRET`.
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

#### Who may do what

Rules say who may use a verb, and `Acting as <someone>:` says who is acting. The someone is a thing.

```englishscript-standalone
A person (plural people) has some errands (number).
A keeper is a kind of person.
A shed has a stock (number).
There is a shed called Barn whose stock is 9.
There is a keeper called Wren whose errands is 0.
There is a person called Moss whose errands is 0.

To hand out an amount (number):
  Subtract the amount from Barn's stock.
  Say "{the amount} handed out, {Barn's stock} left.".

Only a keeper may hand out.
Nobody may hand out when the amount is more than 5.

To hand out twice:
  This verb needs an actor.
  Hand out 1.
  Hand out 1.

Acting as Wren:
  Hand out twice.
Try:
  Acting as Moss:
    Hand out 1.
If that fails:
  Say the problem.
Acting as Wren:
  Authorize Moss on behalf of Wren to hand out.
Acting as Moss:
  Hand out 1.
Acting as Wren:
  Revoke Moss's authorization from Wren to hand out.
Try:
  Acting as Moss:
    Hand out 1.
If that fails:
  Say the problem.
#> 1 handed out, 8 left.
#> 1 handed out, 7 left.
#> Moss is not allowed to hand out.
#> 1 handed out, 6 left.
#> Moss is not allowed to hand out.
```

| Rule | Meaning |
|---|---|
| `Only a keeper may hand out.` | No other kind may. `when <condition>` may follow. |
| `A person may hand out when the person is trusted.` | A person may if the condition holds. An adjective goes in the condition: `Only a trusted person may ...` can't be written. |
| `Wren may hand out.` | One thing is named. |
| `Nobody may hand out when the amount is more than 5.` | Nobody may, whatever another rule says. A call that could break this is refused before the program runs. |

- As soon as one rule names a verb, the verb can only be used where someone is acting: inside `Acting as`, or in a verb that says `This verb needs an actor.` at its head and passes its own actor on.
- The condition may use the roles of the verb, such as `the amount`, and the kind of the person acting, such as `the person`.
- `Authorize <someone> on behalf of <someone> to <verb>.` lends a permission, and `Revoke <someone>'s authorization from <someone> to <verb>.` takes it back. `until tomorrow` may end the first, after `up to $50` if the verb says what it spends. Only the one whose permission it is can lend it.
- The permission is looked at when the verb is used. If Wren stops being allowed later, what was done stays done.

#### Try something out without doing it

`Suppose:` carries out its block and then puts everything back. What it says is still said. With `giving`, one plain value is handed out of it.

```englishscript-standalone
A shop has a cash (money).
There is a shop called Corner whose cash is $100.

Suppose:
  Subtract $30 from Corner's cash.
  Say "That would leave {Corner's cash}.".
Say "There is still {Corner's cash}.".

Suppose, giving (money) and let the rest be the result:
  Subtract $30 from Corner's cash.
  The answer is Corner's cash.
Say the rest.
#> That would leave $70.
#> There is still $100.
#> $70
```

The table in section 8.8 says what is put back and what stays. Inside the block:

- Reactions run, and what they change is put back with the rest. `Whenever everything has settled:` doesn't run, because the block is part of one turn, and a value that a `Keep` works out can't be read after something it depends on has changed there.
- No time passes. `Wait` is refused, also through a verb and in a reaction, and `today` is the real day.
- One `Suppose:` may stand in another. The inner one starts from what the outer one imagines, and puts back only what it did itself.
- Random draws are put back too, so the real draw after the block gives the same number as the one inside it. A program that looks at a roll and then decides whether to roll is not playing fair: keep the draw of a game or a lottery out of `Suppose:`.
- A broken rule or any other problem in the block is a real problem: everything is put back, and the program stops unless a `Try` around it catches the problem.

```englishscript-standalone
A shop has a cash (money).
There is a shop called Corner whose cash is $100.

Suppose:
  Subtract $30 from Corner's cash.
  Suppose:
    Subtract $30 from Corner's cash.
    Say Corner's cash.
  Say Corner's cash.
Say Corner's cash.
#> $40
#> $70
#> $100
```

`Consider these possibilities:` tries each one from the same beginning, and the sentence after it carries out one of them:

```englishscript-standalone
A shop has a cash (money).
There is a shop called Corner whose cash is $100.

Consider these possibilities:
  Possibility "Repair the sign":
    Subtract $60 from Corner's cash.
    Say "The sign is repaired.".
  Possibility "Paint the door":
    Subtract $25 from Corner's cash.
    Say "The door is painted.".
Carry out the possibility with the smallest Corner's cash, provided Corner's cash is at least $50.
Say Corner's cash.
#> The door is painted.
#> $75
```

- After `smallest` or `largest` comes one value, looked at as each possibility would leave it. Put brackets round a value that has to be worked out, as in `the smallest (the largest load of vans or else 0)`.
- `provided <condition>` leaves out the possibilities that don't fulfil it. A possibility that fails is left out too. When two are equal, the one written first is carried out.
- When none is left, that is a problem, which a `Try` can catch. Only what the chosen one says is said.
- Neither block may ask a person, a model or a judge, reach the web or another place, write to a file, or wait, also not through a verb or a reaction. A mock may answer for the web, a model or a judge, as in `Using Parrot as the model:`, but not for a question that a reaction asks. A file may be read. Section 8.8 has the whole table.

### 18.4 Deep System 3 verification: outcomes, termination, quantification, uniqueness, and prover upgrades

EnglishScript 1.0.0 expands System 3 (`--prove`) with six prover upgrades and four contract families:

- **Conditional promises and tagged unions:** `if <cond>, <cond>` may be used inside `In every case`, `This verb works only when`, `By the end`, `On success`, `On failure`, and `Each time round`, with tagged-union payload narrowing inside the consequent (`By the end, if the answer is digest, the answer's wait minutes is between 5 and 180.`).
- **Symbolic collections and strings:** System 3 tracks list, map, and set sizes, updates, membership, and `Remove`, as well as exact string lengths across `trimmed`, `letters <a> to <b> of`, and formatted text. Path deduplication and deferred implication clauses keep multi-branch proofs tractable.
- **Whole numbers and loop termination:** `<number> is [not] a whole number` tests exact integrality at runtime and enables integer tightening in System 3. Inside a loop, `Each time round, <expression> gets smaller.` proves termination by verifying `<expression> >= 0` on every entry and `<expression>_after <= <expression>_before - 1` across every path continuing the loop.
- **Totality contracts:** `This verb never fails.` and `This value never fails.` prove that no reachable path raises an uncaught recoverable problem (such as division by zero, a broken rule or refinement, out-of-bounds list removal, or an uncaught `Judge` / `Ask the model` / callee failure).
- **Outcome-specific contracts and bilinear bounds:** `On success, <condition>.` (equivalent to `By the end, <condition>.`) and `On failure, <condition>.` verify normal and failure exits separately, compose modularly across callers, and model `Together as one change:` rollbacks. System 3 also proves sound sign, interval-corner, and percentage-scaling products (such as `base - (cut of base)`).
- **Recursive termination:** At the head of a verb or `To work out`, `Each recursive call uses a smaller <expression>.` proves termination for numeric measures (`M >= 0` and `M_call <= M - 1`) or structural sub-parts of immutable recursive records and choice sets, and enables inductive `By the end` reasoning at recursive call sites.
- **Quantification and world uniqueness:** Quantified conditions (`every`, `no`, `at least one`, `the <prop> of every/no/at least one ...`, `there is a/no ...`, `for every/no/at least one <word> in <list-or-set>, <cond>`) work everywhere a condition is allowed. `at least 1` is the same as `at least one`. Any other count is compared with `the number of`: `the number of dogs that are young is at most 1`. Top-level uniqueness rules (`No two <plural> may have the same <property>.` and compile-time mandatory `Provably, no two <plural> may have the same <property>.`) enforce uniqueness across live instances and subkinds (ignoring `nothing` for `if any` properties).
- **Positions in a list:** `marks[2]` is the second item, and a position with no item is a recoverable problem. A quantifier can run over positions: `∀ i ∈ [1, |marks|), marks[i] ≤ marks[i + 1]`, or `for every i from 1 to 3, ...` in words. `is a permutation of` compares two lists without regard to order. System 3 follows positions through written lists, `in order`, `Add` and `Set item`, and keeps `Each time round` conditions about every position. A pair condition such as `∀ x, y ∈ the batch, x + y ≤ 10` can be required and then relied on, except between records in a list that isn't written out, where System 3 can't tell. A quantifier may end with `:` and put its condition on the next line.

```englishscript-standalone
EnglishScript 1.41.
To work out the sorted version (list of numbers) of a collection (list of numbers):
  By the end, ∀ i ∈ [1, |the answer|):
    the answer[i] ≤ the answer[i + 1].
  By the end, the answer is a permutation of the collection.
  The answer is the collection in order.

Let marks be a list of 3, 1 and 2.
Let ranked be the sorted version of marks.
Say ranked[1].
#> 1
```

```englishscript
A quantity is a whole number that is at least 0.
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
- **Declarative filtering (`where`):** Filter groups, lists, and sets with `all <plural> where <cond>`, `<coll> where <cond>` (binding `it`/`its`), or `<coll> where each <word> <cond>` (binding `<word>`). Unbracketed `where` stands as the whole value of `Let`, `Set`, `The answer is`, `For each`, or inside `(...)`, after the group in `the number of ...` and `the total <property> of ...`, and after the list in `the number of items in ...`. A group of things takes its filters as section 5.5 says, under Filtering a group. A list or set of things takes `whose` as a group does, with one meaning: `the queue whose status is "late"` is `the queue where its status is "late"`.
- **The word that stands for each item:** in `every <word> in <list>`, `no <word> in ...` and `at least one <word> in ...` (and after `for`), `<word>` is a plain word of the writer's. `number` may stand for the items of a list of numbers, `text` for a list of texts, and `name` for a list of plain values. Where the items are things, or the word already means something, write `item`.
- **A value for each item:** Write `the set of <value> for each <item> in <collection>`, or start it with `the list of`, `the total of` or `the product of`. Add `where <cond>` to leave items out. The item's name can be several words, such as `for each defending type in the types`. The collection can be a list, a set or a group of things. An empty total is zero and an empty product is one. Put an inner `for each` in brackets. The value and the condition cannot ask a model or a judge. A product accepts numbers only.
- **Effect-safe first-class verbs and transforms:** Form first-class values with `the verb <name>` or `the worked-out value <name>`, typed as `(verb taking (<t1>) [, (<t2>)]... [, giving (<ret>)] [<effect-bound>])` or `(pure verb taking ..., giving (<ret>))`. Run with `Perform <fn> [with ...]`, evaluate pure verbs inline with `the result of <fn> [with ...]`, and transform or filter collections with `<list> transformed by <pure-verb>` and `<list-or-set> kept by <pure-predicate>`.
- **Verbs in lists, maps, properties and fact tables:** A verb value can be kept wherever a value can: `Let the checks be a list of the verb book and the verb greet.`, `an empty list of verbs taking (seat)`, `an empty map from text to verb taking (seat)`, a property such as `A desk has a job (verb taking (seat)).`, or a column of a fact table (section 4.7). Take it out in the usual way and `Perform` it. Two verb values are equal when they are the same verb.
  - A use is judged by every verb that any sentence puts in that place: `Together as one change:` refuses the list if one of its verbs talks to the user. A property counts for all things of its kind together.
  - A place that is given the answer of a verb can hold any verb, so it is refused where a known verb is needed.
  - Put the verbs in before the sentence that uses them. A verb added further down that the use was not judged by is refused, except when the use is inside a verb written before the place was first filled.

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

- **Retries (`Try up to <n> times`):** `Try up to <count> times[, waiting <duration> between attempts]:` retries only when a recoverable problem matches an attached `If that fails` clause (or any recoverable problem with a catch-all `If that fails:` or catchless `Either way:`), rolling back world state before each retry and running `Either way:` once after all attempts finish. A problem that the clause catching it marks `, without trying again` ends the attempts at once. Only the first clause that catches a problem decides, and at least one clause must leave room for another attempt. What a failed attempt said, sent or wrote outside stays, so the next one may say or send it again. Each new attempt asks the model or the judge again, and draws other random numbers than the attempt before it. `the attempt` is the number of the attempt, from 1, in the block and in the delay. The delay is worked out anew before each wait, so it can grow: `waiting the attempt * 1 second between attempts`. A delay below zero is refused where that shows before the program runs, and is otherwise a problem at the wait.
- **Multi-currency money:** Built-in ISO 4217 currency types are `USD` (`$`, exact alias for `money`), `EUR` (`€`), `GBP` (`£`), `JPY` (`¥`, 0 decimal places), `CAD`, `AUD`, and `CHF`. Programs may declare custom currencies at the top level with `<CODE> [(written "<symbol>")] [with <n> decimal places] is a currency.` Different currencies never mix silently; convert explicitly with `<amount> converted to <currency> at <rate>` (requiring `<rate> > 0`, raising `a bad number` if a dynamic rate is not positive).
- **Seeded, replayable randomness (`Use the random library.`):** Pure cross-platform 64-bit SplitMix64 randomness with `Seed randomness with <whole number>.`, `Seed randomness from <text>.`, `Draw a whole number from <lo> to <hi> and let <x> be the result.`, `Draw a chance and let <p> be the result.`, `Pick from <list> and let <item> be the result.`, and `Shuffle <list>.` (and CLI `--seed <value>`). PRNG state rolls back on failed `Try:` and `Together as one change:`. A new attempt of `Try up to <n> times` draws other numbers than the attempt before it, and the same seed still gives the same run. After the last attempt fails, the state is what it was before the block. The state counts as world mutation (refused in `To work out` and pure verbs), has zero external effects, and gives exact System 3 bounds (`lo <= roll <= hi`, `0% <= luck <= 100%`, preserved list length on `Shuffle`).
- **A verb of your own that starts the same way:** a program that uses a library may teach a verb whose words begin one of the library's sentences, such as `To shuffle a goblin:`. `Shuffle the pack.` is still the library's and `Shuffle Nib.` the verb's. A sentence that both can read, as `Shuffle the pack.` beside `To shuffle a deck (list of numbers):`, is refused, naming the two. The same holds for the sentences of the page library, such as `Close <a dialog>.`.
- **Version headers and compatibility:** `python -m englishscript --version` prints `EnglishScript 1.41.0` in this checkout. Files may start on line 1 with `EnglishScript 0.1.`, `EnglishScript 1.0.`, or any syntax version through `EnglishScript 1.41.`, and a newer program may freely `Use` `0.1` or `1.0` chapters.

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

A delay that grows, and a problem that another attempt can't mend:

```englishscript
A jam is a kind of problem.

Try up to 3 times, waiting the attempt * 1 second between attempts:
  Say "Attempt {the attempt}."
  If the attempt is 2, fail because of a jam.
  Fail because "the rope slipped".
If that fails because of a jam, without trying again:
  Say "The door is jammed."
If that fails:
  Say "Gave up: {the problem}"
#> Attempt 1.
#> Attempt 2.
#> The door is jammed.
```

```refused
Try up to 3 times:
  Say "Knock, knock."
If that fails:
  Say "Nobody came after {the attempt} knocks."
```

Refused because different currencies cannot be added without explicit conversion:

```refused
Say $10 + €10.
```

### 18.7 Structured English and other development branch additions

This section describes what has been added since the 1.0.0 release.

`Use structured English.` enables a set of fixed sentence forms. The front end reads the file and its imported chapters, then turns these forms into regular EnglishScript definitions and actions. The compiler checks the result for names, types, effects, and proof obligations. These forms are tested source, but they are not unrestricted prose. Lowering alone proves no business rule. A rule is proved only when it becomes a regular compiler promise and System 3 proves it.

The following forms are part of EnglishScript itself and need no header. The header is still accepted.

| Form | What it does |
| --- | --- |
| `Expect X to be Y.`, `Expect X is Y.`, `to have`, `to contain`, `to exist`, `not to` | The same check as `For example, X is Y.` |
| `Expect what is said to be "Hello".` | In an `Example`, checks everything said since its first sentence (section 7.4) |
| `Expect that to fail.`, `because "..."` | In an `Example`, checks that the sentence just above fails (section 7.4) |
| `Require X to be Y.`, `Require X is Y.` | Fails with `Requirement failed: ...` unless the whole condition holds |
| `a tally of moods`, `the count of glads in t`, `Set`, `Add`, `Subtract` that count | A map from a choice to a whole number of at least 0, reading 0 where nothing was counted |
| `the only one of the xs, if any` | `the first of xs`, failing if the list has more than one; not in `While`, `Otherwise if` or a definition |
| `Change only the thing's field.` | `This verb changes only ...` |
| `Finish with:`, `On return:` | Planned updates and checks before a verb ends |
| `If X, stop.`, `If X, answer Y.`, `If X, say Y.` | One sentence after a comma (section 8.1), with `Otherwise`, `Otherwise if`, loops, `Whenever` and `Try` alike |
| `If X, finish with:` | An exit with a block of last steps |
| `To ..., giving a result (T):`, `Set the result to v.` | A returning verb; `Stop.` and the end of the verb give the result |
| `Do a thing, giving the total.` | `Do a thing and let the total be the result.` |
| `Tin's area`, `its area` | The worked-out value `the area of` that thing, when no property has the name |
| `queue of T`, `Add x to the back of q.`, `Take the first of q and let item be the item.` (or `as item.`) | A list read first in, first out |
| `A dragon has:` with one indented property on each line | The same properties in `has` sentences |
| `When the program starts:`, `Section Name.` | The starting block and a heading in a file |
| `For each x in xs with their positions:` | `x's value` and `x's position` |

These rewrites read words, never the inside of a quoted text. A verb you declare keeps its own sentences: after `To require a permit from a town:`, every sentence starting `Require` calls your verb. A property called `back` keeps `Add 1 to the back of c.`, and a generic kind called `queue` keeps `queue of`.

If `the count of x in y` could also mean your own `count` property, worked out from what follows `of`, and both readings fit, the sentence is refused and both readings are named. Write `(the entry for x in y or else 0)` for the tally.

```englishscript
To require a permit (text):
  Say the permit.

A crew size is a whole number that is at least 1.
Let size (crew size) be 3.
Let waiting be an empty queue of text.
Add "Ada" to the back of waiting.
Take the first of waiting and let person be the item.
Expect person to be "Ada".
Require "a fishing permit".
#> a fishing permit
```

Amount types, relationship sentences and history events still need the header.

The examples below cover related patterns. Each block is a small program with its own declarations, so it can be read on its own.

#### Named relationships and event history

A named relationship describes an existing reference. Ownership and custody remain separate even when the people have the same label. The optional keeper may be missing. Returning the device clears its keeper and does not change its owner.

```englishscript-dev
Use structured English.
A person has a label (text).
A device has an owner (person) and a keeper (person, if any).
A person owns a device when the person is the device's owner.
A person looks after a device when the person is the device's keeper.
There is a person called Alice whose label is "Alex".
There is a person called Bob whose label is "Alex".
There is a device called Tablet whose owner is Alice and whose keeper is Bob.
Say the number of devices Alice owns.
Say the number of devices Bob owns.
Say the number of devices Bob looks after.
Set Tablet's keeper to nothing.
Say the number of devices Alice owns.
Say the number of devices Bob looks after.
```

The program prints `1`, `0`, `1`, `1`, then `0`. Both people have the label “Alex”. The program can still tell them apart because each reference points to a particular person. A device has one owner and at most one keeper. A person may own or look after many devices.

Before the return, the program can ask both questions in one sentence. Write each relationship in full so a reader can see who does what.

```text
If Alice owns Tablet and Bob looks after Tablet:
  Say "Ask Bob to return the device to Alice."
```

Use `Alice owns Tablet or Alice owns Phone` when either would do. The shorter `Alice owns Tablet or Phone` leaves the second test unwritten and is refused.

A named relationship can stand wherever a condition can, and `does not` turns it round:

```text
Say whether Alice owns Tablet.
If Bob does not look after Tablet, say "Bob has nothing to return.".
Let hers be all devices Alice owns.
This verb works only when the person owns the device.
```

Record each event explicitly. Give it an identity, a time with a timezone, a sequence number and the declared roles. Replaying the same occurrence counts once. Reusing its identity with different data is refused. Write the time with seconds and up to six fractional digits, followed by `Z` or a known offset such as `-05:00`. The date is taken in UTC. If two events happen at the same instant, give them different sequence numbers. Use a nonnegative whole number of up to twenty digits.

```englishscript-dev
Use structured English.
A visit event is called visited with guest (text).
The visit history is complete.
Record a visit with identity "v1", event time "2026-01-01T10:00:00Z", sequence 1, guest "Alex".
Try:
  Record a visit with identity "v2", event time "2026-01-02T10:00:00Z", sequence 2, guest "Alex".
  Fail because "cancel this attempt".
If that fails:
  Say "The attempt was rolled back".
Suppose:
  Record a visit with identity "v3", event time "2026-01-03T10:00:00Z", sequence 3, guest "Alex".
Say how many visit occurrences match guest "Alex".
Let the last visit date with guest "Sam" be last date.
Say whether last date is nothing.
```

Only the first visit counts. The program prints `The attempt was rolled back`, `1`, then `yes`. The failed attempt and the hypothetical visit inside `Suppose` leave no record. Sam has no recorded visit, so the optional date is `nothing`. The author takes responsibility for declaring the history complete.

If you omit `The visit history is complete.`, the program can still say `yes` when it finds a visit. If it finds none, it says `unknown`. Counts and last dates also print `unknown` because earlier visits may be missing. Binding a last date to a variable or using `If` to decide whether a visit ever occurred requires complete history.

#### Domain terms, units, and closed choices

Give a business quantity a named type and a unit. This keeps measures such as distance and mass from being silently compared or added. The unit name is a type label. The stored value is still numeric, so include the unit in the text shown to a person.

```english
Use structured English.
A distance amount is a whole number of metres.
A mass amount is a whole number of grams.
A priority is one of normal or urgent.
A delivery mode is one of pickup or shipment.

Let route length be 3,000 metres.
Let parcel mass be 20 grams.
Say "{route length} metres and {parcel mass} grams".

Let priority be urgent.
Let delivery mode be pickup.
Depending on the priority and the delivery mode, covering every case:
  For normal and pickup or shipment:
    Say "queue for payment".
  For urgent and pickup:
    Say "prepare pickup".
  For urgent and shipment:
    Say "dispatch".
```

Closed choices have a finite, declared set of values. `covering every case` requires branches for every combination, with no overlap. `For A and B or C:` groups alternatives in one arm. It means A paired with B, or A paired with C. A finite whole-number range can also be matched in full. So can a number, an amount of money or a percentage, when its cases together take every number, as `For less than 5`, `For 5 to 10` and `For more than 10` do; a number or band left out is named. The compiler checks these cases before the program runs. System 3 can use exhaustive branches in a proof.

#### Records, bounded lists, and table-shaped data

Use records when each row has named fields. Put a size or membership rule on the list property, anywhere in the kind's `has` or `also has` sentence: `(list of at most 4 text)`, `(list of distinct text)`, or `(list of at most 4 distinct text)`. It is a rule of the kind, like one written with `never`. It is checked whenever a thing is made or the list is changed, and it holds for the kinds of that kind too.

An append-only list, `(append-only list of entries, unique by sequence)`, keeps every item it has and takes one new item at a time. No two items may share the property after `unique by`. On a kind of thing that property has to be `permanent`. A thing that such a list holds can't be removed.

A limit belongs to a property of a kind of thing. It is refused on a record's field, a verb's input, a set, a map, a list inside another list, and a `historical` property.

```english
Use structured English.
A component is a record with a label (text).
A kit has some components (list of at most 4 distinct components).
There is a kit called Field Kit.
Let radio be a component whose label is "Radio".
Add radio to Field Kit's components.
Say the number of items in Field Kit's components.
```

For a fact table, declare the row shape and key together. `Each entry reads` names each column. Rows are grouped under `For <key>`, in the order they are written. The front end checks row counts and duplicate keys while compiling. It then emits ordinary record, list, and lookup definitions. A lookup that may be absent can state its failure reason where the value is used.

```english
Use structured English.
A session is a record with a course (text) and a level (number).

The sessions give 1 to 3 sessions in order for a program (text):
  Each entry reads "{course} at level {level}".
  For "Design":
    "Sketching" at level 1.
    "Color Theory" at level 2.
    "Typography" at level 4.
  For "History":
    "Sources" at level 1.
    "Archives" at level 3.

To work out the courses offered (list of text) by a program (text) at a level (number):
  Let the schedule be the sessions for the program or else fail because "No schedule for {the program}.".
  Let the available sessions be the schedule where its level is at most the level.
  The answer is the course of each session in the available sessions.

Let available be the courses offered by "Design" at 2.
Say available joined with ", ".
```

The result is `Sketching, Color Theory`. A lookup for `"Music"` stops with `No schedule for Music.` The row limit applies separately to each key. Column names and value types must match the record shape.

#### Derived values and direct questions

Define a derived value with `To work out` and use it like a property of its owner. A computed path can continue through the value to a stored field. Changing that last field changes the original record. Stored properties with the same name still belong to their declared kind.

```english
Use structured English.
A profile has a score (number).
A review has a subject (profile).
To work out the author (profile) of a review:
  The answer is the review's subject.
To work out the report (text) of a review:
  The answer is "Reviewed".

There is a profile called Research Lead whose score is 12.
There is a review called Annual Audit whose subject is Research Lead.
Say "{Annual Audit's author's score}: {Annual Audit's report}".
Set Annual Audit's author's score to 7.
Say Research Lead's score.
```

A direct question declares the answer's type and gives a body that computes it. Its wording becomes a named, read-only value that can take the declared arguments. This form computes a value. To ask a person or a model, use `Ask` or `Ask the model`. Question declarations need a unique wording and an `Answer with` clause.

```english
Use structured English.
A request is a kind of thing.
There is a request called Request One.

Who reviews a request for an amount (number)?
  Answer with text.
  The answer is "approved".

Say whoever reviews Request One for 25.
```

A question is asked in the words it was written with: `Who has the say over a lost thing (find)?` is asked as `whoever has the say over Glove`. A value it takes follows a linking word (section 3).

#### Checks, examples, and explicit failure

`Require` states what must be true before an action proceeds. If the requirement fails, the action stops with a readable reason. `Expect` checks a condition when the program runs. A failed expectation stops the program, even inside a `Try:`. `Example "<name>":` defines a named scenario. Each scenario starts from a fresh world and uses the same program definitions. `program.test_examples()` reports whether each expectation held. These examples check selected cases. They do not prove a rule for every possible input.

`On return:` checks an action's exit state, including an early `Stop.` or `The answer is ...`, also in a sentence after a comma. In a verb that gives a value, `the result` in the block is what the verb answers. It stands above every sentence that leaves the verb. Expectations can compare values with the state at entry, such as requiring a value to be unchanged or increased by an amount. `Finish with:` applies a short list of updates together. Each update uses the values from the start of the block. `Expect` and `Leave` check the resulting state. The block cannot contain nested control flow or another early exit.

```english
Use structured English.
Let total be 0.
To increment:
  Add 1 to total.

Example "One increment":
  Increment.
  Let observed be total.
  Expect observed to be 1.
Example "Fresh state":
  Let observed be total.
  Expect observed to be 0.

A ledger has a balance (number).
There is a ledger called Central whose balance is 5.
To credit a ledger by an amount (number):
  Require the amount to be more than 0.
  On return:
    Expect the ledger's balance to have increased by the amount.
  Change only the ledger.
  Add the amount to the ledger's balance.
Credit Central by 2.
```

`Change only <thing-or-kind>.` limits which stored properties an action can write. A kind means its declared fields. A named thing means that instance. The compiler includes changes from called actions and triggered reactions. `Directly change only` leaves reaction effects out of the check. The compiler checks both forms across reachable action effects. The longer form is `This verb changes only ...`.

A failure carries a reason. Use `Fail because "...".` to stop an action, or `value or else fail because "..."` when a value may be missing. `Try:` can catch recoverable failures. Privacy checks prevent confidential values from appearing in failure text.

#### Saved continuations

`Pause and save the rest in <property>.` saves the remaining steps of an action. A later action can continue them with `Resume <value>.` The owner needs a property of type `continuation, if any`. The owner may be a named thing or a role of the action, such as `the job's plan`; each thing then keeps its own saved steps, and they cannot be copied to another thing when values were saved with them. Clear it before resuming when the saved action should run only once. Values computed before the pause are saved with that run. A pause must be at the top level of an action, outside an `If` or loop. The continuation lives in memory. It does not persist across process restarts.

```english
Use structured English.
A category is one of first or second.
A counter has an amount (number), a category (category), and a pending action (continuation, if any).
A counter starts with an amount of 0, a category of first, and a pending action of nothing.
There is a counter called Main.

To update a category (category):
  Let the previous amount be Main's amount.
  Say "paused".
  Pause and save the rest in Main's pending action.
  Set Main's amount to the previous amount + 5.
  Set Main's category to category.

To continue the counter:
  Let the pending step be Main's pending action.
  Set Main's pending action to nothing.
  If the pending step is nothing:
    Stop.
  Resume the pending step.

Update second.
Continue the counter.
```

#### Projects and the executable boundary

Section 9.6, `What belongs to the project?` and `Reading a structured program`, describes manifests, glossaries, arguments, resources, imports, permissions, and commands. Manifests set application details and compile-time inputs. Chapters hold actions and business rules. Settings and command-line arguments are separate from mutable world state. File access follows the declared grants. `Deny network access.` blocks the language's web operations. Native libraries and the host process remain outside the proof checker.

```text
project.english
Project Reports.
Version 1.0.0.
Requires EnglishScript 1.13.0 or later.
The main program is Main.
The author is text, initially "Ada".
The maximum is 5.
The rates come from "data/rates.json".
Allow reading the data folder.
Deny network access.
```

Run it with `python -m englishscript run . --author Sam`. The front end reads the manifest, then compiles and runs the selected entry. `check`, `outline`, and `prove` inspect the main program. `test` uses a declared test program. `build` packages declared chapters and resources into a portable source archive. The destination still needs EnglishScript and its declared native libraries.

#### AI-assisted work and proof boundaries in versions 1.14–1.19

The version numbers below say when each form was added during development. They are not release numbers.

**Recognize (1.14)** asks a judge to score a closed set of labels. Confidence and margin thresholds can make the result `nothing`. The optional likelihood is the top score. With a 65% threshold and no margin, a score of 64% leaves the label absent and 65% qualifies. The guarantee covers this decision. Whether the judge is right remains an empirical question. Evaluation warns about uncalibrated or unverified scores. A certificate records the distinction.

```englishscript-ai
A sentiment is one of positive, neutral or negative.
Let note be "The parcel arrived late, and the charge was wrong.".
Recognize the sentiment of note with at least 65% confidence and a margin of at least 10% and let mood be the result and let certainty (percent) be the likelihood.
Say "{mood}: {certainty}".
```

For this example, the test judge returns `positive: 80%`, `neutral: 10%`, and `negative: 10%`. The program says `positive: 80%`. If no label meets both thresholds, `mood` is `nothing`. `Recognize all applicable topics` can return several labels. It uses a confidence threshold but does not accept a margin or return one likelihood.

**Extract (1.15)** asks a model to fill a typed record and attach evidence to each field. `passage` must be copied exactly from the source. `start` and `end` count characters from 1 and include both ends. For example, the quoted passage `March 13, 2026` supports the date `2026-03-13`. An impossible date or a different day fails the check. After three unsuccessful attempts the program raises a recoverable extraction problem. A grounded quotation identifies a source. It cannot tell you whether the source is true.

```englishscript-ai
An invoice info is a record with:
  an invoice code (text).
  an amount (USD).
  a due date (date).
Let raw be "Invoice #INV-42 for $250.00 due 2026-05-01.".
Extract an invoice info from raw and let found be the result.
Say "{found's amount's value}|{found's amount's passage}|{found's amount's start}|{found's amount's end}".
```

The test model returns `$250` with `$250.00` as its passage at offsets 21 through 27. The program says `$250|$250.00|21|27`. A present field carries sealed `provenance` with an `origin` and both offsets. The origin is `sha256:` followed by the SHA-256 digest of the full source text encoded as UTF-8. It identifies the text without authenticating its author. An absent field has `nothing` for its value and evidence. A private source cannot be extracted, and a private extracted field cannot be sent to another model.

**Role views (1.16)** create a typed record that contains only the fields named in the view. A field omitted from the view is not available through that value. A view can't show a forgettable field or one worked out from it. A view may show a private field, or one worked out from it, but naming a role does not release it: the field stays private inside the view, and so does the whole view when it is sent anywhere. `may never reveal its <property>` refuses a view that shows the property or anything worked out from it. The rule holds in every view of the same name of that kind, of a broader kind and of a narrower one, since each can show one of the same things.

```englishscript
An order has a code (text), a total (money), and a private cost (money).
A customer view of an order shows:
  Its code.
  Its total.
There is an order called First whose code is "ORD-1", whose total is $80, and whose cost is $50.
Let public order be the customer view of First.
Say "{public order's code}: {public order's total}".  #> ORD-1: $80
```

This says `ORD-1: $80`. `public order's cost` is a compile error because the customer view has no such field.

```englishscript
An order has a total (money) and a confidential cost (money).
The profit of an order is its total - its cost.
An accountant view of an order shows:
  Its total.
  Its profit.
There is an order called First whose total is $80 and whose cost is $50.
Let books be the accountant view of First.
Say books's profit.  #> $30
```

The accountant sees the profit. Writing `books's profit` to a file, or asking a model about it, is refused as it would be for the order itself. `books's total` may be sent. A view controls the fields carried into its projection. Other privacy rules still apply to other values.

**Semantic filters (1.17)** check ordinary conditions before asking a judge. `Judge at most <count> <plural>.` sets a hard ceiling on the surviving items. You can omit it inside `Within an allowance of` if the judge declares a cost profile. The runtime checks that the allowance can pay for every uncached batch before sending the first request. A missing profile or insufficient allowance stops the scan. Results carry the judge's opinion. Private fields stay out of the request and cannot appear in the judged condition.

```englishscript-ai
An article has a status (text).
There is an article called A1 whose status is "published".
Let matches be all articles where:
  The article's status is "published".
  According to a judge, the article is useful with at least 80% confidence.
  Judge at most 1 articles.
Say "{the number of items in matches}".
```

For this example, the judge returns `90%` and the program says `1`. The filter result remains an opinion-bearing set. The confidence threshold guides this query. It does not prove that the article is useful.

**Hybrid sites (1.18)** are built from regular page-library source. The builder prerenders the page. If interactive routes are requested, it adds the lazy runtime needed to hydrate those routes in the browser. This is a build target rather than a new business-rule sentence form.

```englishscript-ai
Use the page library.
Title the page "Policy Guide".
There is a heading called Title whose wording is "Policy Guide".
There is a paragraph called Body whose wording is "Read the policy before proceeding.".
```

Build a static page with `python -m englishscript guide.english --build-hybrid dist`. A page with no interactive route has no browser runtime in its output. To request hydration, add `--interactive-routes /` to the build command and define an interactive control on that route. Other web build targets are `--build-static DIR` (zero-JavaScript static site), `--build-web DIR` (standalone HTML/CSS/JS app, with optional `--ai-proxy URL` for browser model calls), and `--build-app HTML` (single-HTML Pyodide app; both `--build-app` and `--build-hybrid` accept `--pyodide URL_OR_PATH`). Generated browser code is not a System 3 proof.

A built page can't keep a secret. `app.js`, a `--build-app` file and the `es-app.json` of a hybrid site with an interactive route hold the program's state or its sentences, so anyone who has one can read what the program marks private. The build still goes ahead, and names what is private and the file that holds it. What should stay on a computer of yours has to live there: say so, as in `A clerk lives on the server.`, and build with `--build-places`. The part for another place then leaves it out.

**Verified calculations and rules (1.19)** let a model propose an expression over named inputs. The compiler rejects extra variables, loops and effects. The prover checks the expression against the declared input bounds and result promise. If the prover finds a counterexample or cannot decide, the model can try again. After three failed attempts the caller receives a recoverable problem. Reusing an accepted expression checks the inputs again and requires no further model call.

A date can pass through unchanged or be compared by calendar order. A proof of date equality gives no assurance about unsupported date arithmetic. The digest binds the checked expression to its contract. It cannot establish who wrote that contract.

```englishscript-ai
Ask the model for a verified calculation (money) called loyalty cut for "tiered loyalty discount":
  Inputs:
    The subtotal (money, at least $0).
    The years (number, between 0 and 50).
  In every case, the answer is between $0 and 25% of the subtotal.

Let saved be loyalty cut with subtotal as $600 and years as 5.
Say saved.
```

For this example, the model proposes `10% of the subtotal` and the program says `$60`. To expose a result to System 3, a caller must state its own contract. The following return promise is proved only if the verified calculation's declared rule entails it.

```englishscript-ai
Ask the model for a verified calculation (money) called loyalty cut for "tiered loyalty discount":
  Inputs:
    The subtotal (money, at least $0).
    The years (number, between 0 and 50).
  In every case, the answer is between $0 and 25% of the subtotal.

To work out the capped discount (money) of a subtotal (money) with a duration (number):
  This value works only when the subtotal is at least $0 and the duration is between 0 and 50.
  By the end, the answer is at most 25% of the subtotal.
  The answer is loyalty cut with subtotal as subtotal and years as duration.
```

The test prover establishes that postcondition for this call. The proof is conditional on the written inputs and verified rule. It does not establish that the rule is the correct business policy. It also does not turn a fallible model request into a `This value never fails.` promise.

#### Summarize, rewrite and translate within limits

```englishscript-dev
EnglishScript 1.41.
Let glossary be an empty map from text to text.
Set the entry for "hello" in glossary to "hola".
Let message be "Say hello to ACME: order 1,000 ships on 2026-05-01.".

Summarize the message in at most 20 words and let brief (text) be the result.
Translate the message into "Spanish" preserving all numbers and dates using the glossary and let translated (text) be the result.
Rewrite the message in "a calm, professional tone" preserving "ACME" and let rewritten (text) be the result.

In every case, the number of items in the words of brief is at most 20.
```

A model writes the text and the program checks it. A reply that breaks a limit is sent back with the reason, up to two more times. Then the sentence fails with `a bad reply`, which `Try` can catch.

| Limit | What is checked |
| --- | --- |
| `in at most 20 words` | The number of words, split at spaces. The prover relies on this limit afterwards. |
| `preserving all numbers` | Every number and amount in the source, and no others. `1,000`, `1000` and `1.000` count as the same number, as do common number words in English and Spanish. |
| `preserving all dates` | Every date in the source, and no others. |
| `preserving "ACME" and "SKU-9"` | Each quoted term that occurs in the source, exactly as written. |
| `using the glossary` | For each glossary key in the source, its value in the result. |
| `preserving all product names using the glossary` | The glossary's spelling of each product named in the source. |

A glossary term is matched exactly, so a language that changes word endings may need a different entry. The limits say nothing about whether the text is true or keeps its meaning.

#### Make meaning review explicit for a rewrite

`Rewrite ... without changing its meaning` asks a model for a candidate rewrite and requires a configured judge. The program sends both the source and candidate for a meaning check. That check must score at least `4/5` (`80%`) or the rewrite raises a recoverable quality-goal failure. If no judge is configured, the rewrite raises a recoverable missing-judge failure instead of returning an unchecked candidate.

```englishscript-ai
EnglishScript 1.36.
Let message be "The deadline is Friday.".
Rewrite the message without changing its meaning and let rewritten (text) be the result.
Say rewritten.
```

With a model that returns `The deadline remains Friday.` and a configured judge that returns `90%`, the program says `The deadline remains Friday.`. The judge sees the source and candidate together. A score below `80%`, or a missing judge, triggers a recoverable failure that the program can handle with `Try`. The score is an empirical judgment. It is not a proof that the candidate preserves meaning.

#### How to read the new forms

| Form | Business reader sees | Compiler actually checks |
| --- | --- | --- |
| Named units and finite choices | Measures, statuses, and decision branches | Distinct types, declared values, and (when requested) exhaustive, non-overlapping cases |
| Records and tables | Named fields and rows | Field types, key uniqueness, declared row bounds, and ordinary lookup expressions |
| Derived values and direct questions | A computed fact with a business name | A typed `To work out` definition and its argument/return checks |
| `Require`, `Expect`, and `Example` | Entry conditions and review scenarios | Runtime conditions and repeatable, isolated example runs, not a universal proof |
| `Change only` | The data an action is allowed to update | Static effect analysis over calls and reactions |
| Saved continuation | Work that can resume later | A generated state value and explicit resume steps, within the current top-level pause limit |
| `project.english` | Application metadata and operating boundaries | Manifest parsing, argument validation, dependency/resource resolution, and declared file/network permissions |
| `Recognize` | A label chosen from a finite set | A judge score, optional thresholds, and an opinion-valued result |
| `Extract` | A typed answer with quoted source spans | Field types and verbatim span offsets, not the truth of the source |
| Role view | A role-specific record | The explicit projected fields and disclosure restrictions |
| Semantic filter | Records matching facts and a judged meaning | A bounded judge call and an opinion-valued collection |
| Verified calculation | A model-suggested calculation with stated rules | Candidate checking within declared constraints, with recoverable failure if unavailable or rejected |

Each construct expands into the language or a checked project declaration. Generated names are implementation details. Write and review business rules in the original structured source. A passing example shows only the case that ran. A System 3 result establishes only the proposition it names under the compiler's assumptions. Neither examples nor proofs discover requirements that were never written down.

### 18.8 Integrated examples from development milestones 1.20–1.36

This checkout accepts version headers through `EnglishScript 1.41.`. The numbered examples below document the matching development milestones. The header sets the syntax version a file requests. It does not mark a published release.

#### A public page with visual and disclosure rules

The page library checks static color contrast when a program declares a contrast requirement. The example also gives a form field a visible label and removes a panel from the page tree. Omitting a parent also omits its children. `omitted` means the element is absent from the page. It does not mean hidden with a style.

```englishscript-dev
EnglishScript 1.21.
Use the page library.
A palette called Paper has:
  Surface is "#F7F5EF".
  Ink is "#292D28".
  Accent is "#477A62".
  Accent Ink is "#FFFFFF".
  In dark mode:
    Surface is "#181C19".
    Ink is "#EDF2EC".
    Accent is "#8EC5A4".
    Accent Ink is "#132119".
Use the palette Paper.
Every look meets WCAG AA contrast.
A look called Primary Button has:
  Background is accent.
  Text color is accent ink.
Every field has a label.
There is a field called Contact whose label is "Contact email".
There is a panel called Vault.
There is a note called Secret whose panel is Vault and whose wording is "classified".
Now Vault is omitted.
```

The compiler accepts the palette in both light and dark modes. The page contains the labelled field and excludes the text `classified`. Static contrast checks do not assess whether a page is understandable or easy to use. A dynamic color such as `current` cannot be resolved statically, so it produces an accessibility warning for linting instead of a proved contrast ratio. While a page runs, each visible element is also checked with the colors it inherits from its panels; `--strict-a11y` turns accessibility warnings into errors.

A field can expect an `email` without declaring a custom pattern first:

```englishscript-dev
Use the page library.
There is a field called Contact whose label is "Email address", expecting an email.
There is a button called Submit whose label is "Subscribe".
```

The page library provides the `email` type, sets the browser's email input type, and checks addresses such as `ada@example.com`. Changing a field's `wording` from the program clears what the prover knew about its `value`.

`--describe` ends with every word the program defines: its kinds, properties, adjectives, things, values, verbs, reactions and relationships, each with the file and line where it is defined. It says what each verb and each reaction changes, through the verbs it calls too, and which reactions that can set off, one after another. A word that a chapter keeps to itself says so. `--describe --json` gives the same list as `words`. A description for a role leaves it out.

To see which operations a customer can request, run `python -m englishscript support.english --describe --role customer`. The description includes public conditions and withholds private details. `--actor` is another spelling of `--role`. Add `--format mcp-tools` for a tool description. A customer may still fail a condition when the operation runs.

The author can ask about any role with `--describe --ask "What may a customer do?"`. Other questions are `What may a customer see?`, `What may a customer not do?` and `What may each role do, see and refuse?`. The full description lists every role and every `Within an allowance of` block with the lowest cap that applies there. With `--role`, verbs the role may not use are counted but not named, and `--ask` is refused.

```englishscript-dev
EnglishScript 1.23.
A customer has a label (text) and a private pin (number).
A customer starts with a pin of 271828.
A customer view of a customer shows:
  Its label.
A customer view of a customer may never reveal its pin.
There is a customer called Ada whose label is "Ada" and whose pin is 314159.
A manager is a kind of customer.
To greet a chosen customer (customer):
  Say the chosen customer's label.
A customer may greet when the chosen customer's pin is 314159.
To inspect a customer:
  Say the customer's label.
Only a manager may inspect.
```

The MCP-tools description exposes `greet` with the customer's public label. It omits both pin values and does not list the restricted `inspect` action for a customer. Its authority note records that the private condition is withheld. The description is an audit view of declarations, not proof that every call path obeys the intended policy.

#### Teaching examples and held-out checks

The concept block separates the explanation a judge sees from examples reserved for checking it. The evaluator keeps held-out cases out of the question it sends. The evaluation result is a score on those supplied cases. It is not evidence about every message the program may receive.

```englishscript-dev
EnglishScript 1.22.
A message has a body (text).
A message is frustrated according to a judge:
  It means "dissatisfaction caused by an unresolved delay".
  Examples:
    "I called three times.".
  Counterexamples:
    "Thanks for the update.".
  Borderline examples:
    "I hope this is resolved soon.".
  Test cases:
    "Still waiting for two weeks." is yes.
    "Can you share the tracking number?" is no.
```

Evaluate this chapter with `python -m englishscript support.english --eval --model replay:answers.jsonl --json`. The two test cases are scored separately from the teaching examples. A passing score records how the configured judge handled this small suite. It does not prove the concept definition is complete. `--certificate` and `--describe` list taught concepts; add `--eval-results report.json` to include the held-out results and failure kinds from `--eval --json`, marked stale whenever the concept or its test cases have changed since that report.

If you have verified that the material is public and synthetic, `python -m englishscript support.english --concept-package support.json --public-synthetic` exports the definitions and cases to a new file. The exporter checks for common identifiers and credentials. A passing screen cannot establish anonymity. The package includes fingerprints to detect edits.

Use `--eval --replace-model OLD NEW --public-synthetic` with two configured model names to compare them on those held-out cases. The candidate must avoid quality and cost regressions and keep measured 95th-percentile latency below 200 milliseconds. Costs come from configured prices. The report describes this run and leaves deployment to the caller.

#### Assess an anchored scale

An anchored scale tells the judge what the endpoints and middle point mean. `Assess` combines the returned scores with those anchors to produce an expected rating. The result remains an opinion from the judge.

```englishscript-dev
EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
Let ticket be "Production database is down.".
Assess ticket on the urgency scale and let score be the result.
Say score.
```

With scores `0: 20%`, `50: 30%`, and `100: 50%`, the program says `65`. System 3 can prove that the result stays within the declared scale bounds. It cannot prove that the judge's score describes the ticket correctly.

If no judge is connected, a scale assessment normally stops with `No model is listening`. A program can explicitly opt into a plain-text model fallback. The model must return a JSON integer within the scale bounds; decimals, booleans, objects, extra words and out-of-range numbers are rejected as a bad reply. A connected judge always takes priority, even when the fallback is written.

```englishscript-dev
EnglishScript 1.26.
An urgency scale is a scale from 0 to 100 where:
  0 means "no rush".
  50 means "needs attention today".
  100 means "immediate emergency".
Let ticket be "The production database is down.".
Assess ticket on the urgency scale using the plain text model only when no judge is connected and let score be the result.
Say score.
```

With no judge and a model reply of `73`, this says `73`. The exact opt-in phrase is required; the fallback does not silently change who is asked. It cannot send a private subject to the model. A transcript can replay the fallback result without making another model call. The accepted integer is still a model opinion, not a verified description of the ticket. `tests/test_scale_fallback.py` checks the input boundary, listener priority, privacy refusal and replay.

#### Keep exact values, approximate values, and units distinct

Ordinary decimal arithmetic remains exact. Functions such as square root return a `real`, which is an approximation. Convert it back to an exact number only with explicit rounding. Math symbols are available from header 1.25 onward. English comparison and logic words remain available.

```englishscript-dev
EnglishScript 1.25.
Let exact total be 0.1 + 0.2.
Let approximate root be the square root of 2.
Let rounded root (number) be approximate root rounded to 4 decimal places.
If 1 ≤ 2 ∧ 3 ≠ 4:
  Say "{exact total} | {approximate root} | {rounded root}".
```

This says `0.3 | 1.4142135623730951 | 1.4142`. A `real` cannot be compared for exact equality or assigned to an exact number without rounding. The square root of a perfect square that is written out, such as `the square root of 9` or `√(1/4)`, is an exact number.

Money or a percentage can be multiplied or divided by a `real`, but the result is only an approximate amount until it is rounded. Anywhere else it is refused, and the message shows the rounding to write.

```englishscript-standalone
EnglishScript 1.41.
To charge for a level (number):
  Let chance be the sigmoid of the level.
  Let fee (money) be ($50 * chance) rounded to the nearest $0.05.
  In every case, chance is more than 0.
  In every case, fee is at most $50.
  Say fee.
Charge for 3.                              #> $47.65
```

The prover works with a range for every approximate value. It rounds the lower end down and the upper end up, so what it proves is also true of the rounded calculation. The sigmoid lies between 0 and 1, the exponential is more than 0, a square root is at least 0, and a sine or cosine lies between -1 and 1. When the input is limited, so is the sigmoid, exponential, logarithm or square root of it. Sums, differences, products, quotients and rounding carry their ranges along. If the range straddles the limit in a promise, the answer is `unknown`.

A comprehension has an English form and a math form with the same meaning. The math form needs header 1.25 or later.

```englishscript-standalone
EnglishScript 1.25.
A customer has a balance (money).
There is a customer called Ada whose balance is $1,200.
There is a customer called Ben whose balance is $40.
Let scores be a list of 1, 2, 2 and 3.

Let doubled be the set of score * 2 for each score in scores.
Let squares be the total of score * score for each score in scores where score is more than 1.
For example, the number of items in doubled is 3.
For example, squares is 17.

Let doubled again be {x * 2 for x ∈ scores}.
Let squares again be Σ (x * x for x ∈ scores | x > 1).
Let growth be ∏ (x + 1 for x ∈ scores).
Let eligible be {c ∈ customers | c.balance ≥ $1,000}.
For example, doubled again is doubled.
For example, squares again is squares.
For example, growth is 72.
For example, the number of items in eligible is 1.
```

Curly brackets make a set and square brackets make a list. `sum (...)` and `product (...)` can replace `Σ` and `∏`. The prover knows that a filtered result is no longer than its source, and that every item in it met the condition. It stops relying on a condition when a property that the condition read may have changed. `tests/test_comprehensions.py` and `tests/test_each_value.py` check both forms.

An equation is a short way to write a worked-out value. It needs header 1.25 or later and starts at the left margin.

```englishscript-standalone
EnglishScript 1.25.
f: ℚ → ℚ.
f(x) = x² + 3x - 5.
area(w, h) = w * h.

sigmoid: ℝ → (0, 1).
sigmoid(x) = 1 / (1 + e⁻ˣ).

Say f(10).                                   #> 125
Say "A 3 by 4 room has {area(3, 4)} tiles."  #> A 3 by 4 room has 12 tiles.
Say sigmoid(0).                              #> 0.5
```

- `f(x) = x² + 3x - 5.` means `To work out the f (number) of an x (number):` with that answer. An equation takes up to four values. `f(10)` can stand wherever a value can, and `the f of 10` means the same.
- Powers are raised characters or `^`, as in `x³`, `e⁻ˣ` and `2^(n + 1)`. `√` is the square root. A number touching a name or a bracket multiplies it, as in `3x` and `2(x + 1)`. Raised powers and `√` also work in ordinary sentences.
- `e`, `exp`, `ln`, `sin`, `cos`, `tan`, `sigmoid`, `√` and any power that is not written as a whole number give an approximate `real`. Everything else stays exact.
- The line with `→` is optional. It names the numbers that go in and come out: `ℚ`, `ℝ`, `ℤ`, `ℕ`, `ℕ₀`, or an interval such as `[0, 1]` or `(0, 1)`. A value outside them is an error when the program runs. Two inputs are written `ℚ × ℚ → ℚ`.
- `x(y + 1)` is refused when `x` is a number, because it looks like a call. Write `x * (y + 1)`.

A value that depends on cases is written as a table, one row for each case. "Guard a numeric calculation with ordered cases" below describes how the rows are checked.

```englishscript-standalone
EnglishScript 1.25.
An order has a total (money).
The shipping cost of an order is:
  $0 when its total ≥ $50.
  $5 otherwise.
There is an order called First whose total is $60.
Say the shipping cost of First.   #> $0
```

Physical units keep unlike quantities separate. Compound units use exact scale factors and simplify to base units.

```englishscript-dev
EnglishScript 1.27.
A metre is a unit of length.
A kilometre is 1,000 metres.
A second is a unit of time.
An hour is 3,600 seconds.
A speed is length per time.
Let pace (speed) be 5 kilometres per hour.
Say pace.
```

The stored speed is exactly `25/18` metres per second, and `Say pace.` writes `25/18`: a measure is never rounded for you. One that four decimal places hold is written as a plain number is, such as `2,500` or `7.3`. Adding distance to time is refused. To show a value in a particular compound unit, write `shown in` and the unit. This converts only the displayed value. `in` without `shown` gives the converted number without a unit label.

```englishscript-dev
EnglishScript 1.27.
A metre is a unit of length.
A kilometre is 1,000 metres.
A second is a unit of time.
An hour is 3,600 seconds.
A speed is length per time.
Let pace (speed) be 5 kilometres per hour.
Say pace shown in kilometres per hour.
```

The output is `5 kilometres per hour`. The conversion uses exact unit factors. It checks dimensions and conversion arithmetic, not whether this is the most useful unit for a reader.

Measured values can be added up, averaged, compared and clamped like money. `square` and `cubic` go before a unit. An amount of money `per` unit is a rate, and `shown per <unit>` says it as money:

```englishscript-standalone
A metre is a unit of length.
A kilometre is 1,000 metres.
A wage is money per time.
Let legs be a list of 500 metres and 2 kilometres.
Say the total of legs shown in kilometres.            #> 2.5 kilometres
Say (the larger of 500 metres and 2 kilometres) in metres.   #> 2,000
Say (3 metres * 4 metres) shown in square metres.     #> 12 square metres
Let pay (wage) be $20 per hour.
Say pay * 3 hours.                                    #> $60
Say pay shown per hour.                               #> $20 per hour
```

An **affine unit** names an absolute point on a scale with an offset, such as Celsius relative to Kelvin. Conversion applies both scale and zero point, and negative coordinates are allowed. This language does not define arithmetic on absolute points: they cannot be added, subtracted, multiplied, divided, negated as values, or used in products or powers. An interval may have negative endpoints; they are converted into the same base coordinate system:

```englishscript-dev
EnglishScript 1.35.
A kelvin is an affine unit of temperature.
A degree Celsius (plural degrees Celsius) is 1 kelvin with zero at 273.15 kelvins.
Let reading ([-10 degrees Celsius, 0 degrees Celsius)) be 263.15 kelvins.
```

The stored base-coordinate value is `263.15` kelvins, which is `-10 degrees Celsius`. Interval endpoints include or exclude their boundaries according to `[`/`]` and `(`/`)`. `tests/test_offset_units.py` and `tests/test_unit_domains.py` check conversions, proof typing, negative coordinates and rejected point arithmetic.

#### Write policy tiers and let the checker find conflicts

A closed policy has explicit priority. `Refuse when` rules run first. `However` rules override the ordinary conditions. `Normally` supplies exactly one default answer. The compiler checks overlapping same-tier rules and rules that can never run. Uncertainty in those checks fails closed.

```englishscript-dev
EnglishScript 1.28.
An expense has an amount (USD).
Policy for the approval needed (yes or no) of an expense:
  Refuse when the expense's amount is more than $100 because "The limit is $100.".
  However, if the expense's amount is more than $50, the answer is yes.
  If the expense's amount is less than $10, the answer is no.
  Normally, the answer is no.
There is an expense called Purchase whose amount is $75.
Let verdict be the approval needed of Purchase.
Explain verdict.
In every case, verdict is yes.
```

For this $75 purchase, the explanation says that the mandatory exception on line 5 applied and that the refusal on line 4 did not. The prover checks the answer against the same rules. A purchase above $100 causes a recoverable refusal, and `the problem` is then the reason on line 4. Choosing the limit remains a business decision.

#### Compare an imagined outcome with a real change

`Imagine` runs a counterfactual against a copy of the world. Its changes and new things are discarded when the block ends. `Adapt` makes a separate value using an explicit rule. It does not apply the imagined changes to live state.

```englishscript-dev
EnglishScript 1.29.
An account has a balance (USD).
A budget plan is a record with a spend (USD).
There is an account called Alice whose balance is $100.
Imagine ideal (budget plan):
  Subtract $40 from Alice's balance.
  The answer is a budget plan whose spend is Alice's balance.
Adapt ideal to reality using (a budget plan whose spend is the smaller of ideal's spend and $30)
  and let actual be the result.
Say "Preview {ideal's spend}; allowed plan {actual's spend}; live balance {Alice's balance}".
```

The values are `$60`, `$30`, and `$100`. Imagined values cannot be stored into real state. Nor can they decide a real wait: how long `Wait`, `Every ... until`, `Try within`, `Try while` or `after ... of stillness` waits, or whether it happens at all. Nor can they decide whether a later change happens: after a sentence that may fail because of an imagined value, such as `Let share be 1 / guess.` or a verb with `If guess is 2: Fail ...` in it, the rest of the run may not change anything real. `Adapt` the value first, or put the sentence in a `Try:` whose `If that fails:` deals with it. A division under a check that rules zero out, such as `If guess is more than 0:`, can't fail, so it stops nothing. The check no longer counts after a wait, a loop, a verb or a change that could alter what was checked. A variable that held an imagined value stays imagined after a `Set` that may not have run, such as one in an `If`, a verb or a reaction. Counterfactual blocks refuse unmocked external effects. An adaptation records the chosen projection. It is not a proof that the real world now has that value.

With `where:`, the program finds the closest numbers that meet the real constraints:

```englishscript-standalone
EnglishScript 1.41.
A shop has a budget (USD).
There is a shop called Main whose budget is $100.
Imagine ideal (USD):
  The answer is $130.
Adapt ideal to reality and let actual be the result where:
  actual is at most Main's budget.
Say actual.
#> $100
```

This works for a number, or for a record of numbers and text, with linear constraints. Text is copied as it is. A record with a choice or a yes-or-no field needs `using`, because numbers can't show that an imagined approval is real. If nothing fits, the program raises a recoverable problem.

#### Weigh likely outcomes before choosing

`Imagine <what> over <n> days:` states what a choice costs today, what each later event costs or contributes, and how likely each combination of events is. `Let <name> be the forecast.` names it, as `and let <name> be the result` names what a verb gives. `Call the forecast <name>.` is accepted too, and in the other sentences of this kind: `Let <name> be the recommendation.` in a `Compare`, `Let <name> be the result.` and `Let <name> be the conflicts.` in an agreement.

```englishscript-standalone
Use structured English.
Imagine declining the upgrade over 90 days:
  Spend $0 today.
  Within 7 days, each contact costs $5.
  Within 90 days, a return contributes $50.
  Consider these outcomes:
    40% return without a contact.
    20% return with one contact.
    20% have one contact without a return.
    20% have neither.
  Let standard service be the forecast.
Imagine granting the upgrade over 90 days:
  Spend $8 today.
  Within 7 days, each contact costs $5.
  Within 90 days, a return contributes $50.
  Consider these outcomes:
    70% return without a contact.
    10% return with one contact.
    10% have one contact without a return.
    10% have neither.
  Let express service be the forecast.
Say the expected contribution of standard service.
Say the expected contribution of express service.
Say the worst contribution of express service.
Say the loss chance of express service.
Compare standard service and express service over 90 days:
  Spend at most $8 today.
  Prefer the largest expected contribution.
  When tied, prefer the smallest cost today.
  If still tied, ask for review.
  Let the preferred service be the recommendation.
Say the choice of the preferred service or else "review".
#> $28
#> $31
#> -$13
#> 20%
#> express service
```

- A forecast has these properties: `expected contribution`, `worst contribution`, `best contribution`, `loss chance`, `cost today`, `later contribution`, `later cost`, `breakdown` (text), `gap` (text, if any) and `workings` (the same facts as JSON text). `Say <forecast>.` shows the breakdown.
- A row of the table is a chance and what happens: `have`, then events with counts (`a`, `one`, `two`, `2`, `no`), joined by `with`, `and` or commas, `without a <event>`, or `neither` or `nothing`. `on day 60` places an event, which must fall inside its window. Every event needs its `Within` sentence; one that costs nothing still has one, such as `each refund costs $0`.
- The chances total exactly 100%. Nothing is scaled up to fill a gap, and two marginal rates are never multiplied into a joint table: write the joint table.
- A chance or an amount may be `if any`, such as an estimate's `chance` or `mean`. When one is missing the forecast is incomplete: `gap` says why and its totals are `nothing`.
- A table has at most 64 rows. A total that comes to a fraction of a cent is a recoverable problem.
- The result is imagined, so it takes `Adapt` to act on it. A forecast changes nothing, spends no allowance and reaches nothing outside.

`Compare <forecast> and <forecast> over <n> days:` chooses between forecasts over the same days in the same currency. Its `choice` is the winner's name, or `nothing` when none may be chosen; `reason` shows each option and why any was left out.

- `Prefer the largest expected contribution.` (or `net contribution`) says what counts, and `When tied, prefer the smallest cost today.` breaks a tie. `greatest` and `lower` are accepted too.
- `Require every outcome to have a <event>.` or `to have no <event>.` rules an option out if any outcome with a chance above 0 breaks it, however good its average.
- `Spend at most <money> today.` rules out options that cost more, whatever they are expected to earn later.
- An incomplete forecast makes the whole answer `nothing`, since its value isn't known.
- What may not decide a remedy, such as a tone, is said with `A <kind>'s <property> may never depend on <thing>.`, which refuses the program before it runs.

To see where the choice turns, write the chances with a percentage and vary it:

```englishscript-standalone
Use structured English.
Let the express return rate be 80%.
Imagine declining the upgrade over 90 days:
  Spend $0 today.
  Within 90 days, a return contributes $50.
  Consider these outcomes:
    60% have a return.
    40% have nothing.
  Let standard service be the forecast.
Imagine granting the upgrade over 90 days:
  Spend $8 today.
  Within 90 days, a return contributes $50.
  Consider these outcomes:
    the express return rate have a return.
    (100% - the express return rate) have nothing.
  Let express service be the forecast.
Compare standard service and express service over 90 days:
  Prefer the largest expected contribution.
  When tied, prefer the smallest cost today.
  Let the preferred service be the recommendation.
Explain when the choice of the preferred service changes as the express return rate varies from 60% to 90%, and let the turning point (text) be the explanation.
Say the turning point.
#> The choice turns at 76% of the express return rate: standard service below it and express service above it. At exactly 76% the best are worth $30 and the choice is standard service; the lower side includes equality. Only the chances written with it vary; everything else is held as stated.
```

The turning point is exact: chances may use the varied percentage only with `+` and `-`, amounts may not use it, and the table must still total 100%. Anything else is reported as not worked out, apart from the recommendation itself.

#### Challenge actions with repeatable attacks

The challenge tool checks promises, runs seeded action sequences, and reports counterexamples that it actually executed. It distinguishes a proved-immune promise from one that merely survived the sampled sequences.

```englishscript-dev
EnglishScript 1.30.
A box has a size (number).
A box's size is never less than 0.
There is a box called B1 whose size is 0.
To resize a box to a size (number):
  Set the box's size to the size.
```

Run `python -m englishscript guard.english --challenge --runs 10 --max-depth 3 --seed 1 --json`. In the feature test, the generated counterexample is `Resize box #1 to -1.` and the violated promise is reported. A verified exploit makes the command exit with status 1. A finite run that finds no attack is not a proof of immunity. The challenge sandbox also suppresses file writes during generation and execution. Rules and promises that are proved are listed as proved immune, apart from those that only survived the runs. Calls that break `works only when` are not attacks. With `--actor`, only verbs that actor may use are tried. A verb that never waits runs without interruption, so two workers switch between calls, never inside one.

Add `--write-case attack.jsonl` to keep an attack, and run it again later with `--challenge --replay-case attack.jsonl`. The command exits with status 1 while the attack still works and 0 once every rule holds. Add `--red-team --model SPEC` to ask a model for additional candidate attacks, which are verified by running them like any other case.

#### Find the best plan under stated limits

`Find` makes decision variables visible by name. State their domains, the limits and the objective. For a search with several variables, write `If none exists:` to handle an infeasible problem. You can omit that branch when every number in the search is written in the program and the compiler finds a solution before the program runs. The found values are then never `nothing`. A search that depends on a variable or a role still needs the branch.

```englishscript-dev
EnglishScript 1.31.
Find whole numbers x and y at least 0 where:
  3 * x + 2 * y is at most 120.
  2 * x + 4 * y is at most 160.
Maximize 50 * x + 40 * y.
If none exists:
  Fail because "No feasible production plan.".
In every case, 3 * x + 2 * y is at most 120.
In every case, 2 * x + 4 * y is at most 160.
Say "x = {x}, y = {y}".
```

The exact solution is `x = 20, y = 30`. The solver can handle the supported linear constraints and objectives. It refuses nonlinear expressions such as multiplying two unknown decision values. A mathematically valid optimum only meets the model that was written.

A limit or a goal can use a count, such as `n is at least the number of open firms.` The things are counted once, when the search starts. A count that reads a value being found, such as `the number of firms whose size is more than n`, is worked out again for each candidate, so every value in that limit or goal needs a whole-number range or a list of choices. Over a continuous range, or in a weighted goal, it is refused.

#### Limits that hold only sometimes

Inside `Find ... where:`, `When <condition>:` holds the limits under it only where the condition is true. Every other limit still applies. A plan that includes a courtesy credit must fit the ordinary limit, but any plan may use the emergency limit.

```englishscript-standalone
Let ordinary limit be $7.
Let emergency limit be $12.
Find a shipment (whole number between 0 and 1) and a credit (whole number between 0 and 1) where:
  $8 * shipment + $5 * credit is at most emergency limit.
  When credit is 1:
    $8 * shipment + $5 * credit is at most ordinary limit.
Maximize 14 * shipment + 4 * credit.
If none exists:
  Fail because "No affordable plan.".
Say "Shipments: {shipment}, credits: {credit}".  #> Shipments: 1, credits: 0
```

The limits work in one direction. Meeting the ordinary limit does not make the plan include a credit. A van takes ten crates, or only six when it also carries the lift.

```englishscript-standalone
Find a crate count (whole number between 0 and 10) and a lift count (whole number between 0 and 1) where:
  When lift count is 1:
    crate count is at most 6.
Maximize crate count + 3 * lift count.
Say "Crates: {crate count}, lifts: {lift count}".  #> Crates: 10, lifts: 0
```

- The condition can use the values being found, or only values that are already known. It must be linear and change nothing, like any other limit.
- `When` can hold `For each` and another `When`, and can stand inside either, or inside a priority that must hold. It can't hold `are all different`.
- When a limit uses a continuous range, such as a `number between 0 and 10`, the condition must say that a whole number is at the lowest or highest end of its range, such as `When lift count is 1:` above. The limit must be linear, and its values must have a lowest and a highest value.
- The answer is checked against each `When` as written. The run's record of the search says, for each `When`, whether it applied.

This `When` belongs to `Find`. It is not a reaction. That is `Whenever` (section 9.5).

#### Name hard limits and weighted priorities

Inside a `Find` block, name hard limits with `Priority <name> (must hold):` and goals with `Priority <name> (weighted):`. All hard limits apply before any weighted goal, regardless of their position. Weighted priorities are considered in their written order: a later priority cannot worsen the best score of an earlier one. Names must be distinct.

Both loads count boxes.

```englishscript-standalone
Find an urgent load (whole number between 0 and 10) and a regular load (whole number between 0 and 10) where:
  Priority van capacity (must hold):
    urgent load + regular load is at most 10.
  Priority service (weighted):
    Maximize urgent load (weight 2).
    Maximize regular load (weight 1).
If none exists:
  Fail because "No delivery plan.".
Say urgent load.   #> 10
Say regular load.  #> 0
```

Each weighted goal needs a positive weight. Within a tier, the solver finds each goal's minimum and maximum over the feasible plans remaining after earlier tiers, scales its favorable direction from 0 to 1, and combines the scores in proportion to their weights using exact arithmetic. A goal with no range contributes zero. After all tiers, ties are broken by minimizing decision values in alphabetical name order. The supported weighted form uses bounded numeric decision values and linear goals; unsupported forms are refused. If no plan meets the hard limits, `If none exists` handles it. A search limit or an unbounded search is reported as a problem rather than a solution.

#### Ask for the smallest proposed changes

`Wish for changes:` names stored values that may be proposed and the conditions the proposals must satisfy. The solver minimizes the sum of each absolute change multiplied by its positive weight. A larger weight makes a change more expensive. The names after `Propose` hold the proposed values; the original variables and properties are not changed.

```englishscript-standalone
Let budget be $4.
Wish for changes:
  Propose planned budget for budget with weight 1.
  Require planned budget is at least $7.
Say planned budget.  #> $7
Say budget.          #> $4
```

List proposals before requirements. Values in a wish can have different units. A weight sets the cost of one unit of change in that proposal. A dollar and a minute can each have a cost, but you cannot add a dollar to a minute. Each requirement must be a closed linear condition with compatible types. It can read a stored property, such as `Require planned budget is at most Acme's budget.`, as a limit in `Find` can. It can use a count, such as `the number of open firms`, unless the count depends on a value that the wish proposes or proposes to change. Exact numbers, money, percentages and time are supported. Plain percentages can exceed 100% or be negative. Bounded whole-number refinements retain their bounds and integrality. Other refinements and optional values are refused. Each stored value can appear in only one proposal, including through aliases.

An impossible wish raises a recoverable problem that `Try` can handle. The solver checks whether removing each requirement would resolve the conflict. If the search runs out of time or checks, the report can include extra requirements. A proposal leaves the original value alone. Each later write needs its usual permissions.

#### Put a ceiling on model spending

`Within an allowance` reserves a worst-case amount before the listener runs. A metered provider can return validated usage so the program refunds the unused reserve. If the provider does not supply a supported cost profile, the call is refused before it runs. An unmetered reply keeps the full reserve charged. A named allowance applies during this program run. It does not renew monthly or persist as a balance across runs.

```englishscript-dev
EnglishScript 1.32.
An allowance called Run AI has a limit of $0.05.
Within an allowance of $0.02 from Run AI:
  Ask the model "Review" and let response (text) be the reply.
  Say response.
If Run AI's remaining allowance is $0.0498:
  Say "The measured cost was charged".
```

With a test listener that reports 10 input tokens and 10 output tokens under its declared metering profile, the reply is `ok` and the remaining allowance is `$0.0498`. The recorded external spend survives a later `Try` rollback. The allowance enforces the declared ceiling against reported usage. It does not prove that the provider's billing statement matches its report.

#### When a charge is given back

`This verb spends <money>.` declares a charge. Each use takes it from the active allowance and from the delegated limit of an `Authorize ... up to` sentence.

- A simulated run (`Suppose:`, `Imagine`, `Look ahead`, `Consider these possibilities:`, a replay, or the run a trial compares against) never touches the real allowance. It is still limited by what remains, so it can't afford what reality couldn't. The possibility that is carried out is charged.
- A charge is given back when the work it paid for is put back, by `Undo` or by a failed `Try`, or thrown away: by a strand that loses or fails a race, a winner whose changes would break a rule, a worker given up, or a program that ends while the work is still held.
- If the verb also does something outside the program that can't be undone, such as asking a model, a failed `Try` keeps its charge. `Undo` gives it back only after the verb's compensation has run.
- Money really spent outside, such as reported model usage, is never given back.
- Anyone can read what remains of an allowance, and can see which later charge fails. So a charge or a limit can't come from private data, a charging verb can't be called because of it, and a `Try:` whose failing depends on it can't charge. A private limit is allowed only on a block that calls no verb and asks nothing that costs money, since nothing then shows what the limit was.

```englishscript-standalone
A till has a sum (money).
There is a till called Main whose sum is $100.
To buy a total (money):
  This verb spends the total.
  Subtract the total from Main's sum.
Within an allowance of $50:
  Suppose:
    Buy $40.
  Try:
    Buy $40.
    Fail because "The card was declined.".
  If that fails:
    Say the problem.                      #> The card was declined.
  Do as a step called "first":
    Buy $40.
  Undo "first".
  Buy $50.
Say Main's sum.                           #> $50
```

State the ceiling as a claim, and `--prove` checks it. Handle the case where a call does not fit with `Try`.

```englishscript-dev
An allowance called Monthly AI has a limit of $500.
Try:
  Within an allowance of $0.02 from Monthly AI:
    Ask the model "Review" and let response (text) be the reply.
    Say response.
If that fails because of an exhausted allowance:
  Say "This one needs a person.".
In every case, total spending from Monthly AI never exceeds $500.
```

The claim holds under one named assumption, `provider limits`: every model provider stays within its declared token limits and prices. The report and the certificate list it, and `--strict-guarantees` refuses it. `Monthly AI's remaining allowance` is always between $0 and the limit, with no assumption. `never exceeds` belongs to `In every case`; in a condition write `is at most`.

#### What the integrated checks establish

| Milestone | Checked result | Limit of the result |
| --- | --- | --- |
| 1.20–1.21 | Static contrast, required labels, page omission, and private-data boundaries | No complete accessibility audit or browser confidentiality guarantee |
| 1.22–1.23 | Held-out judge scores and redacted interface descriptions | No universal concept definition or approval of unchecked behavior |
| 1.24–1.27 | Exact arithmetic, explicit approximation, anchored judge bounds, and dimensional compatibility | Approximate values and human choice of units still need review |
| 1.28–1.31 | Policy conflicts, executed counterexamples, and exact optimization under stated constraints | No proof that the policy or mathematical model captures the true requirement |
| 1.32 | Worst-case reservation and checked usage within an allowance | Provider-reported usage is still an external input |
| 1.35 | Exact number domains and interval bounds | A declared type or range does not establish that the business chose the right bounds |
| 1.36 | Two-order comparison and independent per-item score ranking | The result records a judge's opinion, not a proof of quality or ordering |

#### Distinguish a report from verified evidence

In `Ask "What is your ID?" and let claim (self-reported evidence of text) be the reply.`, the variable `claim` holds what the person told you. Copying it or returning it from a helper supplies no additional evidence. Neither does storing it in a property, an adjective or a thing's name, or deciding by it whether to store something there. A helper called only because the claim matched cannot use that match to establish a verified identity. The same holds when the claim decides whether a sentence in a `Try:` fails: what `If that fails:` does, what comes after that sentence in the block, and what is put back all tell what was claimed. Opinions and imagined values are followed the same way. A format check can confirm how an ID is written. It cannot confirm whose ID it is.

#### Keep a customer notice to the decision

A notice that fits the word limit can still say the opposite of the decision, or say money was sent when it was only recommended. Sentences you already have keep the two together. [`examples/refund_notice.english`](../examples/refund_notice.english) shows all of them:

- **The model picks, and does not write.** Make the openings a set of choices, ask for a reply of that kind, and write the words for each choice yourself. A reply that is not one of them is a problem, so a `Try:` sets the opening to use instead.
- **The statement comes from the decision.** Work it out with `Depending on` its status, and head the block with `The answer depends only on ...`, naming the fields it may use.
- **A wording that needs a value asks for one.** Give the sent wording its own worked-out value with a role such as `with a reference (text)`. A reference that may be nothing is then refused until it is checked. Written straight into a text, it would read `nothing`.
- **Opinions stay out.** `A refund's status may never depend on an unconfirmed opinion.` and the same sentence about the amount, the reference and the notice's statement refuse any sentence that would let a model or a judge supply them.
- **Private values stay out.** A private property can't be written into a public one, and a page can't show it. A page writes text as text, so markup in a value is not carried out.
- **One version of the decision.** Work the statement out where you use it, not with `Keep`: a kept property changes at the end of the turn, so a verb that changes the decision can't read the new words from it (section 9.5). Before sending a prepared notice, check that its statement `is` what would be worked out now.

The compiler checks which values reach the statement and who may see them. It does not check that the words you wrote are true. `--decision <verb>` lists the values a verb reads, with a digest of the source.

#### Ask for a decision and read it later

The project can name a local store with `The decision store is "state/approvals".` The host supplies a workflow ID, signing key, actor identities and authentication. Use a distinct key for each request. Retrying the program with the same key finds the original request. Using it twice in one run is an error. Keep the directory private and out of version control. The log records prompts and replies in plain text.

```englishscript-dev
Use the decisions library.
Let the request id be the current approval request id.
If the request id is "":
  Request approval for "Laptop purchase" from "manager" with "Approve this purchase?" within 3 days as "purchase-review-2026".
Otherwise:
  Take the decision for the request id.
  Let the decision be the recorded decision for the request id.
  If the decision is not nothing:
    Say the decision.
```

After authenticating the response, the host runs the same compiled program again with `program.run(session=store.session(workflow_id, request_id))`. The store checks the main source and its imported chapters. `Take` reserves an available answer for this run. The answer can be read repeatedly. When the program succeeds, it consumes that answer. If the run fails, another run can try again. Each run starts at the beginning. Other external effects may repeat on retry.

Requests survive a `Try` rollback. Both requesting and taking a decision access files. A helper around either action carries the same effects. A library can declare them once in `LIBRARY_EFFECTS`, keyed by `verbs` or `values` and the source name. The `effects` list names the operations and `reads_external` records whether the value depends on outside state.

A host can pass `session=store.resumable_session(workflow_id)` to `run` or `run_async`. Write `Wait for the decision on the request id.` after requesting approval. A later process replays saved inputs and continues when the answer is available. Replay rejects operations such as reading a file, asking a model or starting a timer before the program runs. The host records output after delivery. A crash between delivery and recording can repeat that output.

End the sentence with `and let <name> be the decision` to have the answer at hand. It is `approved`, `rejected` or `timed out`, and the linter names a case that was forgotten.

```englishscript-dev
Use the decisions library.
A purchase has a cost (money).
There is a purchase called Laptop whose cost is $900.
To approve a purchase (purchase) by a manager (text):
  Request approval for "{the purchase's name} for {the purchase's cost}" from the manager with "Approve this purchase?" within 3 days as "review of {the purchase's name}".
  Wait for the decision on the current approval request id and let the outcome be the decision.
  Depending on the outcome:
    For approved:
      Say "Buying {the purchase's name}.".
    For rejected:
      Say "Purchase declined.".
    For timed out:
      Say "Referred to the regional manager.".
Approve Laptop by "manager".
```

The program ends while it waits, and nothing has to stay running for three days. Only the person the host has signed in as the manager can answer. A waiting run belongs to the program it started with, so running a changed program for it is refused. `tests/test_decision_outcome.py` shows this from the request to the answer.

#### Match typed web paths with `At` routes

The page library can match a path to a route. A route parameter declares its type in the path. Here, the order route accepts a whole-number identifier. Other paths use the explicit fallback. Route patterns with overlapping path shapes are rejected so one request cannot select two routes.

```englishscript-dev
EnglishScript 1.36.
Use the page library.
There is a heading called Page whose wording is "Start".
At "/orders/{order id (whole number)}":
  Set Page's wording to "Order {order id}".
  Title the page "Order {order id}".
At any other path:
  Set Page's wording to "Missing".
  Title the page "Page not found".
```

A view shown only by guarded routes is left out of the page unless a guard holds, so `The Admin View panel is provably omitted unless admin is yes.` can be proved. A link to the current path is marked as current. `--lint` reports links, `Go to` sentences and changed targets whose path matches no route.

The page shows `Order 42` at `/orders/42` and `Missing` at `/orders/not-a-number`. To restrict a route, write `At "/admin", when administrator is yes:`. A delayed mount checks both the original path and the current permission. The next page synchronization removes mounted content if permission has been revoked, even if the URL stayed the same. A server must check access independently.

#### Constrain values with exact domains and intervals

The 1.35 header adds exact domains for natural, integer, rational, and bounded values. A declaration checks the initial value and each later assignment. Square-bracket intervals include their endpoints. Parentheses exclude the adjacent endpoint. These refinements are checked at runtime where a value can change.

```englishscript-dev
EnglishScript 1.35.
A probability belongs to [0, 1].
Let positive count (ℕ) be 2.
Let signed adjustment (ℤ) be -3.
Let share (probability) be 3 / 4.
Say "{positive count}, {signed adjustment}, {share}".
```

The output is `2, -3, 0.75`. `ℕ` excludes zero. Use `ℕ₀` when zero is allowed.

A property can belong to a domain too. It is then a rule about every thing of the kind, checked at each change and used by the prover. One unit after the interval covers both endpoints, and `°` reads as `degrees`.

```englishscript-dev
EnglishScript 1.41.
A quantity is ℕ₀.
A customer has a balance (money).
A customer's balance belongs to [$0, ∞).
There is a customer called Ann whose balance is $5.
A kelvin is an affine unit of temperature.
A degree Celsius (plural degrees Celsius) is 1 kelvin with zero at 273.15 kelvins.
A warmth belongs to [-273.15, ∞) in Celsius.
Let heat (warmth) be 20 degrees Celsius.
```

Money is exact and `ℝ` is approximate, so `A customer's balance belongs to ℝ≥0.` is refused and the message suggests `[$0, ∞)`. These declarations check membership in the named domains. They do not infer a range from surrounding business rules.

#### Interpret uncertain date wording explicitly

An exact date string can be read directly without calling a model. `Interpret` is an explicit fallback for wording the exact date reader cannot parse. It returns either a date or nothing, and marks a nonempty model result as inferred. This makes the extra judgment visible in the source and lets later rules distinguish an inferred date from an exact read or a user-confirmed date.

```englishscript-dev
EnglishScript 1.36.
Let raw be "the Thursday after Memorial Day".
Let chosen (date, if any) be nothing.
Interpret raw as a date using a model and set chosen to the result.
If chosen was inferred:
  Say "inferred".
```

With the test model returning `"2026-05-28"`, the output is `inferred`, and the model is called once with the original wording. If the model cannot return a date, `chosen` remains nothing and is not marked inferred. This tests tagging and optional-value behavior. It does not verify that the model interpreted the phrase correctly. Confirm the date with a person when the decision requires it.

The whole order can be written as one chain. The exact reader comes first, the model runs only when it fails, and a person is asked last:

```englishscript-dev
Let the description be "next Thursday".
First, read the description as a date.
If that fails:
  Interpret the description as a date using a model.
If the date remains unknown:
  Ask the user "Which date did you mean?" and let the date (date) be the reply.
If the date was inferred:
  Confirm the date with the user.
```

The value is named after its type. Add `and let the day be the result` to choose another name. Both blocks are optional.

Ask how a value was obtained with `was parsed` (or `was read directly`), `was inferred`, `was confirmed`, `was derived`, and their `was not` forms. A reply to `Ask the model` was inferred. The origin follows a value into a verb, out of its answer, into text and through a worked-out value. Anything made from an inferred value was inferred. A confirmation belongs to the variable the person was shown: a verb given that value sees that it was not inferred, but not that it was confirmed. A reply typed by a person has no origin of its own. A property of a thing, and an item of a list, do not keep one.

`--prove` follows origins, so a verb can refuse a guess:

```englishscript-dev
To book a day (text):
  This verb works only when the day was not inferred.
  Say "booked {the day}".
Ask the model "Which day?" and let chosen (text) be the reply.
Confirm chosen with the user.
If chosen was confirmed:
  Book chosen.
```

Without the last `If`, the program is refused, because the person may say no.

#### Compare two candidates and rank a list

`Compare` asks a judge to assess two values against a stated criterion. The system sends both candidate orders and combines the returned preference scores for the original first value. An exact tie abstains, even when no margin was requested. `Rank` asks for a separate score for each item against the criterion, then sorts by those scores and returns the original values. It does not compare every pair. Both need a judge connected at run time. A declared allowance can refuse a call before it reaches the provider.

```englishscript-dev
EnglishScript 1.36.
Compare "Short clear reply." and "Long vague reply."
  by "clarity and directness"
  and let winner be the result and let certainty be the likelihood.
Say "{winner}: {certainty}".
```

With the test judge returning `80%` preference for the first item in both presentation orders, the output is `Short clear reply.: 80%`. With conflicting order-sensitive scores, the two results are averaged. An exact 50/50 result leaves `winner` as `nothing`. A requested margin can also leave it as `nothing` when the evidence does not separate the choices enough.

```englishscript-dev
EnglishScript 1.36.
Compare "A" and "B" by "clarity" and let winner be the result.
If winner is nothing:
  Say "Send for review".
Otherwise:
  Say winner.
```

When both presentation orders return a 50/50 tie, this says `Send for review` even without a requested margin.

```englishscript-dev
EnglishScript 1.36.
Let drafts be a list of "Draft A", "Draft B" and "Draft C".
Rank drafts by "clarity and directness" and let ordered be the result.
```

`Rank the articles by "relevance" and let ordered be the result.` ranks every thing of a kind. A thing is sent to the judge with its properties, as `Judge ... about` does.

```englishscript-dev
EnglishScript 1.41.
An invoice has a body (text).
A purchase order has a body (text).
There is an invoice called Bill whose body is "Ten chairs".
There is a purchase order called Request whose body is "Nine chairs".
Judge whether Bill contradicts Request and let discrepancy risk (percent) be the chance.
Say discrepancy risk.
```

`Judge whether` puts one verb between two values and gives the chance that it is true. Compare numbers yourself, as in `If Bill's total is not Request's total:`, and leave the wording to the judge.

The test judge scores `Draft A` and `Draft C` equally above `Draft B`. Ties keep their original order, giving `Draft A, Draft C, Draft B`. Ranking keeps every input position exactly once, including duplicates. It sends one scoring request per item for lists of 2 through 250 items. Shorter lists return without a call. Longer lists fail before any item is sent. System 3 can prove equal length and membership in both directions. It leaves the winner unknown because the judge decides the order.

#### Limit a group of model calls

```englishscript-dev
Quick consideration is a thinking profile with:
  at most 2 model calls.
  at most 100 generated tokens.
  within 1.5 seconds.
  effort low.
With quick consideration:
  Ask the model "Summarize the delivery delay." and let response (text) be the reply.
  Say response.
```

Each block starts a fresh budget. A nested call counts against every active profile. The listener must declare a maximum reply size and report actual usage. The program refuses a call if the largest possible reply would exceed the remaining budget. `within` is a positive time limit for the whole block; the call is refused before dispatch if the deadline has passed, and a reply that arrives after it is refused too. The program stops waiting at the deadline, even for a listener that is still working. That listener cannot be stopped from outside, so it may finish in the background, and its reply is dropped. `--questions` asks what should happen when a timed block is not inside `Try:`. A nested profile shares the outer deadline, and the lowest active effort setting is sent to the provider. Time and effort are optional: if omitted, there is no profile time limit and effort defaults to `medium`. Each may be declared at most once. `tests/test_profile_limits.py` checks expired calls, late replies, nested limits and provider-context isolation.

#### Read a record from a message

```englishscript-dev
A complaint is a record with:
  a customer issue (text).
  an urgency (percent).
It is understood from a message (text), grounded in its passages, where:
  its urgency must be between 20% and 80%.
  it should faithfully represent the message (at least 85%).
Let message be "The delivery is late. Urgency is 70%.".
Understand message as a complaint and let extracted be the result.
Say extracted's customer issue's value.
In every case, extracted's urgency's value is at most 80%.
```

`It is understood from` gives the rules of the record described just before. `A complaint is understood from` does the same anywhere later. `Understand` uses the same source text for extraction and assessment. Each extracted value needs a supporting passage.

A `must` rule is a condition checked exactly. It can compare a property with fixed values, with other properties or with arithmetic on them, as in `its total must be its net + its tax.` It can also use `contain`, `start with`, `end with`, `match` and `not be`. When a reply breaks a rule, the model is told which one and asked again, up to three times in all. After that the problem is `a must rule`. A property named in a rule has to be found, unless the rule says `its affected order, if any, must ...`. Such a property needs no check for nothing afterwards, and the prover knows every rule that names no `if any` property.

A `should` rule is the judge's opinion. The certificate lists `Understand`, `Extract`, `Interpret`, `Summarize`, `Rewrite`, and `Translate` under Empirical Properties. The finished record was inferred, and so is anything made from it.

Records read from JSON or a model can also hold pattern fields:

```englishscript-standalone
A ticket code looks like "#", and 3 digits.
A ticket is a record with a code (ticket code).
Let raw be the json of (a ticket whose code is "#104").
Let parsed be raw from json as ticket or else fail because "bad json".
Say parsed's code.   #> #104
```

#### Compare meanings and sort by more than one property

Use a judge when the relation is a matter of interpretation. The question and threshold are visible at the decision.

```englishscript-dev
If according to a judge, "replace the seal" resembles "repair the gasket" with at least 80% confidence:
  Say "Review these requests together."
```

In a standalone `If` or `Otherwise if`, choose `resembles`, `means the same as`, `discusses`, `is relevant to`, `contradicts`, `satisfies the intention of` or `is preferable to … by …`. Preference checks both presentation orders. When comparisons of the same items follow one another, a batch judge gets their questions in one request; an item that changes in between is judged again. An identical cached question about the same literal texts can reuse its confidence. A proof about a threshold says nothing about whether two texts are equal. A judgment cannot establish verified evidence.

To use several sort keys, name them in priority order. Each key has its own direction.

```englishscript-dev
A supplier has a cost (number) and a rating (number).
There is a supplier called Alpha whose cost is 2 and whose rating is 5.
There is a supplier called Beta whose cost is 1 and whose rating is 8.
There is a supplier called Gamma whose cost is 1 and whose rating is 6.
Let candidates be a list of Alpha, Gamma and Beta.
Let results be candidates in order of cost ascending then rating descending.
For each supplier in results:
  Say the supplier's name.
```

Beta and Gamma cost the same, so the higher rating puts Beta first. Alpha comes last. With several keys, things that tie on every key stay in the order they were created, so the order of the source list cannot change the result. Records have no creation order and keep their list order. Use stored fields for this form. Sorting by a recorded judge score makes no further judge calls and the resulting order still depends on an opinion. A missing key sorts last in ascending order and first in descending order.

A condition can check an order. The prover knows that ordering a list keeps its length and members, and that the result is in the order asked for. It stops relying on that order once a property it read may have changed.

```englishscript-standalone
A supplier has a cost (number) and a rating (number).
There is a supplier called Alpha whose cost is 3 and whose rating is 9.
There is a supplier called Beta whose cost is 1 and whose rating is 8.
Let candidates be a list of Alpha and Beta.
Let results be candidates in order of cost ascending then rating descending.
In every case, the number of items in results is 2.
In every case, results is in order of cost.
```

#### Ask what a program leaves open

`python -m englishscript loan.english --questions` lists, without a model, what the program does not say: a judge's chance compared with one cutoff and no middle band, a judge, model or web request with no fallback, a verb that changes things with no `may` rule in a program that uses them, a choice property that is set without saying which moves are allowed, money that may go below zero or a divisor that may be zero, a lookup or `Find` with nothing to do when it finds nothing, and a kind with confidential properties near a model without `depends only on`. A condition around the sum, one before it that leaves first, or a `works only when` answers the money and divisor questions. `--critic --model SPEC` also asks a model for questions about the subject itself. Its questions are advice. They change nothing in the program.

#### Ask why a line exists and what it holds back

A promise, a rule or a `may` sentence can end with its reason and with the recorded answers of the incident behind it.

```englishscript-dev
A refund has an amount (number) and an approval count (number).
There is a refund called Claim whose amount is 900 and whose approval count is 1.
Let the payout be 0.
Ask the model "Should this refund be paid?" and let advice (text) be the reply.
If Claim's approval count is less than 2:
  Set advice to "no".
If advice is "yes":
  Set the payout to Claim's amount.
In every case, the payout is 0 because "One approver paid out a large refund." [verified by "incident.jsonl"].
Say "Paid {the payout}.".
```

`--why LINE` prints the reason, the commit that last changed the line, and how the incident and the examples went in the version before that commit. A line without a recorded reason says so. `--what-if-removed LINE` takes the line, or the block it opens, out of a copy in memory. It lists the promises that stop holding, the limits that are lifted (who may use a verb, with what, and what it may reach), a value for which a worked-out value now answers differently, and what each recorded incident does with and without the lines. Here, removing the check of the approval count reports `Paid 0.` with the lines and `Paid 900.` without them. No file is changed.

A replay asks nobody and writes nothing. A program that contacts the web, uses files, reads the clock or loads a library is not replayed, and the report says why. A replay stops after 100,000 sentences. Versions that use chapters are not compared with the past, because the chapters may have changed too.

#### Keep a purpose beside the promises that can be checked

```englishscript-dev
To increment a count (number), giving (number):
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  On success, the answer is the count + 1.
  The answer is the count + 1.
The purpose of increment is "Count the next arrival.".
```

The purpose explains why a person wants this calculation. The postcondition says exactly what it must return. A person still decides whether counting by one meets the stated purpose.

A purpose can also be written without quotes, and a file can say what success requires and what must never happen. These lists may come before or after the verb.

```englishscript-standalone
A stage is one of waiting, reserved or paid.
An order has a total (number), a charge (number) and a stage (stage).

The purpose of check out is to complete a valid purchase.

A successful check out of an order requires:
  the order's stage is paid.
  the order's charge is the order's total.
  a person should check that the receipt is easy to read.

Check out of an order must never:
  the order's charge is more than the order's total.
  use the network.
  sell unavailable stock.

To check out an order:
  This verb changes only the order's charge and the order's stage.
  Set the order's charge to the order's total.
  Set the order's stage to paid.

There is an order called Lunch whose total is 12 and whose charge is 0 and whose stage is waiting.
Check out Lunch.
Say Lunch's charge.
#> 12
```

Each requirement is an exact condition and becomes an `On success` promise. A condition under `must never` has to be false when the verb succeeds and when it fails; a state that comes and goes in between is not checked. `fail`, `use the network`, `contact the web`, `ask a judge`, `ask a model`, `write files` and `change anything` become the promises of those names. Any other forbidden action, such as `sell unavailable stock`, is a note for a person, and so is a requirement that starts with `a person should check that`. The certificate lists these notes under Empirical Properties and `--questions` asks who checks them. They are never shown as proved. A condition that cannot be read is an error, not a note.

A verb or worked-out value whose steps are not written yet says `Implement this to satisfy its purpose.` The program is refused when it is run, tested or built, and `--prove` answers that it cannot tell. The goals of a verb taught in more than one shape are refused, and the lists belong in the file that teaches the verb.

**Two people can work at once.** They agree on the heading, the promises and the purpose, in a chapter:

```text
To work out the freight (money) for a weight (number):
  This value works only when the weight is at least 0.
  This value never fails.
  By the end, the answer is at least $0.
  Implement this to satisfy its purpose.

The purpose of the freight is to quote a delivery charge.
```

- **One writes what uses it** and runs `python -m englishscript main.english --check --partial`, or `python -m englishscript check PROJECT --partial`. The report names each unwritten step with its file, line, roles, what it gives, its promises and everything that uses it, directly or through another. Each result is one of: holds on its own; holds only if the unwritten steps keep their promises; can't be settled from those promises; or does not hold. `--json` gives the same report as data.
- **The other writes the steps.** Put them in `body.english`, indented like the line they replace, and run `python -m englishscript --synthesize freight.english --target freight --candidate body.english`. Only the steps are replaced, so the heading and promises stay as agreed. A body that gives another sort of value, breaks a promise, adds an effect the promises rule out, adds a promise or assumption, or is still unwritten is refused. Other unwritten steps may stay open. `--write` puts an accepted body into the chapter.
- **Then prove it all** with `python -m englishscript main.english --prove`. When nothing is left unwritten and every check holds, `--check --partial` says it is complete.

`--check --partial` ends with status 0 when everything is written and holds, 3 when nothing is wrong but something is unwritten, and 1 when a check fails or can't be settled. An unwritten verb may change what its `This verb changes only ...` sentence lists, and anything at all if it has no such sentence. A caller can't promise to change only certain things while it calls a verb of the second sort. A caller's promise about effects, such as `This verb produces no external effects.`, can't be told yet while nothing under an unwritten verb's heading rules the effect out. A certificate lists whatever rests on an unwritten step as conditional.

Save the counter example as `counter.english`. Put `  The answer is 1 + the count.` in `body.english` with the same indentation as the original body. Run `python -m englishscript --synthesize counter.english --target increment --candidate body.english`. The checker accepts the reversed addition and rejects a body that adds two or always fails. Both files stay unchanged. Add `--write` to put a body that passes into the file, for you to review before you commit it.

To ask a configured model for a replacement, use `--model SPEC` in place of `--candidate body.english`. The request includes the purpose, signature, written contracts and formatting instructions. Review those sentences before sharing them with a provider. The current body and other verbs stay out of the request. A rejected body goes back with the reasons, up to three tries in all. The command prints a proposal only after the retained proof obligations hold. It never runs the proposed body, and only `--write` changes the file.

A target must be a single verb in the entry file with a body or the sentence that stands in for one, a success promise, a promise of no failure and explicit limits on changes and external effects. The development checker refuses proposals that add assumptions or rewrite the contracts. It checks the written promises. It cannot determine whether the author omitted a requirement.

To trace an existing decision without a provider, run `python -m englishscript apps/maintenance/desk.english --decision assess`. The HTML view starts with the numbered steps, then shows the $200 boundary and the later calls skipped when the estimate exceeds it. If another sentence tests the same limit, it is listed too. It lists the checks in the order they run, says when an earlier step can change what a later check reads, and shows the values, rules, reactions and failures involved. It links to the visible source, declared purpose and available proof results. Anything the page can't show to be public is replaced by a note that it is private. Recompile after changing a chapter. The view withholds stale proof results and reports when it has no evidence.

#### Follow a chain of facts

```englishscript-dev
A finite relation named reports from text to text has facts:
  "Maya" and "Lin".
  "Lin" and "Rin".
  A rule says reports(employee, manager) when reports(employee, middle) and reports(middle, manager).
If the reports relation contains ("Maya", "Rin"):
  Say "Maya reports to Rin through Lin."
```

The rule adds indirect reporting relationships until it finds no new pairs. This form uses local, two-column facts and literal queries over text and numbers. Each variable must be bound by a positive premise before a negative premise can use it. A cycle through negation is refused. Exceeding a work limit raises a problem. A missing pair is meaningful only within the supplied facts and rules.

#### Ask several perspectives to review one proposal

Give the panel a threshold and keep the decision and vote counts in separate variables. Two people who approve a change are enough to carry it. If each person chooses a different answer, there is no decision.

```englishscript-dev
An approval is one of approve, reject or defer.
A review panel has perspectives:
  "financial advisor".
  "customer advocate".
  "operations manager".
Let the proposal be "Extend the support desk hours."
Assess the proposal with the review panel requiring at least 2 of 3 in agreement
  and let decision (approval, if any) be the consensus
  and let totals (map from approval to number) be the vote counts.
In every case, if the entry for approve in totals or else 0 is at least 2, decision is approve.
```

The map includes every choice, even those with zero votes. An abstention adds no vote. Add `and let votes (list of text) be the breakdown` to see each perspective’s response. The decision is `nothing` when no choice reaches the threshold. All three outputs carry the status of an opinion.

The proof checks how the program counts votes. It says nothing about the quality or independence of the judgments. Ask for vote counts to make a consensus rule available to the prover. It can follow individual outcomes through 1,024 combinations. For larger panels it checks the possible vote totals, including any allowed abstentions. A count alone cannot reconstruct an individual vote.

By default, one judge supplies all three perspectives. To request a particular provider, write `"customer advocate" using "second reader".` in the declaration. The host gives `program.run` or `program.run_async` a `panel_providers` dictionary keyed by the exact alias. Each `PanelJudgeBinding` receives a perspective request and returns a declared choice, a distribution over the choices or `None` to abstain. A missing binding stops the assessment before any provider call. An explicitly scoped mock takes precedence. In an `Example`, `The second reader replies:` lists that judge's own replies, written as for `The judge replies:`; `Nothing.` is an abstention. Once one named judge has a list, a call to another without one fails the example. With only `The judge replies:`, that list answers for every perspective. The certificate reports the aliases the program asks for. It cannot establish who answered at runtime.

#### Check rules over a finite request lifecycle

These examples use the `1.36` syntax header. A `Once` rule checks whether a forbidden state is reachable after the trigger. A `Check` asks whether every permitted path from the named starting state reaches one of the goal states within the given number of state changes.

```englishscript-dev
EnglishScript 1.36.
A request status is one of draft, submitted, shipped, or cancelled.
A request status begins as draft.
A request status may move from draft to submitted.
A request status may move from submitted to shipped.
A request status may move from draft to cancelled.
A request is a kind of thing.
A request has a status (request status).
Once a request is shipped, it may never become cancelled.
```

The rule holds for this graph. If the permitted transition from `draft` to `cancelled` is changed to a transition from `shipped` to `cancelled`, the checker reports that path as a counterexample. The check covers every transition in the declared finite lifecycle. It cannot cover transitions missing from the declaration.

```englishscript-dev
EnglishScript 1.36.
A request status is one of submitted, assigned, or escalated.
A request status begins as submitted.
A request status may move from submitted to assigned.
A request status may move from submitted to escalated.
A request is a kind of thing.
A request has a status (request status).
Check the request lifecycle for up to 1 state change:
  Start from submitted.
  Reach assigned or escalated.
```

This check holds because both allowed next states meet the goal in one change. If a goal is reachable only after more changes than the limit, the result is `unknown`; the tool does not call that a failure. A reachable repeating cycle or a path that stops before the goal disproves the claim. These checks reason over the stated lifecycle graph and its finite bound. They do not prove real-world timing or behavior outside that model.

### 18.9 More checked development-branch forms: 1.37–1.41

These are development-checkout examples, not claims about a published release. Each example below has been compiled or exercised by the named public test suite. The proof boundary matters: a passing sample is evidence for that sample; a symbolic result covers only the supported fragment and stated assumptions.

#### Compare a new chapter with its predecessor (1.37)

`Compared with` checks a named pure worked-out value in a project-local earlier chapter. It aligns argument roles by name position and type, then checks the stated relation over the old input domain. The earlier chapter's preconditions remain in force; a new precondition that rejects an input the old version accepted is itself a change.

```englishscript-dev
EnglishScript 1.37.
Compared with "pricing_v1.english":
  For every order (USD),
    the new discount of the order is at least the previous discount of the order.

To work out the discount (USD) of an order (USD):
  This value works only when the order is at least $0.
  The answer is 15% of the order.
```

With `pricing_v1.english` defining a 10% discount for every nonnegative order, the compatibility promise holds symbolically. A 5% replacement produces a counterexample. The focused tests cover both outcomes. The separate `--diff OLD NEW` command accepts `--baseline-pin SHA256` (requiring `OLD` and its imported chapters to match that AST pin) and `--samples SAMPLES` (default 500) for seeded empirical comparison when symbolic comparison is unsupported, labeling those results empirical; a finite sample cannot prove equivalence. For an exact comparison, the report gives one example from every region of the inputs where the answers differ, such as `when price is $101: $10.1 → $15.15`, and says when the new answer is never higher or never lower. Worked-out values are compared, and so are verbs that only give a value back. Verbs that change things are skipped, and unsupported calculations are not promoted to universal proofs. Properties that a kind gained, lost or gave another type are listed. A promise that the new version no longer writes is checked on its new steps, so the report says whether it still holds. The public `--diff` behavior is covered by `tests/test_cli_integration.py` and `tests/test_sa_1_37_e12.py`.

#### Say what a change may alter, and check the new version against it

A change file says what may differ between two versions. It uses the program's own names.

```text
Change how to work out the refund:
  If the customer's membership is at least 3, the answer is the old answer + 5% of the purchase.
  Keep everything else the same.
  In particular:
    The answer is at most the purchase.
    The answer is at least the old answer.
    A person should check that the new rate is on the price list.
The example "the refund for Ann from $100 is $50" no longer applies.
```

```bash
python -m englishscript --diff old.english new.english --baseline-pin sha256:... --change change.english
```

`the answer` is what the new version gives, and `the old answer` is what the earlier one gives for the same inputs. The value's own name could mean either, so `the refund` is refused there. A sentence that uses another value whose answers may change too is not settled. For a verb, write `Change how to <verb>:`. A condition under the heading says where a difference is allowed and what has to hold there. `If ..., ...` allows it only in those cases. Everywhere else the answer has to be the old answer, whether or not `Keep everything else the same.` is written. What follows `In particular:` is also required and allows nothing. The last sentence retires an old example that the change contradicts, by its words or by the title of its `Example "...":` block. A sentence that isn't an exact condition is a note for a person and allows nothing.

Every other sentence of the program has to stay the same, in the same order. New examples are allowed, both `For example` and `Example "...":`, and so is a new worked-out value that only the changed one uses. Each example is run in the new version, the old ones too, and one that doesn't hold is refused. Removing or rewording a promise, a rule, a permission, a privacy marking or an example is refused, even when the new steps still keep it. Putting them in another order is refused too, because the first one that doesn't hold is the one a failure names. So is refusing or accepting other inputs than before.

The report lists each requirement with how it was established: `proved`, `checked statically`, `tested on N samples`, a counterexample that was run through both versions, `needs a person` or `unestablished`. Samples are not proof, so a requirement that was only sampled leaves the change unaccepted. The results of a verb that changes things can't be compared yet, so new steps for one are not accepted either. If a sentence in the change file can't be checked, the report suggests up to three sentences that can. A rule that names a recorded incident is listed with it.

| Exit status | Meaning |
| --- | --- |
| 0 | The change is accepted. |
| 1 | It is rejected, or a file could not be read. |
| 3 | Something is not settled. |
| 4 | Only a person's check is missing. |

With status 4, the report gives a code. When a person has checked the points it lists, run the command again with `--accept CODE`. Any later change to a file makes the code out of date. The code doesn't say who checked. Add `--json` for a tool. The pin is required; without it the command says what the pin of the earlier version is now.

A program can also limit whoever maintains it:

```englishscript-standalone
To work out the discount (USD) of a price (USD):
  This value works only when the price is at least $0.
  By the end, the answer is at most 40% of the price.
  The answer is 10% of the price.

An assistant maintaining checkout may:
  change how to work out the discount.
  add examples.
It may never:
  remove an existing promise.
  weaken an existing requirement.
  introduce a new external service.

Say the discount of $50.
#> $5
```

The lists are read only from the earlier version, so a new version can't loosen them for itself. What isn't listed under `may` isn't allowed. The word after `maintaining` is a label, and the lists cover the whole program. Add `--maintaining checkout` to refuse an earlier version that has no such list. `change who may <verb>` can also be forbidden. A sentence that can't be checked allows nothing under `may`, and is a note for a person under `may never`.

Without `--change`, `--diff` ends by saying whether the versions are equivalent, changed or not settled, and lists what it did not compare. They are equivalent when they are identical apart from comments and spacing, or when everything in them was proved to give the same results. Sentences in another order are reported and not called equivalent. Samples are not enough for that, and a verb that changes things is not compared. The exit status is 0 only when they are equivalent.

When they aren't equivalent, both programs are also run, as `--test` runs them: no input, no model, a simulated clock, the same seed, and nothing outside the program is changed. A difference in what they say, in how they end, or in what their things and variables hold at the end makes the answer `changed`, and the first of it is shown. No difference in one run proves nothing about other inputs, so the answer is then `not settled`, and the report says that a run showed none. If a program can't be run, the report says why. A program with private information is only said to differ or not.

#### Check two changes before they are merged

Two changes can each keep every promise and still break one together. Suppose one file gives premium customers 20% off, another gives 30% off in a sale, and the final price must stay at least 60% of the price:

```bash
python -m englishscript check-merge base/shop.english left/shop.english right/shop.english --baseline-pin sha256:...
```

```text
These changes conflict.

Broken only when both changes are in (1):
  By the end, the answer is at least 60% of the price.
    These changes disagree when the customer's membership is "premium", the price is $100 and the season is "winter sale".
      Base:       $100
      Left only:  $80
      Right only: $70
      Both:       $56
```

The report also names the sentence each side changed. A promise that was already broken in the base, or that one change breaks alone, has its own heading. With three files, the command combines the text itself, in a temporary folder. If the text has been merged already, give the result as a fourth file. The promises and rules of the base still count when the merged version drops or changes them.

Where both changes reach one answer and break nothing, a person has to decide whether the combined answer is right. Where both reach the steps of a verb or a reaction, the report says that a conflict can't be ruled out. Something seen while the program ran is marked `observed`, which is not a proof. The exit statuses are the same as for `--change`, and `--json` and `--accept` work the same way. No file and no Git state is changed, so an automatic check can run it on three checkouts. Only the base is pinned: the command can't tell whether the two sides really started from it. `tests/fixtures/merge` holds this example.

#### Find the first thing two versions did differently

The end of a run can hide what happened on the way, such as a notice that was sent before its cause was undone. Record a run of each version, then compare them:

```bash
python -m englishscript record-run old.english old.json
python -m englishscript record-run new.english new.json
python -m englishscript compare-runs old.json new.json --explain
```

```text
The first difference:
  The new run said "Launch notice for Freight.".
    new.english, line 14: Say "Launch notice for {the shipment}.".
    in a reaction, because Freight became staged: new.english, line 13: Whenever a shipment becomes staged:
    set off by new.english, line 17: Now Freight is staged.
  The old run didn't.
  The old run never carried out that sentence.
  It can't be taken back.

At the end, everything shown is the same in both runs.
```

A record holds every change, message, question to a model, and failed attempt, in order. The comparison says whether a difference lasts to the end, is gone before the end, or can't be taken back. Differences from the same sentence are counted together, and `--json` lists every case. `--explain` shows where each group came from.

This compares one run of each version. It says nothing about other inputs, so use `--diff` for what holds in every case. The exit status is 0 when nothing differed, 1 when something did or a file could not be read, and 3 when the runs can't be fully compared, because one was cut short or they were given different seeds or answers. `--limit N` sets how many sentences are recorded, and `--model replay:FILE` gives recorded answers of a model. A program that uses files, the web, the clock or a library can't be recorded, nor one that rewrites its own verbs.

Private values are replaced with `(private)`. In a program that has any, the numbers and quoted words in its sentences are left out too, and so is every message that isn't written out in full. The record still shows which sentences ran, which can depend on something private.

#### Keep exact ranges and shared dependencies (1.38)

`Let renovation be $8,000 to $12,000.` creates an exact interval; anywhere else, write `from <low> to <high>`. An `always` comparison makes a universal claim; `could` asks whether a supported possibility exists. If two expressions share the same interval source, affine reasoning can preserve that dependency.

```englishscript-dev
EnglishScript 1.38.
Let renovation be from $8,000 to $12,000.
Let furniture be from $2,000 to $3,000.
Let budget be $16,000.
Let remaining be budget - renovation - furniture.

In every case, remaining is always more than $0.
If remaining could be less than $2,000:
  Say "Request firmer quotes.".
```

The exact enclosure is `$1,000` to `$6,000`; the positivity claim holds and the branch runs. Subtracting one interval variable from itself gives exactly zero, while two independently declared intervals with identical endpoints are not assumed to be the same value. Reversed bounds and division by a range containing zero are refused. Two ranges can be multiplied or divided, and a claim is proved when the ends settle it. Other nonlinear claims remain `unknown`, rather than being inferred from a conservative enclosure.

A model can reply with a range: `Ask the model "What will the roof cost?" and let estimate (interval of money) be the reply.` It is asked for two amounts with `to` between them. Nothing is known about the ends until the program checks them, as in `If estimate is always at most $15,000:`. Inside that `If`, the prover relies on the check. `tests/test_intervals.py` and `tests/test_uncertain_ranges.py` cover these cases.

#### Let a judge order search, while exact search decides (1.39)

Guidance may reorder candidate branches in a bounded exact `Find` search. It cannot supply a candidate, remove a candidate, or decide the optimum. The call cap is a positive compile-time whole number no greater than 200.

```englishscript-dev
EnglishScript 1.39.
Find x, y ∈ ℕ₀ where:
  x + y ≤ 6.
Maximize 3x + 2y.
Guided by a judge estimating "which next value has more promise",
  using at most 2 judge calls.
If none exists:
  Fail because "No solution.".
Say "{x}, {y}.".
```

`--certificate` and `--describe` list each guided search: its solutions are checked exactly, and the judge's part is marked empirical because it changes only the order of the search.

The exact optimum is `6, 0` whether the judge's advice is valid, malformed, or unavailable. Guidance is skipped if no judge is configured. Protected state cannot be sent as guidance. Tests in `tests/test_search_order.py` exercise reordered search, malformed advice, privacy refusals, and the async fallback; they do not establish that guidance improves speed.

#### Pin the root authority chapter (1.40)

A program may import one constitution first and pin it to a canonical source digest. The imported file starts with `This chapter is a constitution.`. Its pin is checked before the program uses other chapters. A constitution must pin every chapter it uses, as in `Use the guard chapter (pinned "sha256:...").`, because a change to one of them would change its laws. The error for a missing pin gives the pin to write. The laws in those chapters count as part of the constitution.

```text
This chapter is a constitution.
To purchase:
  Stop.
Nobody may purchase.
```

The main program uses the digest computed for that exact canonical chapter:

```englishscript-dev
EnglishScript 1.40.
Use the constitution chapter as the constitution pinned to "<canonical-sha256>".
```

The test computes the pin with `englishscript._constitution.canonical_sha256`, writes the root chapter into the project folder, and imports it as the first chapter. Changed content, authority added outside the pinned root, and unruled writes or external effects are refused in the tested paths. See `tests/test_constitution.py`.

To change a constitution, compare the old and new files first:

```bash
python -m englishscript --check-amendment current.english proposed.english
```

The new one is accepted only if it keeps every old law: who may do what, permitted effects, rules about things, conditions on verbs, and which fields are private, permanent, forgettable or expiring. A stricter law is fine. A law that can't be compared counts as weakened. Keep the old chapters and their pins, since the old laws can't be known once a file is overwritten. The checker compares laws and doesn't protect the files themselves or the machine they run on.

#### Verify and install a procedure revision (1.41)

`This verb may be rewritten.` lets a verb that never fails be replaced while the program runs. State the input conditions, effects, failure behavior and result bounds as the contract. `A revision called <name> for <verb>:` declares a candidate body, which is checked against that contract at compile time. `Verify a revision called <name> for <verb>:` is also accepted for the same declaration. Either form makes the checked candidate available; neither installs it.

```englishscript-dev
EnglishScript 1.41.
To calculate discount for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.
A revision called summer rates for calculate discount:
  The answer is 5% of the purchase.
Install summer rates.
Calculate discount for $100 and let first be the result.
Say first.
Let current be the active revision of calculate discount.
Say current.
Restore calculate discount to the original.
Calculate discount for $100 and let second be the result.
Say second.
```

This says `$5`, `2`, then `$10`. Revision 1 is the original body. `Install` makes the named revision active. `Restore <verb> to the original.` selects revision 1; `Restore <verb> to revision <number>.` can select any existing revision by number. The active revision can be read as a number. Calls through a first-class verb value use the active body too. If the same verified body is declared and installed again after restoring another revision, it reuses its existing revision ID instead of adding a duplicate. Verification checks the declared contract and is not a claim that the contract captures every business requirement.

A verb that changes stored properties can be rewritten too. Its contract lists what it may change.

With the `llvm` extra installed and a C compiler on the machine, a rewritable verb with a loop runs as machine code in the same process, and so does each revision of it from the moment it takes over. Answers, error messages and the limit on steps are the same as on the interpreter. A verb without a loop, one that needs something machine code can't do yet, or a call that would run out of steps uses the interpreter.

```englishscript-standalone
An account has a balance (money).
An account's balance is never less than $0.
There is an account called Main whose balance is $100.
To charge an account (account) with a fee (money):
  This verb may be rewritten.
  This verb works only when the fee is at least $0 and the account's balance is at least the fee.
  This verb changes only the account's balance.
  This verb produces no external effects.
  This verb never fails.
  By the end, the account's balance is at least $0.
  Subtract the fee from the account's balance.
A revision called gentle fees for charge:
  If the fee is at most $5:
    Subtract the fee from the account's balance.
  Otherwise:
    Subtract $5 from the account's balance.
Install gentle fees.
If Main's balance is at least $10:
  Charge Main with $10.
Say Main's balance.
#> $95
```

Each body is proved alone, against the contract and the program's own description of the kinds it uses, including rules written further down. A body that breaks a rule for a moment is refused even if it repairs the value afterwards. Callers may rely only on the contract, which is why this one checks the balance first. Nothing private may be passed in, because a rewrite could store it. A verb like this can't yet change kinds that have subkinds, private or permanent properties, a lifecycle or a rule about unique values, or properties that a `Whenever` or `Keep` sentence follows.

Suppose a strand calculates a 10% discount on `$600` and waits for confirmation. While it waits, the host installs a new rule that gives 5% below `$500` and 20% from `$500` upward. The waiting strand still calculates `$60` when it resumes. A new strand calculates `$120`. Each strand keeps the revision it first used for each verb until it finishes or is cancelled, or until a sentence of its own installs, tries or restores a revision: from there it goes on with the revisions now in use. A trial chooses again at each call. Calls outside a strand use the current revision.

A body may use other verbs of the same file. Their bodies are proved with it. If you replace one of those verbs later, every verb that uses it is proved again first, and the replacement is refused if one of them no longer holds. A body may also use `Repeat`, with an `Each time round` promise and a number of times that is fixed or limited by the contract.

`Install <name> for <N>% of calls.` tries a revision on part of the calls. For those calls the active revision runs first, its changes are undone, and the results are compared.

```englishscript-standalone
To compute fee for a purchase (money), giving (money):
  This verb may be rewritten.
  This verb works only when the purchase is at least $0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  By the end, the answer is at most 20% of the purchase.
  The answer is 10% of the purchase.
A revision called lower fee for compute fee:
  The answer is 5% of the purchase.
Install lower fee for 50% of calls with seed 7.
Repeat 10 times:
  Each time round, 1 is at least 1.
  Compute fee for $100 and let paid be the result.
Let tried be the trial calls of compute fee.
Let different be the trial differences of compute fee.
Say tried.
#> 3
Say different.
#> 3
```

The same seed picks the same calls every time. `the trial matches of <verb>` counts the calls that agreed. Installing the revision for all calls, or restoring another one, ends the trial.

If a revision breaks a rule while it runs, the call's changes are undone, the verb goes back to the revision before it, and the call fails with a problem that `Try` can catch. `Let why be the last rollback reason of <verb>.` gives the reason as text, without any values. A revision on trial is dropped in the same way.

Each outer revision call has a budget of 100,000 counted steps, shared with nested calls. Executing a statement and entering a loop iteration both consume steps. Exhaustion stops the call. This limit does not measure elapsed time or memory.

A host can supply a candidate rule and signed evidence in `Program.run(checked_rules=...)` or `run_async`. The program chooses where the rule applies and when to stop using it.

```text
Admit the checked rule "weekday rate" for calculate discount.
Calculate discount for $100 and let savings be the result.
Say savings.
Withdraw the checked rule "weekday rate" for calculate discount.
```

The name selects a host-supplied `CheckedRuleEvidence` entry for a rewritable verb. Admission checks the signatures, the separate training and holdout sets, the candidate guard, the verb's contract and agreement with its active revision on applicable examples. A proof covers the contract. Agreement on examples only covers those examples. Calls outside the guard use the ordinary verb. Withdrawal removes the route for this world. The host cannot combine this binding with a revision ledger or a recording transcript. See the [checked rule program tests](../tests/test_checked_rule_program.py) for the trusted host setup.

A verb that asks a judge or a model can use checked rules too, so that the clear cases no longer need asking. It says `This verb may use checked rules.` and has to promise that it changes nothing.

```englishscript-dev
A department is one of billing, engineering or support.
To classify a subject (text), giving (department):
  This verb may use checked rules.
  This verb changes nothing.
  This verb may ask a judge.
  Try:
    Judge "Which department?" about the subject and let verdict (department) be the verdict.
    The answer is verdict.
  If that fails:
    The answer is support.
Classify "Invoice 7" and let first department be the result.
Say first department.
```

An admitted rule such as "when the subject contains `invoice`, the answer is billing" then answers the subjects it fits, and the judge answers the rest. Several rules can be admitted for one verb; the first one that fits answers. The rule itself may not ask anything, and it has to keep every promise of the verb. Now and then, as often as the host's evidence says, the judge is asked as well. If it disagrees, its answer is used, and once it has disagreed more often than the evidence allows, the rule is withdrawn and can't be admitted again in that run. A guard compares the verb's own inputs, not the fields of a thing. `tests/test_checked_rule_judge.py` shows the whole setup.

An install or restore is an explicit program action, not a host approval at `world.settle()`. It must be a top-level sentence; putting it inside a conditional, loop, reaction, `Try` or `Suppose` is refused. A failed `Try` cannot roll back the action. Installation can happen after an asynchronous wait, and subsequent calls use the installed body. Without `--revision-ledger`, revisions live only in memory for the current run; the CLI ledger can persist them across runs, subject to the trust limits below.

```python
from englishscript._revision import offer_revision, restore_revision

result = offer_revision(world, "calculate discount", candidate_source)
if result.error is None:
    world.settle()
restore_revision(world, "calculate discount", 1)
world.settle()
```

#### Replay past calls before installing a revision

Would the revision have done better on the calls the program has already made? `Install <revision> only when, replaying the last <number> calls:` finds out before it installs anything.

```englishscript-standalone
A depot has a vans (number) and a bikes (number).
A depot's vans is never less than 0.
A depot's bikes is never less than 0.
A parcel has a weight (number), a cost (money) and a status (text).
A parcel's cost is never less than $0.
There is a depot called North whose vans is 2 and whose bikes is 5.
There is a parcel called Book whose weight is 1, whose cost is $0 and whose status is "waiting".
There is a parcel called Lamp whose weight is 3, whose cost is $0 and whose status is "waiting".
There is a parcel called Sofa whose weight is 40, whose cost is $0 and whose status is "waiting".

To dispatch a parcel (parcel) from a depot (depot):
  This verb may be rewritten.
  This verb changes only the parcel's cost, the parcel's status, the depot's vans and the depot's bikes.
  This verb produces no external effects.
  This verb never fails.
  By the end, the parcel's cost is at least $0.
  If the depot's vans is at least 1:
    Subtract 1 from the depot's vans.
    Set the parcel's cost to $12.
    Set the parcel's status to "sent".
  Otherwise:
    Set the parcel's status to "delayed".

A revision called bikes first for dispatch:
  If the parcel's weight is at most 5 and the depot's bikes is at least 1:
    Subtract 1 from the depot's bikes.
    Set the parcel's cost to $2.
    Set the parcel's status to "sent".
  Otherwise:
    If the depot's vans is at least 1:
      Subtract 1 from the depot's vans.
      Set the parcel's cost to $9.
      Set the parcel's status to "sent".
    Otherwise:
      Set the parcel's status to "delayed".

For each parcel:
  Dispatch the parcel from North.

Install bikes first only when, replaying the last 1,000 calls:
  Let the late count be the number of parcels whose status is "delayed".
  Let the spend be the total cost of parcels.
  No promise is broken.
  The late count is less than the old late count.
  The spend is at most the old spend.

Let current be the active revision of dispatch.
Say current.
#> 2
Say Sofa's status.
#> delayed
```

The program remembers each call of the verb that succeeds: what it was given, what the program changed since the call before, and what the call changed. A call that a failed `Try` or a `Suppose` took back never happened. To replay, the program puts things back as they were before the first of those calls and makes each one again, first with the version in use and then with the revision. Between two calls, what the program itself did is done again. An `Add` or `Subtract` adds or takes away the same amount, and any other change gives the same value, the rule a waiting `Try` uses.

Inside the block:

- A `Let` line is a measure. It is worked out after each of the two replays. It has to be a number, money, text, a choice or a list of these.
- Every other line is a condition, written as after `If`. A measure's name stands for its value with the revision, and `the old <name>` for its value with the version in use.
- For a verb that gives a value, `the answers` lists what the replayed calls gave, and `the old answers` what they gave with the version in use.
- `No promise is broken.` always applies. Write it alone when that is all you ask.

The revision is installed, as by `Install`, only if every condition holds. It is refused if a replayed call breaks a rule or a promise or is no longer allowed by `works only when`, if something the program did later would then break a rule, or if no call was made. A refusal is not a problem: the version in use stays, and `the last rollback reason of <verb>` says which sentence did not hold. In the program above, a revision that charged $8 by bike and $12 by van would give `Revision "bikes first" was not accepted: this did not hold: "The spend is at most the old spend."`

A replay changes nothing and reaches nobody. Nothing it does is said, asked, spent or recorded. What it has already done stays done: installing a revision doesn't send Sofa. Only calls made in this run are replayed, so to try a change on older data, the program reads that data and makes the calls.

Some things can't be replayed yet and are refused: reactions, `Keep` sentences, kinds and chapters; a verb that another rewritable verb uses (replay that one instead); a program that waits or does things at once; kinds with properties that expire; calls answered by checked rules; and a call inside a step that was later undone. A measure or condition can't use private information or an opinion, or ask a model or a judge.

A replayed verb takes no private or forgettable value. A report shows each call, and hiding the value would not be enough: whether the two versions differ, and so whether the revision is installed, can tell it too. Call the verb with values that are not private, do the private work in a verb that no replay names, or install without replaying.

A total or an average can improve while one case gets worse. To refuse that, measure which cases are bad, and ask that each was bad before:

```text
  Let the late ones be the list of parcel's name for each parcel in all parcels where parcel's status is "delayed".
  Every item in the late ones is in the old late ones.
```

To get a report without carrying anything out, run `python -m englishscript depot.english --check-revisions`. The program runs as under `--test`: nothing is shown or asked, no model or web is connected and no file is written. For each of these sentences it reaches, the report gives how many calls were replayed, each measure with the version in use and with the revision, each condition, each call whose outcome differs, what ends up different, and the verdict.

```text
Line 40: revision "bikes first" for "dispatch"
  Replayed 3 of the last 1000 calls.
  late count: 1 -> 0
  spend: $24 -> $13
  holds: The late count is less than the old late count.
  holds: The spend is at most the old spend.
  3 of 3 calls came out differently.
    call 1 (parcel Book, depot North):
      in use: North's vans goes down by 1; Book's cost becomes $12; Book's status becomes sent
      revision: North's bikes goes down by 1; Book's cost becomes $2; Book's status becomes sent
    ...
  at the end: Sofa's status is sent instead of delayed
  Accepted and installed.
```

**Comparing several revisions.** `python -m englishscript depot.english --compare-revisions` replays the same calls with every revision declared for the verb, not only the one the sentence names, and installs none of them. Each revision starts from the same state, is measured against the version in use by the same lines, and is reported with each call it decides differently. A revision that can't finish stays in the report, with the reason and the calls it did make. The versions are run a second time in reverse order, and the report says so if anything came out differently. Choosing is left to whoever reads it: to install one, name it in an `Install` sentence and run the program as usual. `tests/fixtures/compare_schedulers.english` is a program to try it on.

Add `--json` to either to read the report from another program. It carries a format number, the digest of the program file and the step limit for one call, and it lists every call that differs. What it reports was observed on the recorded calls; nothing in it is proved about other calls. `--check-revisions` exits with status 1 if a revision was refused, `--compare-revisions` if the comparison did not finish, and both if the program stopped or no such sentence was reached.

Because these reports show what each call was given, private values can't be passed to a verb that is replayed.

#### Saying what may differ, and choosing the best revision

`Install the best revision of <verb> only when, replaying the last <number> calls:` considers the revisions declared for the verb above that sentence. It first refuses every revision that breaks a requirement, then ranks those that are left.

```englishscript-standalone
A delivery has a slot (number), a fee (money), a due (number) and a recipient (text).
A depot has a stock (number).
There is a depot called North whose stock is 9.
There is a delivery called Book whose slot is 0, whose fee is $0, whose due is 2 and whose recipient is "Ada".
There is a delivery called Lamp whose slot is 0, whose fee is $0, whose due is 1 and whose recipient is "Bo".

To schedule a delivery (delivery) from a depot (depot):
  This verb may be rewritten.
  This verb changes only the delivery's slot, the delivery's fee and the depot's stock.
  This verb produces no external effects.
  This verb never fails.
  By the end, the delivery's fee is at least $0.
  Subtract 1 from the depot's stock.
  Set the delivery's slot to 3.
  Set the delivery's fee to $5.

A revision called same day for schedule:
  Subtract 1 from the depot's stock.
  Set the delivery's slot to 1.
  Set the delivery's fee to $9.

A revision called prompt for schedule:
  Set the delivery's fee to $4.
  Set the delivery's slot to the delivery's due.
  Subtract 1 from the depot's stock.

Schedule Book from North.
Schedule Lamp from North.

Install the best revision of schedule only when, replaying the last 100 calls:
  Consider at most 5 revisions.
  Each delivery's slot may differ.
  Each delivery's fee may differ.
  Let the late count be the number of deliveries whose slot is more than 2.
  Let the spend be the total fee of deliveries.
  No promise is broken.
  The late count is at most the old late count.
  Prefer:
    The smallest late count.
    The smallest spend.

Let current be the active revision of schedule.
Say current.
#> 1
```

Nothing is installed here, because nobody has reviewed the result yet. `--check-revisions` shows what each revision did, says that `prompt` is the best of them, and gives the sentence that installs it, such as `The review digest is "427b82ee9881b9a4".` With that sentence in the block, the same run installs `prompt`.

What may differ:

- Everything the verb changes and gives back has to stay the same, unless a sentence allows it: `Each delivery's slot may differ.` covers that property of every delivery, and of every kind of delivery. `The answers may differ.` covers what the verb gives back. A permission can only name a property the verb says it changes.
- A revision is compared by what each call changed altogether, so `Subtract 1` and `Set x to x - 1`, or the same steps in another order, are the same. The order in which new things are made can be seen, and counts.
- A promise is never waived. No permission allows a revision to break a rule, a `By the end` promise or a condition in the block.
- While `Whenever` or `Keep` sentences are in force nothing may be allowed to differ, because a replay does not run them again.

How they are ranked:

- Only revisions that meet every requirement are ranked. The lines under `Prefer:` are used in the order written, as in `Find`: a later one decides only between revisions equal in the earlier ones. Each names a measure that is a number, money, a date or a time.
- A revision is chosen only if it is strictly better than the version in use. If two or more are equally best, the report names them and none is chosen.
- `Consider at most <number> revisions.` looks at that many, from the first declared, and at most 20. The report names those it did not look at. "Best" always means best of those considered: nothing is claimed about revisions that were not, or about calls that were not recorded.

The review digest stands for what was compared: the verb, the version in use, each revision considered and what it did, the recorded calls, the requirements, the permissions, the preferences and the limit. If any of these changes, the digest written in the program is out of date, the version in use stays, and the report gives the new one.

Only revisions written in the program are considered. EnglishScript does not make up new ones, such as other orders of a verb's steps: write each one you want tried.

#### Upgrading reactions, properties and chapters while the program runs

A reaction can be rewritten too. Give it a name with `called`, and say what every version of it has to respect. A `Keep` sentence becomes rewritable with `, called <name> (rewritable)`.

```englishscript-standalone
An account has a balance (money), a fee (money) and a bonus (money).
An account's fee is never less than $0.
There is an account called Main whose balance is $100, whose fee is $0, and whose bonus is $0.

Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.

Keep each account's bonus as 5% of its balance, called bonus rule (rewritable).

A revision called higher fee for balance fee:
  Set the account's fee to $12.

A revision called bigger bonus for bonus rule:
  Keep each account's bonus as 10% of its balance.

Set Main's balance to $80.
Say "{Main's fee} and {Main's bonus}".
#> $5 and $4
Install higher fee.
Install bigger bonus.
Set Main's balance to $60.
Say "{Main's fee} and {Main's bonus}".
#> $12 and $6
```

A version that could break a rule, change something else or set off a circle of reactions is refused before the program starts. Reactions that are already under way finish with the version they started with. `Restore`, trials and `the last rollback reason of` work as they do for verbs.

A kind's properties can change as well, and the things that already exist change with it:

```englishscript-standalone
An account has a balance (money) and a memo (text, if any).
An account's balance is never less than $0.
There is an account called Main whose balance is $150.
There is an account called Small whose balance is $40.

A revision called tier field for account:
  Add a tier (text) starting as "vip" when its balance is at least $100, otherwise "standard".

A revision called amount field for account:
  Rename balance to amount.

Install tier field.
Say "{Main's tier} and {Small's tier}".
#> vip and standard
Install amount field.
Say "{Main's amount} and {Small's amount}".
#> $150 and $40
```

| Line | What happens to existing things |
|---|---|
| `Add a <property> (<type>) starting as <value>.` | Each one gets the value. `when <condition>, otherwise <value>` may follow. |
| `Add a <property> (<type>), if any.` | Each one has nothing there. |
| `Rename <property> to <property>.` | Values, rules and privacy move to the new name. |
| `Remove <property>, discarding its values.` | The values are lost, and the sentence says so. |
| `Remove <property>, archiving its values into <list>.` | The values are added to the list first. |
| `Make <property> required, starting as <value> when nothing.` | Only the empty ones get the value. |

A starting value chosen with `when` tells about the property it looks at, so if that one is private the new property has to be private too. A required property can't be set to nothing afterwards, and a new thing that gives it no value starts with the stated one. A snapshot taken before a property was added, renamed or removed can't put the world back, since that would lose values.

A property can't be removed without saying what happens to its values, or while a rule uses it. The upgrade reaches every thing or none: if one of them would break a rule, nothing changes. Going back is refused when it would drop values. A property whose history has a rule, such as `may never decrease`, can't be renamed.

`Replace the pricing chapter with "pricing_v2.english".` replaces a whole chapter: its verbs, worked-out values, reactions, `Keep` sentences, rules and added properties change together, or not at all. The new file has to be in the folder of the chapter it replaces, or a folder under it, share everything the old one shared in the same form, and keep the program's protected rules. `Restore the pricing chapter to the original.` goes back. Chapters used inside the replaced chapter are not replaced with it.

The new file may change what a verb does, but it can't break what a sentence of the running program relies on. If a step, a `Together as one change:` block, a `Suppose:` block or a pure role uses a verb that now talks to the user, waits or changes something, the replacement is refused: the message names the verb, what it now does and the sentence that relied on it, and the old version carries on. The chapter's variables, things and adjectives keep their values. A variable the new file adds starts with the value written there, and one written with `always` has the value of the version in use. The new file can't make a new top-level thing or change the type of a variable.

These upgrades live in memory for the current run. A stored state file is not converted. To check a reaction replacement against an existing file before applying it, run `python -m englishscript check-upgrade current.english candidate.english --reaction 1 [--pin SHA256] [--json]`.


The CLI can persist the verified revision history and active selection across program runs:

```text
python -m englishscript run . --revision-ledger state/revisions.json
```

The ledger's default seal is an unkeyed SHA-256 checksum. It detects accidental damage, but it does not authenticate the file: someone who can edit it can also make a new checksum. Set `ENGLISHSCRIPT_REVISION_LEDGER_KEY` in the process environment to authenticate the ledger with HMAC-SHA-256. An older, previously valid ledger can still be replayed, so set `ENGLISHSCRIPT_REVISION_LEDGER_MINIMUM_EPOCH` to a trusted nonnegative minimum when rollback must be blocked. The minimum must be protected outside the ledger; an unkeyed ledger alone cannot provide authenticity or anti-rollback protection. The CLI reads these settings from the environment, not program code. `--revision-ledger` is for an actual program run.

The Python API remains available to hosts, and both it and the source forms use the limited pure, deterministic verifier, which fails closed on effects, shape changes, failures, or unknown proof obligations. A revision is written in the file that teaches its verb, the program or a chapter. Only the program installs, tries or restores one, and a chapter's verb has to be one that the program can say. So the program can choose among the revisions that a chapter wrote of its own verb, and no file can write one for another file's verb. Revision names cannot collide with program names, and an ambiguous `Install` that could call a user verb is refused. `tests/test_revision_syntax.py` checks both declaration spellings, installation, active-version query, restore, ID reuse and rejection cases; `tests/test_revision_ledger.py` and `tests/test_amendment_cli.py` check persistence, authentication and the minimum epoch.

#### Additional checked forms on this branch

**Guard a numeric calculation with ordered cases.** A piecewise definition tries its rows in order. If the compiler can prove the guards cover the entire required numeric input range, an `otherwise` row is not needed. A later row that can never be reached is rejected. A numeric partition does not prove that an optional input exists; check or require that separately.

```englishscript-dev
EnglishScript 1.25.
A order is a record with a total (money).
The shipping cost of an order is:
  $0 when its total < $50.
  $5 when its total ≥ $50.
Let the cheaper shipment be an order whose total is $49.99.
Let the boundary shipment be an order whose total is $50.
Say the shipping cost of the cheaper shipment.
Say the shipping cost of the boundary shipment.
```

This says `$0` and `$5`. The first matching row wins, including when rows overlap. The compiler refuses a fully shadowed row because its guard cannot contribute a result. In a `To work out` body, a guard also refines the value range available to the proof checker. `tests/test_equation_guards.py` checks boundaries, ordering, shadowing, optional inputs and a proved return range.

**Match records with a bounded pair scan.** `Match each` uses `Only pair when` before asking the judge. Equality on stored fields selects matching groups. A single inequality between exact numeric fields can select a range. Both preserve source order. Other conditions use a broader scan. `Judge at most` bounds candidate pairs. Exceeding the limit stops the scan before any judgement.

```englishscript-dev
EnglishScript 1.13.
A charge has a merchant (text) and an amount (USD).
A receipt has a vendor (text) and an amount (USD).
There is a charge called C1 whose merchant is "Shop A" and whose amount is $10.
There is a receipt called R1 whose vendor is "Shop A" and whose amount is $10.
Match each c in all charges to at most one r in all receipts:
  Only pair when r's amount is c's amount.
  Judge whether they are "the same purchase" with at least 80% confidence and a margin of at least 15%.
  Judge at most 200 pairs.
  Let paired be the matches, missing be the unmatched and unclear be the ambiguous.
```

The margin is optional. A pair is matched only if it scores at least that much higher than each other free choice for either record, and only if no other complete set of pairs comes within the margin of the best one. Records that fail this are `ambiguous`. A near tie in one group of records does not affect the others. Before the results are used, the program checks again that no record was matched twice. `tests/test_semantic_join_margins.py` covers these cases.

The exact-key check narrows the candidate set before judgement. If several records share a key, all resulting pairs still count toward the limit. The condition must remain an ordinary conjunct to be used as a key; putting it under `or` would omit valid matches. `tests/test_join_blocking.py` checks candidate counts and confirms that over-budget scans do not call the judge.

These smaller constructs illustrate the same discipline: readable declarations compile to explicit behavior, while claims must be proved from the compiled rule.

**`Before leaving`** registers cleanup for the current scope. Cleanups run last-in, first-out on ordinary completion, a returned answer, or recoverable failure; a loop's cleanup runs at the end of each iteration. Cleanup also participates in proof. It cannot contain a nonlocal exit, and `End the program.` does not run it.

```englishscript-dev
EnglishScript 1.41.
Before leaving:
  Say "first".
Say "body".
Before leaving:
  Say "second".
Say "end".
```

Output is `body`, `end`, `second`, `first`. `tests/test_defer.py` covers ordinary, failing, returning, loop, and async cleanup paths.

**Result multiplicity** states how many answers a workout is allowed or required to produce. The promise must fit the declared result type; for example, a list can promise at least one answer, while an optional scalar can promise at most one. An explicit failure is not counted as an absent answer.

```englishscript-dev
EnglishScript 1.41.
To find values, giving (list of numbers):
  This verb gives at least one answer.
  The answer is a list of 1 and 2.

To look up, giving (number, if any):
  This verb gives at most one answer.
  The answer is nothing.
```

`tests/test_multiplicity.py` proves the nonempty list promise and the optional no-answer case, and rejects promises that contradict the result type or each other. When a workout proves it gives at least one answer, `first`, `last`, `smallest`, `largest` and `average` selections from its result are definite values. A variable remembers this after `Let` or `Set`, after `Add` puts an item in, and inside a check such as `If the number of items in ns is at least 1:`. A sentence that may remove an item or replace the list ends it. An empty or unproved list keeps those selections optional; the promise cannot make a runtime-empty list safe.

```englishscript-standalone
To find quiet hours, giving (list of numbers):
  This verb gives at least one answer.
  The answer is a list of 2 and 3.

Find quiet hours and let hours be the result.
Say the first of hours.   #> 2
Remove 2 from hours.
If hours is not empty:
  Say the first of hours.   #> 3
```

**Compile-time calculation** uses `Before running` on a top-level `always` declaration. The compiler calculates the value once from earlier constants and supported pure workouts. Keep approximate `real` calculations in an ordinary `Let` declaration so they use the same rounding as the rest of the program.

```englishscript-dev
EnglishScript 1.41.
Before running, let x always be 3.
Before running, let y always be x * 4.
Say y.
```

This prints `12`.

A table can be worked out the same way. Name the type in brackets, then write a block that ends with `The answer is`.

```englishscript-standalone
Let the largest square always be 30.
Let the squares (list of numbers) always be worked out before running:
  Let found (list of numbers) be an empty list of numbers.
  Let side be 1.
  While side * side is at most the largest square:
    Add side * side to found.
    Add 1 to side.
  The answer is found.
In every case, the number of items in the squares is 5.
For example, the last of the squares or else 0 is 25.
```

The calculation can use numbers, text, lists, sets, `If`, `Repeat`, `While`, `For each` and pure worked-out values. It stops after 100,000 steps. A problem such as division by zero is reported before the program runs. It cannot ask a model, read the date or a file, use chance, or read a variable that can change. The prover sees the exact result. `tests/test_compile_time_blocks.py` checks these limits.

Runtime values, effects, unsupported expressions, divide-by-zero, and violated refinements are rejected before the program runs. `tests/test_compile_time.py` exercises these checks.

**Which checks need a judge?** A `must` clause applies every time someone supplies a value of the declared type. A `should` clause supplies a goal for an explicit assessment. Creating the response makes no external call.

```englishscript-dev
EnglishScript 1.41.
A customer response is text where:
  it must contain "ORD-42".
  the number of words in it must be at most 12.
  it should be respectful (at least 85%).
Let response (customer response) be "We received your return for ORD-42.".
Assess the quality goals of response and let confidence (percent) be the result.
Say confidence.
```

The last two sentences require a judge. A missing judge or a score below the requested minimum raises a recoverable problem. With several goals, the result is the lowest passing score. This is an opinion. The prover cannot establish that the reply is respectful.

A `must` rule can be any exact condition, such as `it must not contain "refund".`, `it must start with "Dear".` or `the length of it must be between 5 and 30.` It holds for every value of the type, so it cannot use a value of the program. The prover assumes it wherever a value of the type appears.

**How is such a text written by a model?** `Compose` names the type, what the text is about, and any rule that depends on this one case.

```englishscript-dev
EnglishScript 1.41.
An order has a code (text).
There is an order called Lunch whose code is "ORD-42".
A customer response is text where:
  the number of words in it must be at most 200.
  it must not contain "refund".
  it should be respectful (at least 85%).
Compose a customer response about Lunch where it must contain Lunch's code and let message be the reply.
Say message.
```

The model is told the rules. A reply that breaks a `must` rule, or that a judge scores below a `should` goal, is sent back with the reason. After three replies the sentence raises a problem that `If that fails:` can handle. `Compose` and `Assess the quality goals of` are the only sentences that ask the judge about these goals. If your program has its own verb called `compose`, the word means that verb.

**When does a commitment become overdue?** The clock can advance while a program waits. Keep the particular obligation in a variable so a later action can refer to it unambiguously.

```englishscript-dev
EnglishScript 1.41.
A party has a title (text).
There is a party called Store whose title is "Shop".
There is a party called Alice whose title is "Alice".
Whenever an obligation becomes overdue:
  Say "Check the delivery.".
Record that Store owes Alice a delivery within 2 seconds and let commitment be the obligation.
Wait for 5 seconds.
Say commitment's status.
```

The reminder runs at two seconds. The final sentence prints `overdue` at five seconds. Insert `Discharge commitment.` before the wait to finish the obligation on time. You can leave out `Record that` and write `Store owes Alice a delivery for the order within 5 days.` A later sentence can then describe the obligation instead of naming it, as in `Discharge the delivery obligation for the order.` or `Waive the refund obligation.` Exactly one open obligation must match. A pending deadline alone cannot keep a finished program running.

**Which field can I edit?** A two-way `Keep` lets the writer supply either of two measurements. The calculation must have one exact inverse.

```englishscript-dev
EnglishScript 1.41.
A reading has a celsius (number) and a fahrenheit (number).
There is a reading called Meter whose celsius is 0 and whose fahrenheit is 32.
Keep Meter's fahrenheit as Meter's celsius * 1.8 + 32, flowing in both directions.
Set Meter's fahrenheit to 86.
Say Meter's celsius.
Set Meter's celsius to 20.
Say Meter's fahrenheit.
```

This prints `30` and `68`. Each change updates every linked value at once, in the top level, in verbs and in reactions, and then the rules are checked. If a rule refuses the result, everything keeps its earlier value. The prover follows the same updates, and `--prove` also checks that a value set in one direction reads back unchanged.

Variables work the same way. Without `flowing in both directions`, the kept variable follows the others and can't be set.

```englishscript-standalone
Let the Celsius temperature be 20.
Let the Fahrenheit temperature be 68.
Keep the Fahrenheit temperature as the Celsius temperature * 1.8 + 32, flowing in both directions.
Set the Fahrenheit temperature to 86.
In every case, the Celsius temperature is 30.
Say the Celsius temperature.
#> 30
```

When a calculation depends on several inputs, say which one changes and which are preserved. Either write `Keep Meter's total as Meter's subtotal + Meter's tax, flowing in both directions, adjusting subtotal and preserving tax.`, or say it in a sentence of its own:

```englishscript-standalone
An invoice has a subtotal (money), a tax (money) and a total (money).
Keep the invoice's total as the invoice's subtotal + the invoice's tax.
Keep the invoice's tax as 7% of the invoice's subtotal.
When the invoice's total is changed:
  Adjust the invoice's subtotal, preserving the tax rate.
There is an invoice called Lunch whose subtotal is $100, whose tax is $7 and whose total is $107.
Set Lunch's total to $214.
Say Lunch's subtotal.
#> $200
Say Lunch's tax.
#> $14
```

The tax follows the subtotal, so its rate can be preserved but its amount can't. The formula may only add, subtract, multiply by a constant and divide by a constant other than zero. Write the two-way sentence above the verbs and reactions that change its values, and change those values with `Set`, `Add`, `Subtract`, `Multiply` or `Divide`.

**Page rules and proofs.** A `Keep` rule describes the state the page should maintain. A `provably` claim asks System 3 to check the rule. Adding the claim alone cannot change what the page shows.

```englishscript-dev
EnglishScript 1.41.
Use the page library.
Let item count be 0.
Let admin access be no.
There is a button called Checkout whose label is "Pay now".
There is a button called Wipe whose label is "Delete all".
Keep Checkout disabled when item count is 0.
Keep Wipe omitted unless admin access is yes.
Checkout is provably disabled when item count is 0.
Wipe is provably omitted unless admin access is yes.
```

`The Checkout button is provably ...` names the element with its kind. `Keep Wipe mounted only when admin access is yes.` means the same as `omitted unless`. A proof covers values that reactions change. `No confidential value may be shown in any public panel.` states a rule that always applies: confidential text is refused in the text of any element outside a `confidential panel`, also when it arrives through a verb. A page proof is not a server check, so the server must still decide who may delete.

The two matching proof results hold. Removing a corresponding `Keep` or changing its condition causes the compiler to reject the promise with a counterexample; an unsupported condition fails closed as unknown. The public proof tests `tests/test_ui_proof.py` exercise these relationships. Separate W4 tests exercise DOM omission, detach/remount behavior, and privacy; they do not establish every certificate claim described in the broader proposal.

### 18.10 Single-use values, generators, attributed accounts, and time-bounded knowledge

#### Make a value single-use

A `single-use record` represents something that must be handed off or disposed of exactly once, such as a prescription token. A procedure role marked `consuming` takes responsibility for that handoff. At the call site, the value is used up and cannot be read or passed again.

```englishscript-dev
EnglishScript 1.41.
A prescription token is a single-use record with:
  a patient code (text).
  a medicine (text).

To dispense a prescription (consuming prescription token) at a pharmacy (text):
  Say "Dispensing {the prescription's medicine} at {the pharmacy}."

Let rx be a prescription token whose patient code is "P-14" and whose medicine is "Amoxicillin".
Dispense rx at "North Wing".
```

This says `Dispensing Amoxicillin at North Wing.` The consuming procedure must use its role exactly once. Every branch must agree on whether a local value was consumed, and a local single-use value must be consumed before leaving its scope. It cannot be copied, returned as an ordinary value, or stored in a field or collection. A borrowed role cannot pass it to a consuming procedure. A loop cannot consume an outer value, and a linear value cannot cross a strand boundary. `Before leaving` can consume a local value during cleanup. A verb may make a single-use value and give it back; the sentence that receives it must then use it up. The same rules hold in reactions, worked-out values, `Try`, possibilities and strands: a `Try` may not use up a value from outside it, because a failed `Try` could use it again. These checks enforce ownership flow in the written program; they do not provide transactional recovery for external effects.

Inside a verb, reading or changing a thing after `Remove` has certainly removed it is refused before the program runs. Saying its name and comparing it are still allowed.

#### Produce a stream one value at a time

A verb ending `, giving each (<type>)` is a pull generator. It produces one value at each `Give the next value` sentence. Consume it with `For each <name> in <generator call>:`.

```englishscript-dev
EnglishScript 1.41.
To produce letters, giving each (text):
  Give the next value "A".
  Give the next value "B".
For each letter in produce letters:
  Say the letter.
  Stop repeating.
```

The output is only `A`: the generator is lazy, so stopping the loop does not evaluate the second value. A generator closes when it is exhausted, stopped, or fails, and `Stop.` ends it early.

`Give the next value` can stand directly in the verb or at any depth inside `If`, `For each`, `While` and `Repeat`. Other blocks, such as `Try`, can't pause halfway and are refused.

```englishscript-dev
EnglishScript 1.41.
To read overdue rows from a path (text), giving each (text):
  For each line in the lines of the file path:
    If the line ends with ",overdue":
      Give the next value the line.

For each row in read overdue rows from "invoices.csv":
  Say the row.
```

Inside a generator, `For each <name> in the lines of the file <path>:` reads the file a line at a time, so a file too big for memory can be worked through. The file must stay as it is until the loop is over; a change to it is an error that `Try` can catch. Elsewhere, `the lines of the file` reads the whole file first.

A generator can't change anything outside itself, write files, or wait for an answer from a person or a model. A stream stops with an error after 10,000,000 values. A value that is private, or that is given only because of something private, makes the whole stream private. System 3 treats the values as unknown rather than assuming what the generator gives.

#### Keep a person's account separate from the program's state

`According to` records what a speaker claims about a stored property or adjective. The subject’s actual state stays unchanged. The speaker and the subject can be roles, variables or named things, as in `According to Swift Post, Side Table is delivered.`

```englishscript-dev
EnglishScript 1.41.
A package can be delivered.
A package has a delivery status (text).
A participant has a role (text).
Let parcel be a new package whose delivery status is "pending".
Let customer be a new participant whose role is "customer".
Let courier be a new participant whose role is "courier".

According to the customer, the parcel is delivered.
According to the courier, the parcel is not delivered.
According to the customer, the parcel's delivery status is "lost".
According to the courier, the parcel's delivery status is "arrived".
Let review be "pending".
If the customer and the courier disagree about whether the parcel is delivered:
  Set review to "manual".
  Say "The reports disagree".
In every case, if the customer and the courier disagree about whether the parcel is delivered, review is "manual".
Let report be the accounts of the parcel.
For each account in the report:
  If the account's speaker is the customer and the account's claimed value is "lost":
    Say "Customer reports lost".
  If the account's speaker is the courier and the account's claimed value is "arrived":
    Say "Courier reports arrived".
```

This says `The reports disagree`, `Customer reports lost`, and `Courier reports arrived`. The parcel's delivery status remains `pending`. A missing account yields `nothing`. Disagreement requires accounts from both speakers. A private claim stays private when it appears in a report. Removing a speaker or subject removes their accounts. Rolling back a `Try` also rolls back claims.

The program can prove how it responds to a disagreement while leaving the delivery itself in doubt. Setting `review` to `"denied"` breaks that promise. A proof about a reported fact never establishes that the report is true.

#### Mark a typed value's source and expiry

`Known <value> from "<source>" [for <duration>]` wraps a typed value with a source label, the time it was recorded, and optionally an expiry. The source must be a quoted text literal. It is provenance written by the program author, not authentication that the named source actually supplied the value.

```englishscript-dev
EnglishScript 1.41.
Let debt be known no from "credit report" for 1 day.
Whenever debt is no longer current:
  Say "Refresh the report".
Say the current value of debt.
Wait for 1 day.
```

The program first says `no`, then `Refresh the report`. At the exact expiry time the value is stale. `The current value of` unwraps only a current `known` value; it fails recoverably for `unknown`, `disputed`, or stale values instead of treating them as false. The `Whenever <name> is no longer current:` reaction is top-level and runs when a timed known value expires. Replacing the value reschedules expiry for the new fact. Expiry and source metadata do not prove the source's accuracy or refresh the information automatically. A property can state how long its knowledge stays current, for values that give no time of their own, and a reaction can watch that property on every thing of a kind:

```englishscript-dev
A customer has a debt status (known yes or no), considered current for 30 days.
There is a customer called Ann whose debt status is known no from "credit report".
Whenever a customer's debt status is no longer current:
  Say "Request an updated report for {the customer's name}.".
Wait for 31 days.
```

 The public tests are `tests/test_knowledge.py`.

### 18.11 Bounded proposals, reassessment, supervision, and schema upgrades

#### Ask for drafts, a typed plan, or a revision

`Propose N` asks for a list of exactly `N` distinct typed items. A malformed count, duplicate item, or wrong-shaped reply is retried with a complaint. The count is from 1 through 20, and a promise can rely on it.

```englishscript-dev
EnglishScript 1.41.
Propose 2 "Draft two distinct names." and let drafts (list of text) be the result.
Say the first of drafts.
```

With a listener that first replies `alpha` twice and then replies `alpha` and `beta`, this says `alpha` after two calls. The result is a model proposal, not verified evidence.

`Plan` requests one value of a declared type. An optional `where` condition checks the returned value deterministically and retries a bad reply.

```englishscript-dev
EnglishScript 1.41.
A delivery plan is a record with a load (number).
Plan "Plan this delivery." and let schedule (delivery plan) be the result where schedule's load is at most 10.
Say schedule's load.
```

With replies whose loads are `15` and `8`, the program says `8`. The limit constrains the load. It cannot establish that the plan is useful. A plan is only data: nothing changes until a sentence of the program uses it. To let only some people carry it out, put that in a verb with a rule such as `Only a dispatcher may load.` and call it inside `Acting as <person>:`. `Imagine N` returns a list like `Propose N` and marks its values imagined. `Revise` allows up to five rounds. Each accepted draft must keep every required term. You can supply quoted words or text variables. The program reads those variables once, before the first critique.

```englishscript-dev
EnglishScript 1.41.
Let draft be "ACME order 42 ships tomorrow".
Let order code be "42".
Revise draft using "accuracy and clarity" up to 3 rounds preserving "ACME" and the order code and let polished (text) be the result.
Say polished.
```

If a later draft drops `ACME` or the order code, the earlier valid draft survives. To compare acceptable drafts, end the request with `, scored by the number of items in the words of polished.` The highest score wins and the earlier draft wins a tie. For anything else that has to stay true, add a condition about the result, as in `and let polished (text) be the result where polished contains "42" and the length of polished is at most 40.` The first draft has to meet it too, a revision that breaks it is dropped, and a promise afterwards can rely on it. A score never turns a model’s opinion into verified evidence.

#### Retry a proposal with a typed fallback

`Propose until accepted` repeats its indented request and checks the named result against exact conditions. It allows 1 through 8 attempts. After the limit, `Otherwise` must assign the result variable a value of the same type or end the program. The rejected candidate is not available in `Otherwise`, and the fallback value is not rechecked by `Accept when`.

```englishscript-dev
EnglishScript 1.41.
Propose until accepted, at most 2 times:
  Ask the model "Propose a monthly schedule." about "the loan" and let plan (text) be the reply.
Accept when:
  plan is "complete".
Otherwise:
  Set plan to "officer-reviewed".
Say "{plan}".
```

If both replies are `short`, the program says `officer-reviewed` after two requests. Checks run in order and stop at the first failure. This lets an earlier check rule out zero before a later division. The next request includes the failed public condition, here `plan is "complete".` The compiler refuses protected or judge-based acceptance checks.

The fallback sets its own value. It can read `plan` after replacing it. A promise after the block must hold both when a reply passes and when the fallback continues. Even a check such as `offer is offer` cannot rule out an unreadable reply. A missing model or a failed fallback can still interrupt the program.

#### Remember a confirmed answer during this run

```englishscript-dev
A confirmed cache called Discounts maps text to percent.
Ask the model "Suggest a discount." and let rate (percent) be the reply.
Confirm rate with the user.
Try:
  Save confirmed rate for "standard" in Discounts.
If that fails:
  Say "No discount saved.".
Look up "standard" in Discounts and let saved rate be the result.
If saved rate is not nothing:
  Say saved rate.
```

A missing key gives `nothing`. A confirmed value can be looked up again without calling the model. If the user declines, the save fails and the program says “No discount saved.” Changing the suggestion clears its confirmation. An exact value such as `5%` can be saved directly.

The cache belongs to this chapter and this run. A failed `Try` and a completed `Suppose` restore the earlier entries. Restoring a public snapshot is refused if a confirmation has changed since the snapshot. Confirmation evidence does not follow a value through a procedure parameter by itself.

To use an approval inside a verb, share it around the call and ask for it by name inside the verb:

```englishscript-dev
EnglishScript 1.41.
A confirmed cache called Discounts maps text to percent.
To record a rate (percent):
  Reuse confirmation for the rate.
  Save confirmed the rate for "gold" in Discounts.
Ask the model "Suggest a discount." and let rate (percent) be the reply.
Confirm rate with the user.
With confirmation of rate:
  Record rate.
```

The approval covers this value, inside this block only. A changed value, a different guess that happens to be equal, or a call after the block is refused.

`Map each` looks up a whole list, in order. The block under it works out a value for each missing key:

```englishscript-dev
EnglishScript 1.41.
A confirmed cache called Discounts maps text to percent.
Save confirmed 10% for "gold" in Discounts.
Let tiers be a list of "gold" and "silver".
Map each tier in tiers using Discounts, at most 5 items, and let rates be the results:
  Ask the model "Suggest a discount." about tier and let rate (percent) be the reply.
  The answer is rate.
For each r in rates:
  Say r.
```

The limit is checked before the first request. Missing keys are worked out one at a time, and their values are not saved. Without a block, `Map each ... and let entries be the results.` gives entries with a `key`, a `value` and an `origin` of `confirmed_cache` or `missing`. A mapping can fail, so a verb that promises never to fail needs `Try:` around it.

#### Reconsider a stored assessment

Declare the assessment field with the standard record shape, then name the judged adjective, the evidence, and the field to update. `Reconsider` calls a judge and stores its result; it cannot be replaced by an ordinary write to the assessment field.

```englishscript-dev
EnglishScript 1.41.
An assessment of any value type is a record with:
  a value (value type).
  a likelihood (percent, if any).
  a fingerprint (text).
  an assessment time (text).
  a judge provider (text).
  a superseded mark (yes or no).

A transaction has an evidence statement (text) and a suspicion (assessment of percent, if any).
A transaction is suspicious according to a judge when:
  "It requests a secret."
  "It creates time pressure."
There is a transaction called T whose evidence statement is "Send your password now.".
Reconsider whether T is suspicious about T's evidence statement and set T's suspicion to the assessment.
```

The stored record includes the judge's value, evidence fingerprint, time, and provider. A later reassessment archives the previous one as superseded and asks the judge again. The subject named after `set` must be the same subject whose evidence was assessed. Reconsidering the same subject and field is limited to five calls per minute. To judge again whenever the evidence changes, write `Whenever a transaction's evidence statement changes, after 2 seconds of stillness, stopping any earlier run:` around the `Reconsider` sentence. The compiler refuses a program in which the new assessment sets off reactions that change the same evidence, because the judge would be asked again and again. The judgment is an opinion, not a proof that the predicate is true.

#### Restart a supervised worker within a bound

At the top level, `Supervise worker "<name>"` runs an independent worker body. The restart allowance is the maximum restarts during the stated failure window; the delay is the wait before another attempt.

```englishscript-dev
Supervise worker "feed" with up to 1 restart in 10 seconds, waiting 1 second between attempts:
  Say "attempt".
  Wait for 1 second.
  Wait for -1 seconds.
Wait for 5 seconds.
Say "done".
```

With the simulated clock, the worker starts twice, reports the failed negative wait after the restart allowance is used, and the main program continues to say `done`. Only recoverable worker failures are offered to the restart handler; nonrecoverable programming errors still fail the run. The worker finishes when its body completes, and then its handler is removed. This syntax supervises one named worker with a one-for-one restart policy; it is not a general cluster manager.

#### Supervise workers with dependencies

Declare each worker by name and put any dependencies in its header. The selected strategy determines which workers restart after a failure. Workers start in dependency order. The restart budget is shared across the group and applies within the stated sliding window.

```englishscript-dev
Supervise workers with up to 1 restart in 10 seconds, waiting 1 second between attempts, restarting the failed worker and every worker depending on it:
  Worker "feed":
    Say "feed".
    Wait for 1 second.
    Wait for -1 seconds.
  Worker "router" depending on "feed":
    Say "router".
    Wait for 5 seconds.
  Worker "audit":
    Say "audit".
    Wait for 5 seconds.
Wait for 4 seconds.
Say "done".
```

Here `feed` and `router` restart together, while `audit` keeps running. The other supported policies are `restarting only the failed worker` and `restarting every worker together`. A failure beyond the shared allowance stops that worker and invokes escalation; reaching a window boundary expires the old failure at that boundary. This is supervised asynchronous execution in one program run, not a durable process manager. `tests/test_supervision_groups.py` checks all three policies, dependency order, dependent restart, shared budget and boundary behavior.

A last part `If the restarts run out:` says what to do when the allowance is used up. It works for one worker and for a group. The failure is reported first.

```englishscript-dev
Let the alert (text) be "calm".
Supervise workers with up to 3 restarts in 1 minute, waiting 2 seconds between attempts, restarting only the failed worker:
  Worker "lab feed":
    Say "polling".
    Wait for -1 seconds.
  Worker "pager" depending on "lab feed":
    Every 5 seconds until the alert is "over":
      Say "page".
  If the restarts run out:
    Pause worker "pager".
    Set the alert to "critical".
Wait for 30 seconds.
Set the alert to "over".
Resume worker "pager".
```

`Pause worker "<name>".` ends what the worker is doing at its current wait. `Resume worker "<name>".` starts its body again from the beginning, with new local variables. Verbs and reactions can use both sentences. Pausing a worker that isn't running, or resuming one that isn't paused, does nothing. A paused worker stays paused when the others restart. The names have to belong to supervised workers of the program, which is checked before it runs. A worker can't pause itself, and nothing can be resumed inside `If the restarts run out:`, because it could fail and be resumed for ever.

A worker that fails leaves no half-made change: what it changed since its last wait is put back before it restarts. Changes from before that wait stay, and so does anything already said or sent. `tests/test_supervision_recovery.py` shows all of this on the simulated clock.

#### Upgrade a pinned dataset schema

An `Upgrade` block declares old and new record shapes, copies fields, and states the invariants that System 3 must check. The pin is made from the exact previous schema with the host helper `schema_pin`. Current mappings copy fields of the same supported type; the other special mapping is an optional scalar to a list of that scalar.

```englishscript-dev
Upgrade customer from version 1.0 to version 2.0 pinned "sha256:d7d05fa1db665bee9428654217752565a6fba19dab2461fbd7442ab3d13c865e":
  Previously, a customer had permanent id (text) and address (text).
  Now, a customer has permanent key (text) and location (text).
  Copy the previous "permanent id" to the migrated "permanent key".
  Copy the previous "address" to the migrated "location".
  By the end, the migrated "permanent key" is the previous "permanent id".
  By the end, the migrated "location" is the previous "address".
```

The pin above is `schema_pin("Previously, a customer had permanent id (text) and address (text).")`. Running the EnglishScript program does not migrate a dataset; the `migrate` command below or the host does. For a matching `Dataset`, `program.migrate(dataset, to_version="2.0")` returns a new dataset and leaves the input unchanged. Entity, source version, schema pin, record shape, and types must match exactly. If any record fails validation, the batch is refused without changing the original dataset. A numeric field can also be calculated from old numeric fields. State the expected mapping as an invariant so System 3 checks the formula before the host applies it:

```englishscript-dev
Upgrade bill from version 1.0 to version 2.0 pinned "sha256:43a3532c61bea8b0555e8c59ab467409dbdf6fff5660e0d0443155f500268865":
  Previously, a bill had permanent id (text) and amount (number).
  Now, a bill has permanent id (text) and original amount (number) and amount (number).
  Copy the previous "permanent id" to the migrated "permanent id".
  Copy the previous "amount" to the migrated "original amount".
  Calculate the migrated "amount" as the previous "amount" * 100.
  By the end, the migrated "permanent id" is the previous "permanent id".
  By the end, the migrated "original amount" is the previous "amount".
  By the end, the migrated "amount" is the previous "amount" * 100.
```

The pin is for the exact old schema shown. The expression uses exact arithmetic, so an old amount of `1.25` becomes `125`; the input dataset remains unchanged and a new record set is returned. Every new required field must be supplied, and every mapping or calculation must satisfy its `By the end` condition. Calculations are limited to supported, pure numeric or money expressions over declared previous fields. Unknown names, unproved expressions, missing invariants or a division that may divide by zero are refused. `tests/test_migration_calculations.py` checks exact calculations, source-data preservation and these refusal cases. See `tests/test_migrations.py` for supported types and optional-to-list handling.

Upgrades also support `money` fields, defaults (`Default the migrated "<field>" to <literal>.` and `Copy the previous "<src>" to the migrated "<dst>", or <literal> if nothing.`), conditional calculations (`Calculate the migrated "<field>" as <expr> if <cond>, otherwise <expr>.`), kept totals (`By the end, the total migrated "<dst>" is the total previous "<src>" [* <factor>].`), and chains of versions:

```englishscript-dev
Upgrade bill from version 1.0 to version 2.0 pinned "sha256:8de4c9b8f775281645095135282b8bf3d0743dd02d6e38db99ad2a67e5b255e3":
  Previously, a bill had permanent id (text) and amount (money) and note (text, if any).
  Now, a bill has permanent id (text) and amount (money) and fee (money) and note (text) and status (text).
  Copy the previous "permanent id" to the migrated "permanent id".
  Copy the previous "amount" to the migrated "amount".
  Copy the previous "note" to the migrated "note", or "none" if nothing.
  Default the migrated "status" to "open".
  Calculate the migrated "fee" as the previous "amount" * 2 if the previous "amount" is at least $10, otherwise the previous "amount".
  By the end, the migrated "permanent id" is the previous "permanent id".
  By the end, the migrated "amount" is the previous "amount".
  By the end, if the previous "note" is not nothing, the migrated "note" is the previous "note".
  By the end, if the previous "note" is nothing, the migrated "note" is "none".
  By the end, the migrated "status" is "open".
  By the end, if the previous "amount" is at least $10, the migrated "fee" is the previous "amount" * 2.
  By the end, if the previous "amount" is less than $10, the migrated "fee" is the previous "amount".
  By the end, the total migrated "amount" is the total previous "amount".
```

To upgrade a file of records without writing any Python, put the upgrades in `upgrades.english`:

```englishscript-dev
Upgrade customer from version 1.0 to version 2.0 pinned "sha256:b120caef5de11463e7eb9f78014ddf609be668564af9db508cf541f1f0b481a5":
  Previously, a customer had permanent id (text) and address (text, if any).
  Now, a customer has permanent id (text) and addresses (list of text).
  Copy the previous "permanent id" to the migrated "permanent id".
  Copy the previous "address" to the migrated "addresses".
  By the end, the migrated "permanent id" is the previous "permanent id".
  By the end, if the previous "address" is not nothing, the migrated "addresses" has at least 1 item.
  By the end, if the previous "address" is nothing, the migrated "addresses" has 0 items.
```

Then run `python -m englishscript migrate upgrades.english customers.json --to 2.0 --output new-customers.json`. The input is a JSON object with `entity`, `version`, `schema_pin` and a list of `records`. The command proves the upgrades, checks every record and writes a new file. It never changes the input or replaces a file that already exists, and it writes nothing if a proof or a record fails. Decimal numbers are read and written exactly. Several upgrades run one after another when `--to` names a later version. `tests/test_migrate_cli.py` covers the command.

The host can also review a change before applying it. In `englishscript._staged_migration`, put a versioned `make_record_set` in one ordinary global and call `stage_migration(program, world, slot, dataset)`. The proposal shows the old and new rows. `activate_migration(proposal)` rechecks the world snapshot, the original records and the proof, then replaces that global once. A failed installation rolls back. This path only copies or renames scalar fields in an idle, isolated world. It rejects shared records, active rules and callbacks. It does not reload code or update a database.


### 18.12 Snapshots, forgetting, and tensors

#### Inspect and reverse a change

A snapshot captures a world state. A patch describes the differences between that snapshot and the current world; its summary reports the kind and number of changes. Restoring, applying, and reversing a patch are changes to the world and remain subject to writer control.

```englishscript-standalone
Use structured English.
A dial has a reading (number).
Only calibrate may change a dial's reading after creation.
There is a dial called Gauge whose reading is 0.
To calibrate a dial:
  This verb changes only each dial's reading.
  Let saved be a snapshot of the world.
  Set the dial's reading to 1.
  Let patch be the differences from saved to the world.
  Say the summary of patch.             #> 1 field change
  Restore the world to saved.
  Apply patch to the world.
  Reverse patch on the world.
  Say the world is the same as saved.  #> yes
Calibrate Gauge.
```

An edit to a field the patch expects to change can cause a recoverable conflict. `If that fails because of a patch conflict:` handles it. An unrelated edit survives a reversal. At the top level a patch can also cover public variables, marks, and things that were made or removed. `Apply patch to held.` and `Reverse patch on held.` change a held snapshot and leave the world alone. `the differences from <snapshot> to <snapshot>` compares two of them. The source operations here change public stored fields under the same writer rules as an ordinary assignment, including rules inherited from a parent kind. A restore is a change like any other to a history rule: one that would raise a total that may never increase, cancel an order that was shipped, or take an item out of an append-only list is refused, and the world stays as it was. A restore also never rewinds what such a rule has already seen. Whole-world comparisons and summaries are unavailable if they could reveal protected data. Putting the world back changes what anyone can read, so private data may not choose which snapshot or patch a variable holds: none is kept under a private check, or picked by a private value. A program with forgettable fields cannot capture a snapshot. A program with a `Whenever` or a `Keep` anywhere in it cannot restore the world, or make or apply a patch, because what they did would be left behind. See [the proof example](PROOFS.md#what-does-reversing-a-patch-prove) for the conditions under which a reversal can be checked before running.

#### Correct a past fact and keep what was believed

A `historical` property keeps every value with two dates: when it took effect and when it was recorded.

```englishscript-standalone
Use structured English.
A worker has a historical salary (money).
There is a worker called Alice whose salary is $0.
Whenever a worker's salary is retroactively changed:
  Say "Check the pay since {the effective date}: {the worker's salary}".
Set Alice's salary to $80,000, effective on the date "2025-01-01", recorded on the date "2025-01-01".
Correct Alice's salary to $90,000, effective on the date "2025-01-01", recorded on the date "2025-01-15", by "Payroll".
#> Check the pay since 2025-01-01: $90,000
Say Alice's salary as of the date "2025-01-05".
#> $90,000
Say Alice's salary as of the date "2025-01-05", as recorded on the date "2025-01-10".
#> $80,000
Let fixes be the corrections of Alice's salary.
Say the number of items in fixes.
#> 1
```

`Correct` needs an earlier entry and an effective date no later than its recorded date. Without `recorded on`, the entry is recorded today. Recorded dates can't move backwards or lie in the future. `the history of Alice's salary` lists every entry. The reaction runs when a value takes effect before the day it was recorded, and nothing else is worked out again by itself. Write the reaction in the same file as the changes, above them. The history grows with every change, so use it for salaries and rates, not for counters.

Wherever a date stands here, it may be written out, held in a name (`effective on the day`), worked out (`as of 2 days after the day`) or `today`. Put a dated reading in brackets to go on with it: `(Alice's salary as of the date "2025-01-05" or else $0) + $5`. Kinds may use the same name for a historical property of their own.

A rule about a historical property (`A worker's salary is never more than $60.`) is about the current value, and every dated `Set` or `Correct` that changes it is checked. Such a property can't be dated ahead of today, because nothing would check the rule when the date came.

History is never rewound. `Restore the world` or a patch across a dated change is a patch conflict.

#### Estimate how often something followed

An estimate counts what happened after comparable cases, each over the same number of days:

```text
Let the return rate be an estimate, as known on the review date:
  Follow each order whose remedy is "express" for 90 days from its sent day, entered on its entry day.
  Look for purchases whose source is the order, dated by their day and entered on their entry day.
  The records are complete through the covered date.
  Require at least 30 cases.
```

- **A case** is one thing of the kind after `Follow each`. A record belongs to it through the property the `Look for` sentence names, such as `whose source is the order`.
- **The window** starts the day after the case's own day and includes the last day. A case counts only when its whole window has passed, by the date it is known on and by the day the records are complete. Until then it is `waiting`, whether or not something has already happened.
- **Each case counts once** for the chance, however many records it has.
- **What is known** is what was entered by the date after `as known on`. A record entered later doesn't change an estimate made as known before it, and an estimate known later counts it. `purchases whose entry day is more than the review date` lists what arrived since.
- **Too few cases** give no chance: it is `nothing`, never zero, and `the return rate's reason` says why. `the return rate's chance or else 25%` states your own assumption where you use it.

The value has these properties: `chance` (percent, if any), `mean` (money, if any), `cases`, `matched` (cases with at least one record), `amount` (their total), `waiting`, `late` (counted cases whose entry day is after their own day, so what was written about them was written after they began), `days`, `known`, `horizon` (the last day any window was judged by), `reason`, `changes` and `assumption`.

An estimate takes the records and their entry days as written, and its `assumption` says so. To check that against an earlier review made in the same run, add this sentence to the later one:

```text
  List what arrived since the first review and let the arrivals be the list.
```

`the arrivals` then lists the records entered after the first review was known, up to this one's date, that fall in a case's window. The later review's `changes` counts them and the cases that have been added, and says whether the first review would still come out the same. If it would not, a case or record dated before it was added, removed or given another date after it was made. Both reviews must follow the same cases for as long, and look for and average the same records.

For money, add one of these sentences after `Look for`:

```text
  Average the value of those purchases for each order.
  Average the value of those purchases for each order that has one.
```

The first is the mean over every case. The second is the mean over only the cases with a record, and needs at least the required number of those. The mean is rounded to the nearest cent, while `amount` and the counts stay exact.

So that an estimate can be made again, the days, the link, the amount and the properties that choose the cases must be `permanent`. Cases are chosen by permanent properties compared with values written out, joined with `and whose`: a filter that rests on something learned later, such as an adjective or a list made from what happened, is refused. Correct a record by entering another: removing one changes what an earlier estimate would count. No sentence writes a permanent property after its thing is made, so only a record entered late (counted in `late`) can carry hindsight.

An estimate is a rate seen in a group. It is not verified evidence, `--prove` doesn't treat it as known, and the difference between two groups doesn't show what a remedy causes. An estimate can't use a private property, to choose its cases, to find their records or to average them, because anyone may read what it counted. See [the two remedies](../examples/service_desk/late_delivery_remedies.english).

#### Forget an optional field

```englishscript-standalone
Use structured English.
A person has a forgettable note (text, if any).
There is a person called Alice whose note is "private".
Forget Alice's note.
```

The field becomes `nothing`. Once forgotten, the field cannot be filled again, even if a surrounding `Try` rolls back. A forgettable field can only be copied straight into another forgettable field, and it can't be shown, sent or made historical. A verb or worked-out value may be handed one to read and decide by, but not if it could show, store, send or pass on what it was handed, or if it may be rewritten or comes from a library. A role view can't show it or anything worked out from it, since `Forget` can't reach a copy kept there. This guarantee concerns live, controlled program storage. It says nothing about external systems or earlier exports.

Forgetting a field also forgets every copy made from it, including copies of copies and copies of an earlier value:

```englishscript-standalone
Use structured English.
A patient has a forgettable history (text, if any).
There is a patient called Alice whose history is "asthma".
There is a patient called Bob whose history is nothing.
Set Bob's history to Alice's history.
Forget Alice's history.
Let report be the erasure report for Alice's history.
```

The report reads:

```text
Erasure report for patient's history (retention epoch 2):
Erased in program storage (2 total): field: 2.
Not checked (outside program reach): files already written, replies already sent, external services, and backups.
```

`the last erasure report` gives the newest one. The report counts what was erased without repeating it, and names what the program can't check. A copy given a new value of its own is kept. A copy expires no later than the value it came from. `Forget Alice's history, preserving only anonymous aggregate counts.` does the same thing and says in words that the counts in the report stay.

`forgettable` and `expiring after` work with or without `Use structured English.`; the property is declared on one `A <kind> has ...` line.

For automatic expiry, write `A code has a forgettable digest (text, if any), expiring after 5 minutes.` Replacing a live value starts a new five-minute interval on the program clock. If an ordinary `Try` rolls that change back at minute four, the original value still expires at minute five. A `Try` that holds changes across a wait cannot write an expiring field or create an entity with a nonempty expiring field.

#### Check tensor shapes

The tensors library is opt-in. Tensor names bind actual runtime values, while a shape assertion can be checked separately by the proof system.

```englishscript-standalone
EnglishScript 1.25.
Use the tensors library.
Let X be a matrix of size 2 by 3 filled with 2.
Let W be a matrix of size 3 by 2 filled with 3.
Let Y be X @ W.
In every case, shape(Y) is 2 by 2.
```

The shape obligation holds for this example. Tensor calculations use approximate values, so the shape proof leaves numerical accuracy open.

A Python host can pass `backend="xdsl"` to `matmul`, `add`, `multiply`, `transpose`, `relu`, `relu_gradient` and `softmax` in `englishscript.libraries.tensors`. With the `mlir` and `llvm` extras installed, the calculation is written as MLIR loops, checked by xDSL, compiled to machine code and run in the same process. A compiled calculation is kept for later calls with the same shapes. With only the `mlir` extra it runs in xDSL's interpreter, up to 65,536 steps. The default backend loads neither.

A Python host can also train a layered network in one compiled kernel, with the slopes worked out by reverse-mode differentiation:

```python
from englishscript.native.tensor_training import Layer, train

layers = [Layer([[0.4, -0.3], [0.2, 0.9]], [0.0, 0.0], "tanh"), Layer([[0.5], [-0.8]], [0.0], "sigmoid")]
result = train(layers, [[0, 0], [0, 1], [1, 0], [1, 1]], [[0], [1], [1], [0]], rate=1.0, rounds=5000)
result.layers, result.losses
```

The activations are `relu`, `sigmoid`, `tanh` and `exp`; the losses are `squared error` and `cross entropy`. `batch=` splits the examples into equal parts. For another shape of model, build it from `Graph` in the same module and ask for its `gradients`.

With the `gpu` extra as well, `train` and `evaluate` take `device="graphics card"`, and so does a function that runs the same differential equations from many starts:

```python
from englishscript.native.ode_kernels import solve_many

starts = [{"angle": step / 1000, "speed": 0} for step in range(100_000)]
ends = solve_many({"angle": "speed", "speed": "0 - sin(angle) - drag * speed"}, starts,
                  duration=10, steps=500, parameters={"drag": 0.1}, device="automatic")
```

`"automatic"` runs a small part of the work on both devices and keeps the faster one. A start whose numbers grow past the largest number ends as `None`.

A graphics card works with 32-bit numbers, which carry about 7 digits, so its answers differ slightly from the processor's. For that reason nothing moves there unless you ask, and exact numbers and money never do. It pays off when the work stays on the card for many rounds or many starts. A single tensor operation spends more time being copied than calculated: `backend="webgpu"` runs one, but the default is faster.

A calculation can take matrices of any size. Name the sizes in the heading, and the body is checked once for all of them:

```englishscript-standalone
EnglishScript 1.25.
Use the tensors library.
To work out attention from Q (matrix of n × d_k), K (matrix of m × d_k), and V (matrix of m × d_v), giving (matrix of n × d_v):
  Let A be softmax((Q @ Kᵀ) / √d_k).
  The answer is A @ V.
Let X be a matrix of size 2 by 3 filled with 1.
Let Y be a matrix of size 4 by 3 filled with 2.
Let Z be a matrix of size 4 by 5 filled with 7.
Let R be attention from X, Y, and Z.
In every case, shape(R) = 2 × 5.
```

`a matrix of n by d_k` means the same as `matrix of n × d_k`. Two different names are two different sizes, so a body that only works when `n` and `m` are equal is refused. A size name counts as a whole number of at least 1 in the body. The answer's stated size is checked against the body, and each use must give one size to each name: passing a matrix with 4 columns where another says 5 is refused before running, naming both. The body holds `Let`, shape promises, other such calculations and `The answer is`. Sizes cover vectors and matrices, not deeper stacks. The prover knows shapes, not the range of the numbers.

To give a matrix its numbers, write `Let X be a matrix of size 2 by 2 with values 1, 2, 3, 4.` The library also has `sigmoid`, `tanh`, `gelu`, `silu`, `leaky relu of`, `layer norm of`, `row sum of`, `row mean of`, `row max of` and `elementwise product of A and B`. `In every case, the shape of X is 2 by 2.` is the same promise as `shape(X) is 2 by 2`.

### 18.13 Measured calculations and text grammars

#### Work out a rate of change

The calculus library requires EnglishScript 1.24 or later. One question returns a symbolic formula as text. The other returns an approximate `real` that the next calculation can use.

```englishscript-standalone
EnglishScript 1.24.
Use the calculus library.
Let the formula be "x^2 + 3*x".
Let the derivative be the symbolic derivative of the formula for "x".
Let the slope be the approximate slope of the formula for "x" at 4.
For example, the derivative is "2 * x + 3".
For example, the slope is at least 10.99.
For example, the slope is at most 11.01.
```

The formula uses a limited arithmetic grammar with named variables, powers and elementary functions. The numerical calculation carries the rate of change alongside each value. It can refuse a point where the derivative is undefined. Compare an approximate answer to bounds.

The symbolic antiderivative is `nothing` when the library knows no formula for it. The approximate definite integral is a separate question with a visible number of steps, so an estimate is never presented as a formula.

```englishscript-standalone
EnglishScript 1.24.
Use the calculus library.
Let wave (text, if any) be the symbolic antiderivative of "sin(2*x)" for "x".
Let product (text, if any) be the symbolic antiderivative of "x * exp(x)" for "x".
Let bell (text, if any) be the symbolic antiderivative of "exp(-(x^2))" for "x".
Let area be the approximate definite integral of "exp(-(x^2))" for "x" from 0 to 1 with 100.
For example, wave is "-cos(2 * x) / 2".
For example, product is "x * exp(x) - exp(x)".
For example, bell is nothing.
For example, the area is at least 0.7468.
For example, the area is at most 0.7469.
```

It handles polynomials, powers, `sin`, `cos`, `exp`, square roots, products of a polynomial with one of these, and a function whose inner rate of change is also a factor. The antiderivative of `1 / x` is `log(x)`, which is for positive `x`. Partial fractions and inverse trigonometric answers are not covered.

#### Calculate motion over a stated interval

The dynamics library assumes constant acceleration for one interval. Keep the units on the inputs and the duration visible.

```englishscript-standalone
Use structured English.
Use the dynamics library.
Let the velocity be 3 metres per second.
Let the acceleration be 4 metres per second per second.
Let the duration be 1 second.
Let the position be the resulting position from 2 metres with the velocity under the acceleration for the duration.
For example, the position is 7 metres.
```

The calculation uses exact fractions. An interval can last from zero to 24 hours. A boundary counts as reached even if the position just touches it and turns back. Each calculation returns a value. The program decides when to assign the new position and velocity or advance the clock. These calculations describe the idealized motion only.

For a user-written differential equation, `the simulated value of "<rate>" for "<state>" from <initial value> over <duration> at <step>` numerically integrates the rate, which must have dimensions of state per time. It returns approximate `real` values using fourth-order Runge–Kutta; the step must be positive, with at most 100,000 steps over at most 24 hours. From 50,000 steps on, and if the `mlir` and `llvm` extras are installed, the steps run as one compiled loop that gives exactly the same numbers.

```englishscript-dev
EnglishScript 1.24.
Use the dynamics library.
Use the calculus library.
Let growth be the simulated value of "state / duration" for "state" from 1 over 1 second at 0.1 seconds.
Let decay be the simulated value of "-state / duration" for "state" from 1 over 1 second at 0.1 seconds.
Let combined be growth + decay.
Say "{the growth}; {the decay}; {the combined}".
```

This says `2.718279744135166; 0.3678797744124984; 3.0861595185476642`. These are approximate values from two independent simulations and their sum. `tests/test_dynamics_ode.py` checks typed rates, convergence, sampled crossings and solver bounds.

When the acceleration is a formula, ask whether the simulated path crosses a boundary. The formula can use `position`, `velocity`, `t`, `metre` and `second`.

```englishscript-standalone
Use the dynamics library.
Let reached be the simulated boundary crossing of 0.5 metres from 0 metres with 1 metre per second under "-position / second ^ 2" over 3 seconds at 0.1 seconds.
Let too far be the simulated boundary crossing of 1.5 metres from 0 metres with 1 metre per second under "-position / second ^ 2" over 3 seconds at 0.1 seconds.
For example, reached is yes.
For example, too far is no.
```

The search looks inside each step, so a path that crosses and comes back between two samples counts. If it cannot tell, it stops with an error that asks for a smaller step. The answer is about the simulated path. That path drifts from the true motion by the solver's error, so a boundary that the motion only just reaches needs a small step and a margin.

#### Let things change continuously

A car drives at 10 metres per second and brakes when it passes 20 metres. Say how fast each property changes, and react when one passes a limit:

```englishscript-standalone
Use the dynamics library.
A car has a position (approximate length), a velocity (approximate speed) and a braking (acceleration).
Continuously for each car:
  Its position changes at its velocity.
  Its velocity changes at its braking.
Whenever a car's position becomes more than 20 metres:
  Say "{the car} starts to brake".
  Set the car's braking to -5 metres per second per second.
Whenever a car's velocity becomes at most 0 metres per second:
  Set the car's velocity to 0 metres per second.
  Set the car's braking to 0 metres per second per second.
There is a car called Red whose position is 0 metres, whose velocity is 10 metres per second and whose braking is 0 metres per second per second.
Simulate every car for 6 seconds with a step of 0.01 seconds.
If Red's position is at least 29.99 metres and Red's position is at most 30.01 metres:
  Say "Red stopped after about 30 metres".
#> Red starts to brake
#> Red stopped after about 30 metres
```

The units are checked before anything runs, so `Its position changes at its braking.` is refused. Simulated values are rounded, so they are declared `approximate` and must be rounded before they become exact numbers. All things move on one clock. A limit passed between two steps is found, and its `Whenever` runs at that moment, in the order things were made if several happen together. The rules about things are checked at every step and every event, and a broken rule undoes the whole simulation. If the simulation can't tell whether a limit was passed, it stops with an error that asks for a smaller step.

A rate can use the thing's own properties, variables and constants, but not other things. `Whenever ... changes`, `Keep` and historical properties can't follow a continuous property; use a limit instead. A simulation runs all at once: it doesn't wait in real time, and the prover assumes nothing about its result. It describes the stated rates only, so the safety of a real machine needs tests on the machine. A simulation of 100 things with about 100 events takes several seconds.

For probability calculations, `independent sum of` combines two sources with matching units. Normal distributions add their means and variances and need an exactly rational combined standard deviation. Discrete and uniform distributions can be mixed. A discrete delay plus a Normal one is also accepted. Reusing a source or adding Normal and Uniform distributions is refused.

```englishscript-dev
EnglishScript 1.25.
Say P(independent sum of Normal(10 minutes, 3 minutes) and Normal(20 minutes, 4 minutes), 35 minutes).
```

This gives a Normal distribution with mean 30 minutes and standard deviation 5 minutes. The program reports an analytical lower bound.

A parcel may wait for the next collection. What is the chance that the wait plus an independent handling delay takes at most three minutes?

```englishscript-dev
EnglishScript 1.25.
Let delay be Discrete(0 minutes at 25%, 2 minutes at 75%).
Say P(independent sum of delay and Uniform(0 minutes, 2 minutes), 3 minutes).
```

The answer is exactly `5/8`. Handling always fits if collection is immediate. After a two-minute wait, only half of the handling times fit. The weights in `Discrete` must be literal percentages that total 100%.

`Mixture` is for one amount that follows different patterns on different days. This commute usually takes half an hour, but on two days in five it is longer and less certain. When is the latest safe departure?

```englishscript-standalone
EnglishScript 1.25.
Let commute be Mixture(Normal(30 minutes, 5 minutes) at 60%, Normal(50 minutes, 10 minutes) at 40%).
Find a departure (time between 0 minutes and 120 minutes) where:
  P(commute, 120 minutes - departure) >= 95%.
Maximize the departure.
If none exists:
  Fail because "No departure is early enough.".
For example, the departure is at least 58 minutes.
For example, the departure is at most 59 minutes.
```

The answer rounds towards safety, by less than a millionth of a unit. A chance that a judge gave can't be used as a weight, an outcome or a distribution. `Find` refuses a rule about a range of numbers that it can't turn into a linear one.

#### Group a list by a shared value

A depot sends one batch to each destination. Each batch includes every parcel for that city, in the order in which it was added.

```englishscript-standalone
Use structured English.
A delivery is a record with a destination (text).
When the program starts:
  Let manifest be an empty list of deliveries.
  Let parcel be a delivery whose destination is "Leeds".
  Add parcel to manifest.
  For each batch of the manifest grouped by destination:
    In every case, the number of items in batch's items is at least 1.
    In every case, for every delivery in batch's items, the delivery's destination is batch's key.
    Let city be batch's key.
    Let count be the number of items in batch's items.
    Say "{city} receives {count}.".  #> Leeds receives 1.
```

The loop visits destinations in the order they first appear. An empty list produces no batches. At the start of each visit, the prover checks that the batch has at least one delivery and that every delivery goes to the same destination. With a running count that starts at zero, adding the size of each unchanged batch proves that the final count equals the length of the manifest. Removing deliveries can empty a batch and invalidate that proof.

#### Read text with a grammar

A grammar belongs to its file. The first rule describes the whole input. Each part of a successful parse has a symbol, its matched text, an alternative number and a list of smaller parts.

```englishscript-standalone
Use structured English.
A grammar for part codes matches:
  A code is one or more letters followed by "-" followed by one or more digits.
Let the tree be the parse of "ABC-123" with part codes.
For example, the tree's symbol is "code".
```

The parser tries different lengths for a run of digits or letters. It needs one complete reading. No match, two readings or a work limit raises a recoverable problem. A rule can start with itself, directly or through other rules, when one of those rules has an alternative that can match on its own. A round of rules that never reads any text is refused. Use `looks like` for a single pattern.

`<text> matches the grammar for <name>` is a condition. It holds when the text has one complete reading. It can hold a model's reply to the grammar, so the parse that follows has text it can read. A reply that does not fit is asked for again with the rules attached.

```englishscript-standalone
A grammar for calls matches:
  An expression is a call or a member or a name.
  A call is an expression followed by "()".
  A member is an expression followed by "." followed by a name.
  A name is one or more letters.

Try:
  Ask the model "Which call opens the door?" and let the line (text) be the reply where the line matches the grammar for calls.
  Let the tree be the parse of the line with calls.
  Say the tree's text.
If that fails:
  Say "No usable call.".   #> No usable call.
```

### 18.14 Policies and decisions

#### Make one exception to an existing policy

Name the earlier yes-or-no policy after `follows`. The new policy keeps its input roles, refusals and default. The compiler checks the combined rules for conflicting answers.

```englishscript-standalone
Use structured English.
An expense has an amount (money).
Policy for whether approval needed of an expense:
  Refuse when the expense's amount is less than $0 because "Check the amount".
  If the expense's amount is less than $50, the answer is no.
  Normally, the answer is yes.
Policy for whether travel approval needed of an expense follows approval needed, except that:
  If the expense's amount is less than $250, the answer is no.
There is an expense called Fare whose amount is $100.
For example, the approval needed of Fare is yes.
For example, the travel approval needed of Fare is no.
```

To change a default, write `Replace the default rule with:` and indent one `Normally` rule beneath it. Each policy can follow one earlier policy, up to two levels deep. The original policy keeps its original answers.

#### Describe a kind by its differences

`behaves like` gives a new kind everything that describes another one, and `except that:` lists what differs.

```englishscript-standalone
EnglishScript 1.41.
A standard plan has a storage limit (number) and a monthly price (USD).
A standard plan starts with a storage limit of 10 and a monthly price of $0.
A standard plan is roomy when its storage limit is at least 500.
A standard plan's storage limit is provably never less than 1.
The yearly price of a standard plan is 12 * its monthly price.

A premium plan behaves like a standard plan, except that:
  it starts with a storage limit of 1,000 and a monthly price of $20.
  its yearly price is 10 * its monthly price.
  it also has a manager (text, if any).

There is a premium plan called Gold.
Say Gold's yearly price.
Say whether Gold is roomy.
#> $200
#> yes
```

- Properties, starting values, adjectives, worked-out properties and rules carry over. Verbs, relations and `Whenever` sentences do not.
- An exception starts with `it` or `its`. It can give starting values, add a property, or replace an adjective, a worked-out property or the rules about a property.
- Each rule is checked again for the new kind. If an exception breaks a `provably` rule, the program is refused.
- The two kinds are separate. A premium plan cannot be used where a standard plan is asked for.
- Both descriptions belong in the same file, and the new kind comes after everything that describes the old one.

#### Agree on a value

Everyone's requirements must hold. Preferences help choose among the remaining values. The two `Call` lines name the variables the rest of the program can read.

```englishscript-standalone
Use structured English.
Find agreement for delivery day from 1 through 14:
  Alice wants the delivery day to be at least 3.
  Bob wants the delivery day to be at most 12.
  Alice prefers the smallest delivery day.
  Bob prefers the largest delivery day.
  Balance everyone's preferences.
  Let chosen day be the result.
  Let objections be the conflicts.
In every case, the chosen day is 7.
For example, the number of items in objections is 0.
```

The compiler searches the declared integers. It scores each preference from zero to one and averages each person's scores. By default it maximizes the lowest average, then the sum of the averages, then chooses the smaller value. Days 7 and 8 tie here, so day 7 wins. To change priorities, write `Give priority to Alice, then Bob.` or `Satisfy the most preferences.`

The result has type `number, if any`. If the requirements conflict, the result is `nothing`. The objections list gives one conflict that becomes feasible when any one listed requirement is removed. An agreement can cover one or two integers with up to 256 possible values each, eight participants and 32 requirements and preferences combined. A requirement can constrain either value or their sum. For two results, name each target explicitly, as in `Let chosen quantity be the result for quantity.` The promise above checks the chosen day. It makes no general claim about fairness.

The ends of a range and the amounts people want can also be values the program works out, including money, percentages, times and measures. Such an agreement is settled when the sentence is reached, and it can stand inside a verb. `in steps of` says which values are offered. Without it, the step is one.

```englishscript-standalone
EnglishScript 1.41.
A buyer has a budget (money).
There is a buyer called Alice whose budget is $1,000.
Let the floor be $800.
Find agreement for price from $700 through $1,200 in steps of $10 and delivery day from 1 through 14:
  Alice wants the price to be at most Alice's budget.
  Bob wants the price to be at least the floor.
  Alice prefers the smallest delivery day.
  Bob prefers the largest price.
  Let agreed price be the result for price.
  Let agreed day be the result for delivery day.
  Let objections be the conflicts.
If the agreed price is not nothing:
  Say the agreed price.
Say the number of items in the objections.
#> $1,000
#> 0
```

The prover treats the result of such an agreement as unknown.

#### Compare possible accounts of the same world

A snapshot records one possibility. Evidence rules out candidates without changing the live order. An action qualifies only if its requirement holds in all surviving snapshots.

```englishscript-standalone
Use structured English.
A parcel has a status (text).
There is a parcel called Order whose status is "delivered".
Let the first report be a snapshot of the world.
Set Order's status to "returned".
Let the second report be a snapshot of the world.
Let delivery cases be these realities:
  "At the address" uses the first report.
  "At the depot" uses the second report.
Keep the realities in delivery cases where the status of Order is "delivered", according to "Signed receipt".
Let safe choices be the actions appropriate in every reality in delivery cases:
  "Close the order" requires the status of Order to be "delivered".
  "Arrange delivery" requires the status of Order to be "returned".
For example, the number of items in safe choices is 1.
For example, Order's status is "returned".
```

The result here contains only "Close the order". The live order still says "returned". If evidence rules out every possibility, `Try` can handle the problem. A set accepts at most 16 snapshots from the same world. Printing, exporting or comparing sets uses only the surviving labels in order. An action check reads public stored fields. It neither performs the action nor turns a report into verified evidence.

An action can also be a few steps. Each one is tried in every remaining reality, and the live world stays as it was. It fits if nothing fails, no rule about the things is broken, and every `Safe when` condition holds afterwards. Say what to do when nothing fits everywhere:

```englishscript-standalone
Use structured English.
A shop has a cash (USD).
A shop's cash is never less than $0.
There is a shop called Corner whose cash is $40.
Let the low count be a snapshot of the world.
Set Corner's cash to $120.
Let the high count be a snapshot of the world.
Let counts be these realities:
  "Till count" uses the low count.
  "Bank record" uses the high count.
Let choices be the actions appropriate in every reality in counts:
  "Refund in full":
    Subtract $60 from Corner's cash.
  "Refund half":
    Subtract $30 from Corner's cash.
  Safe when Corner's cash is at least $5.
If no single action fits every reality:
  Say "Count the till again.".
For each choice in choices:
  Say choice.
Say Corner's cash.
#> Refund half
#> $120
```

The steps can't ask anyone, reach the web or files, or read private or forgettable fields, and nothing they say is shown. The answer is a list of names, as uncertain as the snapshots. Carrying one out is up to the program.

#### Decide whether a question is worth asking

An investigation plan takes the probabilities, costs and possible earnings you declare. It recommends the first question and reports the expected gain over acting immediately, after costs.

```englishscript-standalone
Use structured English.
Within an allowance of $2:
  Plan investigations, giving the next question (text, if any) and the expected gain (money):
    The prior for "wet" is 50%.
    The prior for "dry" is 50%.
    "Water" earns $0 under "wet".
    "Water" earns $10 under "dry".
    "Wait" earns $10 under "wet".
    "Wait" earns $0 under "dry".
    "Check soil" costs $1.
    "Damp" has a 90% chance under "wet" when "Check soil".
    "Damp" has a 10% chance under "dry" when "Check soil".
    "Dry" has a 10% chance under "wet" when "Check soil".
    "Dry" has a 90% chance under "dry" when "Check soil".
    Search at most 10 states.
  For example, the next question is "Check soil".
  For example, the expected gain is $3.
```

Without a reading, either choice earns $5 on average. Following the reading earns $9 on average. Subtract the $1 cost and the original $5 expectation to get a $3 gain. Planning spends nothing. If asking cannot improve the decision after costs, the question is `nothing` and the gain is zero.

To look ahead, write `Consider up to 2 questions.` and state `Assume results are conditionally independent given the cause.` This allows each answer to change which question comes next. The maximum depth is four. Exceeding the search limit or computing a gain that includes a fraction of a cent raises a recoverable problem before either result is stored. These estimates depend on the declared model.

#### Look ahead before choosing an action

Publishing immediately earns two points. Asking for review costs one point now and earns five at publication. How far ahead should the decision look?

```englishscript-standalone
EnglishScript 1.36.
Look 2 steps ahead from "draft", giving the next action (text, if any) and the score (number, if any):
  State "draft" is safe.
  State "reviewed" is safe.
  State "published" is safe and terminal.
  "Publish now" takes "draft" to "published" and earns 2 because "The draft is usable".
  "Ask for review" takes "draft" to "reviewed" and earns -1 because "Review takes time".
  "Publish" takes "reviewed" to "published" and earns 5 because "Review improves accuracy".
  Search at most 10 states.
For example, the next action is "Ask for review".
For example, the score is 4.
```

At one step the program would choose to publish immediately. At two steps it sees the benefit of review. The search stops at a terminal state or at the stated depth. It skips unsafe states and rejects routes that get stuck before either stopping point. A route can still run into trouble beyond the search depth. Equal scores use action names in alphabetical order to break ties.

The program only recommends a first action. It does not carry it out. Both variables are `nothing` when no safe route reaches a stopping point. Running out of search space raises a recoverable problem before either variable is set. The host result records each step, its stated reason and where the search stopped. The prover treats these decisions as unknown.

Instead of a table, the options can be ordinary steps that are tried on the world itself. Leave out the starting state:

```englishscript-standalone
Use structured English.
A company has a cash (USD) and a debt (USD).
There is a company called Acme whose cash is $60 and whose debt is $0.
Look 3 steps ahead, giving the first action (text, if any) and the outcome (money, if any):
  Each step:
    Subtract $50 from Acme's cash.
  Stay safe when Acme's cash is at least $0.
  Option "wait" does nothing.
  Option "borrow early":
    If Acme's cash is less than $50:
      Fail because "The bank lends only to a company with $50 in hand.".
    Add $100 to Acme's cash.
    Add $110 to Acme's debt.
  Option "borrow late":
    Add $100 to Acme's cash.
    Add $140 to Acme's debt.
  Score by Acme's cash - Acme's debt.
  Search at most 120 states.
Say "{the first action}, ending at {the outcome}".
Say Acme's cash.
#> borrow early, ending at -$100
#> $60
```

Waiting costs nothing today, but the cheap loan is gone tomorrow. An option is dropped where it fails, breaks a rule about the things or leaves a `Stay safe when` condition. `Reward by` adds an amount at every step, `Stop when` ends a path early, and `Use "borrow late" at most 1 time.` limits an option. A step may use `today` and change a historical property, but it can't read a file, ask a model or draw a random number, itself or through a verb. There can be 8 options, 10 steps and 2,000 states. The plan is only as good as the steps that describe the future, and the real world stays as it was.

#### Plan cash or stock over a year

When everything but the borrowing is known in advance, a plan can cover up to 365 days:

```englishscript-standalone
Use structured English.
Look 90 days ahead for cash, giving the outcome (text), the first draw (money, if any), the draws (list of money), the price (money, if any), and the first bad day (number, if any):
  Start with $1,000.
  Keep at least $0.
  Every day, spend $20.
  On day 60, receive $500.
  Credit line up to $100 per day, at most $2,000 in total, costing 5%.
Say "{outcome}: borrow {the first draw} today, at a price of {the price}".
#> planned: borrow $0 today, at a price of $15
```

The plan borrows as little and as late as the limits allow, which is also the cheapest way to stay above the floor. `costing 5% per day` charges for every day the money is owed. `Keep at most` sets a ceiling, and `With daily flows <list>.` takes one amount for each day. If no plan works, the outcome is `nothing works` and `the first bad day` says when it goes wrong. Write `for stock` to plan orders in numbers instead of money.

Amounts are exact, and a cash plan works in whole cents. There is one source to draw from, and the plan never pays it back. It believes the flows it is given, so plan again when they change. Results made from private amounts stay private. The prover treats a plan as unknown.

#### Check a proposed transfer

```englishscript-standalone
A report is a kind of thing.
A report lives on the server for a transfer plan.
A report may travel from the server to the archive in a transfer plan.
There is a report called Summary.
The transfer plan for Summary from the server to the archive is permitted.
```

The last sentence asks the compiler to check this plan against every declaration, even one that appears later. Replace the permission with `A report may never leave the server in a transfer plan.` and the plan fails to compile. A nested object or a possible subtype can also prevent a transfer. These checks cover explicit plans for named things. To run a program in several places, see [below](#run-one-program-in-several-places).

#### Run one program in several places

`lives on` says where the things of a kind are kept, and `On the server:` says where sentences run. Going from one place to another can fail, so a crossing stands inside a `Try` that says what happens in `a network outage`.

```englishscript-standalone
A catalog has a title (text) and a stock (number).
A catalog lives on the server.
A payment card has a code (text).
A payment card lives on the payment service.
A payment card may never leave the payment service.
There is a catalog called Main whose title is "Potion" and whose stock is 5.

To buy a quantity (number):
  Let the status (text) be "pending".
  On the customer device:
    Try:
      On the server:
        Subtract the quantity from Main's stock.
        Set the status to "reserved, {Main's stock} left".
    If that fails because of a network outage:
      Set the status to "offline".
  Say the status.

Buy 2.
#> reserved, 3 left
```

`lives on` keeps the thing itself in its place, while its values may be read back. `may never leave` holds back the values too, and everything worked out from them: the program doesn't compile if one could reach another place, `Say`, a file, a model or a failure message. The rule comes before the first sentence that uses the kind. A `Whenever` that watches something kept in that place runs there, so it may use them. That one of their values changed is as hidden as the value, so `Whenever Ann's limit changes:` may change and send no more than `If Ann's limit is 5:` may. It also covers a broader kind: if a senior clerk may never leave the server, `For each clerk:` can only stand there, while a plain clerk said by name can be used anywhere. To give away a single decision, write `Release <name> as public because "<reason>".` in the place that owns it.

Whoever sends a request is told whether it was carried out. So a request doesn't compile if private data could make the other side fail: a division by a private number, say, or a rule about a private property that the request could break.

A problem that the other place meets is the same problem here. If the server says `Fail because "the till is shut".`, then `If that fails because of a failure:` catches it and `the problem` is `the till is shut`; a broken rule arrives as a broken rule, and a kind of problem the program names keeps its name. `a network outage` means that the place couldn't be reached, or that its answer was lost on the way.

What another place has carried out stays done. A `Try:` around the crossing that fails later, or a race that is lost, takes back what was changed here, but not what the other place did, because the other place has already answered. If it should be undone, say so in `If that fails:`, with a crossing that makes up for it.

`On the server:` means the same in a verb as in the sentence that uses the verb: it crosses from the place where the verb is used, and stays put if that is the server already. The `Try` may stand in the verb or around its use. A `Whenever` runs on the place where what it watches lives. When a `Try up to 3 times:` starts again, a request that sends the same as before gets the answer it had, and any other is a new request.

`On the server, keyed by the order code:` names a request yourself. A place that has already answered a request under that name sends the same answer again and does nothing, whoever asks and whatever the request says, so choose names that others can't guess. The name goes to the other place, which keeps it, so private data can't be one.

On one computer, `python -m englishscript` plays all the places itself. To run them apart, build one part for each place:

```bash
python -m englishscript shop.english --build-places built
python -m englishscript._location_build serve built --place server --port 8080 --state-file server.json
python -m englishscript._location_build run built --place "customer device" --peer "server=http://127.0.0.1:8080"
```

Each part holds only the sentences and crossings its place needs, so changing something private at the bank changes nothing in the customer's part. What a sentence says or asks under `On the server:` appears where the server runs, not on the customer's screen, and the build lists those lines. The build prints which lines went where, and which no place needs; a check of what the whole program did, such as `Expect Main's stock to be 3.`, is among those. A number in a public sentence is public: it goes to every place that uses the sentence. The build stops at a sentence whose place it can't decide, and at a value that changes and is needed in two places. To set a place up elsewhere, copy its own folder.

The customer device also gets a web page in `built/customer_device/web`. When a reply gets lost and `Try up to 3 times:` asks again, the server gives the same answer without doing the work twice, even after a restart. Another device, another run or another visit to the page is a new request, even when it says the same. The parts talk over plain HTTP, so put a server that adds HTTPS in front of them outside your own network.

Numbers, amounts, measures, texts, dates, choices, records, lists and sets can be sent from one place to another, and arrive exactly as they were, `1 / 3` included. A thing or a map can't: send the properties that are needed, or a list of records. The web page can't yet receive a record, a set or a choice that carries values.

A program that uses chapters is built the same way. Each place gets the same files with only the sentences it needs, such as `built/server/program.english` and `built/server/stock.english`, and `This chapter shares only` lists only what is left there. A chapter that a place doesn't need isn't mentioned in its part, not even by name. The build doesn't yet divide a pinned chapter, a constitution, a program with a `project.english`, or chapters used with Spanish or structured sentences; it says which it found.

Some promises can't be kept once a program is split, so the build refuses the program and says why. A property that expires is one, since a served place's clock stands still between requests. A `Within an allowance` or `authorize` around a crossing whose far side charges is another, since the limit stays at its own place. So is a verb that only some may use, when it is carried out at one place for somebody who is acting at another. `Whenever everything has settled:` is refused because no single place can tell. A permission goes wherever its verb goes; one that no part runs is left out, and the build says so. `Install` is carried out where the program begins, so a verb that another place uses can't be revised that way.

A forgettable property stays at the place where its thing lives, and so does every copy of it. `Forget` is carried out there, also from another place: `On the server:`, `Forget Ada's address.` If the server can't be reached, the program is told so and nothing is forgotten. What is forgotten stays so when the rest of the request fails, and after a restart with `--state-file`. In such a program the logs leave out what was sent and answered, since a log would outlast the promise. A name given with `keyed by` is kept, so don't put there what should be forgotten.

When a verb says `This verb works only when the amount is more than $0.` and sends the amount to another place, that place checks it again on every request, since anybody could send one. A check made before the request in any other way, such as an `If` or a `Require`, is made only by the sender. A served place also doesn't know who is asking. So `--build-places` refuses a request that rests on that: one that does something `Acting as` someone, lends or takes back a permission, undoes a step, forgets something (or removes a thing that holds what can be forgotten), or changes what a `may` rule asks about, itself or through a `Whenever` it sets off. Where that is all right, as on a network that only your own people can reach, say so at the top level with `Anyone who reaches the front desk may act there.` Whoever reaches the front desk can then do all of it. The build says what that is, and `--describe` and `--certificate` list the sentence. A program run as one needs none of this.

A served place carries out one request at a time, and each one either happens whole or not at all. Between requests it carries nothing out, so a reaction there with `has been ... for ...` or `, after ... of stillness` (section 9.5) is refused by the build, and so is one that uses `Wait` or `Every`. A reaction that waits only for an answer, as from a model or from another place, is allowed: the place answers the request once the reaction has ended, so the next request already sees what it did. When a request is refused (a rule would be broken, something fails, its reply or the state file can't be written, or it reaches `Stop.` or `End the program.`), the things, the values, what the rules have learned and what was charged are as they were before it. As with a failed `Try`, what it had already sent, written or had done at another place stays done, and stays charged.

With `--state-file`, a place keeps the fields and stored adjectives of the things the program makes, what its history rules have learned, so `may never decrease` and `once shipped, never cancelled` still hold after a restart, and which reactions with `, only the first time` have run. A property that refers to a thing, such as a book's keeper, refers to the same thing again; if the program no longer makes that thing, the place doesn't start and names it. Things made while serving and public variables are not kept yet, so a place that can change them doesn't start with a state file. The file holds private values in plain text, so it is created readable only by its owner; keep it that way. It is replaced whole after each change. A place doesn't start from a file that is damaged, or whose values break a rule; it names the thing and the rule, leaves the file as it was, and you either change the rule or start with another `--state-file`. A rule the file doesn't know, because the file is older or the rule is new or reworded, starts from the saved values, and the place says so.

#### Write a program in Spanish

A program whose first line is `Este programa está escrito en español.` is read as Spanish. Running, proving, testing and formatting it work as usual. It can't be built into an executable yet.

```bash
python -m englishscript examples/tienda_es.english
python -m englishscript examples/tienda_es.english --translate-to en
```

[LANGUAGES.md](LANGUAGES.md) lists the Spanish sentences beside the English ones. A sentence it doesn't list is refused.
