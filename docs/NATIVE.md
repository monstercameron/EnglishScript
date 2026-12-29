# Building an executable

`python -m englishscript native` turns a program into one executable. The people who run it need neither Python nor EnglishScript.

```bash
python -m englishscript native program.english -o program
```

The executable prints what the interpreter prints. A problem has the same words, the same line and the same exit code. When the translation can't promise that for a sentence, it builds nothing and names the line.

You need Clang or Zig. `pip install ziglang` is enough. The program can be a `.english` file, a project folder or its `project.english`.

| Option | What it does |
|---|---|
| `-o`, `--output PATH` | Where to write the executable. |
| `--backend {c11,llvm,lean}` | `c11` is the default and takes whole programs. `llvm` takes the smaller scalar subset (numbers, money, yes or no, text, branches, loops and simple verbs). `lean` builds through Lean and leaves out the rule checks that Lean proves unnecessary. |
| `--optimize {O0,O1,O2,O3,Os,Oz}` | How hard the C compiler works to make the program fast. The default is `O0`, which builds quickly. |
| `--target TRIPLE` | Builds for another system. |
| `--compiler COMMAND` | Which Clang or Zig to use. |
| `--workers N` | Shares out sums over a range among up to 64 workers. |
| `--emit-source PATH` | Also writes the generated source. |
| `--emit-object PATH` | Writes an object file. It needs `llvmlite`. |
| `--report-perf` | Says what the compiler made faster and what stopped it (for programs lowered through the optimizing C11 or LLVM path; not supported with `--backend lean`). |

## What it translates

- numbers of any size, money, dates, times, measures, text, lists, sets, maps and records;
- things with properties, adjectives, rules, subkinds and `No two ...` rules;
- verbs, worked-out values and properties, chapters and examples;
- `If`, `Repeat`, `While`, `For each`, `Try` (with retries and everything it puts back), and `Suppose:` (without returning a value);
- `Whenever` and `Keep` (one-way);
- questions to the person at the keyboard;
- `Wait`, `Wait until`, `Every`, `Meanwhile`, `At the same time`, `Whichever succeeds first`, `Try within` and `Try while`, on the real clock;
- libraries written in English, seeded randomness from the random library, and the parts of the system and dynamics libraries that only work something out.

`For each ... at the same time:` runs on several cores when the compiler can prove that the result stays the same and there is enough work. `ES_WORKERS=1` in the environment turns that off. `ES_SIMULATED_TIME=1` lets a program that waits run through without waiting, which helps when you test it.

## What it refuses

Programs written in Spanish, questions to a model, judges, the page and tensors libraries, reading and writing files, the web, randomness without a seed, supervised workers, work with a name (`Meanwhile, as "the lullaby":`), live upgrades, two-way linked values, undoing named steps, undecided questions, effect providers, allowances, permissions, assumptions, lifecycles, history rules, threshold reactions and values that expire. The message names the first one it finds:

```
Native build error: The native build doesn't support asking a model on line 3 yet.
```

It also refuses a few shapes of work done at the same time, where the executable would differ from the interpreter:

- a sentence that leaves, such as `Stop.`, `The answer is ...` or `End the program.`, in work done at the same time;
- an `Either way:` in such work that can be given up;
- a time limit inside another `Try`, or in a verb, that its own `Try` doesn't handle;
- a waiting `Try` or a race that sets off a `Whenever`, while other work may set off the same one.

For example:

```
Native build error: The native build doesn't support "Stop." in a sentence done at the same time as others on line 3 yet.
```

In a program with private information, the words of a failure leave out values, as they do in the interpreter. Only the plain C11 build does this, so such a program is refused with `--backend llvm` or `lean`, `--workers`, `--emit-object` or `--report-perf`.

## Checking before a build

```bash
python -m englishscript targets program.english --for interpreter,c11,llvm,web,static
```

This says which targets the source fits, and names each sentence that stops one, with the sentence that uses its chapter. It uses the same translation as the builds, and builds, runs and downloads nothing. It exits with 1 if a target is blocked, and `--json` gives the same report as data.

- A missing C compiler is reported separately from a sentence that a target can't take.
- A target without a check, such as `wasm`, is `unknown`.
- With `--target TRIPLE` it still checks only the source. It never says that a program ran on that machine.
- After a blocked sentence it sets that sentence and what depends on it aside and looks further. It says when others may still be hidden.
- What a page shows is known only by running the program, so the build still checks it for private and hidden text.

## Building for another system

With `ziglang`, no other tools are needed:

```bash
python -m englishscript native program.english -o app --compiler "python -m ziglang cc" --target aarch64-linux-musl
```

| Target | Runs on |
|---|---|
| `aarch64-linux-musl` | Linux on ARM, any distribution |
| `aarch64-linux-gnu` | Linux on ARM with glibc |
| `x86_64-linux-musl` | Linux on Intel and AMD, any distribution |
| `aarch64-windows-gnu` | Windows on ARM |
| `x86_64-windows-gnu` | Windows on Intel and AMD |

On ARM64 Linux, the tests build for all five and run both ARM Linux ones. The other three are built and inspected, but not run.

## How it works

`englishscript/native/c_program.py` writes C from what the compiler already knows about each sentence. `runtime/es_program.c` holds the parts that every program shares.

- **Numbers** stay exact. A small one takes 16 bytes. One that outgrows them becomes an exact number of any size.
- **Memory** is given back as soon as nothing uses a value. There are no pauses to collect it.
- **`Try`** keeps a list of every change and undoes them in reverse order.

A program that goes through many things of one kind, such as `For each active account:`, keeps each property in a column of its own (`englishscript/native/_columns.py`). Adding to a sum of money or counting then handles several things in one step. The compiler chooses this by itself when every property is a number, money, a percentage, a yes or no, a choice or another kind, and the program stays within the columnar subset.

A long list that a variable holds grows in place. Inside `Try`, or when the list is a property, each `Add` copies it, which is slow for very long lists.
