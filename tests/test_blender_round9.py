"""Programs that mix features which rarely meet, each with an answer worked out by hand before it was run."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from englishscript.compiler import compile_source
from englishscript.native.build import _find_compiler
from tests.test_blender_served_state import Served

ROOT = Path(__file__).resolve().parents[1]
PROGRAMS = {
    "tide_soundings": ("""\
A metre is a unit of length.
A kilometre is 1,000 metres.
A turn is a whole number from 1 through 3.
The tide chart gives a depth (number) and a mood (text) for a turn (turn):
  1 gives 4 and "slack".
  2 gives 7 and "flood".
  3 gives 2 and "ebb".
A sounding is a record with a place (text) and a reach (length).
A boat has a draught (length) and a stage (number).
A boat can be afloat.
There is a boat called Wren whose draught is 3 metres and whose stage is 0.
There is a boat called Tern whose draught is 0.005 kilometres and whose stage is 0.
Let the log be an empty list of soundings.
Let the levels be an empty map from text to length.
To sound a boat at a turn (turn):
  Let the row be the tide chart for the turn.
  Let the water be the row's depth * 1 metre.
  Let the note be a sounding whose place is "{the boat}/{the turn}" and whose reach is the water.
  Add the note to the log.
  Set the entry for the row's mood in the levels to the water.
  Let the spare be the water - the boat's draught.
  If the spare is at least 1 metre and at most 2 metres:
    Now the boat is afloat.
    Add the turn to the boat's stage.
For each boat:
  Sound the boat at 1.
  Sound the boat at 2.
  Say "{the boat}: {the boat's stage}".
Say the number of boats that are not afloat.
Sound Tern at 3.
Say the total of note's reach for each note in the log.
Say (the entry for "flood" in the levels or else 0 metres) shown in kilometres.
Say the number of entries in the levels.
Say the last of the log.
""", """\
Wren: 1
Tern: 2
0
24
0.007 kilometres
3
sounding (place is Tern/3, reach is 2)
"""),
    "held_orders": ("""\
An order has a code (text) and a total (money).
An order can be paid.
An order can be shipped.
No two orders may have the same code.
An order's total is never less than $0.
An order may never become shipped before it is paid.
An order's total may never increase.
There is an order called First whose code is "A1" and whose total is $20.
There is an order called Second whose code is "B2" and whose total is $30.
Let the tries be 0.
Let the notes be an empty list of text.
Meanwhile:
  Wait 1 second.
  Add "seen {First's code} {First's total}" to the notes.
Try:
  Add 1 to the tries.
  Set First's code to "C3".
  Subtract $5 from First's total.
  Now First is paid.
  Wait 2 seconds.
  Now First is shipped.
  Let the extra be a new order whose code is "A1" and whose total is $1.
  Set Second's code to "C3".
If that fails because of a broken rule:
  Say "Refused.".
Say "{First's code} {First's total} {the number of orders} {the tries}".
Say the notes joined with "; ".
Try:
  Now First is shipped.
If that fails:
  Say "Not paid.".
Set Second's code to "C3".
Try:
  Set First's total to $18.
  Set First's total to $19.
If that fails:
  Say First's total.
Set First's total to $19.
Let the late be a new order whose code is "B2" and whose total is $4.
Say the total total of orders that are not shipped.
For each order whose total is at least $4 and less than $20:
  Say the order's code.
""", """\
Refused.
A1 $20 2 0
seen A1 $20
Not paid.
$20
$53
A1
B2
"""),
    "undo_acting": ("""\
A clerk is a kind of thing.
A visitor is a kind of thing.
A box has a weight (number) and a label (text).
A box can be sealed.
There is a clerk called Ada.
There is a clerk called Ben.
There is a visitor called Vic.
There is a box called Crate whose weight is 4 and whose label is "tea".
Keep each box's label as "heavy" if its weight is at least 5 and at most 9, otherwise "light".
Let the seals be 0.
Whenever a box becomes sealed:
  Add 1 to the seals.
To load an amount (number) onto a box as a clerk:
  Add the amount to the box's weight.
  Now the box is sealed.
Only a clerk may load an amount onto a box.
Acting as Ada:
  Do as a step called "loading":
    Load 3 onto Crate as Ada.
Say "{Crate's weight} {Crate's label} {the seals}".
Try:
  Acting as Vic:
    Undo the step called "loading".
If that fails:
  Say "Vic may not.".
Say "{Crate's weight} {Crate's label} {the seals}".
Acting as Ben:
  Undo the step called "loading".
Say "{Crate's weight} {Crate's label} {the seals}".
Try:
  Undo the step called "loading".
If that fails:
  Say "Once only.".
Say whether Crate is sealed.
""", """\
7 heavy 1
Vic may not.
7 heavy 1
4 light 0
Once only.
no
"""),
    "undecided_ways": ("""\
A return has a calendar count (number) and a working count (number) and a fee (money).
A return can be timely.
A return can be referred.
A turn is a whole number from 1 through 2.
The rates give a price (money) for a turn (turn):
  1 gives $3.
  2 gives $5.
Let the waiting be 0.
It is undecided how to work out the age (number) of a return:
  By calendar days, use the return's calendar count.
  By working days:
    Let the days be the return's working count.
    If the days is more than 40:
      The answer is 40.
    The answer is the days.
Until decided, if they disagree:
  Now the return is referred.
  Add 1 to the waiting.
To judge a return at a turn (turn):
  Add (the rates for the turn) to the return's fee.
  If the age of the return is at least 10 and at most 30:
    Now the return is timely.
  Otherwise:
    Add $10 to the return's fee.
There is a return called Near whose calendar count is 25 and whose working count is 19 and whose fee is $0.
There is a return called Close whose calendar count is 31 and whose working count is 23 and whose fee is $0.
There is a return called Far whose calendar count is 90 and whose working count is 64 and whose fee is $0.
There is a return called Soon whose calendar count is 9 and whose working count is 7 and whose fee is $1.
Judge Near at 1.
Judge Close at 2.
Judge Far at 2.
Judge Soon at 1.
For each return that is not referred:
  Say "{the return} {the return's fee} {whether the return is timely}".
Say the waiting.
Say the number of returns that are referred and whose fee is $0.
Try:
  Say the age of Far.
If that fails because of an open question:
  Say "They differ.".
Say the waiting.
""", """\
Near $3 yes
Far $15 no
Soon $14 no
1
1
They differ.
1
"""),
    "keep_next_turn": ("""\
A tank has a level (number) and a band (text) and a drain (number).
A tank can be low.
A tank can be watched.
Keep each tank low when its level is less than 3.
Keep each tank's band as "ok" if its level is at least 3 and at most 8, otherwise "off".
There is a tank called North whose level is 5 and whose band is "ok" and whose drain is 2.
There is a tank called South whose level is 9 and whose band is "off" and whose drain is 4.
Let the alarms be 0.
Whenever a tank becomes low:
  Add 1 to the alarms.
To drain a tank:
  Subtract the tank's drain from the tank's level.
  If the tank's level is less than 0, fail because "dry".
For each tank:
  Drain the tank.
Say "{North's band} {South's band} {the alarms}".
Meanwhile:
  Wait 2 seconds.
  Drain North.
Wait until North is low.
Say "{North's level} {North's band} {the alarms}".
Try:
  Drain South.
  Wait 1 second.
  Say "{South's level} {South's band}".
  Drain South.
If that fails:
  Say "{the problem}: {South's level}".
Say "{South's band} {the number of tanks that are not low} {the alarms}".
""", """\
ok ok 0
1 off 1
1 off
dry: 5
ok 1 1
"""),
    "choice_measures": ("""\
A gram is a unit of mass.
A kilogram is 1,000 grams.
A parcelstate is one of:
  waiting.
  weighed with a load (mass) and a note (text).
  lost with a reason (text).
A parcel has a state (parcelstate) and a route (text).
A parcel can be billed.
There is a parcel called P1 whose state is waiting and whose route is "N".
There is a parcel called P2 whose state is waiting and whose route is "S".
There is a parcel called P3 whose state is waiting and whose route is "N".
Let the loads be an empty set of masses.
Let the sums be an empty map from text to mass.
To weigh a parcel at a load (mass):
  Set the parcel's state to weighed whose load is the load and whose note is "ok".
  Add the load to the loads.
  Set the entry for the parcel's route in the sums to (the entry for the parcel's route in the sums or else 0 grams) + the load.
Weigh P1 at 1.5 kilograms.
Weigh P3 at 1,500 grams.
Set P2's state to lost whose reason is "rain".
For each parcel:
  Depending on the parcel's state:
    For waiting:
      Say "{the parcel} waits".
    For weighed:
      Say "{the parcel} {the parcel's state's load shown in kilograms}".
      If the parcel's state's load is more than 1 kilogram and at most 1,500 grams:
        Now the parcel is billed.
    For lost:
      Say "{the parcel} {the parcel's state's reason}".
Say the number of items in the loads.
Say (the entry for "N" in the sums or else 0 grams) in kilograms.
Say P1's state.
Say the number of parcels that are not billed.
""", """\
P1 1.5 kilograms
P2 rain
P3 1.5 kilograms
1
3
weighed (load is 1,500, note is ok)
1
"""),
    "race_rollback": ("""\
A purse has a sum (money) and a tag (text).
A purse can be open.
No two purses may have the same tag.
There is a purse called Red whose sum is $10 and whose tag is "r".
There is a purse called Blue whose sum is $20 and whose tag is "b".
Let the steps be 0.
Whenever a purse's sum changes:
  Add 1 to the steps.
