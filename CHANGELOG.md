# Changelog

All notable changes to EnglishScript are documented in this file.

## Unreleased

These changes came after the recorded 1.13.0 release. They are in `main` and have no release number yet. `python -m englishscript --version` prints 1.41.0, the newest syntax header that the compiler accepts.

- **A change that can refuse older programs:** a total, average or largest of a public property over your own list of things that have a private property, such as `the total of (the age of each pet in box)`, can no longer be stored where it is not private, since something private can have decided which pets the list holds. The same holds for a list of such properties, such as `the age of each pet in box`, and for sending either to a model. Counting that list or looping over it was already refused. Where a filter can say which pets you mean, `the total of (the age of each pet in all pets where ...)` works.
- Fixed: private data could be read back after a privately picked record, set or list of records went into an ordinary property, after a list inside a map was changed under a private check, after `Add ... to the entry for` put a private key into a map property, and through `the ... of each` over a list changed under a private check. These are now refused, so a program that did one of them no longer compiles.
- **A change that can refuse older programs:** reading a kept property or adjective in the same turn after something its `Keep` reads has changed is now refused, naming the sentence that changed it. Such a read gave the value from before the change. Read it in a later turn or after a wait, work it out again where you are, or save it in a `Let` before the change.
- **A change that can refuse older programs:** a role, a variable of a block or a loop's thing may be called like a choice, and its bare name read the choice. In `To check a calm (mood):`, `Say calm.` said `calm` whatever the role held. The bare name is now refused there. Write `the calm` to read the role.
- **A change that can refuse older programs:** `Once a bill is done, it may never become draft.` was proved from the lifecycle of the bill's stage even when `done` was also an adjective of a bill, or both words were choices of another property. It is now refused as readable two ways. Give one of them another word.
- A named relationship, such as `A person owns a gadget when the person is the gadget's owner.`, can be asked wherever a condition stands: `Say whether Amber owns Coral.`, `If Amber owns Coral, ...`, `where Amber owns it`, `works only when` and `By the end`. It also has its opposite, `Amber does not own Coral`, and `all gadgets Amber owns` is a group. It used to work only in an `If` with its block below.
- `In every case` knows the limits that a `Find` states under `For each`.
- An event's role may have a name of several words. One named like what every event records, such as `event date`, is refused where it is declared.
- **A change that can refuse older programs:** in Spanish, a role called like a thing is refused. With a thing called `Articulo` and a role `articulo`, the verb changed `Articulo` whatever it was given.
- Fixed: a rewritable `Keep` or reaction was refused as a circle when it read or changed a property whose name only begins with the other's name, such as `bonus pay` beside `bonus`.
- Fixed: a variable whose name begins with the name of a thing or a choice, such as `salary total` beside a worker called Salary, could be read only with `the`.
- With an undecided question, the steps under `Until decided` and what is put back count as depending on whatever decided that the question was asked. `may never depend on`, `depends only on`, `Changing only`, opinions and imagined values all see it. A sentence may not wait before it asks while a `Meanwhile` or a `Whenever` that waits is part of the program, and a `Meanwhile` may ask only inside a `Try` that handles it.
- Fixed: a variable read through a chapter's other name, such as `Desk's guess`, was no longer known to be imagined, an opinion or private, so it could be stored where `the guess` was refused.
- Fixed: a rule about `the tally` also counted a variable of the same name in a chapter used under another name. A rule can name that one as `Desk's tally`.
- Fixed: `Wait until` went straight on when its condition held only of a kept value from before the last change.
- `all stalls that are not lit` is read as `all stalls where each one is not lit`: `that is` or `that are`, with or without `not`, and one adjective of the kind, wherever a group or a list of things can take `where`.
- A comparison can go on: `is at least 2 and at most 4` and `is less than 2 or more than 9`, in conditions, filters, rules that say `is` or `always`, and in Spanish. It is refused after `not` or `never` and where `and` and `or` would mix, and `is "red" or "blue"` shows the sentence to write.
- A measure inside a record, choice, set or map is said as any other measure is, also in built programs and pages. A page also says a set or map by its items, where it said `[object Object]`.
- Where two spellings mean one thing, the guide, messages and completion now use one: `is more than`, `between`, `'s`, `the first of`, `is` and `is empty`.
- `every`, `no`, `at least one` and `there is a` take `whose`, `where` and `that is` as other groups do, and `every s in <group>` takes a filtered group.
- Clearer messages for `the number of days from a to b`, a group loop over a plural that isn't known, a `Let` that names a value whose way of working out is undecided, and `The answer is` under `Until decided`.
- Fixed: a grammar mistake in a Spanish chapter was reported against the program that used it. A wrong name in a chapter's share list, and a replacement chapter that isn't found, now say what is wrong.
- `covering every case` accepts numbers, money and percentages whose cases take every number, and names what is left out.
- Fixed: a history reading in a `Say` whose date was a name or `today` was refused as an unclosed quote.
- A measured value is now said as a plain number is: `2,500` where `Say` wrote `2500`, and `7.3` where it could write `73/10`. One that needs more than four decimal places is still said as an exact fraction, such as `25/18`. Programs that read this text back will see the commas. Saved state and JSON keep the exact number.
- Fixed: `and let x be the result` accepted a name already in view and dropped its type, so a number kept between 0 and 5 could become 8. Every sentence that names something now refuses such a name, as `Let` does, also in a `Try`, a race and `Suppose`. A program that named two results alike in one block needs a second name, or `and set x to the result`.
- Fixed: two names could be mixed up without a word. In a verb with a role called like a thing, the bare lower-case name read the thing. In `For each quote:`, `the quote` read a worked-out value called `quote`. Both are now refused where they are read, with what to write.
- Fixed: in a program with a `historical` property, a role or variable called `value` made every dated reading near it refused.
- A table whose keys are whole-number types of up to 257 values, such as `A turn is a whole number from 1 through 4.`, needs no check for a missing row when every combination has one, as for choices. A key that is only a plain number still needs it.
- Fixed: messages, proofs, `--trace`, `--scope-at` and the editor could show a name the compiler had made for itself, such as `esgroup1items`, for `group's items`. They now say what was written. A problem inside `with their positions:` or a group loop is marked on its own line.
- `is empty` and `is not empty` ask about a list, set, map, queue or text. `A chore has a stall.` needs no `(stall)`. A thing's name may begin with `The`. `is` compares two lists of the same type.
- Fixed: a `Who ...?` question with words before its linking word, such as `Who has the say over a lost thing (find)?`, could not be asked.
- Fixed: after a shape revision renamed a list property, the message for its limit still used the old name. A shape revision that adds a list, set or map now says that it can't, where it said it did not know the type.
- Fixed: `at most 3`, `distinct` and `append-only` on a list were ignored unless the list was the kind's first property, and never checked for a new thing or a subkind. They are now rules of the kind, checked everywhere. Where a limit can't be kept, such as on a record's field, it is refused. The property after `unique by` has to be `permanent` when the items are things.
- An `Example` in a chapter now begins after that chapter's sentences and those of the chapters it uses, not after everything the program does. It finds the same world in every program that uses the chapter.
- An `Example` of a program whose `When the program starts:` asks a person something now begins before that block. It used to be reported as never begun.
- Fixed: in a program with waits or strands, `Install` and `Restore` did nothing for a rewritable verb that the same strand had used before.
- A chapter can write revisions of its own rewritable verbs, and the program installs, tries or restores them. No file can write one for another file's verb.
- Fixed: a program with a supervised worker was refused as soon as it held one promise to prove, such as a verb with `works only when`, even when the two had nothing to do with each other. The worker's block is now checked as the block of `Meanwhile:` is.
- Fixed: the steps under `Until decided, if they disagree:` could be checked against a variable of the program that had the same name as their role. A `works only when` was then accepted that did not hold.
- Fixed: `--questions` stopped with a Python error when a condition compared dates.
- Fixed: adding to, or taking from, a list, set or map that may be nothing stopped with a Python error. It is now refused before the program runs, as it already was for numbers, unless the program checks or sets it first.
- Fixed: replacing a chapter made its rules about the past, such as `may never decrease`, forget what they had seen.
- Fixed: `For each batch of here grouped by table:` was refused when `here` held chosen things, such as `all seated guests`, when a property held the list, or when the kind had a stated plural, such as `loaves`.
- Messages about everyday slips now mark the slip itself, name it, and offer a corrected sentence. This covers a misspelt word or name, a wrong article or preposition, a missing colon, period or quote, a wrong indent, and brackets or `=` from other languages. A slip in a declaration is shown there, not where the name is used. `python -m tests.typos` makes such mistakes in real programs and scores the messages.
- Fixed: in structured English, a sentence without its period was joined to the next one.
- Messages about the newest features say what is wrong in the program's own words, and more of them show a sentence to write instead. A test puts such sentences in place and checks that they compile.
- `Judge` sentences next to each other are now put together when they are about the same value, however it is written: `about letter` and `about the letter` make one request.
- Fixed: an adjective with a number in one part of its condition, such as `A cat is tardy when its age is 1 and it is not grumpy.`, was refused as a unit that had not been declared.
- Fixed: a check that asks a question, such as `Expect whoever is big enough to be nothing.`, could be reported at another line and in the compiler's own words. It is now shown as written, at its own line, and so are mistakes in it.
- A limit or goal in `Find`, `Wish` or `Adapt` can use a count, such as `the number of open firms`, over a continuous range too. Where the count would change during the search and that isn't supported, the message names it. Fixed: a `When` in `Find` whose count read a value being found stopped with an unrelated message, and a wish that read a worked-out value crashed the compiler.
- Fixed: a variable stopped counting as imagined, and lost what `may never depend on` knew about it, after a `Set` in a branch, loop, verb or reaction that may never have run. A check that a private divisor isn't zero also still counted after a reaction could have changed it. Both are now refused.
- A division by an imagined value that was checked first, such as under `If guess is more than 0:`, no longer stops later real changes.
- Fixed: a change that only private data decided, or that came after a private wait, could set off `Whenever everything has settled:`, whose public changes then showed it. This is now refused.
- Fixed: `Meanwhile` work, or a reaction waiting for stillness, still ran after the `Try` that set it off had failed and put everything back. A `Try` that waits, or `Whichever finishes first`, can no longer start `Meanwhile` work through a verb or a reaction, as it already couldn't directly in a `Try`.
- `--suggest-invariants` now also finds the `Each time round` sentences that a loop is missing. It shows one only after the prover has checked it in a copy of the program and it settles the promise. Editors can offer it too (#146).
- Fixed: a verb that could fail because of an imagined value could decide whether later real changes happened. This is now refused outside `Try`, as the same `Fail` written in place already was.
- Fixed: asking an editor to explain a proof in a file that doesn't compile gave an internal error in place of the compiler's message.
- Fixed: in Spanish and controlled English programs, messages pointed at a whole sentence or at the mark after the mistake, and one about `Si no:` or `Si eso falla:` at another line. Messages, colours and role help now point at the author's own words.
- Added `extract FILE 5-6 price`, which previews moving selected calculations into a typed verb. It is refused unless the compiler reads the same steps on the same inputs and no promise is lost. Editors can offer it too.
- Fixed: after a loop or a call, `--prove` could say that a promise "doesn't hold" when it did. It now runs the case first, then others near it, and says "I can't tell" unless the promise breaks. The same goes for rules and for `This verb never fails`.
- Fixed: after a `Try` whose change broke a rule, a true promise was refused as if the change had been kept.
- The prover now follows two unknown values multiplied together: the product's sign, bounds and wholeness, and that `A * B` is `B * A`. Dividing by an unknown is still "I can't tell". `docs/PROOFS.md` is rewritten as a guide, and a test runs its programs.
- `--write-cases` now keeps what a person or the model replied, and `--recheck-cases` gives it back, so a program that uses `Ask` can be rechecked. No person's reply is kept when the program holds private data.
- Fixed: several examples in the README and in the web, page, editor and report guides didn't compile or showed the wrong thing. A test now compiles the programs on the guide pages and compares the output they show.
- Programs run faster: loops, arithmetic, comparisons, property changes, `Try`, reactions and strands, and page redraws. Removing a thing no longer looks through things that can't point at it. `python tools/run_speed.py --against FOLDER` compares two copies.
- Added `--prove --explain-proof LINE`, which shows the branches that establish one promise, the facts each needs, and where a needed fact was lost. `--prove` now names the chapter of each line, and `Imagine the preview (USD):` is accepted.
- `--help` is now short and grouped by task, and `help --all` lists every flag. Every report takes `--json`, a place is always `LINE[:COLUMN]`, and exit codes mean the same everywhere. `check`, `test`, `prove`, `lint`, `outline` and `describe` take the same options for a project as for a file.
- Added `check-merge`, which finds a promise that two changes break only together, and shows a case with the answer of each version. Added `record-run` and `compare-runs`, which find the first thing two versions did differently, and the sentence and reaction it came from.
- Fixed: `--diff` could call two versions equivalent without comparing every kind of sentence. It now says what it did not compare. Its pin also covers `project.english` and capitals, so a pin recorded before this change has to be recorded again.
- Added `new`, which creates a small project with a guided first edit, `help`, which finds a checked example or a command by task, and `doctor`, which says which compiler, project, chapters, lock and limits are in use. The language server answers the same three requests.
- Added `targets`, which says whether a program's source fits the interpreter, native C11 and LLVM, a web app or a static site, and which sentences stop it, without building anything. The language server answers the same request.
- Fixed: `--diff` could call two versions equivalent when rules, conditions, promises, adjectives or permissions had changed places, and `--change` accepted conditions and promises in another order.
- Fixed: a change file could name the changed value itself, or another changed value, and was then checked against the earlier version, so a wrong change could be accepted.
- Fixed: `causes` could credit a change to a sentence in the verb or worked-out value whose answer it used.
- A step that can be undone may set off a reaction that uses a verb with a compensation. `Repeat 1 time:` and `Try up to 1 time:` can be written, and the linter suggests brackets for `the smaller of A and B + C`, `the remainder of A divided by B + C` and `the square root of A + B`.
- Added `debug`, which records one run and steps through it by sentence, forwards and back, showing what changed, what was put back and what was only imagined.
- Added `reduce`, which finds a small program that still fails the same way as a large one, for a diagnostic, a failed example, a wrong line of output or a crash of the compiler.
- Fixed: which private value, sentence or example a message named could change from one run to the next. The compiler now names the first in the program's own order. `--describe` also shows a variable's name in what a verb changes.
- Fixed: the prover ignored what a compensator does when a step is undone. A compensator can no longer leak a private value, get past `no external effects`, or use up a single-use record.
- Corrected false `never fails` proofs about list positions, grammar parsing, character lookups, interval ranges, pulled values, map arithmetic, agreements and the time limits of `Try`.
- Fixed: a proof could miss what a rewritable verb changes. Such changes are now also counted in pure claims, work done at the same time and constitutions.
- Restoring a snapshot, or applying or reversing a patch, now forgets what was known about a value, such as that it was not nothing. It also conflicts with work done at the same time, and works with the built-in libraries.
- Fixed: imagined values could become real through `Find`, wishes, agreements, grammar trees, fact tables, `Compose`, review panels and questions to a model. Fact tables also keep private values private.
- A timed-out or abandoned branch now drops its steps that had no outside effect, and its confirmed cache entries. `Meanwhile:` no longer sees what a `Try` has not yet kept.
- Fixed: a public panel could show a private note from a panel inside it.
- Fixed: a value read through a chapter's name now conflicts with a write to it at the same time.
- Obligations and verified calculations no longer leave unrelated promises unsettled.
- Fixed: piecewise equations with other currencies or measured units, totals over measured values, historical queries, intervals in JSON, and `Use structured English.` written before the version line.
- A review panel that is empty or badly written is reported as an ordinary error.
- A named restricted type, such as `A tally is a whole number between 0 and 1000.`, works in the places where only the plain type did: `Repeat <tally> times`, ordering, `one of "calm" or "happy"`, fact tables, relations, revisions, `Look ahead` scores, snapshots, step names and questions to a model or a judge.
- `Undo the step called "...".` can be used in an answer to something a person does, so a page can have an undo button. It works in programs with pages, accounts, random numbers and providers, and a step can be done again once it is undone.
- `Undo` never brings back forgotten data. A step that records an event or makes an obligation is refused, because neither can be taken back.
- A verb with `This verb works only when` can be used in a loop without `Each time round`. The prover checks the loop's sentences from any state that a round could start in.
- The prover follows `Wait`, `At the same time:`, `Every ... until`, `Whichever finishes first:` and `Meanwhile:`. When other work can go on during a wait, it takes it that anything may have changed. Before, one of these in a program meant that none of its promises could be told.
- Fixed: inside `Meanwhile:` or `Whichever finishes first:` in a verb or a reaction, a use of a verb that broke its `works only when` was accepted.
- `While` inside `Imagine` can go by a value that the block changes.
- `For each waiting ship in reverse order of draught:` goes through a group in order. So does `For each vessel in ships in order of ...:`.
- The prover settles many more rules in programs with a page. One sentence that it couldn't follow, such as `Title the page`, used to leave every rule in the program unsettled. Now it leaves only those that the sentences beside it could break. It also follows `is divisible by` with a written number, and requests to the web.
- A palette can name the four shades of a drawing, so a canvas follows dark mode.
- In `For each ship whose stage is waiting:`, the prover knows that each ship is still waiting when its round begins, unless another round may change that. The same goes for an adjective, for `where`, and for a group in order.
- `Look ahead`, `Imagine` and `Suppose` can be used in a program where `Whenever everything has settled:`, `Keep` or a button changes the page. None of those happens inside the block.
- The prover follows `Open <dialog>.` and `Close <dialog>.`.
- `Look ahead`, `Imagine` and `Suppose` leave alone what they used to change for good: the steps that are undone inside them, the calls counted in a trial of a revision, and forgettable data. `Forget` is refused there.
- A step that authorizes someone, or takes an authorization back, is refused, because undoing it left the authorization as it was.
- A confirmed cache can be used inside `Together as one change:`.
- Fixed crashes: a name that was made after a snapshot and used after the snapshot was restored, `At "/":` inside a block, and a verb offered to a model in an answer to something a person does.
- When a policy refuses with a reason, `the problem` is that reason.
- Fixed: in structured English, a message that named another line gave the wrong number.
- `examples/web_harbour.english` is a new example: a harbour with a tide, a mooring policy and a harbour master who looks ahead.
- `examples/web_basecamp.english` is a new example: a bag to pack for a walk, with undo, a food planner and a walk that goes on by itself.
- Fixed: `Stack` on a panel could leave a gap below a grid inside it, because the stack still wrapped like a row. `Growing` can be used with `Width is at least ...`.
- Fixed: a program in structured English couldn't have a look or a palette, or a note above `Use structured English.`
- Fixed: in structured English, a message about a sentence that is written twice, or has a note after it, named no line.
- Fixed: messages said "a hour" and "an user".
- Corrected a false proof: a verb with `Repeat 1.5 times` was proved never to fail.
- Fixed: a value changed inside `Imagine` still counted as imagined after the block, so real sentences refused it. In the other direction, a change inside `Suppose` could make an imagined value or an opinion count as real.
- `apps/support` is a new example: [a support desk](https://monstercameron.github.io/EnglishScript/support.html). A complaint comes in, is sorted, is given to somebody, is worked on and is closed. The desk guesses how each next step would land with the customer, tries the steps on a copy of itself, and suggests the best one that its rules allow. Its money rules are proved. Press any step in a case's history to read the English sentence that did it. It has a service level agreement: how soon each customer is promised an answer, and a goal of 95% in time. Every page shows where the desk stands. A visitor can change a refund rule, refine the workflow and try to fool the AI.
- Pages redraw faster. A `Keep` sentence whose value stays the same no longer checks every `Whenever`, and `Every look meets WCAG AA contrast.` checks again only when the page's looks or elements change.
- `the unproved output of` in the sandbox library runs a program without proving it first. Its rules are still checked while it runs.
- Fixed: `If the list starts with "a":` was refused. It compares the first item of the list.
- A policy whose sentences contradict each other says for which values they disagree, in plain words.
- Fixed: `Go to "/path"` inside an `At "/path":` block stopped the page. An unknown address that leads to another page now also corrects the address bar.
- A recording can stand in for one of two listeners: `--model jev+replay:answers.jsonl` asks Jev to judge and replays the writing.
- `the bundled wording of "file"` also finds files next to the program, whichever folder you start it from.
- A page made with `--build-app` opens much faster. The program is proved when the page is built, and the browser no longer proves it again. The support desk took 69 seconds to open and takes about 2 now.
- The prover follows up to 10,000 unknown values at once, 512 before, so larger programs can be proved. It remembers how kinds are related, which makes a large page faster to prove.
- Fixed: a private value could reach a public property, a list or a page element when it was passed through a verb. Such a call is refused now. So is `Remember` or `Download` with a private value.
- Corrected nine false proofs. They came from the order of the steps in `Look ahead`, from a sentence inside `Imagine` that the prover couldn't follow, from `Remove` and lists that held the removed thing, from a `Whenever` inside a component, and from a policy that can refuse.
- `Look 30 days ahead for cash` and `Plan investigations` no longer leave the other rules of a program unsettled.
- Fixed: `Look ahead` crashed when an option used a thing whose kind has a private property.
- Fixed: in structured English, `consuming` could be read as belonging to another verb.
- `examples/web_skylark.english` is a new example: a model rocket with a launch policy, a prediction and a flight log.
- `--serve PORT` shows a page on this computer, and `--model` says who answers its questions. `--build-app` can pack recorded answers into a page with `--model replay:FILE`, and accepts `--ai-proxy`.
- `Keep a card for each ticket in order of ...` accepts several properties, and properties that may be missing.
- A failed `Try` in a page releases the name of a step that was done inside it. Before, `Do as a step called "..."` then said that the step had already been recorded.
- Which thing something is, whether it is nothing and what its adjectives say no longer count as private because its kind has a private property. The private property itself is as protected as before.
- `According to` accepts named things as speaker and subject.
- Fixed: a chapter in structured English lost its single-use records, agreements and reasons when another program used it.
- Fixed: a `consuming` role after another role was not read, and a property of a single-use record couldn't be stored or passed on.
- Fixed: a kind of panel couldn't have a property called `caption`, or a permanent property that holds a stage.
- The prover follows an `If` whose condition it can't settle, also when a branch ends with `Stop`. Such an `If` used to leave the program's other rules unsettled.
- The [Pokémon Red demo](https://monstercameron.github.io/EnglishScript/red/) has Field notes beside the game: a Pokédex that fills in as you play, your moves ranked by usual damage, and a coach that looks three turns ahead with the game's own battle rules. Types, move effects and stat stages are closed types, the story can only go forward one milestone at a time, and a badge can't be taken back. The recorded playthroughs give the same results as before.
- The item of `the total of ... for each <item> in ...` can have a name of several words.
- `Keep` sentences are worked out again after `Whenever everything has settled:` if that block changed something. A page could show an old value until the next event.
- `Look 3 steps ahead` compares states by what has changed since the start. In the Pokémon demo a plan takes about 10 ms instead of up to 800 ms.
- Large programs with promises compile faster. The Pokémon demo with its new promises took 24 seconds before this change and takes under 5 now.
- Fixed: a promise in one verb made the compiler refuse another verb, one with no promise, that left a loop early with `Stop.`
- Fixed: `This verb changes only` counted reactions to properties that the verb can't change.
- Fixed: showing a refusal by a `Policy` crashed when nothing caught it.
- Fixed: `--lint` showed a line of the main file for a suggestion about another chapter.
- Fixed: `--questions`, `--challenge`, `--emit-lean` and `--eval` refused programs that begin with `Use structured English.` or are written in Spanish.
- Fixed: `Once a journey is <state>, it may never become <state>.` was refused for the states of a lifecycle when a state has more than one word.
- Fixed: a program's own `To compose mail:` could not be used, because `Compose` was always read as writing a kind of text. The hotel in `apps/grand-english` failed for this reason.
- Fixed: `native` crashed on a program written in Spanish. It now says that it doesn't take them.
- Fixed: the message about a verb that keeps using itself named a limit of 200 levels. The limit is 2,000.
- Fixed: an `Upgrade` refused `Previously, an order had ...`, because only `a` was accepted.
- Fixed: Prove on the website left out the rules that the prover can't settle. It lists them now, as `--prove` does.
- Fixed: `check` and `install` refused `apps/red-syntax`, because its lock was out of date. The suite now checks the lock, and runs the hotel's tests and the campaign's examples.
- The website has pages about [building an executable](https://monstercameron.github.io/EnglishScript/native.html), [other languages](https://monstercameron.github.io/EnglishScript/languages.html) and [the reader study](https://monstercameron.github.io/EnglishScript/reader-study.html).
- Added a value for each item (#56): `the set of`, `the list of`, `the total of` and `the product of` `<value> for each <word> in <collection>`, with an optional `where`. The math forms `{...}`, `[...]`, `Σ` and `∏` accept worked-out values, conditions and groups of things.
- Values worked out before running (#86) can be lists and sets and can use loops. `Let the <name> (<type>) always be worked out before running:` opens a block for a longer calculation.
- Ordering by several properties (#120) no longer depends on the order of the source list: things that tie follow their creation order. `<list> is in order of <keys>` is a new condition, and the prover follows length, members and order.
- Rules can look at a thing's past (#47): `A patient's chart version may never decrease.`, `Once an order is shipped, it may never become cancelled.` and `An order may never become shipped before it is paid.`
- Relations between things (#52): `A junior (clinician) reports to a senior (clinician) when: ...` can use itself, so `If Maya reports to Lin:` follows the whole chain.
- A generator can `Give the next value` inside `If`, `For each`, `While` and `Repeat` at any depth, and reads `the lines of the file` a line at a time (#89).
- Equations (#55) accept brackets, several values, nested calls, `e⁻ˣ`, `√`, `^` and signatures with intervals. Raised powers and `√` work in ordinary sentences, and an approximate number can be made negative.
- `Whenever a <kind>'s <property> changes:` watches any stored property. A stored assessment now sets off reactions, and a loop of reactions that would ask a judge about the same evidence again is refused (#66).
- The prover counts the words of a text, and knows the word limit of `Summarize ... in at most 20 words` (#49).
- A role view may show a private property, or one worked out from it. It stays private inside the view, so it still can't go to a model, a file or the web (#15).
- `In every case, total spending from Monthly AI never exceeds $500.` can be proved, under the named assumption that model providers stay within their declared limits (#29).
- `First, read the description as a date.` with `If that fails:` and `If the date remains unknown:` tries the exact reader, then a model, then a person. Origins such as `was inferred` follow values through verbs, text and worked-out values, and the prover checks them (#113). `Ask` accepts a date.
- Corrected a false proof: after `Interpret ... and set <name> to the result`, the prover still believed the old value.
- `It is understood from a message (text), ...` gives a record its reading rules (#118). A `must` rule can be any exact condition, a broken rule sends the model back to try again, and the prover knows the rules. Records read from JSON or a model can hold patterns. Certificates list `Understand`, `Extract`, `Interpret`, `Summarize`, `Rewrite` and `Translate` as empirical.
- A file can say `A successful <verb> requires:` and `<Verb> must never:`. Exact lines become promises that are proved, and the rest are listed as review notes for a person. `Implement this to satisfy its purpose.` stands in for steps that are not written yet, and `--synthesize` can retry a model with the reasons a body was rejected and `--write` the one that passes (#73).
- Tensor calculations, network training and long simulations of differential equations can be compiled through MLIR and run in the process (#132). Simulations of 50,000 steps or more do this by themselves when the `mlir` and `llvm` extras are installed, with exactly the same numbers.
- Network training and many simulations at once can run on a graphics card (#131), with `device="graphics card"` or `device="automatic"`. The WebGPU tensor backend measures the device by itself and also covers `softmax`, `sigmoid`, `tanh` and their gradients.
- Rewritable verbs with loops, and their revisions, run as machine code in the same process when the `llvm` extra is installed (#129). A 1,000-round loop ran about 30 times faster.
- `lean/Semantics.lean` has a symbolic checker, with a proof in Lean that a verb it accepts keeps its promises for every allowed input.
- Fixed: `native --backend lean` went through every thing of a kind when a "For each" chose only some of them, such as "For each knight whose age is 5". It now says that it doesn't support such a loop.
- Native verbs use proved `works only when` conditions, permanent properties and their rules, and `While` loops with a proved measure to leave out overflow and zero checks (#125).
- `python -m englishscript native` builds whole programs into one executable through C, with things, rules, verbs, `Try`, `Whenever`, `Keep` and questions at the keyboard. The output, the problems and the exit code are the same as in the interpreter; what it can't translate yet is refused. See `docs/NATIVE.md` (#121, #123).
- A built program that goes through many things of one kind keeps their properties in columns and handles several at a time, with money in exact cents (#122, #126).
- A built program shares a `For each` loop among the computer's cores when the result provably stays the same (#124).
- Built programs can wait, run strands, use time limits, and use libraries written in English, seeded randomness and the working-out parts of the system and dynamics libraries (#121, #123).
- On a Python without the global lock, a `For each ... at the same time` can run on several threads, with the same output (#130). Random draws inside such a loop are allowed now, and each round has its own.
- Fixed: on a busy computer, waits that ended at almost the same time could go on in the wrong order, and a `Try within` could give up on a wait that had ended in time.
- One program can run in several places: `lives on`, `may never leave`, `On the server:` and `--build-places` (#80).
- A program can be written in Spanish. Its first line is `Este programa está escrito en español.` Problems are shown in Spanish too, and Spanish programs can use adjectives, `Cuando`, sets, maps and chapters (#95).
- `python -m englishscript native program.english --backend lean -o program` builds a program through Lean and leaves out every rule check that Lean proves unnecessary (#91).
- Reactions, `Keep` sentences, a kind's properties and whole chapters can be upgraded while a program runs (#94). A private value no longer appears in the message about a broken rule.
- Native code leaves out the zero and overflow checks that a proof makes unnecessary, and `--report-perf` names the sentence that allowed each one (#125).
- Added `lean/Semantics.lean`, a larger formal model of the language with a proof that accepted runs stop and keep their promises (#87).
- Fixed messages that crashed the compiler instead of being shown, such as a role view with a badly written line or a confirmed cache used with an unknown name.
- Added `examples/civilization.english` (#100), a small society that runs for 50 generations with proved conservation of food, votes tried out in imagined futures, and a spending limit on model advice. The prover now follows `For each ... at the same time` as it follows an ordinary loop.
- A named step can be undone (#77): `Do as a step called "...":` and `Undo the step called "...".` put back the step's changes and those of its reactions, and `To compensate for ...` handles what can't be taken back.
- `--connect SOURCE TARGET --adapter FILE` writes a proved chapter that joins two programs (#83), with exact unit conversion and choices stated as sentences.
- A model can write the proof steps that Lean couldn't find (#74): `--prove --prover lean --model SPEC`. Lean checks every suggestion, and steps outside a fixed list of proof words never reach it.
- Single-use values are followed everywhere: in strands, reactions, `Try`, possibilities, and when a verb gives one back. Several ways to use one twice or lose it are closed, and using a thing after removing it is refused inside verbs (#70).
- Spanish programs check gender, number and contractions such as `al` and `del`, and both languages gained dates, decimal and negative numbers, and verbs with several roles (#95).
- The website shows its reading pages at once. A page that only shows text is plain HTML, and Python loads only where a page needs it (#16).
- A rewritten verb can use other verbs and `Repeat`. `Install <name> for 25% of calls.` tries a revision on part of the calls and compares it with the active one, and a revision that breaks a rule goes back to the one before it (#63).
- `--report-perf` explains each loop in plain English: how it runs, which reactions and checks it repeats, and a change to try when that change can't alter the result (#128).
- `To work out attention from Q (matrix of n × d_k), ...` takes matrices of any size, with every shape checked before running.
- `Continuously for each car:` declares how properties change, `Simulate every car for 6 seconds with a step of 0.01 seconds.` runs it, and `Whenever a car's position becomes more than 20 metres:` reacts to a limit, also outside a simulation. Properties can be `approximate`.
- Fixed: a property such as `(length, if any)` stopped the compiler with a Python error.
- Fixed: when a `Try` waited after adding to a thing's property, another change made to that property in the meantime was lost.
- `Forget` also forgets every copy made from a field, and `the erasure report for Alice's history` counts what was erased and names what the program can't check.
- `Look 90 days ahead for cash, giving ...:` plans exact daily draws for up to 365 days, or names the first day that cannot work. `for stock` plans orders in the same way.
- `python -m englishscript migrate UPGRADES DATA --to VERSION --output FILE` applies proved upgrades to a JSON file of records and writes a new file.
- `Correct` records a retroactive change to a historical property, and `Whenever a worker's salary is retroactively changed:` reacts to it.
- `--decision` shows checks in the order they run, how earlier steps affect them, and the rules, reactions and failures involved. It withholds copies of private values and rules about private properties.
- A verb that changes stored properties can be rewritten while the program runs, once the new body is proved against its contract and the program's rules.
- A constitution must pin every chapter it uses. Before, a law could be removed by editing such a chapter in place. An amendment can no longer make a field unforgettable or keep it for longer (#35).
- `Mixture(... at 60%, ... at 40%)` combines distributions, and a discrete delay can be added to a Normal one (#44).
- Fixed: `Find` said that no answer exists when a probability rule used a named distribution. It also did that for other rules it could not use over a range of numbers; it now refuses those (#44).
- Fixed: a rule about a subkind was not kept when a thing was changed as one of its parent kind, such as `A knight's health is never less than 5.` and `Subtract 3 from the creature's health.` The change is now refused, and `--prove` no longer calls such a rule proved. Built programs already refused the change, except for a value kept with `Keep each creature's health as ...`, which they now check too.
- Fixed: `--prove` said `Proved rule` for a `No two ... may have the same ...` rule that it could not settle. It now lists every rule it can't settle as `CAN'T TELL for every change`.
- The reader study (#138) is a page that anyone can open: <https://monstercameron.github.io/EnglishScript/study/>. Readers predict, point to a line and change a program, and `tools/reader_study.py` scores the change by running it. Results from models and people are kept apart. The plan is in `docs/READER_STUDY.md`.
- The decision view (#137) starts with the numbered steps, then the limits and checks. What isn't recorded is listed at the end instead of filling the first screen. If another sentence tests the same limit, the view lists it.
- An action can be steps that are tried in every remaining reality, with `If no single action fits every reality:` (#85).
- `Look 3 steps ahead, giving ...` can try ordinary steps on the world itself and leaves it as it was (#96).
- Tensors: given values, more neural operations, and `the shape of X is ...`. Fixed: a false promise about a symbolic shape was reported as holding (#84).
- Dataset upgrades support money, defaults, choices between two calculations, kept totals and chains of versions (#61).
- The calculus library finds more antiderivatives (inner functions, products, square roots) and has `the approximate definite integral of`. The dynamics library has `the simulated boundary crossing of`, which finds crossings inside a step (#93, #92).
- `Revise ... and let <name> be the result where <condition>.` keeps a condition through every round, and promises can rely on the number of proposals (#65).
- `Wait for the decision on <request> and let <name> be the decision.` gives `approved`, `rejected` or `timed out` as a value (#40).
- Supervised workers can be paused and resumed, `If the restarts run out:` says what happens then, and a worker that fails leaves no half-made change (#59).
- `This verb may use checked rules.` lets proved and tested rules answer the clear cases of a verb that asks a judge or a model. A rule that drifts from the judge is withdrawn (#119).
- `--mine-specs ... --draft FILE` writes what a trace suggests to a new file for review (#97).
- `($10 * the sigmoid of level) rounded to the nearest $0.01` turns an approximate amount back into exact money, the square root of a written perfect square is exact, and promises about approximate values are proved from their ranges (#21).
- `Adapt <imagined> to reality and let <name> be the result where:` finds the closest numbers that meet real constraints. An imagined value can no longer slip into real state through a calculation or a loop (#26).
- Patches cover things, marks and variables, can be applied to and reversed on a held snapshot, and raise `a patch conflict` (#64).
- `Let renovation be $8,000 to $12,000.` makes a range, two ranges can be multiplied or divided, and a model can reply with a range (#34).
- Page proofs accept `The Checkout button is provably ...` and `mounted only when`, and cover values that reactions change. Confidential text is refused in a public element also when a verb writes it (#18).
- A view shown only by guarded routes is left out of the page unless a guard holds, and this can be proved (#30).
- `--challenge` separates proved promises from ones that only survived, respects preconditions and `--actor`, and replays a saved attack with `--replay-case` (#27).
- The guarantee report lists guided searches: exact solutions, with the judge affecting only the order (#114).
- Conditions can speak about positions in a list (#43): `marks[2]`, `∀ i ∈ [1, |marks|), marks[i] ≤ marks[i + 1]` and `is a permutation of`. The prover shows that a sorted answer is sorted, and follows conditions about every position or every pair through loops and additions.
- Fields can expect an `email` without a declaration. The prover no longer keeps a field's old value after the program changes its wording (#41).
- The prover follows `or else` and `or else fail because` on optional numbers, dates and things.
- A running page checks text contrast with the colors each element inherits from its panels (#17).
- `--simplify` also removes unused `Let` values, repeated checks and redundant policy rules (#99). `improve` accepts calculations with `If` branches, comparisons, text or choice answers, and helpers (#98).
- `--mine-specs --against` checks candidates inside `If` branches and proposes sums such as `opening + received == closing` (#97).
- `Map each <word> in <list> using <cache>, at most <count> items, and let <name> be the results:` looks up a whole list and works out what is missing. `With confirmation of <name>:` and `Reuse confirmation for the <role>.` carry an approval into a verb (#116).
- `Match each` accepts `and a margin of at least 15%`. The margin applies to each match and to the whole assignment (#115).
- A thinking profile's `within` limit now stops waiting at the deadline when a listener is slow, and `--questions` asks about timed blocks outside `Try:` (#50).
- `--describe` lists what each role may do, see and is refused, and every `Within an allowance of` block. `--describe --ask "What may a customer do?"` answers one question (#20).
- `--certificate` and `--describe` list taught concepts. `--eval-results report.json` adds the held-out results from `--eval --json` with the kinds of failure, and marks them stale when the concept or its test cases changed (#19).
- `Compare` and `Rank` send a thing's properties to the judge, not only its name. `Rank the articles by ...` ranks a whole kind, `Judge whether the invoice contradicts the purchase order and let risk (percent) be the chance.` asks about two values, and the prover knows a ranking holds exactly the same items (#32).
- `Compose a customer response about the order where it must contain the order's code and let message be the reply.` has a model write a text type with `must` and `should` rules, and asks again when a rule or a goal is not met. A `must` rule can be any exact condition and the prover assumes it. `the number of words in <text>` works in every sentence, and the prover follows `contains`, `starts with` and `ends with` (#37).
- A property, a variable or a named type can belong to a domain or an interval: `A customer's balance belongs to [$0, ∞).`, `A quantity is ℕ₀.`, `[0°, 360°)` and `[-273.15, ∞) in Celsius`. Money refuses `ℝ` (#31).
- A `Find` whose numbers are all written is solved while compiling, so it needs `If none exists:` only when it has no solution (#28).
- `Keep` works in both directions for variables, whole kinds and named things. `When the invoice's total is changed: Adjust the invoice's subtotal, preserving the tax rate.` names what a change is worked back to. Every linked value changes at once, in verbs and reactions too, and the prover follows both directions (#51).
- `--diff` gives an example from every region where two versions answer differently, compares verbs that only give a value back, lists changed properties, and checks promises that the new version no longer writes. It no longer calls a value changed when the difference comes from a calculation it cannot follow (#33).
- `--what-if-removed` replays recorded incidents with and without the line, and lists the limits that would be lifted and the values that would change. `--why` compares the program with the version from before the line was changed. Replays now cover programs with verbs, reactions and chapters (#46).
- `--diff` no longer reports a worked-out value as changed only because it reads a property or a variable, and its example names the properties involved.
- `--questions` no longer asks about a subtraction or a divisor that a condition has already checked, and no longer asks about a confidential property without naming a line (#42).
- `--questions` no longer stops with an error when the program has a proved promise.
- `--pin` prints the content pin of a chapter, and the message about a changed chapter gives the new pin (#79).
- `Find agreement for price from $700 through $1,200 in steps of $10:` accepts money and values worked out by the program, and can stand inside a verb (#67).
- `A premium plan behaves like a standard plan, except that:` describes a kind by its differences, and every rule is checked again for the new kind (#78).
- `Store owes Alice a delivery for the order within 5 days.` records an obligation, and `Discharge the delivery obligation for the order.` settles it without a variable (#38).
- Measured values work in lists and with `total`, `average`, `larger of`, `clamped between` and similar forms. `square` and `cubic` units, square roots of measures and money rates such as `$20 per hour` are built in (#24).
- A property that holds knowledge can be `considered current for <time>`, and `Whenever a <kind>'s <property> is no longer current:` watches it on every thing (#57).
- Consecutive `according to a judge` comparisons of the same items (#117), and both orders of a preference, go to a batch judge as one request.
- `Whenever` and `Now` explain that a judged adjective needs an explicit `Judge whether` sentence (#48).
- A variable remembers that its list has at least one item (#53), so `the first of` and similar selections need no stand-in until a sentence may empty the list.
- Closed a privacy gap: `Stop.` and `The answer is` inside a loop, reached because of private data, now count as revealing it to the sentences after the loop.
- Corrected three false proofs about filtered collections. The prover now checks whether a condition can fail, keeps the values that a condition used, and drops a fact once a property it read may have changed. A loop over a filtered collection knows that each item met the condition.
- Added System 1 `Recognize` with calibrated abstention (#13), grounded System 2 `Extract` (#14), role projected views (#15), semantic collection filtering (#111), hybrid site building (#16), and verified calculations (#112).
- Rechecked the earlier findings on model tools, generated cases, integrity and explanations. See [the follow-up review](docs/RESEARCH.md#49-follow-up-on-the-release-reviews) for the remaining limits.
- Added event history (#135), named relationships (#136), a source-linked decision view (#137), and the tasks and scoring of a reader study (#138). The study has no results from people yet, so #138 is still open.
- The campaign project reads typed data from JSON and shares the same chapters across the program, browser and authored checks. Its [progress diagram](apps/red-syntax/progress.md) is checked against every pair of milestones.
- Added typed page routes, unnamed markup, container queries and fields whose validity follows a declared value type. A field's wording remains available when it cannot be read as that type.
- Added explicit judge assessments, glossary checks for translation, and comparison in both presentation orders. A tie yields `nothing`. The judge's score remains an opinion.
- Added explicit comparisons with confidence thresholds and stable ordering by several stored fields. The prover separates cached judgments across different judge scopes.
- Added export of reviewed public, synthetic concept examples and a model comparison command. The report separates measured outcomes on held-out cases from configured cost estimates.
- Added library effect declarations and host-managed approval requests. The same file-access restrictions apply when an authored verb calls the library.
- Added checks for linear changes across versions, exact ranges, finite pairs, answer counts and bounded lifecycle paths. Unsupported proof cases can remain unknown. See [the proof guide](docs/PROOFS.md) for the limits.
- The LLVM path supports a scalar subset with exact rational and USD arithmetic. The compiler checks proof metadata against the values used by the generated program before emitting LLVM assumptions.

## 1.13.0 — `E2`: Explainable Programming (`because`, `Explain`, & `Explain what would have to change`)
- Added optional `because <text>` causal reason tags on `The answer is <value> because <text>.` (and `Choose the answer by:` rows) plus the built-in `explanation` record type with `summary (text)` and `factors (list of text)` (saying an explanation prints its `summary`).
- Added `Explain <binding> [and let [the] <name> be the explanation].`, `Explain why <binding> is <value> [and let [the] <name> be the explanation].`, and `Explain what would have to change [in <target1>, ...] for <binding> to be <desired-value> [and let [the] <name> be the explanation].` (with `and set <target> to the explanation` and bare printing forms).
- Added zero-overhead opt-in `ProvenanceLog` tracing (`traced_for_explain`) with call-time `World._snapshot()` input snapshots (so post-call mutations never corrupt causal traces or recourse), exact minimum-L1 linear counterfactual recourse via `solver.solve_min_l1_recourse` verified by snapshot re-execution, honest mismatch and nonlinear fallbacks, `permanent` target refusal, `P11` SPARK privacy tainting, and `E5` Biba integrity propagation across explained decisions.
- **Note — Open Issues Remaining (week-end closeout after fixing Round 1 Critical `C1`–`C6`, Major `M1`/`M3`, Minor `m2`):** Round 2 critic re-verification and 3 remaining items (`M2` whole-number refinement recourse stepping/nudge, `m1` USD local `Add` augmented assignment in symbolic recourse, and `m3` transitive `counterfactual_forbidden` check in `_callable_has_external_effects`) remain open and are detailed in `docs/RESEARCH.md` §49 for follow-up hardening.

## 1.12.0 — `E1`: Counterfactual Programming (`Suppose:` & `Consider these possibilities:`)
- Added `Suppose:` and `Suppose, giving (<inert-value-type>) and let [the] <name> be the result:` isolated dry-run blocks that unconditionally roll back all reversible `World` state (things, variables, marks, answers cache, revisions, pending swaps, confirmed caches, provenance log, handlers, RNG, authorizations, settlers, and mock clock) on every exit while keeping monotonic external API spend outside rollback and enforcing a recursive inert-value-type check so live `Thing` references cannot escape.
- Added `Consider these possibilities:` with quoted unique `Possibility "<label>":` branches, mandatory `Carry out the possibility with the smallest|largest <expr>[, provided <condition>].`, and optional `If none fits:` continuation (raising recoverable `a missing solution` when omitted and no branch qualifies), directly committing the winning branch's snapshotted state and buffered output without double execution.
- Added static effect isolation inside `Suppose:` and `Consider these possibilities:` (refusing unmocked `Ask the web`/`Send`, file writes, waits, concurrency, `End the program.`, `Authorize`/`Revoke`, `page`/DOM/external library mutations, impure `Perform`, and transitive calls or triggered reactions with forbidden effects), plus SPARK `P11` privacy, `E5` integrity propagation, idempotent `World._snapshot()` restore, and System 3 `SSuppose`/`SConsider` verification in `prover.py`.

## 1.11.0 — `L1`: Lean 4 Tier-1 Escalation Backend (`--emit-lean` / `--prover lean`)
- Added `englishscript/lean_backend.py` lowering pure worked-out values, state-passing verbs, kinds (`structure`), choice sets (`inductive`), explicit `E15` assumptions (`axiom`), and promises (`theorem`) to self-contained core Lean 4 (`Init` only, zero Mathlib) with exact rational `EsRat` arithmetic and cross-multiplied comparisons (never integer division) plus mandatory non-zero divisor proof obligations.
- Added CLI `--emit-lean <FILE>` and `--prover simplex|lean|auto` (with `prove_source(..., prover=...)` and `build_certificate(..., prover=...)`), escalating `[unknown]` System 3 obligations cleanly to Lean 4 under `--prover auto`, mapping verdicts back to exact EnglishScript source lines, reflecting Lean assumptions in `GuaranteeCertificate.conditional`, and strictly rejecting missing `lean`, non-zero exit codes, or any `sorry` output.
- Added injection-safe identifier mangling (`es_*`), zero raw prose comments in emitted Lean modules, and Pyodide bundle exclusion (`app_builder.py:EXCLUDED_MODULES`).

## 1.10.0 — `P4`: Unified Declarative Constraint Solving (`Find ... where: ... Maximize/Minimize/Prefer`)
- Added unified `Find a | an <name> (<decision-type>) [and ...] [within <N> steps] where:` blocks with optional `Maximize <expr>.`, `Minimize <expr>.`, lexicographic `Prefer:` (`The smallest ...` / `The largest ...`), and `If none exists:` continuations.
- Added bounded scalar (`whole number between`, `number between`, `<currency>/money between`, `percent between`, `time between`, bounded constrained value types, plain choice sets), finite assignment (`map from ... to ...`), and finite subset (`set of ... [from ...]`) decision variables solved deterministically by the exact-rational CP / `AllDifferent` / Simplex / Branch-and-Bound engine in `englishscript/solver.py`.
- Added pure-rule enforcement inside `Find ... where:` (blocking imperative statements, external reads, AI/web/file effects directly and transitively through worked-out values, nonlinear decision-variable multiplication/division/powers, unbounded domains, and strict inequalities on continuous optimization ranges), recoverable `a search limit` step budgets, SPARK privacy (`P11`) and `E5` integrity propagation across bound values and `If none exists:` feasibility channels, and System 3 (`SFind`) constraint injection into `prover.py`.

## 1.9.0 — `E5`: Evidence-Aware Programming & Biba Integrity Lattice
- Added `(verified evidence of <type>)` and `(verified evidence of <type>, if any)` verified-evidence type modifiers, readable anywhere `<type>` is expected while refusing direct `Set`, `and set`, `Keep`, or literal forgery, and enforcing underlying refinement constraints.
- Added `Establish <target> using <evidence-expr> [, confirmed by <actor>].` with 3-level Biba integrity tracking (`opinion < unverified < verified`), implicit control-flow `pc_integrity` propagation across `If`/`Otherwise`, `Depending on`, loops, early exits, `Try:`/`If that fails:`, helper calls, reactions, and authenticated `, confirmed by <actor>` checks (requiring the active un-tainted `E9` actor and blocking model-tainted `I4` tools).
- Added contract promise `This verb provides verified evidence.` (supporting both inline and chapter-alias providers, upgrading unverified user input to verified evidence while statically refusing providers that return model/judge opinions directly or transitively) and global integrity policy `No model's opinion alone may establish <kind>'s <property>.` (proved statically in System 3 and enforced across whole-program call/global/field/creation/keep graphs).
- Added whole-program cross-verb opinion-taint propagation blocking `opinion` laundering into `Establish`, `Acting as <actor>:`, and policy-governed properties.
- **Note — Open Issues Remaining (1-hour timebox cap reached after Round 2 Critic fixes):** All Round 1 findings (`C1`–`C6`, `M1`–`M5`, `m1`–`m3`) and Round 2 regressions/core items (`R2-C1`, `R2-C2`, `R2-C3`, `R2-C4`, `R2-C6` `and set`, `R2-C8`, `R2-M1`, `R2-M2`) are fixed and verified across 15 tests in `tests/test_sa_1_09_e5.py` and the full repository test suite; 3 deep interprocedural Round 2 items (`R2-C5` indirect `pc_opinion` deps at calls/`Now`, `R2-C6` opaque verb-parameter `Perform`, and `R2-C7` indirect `Try:`/`If that fails:` helper/flag propagation) remain open and are detailed in `docs/RESEARCH.md` §49 for follow-up hardening.

## 1.8.0 — `S13`: QuickCheck-Style Property-Based Testing (`SplitMix64` + Shrinking)
- Added `For <count> generated cases with a | an <var> (<type>) ...:` blocks (`1 <= count <= 100,000`) with automatic generators derived from built-in types, constrained value types (bounds, whole numbers, patterns, finite sets), choice sets, `P6` initial lifecycle states, records, and entity kinds (respecting `Always`/`Never` and uniqueness rules).
- Added deterministic `SplitMix64` seeding (`--test --seed <value>`, defaulting to `0` in `--test`) and greedy shrinking up to 256 steps inside `World._snapshot()` rollbacks, reporting shrunk counterexamples cleanly in `--test` and listing every property test under Empirical Properties in `GuaranteeCertificate`.
- Refused non-positive/non-whole case counts, blocks without a `For example` check, ungeneratable types (verbs, contracts, bare `thing`), and external effects (`Ask the web`, file writes, `Ask` from person, waits, `End the program.`, and unmocked `Ask the model`/`Judge`, including transitively through verbs and reactions).
- **Note — Open Issues Remaining (1-hour timebox cap reached during Round 4 Final Verification):** Rounds 1–3 findings were all fixed and covered by 12 passing tests in `tests/test_sa_1_08_s13.py`, while Round 4 verification hit the 1-hour cap with deep recursive choice/record shrink depth blowup noted in `docs/RESEARCH.md` §49 for follow-up hardening.

## 1.7.0 — `I4`: Typed System 0 Tool-Calling for Models
- Added `Ask the model ... [where <cond>], allowing up to <K> calls [allowing changes under <actor>] to:` with typed System 0 tool blocks (`Work out the <name> ...` and `<Verb> ...`).
- Enforced compile-time tool call bounds (`1..32`), read-only/effect-free defaults (blocking `web`, `files`, `model`, `judge`, private returns, and unpermitted mutations), sticky `model_tainted` enforcement under `E9` authority, runtime argument + `works only when` validation, structured tool-call dispatch preserving the JSON-serializable 4-arg listener contract and `Transcript` replay, and conservative `prover.py` havoc for mutating tools.
- **Note — Open Issues Remaining (timebox cap reached after 9 critic rounds):** 6 deep edge-case issues remain open (5 critical, 1 major: `propagate_privacy` container-before-value ordering in lists, `Depending on` early-exit `pc_exit` taint, conditional `AuthorityRule`/`spends_expr` privacy oracle, read-only `spends` budget rollback without `allowing changes under`, `AssumptionDef` `call_deps`/`Effects` tracking, and read-only `needs_actor` tool inside a `needs an actor` verb) — all detailed in `docs/RESEARCH.md` §49 for follow-up hardening.

## 1.6.0 — `E15`: Explicit Assumptions & Guarantee Certificates
- Added formal assumptions (`An assumption called <name> is that <condition>.`), prose assumptions (`An assumption called <name> is "<prose>".`), and scoped `Provided <name>:` / `Provided these assumptions hold:` blocks.
- Added static contradiction detection across formal assumptions, runtime assumption re-checking on mutation, `GuaranteeCertificate` generation (`englishscript/describe.py`), and CLI `--certificate`, `--format`, `--strict-guarantees`, and `--allow-assumptions`.

## 1.5.0 — `W5`: Three-Tier Web Compilation Targets
- Added `englishscript/web_targets.py` with Target 1 zero-JavaScript static site compilation (`build_static_site` / `--build-static`) and Target 2 standalone HTML/CSS/JS compilation (`build_web_app` / `--build-web` / `--ai-proxy`).
- Enforced compile-time + System 3 proof gating across all web targets and prevented browser apps from embedding model keys.

## 1.4.0 — `E9`: Authority-Oriented Programming & Budgeted AI Delegation
- Added top-level authority rules (`Only <kind> may <verb>.`, `<actor> may <verb> [when <cond>].`, `Nobody may <verb>.`, `No model may <verb>.`), `This verb needs an actor.`, `This verb spends <expr>.`, `Acting as <actor>:`, `Authorize <grantee> on behalf of <grantor> to <verb> [up to <money>] [until <date>].`, and `Revoke <grantee>'s authorization from <grantor> to <verb>.`.
- Enforced compile-time actor-scope requirements, monotonic attenuation on nested `Acting as` blocks, sticky model taint, real-time grant expiry outside `--test`, and static `Nobody may` refusal in System 3.
- Added `tomorrow` and `yesterday` built-in calendar date values.

## 1.3.0 — `P2`: Tail-Resumptive Scoped Effect Handlers
- Added `This verb/value needs <a/an contract>.`, `Using <provider> as the <contract>:`, `Using the fixed date "<YYYY-MM-DD>" as the clock:`, `Using the replay "<path>" as the judge/model:`, `In the <contract>, <verb ...>`, and ambient contract verb resolution.
- Added compile-time missing-ability diagnostics, handler-stack snapshotting across `Whenever` reactions and `Strands`, and handler-scoped model/judge caching.

## 1.2.0 — `P6`: First-Class Entity Lifecycles
- Added choice-set and kind-shorthand lifecycle declarations (`A <kind/choice> begins as <state>.` and `A <kind/choice> may move from <states> to <state>.`), automatic initial-state defaults, unreachable-state refusal, and `Whenever a <kind>'s <prop> becomes <state>:`.
- Added mandatory System 3 transition verification across static and dynamic assignments plus runtime transition guards and refusal of `Now <thing> is not <state>.` on lifecycle states.

## 1.1.0 — `P11`: SPARK Information-Flow & Non-Interference
- Added path-condition (`pc`) taint tracking across `If`, `While`, `Repeat`, `For each`, `Depending on`, `Choose the answer by`, early exits (`Stop`, `Stop repeating`, `Skip`), and `Try:`/`If that fails:` covert channels.
- Added `The answer depends only on ...` / `<target> depends only on ...` dependency contracts with pure loop-free 2-run relational self-composition in `prover.py` and pure-stdlib `englishscript/solver.py`.
- Added audited local declassification (`Release <name> as public because "<reason>".`) with a Declassification Ledger in `--prove`.

## 1.0.0 — Initial Stable Release
- Full System 0/1/2/3 EnglishScript compiler, symbolic prover, linter, web/page libraries, Pyodide app builder, and 1.0.0 feature test suite.
