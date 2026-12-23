JavaScript and Java share four letters, a year of birth and a family of brackets, and not much else. One checks almost nothing before a program runs. The other checks the types and then takes your word for the rest. EnglishScript is far smaller and far slower than either, and nobody should build a product in it. It is set beside them here because they are the two languages most people meet first, and because the comparison shows plainly what strict English buys and what it costs.

## One program, three times

A bank with two accounts and one rule: no account may go below nothing. Money is paid from one to the other, the rich are counted, a check is made, and a payment that would break the rule is tried and refused.

### EnglishScript

```englishscript-run
An account has a balance (money).
An account's balance is never less than $0.
An account is rich when its balance is at least $1,000.

There is an account called Ada whose balance is $1,200.
There is an account called Bo whose balance is $40.

To pay an amount (money) from a giver (account) to a taker (account):
  Subtract the amount from the giver's balance.
  Add the amount to the taker's balance.

Pay $300 from Ada to Bo.
Say "{the number of rich accounts} rich."
Say "Ada has {Ada's balance} and Bo has {Bo's balance}."
For example, the total balance of all accounts is $1,240.

Try:
  Pay $500 from Bo to Ada.
If that fails:
  Say "Refused. {the problem}"
```

```output
0 rich.
Ada has $900 and Bo has $340.
Refused. That would break a rule: "An account's balance is never less than $0."
```

### JavaScript

```javascript
class Account {
  #cents;
  constructor(name, cents) {
    this.name = name;
    this.balance = cents;
  }
  get balance() { return this.#cents; }
  set balance(cents) {
    if (cents < 0) throw new RangeError("An account's balance is never less than $0.");
    this.#cents = cents;
  }
  get rich() { return this.balance >= 100_000; }
}

const ada = new Account("Ada", 120_000);
const bo = new Account("Bo", 4_000);
const accounts = [ada, bo];

function pay(cents, giver, taker) {
  giver.balance -= cents;
  taker.balance += cents;
}

const dollars = (cents) => "$" + (cents / 100).toLocaleString("en-US");

pay(30_000, ada, bo);
console.log(`${accounts.filter((account) => account.rich).length} rich.`);
console.log(`Ada has ${dollars(ada.balance)} and Bo has ${dollars(bo.balance)}.`);
console.assert(accounts.reduce((sum, account) => sum + account.balance, 0) === 124_000);

try {
  pay(50_000, bo, ada);
} catch (problem) {
  console.log(`Refused. ${problem.message}`);
}
```

### Java

```java
import java.math.BigDecimal;
import java.util.List;

final class Account {
    final String name;
    private BigDecimal balance;

    Account(String name, String balance) {
        this.name = name;
        setBalance(new BigDecimal(balance));
    }

    BigDecimal balance() {
        return balance;
    }

    void setBalance(BigDecimal value) {
        if (value.signum() < 0) {
            throw new IllegalStateException("An account's balance is never less than $0.");
        }
        balance = value;
    }

    boolean isRich() {
        return balance.compareTo(new BigDecimal("1000")) >= 0;
    }
}

public class Bank {
    static void pay(BigDecimal amount, Account giver, Account taker) {
        giver.setBalance(giver.balance().subtract(amount));
        taker.setBalance(taker.balance().add(amount));
    }

    public static void main(String[] args) {
        var ada = new Account("Ada", "1200");
        var bo = new Account("Bo", "40");
        var accounts = List.of(ada, bo);

        pay(new BigDecimal("300"), ada, bo);
        System.out.println(accounts.stream().filter(Account::isRich).count() + " rich.");
        System.out.println("Ada has $" + ada.balance() + " and Bo has $" + bo.balance() + ".");

        var total = accounts.stream().map(Account::balance).reduce(BigDecimal.ZERO, BigDecimal::add);
        if (total.compareTo(new BigDecimal("1240")) != 0) {
            throw new AssertionError("The total is " + total);
        }

        try {
            pay(new BigDecimal("500"), bo, ada);
        } catch (IllegalStateException problem) {
            System.out.println("Refused. " + problem.getMessage());
        }
    }
}
```

The JavaScript was run with Node and says the same lines. The Java is written for Java 17 and was not compiled for this page: there was no Java on the machine that built it.

| What a reader has to get through | EnglishScript | JavaScript | Java |
| --- | --- | --- | --- |
| Lines that are not blank | 16 | 30 | 45 |
| Words | 117 | 124 | 172 |
| Marks that are not English punctuation: `{ } ( ) [ ] ; = < > + - * / & \| ! ? :` | 11 | 106 | 158 |