To pay quickly:
  Subtract $3 from Red's sum.
  Wait 1 second.
  Add $3 to Blue's sum.
To pay slowly:
  Set Red's tag to "z".
  Set Red's sum to $0.
  Wait 3 seconds.
  Now Red is open.
Whichever finishes first:
  Pay slowly.
  Pay quickly.
Say "{Red's sum} {Blue's sum} {Red's tag} {the steps}".
Set Blue's tag to "z".
Try within 2 seconds:
  Set Blue's sum to $1.
  Set Blue's tag to "q".
  Wait 5 seconds.
If that fails because of a timeout:
  Say "Late: {Blue's sum} {Blue's tag}".
Set Red's tag to "q".
At the same time:
  Add $1 to Red's sum.
  Add $2 to Blue's sum.
Say "{the total sum of purses} {the steps} {the number of purses that are open}".
""", """\
$7 $23 r 2
Late: $23 z
$33 4 0
"""),
    "find_and_seat": ("""\
A table is a whole number from 1 through 4.
The room gives a size (number) for a table (table):
  1 gives 2.
  2 gives 4.
  3 gives 4.
  4 gives 6.
A party has a count (number) and a spot (number, if any).
A party can be seated.
No two parties may have the same spot.
There is a party called Oak whose count is 4.
There is a party called Elm whose count is 3.
There is a party called Ash whose count is 5.
There is a party called Fir whose count is 2.
To seat a party at a table (table):
  This verb works only when the party is not seated.
  Let the size be (the room for the table).
  If the party's count is more than the size, fail because "too small".
  Set the party's spot to the table.
  Now the party is seated.
To place a party:
  For each choice in (a list of 1, 2, 3 and 4):
    If the party is not seated:
      Try:
        Depending on the choice:
          For 1, seat the party at 1.
          For 2, seat the party at 2.
          For 3, seat the party at 3.
          Otherwise, seat the party at 4.
      If that fails because of a broken rule:
        Say "{the party} finds {the choice} taken".
      If that fails because of a failure:
        Say "no room".
For each party:
  Place the party.
For each party in reverse order of spot:
  Say "{the party} {the party's spot or else 0}".
If every party that is seated has a spot, say "All set.".
""", """\
no room
no room
Elm finds 2 taken
no room
no room
no room
Ash 4
Elm 3
Oak 2
Fir 1
All set.
"""),
    "borrowed_books": ("""\
A shelfmark is a whole number from 1 through 3.
The rules table gives a limit (number) and a fine (money) for a shelfmark (shelfmark):
  1 gives 2 and $1.
  2 gives 7 and $2.
  3 gives 1.5 and $5.
A book has a held time (time) and a bill (money) and a mark (number).
A book can be overdue.
A book can be reserved.
There is a book called Emma whose held time is 3 days and whose bill is $0 and whose mark is 1.
There is a book called Dune whose held time is 6 days and whose bill is $0 and whose mark is 2.
There is a book called Kim whose held time is 1.5 days and whose bill is $0 and whose mark is 3.
There is a book called Ulysses whose held time is 9 days and whose bill is $0 and whose mark is 2.
Now Ulysses is reserved.
Let the fines be an empty map from text to money.
Whenever a book becomes overdue:
  Set the entry for "{the book}" in the fines to the book's bill.
To check a book at a shelfmark (shelfmark):
  Let the row be the rules table for the shelfmark.
  If the book's held time is more than the row's limit * 1 day:
    Add the row's fine to the book's bill.
    Now the book is overdue.
Check Emma at 1.
Check Dune at 2.
Check Kim at 3.
Check Ulysses at 2.
For each batch of all books that are not reserved grouped by mark:
  Say "{the batch's key}: {the number of the batch's items}".
Say the total bill of overdue books that are not reserved.
Say the entry for "Ulysses" in the fines or else $9.
Say whether "Kim" is in the fines.
Say the largest held time of books that are not overdue.
""", """\
1: 1
2: 1
3: 1
$1
$2
no
518,400 seconds
"""),
    "bakery_stock": ("""\
A gram is a unit of mass.
A kilogram is 1,000 grams.
A bin has an amount (mass) and a floor (mass).
A bin can be scarce.
A bin's amount is never less than 0 grams.
Keep each bin scarce when its amount is less than its floor.
There is a bin called Flour whose amount is 5 kilograms and whose floor is 2 kilograms.
There is a bin called Sugar whose amount is 900 grams and whose floor is 0.5 kilograms.
A recipe is a record with a flour (mass) and a sugar (mass).
Let the book be an empty map from text to recipe.
Set the entry for "bun" in the book to a recipe whose flour is 1,200 grams and whose sugar is 300 grams.
Set the entry for "cake" in the book to a recipe whose flour is 2 kilograms and whose sugar is 0.4 kilograms.
Let the baked be an empty list of text.
To bake a dish (text):
  Let the plan be the entry for the dish in the book.
  If the plan is nothing, fail because "no recipe for {the dish}".
  Subtract the plan's flour from Flour's amount.
  Subtract the plan's sugar from Sugar's amount.
  Add the dish to the baked.
For each dish in (a list of "bun", "pie", "cake" and "cake"):
  Try:
    Bake the dish.
  If that fails because of a broken rule:
    Say "Not enough for {the dish}.".
  If that fails:
    Say the problem.
Say "{Flour's amount shown in kilograms}, {Sugar's amount}".
Say the baked joined with "+".
For each bin that is scarce:
  Say the bin.
""", """\
no recipe for pie
Not enough for cake.
1.8 kilograms, 200
bun+cake
Flour
Sugar
"""),
    "step_compensate": ("""\
A letter is a kind of thing.
A letter has a stamp (money).
A letter can be posted.
A letter can be recalled.
There is a letter called Note whose stamp is $1.
There is a letter called Card whose stamp is $2.
Let the spent be $0.
To post a letter:
  This verb works only when the letter is not posted.
  Now the letter is posted.
  Add the letter's stamp to the spent.
To post everything:
  For each letter that is not posted:
    If the letter is not posted, post the letter.
Do as a step called "one":
  Post Note.
Do as a step called "two":
  Post everything.
Say "{the spent} {the number of letters that are posted}".
Try:
  Undo the step called "one".
If that fails:
  Say "one is stuck: {the spent}".
Undo the step called "two".
Say "{the spent} {the number of letters that are posted}".
Undo the step called "one".
Say "{the spent} {the number of letters that are not posted}".
Do as a step called "three":
  If Card is not posted, post Card.
If Card is posted and the spent is at least $2 and at most $2, say "Again {the spent}".
""", """\
$3 2
one is stuck: $3
$1 1
$0 2
Again $2
"""),
    "every_tick": ("""\
A lamp has a glow (number) and a tint (text).
A lamp can be lit.
Keep each lamp's tint as "warm" if its glow is less than 3 or more than 6, otherwise "cool".
There is a lamp called Desk whose glow is 1 and whose tint is "warm".
There is a lamp called Hall whose glow is 6 and whose tint is "cool".
Let the ticks be 0.
Let the changes be an empty list of text.
Whenever a lamp's tint changes:
  Add "{the lamp}" to the changes.
Every 1 second until the ticks is 4:
  Add 1 to the ticks.
  For each lamp that is not lit:
    Add 1 to the lamp's glow.
  If the ticks is 2, now Hall is lit.
Wait until there is no lamp whose glow is less than 5.
Say "{the ticks} {Desk's glow} {Hall's glow}".
Say the changes joined with " ".
Try:
  Set Desk's glow to 10.
  Wait 1 second.
  Say "{Desk's tint} {the number of changes}".
  Fail because "blown".
If that fails:
  Say "{the problem} {Desk's tint} {Desk's glow} {the number of changes}".
Say whether Hall is not lit.
""", """\
4 5 8
Hall Desk
warm 3
blown cool 5 2
no
"""),
    "snap_maps": ("""\
A player has a score (number) and a team (text).
A player can be out.
There is a player called Ann whose score is 4 and whose team is "x".
There is a player called Bob whose score is 9 and whose team is "y".
There is a player called Cat whose score is 6 and whose team is "x".
Let the tally be an empty map from text to number.
Let the seen be an empty set of numbers.
Let ex be "x".
Let why be "y".
To score an amount (number) for a player:
  If the player is out, fail because "{the player} is out".
  Add the amount to the player's score.
  Set the entry for the player's team in the tally to (the entry for the player's team in the tally or else 0) + the amount.
  Add the amount to the seen.
Score 2 for Ann.
Let saved be a snapshot of the world.
Score 2 for Cat.
Score 5 for Bob.
Now Bob is out.
Let Dot be a new player whose score is 1 and whose team is "z".
Say "{the number of players} {the entry for ex in the tally or else 0} {the number of items in the seen}".
Try:
  Score 1 for Ann.
  Score 1 for Bob.
If that fails:
  Say the problem.
Say Ann's score.
Restore the world to saved.
Say "{the number of players} {the entry for ex in the tally or else 0} {the entry for why in the tally or else 0} {the number of items in the seen}".
For each player that is not out and whose score is at least 6 and at most 8:
  Say the player.
Say the average score of players whose team is "x".
""", """\
4 4 2
Bob is out
6
3 2 0 1
Ann
Cat
6
"""),
    "recursion_choices": ("""\
A tree is one of:
  leaf with a weight (number).
  fork with a left (tree) and a right (tree).
