# EnglishScript in an editor

EnglishScript comes with a language server and a rename tool. The server lets an editor that speaks the Language Server Protocol mark problems as you write, offer corrections, and find where a name is defined. Both are plain Python with no dependencies, like the compiler.

The server has been run and tested on Windows and Linux with Python 3.12 by the test suite (`tests/test_server.py`), which drives it directly and also starts it as a separate program and talks to it over pipes. It has not been run inside Neovim, Helix or VS Code. The configurations below for Neovim and Helix are written from those editors' documentation and are untested.

## What the server does

- **Problems.** Every problem the linter finds is marked in the text, with its message, its advice and the rule to remember. An error is an error; a suggestion is a warning. Where the reference teaches the rule, the problem links to that section.
- **Corrections.** When the linter is certain how to mend a problem, the correction is offered as a quick fix, titled `Mend:` and the corrected line. When there are two or more, `Mend all that can be mended` applies them together.
- **Hover.** Over a sentence the compiler read, the notes that `--explain` prints: what `its` meant, which definition a word led to. A mistake on another line does not hide them. Over a name, the sentence that defines it. Over a math symbol or `\command` where math symbols are enabled, its English meaning. Over a line with a problem, the problem.
- **Outline.** The kinds (with their properties), sets of choices (with their choices), things, adjectives, verbs, worked-out values, top-level variables and reactions of the file.
- **Go to definition.** From a name to the sentence that defines it, in the same file or in a chapter the file uses. From a `Use the ... chapter` sentence, to the chapter's file.
- **Suggestions.** At the start of a line, the sentence forms (`Say`, `Let the ... be`, `If ...:`, `To ...:` and the rest) and the file's own verbs. After `'s`, `its` or `whose`, the properties. Where math symbols are enabled, typing a backslash command such as `\forall` offers the matching symbol. Elsewhere, the names that can be said there.
- **Unsaved chapters.** A chapter that is open in the editor is read as it stands there, saved or not, for all of the above. Changing it marks the open files that use it again.
- **Rename.** Renames a name throughout the file, and refuses if the result would read any worse than what was there. See "The rename tool" below.
- **Formatting.** Formats files that begin with a controlled-language header (`This program is written in controlled English.` or `Este programa está escrito en español.`). Ordinary files without that header are left unchanged.

- **Colours by meaning.** An editor that asks for semantic tokens gets every phrase coloured by what the compiler read it as. A name of several words is one piece. Text in quotes stays text, and its `{fill-ins}` are coloured as the names they are. The types are `function` (verbs and worked-out values), `parameter`, `variable`, `property`, `type`, `class`, `enum`, `enumMember`, `string`, `number`, `keyword` and `comment`. The modifiers are `declaration`, `modification` (the sentence changes it) and `readonly` (things, and variables made with `always`). In a refused sentence, only its texts, numbers and comment are coloured. In Spanish and controlled English programs, the author's own words are coloured. A word is left plain when the translation cannot say for certain which words it stands for.
- **Roles as you type.** An editor that asks for signature help is shown the verb or worked-out value being written, with the role the cursor is in. A verb with several shapes shows only those that still fit. The help also names the active role in plain words. Nothing is shown inside plain quoted text or after a mistake in the sentence. In a Spanish program the help follows the Spanish words, but only once the sentence is complete, and its text is in English.
- **Renaming a refused name.** Rename also works on a name whose own `Let` was refused because one of its words has a meaning already, such as `open to credit`. A quick fix, `Try the name “open credit” instead`, offers the name without those words. It is a guess at a name, so it is never part of `Mend all`.

- **Inspecting a program.** Four requests share the command line's results. Each takes a `textDocument`. If its `version` is given and is not the current one, the request is refused with `-32801`. None of them runs the program or asks a model.

  | Request | Command | What it gives |
  |---|---|---|
  | `englishscript/groupedProblems` | `--lint --group-causes [--json]` | the problems under the sentence they come from, and what each certain correction would resolve, leave and bring |
  | `englishscript/readAt` with a `position` | `--read-at PLACE [--json]` | what each phrase of a sentence was read as, or where its reading stopped and which other readings were tried |
  | `englishscript/repairName` with a `position` and perhaps a `newName` | `--repair-name PLACE [--new-name NAME] [--json]` | a checked plan to give a refused name another one |
  | `englishscript/scopeAt` with a `position` | `--scope-at PLACE [--json]` | the names in view, what is known about them, and what is refused there |

  A fifth, `englishscript/context`, is described under [What a change reaches](#what-a-change-reaches).

  On the command line, a place is `LINE` or `LINE:COLUMN`, counted in characters from 1. The editor's answers add a `range` in UTF-16 beside each place in the document. Every answer has the `revision` of the text it was made for.

  `--repair-name` writes nothing. Save its `--json` answer and pass it to `--apply-plan PLAN` to change the file. A plan is refused if the file has changed since, or if the plan is not marked `ready`.
- **Project doctor, build targets, help and new projects.** These requests share the command line's results. An editor extension has to call them; no standard menu does.
  - `englishscript/explainProof` takes an open `textDocument` and a `line`, counted from 1. It gives what `--prove --explain-proof LINE --json` gives, for the text in the editor.
  - `englishscript/suggestLoopPromises` takes an open `textDocument`. It gives the `loops` part of what `--suggest-invariants --json` gives, for the text in the editor, with an `edit` for each suggestion and the `documentVersion` it belongs to. When a person asks for actions on a loop or a promise, `Add “Each time round, ...”` is offered as a quick fix from the same search. It isn't offered to automatic requests, because the search can take a while.
  - `englishscript/tryVerb` takes an open `textDocument`, a `verb` and `inputs`, a list with an object of roles for each row. It gives what `try-verb --json` gives for the text in the editor, with the roles, their kinds and choices for a form. Show the answers only beside the `documentVersion` they came with. Pass an earlier `source_sha256` and `earlier_answers_are_stale` says whether the text has changed since.
  - `englishscript/draftExample` takes the same `verb`, one `input`, its `source_sha256`, and the `expected` answer if the person gave one. It gives the example, a `diff` and an `edit` to apply once the person agrees. It is refused when the text has changed since the row was tried.
  - `englishscript/doctor` takes a `textDocument` or a `path`, and otherwise uses the open folder. It gives what `python -m englishscript doctor --json` gives, reads open files from the editor, and says so. Pass a saved report as `report` and `mismatches` names a different compiler, version, interpreter or root.
  - `englishscript/targets` takes a `textDocument` or a `path`, and otherwise uses the open folder. It gives what `python -m englishscript targets --json` gives, for the text in the editor. `targets` is a list of names, and `aiProxy` the address of a provider.
  - `englishscript/help` takes a `query` and a `textDocument` or `path`, and gives what `python -m englishscript help --json` gives.
  - `englishscript/newProject` takes a `folder` inside the open folder and an `example` (`minimal` or `service`). It only previews unless `preview` is `false`. The answer gives the locations of the first line to edit and of its test.

## What a change reaches

`--context NAME` says what a declaration reads, changes, calls and sets off, and what can do the same to it. It compiles without proofs, so it runs nothing and asks no model. `englishscript/context` gives the same data for the text in the editor.

```text
$ python -m englishscript desk.english --context "approve refund"
approve refund  [program/verb/approve refund(for:claim)]

