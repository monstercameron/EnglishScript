# Who guards this square in Viridian Forest?

Read [the question in story.english](adventure/story.english) first. Imagine the player just moved to column 26, row 33. Bug Catcher 1 can see that square. After you beat him the same question answers `nothing`. Walking decides what happens next.

```english
Let the guard be whoever guards this square in Viridian Forest.
If the guard is not nothing and (Journey's column is not the old column or Journey's row is not the old row):
  Hear the guard's challenge from the guard's opponent.
  Stop.
```

[Main](main.english) is the playable entry. [Panel](panel.english) starts the browser interface. [Checks](checks.english) runs examples against the same chapters. [The project](project.english) names those entries, the Page dependency, settings, arguments, permissions and data files. [The glossary](glossary.english) defines the shared types. The [chapter list](chapters.json) orders the source reader. The [reference application](../../docs/red/main.english) runs independently.

To change what someone says, edit [the replies](data/topic_replies.json). To change which fields every reply must have, edit [Characters](world/characters.english). To change when someone can answer, read [Conversation](world/conversation.english). The same division applies to [drawing coordinates](assets/) and [drawing actions](presentation/).

From the repository root, run `python -m englishscript install apps/red-syntax` to verify the lock, then `python -m englishscript test apps/red-syntax` to check the examples. Use `python -m englishscript run apps/red-syntax --player SAM` to change the default trainer name. The source ZIP from `python -m englishscript build apps/red-syntax` contains the EnglishScript project. The browser preview also uses the host files listed in [preview.json](preview.json).

| Book | Where to start |
| --- | --- |
| Adventure | [Modes and milestones](adventure/foundation.english), [story decisions](adventure/story.english) and [recorded milestones](progress.md) |
| Battles | [Combat](battles/battle.english), [commands](battles/commands.english) and [party](battles/party.english) |
| Inventory | [Purchases and supplies](inventory/pack.english) |
| World | [Maps](world/maps.english), [people](world/people.english) and [conversations](world/conversation.english) |
| Presentation | [Drawing a battle](presentation/arena.english), [opening](presentation/opening.english) and [music](presentation/sound.english) |

Inspect the files, sections, direct dependencies and actions with `python -m englishscript apps/red-syntax/main.english --outline`.

Run these from the repository root in separate terminals.

```powershell
python -m unittest discover -s apps/red-syntax -p 'test_*.py' -v
python tools/serve_preview.py apps/red-syntax/preview.json
```