A side is a whole number from 1 through 2.
The factors gives a factor (number) for a side (side):
  1 gives 2.
  2 gives 3.
To work out the load (number) of a tree (tree):
  Depending on the tree:
    For leaf, the answer is the tree's weight.
    For fork, the answer is (the load of the tree's left) * (the factors for 1) + (the load of the tree's right) * (the factors for 2).
To work out the height (number) of a tree (tree):
  Depending on the tree:
    For leaf, the answer is 0.
    For fork:
      Let port be the height of the tree's left.
      Let starboard be the height of the tree's right.
      The answer is 1 + the larger of port and starboard.
Let one be leaf whose weight is 1.
Let five be leaf whose weight is 5.
Let pair be fork whose left is one and whose right is five.
Let deep be fork whose left is pair and whose right is pair.
Say the load of pair.
Say the load of deep.
Say the height of deep.
Say whether pair is (fork whose left is one and whose right is five).
Let the loads be a list of (the load of one), (the load of pair) and (the load of deep).
For each sum in the loads:
  If the sum is at least 2 and at most 20:
    Say "middling {the sum}".
  Otherwise if the sum is more than 20 or less than 2:
    Say "outside {the sum}".
""", """\
17
85
2
yes
outside 1
middling 17
outside 85
"""),
    "allowance_steps": ("""\
A shop has a till (money).
There is a shop called Corner whose till is $0.
A buyer has a wallet (money) and a kept (list of text).
There is a buyer called Lee whose wallet is $100 and whose kept is an empty list of text.
Let the bills be an empty list of money.
To pay a cost (money) for an item (text) from a buyer:
  This verb spends the cost.
  Subtract the cost from the buyer's wallet.
  Add the cost to Corner's till.
  Add the item to the buyer's kept.
  Add the cost to the bills.
Within an allowance of $50:
  Pay $20 for "hat" from Lee.
  Try:
    Pay $15 for "tie" from Lee.
    Pay $16 for "bag" from Lee.
  If that fails:
    Say "Over: {Lee's wallet} {the number of bills}".
  Pay $30 for "coat" from Lee.
Say "{Lee's wallet} {Corner's till}".
Say Lee's kept joined with ", ".
Do as a step called "gift":
  Within an allowance of $5:
    Pay $5 for "pin" from Lee.
Undo the step called "gift".
Say "{Lee's wallet} {the number of items in Lee's kept} {the total of the bills}".
""", """\
Over: $80 1
$50 $50
hat, coat
$50 2 $50
"""),
    "lifecycle_moves": ("""\
A stage is one of fresh, open or closed.
A stage begins as fresh.
A stage may move from fresh to open.
A stage may move from open to closed.
A ticket has a stage (stage) and a priority (number) and a rank (number).
A ticket's priority is always at least 1 and at most 5.
Keep each ticket's rank as its priority * 10.
There is a ticket called T1 whose stage is fresh and whose priority is 2 and whose rank is 0.
There is a ticket called T2 whose stage is fresh and whose priority is 5 and whose rank is 0.
To advance a ticket:
  If the ticket's stage is fresh, set the ticket's stage to open.
  Otherwise if the ticket's stage is open, set the ticket's stage to closed.
Advance T1.
Advance T1.
Try:
  Add 1 to T2's priority.
If that fails because of a broken rule:
  Say "Too much: {T2's priority} {T2's rank}".
Subtract 3 from T2's priority.
Say "{T1's stage} {T2's rank}".
For each ticket whose rank is at least 20 and at most 20:
  Say "{the ticket} {the ticket's stage}".
""", """\
Too much: 5 50
closed 20
T1 closed
T2 fresh
"""),
    "settle_only": ("""\
A claim has a paid (money) and an owed (money).
A claim can be parked.
A claim can be settled.
There is a claim called K1 whose paid is $40 and whose owed is $60.
There is a claim called K2 whose paid is $70 and whose owed is $76.
There is a claim called K3 whose paid is $10 and whose owed is $90.
Let the asked be 0.
Let the sum be $0.
It is undecided how to work out the share (money) of a claim:
  By halves:
    Let the gap be the claim's owed - the claim's paid.
    The answer is the gap / 2.
  By thirds, use (the claim's owed - the claim's paid) / 3.
Until decided, if they disagree:
  Add 1 to the asked.
  Now the claim is parked.
To settle a claim:
  Now the claim is settled.
  If the share of the claim is at least $1 and at most $8:
    Add the claim's paid to the sum.
    Say "{the claim} small".
  Otherwise:
    Say "{the claim} large".
For each claim:
  Settle the claim.
Say "{the asked} {the number of claims that are settled} {the sum}".
For each claim that is parked:
  Say the claim.
Try:
  Set K2's paid to $74.
  Say K2's share.
If that fails because of an open question:
  Say "K2: {K2's paid}".
Set K1's paid to $60.
Say K1's share.
Say the asked.
""", """\
K2 small
K3 large
1 2 $70
K1
K2: $70
$0
1
"""),
    "keep_wait_strands": ("""\
A room has a heat (number) and a mode (text).
A room can be hot.
A room can be empty.
Keep each room hot when its heat is at least 20 and it is not empty.
Keep each room's mode as "vent" if it is hot, otherwise "rest".
There is a room called Loft whose heat is 15 and whose mode is "rest".
There is an empty room called Cave whose heat is 30 and whose mode is "rest".
Let the log be an empty list of text.
Whenever a room becomes hot:
  Add "{the room} hot" to the log.
Whenever a room's mode changes:
  Add "{the room} mode" to the log.
To warm a room for a count (number):
  Repeat the count times:
    Wait 1 second.
    Add 2 to the room's heat.
To watch a room with a next room (room):
  Wait until the room is hot.
  Add "seen {the room's heat} {the room's mode}" to the log.
  Now the next room is not empty.
Meanwhile:
  Watch Loft with Cave.
Warm Loft for 4.
Say the log joined with ", ".
Say "{Loft's heat} {the number of rooms that are hot} {the number of rooms whose mode is Loft's mode}".
Now Loft is empty.
Say "{Loft's mode} {the number of rooms that are not hot}".
""", """\
Loft hot, Loft mode, seen 21 vent, Cave hot, Cave mode
23 2 2
rest 1
"""),
    "unique_swap": ("""\
A locker has a digit (number) and an owner (text, if any).
A locker can be used.
No two lockers may have the same digit.
No two lockers may have the same owner.
There is a locker called LA whose digit is 1.
There is a locker called LB whose digit is 2.
There is a locker called LC whose digit is 3.
Let the tries be 0.
To claim a locker for a person (text):
  Set the locker's owner to the person.
  Now the locker is used.
Meanwhile:
  Wait 1 second.
  Claim LC for "Zed".
Try:
  Claim LA for "Ann".
  Wait 2 seconds.
  Claim LB for "Zed".
If that fails because of a broken rule:
  Say "{LA's owner} {LB's owner} {LC's owner}".
Claim LB for "Ann".
Do as a step called "swap":
  Let hold be LA's digit.
  Set LA's digit to 0.
  Set LC's digit to hold.
  Set LA's digit to 3.
Say "{LA's digit} {LC's digit}".
Undo the step called "swap".
Say "{LA's digit} {LC's digit} {the number of lockers that are used}".
Try:
  Set LB's digit to 3.
If that fails:
  Say LB's digit.
For each locker whose digit is 3:
  Say the locker.
""", """\
nothing nothing Zed
3 1
1 3 2
2
LC
"""),
    "act_undo_condition": ("""\
A nurse is a kind of thing.
A nurse can be senior.
A ward has a beds (number).
A ward can be locked.
There is a senior nurse called Ida.
There is a nurse called Jon.
There is a ward called East whose beds is 10.
There is a ward called West whose beds is 4.
To move a count (number) from a ward to an other ward (ward):
  Subtract the count from the ward's beds.
  Add the count to the other ward's beds.
Only a nurse may move a count from a ward to an other ward when the nurse is senior.
A ward's beds is never less than 0.
Acting as Ida:
  Do as a step called "shift":
    Move 3 from East to West.
Say "{East's beds} {West's beds}".
Try:
  Acting as Jon:
    Move 1 from East to West.
If that fails:
  Say "Jon can't move.".
Try:
  Acting as Jon:
    Undo the step called "shift".
If that fails:
  Say "Jon can't undo.".
Now Jon is senior.
Acting as Jon:
  Undo the step called "shift".
  Move 4 from West to East.
Say "{East's beds} {West's beds} {the total beds of wards}".
Try:
  Acting as Jon:
    Move 1 from West to East.
If that fails because of a broken rule:
  Say "Empty: {the number of wards whose beds is at least 1 and at most 20}".
""", """\
7 7
Jon can't move.
Jon can't undo.
14 0 14
Empty: 1
"""),
    "settle_reactions": ("""\
A crate has a load (number) and a zone (number).
A crate can be moved.
There is a crate called C1 whose load is 3 and whose zone is 1.
There is a crate called C2 whose load is 8 and whose zone is 1.
There is a crate called C3 whose load is 5 and whose zone is 2.
Let the writes be 0.
Let the settles be 0.
Whenever a crate's zone changes:
  Now the crate is moved.
  Add 1 to the writes.
Whenever everything has settled:
  If there is a crate that is moved:
    Add 1 to the settles.
    For each crate that is moved:
      Now the crate is not moved.