The number of words is about the same in the first two. Sentences are not shorter than code. The difference is in the marks. EnglishScript's eleven are the brackets round each kind of value, such as `(money)`, and the colons that open a block. Marks inside quotation marks were not counted in any of the three.

The English version also says five things that the other two leave to habit.

- **Money is a kind of value.** `$300` is money, and adding a plain number to it is refused. The JavaScript keeps cents in an ordinary number and writes its own function to print them. The Java builds a `BigDecimal` from text each time.
- **The rule is a sentence of its own.** It is stated once and holds for every change, wherever the change is made. In the other two it lives inside a setter, and it holds for as long as every change remembers to go through the setter.
- **The roles are named.** `Pay $300 from Ada to Bo.` says who gives and who receives. In `pay(30_000, ada, bo)` only the order says so, and swapping the last two is still a correct call in both languages. JavaScript goes further: `pay(ada, 30_000, bo)` runs without complaint and leaves Bo's balance as the text `4000[object Object]`. Java refuses that one, because the types are wrong.
- **The check is part of the program.** `For example` stops the program if it does not hold. JavaScript's `console.assert` only prints a message, and the Java has to throw by hand or bring in a testing library.
- **A failed attempt is undone.** When something inside `Try` fails, every change made inside it is put back. In the other two, whatever `pay` did before it failed stays done unless the programmer writes the undoing.

## Where they part company

Six small questions, put to all three. In each, JavaScript and Java have an answer fixed by a rule that the reader has to know. EnglishScript's answer is usually to refuse and ask.

### Mixing kinds of value

|  | Written | What happens |
| --- | --- | --- |
| JavaScript | `"5" + 1` / `"5" - 1` / `"$300" + 5` | `"51"` / `4` / `"$3005"` |
| Java | `"5" + 1` / `int n = "5";` | `"51"` / Refused before it runs: the types do not fit. |
| EnglishScript | `Add 5 to Gawain's purse.` | Refused before it runs, with the correction. |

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

JavaScript converts one value into the other's kind and carries on. Java refuses most mixtures but still lets `+` join text to anything. EnglishScript has numbers, money, percentages and text, and mixes none of them.

### Tenths

|  | Written | What happens |
| --- | --- | --- |
| JavaScript | `0.1 + 0.2` / `0.1 + 0.2 === 0.3` | `0.30000000000000004` / `false` |
| Java | `0.1 + 0.2` / `new BigDecimal("0.1").add(new BigDecimal("0.2"))` | `0.30000000000000004` / `0.3` |
| EnglishScript | `0.1 + 0.2` | `0.3`, exactly |

```englishscript-run
Let the sum be 0.1 + 0.2.
Say "0.1 + 0.2 is {the sum}."
For example, the sum is 0.3.
```

```output
0.1 + 0.2 is 0.3.
```

Both of the others store a number in binary, where a tenth has no exact form, and Java offers an exact kind of number to those who ask for it. In EnglishScript every number is an exact fraction. That is the right choice for money and a costly one for speed.

### A value that may not be there

|  | Written | What happens |
| --- | --- | --- |
| JavaScript | `robin.mount.speed + 1` / `robin.mount?.speed + 1` | Stops while running: `TypeError: Cannot read properties of undefined (reading 'speed')` / `NaN`, and the program goes on |
| Java | `robin.mount.speed + 1` | Accepted by the compiler. Stops while running with a `NullPointerException`. |
| EnglishScript | `Robin's mount's speed + 1` | Refused before it runs, until the program has checked that Robin has a mount. |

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

Java has `Optional`, and JavaScript has `?.`, and careful programmers use them. Neither language makes anyone do so. Here the words `if any` in the description of a knight are what oblige the check.

### “And” with “or”

|  | Written | What happens |
| --- | --- | --- |
| JavaScript | `door \|\| key && bell` | Read as `door \|\| (key && bell)`, because `&&` binds tighter. Nothing says so. |
| Java | `door \|\| key && bell` | The same reading, by the same rule. |
| EnglishScript | `the door is yes or the key is yes and the bell is yes` | Refused until brackets say which reading is meant. |

```englishscript-refused
Let the door (yes or no) be yes.
Let the key (yes or no) be no.
Let the bell (yes or no) be no.

If the door is yes or the key is yes and the bell is yes:
  Say "Come in."
```