What it sets off:
  changes the claim's status  (line 7, desk.english)
    is read by whether the claim is approved  (line 3, desk.english)
      triggers Whenever a claim becomes approved  (line 9, desk.english)
        calls settle  (line 10, desk.english)
          changes the shop's reserve  (line 6, books.english)
            is checked by A shop's reserve is never less than $0  (line 3, books.english)
            is read by settle  (line 6, books.english), shown above

What can set it off or feed it:
  is called by Approve refund for First  (line 12, desk.english)
```

`NAME` is a verb, a worked-out value, an adjective, a rule, `a claim's status`, or an identity such as the one in square brackets. When a name means two things, both identities are listed and nothing else is answered. `--direction` is `forward`, `reverse` or `both`, `--depth N` stops N steps out, and `--since FILE` compares with a result saved earlier with `--json` and names what was removed or added. A renamed declaration is one removed and one added.

An identity is `<unit>/<sort>/<name><roles>`. The unit is `program`, `chapter:<file>` or `library:<name>`, never an alias. The roles are each linking word and type, with `_` where there is no linking word. Line numbers are reported beside an identity and are no part of it. A rule, a reaction, a promise and a top-level sentence are named by their own words, so editing one removes an identity and adds another.

From an editor, send a `name`, or a `position` inside the declaration:

```json
{"id": 7, "method": "englishscript/context",
 "params": {"textDocument": {"uri": "file:///shop/desk.english"},
            "position": {"line": 6, "character": 4}, "direction": "forward"}}
```

Positions count from 0, as elsewhere in the protocol. The lines inside the answer count from 1. The answer is `documentVersion` and:

| Field | What it holds |
|---|---|
| `format`, `version` | `"englishscript.context"` and 1 |
| `complete`, `gaps` | `false` when anything couldn't be followed or the walk was cut short, with each `reason`, `declaration` and place `at` |
| `start`, `direction`, `depth` | the identity asked about and how far it was followed |
| `nodes` | `id`, `sort`, `name` and `at` (`file`, `line`, `column`, or `null`) |
| `edges` | `from`, `to`, `type`, `certain`, `at`, and `reason` when not certain. An edge points from what has the effect to what feels it |
| `groups` | the sets of nodes that each affect all the others |
| `declarations` | every declared identity, for `--since` |
| `changes` | with `--since`, the identities `removed` and `added` |

The types are `writes`, `reads`, `calls`, `gives` (a worked-out value or adjective to whoever uses it), `triggers`, `checks`, `promises` and `may call`. Never read an empty list of edges as "nothing depends on this" unless `complete` is `true`. Names and sentences are shown but no stored value is. In a program that holds private data, quoted words and numbers are replaced with `(private)`.

## What may be written next

For a sentence that is only partly written, this gives the words, names and slots that can come next. Every suggestion is checked by compiling a whole sentence that begins with it, so types, what is in view and what is refused are the compiler's own answers. It runs none of the program and asks no model.

```bash
python -m englishscript bank.english --continue-at 12:24
python -m englishscript bank.english --continue-at 12:24 --json
```

The place is `LINE` or `LINE:COLUMN`, counted from 1. Without a column it means the end of the line. An editor sends `englishscript/continueAt` with a `textDocument` and a `position`, and gets the same answer with a `range` in UTF-16 and the `documentVersion`.

To ask for the next word, write the chosen suggestion's `insert` in place of its `replace`, add a space, and ask again. A mark such as `)` or `'s` touches the word before it, so its `replace` is not the word being written. A suggestion such as `$1`, `7` or `"a"` marks a slot: any money, number or text goes there. `gadget` stands for a new name of your choosing.

| Field | What it holds |
|---|---|
| `status` | `complete`: the sentence may end here (`can_end` is `.` or `:`), though more may follow. `incomplete`: more is needed. `invalid`: no further word can mend what is written, which is said only of a pronoun with nothing to refer to. `unsupported`: no way to finish was found, and it can't be told whether there is one. `explanation` then passes on any complaint of the compiler's about the words so far, and `refused_at` says where. Such a complaint, about a type or an unknown name, is not a refusal: later words can change how earlier ones are read. |
| `suggestions` | each with `text`, `kind` (`name`, `word`, `mark` or `slot`), `what` and `type` for a name, `insert` and `replace` (what to write, and over which columns), and `lines`: a sentence that compiles, to put in place of the line. The line with `insert` written in begins that sentence |
| `replace` | the line, and the columns from `start` up to `end` of the word being written |
| `complete` | `false` when time or compiles ran out, or one sentence took over ten seconds to check and was given up, so there may be more |
| `skipped_lines` | the lines left out of the check: mistaken ones, those under this one, and those that rest on it. A block around this line is never left out. |
| `revision` | of the text the answer was made for |

A status is about one sentence. It never says the whole program is right: run `--lint` or compile for that.

On a sentence that is already finished, with its period or colon, the status is `complete`, the explanation begins `This sentence is complete`, and the suggestions are what could be added before that mark.

What it handles well: `Let`, `Set`, `Add`, `Subtract`, `Say`, `If` and the other statements, uses of the program's own verbs, and names of several words. What it does not:

- **New definitions.** For `To ...`, `A ... has ...` and `A ... is ... when ...` it offers the next word of the plainer forms. It does not know every way a definition can be written.
- **Programs written in Spanish, controlled English or math symbols** are not measured.
- **It can miss words.** A missing suggestion does not mean the word is wrong. For example, in `examples/goblin_heist.english` it can find nothing after `Try, pinch `, on an empty line inside `Do as a step ...:`, or after `If that `.
- **It takes time.** Each suggestion costs compiles. In a small program a first answer takes from a fraction of a second to a few seconds. In a large one it can take half a minute or more. When the list is cut short it says `This list may be short` (`"complete": false` with `--json`).

A program that proposes words of its own, such as a model, can ask `englishscript._completion.check(source, line, column, text)` whether a sentence with `text` written at that place can still be finished.

## Starting it

```bash
python -m englishscript language-server
```

`python -m englishscript.server`, which the configurations below use, does the same. It reads messages on standard input and answers on standard output, and writes nothing else there. Anything it has to say about itself goes to standard error. Run by hand, it will simply wait: it is meant to be started by an editor.

Python must be able to find the `englishscript` package. Either install it from the repository (`pip install -e .`), start the server from the repository's folder, or set `PYTHONPATH` to that folder. The configurations below set `PYTHONPATH`; change `/path/to/EnglishScript` to where the repository is.

## The file type

EnglishScript programs are files ending in `.english`. No editor knows that ending, so each configuration below teaches it. Indent with spaces: the language refuses tabs. The examples use two spaces. Comments start with `#`.