To balance the crates:
  For each zone spot in (a list of 1 and 2):
    For each crate whose zone is the zone spot:
      If the crate's load is at least 4 and less than 8, set the crate's zone to 3 - the zone spot.
Balance the crates.
Say "{C1's zone} {C2's zone} {C3's zone}".
Say "{the writes} {the settles} {the number of crates that are moved}".
For each batch of all crates that are not moved grouped by zone:
  Say "zone {the batch's key}: {the number of the batch's items}".
Try:
  Set C1's zone to 9.
  Set C2's zone to 9.
  Fail because "no zone 9".
If that fails:
  Say "{the writes} {the settles} {C1's zone}".
""", """\
1 1 1
1 1 0
zone 1: 3
1 1 1
"""),
    "copy_records": ("""\
A second mark is a whole number from 0 through 2.
A halt is a record with a town (text) and a gap (time) and a cost (money).
The surcharges give a fee (money) for a second mark (second mark):
  0 gives $0.
  1 gives $2.
  2 gives $7.
A trip has a halts (list of halts) and a budget (money).
There is a trip called Coast whose halts is an empty list of halts and whose budget is $20.
Let the seen be an empty set of halts.
To extend a trip with a town (text) at a second mark (second mark):
  Let the plain be a halt whose town is the town and whose gap is 90 minutes and whose cost is $5.
  Let the real be a copy of the plain whose cost is the plain's cost + (the surcharges for the second mark).
  If the trip's budget is less than the real's cost, fail because "no money for {the town}".
  Subtract the real's cost from the trip's budget.
  Add the real to the trip's halts.
  Add the plain to the seen.
Extend Coast with "Bray" at 0.
Extend Coast with "Cork" at 1.
Try:
  Extend Coast with "Bray" at 0.
  Extend Coast with "Doon" at 2.
If that fails:
  Say the problem.
Extend Coast with "Bray" at 0.
Say Coast's budget.
Say "{the number of items in Coast's halts} {the number of items in the seen}".
Say the total of halt's gap for each halt in Coast's halts.
For each halt in Coast's halts:
  If the halt is in the seen, say the halt's town.
""", """\
no money for Doon
$3
3 2
16,200 seconds
Bray
Bray
"""),
    "payload_acting": ("""\
A response is one of:
  silent.
  granted with an amount (money) and a giver (text).
  refused with a cause (text).
A guild is a kind of thing.
A guild has a coffer (money).
A member is a kind of thing.
A member has a permanent guild (guild) and a last word (response).
There is a guild called Smiths whose coffer is $30.
There is a member called Mo whose guild is Smiths and whose last word is silent.
There is a member called Ty whose guild is Smiths and whose last word is silent.
To grant an amount (money) to a member:
  If the amount is more than the member's guild's coffer:
    Set the member's last word to refused whose cause is "short by {the amount - the member's guild's coffer}".
    Stop.
  Subtract the amount from the member's guild's coffer.
  Set the member's last word to granted whose amount is the amount and whose giver is "{the member's guild}".
Grant $20 to Mo.
Grant $15 to Ty.
For each member of Smiths:
  Depending on the member's last word:
    For silent, say "{the member} waits".
    For granted, say "{the member} got {the member's last word's amount}".
    For refused, say "{the member} {the member's last word's cause}".
Say the number of members whose last word is (granted whose amount is $20 and whose giver is "Smiths").
Say Smiths's coffer.
""", """\
Mo got $20
Ty short by $5
1
$10
"""),
    "suppose_steps": ("""\
A pond has a fish (number) and a trend (text).
A pond can be closed.
A pond's fish is never less than 0.
There is a pond called Mill whose fish is 12 and whose trend is "flat".
There is a pond called Dell whose fish is 5 and whose trend is "flat".
Let the visits be 0.
Whenever a pond becomes closed:
  Add 1 to the visits.
To fish a pond for a count (number):
  Subtract the count from the pond's fish.
  If the pond's fish is less than 4, now the pond is closed.
Suppose:
  Fish Mill for 9.
  Fish Dell for 2.
  Say "If so: {the number of ponds that are closed} closed, {the visits} visits".
Say "Really: {the number of ponds that are closed} {the visits}".
Do as a step called "trip":
  Fish Mill for 10.
Try:
  Fish Dell for 5.
  Fish Dell for 1.
If that fails because of a broken rule:
  Say "Dell keeps {Dell's fish}; {the visits} visits".
Suppose:
  Undo the step called "trip".
  Say "Undone: {Mill's fish} {the visits}".
Say "{Mill's fish} {the visits} {whether every pond that is closed is closed}".
Undo the step called "trip".
Say "{Mill's fish} {the visits} {whether there is a pond that is closed}".
""", """\
If so: 2 closed, 2 visits
Really: 0 0
Dell keeps 5; 1 visits
Undone: 12 0
2 1 yes
12 0 no
"""),
    "either_way": ("""\
A till has a sum (money).
A till can be busy.
There is a till called Front whose sum is $10.
Let the closings be 0.
Let the trail be an empty list of text.
To serve a cost (money) at a till:
  Now the till is busy.
  Try:
    Subtract the cost from the till's sum.
    If the till's sum is less than $0, fail because "short by {$0 - the till's sum}".
    Add "paid {the cost}" to the trail.
  If that fails:
    Add the problem to the trail.
  Either way:
    Now the till is not busy.
    Add 1 to the closings.
Let the turns be a list of 1, 2, 3 and 4.
For each turn in the turns:
  If the turn is at least 2 and at most 3, skip this turn.
  Serve $6 at Front.
Say the trail joined with "; ".
Say "{Front's sum} {the closings} {whether Front is busy}".
Try:
  Serve $4 at Front.
  Serve $1 at Front.
  Fail because "power cut".
If that fails:
  Say "{the problem}: {Front's sum} {the closings} {the number of items in the trail}".
""", """\
paid $6; short by $2
$4 2 no
power cut: $4 2 2
"""),
    "patterns_tally": ("""\
A code looks like a letter, "-" and some digits.
A tier is a whole number from 1 through 3.
The bonuses give an extra (number) for a tier (tier):
  1 gives 10.
  2 gives 20.
  3 gives 40.
Let the counts be an empty map from text to number.
Let the bad be an empty list of text.
Let the inputs be a list of "a-1", "b-3", "a-2", "c4" and "b-9".
For each input in the inputs:
  Let the pieces be the input split by "-".
  If the number of items in the pieces is not 2:
    Add the input to the bad.
    Skip this input.
  Let the head be item 1 of the pieces or else "".
  Let the finish be item 2 of the pieces or else "0".
  Let the tail be the finish as a number or else 0.
  Let the row be the bonuses for the tail.
  If the row is nothing:
    Add the input to the bad.
  Otherwise:
    Set the entry for the head in the counts to (the entry for the head in the counts or else 0) + the row.
Say the bad joined with ", ".
Say the entry for "a" in the counts or else 0.
Say the entry for "b" in the counts or else 0.
""", """\
c4, b-9
30
40
"""),
    "dates_records": ("""\
A phase is one of early, prompt or late.
A visit is a record with a due (date) and a came (date) and a host (text).
The lag of a visit is the days from its due to its came.
Let the start be the date "2026-02-27".
Let the calls be an empty list of visits.
To note a host (text) by a wait (number):
  Let the due be 2 days after the start.
  Let the call be a visit whose due is the due and whose came is (the wait days after the start) and whose host is the host.
  Add the call to the calls.
To work out the phase (phase) of a visit:
  If the visit's lag is less than 0, the answer is early.
  If the visit's lag is at least 0 and at most 2, the answer is prompt.
  The answer is late.
Note "Ann" by 1.
Note "Bob" by 4.
Note "Cy" by 5.
Note "Di" by 2.
For each visit in the calls:
  Say "{the visit's host} {the visit's came} {the phase of the visit}".
Let the hosts be the host of each visit in the calls.
Say the hosts joined with "/".
""", """\
Ann 2026-02-28 early
Bob 2026-03-03 prompt
Cy 2026-03-04 late
Di 2026-03-01 prompt
Ann/Bob/Cy/Di
"""),
    "within_retry": ("""\
A line has a tries (number) and a state (text).
A line can be up.
There is a line called L1 whose tries is 0 and whose state is "idle".
Let the peeks be an empty list of text.
Whenever a line's tries changes:
  Set the line's state to "try {the line's tries}".
To dial a line for a pause (number):
  Add 1 to the line's tries.
  Wait the pause * 1 second.
  Now the line is up.
Meanwhile:
  Wait 1 second.
  Add "{L1's tries} {L1's state}" to the peeks.
  Wait 3 seconds.
  Add "{L1's tries} {L1's state}" to the peeks.
Let the left be 5.
While L1 is not up and the left is more than 0:
  Try within 2 seconds:
    Dial L1 for the left.
  If that fails:
    Subtract 2 from the left.
  Say "{L1's tries} {L1's state} {the left}".
Wait 1 second.
Say the peeks joined with ", ".
""", """\
0 idle 3
0 idle 1
1 try 1 1
0 idle, 0 idle
"""),
    "obligations_ties": ("""\
A racer has a time (number) and a club (text).
A racer can be out.
There is a racer called Ivy whose time is 12 and whose club is "red".
There is a racer called Jay whose time is 9 and whose club is "blue".
There is a racer called Kay whose time is 12 and whose club is "blue".
There is a racer called Lou whose time is 9 and whose club is "red".
Now Lou is out.
Let the points be an empty map from text to number.
Let the place be 0.
For each racer in order of time:
  If the racer is out, skip this racer.
  Add 1 to the place.
  Set the entry for the racer's club in the points to (the entry for the racer's club in the points or else 0) + 4 - the place.
  Say "{the place}. {the racer}".
