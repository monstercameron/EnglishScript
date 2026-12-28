"""Programs that mix held list edits, crossings, kept values, undo, undecided questions, filters and views, each with an
answer worked out by hand. `@wait` and `@strand` mark where the same program is also run with waits and with a strand
beside it, which must not change what it says."""

import re
import unittest

from englishscript.compiler import compile_source

BESIDE = """\
Let ticks be 0.
Meanwhile:
  Repeat 3 times:
    Wait 1 second.
    Add 1 to ticks.
"""
PROGRAMS = {
    "kept lists, held list edits, undo": ("""\
Let dash be "-".
A crate has some goods (list of text) and a size (number).
A crate can be full.
There is a crate called Pine whose size is 0.
There is a crate called Oak whose size is 0.
Keep each crate's size as the number of items in its goods.
Keep each crate full when its size is more than 2.
@strand
To pack a word (text) into a crate:
  Add the word to the crate's goods.
Do as a step called "first":
  Pack "a" into Pine.
  Pack "b" into Pine.
@wait
Say "{Pine's size} {the number of crates that are full}".
Try:
  Pack "c" into Pine.
  @wait
  Remove "a" from Pine's goods.
  Pack "d" into Pine.
  Pack "e" into Oak.
  @wait
  Fail because "no".
If that fails:
  Say the problem.
@wait
Say "{Pine's size} {Oak's size}".
Try:
  Pack "c" into Pine.
  Try:
    Remove "b" from Pine's goods.
    @wait
    Fail because "inner".
  If that fails:
    Pack "f" into Pine.
  @wait
  Pack "g" into Oak.
If that fails:
  Say the problem.
@wait
Say "{Pine's goods joined with dash} {Oak's goods joined with dash} {the number of crates that are full}".
Try:
  Undo the step called "first".
If that fails:
  Say "can't undo".
@wait
Say "{Pine's goods joined with dash} {Pine's size}".
""", """\
2 0
no
2 0
a-b-c-f g 1
can't undo
a-b-c-f 4
"""),
    "undo inside and around": ("""\
Let dash be "-".
A seat has a holder (text, if any) and a price (money).
A seat can be taken.
There is a seat called Front whose price is $5.
There is a seat called Back whose price is $7.
Let the names be an empty list of text.
@strand
To book a seat for a guest (text):
  Now the seat is taken.
  Set the seat's holder to the guest.
  Add the guest to the names.
Do as a step called "one":
  Book Front for "Ada".
@wait
Try:
  Undo the step called "one".
  @wait
  Say "{the number of seats that are taken} {names joined with dash}".
  Fail because "back".
If that fails:
  Say "{the problem} {the number of seats that are taken} {names joined with dash}".
@wait
Try:
  Undo the step called "one".
  @wait
  Book Back for "Bo".
If that fails:
  Say the problem.
@wait
Say "{the number of seats that are taken} {names joined with dash} {the total price of all seats that are taken}".
Say Front's holder.
Try:
  Undo the step called "one".
If that fails:
  Say "twice".
""", """\
0 
back 1 Ada
1 Bo $7
nothing
twice
"""),
    "undecided inside waiting trys": ("""\
Let dash be "-".
A request has an age (number).
A request can be approved.
A request can be refused.
A request can be referred.
Let the seen be an empty list of text.
It is undecided whether:
  Weekends count toward the deadline.
Until decided:
  Now the request is referred.
  Add "open" to the seen.
@strand
To judge a request:
  Add "asked" to the seen.
  If the request's age is at most 30:
    Now the request is approved.
  Otherwise:
    If weekends count toward the deadline:
      Now the request is refused.
    Otherwise:
      Now the request is approved.
There is a request called Early whose age is 10.
There is a request called Late whose age is 31.
Judge Early.
Judge Late.
@wait
Say "{the seen joined with dash} {the number of requests that are referred} {the number of requests that are approved}".
Try:
  Add "try" to the seen.
  Judge Late.
If that fails because of an open question:
  Add "caught" to the seen.
@wait
Say "{the seen joined with dash} {the number of requests that are referred}".
Try:
  @wait
  Add "before" to the seen.
  Try:
    Now Early is refused.
    Judge Late.
  If that fails because of an open question:
    Add "inner" to the seen.
  @wait
  Fail because "outer".
If that fails:
  Say "{the problem} {the seen joined with dash} {whether Early is refused}".
""", """\
asked-open 1 1
asked-open-caught 1
outer asked-open-caught no
"""),
    "views of held things": ("""\
A clerk has a desk (number), a note (text) and some tags (list of text).
A clerk can be busy.
A senior clerk is a kind of clerk.
There is a clerk called Ann whose desk is 4 and whose note is "x".
There is a clerk called Bob whose desk is 2 and whose note is "y".
A public view of a clerk shows:
  Its desk.
  Its note.
@strand
Try:
  Set Ann's desk to 9.
  Add "t" to Ann's tags.
  @wait
  Let v be the public view of Ann.
  Say the json of v.
  Now Ann is busy.
  @wait
  Say the total desk of all clerks that are busy.
  Fail because "no".
If that fails:
  Say the problem.
@wait
For each clerk:
  Let v be the public view of the clerk.
  Say the json of v.
Say "{the number of clerks that are not busy} {the number of items in Ann's tags}".
""", """\
{"desk": 9, "note": "x"}
9
no
{"desk": 4, "note": "x"}
{"desk": 2, "note": "y"}
2 0
"""),
    "crossings with kept lists and filters": ("""\
Let dash be "-".
A crate has some goods (list of text), a size (number) and a price (money).
A crate can be full.
A crate lives on the server.
There is a crate called Pine whose size is 0 and whose price is $3.
There is a crate called Oak whose size is 0 and whose price is $5.
Keep each crate's size as the number of items in its goods.
Keep each crate full when its size is more than 1.
@strand
To go for a word (text):
  Let the note be "".
  On the customer device:
    Try:
      On the server:
        Add the word to Pine's goods.
        Add "x" to Oak's goods.
        @wait
        Try:
          Add "bad" to Pine's goods.
          @wait
          Fail because "x".
        If that fails:
          Add "ok" to Pine's goods.
      Wait 1 second.
      On the server:
        Set the note to "{Pine's size} {the number of crates that are full} {the total price of all crates that are full}".
        Remove "x" from Oak's goods.
      Fail because "after".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
@wait
Go for "a".
@wait
Say "{Pine's goods joined with dash} {Pine's size} {Oak's size}".
Go for "b".
@wait
Say "{Pine's goods joined with dash} {Pine's size} {the number of crates that are not full}".
""", """\
after
a-ok 2 0
after
a-ok-b-ok 4 1
"""),
    "undo of a step with a crossing": ("""\
Let dash be "-".
A crate has some goods (list of text).
A crate lives on the server.
There is a crate called Pine.
@strand
To go for a word (text):
  On the customer device:
    Try:
      On the server:
        Add the word to Pine's goods.
      @wait
      Fail because "after".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Do as a step called "one":
  Add "s" to Pine's goods.
Go for "a".
Say Pine's goods joined with dash.
Try:
  Undo the step called "one".
If that fails:
  Say "later change".
Say Pine's goods joined with dash.
""", """\
after
s-a
later change
s-a
"""),
    "undecided in a crossing": ("""\
A request has an age (number).
A request can be approved.
A request can be referred.
A request lives on the server.
There is a request called Late whose age is 31.
A log has a count (number).
A log lives on the server.
There is a log called Book whose count is 0.
It is undecided whether:
  Weekends count toward the deadline.
Until decided:
  Say "open".
  Add 100 to Book's count.
@strand
To judge:
  On the customer device:
    Try:
      On the server:
        Add 1 to Book's count.
        If weekends count toward the deadline:
          Now Late is approved.
      @wait
    If that fails because of a network outage:
      Say "offline".
    If that fails because of an open question:
      Say "caught".
Judge.
Say Book's count.
To judge plainly:
  On the customer device:
    Try:
      On the server:
        Add 1 to Book's count.
      On the server:
        Add 10 to Book's count.
        If weekends count toward the deadline:
          Now Late is approved.
    If that fails because of a network outage:
      Say "offline".
Judge plainly.
Say Book's count.
""", """\
caught
0
open
101
"""),
    "a set of things removed while held": ("""\
Let dash be "-".
A dog has a weight (number).
A dog can be tired.
A pack has some members (list of dogs) and a load (number).
There is a pack called Alpha whose load is 0.
There is a dog called Rex whose weight is 10.
There is a dog called Fido whose weight is 20.
There is a dog called Bo whose weight is 30.
Keep each pack's load as the total of (the weight of each dog in its members).
Whenever a dog becomes tired:
  Remove the dog from Alpha's members.
@strand
Add Rex to Alpha's members.
Add Fido to Alpha's members.
Add Bo to Alpha's members.
Wait 1 second.
Say Alpha's load.
Try:
  Now Rex is tired.
  Wait 1 second.
  Say "{Alpha's load} {the number of dogs that are not tired}".
  Try:
    Now Fido is tired.
    Wait 1 second.
    Say Alpha's load.
    Remove Bo.
    Wait 1 second.
    Fail because "in".
  If that fails:
    Say "{Alpha's load} {the number of items in Alpha's members} {the number of dogs}".
  Wait 1 second.
  Remove Bo.
  Wait 1 second.
  Say "{the number of items in Alpha's members} {the number of dogs}".
If that fails:
  Say the problem.
Wait 1 second.
Say "{Alpha's load} {the number of items in Alpha's members} {the number of dogs that are not tired}".
""", """\
60
50 2
30
50 2 3
1 2
20 1 1
"""),
    "maps and records and views": ("""\
Let dash be "-".
A coin is a record with a face (text) and a worth (money).
A till has some coins (list of coins), a tally (map from text to number) and a top (money).
There is a till called T whose top is $0.
A public view of a till shows:
  Its top.
@strand
To drop a face (text) for a worth (money):
  Let one be a coin whose face is the face and whose worth is the worth.
  Add one to T's coins.
  Set the entry for the face in T's tally to (the entry for the face in T's tally or else 0) + 1.
  Set T's top to (the largest of (the worth of each coin in T's coins)) or else $0.
Drop "a" for $2.
@wait
Try:
  Drop "a" for $3.
  @wait
  Try:
    Drop "b" for $9.
    Let v be the public view of T.
    Say the json of v.
    @wait
    Fail because "in".
  If that fails:
    Drop "c" for $1.
  @wait
  Remove (a coin whose face is "a" and whose worth is $2) from T's coins.
If that fails:
  Say the problem.
@wait
Say "{T's top} {the number of items in T's coins} {the number of entries in T's tally}".
Say the entry for "a" in T's tally or else 0.
Say the json of T's tally.
""", """\
{"top": 9.0}
$3 2 2
2
{"a": 2, "c": 1}
"""),
    "race of trys on one list": ("""\
Let dash be "-".
A shelf has some books (list of text) and a size (number).
There is a shelf called Top whose size is 0.
Keep each shelf's size as the number of items in its books.
To shelve a word (text) with a pause (time):
  Try:
    Add the word to Top's books.
    Wait the pause.
    If Top's size is more than 3:
      Fail because "full".
  If that fails:
    Add "no" to Top's books.
Meanwhile:
  Shelve "a" with 2 seconds.
Meanwhile:
  Shelve "b" with 1 second.
Meanwhile:
  Shelve "c" with 3 seconds.
Add "d" to Top's books.
Wait 4 seconds.
Say "{Top's books joined with dash} {Top's size}".
Shelve "e" with 1 second.
Say "{Top's books joined with dash} {Top's size}".
""", """\
d-b-a-no 4
d-b-a-no-no 5
"""),
    "strands inside a held try with kept values": ("""\
A tank has a level (number), a twice (number) and a mark (text).
A tank can be high.
There is a tank called T whose level is 0, whose twice is 0 and whose mark is "".
Keep each tank's twice as its level * 2.
Keep each tank high when its twice is at least 10.
Whenever a tank becomes high:
  Set the tank's mark to "{the tank's mark}!".
Meanwhile:
  Wait 1 second.
  Add 1 to T's level.
Try:
  Add 2 to T's level.
  Add 3 to T's level.
  Wait 2 seconds.
  Say "{T's level} {T's twice} {T's mark}".
  Fail because "no".
If that fails:
  Say "{the problem} {T's level} {T's twice} {T's mark}".
Wait 1 second.
Say "{T's level} {T's twice} {T's mark}".
Try:
  Add 4 to T's level.
  Wait 1 second.
If that fails:
  Say "never".
Wait 1 second.
Say "{T's level} {T's twice} {T's mark}".
""", """\
6 12 !
no 1 2 
1 2 
5 10 !
"""),
    "undo while another strand works": ("""\
Let dash be "-".
A shelf has some books (list of text) and a stock (number).
There is a shelf called Top whose stock is 0.
There is a shelf called Low whose stock is 0.
Do as a step called "one":
  Add "a" to Top's books.
  Add 5 to Top's stock.
Meanwhile:
  Wait 1 second.
  Add 1 to Low's stock.
  Wait 2 seconds.
  Add 1 to Top's stock.
Try:
  Undo the step called "one".
  Wait 2 seconds.
  Say "{Top's stock} {Low's stock} {the number of items in Top's books}".
  Fail because "back".
If that fails:
  Say "{Top's stock} {Low's stock} {Top's books joined with dash}".
Wait 2 seconds.
Try:
  Undo the step called "one".
If that fails:
  Say "changed since {Top's stock}".
""", """\
0 1 0
5 1 a
changed since 6
"""),
    "crossing in a race, kept filter": ("""\
A tally has a count (number).
A tally can be big.
A tally lives on the server.
There is a tally called Log whose count is 0.
There is a tally called Alt whose count is 0.
Keep each tally big when its count is more than 1.
To bump a given (number) with a gap (time):
  On the customer device:
    Try up to 2 times:
      On the server:
        Add the given to Log's count.
      Wait the gap.
      On the server:
        Add 1 to Alt's count.
    If that fails because of a network outage:
      Say "lost".
Whichever finishes first:
  Bump 2 with 5 seconds.
  Bump 1 with 1 second.
Say "{Log's count} {Alt's count} {the number of tallies that are big}".
Wait 6 seconds.
Say "{Log's count} {Alt's count} {the number of tallies that are not big}".
""", """\
3 1 1
3 1 1
"""),
    "undo clashes with what another did meanwhile": ("""\
A shelf has a stock (number), a tag (text) and some books (list of text).
A shelf can be open.
There is a shelf called Top whose stock is 0 and whose tag is "x".
Let sold be 0.
To show:
  Say "{Top's stock} {Top's tag} {whether Top is open} {sold} {the number of items in Top's books}".
Do as a step called "one":
  Add 5 to Top's stock.
Do as a step called "two":
  Set Top's tag to "y".
Do as a step called "three":
  Now Top is open.
Do as a step called "four":
  Add 2 to sold.
Do as a step called "five":
  Add "b" to Top's books.
Meanwhile:
  Wait 1 second.
  Add 1 to Top's stock.
  Wait 2 seconds.
  Set Top's tag to "z".
  Wait 2 seconds.
  Now Top is not open.
  Wait 2 seconds.
  Add 1 to sold.
  Wait 2 seconds.
  Add "c" to Top's books.
Try:
  Undo the step called "one".
  Wait 2 seconds.
If that fails:
  Say the problem.
Show.
Try:
  Undo the step called "two".
  Wait 2 seconds.
If that fails:
  Say the problem.
Show.
Try:
  Undo the step called "three".
  Wait 2 seconds.
If that fails:
  Say the problem.
Show.
Try:
  Undo the step called "four".
  Wait 2 seconds.
If that fails:
  Say the problem.
Show.
Try:
  Undo the step called "five".
  Wait 2 seconds.
If that fails:
  Say the problem.
Show.
""", """\
This "Try" could clash over "stock": something else changed it while the "Try" waited, and the two changes can't both be kept.
6 y yes 2 1
This "Try" could clash over "tag": something else changed it while the "Try" waited, and the two changes can't both be kept.
6 z yes 2 1
This "Try" could clash over "open": something else changed it while the "Try" waited, and the two changes can't both be kept.
6 z no 2 1
This "Try" could clash over "sold": something else changed it while the "Try" waited, and the two changes can't both be kept.
6 z no 3 1
This "Try" could clash over "books": something else changed it while the "Try" waited, and the two changes can't both be kept.
6 z no 3 2
"""),
    "undo in an inner try given up": ("""\
A shelf has a stock (number).
There is a shelf called Top whose stock is 0.
Do as a step called "one":
  Add 5 to Top's stock.
Meanwhile:
  Wait 1 second.
  Add 1 to Top's stock.
Try:
  Try:
    Undo the step called "one".
    Fail because "in".
  If that fails:
    Add 10 to Top's stock.
  Wait 2 seconds.
  Say Top's stock.
If that fails:
  Say the problem.
Say Top's stock.
""", """\
16
16
"""),
    "undo with nothing in the way": ("""\
A shelf has a stock (number) and a room (number).
There is a shelf called Top whose stock is 0 and whose room is 1.
Do as a step called "one":
  Add 5 to Top's stock.
Meanwhile:
  Wait 1 second.
  Add 1 to Top's room.
Try:
  Try:
    Undo the step called "one".
    Wait 2 seconds.
  If that fails:
    Say "never".
  Add 3 to Top's stock.
  Wait 1 second.
If that fails:
  Say the problem.
Say "{Top's stock} {Top's room}".
""", """\
3 2
"""),
    "undo beside a kept total others move": ("""\
A shelf has a stock (number).
A shop has a sum (number) and a moves (number).
There is a shelf called Top whose stock is 0.
There is a shelf called Low whose stock is 0.
There is a shop called Main whose sum is 0 and whose moves is 0.
Keep each shop's sum as the total stock of all shelfs.
Do as a step called "one":
  Add 5 to Top's stock.
Meanwhile:
  Wait 1 second.
  Add 1 to Low's stock.
Try:
  Undo the step called "one".
  Wait 2 seconds.
If that fails:
  Say the problem.
Wait 1 second.
Say "{Top's stock} {Main's sum} {Main's moves}".
""", """\
0 1 0
"""),
    "a quick inner try given up, then others add": ("""\
A shelf has some books (list of text) and a stock (number).
There is a shelf called Top whose stock is 0.
Let dash be "-".
Meanwhile:
  Wait 1 second.
  Add "o" to Top's books.
  Add 1 to Top's stock.
Try:
  Add "a" to Top's books.
  Add 10 to Top's stock.
  Try:
    Add "bad" to Top's books.
    Add 100 to Top's stock.
    Fail because "in".
  If that fails:
    Add "b" to Top's books.
    Add 20 to Top's stock.
  Wait 2 seconds.
If that fails:
  Say the problem.
Say "{Top's books joined with dash} {Top's stock}".
""", """\
o-a-b 31
"""),
    "other shapes of a dropped quick try": ("""\
A shelf has some books (set of text), a map1 (map from text to number) and a row (list of numbers).
There is a shelf called Top.
Let spare be an empty list of numbers.
Meanwhile:
  Wait 1 second.
  Add "o" to Top's books.
  Set the entry for "o" in Top's map1 to 1.
  Add 1 to Top's row.
  Add 1 to spare.
Try:
  Add "a" to Top's books.
  Set the entry for "a" in Top's map1 to 2.
  Try:
    Add "bad" to Top's books.
    Set the entry for "bad" in Top's map1 to 3.
    Add 3 to Top's row.
    Add 3 to spare.
    Fail because "in".
  If that fails:
    Add 5 to Top's row.
    Add 5 to spare.
  Suppose:
    Add 9 to Top's row.
    Add 9 to spare.
    Say "{the number of items in Top's row}".
  Wait 2 seconds.
If that fails:
  Say the problem.
Say "{the number of items in Top's books} {the number of entries in Top's map1} {the total of Top's row} {the total of spare}".
""", """\
2
2 2 6 6
"""),
    "together as one change inside a held try": ("""\
A shelf has some books (list of text) and a stock (number).
There is a shelf called Top whose stock is 0.
Let dash be "-".
Meanwhile:
  Wait 1 second.
  Add "o" to Top's books.
Try:
  Try:
    Together as one change:
      Add "x" to Top's books.
      Add 1 to Top's stock.
      Fail because "in".
  If that fails:
    Add "y" to Top's books.
  Together as one change:
    Add "z" to Top's books.
  Wait 2 seconds.
If that fails:
  Say the problem.
Say "{Top's books joined with dash} {Top's stock}".
""", """\
o-y-z 0
"""),
    "numbers after dropped inner trys, built too": ("""\
A shelf has a stock (number).
There is a shelf called Top whose stock is 0.
Let total be 0.
To bump a given (number):
  Try:
    Add the given to Top's stock.
    Try:
      Add 1,000 to Top's stock.
      Add 1,000 to total.
      Fail because "deep".
    If that fails:
      Add 5 to Top's stock.
      Add 5 to total.
    If the given is more than 50, fail because "big".
  If that fails:
    Add 1 to total.
Meanwhile:
  Repeat 4 times:
    Wait 1 second.
    Add 100 to Top's stock.
    Add 100 to total.
Try:
  Bump 10.
  Bump 60.
  Wait 2 seconds.
  Bump 20.
  Bump 70.
  Try:
    Bump 30.
    Wait 1 second.
    Bump 80.
    Fail because "x".
  If that fails:
    Add 2 to Top's stock.
  Say "{Top's stock} {total}".
  Wait 1 second.
If that fails:
  Say the problem.
Wait 3 seconds.
Say "{Top's stock} {total}".
""", """\
242 212
442 412
"""),
}


class Mixed(unittest.TestCase):
    def check(self, change):
        for name, (source, expected) in PROGRAMS.items():
            with self.subTest(program=name):
                said = []
                compile_source(change(source)).run(out=said.append, simulated=True, seed=1)
                self.assertEqual(said, expected.splitlines())

    def test_each_program(self):
        self.check(lambda source: re.sub(r"(?m)^ *@(wait|strand)\n", "", source))

    def test_each_program_with_waits_and_a_strand_beside_it(self):
        self.check(lambda source: re.sub(r"(?m)^( *)@wait\n", r"\1Wait 1 second.\n", source).replace("@strand\n", BESIDE))


if __name__ == "__main__":
    unittest.main()