## Neovim

An untested configuration, written from Neovim's documentation for its built-in LSP client (`vim.filetype.add` and `vim.lsp.start`, Neovim 0.8 or later). Put it in `init.lua`:

```lua
vim.filetype.add({ extension = { english = "englishscript" } })

vim.api.nvim_create_autocmd("FileType", {
  pattern = "englishscript",
  callback = function(args)
    vim.bo[args.buf].expandtab = true
    vim.bo[args.buf].shiftwidth = 2
    vim.bo[args.buf].commentstring = "# %s"
    vim.lsp.start({
      name = "englishscript",
      cmd = { "python", "-m", "englishscript.server" },
      cmd_env = { PYTHONPATH = "/path/to/EnglishScript" },
      root_dir = vim.fs.dirname(vim.api.nvim_buf_get_name(args.buf)),
    })
  end,
})
```

## Helix

An untested configuration, written from Helix's documentation for `languages.toml`. Put it in `~/.config/helix/languages.toml` (on Windows, `%AppData%\helix\languages.toml`):

```toml
[language-server.englishscript]
command = "python"
args = ["-m", "englishscript.server"]
environment = { PYTHONPATH = "/path/to/EnglishScript" }

[[language]]
name = "englishscript"
scope = "source.englishscript"
file-types = ["english"]
comment-token = "#"
indent = { tab-width = 2, unit = "  " }
language-servers = ["englishscript"]
```

## VS Code

VS Code does not start a language server from its settings. It needs a small extension that declares the `.english` file type and starts `python -m englishscript.server`. That extension has not been written, so the server cannot be used from VS Code today. The [playground](https://monstercameron.github.io/EnglishScript/playground.html) marks and corrects a program in the browser without it.

## The rename tool

```bash
python -m englishscript rename examples/dragons.english "dragon" "wyrm"
python -m englishscript rename examples/dragons.english "dragon" "wyrm" --write
```

`python -m englishscript.rename` still works.

The first prints the program with the name changed. With `--write` it rewrites the file instead. The editor's rename command does the same through the server.

A name that a chapter shares is renamed in the chapter and in every file that uses it: the files in the chapter's folder, and those in the folder above or beside it that use it "of the ... book", naming the chapter's folder. Without `--write`, the changed lines of each file are listed and nothing is written. Each file is linted with the new chapter. If one would have a new problem, or already has something of its own under the old or the new name, nothing is changed anywhere. A file kept somewhere else is not seen. Run the command on the file that defines the name.

What it changes:

- Every whole occurrence of the name outside quoted text, and inside the `{fill-ins}` of quoted text. Capitals don't matter, so `smaug` is found where `Smaug` was defined. Each occurrence keeps its own capitals where they differed from the definition, so a verb that starts a sentence stays capitalised.
- For a kind, its plural too: `dragon` to `wyrm` also turns `dragons` into `wyrms`. A plural that was stated where the kind was described (`A child (plural children) has ...`) is kept when the kind is renamed, and can be renamed itself (`children` to `bairns`).
- `a` and `an` in front of the name, where the linter says the new name needs the other one.
- A name of several words is matched whole, and a longer name that contains it is left alone: renaming `month` does not touch `month row`. A leading `the` is ignored, so `"the month row"` and `"month row"` name the same thing.
- Names in any alphabet, as the language allows them: `Fáfnir`, `Größe`. Capitals are folded as the compiler folds them. Where an occurrence's capitals would not fold back to the new name (`MASS` is not `Maß`), the new name is written there as you gave it.

What it refuses, changing nothing, with status 1 and the reason on standard error:

- a name that is not defined in the file (if a chapter the file uses defines it, the message says which). A name counts as defined when the compiler read the sentence that defines it, so this command cannot rename a name whose own sentence is refused. `python -m englishscript FILE --repair-name LINE` can, for a `Let` whose name contains a word with a meaning already;
- a new name that is a reserved word or contains one;
- a new name that is already in use, in the file or in a chapter or library it uses;
- a thing whose name is also looked for in quotes (`the dragon called "Smaug"`), because quoted text is never changed;
- **anything the linter likes less afterwards.** The result is linted, and if it has a problem the original did not, the rename is refused and the message gives that problem.

A word that is both a verb and something else (the language allows a verb to share its word with a name) is renamed as both. `--only verb` or `--only name` renames one of them. The editor's rename picks by where the cursor is. In the editor, a name that belongs to one block (a role with its own name, a loop's name, a variable made inside) is renamed in that block only; the command renames it in every block of the file.