Say the entry for "red" in the points or else 0.
Say the entry for "blue" in the points or else 0.
For each batch of all racers that are not out grouped by club:
  Let the best be the smallest time of the batch's items.
  Say "{the batch's key} {the best or else 0} {the total time of the batch's items}".
Let the slow be all racers whose time is at least 10 and at most 12.
Remove Ivy.
Say the number of items in the slow.
Say the number of racers.
Say whether every racer that is not out is out.
""", """\
1. Jay
2. Ivy
3. Kay
2
4
red 12 12
blue 9 21
2
3
no
"""),
    "history_once": ("""\
A parcel has a weight (number) and a leg (number).
A parcel can be paid.
A parcel can be sent.
A parcel can be lost.
A parcel may never become sent before it is paid.
Once a parcel is lost, it may never become sent.
A parcel's leg may never decrease.
There is a parcel called Big whose weight is 9 and whose leg is 1.
There is a parcel called Wee whose weight is 2 and whose leg is 1.
Let the refusals be 0.
To send a parcel to a leg (number):
  Try:
    Set the parcel's leg to the leg.
    Now the parcel is sent.
  If that fails because of a broken rule:
    Add 1 to the refusals.
Send Big to 3.
Say "{Big's leg} {the refusals}".
Now Big is paid.
Now Wee is paid.
Now Wee is lost.
Send Big to 2.
Send Big to 0.
Send Wee to 5.
Say "{Big's leg} {Wee's leg} {the refusals}".
Do as a step called "find":
  Now Wee is not lost.
Send Wee to 5.
Say "{Wee's leg} {whether Wee is sent} {the refusals}".
Undo the step called "find".
Say "{whether Wee is lost} {the number of parcels that are sent and whose leg is less than 3}".
""", """\
1 1
2 1 3
1 no 4
yes 1
"""),
    "text_choices": ("""\
A size is one of small, medium or huge.
A cake has a size (size) and a slices (number) and a topping (text, if any).
A cake can be sliced.
There is a cake called Plum whose size is small and whose slices is 4.
There is a cake called Lemon whose size is huge and whose slices is 12 and whose topping is "zest".
There is a cake called Oat whose size is medium and whose slices is 7 and whose topping is "nuts".
A cake is generous when its slices is at least 6 and at most 10.
To grow a cake:
  Set the cake's size to the next choice after the cake's size or else small.
  Depending on the cake's size:
    For small, set the cake's slices to 4.
    For medium, set the cake's slices to 7.
    For huge, set the cake's slices to 12.
Let plain be "bare".
Let the before be the number of generous cakes.
For each cake:
  Grow the cake.
Say "{the before} {the number of generous cakes}".
For each cake that is generous:
  Say "{the cake} {the cake's topping or else plain}".
For each batch of all cakes grouped by size:
  Say "{the batch's key} {the batch's key as a number}".
Say the cake with the largest slices.
Say (Lemon's topping or else "none") in upper case.
Say the total slices of cakes that are not generous and whose size is not small.
""", """\
1 1
Plum bare
medium 2
small 1
huge 3
Oat
ZEST
12
"""),
    "generators_sets": ("""\
A gram is a unit of mass.
A jar has a net (mass) and a colour (text).
A jar can be full.
A jar is heavy when its net is more than 400 grams and at most 900 grams.
There is a jar called J1 whose net is 400 grams and whose colour is "red".
There is a jar called J2 whose net is 401 grams and whose colour is "red".
There is a jar called J3 whose net is 900 grams and whose colour is "blue".
There is a full jar called J4 whose net is 1,000 grams and whose colour is "blue".
Let the marks be an empty map from mass to text.
For each jar that is not full:
  Set the entry for the jar's net in the marks to the jar's colour.
  Add 100 grams to the jar's net.
Say the number of jars that are heavy.
Say the number of entries in the marks.
Say the entry for 400 grams in the marks or else "none".
Say the entry for 1,000 grams in the marks or else "none".
Set the entry for (0.5 * 802 grams) in the marks to "green".
Say the number of entries in the marks.
Say the entry for 401 grams in the marks or else "none".
Say ((the average net of jars whose colour is "blue") or else 0 grams) shown in grams.
Try:
  Remove J4.
  Set J1's net to 700 grams.
  Fail because "tipped".
If that fails:
  Say "{the number of jars} {J1's net} {the number of jars that are full}".
""", """\
2
3
red
none
3
green
1,000 grams
4 500 1
"""),
    "two_way_keep": ("""\
A quote has a net (money) and a gross (money) and a rate (number).
A quote can be dear.
Keep each quote's gross as its net * its rate.
Keep each quote dear when its gross is at least $100 and at most $500.
There is a quote called QA whose net is $40 and whose rate is 2 and whose gross is $0.
There is a quote called QB whose net is $90 and whose rate is 1 and whose gross is $0.
Let the flips be 0.
Whenever a quote becomes dear:
  Add 1 to the flips.
Say "{QA's gross} {QB's gross} {the flips}".
For each quote:
  Add 1 to the quote's rate.
Say "{QA's gross} {QB's gross} {the flips}".
Try:
  Set QB's net to $300.
  Set QA's net to $1.
If that fails:
  Say "no".
Say "{QA's gross} {QB's gross} {the flips}".
Say the number of quotes that are not dear.
For each quote:
  Subtract 1 from the quote's rate.
Say "{QA's gross} {QB's gross} {the flips}".
""", """\
$80 $90 0
$120 $180 2
$3 $600 2
2
$2 $300 3
"""),
    "tables_two_keys": ("""\
A pace is one of slow or quick.
A lap is a whole number from 1 through 2.
The splits give a time taken (number) and a cheer (text) for a pace (pace) at a lap (lap):
  slow at 1 gives 30 and "come on".
  slow at 2 gives 40 and "nearly".
  quick at 1 gives 20 and "wow".
  quick at 2 gives 25 and "yes".
A runner has a pace (pace) and a total (number) and a done (number).
A runner can be tired.
There is a runner called Ama whose pace is quick and whose total is 0 and whose done is 0.
There is a runner called Bea whose pace is slow and whose total is 0 and whose done is 0.
Let the cheers be an empty list of text.
To run a lap (lap) as a runner:
  Let the split be the splits for the runner's pace at the lap.
  Add the split's time taken to the runner's total.
  Add 1 to the runner's done.
  Add the split's cheer to the cheers.
  If the runner's total is more than 40, now the runner is tired.
To race a runner:
  Run 1 as the runner.
  If the runner's pace is quick:
    Set the runner's pace to slow.
  Otherwise:
    Set the runner's pace to quick.
  Run 2 as the runner.
Meanwhile:
  Wait 1 second.
  Race Bea.
Race Ama.
Wait 2 seconds.
Say "{Ama's total} {Bea's total}".
Say the number of runners that are tired and whose pace is slow.
Say the cheers joined with ", ".
Let the lap be 3.
Let the odd be the splits for slow at the lap.
Say whether the odd is nothing.
""", """\
60 55
1
wow, nearly, come on, yes
yes
"""),
    "verb_promises": ("""\
A pump has a level (number) and a cap (number).
A pump can be running.
A pump's level is never less than 0.
There is a pump called P whose level is 2 and whose cap is 10.
There is a pump called Q whose level is 8 and whose cap is 10.
Let the runs be 0.
To fill a pump by an amount (number):
  This verb works only when the amount is at least 1 and at most 5.
  By the end, the pump's level is at most the pump's cap.
  This verb changes only the pump's level and the runs.
  Add the amount to the pump's level.
  If the pump's level is more than the pump's cap, set the pump's level to the pump's cap.
  Add 1 to the runs.
To work out the room left (number) of a pump:
  The answer is the pump's cap - the pump's level.
Let the amounts be a list of 0, 3, 5 and 9.
For each amount in the amounts:
  If the amount is at least 1 and at most 5:
    For each pump:
      Fill the pump by the amount.
Say "{P's level} {Q's level} {the runs}".
Say the room left of P + the room left of Q.
Do as a step called "drain":
  Set P's level to 1.
If the room left of P is more than 8 or less than 2, say "empty enough".
Undo the step called "drain".
Say whether P's level is less than 10 or more than 10.
""", """\
10 10 4
0
empty enough
no
"""),
    "nested_try_steps": ("""\
A cell has a value (number) and a mark (text).
A cell can be locked.
No two cells may have the same mark.
There is a cell called A1 whose value is 1 and whose mark is "p".
There is a cell called B1 whose value is 2 and whose mark is "q".
Let the notes be an empty list of text.
Meanwhile:
  Wait 10 seconds.
  Add "tick" to the notes.
Try:
  Set A1's value to 5.
  Try:
    Set B1's mark to "r".
    Wait 1 second.
    Set A1's mark to "r".
  If that fails because of a broken rule:
    Add "inner {A1's value} {B1's mark}" to the notes.
  Wait 1 second.
  Set A1's mark to "r".
  Do as a step called "lock":
    Now A1 is locked.
    Set B1's value to 9.
  Undo the step called "lock".
  Let C1 be a new cell whose value is 3 and whose mark is "s".
  Wait 1 second.
  Say "{the number of cells} {whether A1 is locked} {B1's value}".
  Set C1's mark to "r".
If that fails:
  Add "outer {A1's value} {A1's mark} {B1's mark}" to the notes.
Say the number of cells.
Say the notes joined with "; ".
Let D1 be a new cell whose value is 4 and whose mark is "r".
Say the total value of cells that are not locked.
Wait 10 seconds.
Say the last of the notes or else "none".
""", """\
3 no 2
2
outer 1 p q
7
tick
"""),
    "acting_steps_table": ("""\
A grade is a whole number from 1 through 3.
The limits give a ceiling (money) for a grade (grade):
  1 gives $10.
  2 gives $100.
  3 gives $1,000.
A worker has a grade (number) and a spent (money).
A worker can be away.
A request has a cost (money) and a signer (text).
A request can be signed.
There is a worker called Uma whose grade is 1 and whose spent is $0.
There is a worker called Vik whose grade is 3 and whose spent is $0.
There is a request called R1 whose cost is $50 and whose signer is "".
There is a request called R2 whose cost is $5 and whose signer is "".
To sign a request as a worker:
  Let the row be the limits for the worker's grade.
  If the row is nothing, fail because "no such grade".
  If the request's cost is more than the row, fail because "over {the row}".
  Now the request is signed.
  Set the request's signer to "{the worker}".
  Add the request's cost to the worker's spent.
Only a worker may sign a request.
For each request:
  Try:
    Acting as Uma:
      Sign the request as Uma.
  If that fails:
    Say "{the request}: {the problem}".
    Acting as Vik:
      Sign the request as Vik.
Say "{R1's signer} {R2's signer} {Uma's spent} {Vik's spent}".
Set Uma's grade to 4.
Now R2 is not signed.
Try:
  Acting as Uma:
    Sign R2 as Uma.
If that fails:
  Say the problem.
For each worker that is not away and whose spent is at least $5 and less than $50:
  Say the worker.
""", """\
R1: over $10
Vik Uma $5 $50
no such grade
Uma
"""),
    "relations_groups": ("""\
A guest has an age (number) and a table (number).
A guest can be veggie.
A dish has a cook (guest) and a price (money).
There is a guest called Al whose age is 30 and whose table is 1.
There is a guest called Bo whose age is 8 and whose table is 1.
There is a guest called Ci whose age is 65 and whose table is 2.
There is a dish called Stew whose cook is Al and whose price is $4.
There is a dish called Soup whose cook is Ci and whose price is $3.
There is a dish called Salad whose cook is Al and whose price is $2.
Now Ci is veggie.
For each guest whose age is less than 10 or more than 60:
  Say "{the guest} {the number of the guest's dishes}".
Let the bill be an empty map from guest to money.
For each dish:
  Set the entry for the dish's cook in the bill to (the entry for the dish's cook in the bill or else $0) + the dish's price.
