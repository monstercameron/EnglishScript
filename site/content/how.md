## The short answer

The EnglishScript compiler is ordinary Python, about 223,000 lines of it, and it needs nothing else installed. A browser cannot run Python. It can run WebAssembly, and the Python interpreter itself has been compiled to WebAssembly by a project called [Pyodide](https://pyodide.org). So an interactive page downloads a Python interpreter, hands it the compiler's files, and calls it.

One thing is easy to get wrong, so it is worth saying plainly. **Nothing here translates Python into WebAssembly.** The interpreter, which is written in C, is what was compiled. It then reads the compiler's Python files exactly as they are in the repository, byte for byte, and runs them the way Python on your own computer would.

The same is true one level up. **In the browser, your EnglishScript program is not turned into WebAssembly either.** The compiler turns each sentence into a small Python function, and the interpreter runs those. On your own computer there is a second way: `python -m englishscript native` [builds an executable](native.html) that needs no Python.

## The layers

| Layer | What it is | Role |
| --- | --- | --- |
| 1. **Your sentences** | What you write (`"A dragon has an age (number)."`) | Plain EnglishScript source |
| 2. **The EnglishScript compiler** | Python source and bytecode (7.1 MB zipped) | Reads each sentence, checks it, and runs or proves it |
| 3. **The Python interpreter (Pyodide)** | WebAssembly (10.1 MB) | CPython, written in C, compiled once by its makers |
| 4. **The browser's WebAssembly engine** | Part of every modern browser | Runs the interpreter at near the speed of the machine |
| 5. **The page** | Finished HTML and CSS, with a script where the page has controls | Shows the text at once, and loads Python only where it is needed |

*Only the Python interpreter (Pyodide) is WebAssembly. The compiler above it is Python source and bytecode, and your program is plainer still.*

## What happens when you press Run

Pages that only hold text, such as this one and the grammar, never load Python. Pages with examples to try show their text first and fetch Python when you press *Run* or *Prove*. The treatise, the playground, the to-do page and the studio have controls that need Python from the start, so they fetch it by themselves.

The first program you run on a page goes through six steps:

1. **The interpreter is fetched.** A small script is loaded from jsDelivr, a public file server. It fetches the interpreter (`pyodide.asm.wasm`) and Python's standard library, and the browser compiles the WebAssembly into machine code.
1. **The compiler is fetched.** The page downloads one zip file with the Python files of the `englishscript` package, each with its bytecode beside it so that Python need not compile it again.
1. **The files are unpacked into a pretend disk.** The interpreter has a file system that exists only in the tab's memory. The zip is unpacked there, and that folder is put on Python's search path, so `import englishscript` works as it does anywhere.
1. **A short bridge is defined.** A few dozen lines of Python connect the page and the compiler. On the pages of this site the bridge starts `site/main.english`, the program that this website is.
1. **Your program is passed in.** JavaScript passes your program text in. Python compiles it, runs or proves it, and returns what happened: each line said, each question asked, or the compiler's refusal.
1. **The page writes it out.** JavaScript or the page library updates the page.

Steps one to four happen once per tab. After that, pressing *Run* is only steps five and six, which is why the second run feels instant.

The heart of the standalone engine is short. This is from `docs/play/engine.js`, trimmed a little:

```text
const py = await loadPyodide({ indexURL: PYODIDE });
const response = await fetch("play/englishscript.zip");
py.FS.mkdirTree("/site");
py.unpackArchive(await response.arrayBuffer(), "zip", { extractDir: "/site" });
py.runPython(BRIDGE);                  // defines play() and check() in Python
const play = py.globals.get("play");   // a Python function, callable from JavaScript

const result = JSON.parse(play(source, "run", JSON.stringify(replies)));
```

## What “compile” means here

The word is used loosely on this site, so here is exactly what the compiler does to a program. There are two stages, both in Python.

**The lexer** splits the text into sentences, one to a line, and each sentence into words, numbers, quoted text and punctuation. It also works out which sentences are indented under which.

**The compiler** then goes through the sentences once, in order. For each one it does three things together: it works out which of the sentence forms this is, it checks that every word has exactly one meaning at that point, and it builds a Python function that will carry the sentence out. A sentence such as

```text
Add 5 to the total.
```

becomes, in effect, this:

```text
lambda env: env.set("total", env.get("total") + 5)
```

No sentence is carried out until every sentence has been through this, which is why a mistake on the last line is reported before the first line runs. Running the program is then nothing more than calling those functions in order.

In the browser and in the default command-line run, there is no bytecode of EnglishScript's own, and no WebAssembly is made from your program. A stricter name for that path would be a *checker that builds closures*. What makes it deserve the word is the checking: it settles every name, every pronoun, every type and every compile-time promise before anything happens.

On the command line, EnglishScript also compiles to native machine code:

- **Executables.** `python -m englishscript native` turns a whole program into C and compiles one executable with Clang or Zig. It gives the same output and the same problems as the interpreter. A sentence it can't translate is refused by line number: questions to models, judges, web pages, files and the web are among them, as is named background work. It also refuses a waiting `Try` or a race that would set off a `Whenever` which other work may set off too, because the executable would run it twice. Two narrower ways go through LLVM, for programs that only calculate, and through Lean, which leaves out rule checks that Lean proves unnecessary. See [Building an executable](native.html).
- **Parts of a program as machine code.** With optional extras installed, rewritable verbs with loops, network training and long simulations are compiled while the program runs, and training can use a graphics card. `For each ... at the same time:` can use several cores, in an executable and on a Python without the global lock, when the result provably stays the same. `--report-perf` says how each loop runs.

Here is a native C build run on the command line:

```text
$ cat account.english
An account has a balance (money).
An account's balance is never less than $0.
There is an account called Ada whose balance is $120.
Subtract $45 from Ada's balance.
Say "Ada has {Ada's balance}."

$ python -m englishscript native account.english -o account
Built C11 program at account.

$ ./account
Ada has $75.
```

## Questions, without stopping the page

The to-do list asks for commands. At a terminal that is easy: the program stops and waits for a line. A web page cannot do that. Python here runs on the page's one and only thread, and a program that sat waiting would freeze the whole tab, input box included.

The page gets round this with a trick that only works because EnglishScript programs are predictable. When a program asks a question that nobody has answered yet, it is stopped, and the page shows what it said so far with an input box. When you answer, **the program is run again from the top**, this time with your answer supplied. Ask a second question and it runs a third time, with both answers.

For deterministic programs (like the to-do list, which reads no live clock and draws no unseeded random values), every run says the same things up to the point where the new answer is used. You see one continuous conversation. The cost is that an interactive program gets a little slower with each answer, which only matters for the heaviest example. Programs that use `today`, `Wait`, or unseeded randomness do not replay identically on every run.

## Files that are not really files

When the to-do list writes `todo.txt`, it writes to that pretend disk in the tab's memory. The page copies the files a program leaves behind and puts them back before the next run, so the list is still there when you run the program again. It is gone when you reload the page. Nothing is written to your computer and nothing is sent anywhere.

## Checking as you write

The playground underlines mistakes while you type. A third of a second after you stop, it passes the whole program to `check`, which compiles it without running it and returns every problem with its line and its place in the line. The page draws the underlines on a layer beneath the text box, so that they sit exactly under the letters.

## What it costs

These sizes were measured in December 2026. The interpreter is Pyodide 0.26.4, and its files travel compressed.

| What is fetched | Size |
| --- | --- |
| The Python interpreter, as WebAssembly | 10.1 MB |
| Python's standard library | 2.3 MB |
| The script that starts the interpreter | 1.2 MB |
| The EnglishScript compiler | 7.1 MB zipped, 20.4 MB unpacked |
| The chapters and documents of this site | 1.9 MB |

- **The first run is slow to start.** The interpreter and the compiler are several megabytes each, which is why the pages that only hold text load neither. The browser keeps a copy, so later visits start much sooner.
- **It runs slower in a browser than on your own machine.** On one computer with ordinary Python, compiling and running `examples/sha256.english` through its setup and one short hash took about 0.7 seconds; in a browser under Pyodide it is slower still.
- **A long-running program freezes the tab** until it finishes, because it shares the page's thread. A `While` loop is stopped after a million rounds, which catches the usual accident.
- **Some things are out of reach.** A browser has no way to call a graphics driver, so the [vulkan library](vulkan.html) reports that it cannot start.
- **The site depends on two outside addresses:** jsDelivr for the interpreter and Google Fonts for the typefaces. Without the first, the text can still be read, but nothing runs. Without the second, your computer's own typefaces are used.

## How the page is kept honest

A page like this could easily show outputs that the compiler no longer gives. Three things help prevent it.

- **The compiler is not a copy.** A script, `tools/build_site.py`, zips the package from the repository. A test fails if the zip, a page or an example falls behind the source.
- **The proofs are run.** A test gives every program on [the proofs page](proofs.html) to the prover and compares the verdict with the page.
- **The grammar is run.** Every example in [the grammar](reference.html) is run by the test suite, and that page is printed from the same `docs/SYNTAX.md` the tests read.

## What a real compiler to WebAssembly would take

In the browser, a page that runs EnglishScript carries a Python interpreter with it. Turning a program straight into WebAssembly is not built.

Two other ways are built:

- **Pages without Python.** `--build-static` writes a site as plain HTML and CSS, and `--build-web` writes a small app as HTML, CSS and JavaScript. `--build-hybrid`, which builds this site, writes every page as finished HTML and loads Python only on the pages that need it.
- **Executables.** On your own computer, [`python -m englishscript native`](native.html) turns a program into machine code that needs no Python.

---

## This site runs in EnglishScript itself

Every page of this website, with its colors, typefaces, candlelight mode, addresses, playground and to-do list, is written in EnglishScript chapters under `site/`. `englishscript/app_builder.py` builds the pages from them. See [Unified Web Language](web.html) and [The Page Library](page.html).