## The extract tool

Suppose `order.english` is this program:

```text
Let units be 3.
Let unit cost be $4.
Let fee be $2.
Say "Start.".
Let goods be units * unit cost.
Let total be goods + fee.
Say total.
In every case, total is $14.
```

```bash
python -m englishscript extract order.english 5-6 price --called "units=a quantity" --called "unit cost=at a rate"
python -m englishscript extract order.english 5-6 price --write --expect SHA256
```

The first shows lines 5 and 6 as a verb called `price`, with the sentence that uses it, as a diff:

```text
To price a quantity (number) at a rate (USD) with a given fee (USD), giving (USD):
  By the end, the answer is the quantity * the rate + the given fee.
  Let goods be the quantity * the rate.
  The answer is goods + the given fee.

Price units at unit cost with fee and let total be the result.
```

It changes nothing. `--write` changes the file, and `--expect` refuses if the file is no longer the one that was previewed. `--json` gives the same as data. Leave out the verb or a role and a free name is chosen.

- The sentences may only calculate: `Let` and `Set` on values of their own, without a division that could be by zero. A sentence that changes a property, says something, uses another verb, ends the verb around it or reads private data is refused by name.
- One value may be used afterwards, and it becomes the answer. If there are more, the refusal lists them.
- The compiler must read the new verb as the same operations on the same inputs, and every other sentence as before. The examples are run before and after, and 200 sample cases are compared.
- **A promise must not be lost.** The prover goes by what a verb promises, not by its steps. When a promise or a rule depends on the selection, the new verb is given a promise that says its whole answer, such as `By the end, the answer is the holder's balance * 2 + the holder's fee.` It is shown in the preview, and offered only if it is proved and everything that was proved before still is. Otherwise the change is refused. An answer that uses `the larger of`, rounding or an absolute value is such a case, because its promise can't be written out yet.

In an editor, a selection of such sentences offers `Extract the verb` as one undoable edit. `englishscript/extractVerb` takes a `textDocument`, a `range`, and optionally a `verb` and `roles`, and gives the preview with its `edit`, or the reason and a `suggestion`.

## What it does not do

- **No colouring without the server.** There is no grammar file for syntax highlighting, for any editor. Colours come from the server, for editors that support semantic tokens.
- **A renamed name is looked for near its chapter only.** A file that uses the chapter from further away keeps the old name, and is marked with problems until it is changed too.
- **Checked by reading, not by running.** A rename is checked by the linter, which compiles and runs nothing. Quoted text is not changed, so a `Say` or a `For example` that spells the old name out in quotes will still say the old name.
- **A name whose sentence is refused is not in the outline.** The outline, the definitions and the suggestions come from the compiler's own table of names, which holds what its readable sentences define. Three things the table leaves out are read from the text instead, by the form of the sentence: the name a loop gives its thing (`For each rival in dragons:`), `Whenever everything has settled:`, and the words of a library. If the compiler cannot give its table at all, everything is read from the text that way, and can then be wrong about a sentence the compiler refuses.
- **Suggestions while you type are not checked against types.** Every name that could be said at that place is offered, not only those that would fit. An editor can ask for checked ones by sending `"initializationOptions": {"checkedCompletion": true}` when it starts the server. They are the names and words of [What may be written next](#what-may-be-written-next), found within three seconds. This is off by default because in a large program three seconds finds too few of them.
- **A chapter changed outside the editor is noticed late.** A chapter that is not open is read from the disk when a file that uses it is next changed or saved in the editor, not at the moment it changes.
- **A library's words can be suggested and hovered, but not gone to.** They are defined inside the library's Python file, and the compiler's table of names does not list them.
- **No formatting for ordinary files, and no find references or workspace symbols.** Formatting runs only on files with a controlled-language header (controlled English or Spanish).
- **The whole text is sent and linted on every change.** On the computer this was written on, linting any example in this repository took under a twentieth of a second, apart from the first use of a library, and the table of names behind the outline and the suggestions took as long again. Open files that use chapters are linted again when any other open file changes. The server does not wait for a pause in typing; that is left to the editor.
- **Positions are counted in UTF-16**, which every editor supports; the server does not offer another encoding.