Say the entry for Al in the bill or else $0.
Say the entry for Bo in the bill or else $9.
Say the number of entries in the bill.
For each batch of all guests grouped by table:
  Say "{the batch's key} {the number of the batch's items} {the total age of the batch's items}".
Try:
  Set Stew's cook to Bo.
  Remove Soup.
  Fail because "spilt".
If that fails:
  Say "{the number of Al's dishes} {the number of dishes}".
Set Stew's cook to Bo.
Say the total price of dishes of Al.
Say whether there is a guest that is veggie.
""", """\
Bo 0
Ci 1
$6
$9
2
1 2 38
2 1 65
2 3
$2
yes
"""),
    "proof_ranges": ("""\
A turn is a whole number from 1 through 4.
The dose table gives a dose (number) for a turn (turn):
  1 gives 2.
  2 gives 3.
  3 gives 3.
  4 gives 4.
A patient has a total (number) and a last dose (number).
A patient can be watched.
A patient's last dose is never less than 0.
There is a patient called Pat whose total is 0 and whose last dose is 0.
There is a patient called Sam whose total is 7 and whose last dose is 0.
To work out the dose due (number) at a turn (turn):
  By the end, the answer is at least 2 and at most 4.
  The answer is the dose table for the turn.
To work out the band (text) of a level (number):
  By the end, the answer is one of "ok" or "odd".
  If the level is at least 2 and at most 4:
    The answer is "ok".
  The answer is "odd".
To treat a patient at a turn (turn):
  This verb works only when the patient is not watched.
  By the end, the patient's last dose is at least 2.
  Set the patient's last dose to the dose due at the turn.
  Add the patient's last dose to the patient's total.
Treat Pat at 1.
Treat Pat at 4.
Treat Sam at 3.
Let the bands be an empty list of text.
For each patient whose total is less than 7 or more than 9:
  Now the patient is watched.
For each patient:
  Add the band of the patient's last dose to the bands.
  Add the band of the patient's total to the bands.
  If the patient is not watched, treat the patient at 2.
Say the bands joined with " ".
Say "{Pat's total} {Sam's total} {the number of patients that are watched}".
""", """\
ok odd ok odd
6 10 2
"""),
    "held_try_undecided": ("""\
An entry pass has a days left (number) and a visits left (number) and a tag (text).
An entry pass can be parked.
An entry pass can be used.
No two entry passes may have the same tag.
There is an entry pass called E1 whose days left is 4 and whose visits left is 8 and whose tag is "a".
There is an entry pass called E2 whose days left is 3 and whose visits left is 2 and whose tag is "b".
Let the asked be 0.
It is undecided how to work out the worth (number) of an entry pass:
  By days, use the entry pass's days left.
  By visits, use the entry pass's visits left.
Until decided, if they disagree:
  Now the entry pass is parked.
  Add 1 to the asked.
To admit an entry pass:
  Set the entry pass's tag to "in".
  If the worth of the entry pass is at least 2 and at most 4:
    Now the entry pass is used.
  Set the entry pass's tag to "done {the asked}".
Meanwhile:
  Wait 5 seconds.
  Say "later {the asked}".
Admit E2.
Say "{E2's tag} {the asked}".
Admit E1.
Say "{E1's tag} {the asked} {whether E1 is parked}".
Try:
  Set E1's visits left to 6.
  Admit E1.
  Wait 1 second.
  Fail because "shut".
If that fails:
  Say "{the problem} {E1's tag} {the asked} {E1's visits left}".
Try:
  Set E1's visits left to 4.
  Set E2's tag to "x".
  Admit E1.
If that fails:
  Say "not here".
Say "{E1's tag} {E2's tag} {the number of entry passes that are used}".
""", """\
done 0 0
a 1 yes
done 2 x 2
later 2
"""),
    "lookup_after_undo": ("""\
A key has a code (text) and a door (number).
A key can be cut.
No two keys may have the same code.
There is a key called K1 whose code is "x1" and whose door is 1.
There is a key called K2 whose code is "x2" and whose door is 2.
Let the found be 0.
To swap the codes:
  Let the old be K1's code.
  Set K1's code to "tmp".
  Set K1's code to "{K2's code}a".
  Set K2's code to the old.
To count a code (text):
  Set the found to the number of keys whose code is the code.
Count "x1".
Say the found.
Try:
  Swap the codes.
  Remove K2.
  Let K3 be a new key whose code is "x2" and whose door is 3.
  Count "x2".
  Fail because "found {the found}".
If that fails:
  Say the problem.
Count "x2".
Say "{the found} {the number of keys}".
Do as a step called "make":
  Let K4 be a new key whose code is "x4" and whose door is 4.
  Set K1's code to "x5".
Count "x4".
Say the found.
Undo the step called "make".
Count "x4".
Say the found.
Count "x1".
Say the found.
Let K5 be a new key whose code is "x4" and whose door is 5.
For each key whose door is at least 2 and at most 5:
  Say "{the key's code} {the key's door}".
""", """\
1
found 1
1 2
1
0
1
x2 2
x4 5
"""),
    "timers_and_races": ("""\
A kiln has a heat (number) and a firing (number).
A kiln can be ready.
Keep each kiln ready when its heat is at least 3 and at most 5.
There is a kiln called Kew whose heat is 0 and whose firing is 0.
Let the log be an empty list of text.
Meanwhile:
  Every 1 second until Kew's heat is 9:
    Add 1 to Kew's heat.
Wait until Kew is ready.
Add "ready at {Kew's heat}" to the log.
Try within 1.5 seconds:
  Wait until Kew is not ready.
If that fails because of a timeout:
  Add "still {Kew's heat}" to the log.
Whichever finishes first:
  Wait until Kew's heat is 7.
  Wait 10 seconds.
Add "then {Kew's heat} {whether Kew is ready}" to the log.
Wait 5 seconds.
Add "last {Kew's heat}" to the log.
Say the log joined with ", ".
""", """\
ready at 3, still 4, then 7 no, last 9
"""),
    "chained_verbs": ("""\
A coin is a unit of value amount.
A bank has a stock (value amount) and a tag (text).
A bank can be broke.
There is a bank called North whose stock is 5 coins and whose tag is "n".
There is a bank called South whose stock is 0 coins and whose tag is "s".
A bank is even when its stock in coins is 2 or its stock in coins is 4.
Let the moves be an empty list of value amounts.
To give a sum (value amount) from a bank to a next bank (bank):
  If the sum is more than the bank's stock, fail because "{the bank} has only {the bank's stock}".
  Subtract the sum from the bank's stock.
  Add the sum to the next bank's stock.
  Add the sum to the moves.
To work out the gap (value amount) of a bank against a next bank (bank):
  If the bank's stock is at least the next bank's stock:
    The answer is the bank's stock - the next bank's stock.
  The answer is the next bank's stock - the bank's stock.
