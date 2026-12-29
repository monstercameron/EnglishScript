# Which one, how many, and in what order?

In [party.english](battles/party.english) you want the **first** healthy reserve. In [story.english](adventure/story.english) you want the **only** guard. Both start with a list. Changing one word changes what the author promises.

| Selection | No matches | One match | Several matches |
| --- | --- | --- | --- |
| `the first of the reserves` | nothing | that entry | earliest in the declared order |
| `the only one of the candidates, if any` | nothing | that guard | conflict |
| `the only one of the candidates, if any` followed by `Require the guard to exist.` | error | that guard | conflict |

The last two rows impose different obligations. Change guard 2's row from 19 to 33. The names are still unique, yet at column 26 on row 33 both guards qualify on a new journey. The compiler reports both names and the first overlapping column. Reordering the table cannot fix that error.

**Why the forest question has at most one answer.** The check beside [the guard list](adventure/story.english) compares every pair of entries. Different rows cannot contain the same square. On a shared row the two column ranges must be disjoint. A square therefore has at most one watcher. Filtering out defeated opponents can only reduce the number. All three rows in this draft are different, so the shared-row case needs its own example.

## Would the same syntax work for an invoice?

Here is an independent example. The office manager edits the assignments. The question reads those assignments. A missing reviewer is an explicit result the caller must handle before using a name.

```english
Use structured English.
A cent count is a whole number that is at least 0.
An invoice has a total (cent count).
There is an invoice called Pending whose total is 0.

An assignment is a record with a reviewer (text) and a band (closed range of cent counts).
The assignments are a list of assignments indexed by reviewer.
Each entry reads "{reviewer} reviews {band} cents":
  "Mina" reviews 0 through 50000 cents.
  "Ren" reviews 50001 through 200000 cents.

For every pair called first assignment and second assignment in the assignments:
  Expect the first assignment's band not to overlap the second assignment's band.

Who reviews this invoice?
  Answer with text, if any.
  Let the total be Pending's total.
  Let the matches be the assignments where the total is in its band.
  Let the match be the only one of the matches, if any.
  If the match is nothing:
    The answer is nothing.
  The answer is the match's reviewer.

Example "A one-cent difference changes the reviewer":
  Set Pending's total to 50000.
  Let the reviewer be whoever reviews this invoice.
  Expect the reviewer to be "Mina".
  Add 1 to Pending's total.
  Set the reviewer to whoever reviews this invoice.
  Expect the reviewer to be "Ren".
  Set Pending's total to 200001.
  Expect whoever reviews this invoice to be nothing.
```

Both examples use the same operations. A closed range includes both endpoints. Its lower endpoint cannot exceed its upper endpoint. Two ranges overlap when each starts at or before the other's end. A single point such as `1 through 1` is valid. If Ren's band starts at 50000 cents, the compiler rejects the overlap at exactly 50000. If it starts at 50002 cents, uniqueness holds and the one-cent example fails. Coverage and uniqueness are different promises.

`Each entry reads` is a local pattern for reading data. The words between braces name typed fields. Each field occurs exactly once and the intervening words are literal. The whole row must have one unambiguous parse. Text values are quoted. A pattern cannot call a verb, alter another table or introduce words into the general grammar. Compare [lessons](battles/learnsets.english) and [guards](adventure/story.english).

The shop shows a different kind of reuse. One table has a total index by shop row and a unique, partial index by supply. A typed row always has an offer. An item such as a moon stone may have none. The declaration `The catalogue indexes the offers by item.` gives the second lookup a name. The menu uses `the offers for the display index`. A purchase uses `the catalogue for the item`. A duplicate item is a compile error. The program supplies all three names and the prices appear in one place.

## Give positions names before filtering

```english
Let the slots be Team's members with their positions.
Let the other slots be the slots where its position is not Team's selected.
Let the reserves be the other slots where its value's health is more than 0 HP.
Let the first reserve be the first of the reserves.
```

The important step is the first one. For three Pidgey with the first selected and the first two fainted, the first result has **position 3**. Applying `with their positions` after filtering would give position 1. Here is the entire meaning of that first line for this roster.

```english
A party entry is a record with a position (party slot) and a value (fighter).

Let the slots be an empty list of party entries.
Let the index be 0.
For each member in Team's members:
  Add 1 to the index.
  Let the entry be a party entry whose position is the index and whose value is the member.
  Add the entry to the slots.
```

List positions start at one. A shop row can start at zero because it is a table key. A position records where an item was in that snapshot. It cannot establish which fighter is there after a reorder. `Send` requires the identity at the selected slot to match the candidate.

## Keep the few distinctions that affect results

| Data | Shape | Consequence |
| --- | --- | --- |
| Party | Ordered list of at most six distinct fighter identities | Two identical-looking Pidgey may join. One individual cannot occupy two slots. `Combat's ally` reads the selected member through the roster. |
| Moves | Bounded list of immutable records | Update the whole slot with `a copy of the chosen whose pp is the remaining`. The name survives. Updating a missing slot fails. |
| Guards | List indexed by unique name | One declaration supports lookup by visitor and filtering by square. The index adds no separately editable state. |
| Found sources | Set of text | Finding the same source twice adds one source. The PC and forest potions have different source keys. |
| Inventory | Tally of supplies | Both sources contribute to one count. An absent key reads as zero. The underlying map may store zero explicitly. Subtracting below zero fails. |
| Later lines | Queue of text | Add at the back and take at the front. Two identical announcements occupy two positions. Taking from an empty queue fails. |
| Wins | Append-only list of victory records | A battle number may occur once per journey. A second win in the same place still counts. |
| Wins by place | Computed map from text to stock count | A missing place has no entry. Use `or else 0` when the caller wants a zero. |

Collections and records are values. Assignment copies their contents conceptually. A fighter inside a collection is an identity, so healing that fighter is visible through every reference. `For each` fixes membership and order at entry. `where` and `of each` retain source order and repeats. `it` denotes the current element of the nearest filter. Grouping keeps first-seen key order and source order within each group. An empty total is zero. An unordered set or map needs an explicit order before taking the first item.

## What came from the issues

The [existing syntax](../../docs/SYNTAX.md) already supplies lists, maps, sets, records, filtering and projection. The design adds a small amount at the point where each distinction matters.

* [Multiplicity, #53](https://github.com/monstercameron/EnglishScript/issues/53) becomes a choice made where a list becomes one answer. The forest question promises at most one. The reserve search permits many.
* [Comprehensions, #56](https://github.com/monstercameron/EnglishScript/issues/56) and [grouping, #54](https://github.com/monstercameron/EnglishScript/issues/54) use the same list operations. See the PP total in [battle](battles/battle.english) and the explicit loop building the counts in [foundation](adventure/foundation.english). Neither operation silently removes duplicates.
* [Relationships, #136](https://github.com/monstercameron/EnglishScript/issues/136) informs the single route from a duel to its selected fighter. [History, #135](https://github.com/monstercameron/EnglishScript/issues/135) informs the explicit append in `Beat`. This demo can answer who lost to the player and how often, within a complete journey. It records no wall-clock time. An old save with only defeat flags cannot supply exact counts.