```refusal
Meaning (line 5):

    If the door is yes or the key is yes and the bell is yes:
                                         ^^^

  This mixes "and" with "or", so it can be read two ways:
    (1) (the door is yes or the key is yes) and the bell is yes
    (2) the door is yes or (the key is yes and the bell is yes)
  Put brackets round the part that belongs together.
  The rule: "And" and "or" are not mixed without brackets, and a "not" before "and" or "or" needs brackets to say how much it turns round. (See section 6.)
```

A rule of precedence is a decision made in advance about what you meant. It is right most of the time. An English sentence with “and” and “or” in it really can be read two ways, so the compiler asks.

### The same as

|  | Written | What happens |
| --- | --- | --- |
| JavaScript | `0 == ""` / `0 === ""` | `true` / `false` |
| Java | `new String("a") == new String("a")` / `new String("a").equals(new String("a"))` | `false`: it asks whether they are one object / `true` |
| EnglishScript | `If the count is the word:` | Refused: a number cannot be compared with text. |

```englishscript-refused
Let the count be 0.
Let the word be "".

If the count is the word:
  Say "The same."
```

```refusal
Kinds of value (line 4):

    If the count is the word:
       ^^^^^^^^^^^^^^^^^^^^^

  I can't compare a plain number with text: the count is a plain number, and the word is text.
  The rule: only values of the same kind can be compared, and only numbers, money and percentages can be more or less than each other. (See section 6.)
```

Each of the other two has two ways to ask whether things are equal, and the short one is the surprising one. EnglishScript has the word `is`, and it means one thing.

### Which one is “it”?

|  | Written | What happens |
| --- | --- | --- |
| JavaScript | `this.name` | Depends on how the function was called, not on where it was written. A method handed to something else to call loses its `this`. |
| Java | `this.name` | Always the object the method belongs to. |
| EnglishScript | `its name` | Allowed when exactly one thing is in view. Refused when there are two. |

```englishscript-refused
A knight has a purse (money).
A dragon has an age (number).

To send a knight against a dragon:
  Say "{its name} sets out."
```

```refusal
Meaning (line 5):

    Say "{its name} sets out."
          ^^^

  "its" can be read two ways here:
    (1) the knight's name
    (2) the dragon's name
  Say which one, such as "the knight's name".
  The rule: a pronoun (it, its, they, them, their) points at the one thing in view, so there has to be exactly one. (See section 5.1.)
```

## JavaScript and Java beside each other

The two are often confused because of the name, which was a piece of marketing in 1995. They were made in the same year by different people for different jobs, and they have grown toward each other since without meeting.

|  | JavaScript | Java | EnglishScript |
| --- | --- | --- | --- |
| First appeared | 1995, at Netscape, to script web pages | 1995, at Sun, for programs that run anywhere | 2023 as an experiment with a language model; this compiler since |
| A program is made of | Statements and expressions, in braces | Classes that hold methods, in braces | Sentences, one to a line, with indented blocks |
| Types | Belong to values, and are looked at while running | Declared or worked out for every variable, and checked before running | Written in brackets where a kind is described, worked out elsewhere, and checked before running |
| Checked before it runs | That it can be parsed | Types, names, and that declared failures are handled | That every word has a meaning, that every sentence has one reading, the kinds of value, and that a value which may be missing has been looked for |
| A missing value | `null` and `undefined`, found when used | `null`, found when used | `nothing`, allowed only where `if any` says so, and checked before use |
| Objects | Prototypes, with classes written over them | Classes, interfaces and inheritance | Kinds with properties, adjectives, sub-kinds (`is a kind of`), tagged unions (`is one of:`), and encapsulated UI components (`Inside each`) |
| Doing two things at once | One thread and a queue of events; promises | Threads | Live `async`/`await` (including Pyodide in the browser): `Wait`, `At the same time`, `Meanwhile`, `Whichever finishes first`, debounced `after ... of stillness`, and `stopping any earlier run`. `For each ... at the same time:` can use several cores in an executable, when the result provably stays the same |
| Splitting a program up | Modules, with `import` and `export` | Packages, and `public` or `private` on each member | Chapters and books with explicit sharing (`This chapter shares only ...`) and Go-style aliases (`Use the billing chapter as billing.`) |
| Tests and rules | In libraries | In libraries | In the language: `For example`, `never`, `always`, and compile-time promises (`In every case`, `--prove`) |
| Where it runs | Every browser, and servers | The Java virtual machine | Wherever Python does, in a browser through WebAssembly, and as [an executable](native.html) that needs no Python |
| Speed | Fast: compiled as it runs | Fast: compiled as it runs | Slow. Its SHA-256 manages about 300 bytes a second. An executable is faster, for the programs that can be built into one. |
| Size of the language | Large, and it has grown every year | Large | No longer small. [The grammar](reference.html) is one very long page. |