Give 1 coin from North to South.
Give 2 coins from North to South.
Say "{North's stock} {South's stock}".
Say the gap of North against South.
Say the number of banks that are not even.
Try:
  Give 2 coins from South to North.
  Give 2 coins from South to North.
If that fails:
  Say the problem.
Say "{North's stock} {South's stock} {the number of items in the moves}".
Say the largest of the moves or else 0 coins.
Say (the total of the moves) shown in coins.
""", """\
2 3
1
1
South has only 1
2 3 2
2
3 coins
"""),
    "nat_measures": ("""\
A metre is a unit of length.
A kilometre is 1,000 metres.
A rope has a span (length) and a knots (number).
A rope can be frayed.
A rope is handy when its span is at least 2 metres and at most 5 metres.
There is a rope called RA whose span is 2 metres and whose knots is 1.
There is a rope called RB whose span is 0.006 kilometres and whose knots is 0.
There is a rope called RC whose span is 5 metres and whose knots is 4.
Let the cuts be an empty list of lengths.
Whenever a rope becomes frayed:
  Add 1 to the rope's knots.
To cut a rope by a piece (length):
  If the piece is more than the rope's span, fail because "too short".
  Subtract the piece from the rope's span.
  Add the piece to the cuts.
  If the rope's span is less than 1 metre or more than 5 metres, now the rope is frayed.
For each rope that is not frayed:
  Try:
    Cut the rope by 0.0045 kilometres.
  If that fails:
    Say "{the rope} {the problem}".
Say the number of ropes that are frayed and whose knots is at least 1 and at most 4.
For each rope that is not frayed:
  Say "{the rope} {the rope's span}".
For each rope in reverse order of knots:
  Say "{the rope} {the rope's span shown in metres} {whether the rope is handy}".
Say the total of the cuts.
""", """\
RA too short
0
RA 2
RB 1.5
RC 0.5 metres no
RA 2 metres yes
RB 1.5 metres no
9
"""),
    "nat_tables": ("""\
A slot is a whole number from 1 through 5.
The pay table gives a prize (money) for a slot (slot):
  1 gives $0.
  2 gives $5.
  3 gives $0.
  4 gives $20.
  5 gives $1.
A gambler has a purse (money) and a luck (number).
A gambler can be broke.
There is a gambler called Gil whose purse is $6 and whose luck is 1.
There is a gambler called Hal whose purse is $2 and whose luck is 3.
Let the pulls be 0.
Let the wins be an empty map from text to number.
To pull a slot (slot) as a gambler:
  Subtract $2 from the gambler's purse.
  Let the won be the pay table for the slot.
  Add the won to the gambler's purse.
  Add 1 to the pulls.
  If the won is more than $0:
    Set the entry for "{the gambler}" in the wins to (the entry for "{the gambler}" in the wins or else 0) + 1.
  If the gambler's purse is less than $2, now the gambler is broke.
While there is a gambler that is not broke and the pulls is less than 7:
  For each gambler that is not broke:
    Depending on the remainder of (the gambler's luck + the pulls) divided by 5:
      For 0, pull 1 as the gambler.
      For 1, pull 2 as the gambler.
      For 2 or 3, pull 3 as the gambler.
      Otherwise, pull 5 as the gambler.
Say "{the pulls} {Gil's purse} {Hal's purse}".
For each gambler that is broke:
  Say the gambler.
Say the entry for "Gil" in the wins or else 0.
Say the entry for "Hal" in the wins or else 0.
""", """\
7 $5 $1
Hal
3
1
"""),
    "nat_strands": ("""\
A tap has a flow (number) and a drops (number).
A tap can be open.
No two taps may have the same flow.
There is a tap called T1 whose flow is 1 and whose drops is 0.
There is a tap called T2 whose flow is 2 and whose drops is 0.
Let the log be an empty list of text.
Let the opened be 0.
Whenever a tap becomes open:
  Add 1 to the opened.
To drip a tap for a count (number):
  Now the tap is open.
  Repeat the count times:
    Wait the tap's flow * 1 second.
    Add 1 to the tap's drops.
  Now the tap is not open.
Meanwhile:
  Drip T2 for 3.
Drip T1 for 5.
Add "{T1's drops} {T2's drops} {the number of taps that are open}" to the log.
Try:
  Set T1's flow to 9.
  Now T1 is open.
  Wait 3 seconds.
  Set T2's flow to 9.
If that fails:
  Add "clash {T1's flow} {T2's drops} {the opened}" to the log.
Say the log joined with "; ".
Set T2's flow to 9.
For each tap whose flow is less than 2 or more than 8:
  Say "{the tap} {the tap's flow} {whether the tap is open}".
""", """\
5 2 1; clash 1 3 2
T1 1 no
T2 9 no
"""),
    "nat_choices": ("""\
A colour is one of red, amber or green.
A signal has a colour (colour) and a left (number) and a cycles (number).
A signal can be faulty.
There is a signal called S1 whose colour is red and whose left is 3 and whose cycles is 0.
There is a signal called S2 whose colour is green and whose left is 2 and whose cycles is 0.
Let the changes be 0.
Whenever a signal's colour changes:
  Add 1 to the changes.
To step a signal:
  If the signal is faulty, stop.
  Subtract 1 from the signal's left.
  If the signal's left is 0:
    Set the signal's colour to the next choice after the signal's colour or else red.
    If the signal's colour is red, add 1 to the signal's cycles.
    Set the signal's left to the signal's colour as a number.
Repeat 9 times:
  For each signal that is not faulty:
    Step the signal.
  If the changes is 7, now S2 is faulty.
For each signal:
  Say "{the signal} {the signal's colour} {the signal's left} {the signal's cycles}".
Say the changes.
If every signal that is not faulty is faulty, say "none left".
For each batch of all signals that are not faulty grouped by colour:
  Say "{the batch's key} {the number of the batch's items}".
""", """\
S1 amber 2 1
S2 red 1 2
8
amber 1
"""),
    "nat_records": ("""\
A move is a record with a dx (number) and a dy (number) and a tag (text).
A robot has an x (number) and a y (number) and a path (list of moves).
A robot can be stuck.
A robot's x is never less than 0.
There is a robot called Rob whose x is 1 and whose y is 1.
Let the queue be an empty list of moves.
To plan a dx (number) by a dy (number) as a tag (text):
  Let the next step be a move whose dx is the dx and whose dy is the dy and whose tag is the tag.
  Add the next step to the queue.
To take a move (move) as a robot:
  Add the move's dx to the robot's x.
  Add the move's dy to the robot's y.
  Add the move to the robot's path.
  If the robot's y is less than 0 or more than 5, fail because "off the board at {the robot's y}".
Plan 1 by 2 as "a".
Plan 0 by 3 as "b".
Plan -5 by 0 as "c".
Plan 1 by 2 as "a".
Let the wrecks be 0.
For each move in the queue:
  Try:
    Take the move as Rob.
  If that fails because of a broken rule:
    Say "wall at {the move's tag}".
  If that fails:
    Say the problem.
    Add 1 to the wrecks.
Say "{Rob's x} {Rob's y} {the wrecks} {the number of items in Rob's path}".
Let the seen be an empty set of moves.
For each move in the queue:
  Add the move to the seen.
Say the number of items in the seen.
Let the first one be the first of Rob's path.
If the first one is the last of Rob's path, say "same move".
Let the turned be a copy of (the first one or else (a move whose dx is 0 and whose dy is 0 and whose tag is "z")) whose dy is 0.
Say "{the turned's dx}{the turned's dy}{the turned's tag}".
""", """\
off the board at 6
wall at c
3 5 1 2
3
same move
10a
"""),
    "built_held_try": ("""\
A metre is a unit of length.
A kilometre is 1,000 metres.
A cable has a run (length) and a joints (number).
A cable can be live.
A cable's run is never less than 0 metres.
There is a cable called C1 whose run is 1.5 kilometres and whose joints is 2.
There is a cable called C2 whose run is 40 metres and whose joints is 0.
Let the used be an empty map from text to length.
Let the beats be 0.
Meanwhile:
  Repeat 5 times:
    Wait 1 second.
    Add 1 to the beats.
To splice a cable by a piece (length):
  Subtract the piece from the cable's run.
  Add 1 to the cable's joints.
  Set the entry for "piece" in the used to the piece.
  Wait 1.25 seconds.
  If the cable's joints is at least 3 and at most 4, now the cable is live.
Try:
  Splice C1 by 0.5 kilometres.
  Splice C2 by 41 metres.
If that fails because of a broken rule:
  Say "rule {C1's run} {C1's joints} {C2's run} {the beats}".
Say the number of entries in the used.
Splice C1 by 0.5 kilometres.
Say C1's run shown in metres.
Say (the entry for "piece" in the used or else 0 metres).
If C1 is live and C2 is not live, say "one live".
Say "{the beats}".
Try:
  Splice C2 by 10 metres.
  Fail because "stop".
If that fails:
  Say "{the problem} {C2's run} {C2's joints} {the beats}".
""", """\
rule 1,500 2 40 1
0
1,000 metres
500
one live
2
stop 40 0 3
"""),
    "built_choices_records": ("""\