[Play locally](http://127.0.0.1:8768/red-syntax/) or [watch the recorded badge run](http://127.0.0.1:8768/red-syntax/?watch=badge). The browser needs access to the same Pyodide distribution as the reference.

**For a business review**, try the two purchases in [pack.english](inventory/pack.english). What happens if the buyer has exactly 300 coins? What if they have 299? Find the offer and read the two `Finish with` blocks. Each shows what changes and what the buyer receives. Follow the named balance and count into the writes. A price change belongs in the offer. The examples independently record the agreed boundary, so changing the price should make someone revisit those expectations.

**For a language review**, compare the forest guards with [invoice reviewers](Collections.md#would-the-same-syntax-work-for-an-invoice). Both use a typed question, a local data pattern, range membership and a uniqueness check. The application supplies words such as `guards`, `reviews`, `undefeated` and `watches`. The language supplies binding, types, selection and the meaning of the check.

## How to read the program

| Follow | Find the decision |
| --- | --- |
| [main](main.english) → [story](adventure/story.english) | A key goes to the mode at entry, once. Walking checks the guard before counting a grass step. Speaking starts a passage. Only an explicit wait defers code. |
| [foundation](adventure/foundation.english) → [story](adventure/story.english) | Follow `Advance` through nine milestones. The lab loss still opens the parcel errand. Brock's badge and 1,386 coins arrive together. TM34 waits for five complete passages, which can span more than five keys. |
| [commands](battles/commands.english) → [battle](battles/battle.english) → [party](battles/party.english) | Follow `Fight`, `Settle the exchange`, then `Resolve`. With both sides down, the last foe means a win without experience. With a reserve, send it first, then handle the player's faint. |
| [learnsets](battles/learnsets.english) → [battle](battles/battle.english) → [arena](presentation/arena.english) | A move name and its remaining uses travel together. Teaching preserves uses only when the old slot and name both match. Drawing and fighting read the same record. |
| [pack](inventory/pack.english) → [party](battles/party.english) | Trace an item from its source to its count. Follow both random draws of a throw. A failed first draw skips the second. |
| [conversation](world/conversation.english) → [people](world/people.english) | Follow a late reply through the session and question checks. Asking a character about a gift cannot award it. The story action can. |

## What happens when I press Start?

Read the row for `walk` in [the mode rules](adventure/foundation.english). It names the keys to use, the scene to draw and the cursor to follow. The same table covers all 20 modes. A missing row is a compile error. The three decisions in [main](main.english) each cover every choice in their column.

Start goes to the walking handler once. It opens the field menu. The controller then reads the **new** mode to find the highlight, music and screen. The old and new positions are values, so moving the cursor cannot change the saved position. Switching from the first row of one menu to the first row of another counts as a change. The shop tracks its own row. The return checks on `Signal movement` protect any effect already chosen by the key.

The page still sends the word `tick`. The controller translates it to a clock tick before routing input. Only the opening and title animate. The last opening frame starts the title music. A tick in battle leaves a pending escape alone. An open conversation blocks both keys and ticks. Conversation requests arrive separately with their own session and question numbers.

Two differences from the reference are intentional. Moving between shop rows now sounds once. A tick sent outside the opening or title has no effect. The recorded badge runs omit ticks, so the [controller examples](checks.english) exercise these cases separately.

## How to keep a decision flat

Read a short condition from left to right. Once it matches, the action or calculation ends.

| Example | What it does |
| --- | --- |
| `If Combat is reporting, stop.` | Return from this action. Its return checks still apply. |
| `If the fighter's health is 0 HP, answer "CANNOT USE".` | Return the reason immediately. The first matching reason wins. |
| `If the old balance is less than the price, finish with:` | Carry out the indented updates, check their promises and return. |

Each short sentence expands to the existing block form. The final `The answer is nothing.` in [the potion rule](inventory/pack.english) is reached only when all refusal checks pass. To see why order matters, imagine a fainted patient and an empty bag. The player sees `NO POTIONS` first.

When several conditions can hold, ask which one wins. In [walking](adventure/story.english), record the old position, travel once and apply the arrival effects. A blocked crossing returns the player and ends the action. A guard challenges only after a change of row or column. The `Stop` after the challenge keeps a grass step from starting a second encounter. These checks run in order.

When exactly one choice applies, use `Depending on …, covering every case`. [Main](main.english) saves the initial mode so a key that opens a menu cannot also choose an item. The compiler reports a missing mode or a mode listed twice.

When the same decision matters twice, save the answer. In [Clash](battles/battle.english) the order stays fixed for the exchange. After the first action, `If Combat is decided, stop.` ends the exchange before the second fighter can act. The two examples at the end of that chapter check health and the random seed, so an extra attempt can fail the example even if it misses.

## What the question mark buys

`Who <phrase>?` declares a read-only computation. `whoever <phrase>` calls it. Fixed words must match exactly, typed arguments fill their declared positions and one visible declaration must match. The return type follows `Answer with`. Every path must return, including absence. The compiler translates the question to the existing `To work out` form. The complete fixed phrase identifies the question. A reader can use `the guard` for a local without reserving that name for the question.

Here “this square” means the place, row and column read from Journey in the body. Reading the answer cannot start a battle, draw a random number or record a win. A saved answer is a local value. Asking again reads the current journey. Use this form for a real domain question. For arithmetic, `the damage from …` already reads well.

## A final update is also a promise

Read [the purchase and both examples](inventory/pack.english). The code tests affordability once. The buyer with too little money sees a message. The wallet and inventory must match their values at the start of the purchase. The first block returns immediately after its checks.

In the second block, the two `Set` statements before `Sound` also describe what must still be true after that call. The sound action writes to Score, which explains its presence in the purchase's permission list. The wallet already has a lower bound in [foundation](adventure/foundation.english). A fighter's health already has an upper bound in [battle](battles/battle.english). Those limits apply to every writer.

### When does each value matter?

| Moment | Meaning |
| --- | --- |
| Action entry | Save the stored fields named by `Leave … unchanged`. Only the chosen block checks those promises. |
| Entry to the chosen `Finish with` block | Calculate all proposed values once, before any update or call in the block. Swapping two fields works because both reads see their original values. |
| Execution | Run the writes and calls in the order shown. Calls see previous writes. |
| Exit | Check the named final values, any `Leave` and independent `Expect` clauses, then return normally through any enclosing action contract. |

Use ordinary steps for a calculation that needs the result of an earlier write. Keep branching above the block. This prototype supports actions without a result. Updates can name stored fields and tally counts. Give each target one update per block and use a field for `Leave`. Use a stable item key. A field holding an object compares its identity. Calls can have other effects within the action's permissions. A failed check does not roll back earlier writes.

**Where a separate spec earns its keep.** A mistaken `+ 2` would faithfully deliver two items. The example for exactly 300 coins requires one. A hidden helper that changes the wallet after the write can violate the final value even when the formula is right. The [timesheet example](Finish.md) shows how an independent accounting rule catches a third kind of mistake.

Keep `On return` for a promise shared by several exits, such as the unchanged turn number across all six [battle outcomes](battles/battle.english).

## One assertion, five scopes

| Where `Expect` appears | What the author is claiming |
| --- | --- |
| Inside an `Example` | This particular initial state and sequence must produce this observation. |
| Inside `For every` | The assertion holds for every entry or every unordered pair of distinct positions in the named snapshot. The compiler checks the literal range pairs. The loop over prices runs at startup. |
| In an action | The assertion holds on every path reaching that line. See the checkpoints on either side of the fifth dismissal in [Brock's prize](adventure/story.english). |
| Inside `Finish with` | The assertion must hold after all writes and calls on this path. |
| Inside `On return` | Every normal exit after the contract, including `Stop` and `Finish with`, must satisfy the assertion. |

Place `On return` after the read-only setup, before the first write or exit. The compiler saves the old values there and checks normal exits, including an early `Stop`. For a stale reply, `Expect the discussion to be unchanged except for its command.` compares every other declared stored field with its value at entry. Adding a stored field extends the check automatically. Reference fields compare identity. To check the health of the original foe after a replacement, save the foe and its old health separately.

For a hand proof of [healing](inventory/pack.english), subtract current health from maximum health. The refusal check guarantees that the difference is positive and at least one potion is available. When at most 20 HP are missing, adding exactly the missing health reaches the maximum. Otherwise adding 20 HP leaves the patient below the maximum. Both paths increase health and subtract one potion without underflow. The examples start with one, five and thirty HP missing, so they exercise both sides of the cap.

An assertion states an obligation. A verifier must establish it from the program and its assumptions, report a counterexample, or leave it open. A runtime check can guard one execution. Failure of an explicit `Require` or `Fail` is an error, so a proof of normal returns alone cannot establish that a legal call succeeds. A separate obligation rules out errors on legal inputs.

## Types and state

* `Let` creates a local. `Set`, `Add` and `Subtract` write named destinations. Infer a local's type from its initial expression. Spell out a narrower type where it matters, as in `Let the slot (party slot) be the choice.` The preceding checks must establish an integer from 1 through 6.
* An action with `giving` binds a fresh local at the call site. It must assign its typed output exactly once on every normal path. `Attempt the catch, giving the result` can consume random draws. A question cannot. The result `broke free` belongs to the attempt. The outcome `escaped` belongs to the duel and means the player fled.
* Write the unit explicitly, as in `20 HP` or `300 coins`. The prototype reuses the compiler's zero-decimal currency representation with a different internal code per declared measure. That separates these types and keeps their screen labels short. It is a limited representation for whole units with no dimensional analysis (physical units and rates are handled separately in core EnglishScript).
* `has its own identity` makes a reference explicit. The roster in Combat is Team itself. A move is a value record. A fighter is an individual whose fields can change. Interpolating a quantity prints the number alone so the existing screen labels still fit.
* `if any` adds `nothing`. A guard must establish presence before a required read. Optional field access propagates absence to `or else`. A table declared `for each` must cover its key type exactly once. A plain `for` permits missing keys. Duplicate keys are errors.
* `Depending on …, covering every case` requires exactly one arm for every input combination. Ordinary `Depending on` keeps ordered first-match semantics, useful for overlapping dialogue conditions. `Stop` returns normally from the current action.
* `Require the offer to exist.` fails on absence and gives the next line a definite offer. `Only advance` restricts direct assignments to the stage. `Change only` checks the action, its callees and possible reactions. `Directly change only` includes callees and excludes reactions, so drawing the screen is outside the conversation handler's permission check. The inventory permission covers the whole map. The successful purchase names the affected count in its final update. These checks provide no general rollback guarantee.
* `Pause and save the rest in …` stores the remaining statements of the current action, with required local values and stable identities, in one empty slot. The caller continues. `Resume` consumes that saved computation once. The app decides which event does so. Here the final page clears the slot before resuming, allowing another pause. Each resumed segment belongs to a new input. Checkpoints around a pause make no promise that another input will ever arrive. This draft restricts `On return` and `giving` to actions that do not themselves pause.

See [Collections](Collections.md) for order, identity, multiplicity and the issue ideas behind them.

## What the checks establish

[The campaign benchmark](test_campaign.py) gives both apps the same controller inputs. After each key it compares 28 values covering the journey, milestone, possessions, battle, music and newly cued effects. The trace records when the program forwards keys, advances animation, plays music and draws the screen. Sound checks compare data before playback.

The test also compares the list of victories with the original flags for the route rival, gym trainer and three forest guards. It checks both copies of the original route rival flag against the answer derived from the list and checks the victory count for each place.

The three starter recordings contain 4,354 inputs and five framebuffer checkpoints apiece. A separate gate recording adds 246 inputs and a final framebuffer comparison. The original starts without a milestone. Its parcel and TM34 flags distinguish the extra stages in this version. The starter routes check the nine milestones and the ten inputs between the badge and TM34. Five complete passages take ten inputs because some need more than one page.

`compile_file("apps/red-syntax/checks.english").test_examples()` runs five examples beside their rules and [29 cross-chapter scenarios](checks.english). Each starts after normal startup in a fresh world. The recoil tests drive the real fight. The award tests supply an outcome to isolate the story rules. The Daisy test sends a key with the conversation open and again with it closed. A separate adapter test delivers an out-of-date reply to the chapter. The Python adapter sends the session number supplied by the caller. The discussion in [conversation.english](world/conversation.english) owns the decision to accept it.

**A proof about time.** For a focused proof, use the mode declaration, an adventure with just its mode and animation, the opening length and the passage from `To show the title` through `To animate` in [story](adventure/story.english). Add the following promises directly under the two headings, keeping their bodies. The running game uses the original bodies. These extra promises are for the proof exercise.

```englishscript
To show the title to an adventure:
  By the end, the adventure's mode is title.
  By the end, the adventure's animation is 0.

To animate an adventure:
  By the end, if the adventure's mode as it was is title, the adventure's animation is the adventure's animation as it was + 1.
  By the end, if the adventure's mode as it was is opening and the adventure's animation as it was is at least 143, the adventure's mode is title.
  By the end, if the adventure's mode as it was is opening and the adventure's animation as it was is at least 143, the adventure's animation is 0.
```

The native prover established all five promises on normal return. Changing `at least the opening length` to `more than the opening length` broke the last two. Starting at frame 143 left the opening running at frame 144. The separate controller example checks the transition and the music together.

**A focused proof.** In an isolated copy of [the cursor calculation](battles/commands.english), take the `grid position` type from [battle](battles/battle.english), the `intent` type and the `To work out the next position` definition. Add `By the end, the answer is not the position.` just below the heading. The native prover established that property. Changing the first horizontal branch to `answer the position.` gave a counterexample at position 1 with a horizontal action. This checks that the cursor moves. A different question is whether it reaches the right destination. The proof exercise runs separately from gameplay.

**Proof boundary.** The compiler checks finite coverage, duplicate secondary keys, literal range conflicts and declared write permissions. Expectations, return checks and stored collection constraints run on the paths exercised. The healing argument above is a hand proof. No general proof of the campaign, persistence across versions or every possible dialogue path is claimed.

A separate [compiler test](../../tests/test_full_choices.py) sends a small typed decision through `prove_source`. With the priority set to urgent, the native prover establishes `In every case, delay is at most 2.` and rejects the otherwise identical bound of zero. This exercises the existing prover on a translated decision. A successful `Expect` reports the result of a particular run.

**Implementation boundary.** A chapter opts in with `Use structured English.` The front end translates a restricted set of sentence patterns to existing EnglishScript. Diagnostics can point at translated lines. The current continuation form supports one named slot per chapter, direct pauses in actions and a limited set of captured values. The app explicitly clears that slot before resuming it.