The plainest difference between the two is when they find a mistake. Java finds a great many before the program runs, at the price of saying everything twice: once for the compiler and once for the reader. JavaScript finds them when the line is reached, or does not find them and produces `NaN`.

## What EnglishScript takes from each

**From Java, the habit of checking first.** A property has a declared kind, a sentence that does not fit is refused before anything runs, and the refusal names the place. EnglishScript carries the habit into two places Java leaves alone: a value that may be missing, and a phrase that can be read two ways.

**From JavaScript, the lack of ceremony.** A program can be one line, there is nothing to declare before saying something, and it runs in a web page. [The page written in English](todo.html) is the nearest thing here to what JavaScript was made for.

|  | Hello, world |
| --- | --- |
| JavaScript | `console.log("Hello, world.");` |
| Java | `public class Hello { public static void main(String[] args) { System.out.println("Hello, world."); } }` |
| EnglishScript | `Say "Hello, world."` |

**From neither, the sentence.** Both of the others are written in a notation and read by people trained in it. EnglishScript is written in the reader's language, and spends its strictness on making sure that what the reader understands is what will happen.

## Modern ergonomics: beside Go and TypeScript

Modern web and backend apps lean on maps, sets, discriminated unions, deterministic cleanup (`defer` / `finally`), dates, JSON, reusable components, and cancellable async. EnglishScript expresses each of those directly in strict English — [see the Demos page](demos.html) and [live Async & Components App](async_demo.html) for full runnable examples:

| Everyday pattern | Go / TypeScript | EnglishScript |
| --- | --- | --- |
| Typed map & safe lookup | `stock["lantern"] ?? 0` | `the entry for "lantern" in stock or else 0` |
| Deduplicated set & membership | `new Set(["a", "b"]); tags.has("a")` | `Let tags be a set of "a", "b".` / `If "a" is in tags:` |
| Discriminated union | `type State = { kind: "ready"; count: number } \| ...` | `A loadstate is one of:` + `ready with a count (number).` |
| Cleanup on exit | `defer cleanup()` / `try { ... } finally { ... }` | `Try: ... Either way:` |
| Sorting & projection | `items.toSorted(...).map(x => x.label)` | `the label of each item in (items in order of due)` |
| A list worked out from another | `prices.filter(p => p >= 20).map(p => p * 2)` | `the list of price * 2 for each price in prices where price is at least $20` |
| Units | A library | `A metre (plural metres) is a unit of length.` / `A speed is a length per time.` |
| Reusable component & keyed list | React / Svelte component + `key={item.id}` | `Inside each taskrow:` + `Keep a taskrow for each open task:` |
| Debounced cancellable async | `setTimeout` + `AbortController` | `Whenever Query is changed, after 250 milliseconds of stillness, stopping any earlier run:` |

## What they can do that it cannot

- **Run fast.** Either of them is far quicker. EnglishScript turns each sentence into a Python function and counts in exact fractions. A program can be [built into an executable](native.html), but not one that asks a model, shows a page, or uses files or the web.
- **Call on other people's work.** Each has hundreds of thousands of published libraries. EnglishScript ships eleven built-in libraries (`calculus`, `decisions`, `dynamics`, `page`, `random`, `sandbox`, `service`, `system`, `tensors`, `vulkan`, `web`), maps, sets, dates, units, JSON, and web bundling, without an external package registry.
- **Be debugged at industrial scale.** They have steppers, profilers and mature IDE ecosystems. EnglishScript has a linter, a prover, a language server, a playground, a trace of each sentence (`--trace`), a page that explains one decision (`--decision`) and a report on slow loops (`--report-perf`). It has no debugger that steps through a program.
- **Grow to millions of lines.** Programs of a million lines exist in both. EnglishScript now supports qualified chapter aliases and encapsulated components for multi-file apps, though its largest programs are thousands of sentences rather than millions.

So this is not a contest, and the table above should not be read as one. JavaScript and Java are tools for building things. EnglishScript is an argument, with a working compiler attached, about one question they both answered early and never reopened: whether a program has to be written in a notation that its eventual readers cannot read. [The treatise](./) makes that argument at length.