A suit is one of hearts, spades or stars.
A card value is a record with a suit (suit) and a rank (number).
A player has a hand (list of card values) and a score (number).
A player can be out.
There is a player called P1 whose hand is an empty list of card values and whose score is 0.
There is a player called P2 whose hand is an empty list of card values and whose score is 0.
Let the seen be an empty set of card values.
To deal a suit (suit) at a rank (number) to a player:
  Let the drawn be a card value whose suit is the suit and whose rank is the rank.
  If the drawn is in the seen, fail because "seen {the rank} of {the suit}".
  Add the drawn to the seen.
  Add the drawn to the player's hand.
  Add the worth of the drawn to the player's score.
  If the player's score is less than 0 or more than 21, now the player is out.
To work out the worth (number) of a card value:
  If the card value's suit is stars:
    The answer is the card value's rank * 2.
  If the card value's rank is at least 11 and at most 13:
    The answer is 10.
  The answer is the card value's rank.
Deal hearts at 12 to P1.
Deal spades at 4 to P2.
Deal stars at 5 to P2.
Try:
  Deal stars at 6 to P1.
  Deal hearts at 12 to P1.
If that fails:
  Say the problem.
Say "{P1's score} {P2's score} {the number of items in the seen}".
Deal stars at 6 to P1.
If P1 is out, say "P1 is out".
Deal stars at 9 to P2.
For each player:
  Let the wording be "in".
  If the player is out, set the wording to "out".
  Say "{the player} {the player's score} {the wording} {the number of items in the player's hand}".
Let the total be 0.
For each card value in P2's hand:
  Depending on the card value's suit:
    For spades, add 1 to the total.
    For stars, add 100 to the total.
    Otherwise, add 1,000 to the total.
Say the total.
""", """\
seen 12 of hearts
10 14 3
P1 is out
P1 22 out 2
P2 32 out 3
201
"""),
    "built_reactions": ("""\
A post has a level (number) and a peak (number) and a double (number).
A post can be wet.
Keep each post's double as its level * 2.
A post's peak is never less than 0.
There is a post called PA whose level is 1 and whose peak is 1 and whose double is 2.
There is a post called PB whose level is 5 and whose peak is 5 and whose double is 10.
Let the floods be 0.
Let the settles be 0.
Whenever a post's level changes:
  If the post's level is more than the post's peak, set the post's peak to the post's level.
Whenever a post becomes wet:
  Add 1 to the floods.
Whenever everything has settled:
  Add 1 to the settles.
To raise a post by an amount (number):
  Add the amount to the post's level.
  If the post's level is at least 6 and at most 9, now the post is wet.
  If the post's level is more than 9, fail because "over the wall".
Raise PA by 3.
Say "{PA's level} {PA's peak} {PA's double}".
Try:
  Raise PA by 3.
  Raise PB by 5.
If that fails:
  Say "{the problem} {PA's level} {PA's peak} {the floods}".
Raise PB by 2.
Say "{PB's double} {the floods}".
Subtract 4 from PB's level.
Now PB is not wet.
Raise PB by 4.
Say "{PB's peak} {PB's double} {the floods}".
Repeat 2 times:
  Raise PA by 1.
Say "{PA's double} {the floods} {whether every post is wet}".
""", """\
4 4 8
over the wall 4 4 0
14 1
7 14 2
12 3 yes
"""),
    "built_races": ("""\
A cart has a goods (number) and a stamp (text).
A cart can be home.
No two carts may have the same stamp.
There is a cart called K1 whose goods is 0 and whose stamp is "a".
There is a cart called K2 whose goods is 0 and whose stamp is "b".
Let the laps be 0.
Whenever a cart becomes home:
  Add 1 to the laps.
To haul a cart for a time taken (number):
  Repeat 3 times:
    Wait the time taken * 1 second.
    Add 1 to the cart's goods.
  Now the cart is home.
Whichever finishes first:
  Haul K1 for 2.
  Haul K2 for 3.
Say "{K1's goods} {K2's goods} {the laps}".
Try within 4 seconds:
  Set K2's stamp to "z".
  Haul K2 for 3.
If that fails:
  Say "late {K2's goods} {K2's stamp}".
At the same time:
  Haul K2 for 1.
  Wait 10 seconds.
Say "{K2's goods} {the laps}".
Try:
  Set K1's stamp to "z".
  Set K2's stamp to "z".
If that fails because of a broken rule:
  Say "{K1's stamp}{K2's stamp}".
Set K2's stamp to "z".
For each cart:
  If the cart is home, say "{the cart} {the cart's stamp}".
""", """\
3 0 1
late 0 b
3 2
ab
K1 a
K2 z
"""),
    "sv_shelf": ("""\
A shelf slot is a whole number from 1 through 3.
A product has a stock (number) and a tag (text) and a slot (shelf slot).
A product can be scarce.
A product lives on the server.
A product is middling when its stock is at least 3 and at most 5.
A product's stock is never less than 0.
A product's stock may never increase.
No two products may have the same tag.
There is a product called Pen whose stock is 6 and whose tag is "p" and whose slot is 2.
There is a product called Ink whose stock is 9 and whose tag is "i" and whose slot is 3.
Let the sold be 0.
Whenever a product's stock changes:
  If the product's stock is less than 3, now the product is scarce.
To order a quantity (number) with a tag (text):
  Let the status (text) be "pending".
  On the customer device:
    Try:
      On the server:
        Set Pen's tag to the tag.
        Subtract the quantity from Pen's stock.
        Subtract 1 from Ink's stock.
        If the quantity is more than 4, fail because "too many".
        Set the status to "{Pen's stock} {Ink's stock} {Pen's tag} {Pen's slot} {the number of products that are not scarce}".
    If that fails because of a network outage:
      Set the status to "offline".
  Say the status.
To peek:
  Let the status (text) be "pending".
  On the customer device:
    Try:
      On the server:
        Set the status to "{Pen's stock} {Ink's stock} {Pen's tag} {the number of products that are middling} {the number of products that are scarce}".
    If that fails because of a network outage:
      Set the status to "offline".
  Say the status.
Order 1 with "q".
Peek.
Order 3 with "r".
Peek.
""", """\
5 8 q 2 2
5 8 q 1 0
2 7 r 2 1
2 7 r 0 1
"""),
}
BUILT = ("payload_acting", "either_way", "within_retry", "nat_records", "built_held_try", "built_choices_records", "built_reactions", "built_races")


class MixedPrograms(unittest.TestCase):
    def test_each_program_says_what_was_worked_out_by_hand(self):
        for name, (source, expected) in PROGRAMS.items():
            with self.subTest(program=name):
                said = []
                compile_source(source).run(out=lambda text: said.append(str(text)),
                                           err=lambda text: said.append(f"error: {text}"), simulated=True, seed=1)
                self.assertEqual(said, expected.splitlines())

    @unittest.skipUnless(_find_compiler(None), "A local C compiler is required for native programs")
    def test_built_programs_agree(self):
        with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(2) as pool:
            for name, answer in zip(BUILT, pool.map(lambda name: self.built(Path(folder), name), BUILT)):
                with self.subTest(program=name):
                    self.assertEqual(answer, PROGRAMS[name][1])

    def built(self, folder, name):
        env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1", ES_SIMULATED_TIME="1")
        source = folder / f"{name}.english"
        source.write_text(PROGRAMS[name][0], encoding="utf-8")
        made = subprocess.run([sys.executable, "-m", "englishscript", "native", str(source), "-o", str(folder / name)],
                              cwd=folder, env=env, capture_output=True, text=True, timeout=180)
        if made.returncode:
            return made.stdout + made.stderr
        ran = subprocess.run([str(folder / name)], env=env, capture_output=True, text=True, timeout=60)
        return ran.stdout + ran.stderr


class ServedShelf(Served):
    def test_refused_requests_change_nothing_before_and_after_a_restart(self):
        source = self.folder / "shelf.english"
        source.write_text(PROGRAMS["sv_shelf"][0], encoding="utf-8")
        built = subprocess.run([sys.executable, "-m", "englishscript", str(source), "--build-places",
                                str(self.folder / "built")], cwd=self.folder, env=self.env, capture_output=True,
                               text=True, timeout=120)
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        manifest = json.loads((self.folder / "built" / "manifest.json").read_text(encoding="utf-8"))
        self.crossings = {("order" if len(spec["inputs"]) == 3 else "peek"): (name, spec)
                          for name, spec in manifest["crossings"].items()}
        first, warned = self.run_once(("order", 1, "q"), ("order", 1, "i"), ("order", 9, "z"), ("order", 5, "z"),
                                      ("order", -1, "z"), ("peek",), ("order", 3, "p"))
        self.assertEqual(first[0], "5 8 q 2 2")
        for answer, reason in zip(first[1:5], ("same tag", "never less than 0", "too many", "may never increase")):
            self.assertIn(reason, answer)
        self.assertEqual((first[5:], warned), (["5 8 q 1 0", "2 7 p 2 1"], ""))
        self.assertEqual(self.run_once(("order", 1, "q"), ("peek",)), (["1 6 q 2 1", "1 6 q 0 1"], ""))

    def call(self, url, which, quantity=0, tag=""):
        name, spec = self.crossings[which]
        self.sent += 1
        given = {"quantity": quantity, "tag": tag, "status": "pending"}
        request = urllib.request.Request(f"{url}/cross/{name}", json.dumps(
            {"idempotency_key": str(self.sent), "inputs": {each["name"]: given[each["name"]] for each in spec["inputs"]}}
        ).encode(), {"Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=60) as answer:
                return json.loads(answer.read())["outputs"]["status"]
        except urllib.error.HTTPError as error:
            with error:
                return json.loads(error.read())["error"]


if __name__ == "__main__":
    unittest.main()
