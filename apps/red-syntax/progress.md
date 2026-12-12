# How does the story advance?

`Journey's stage` answers **how far have I got?** [Foundation](adventure/foundation.english#L64-L73) lists the required predecessor for every milestone. [Advance](adventure/foundation.english#L101-L111) checks it and is the only action allowed to change the stage. [Story](adventure/story.english) supplies the events on the arrows.

```mermaid
stateDiagram-v2
    state "Before departure" as before_departure
    state "Find Oak" as find_oak
    state "Choose starter" as choose_starter
    state "Rival battle" as rival_battle
    state "Collect parcel" as collect_parcel
    state "Carry parcel" as carry_parcel
    state "Pokédex" as pokedex
    state "Boulder Badge" as boulder_badge
    state "Received TM34" as received_tm
    [*] --> before_departure
    before_departure --> find_oak : Finish naming both trainers
    find_oak --> choose_starter : Try Route 1 and finish Oak's two warnings
    choose_starter --> rival_battle : Accept a starter
    rival_battle --> collect_parcel : Win or lose the lab battle
    collect_parcel --> carry_parcel : The clerk hands over the parcel
    carry_parcel --> pokedex : Finish Oak's thank you
    pokedex --> boulder_badge : Beat Brock and collect 1,386 coins
    boulder_badge --> received_tm : Finish the fifth prize passage
```

The last milestone leaves the game running. [The campaign test](test_campaign.py#L187) tries all 81 ordered pairs against the actual `Advance` action. It checks eight permitted changes and 73 refusals, compares the arrows above with the changes that succeeded, then builds a lifecycle from those changes.

System 3 checks all 36 ways a journey might return to an earlier milestone. None is reachable in that graph. Following the arrows from the start reaches TM34 in eight **stage changes**. With a search limit of seven, the checker reports `unknown`. A player can spend any number of turns between stage changes.

## What does the next key do?

`Journey's mode` selects the input handler. Here is the part of the mode graph that handles encounters and dialogue. Naming, menus and equipment are omitted.

```mermaid
stateDiagram-v2
    Walk --> Starter : Inspect an available starter
    Starter --> Walk : Decline or select an unavailable starter
    Starter --> Dialogue : Accept
    Walk --> Dialogue : Speak or hear a challenge
    Walk --> Battle : Wild encounter
    Dialogue --> Dialogue : More text or another speech
    Dialogue --> Battle : Finish a challenge
    Dialogue --> Walk : Finish with no pending step
    Battle --> Walk : Escape or catch
    Battle --> Dialogue : Resolve a win or loss
```

In [Turn the page](adventure/story.english#L519), an accepted key first consumes any remaining text. At the end of a speech the action takes `Story's next step`, clears the slot and resumes that action if present. One speech may occupy several screens. This is how [Brock's award](adventure/story.english#L159-L186) can change the stage while the mode stays in dialogue.

## What did the recordings show?

The [Foundation chapter](adventure/foundation.english#L79-L93) derives four possessions from one milestone. The original game stored those values separately. Across **4,354 inputs**, all three routes went through the same nine combinations in the same order.

Each number counts the inputs up to and including the first arrival at that milestone. Zero means the starting state. On the recorded routes, entering Viridian Mart starts a greeting. Finishing that first speech gives the player the parcel automatically.

| First arrival at a milestone | Bulbasaur | Charmander | Squirtle | Possessions among the four tracked items |
|---|---:|---:|---:|---|
| Before departure | 0 | 0 | 0 | None |
| Finding Oak | 14 | 14 | 14 | None |
| Choosing a partner | 50 | 50 | 50 | None |
| Facing the lab rival | 58 | 56 | 57 | None |
| Collecting the parcel | 128 | 101 | 108 | None |
| Carrying the parcel | 237 | 221 | 241 | Parcel |
| Travelling with the Pokédex | 359 | 353 | 363 | Pokédex |
| Holding the badge | 1,728 | 1,504 | 1,065 | Pokédex and badge |
| Holding the badge and TM34 | 1,738 | 1,514 | 1,075 | Pokédex, badge and TM34 |

## A review question

**If a player pauses during the prize announcement, what have they earned?** [Award the prize](adventure/story.english#L159-L186) gives the badge as the cash award begins. It gives TM34 after the fifth speech. The original game split these changes across the [victory rule](../../docs/red/story.english#L159-L165) and the [dialogue rule](../../docs/red/story.english#L102-L111).

**Does losing to the rival halt the story?** [Resolve the battle outcome](adventure/story.english#L223-L242) advances the errand for either outcome in the lab. It then handles winning and losing separately. A later battle against the route rival cannot advance the errand.

All three recordings leave ten inputs between those changes. The handover depends on finishing five speeches. An idle input cannot release the item early.

## Where the simplification stops

The town map is optional. All three routes reached the end without it. [Daisy’s gift](../../docs/red/story.english#L255-L262) can take place after obtaining the Pokédex, independently of the badge. Keep the map as a separate discovery.

If a future rule lets someone trade away TM34, split **has received TM34** from **currently carries TM34**. The first remains a milestone. The second becomes a question for the inventory.

## Evidence and limits

The observation used the original [Campaign harness](../../tests/test_red_campaign.py) at revision 097c253 with rendering disabled. The input lists were [Bulbasaur](../../docs/red/replay.json) (1,747), [Charmander](../../docs/red/replay-charmander.json) (1,523) and [Squirtle](../../docs/red/replay-squirtle.json) (1,084). Starting at entry, retain each change to the five recorded fields and compare the resulting rows with the table.

The [campaign benchmark](test_campaign.py) compiles both entry points and compares the stage and all four possessions at the start and after each input. It also checks all 27 first-arrival counts in the table. This establishes agreement on three paths. A proof for every possible playthrough would also have to cover recovery, restored games and every other way of changing these fields.
