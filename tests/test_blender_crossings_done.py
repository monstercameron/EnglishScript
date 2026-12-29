"""What a crossing has done at another place stays done, once, whatever fails around it or inside it."""

import unittest

from englishscript.compiler import compile_source

PROGRAMS = {
    "nested Trys": ("""\
A dog has a walks (number).
A dog lives on the server.
There is a dog called Rex whose walks is 0.
To go:
  On the customer device:
    Try:
      On the server:
        Add 1 to Rex's walks.
        Try:
          Add 5 to Rex's walks.
          Try:
            Add 50 to Rex's walks.
            Fail because "deep".
          If that fails:
            Say "deep {Rex's walks}".
          Add 7 to Rex's walks.
          Fail because "x".
        If that fails:
          Say "in {Rex's walks}".
        Add 10 to Rex's walks.
    If that fails because of a network outage:
      Say "offline".
Go.
Say Rex's walks.
Go.
Say Rex's walks.
Go.
Say Rex's walks.
""", """\
deep 6
in 1
11
deep 17
in 12
22
deep 28
in 23
33
"""),
    "two crossings in one Try": ("""\
A dog has a walks (number).
A dog lives on the server.
There is a dog called Rex whose walks is 0.
To go for a limit (number):
  On the customer device:
    Try:
      On the server:
        Add 1 to Rex's walks.
        If Rex's walks is more than the limit, fail because "body".
      On the server:
        Add 10 to Rex's walks.
        Try:
          Fail because "x".
        If that fails:
          Add 100 to Rex's walks.
        If Rex's walks is more than the limit + 50, fail because "second".
      Fail because "after".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
  Say Rex's walks.
Go for 1,000.
Go for 1,000.
Go for 10.
Go for 230.
""", """\
after
111
after
222
body
222
second
223
"""),
    "a place that asks another": ("""\
A dog has a walks (number).
A dog lives on the server.
A bank has a sum (number).
A bank lives on the payment service.
There is a dog called Rex whose walks is 0.
There is a bank called Main whose sum is 0.
To go for a limit (number):
  On the customer device:
    Try:
      On the server:
        Add 1 to Rex's walks.
        Try:
          Add 5 to Rex's walks.
          On the payment service:
            Add 1 to Main's sum.
            Try:
              Add 9 to Main's sum.
              Fail because "p".
            If that fails:
              Add 100 to Main's sum.
          Fail because "x".
        If that fails because of a network outage:
          Say "out".
        If that fails:
          Add 10 to Rex's walks.
        If Rex's walks is more than the limit, fail because "body".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
  Say "{Rex's walks} {Main's sum}".
Go for 1,000.
Go for 1,000.
Go for 5.
Go for 1,000.
""", """\
11 101
22 202
body
22 303
33 404
"""),
    "nested Trys beside a strand": ("""\
A dog has a walks (number).
A dog lives on the server.
There is a dog called Rex whose walks is 0.
Let the beats be 0.
Meanwhile:
  Repeat 3 times:
    Wait for 1 second.
    Add 1 to the beats.
To go:
  On the customer device:
    Try:
      On the server:
        Add 1 to Rex's walks.
        Try:
          Add 5 to Rex's walks.
          Try:
            Add 50 to Rex's walks.
            Fail because "deep".
          If that fails:
            Say "deep {Rex's walks}".
          Add 7 to Rex's walks.
          Fail because "x".
        If that fails:
          Say "in {Rex's walks}".
        Add 10 to Rex's walks.
    If that fails because of a network outage:
      Say "offline".
Go.
Say Rex's walks.
Go.
Say Rex's walks.
Go.
Say Rex's walks.
""", """\
deep 6
in 1
11
deep 17
in 12
22
deep 28
in 23
33
"""),
    "two crossings beside a strand": ("""\
A dog has a walks (number).
A dog lives on the server.
There is a dog called Rex whose walks is 0.
Let the beats be 0.
Meanwhile:
  Repeat 3 times:
    Wait for 1 second.
    Add 1 to the beats.
To go for a limit (number):
  On the customer device:
    Try:
      On the server:
        Add 1 to Rex's walks.
        If Rex's walks is more than the limit, fail because "body".
      On the server:
        Add 10 to Rex's walks.
        Try:
          Fail because "x".
        If that fails:
          Add 100 to Rex's walks.
        If Rex's walks is more than the limit + 50, fail because "second".
      Fail because "after".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
  Say Rex's walks.
Go for 1,000.
Go for 1,000.
Go for 10.
Go for 230.
""", """\
after
111
after
222
body
222
second
223
"""),
    "a place that asks another beside a strand": ("""\
A dog has a walks (number).
A dog lives on the server.
A bank has a sum (number).
A bank lives on the payment service.
There is a dog called Rex whose walks is 0.
There is a bank called Main whose sum is 0.
Let the beats be 0.
Meanwhile:
  Repeat 3 times:
    Wait for 1 second.
    Add 1 to the beats.
To go for a limit (number):
  On the customer device:
    Try:
      On the server:
        Add 1 to Rex's walks.
        Try:
          Add 5 to Rex's walks.
          On the payment service:
            Add 1 to Main's sum.
            Try:
              Add 9 to Main's sum.
              Fail because "p".
            If that fails:
              Add 100 to Main's sum.
          Fail because "x".
        If that fails because of a network outage:
          Say "out".
        If that fails:
          Add 10 to Rex's walks.
        If Rex's walks is more than the limit, fail because "body".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
  Say "{Rex's walks} {Main's sum}".
Go for 1,000.
Go for 1,000.
Go for 5.
Go for 1,000.
""", """\
11 101
22 202
body
22 303
33 404
"""),
    "a place that comes back to itself": ("""\
A dog has a walks (number) and a runs (number).
A dog lives on the server.
There is a dog called Rex whose walks is 0 and whose runs is 0.
To go:
  On the customer device:
    Try:
      On the server:
        Add 5 to Rex's walks.
        Add 5 to Rex's runs.
        On the customer device:
          Try:
            On the server:
              Add 1 to Rex's walks.
              Set Rex's runs to 3.
          If that fails because of a network outage:
            Say "out".
        Fail because "x".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
  Say "{Rex's walks} {Rex's runs}".
Go.
""", """\
x
1 3
"""),
    "rules and things made there": ("""\
A dog has a walks (number).
No two dogs may have the same walks.
A dog's walks may never decrease.
A dog can be fed.
A dog lives on the server.
There is a dog called Rex whose walks is 0.
There is a dog called Fay whose walks is 50.
Let the beats be 0.
To go for an amount (number):
  On the customer device:
    Try:
      On the server:
        Add the amount to Rex's walks.
        Now Rex is fed.
        Let the pup be a new dog whose walks is 1,000 + the amount.
      Add 1 to the beats.
      Fail because "after".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
  Say "{Rex's walks} {whether Rex is fed} {the number of dogs} {the beats}".
Go for 5.
Go for 7.
Go for -3.
Go for 38.
""", """\
after
5 yes 3 0
after
12 yes 4 0
That would break a rule: "A dog's walks may never decrease."
12 yes 4 0
This breaks "No two dogs may have the same walks": Fay already has walks 50.
12 yes 4 0
"""),
    "a strand that changes the same thing": ("""\
A dog has a walks (number).
A dog lives on the server.
There is a dog called Rex whose walks is 0.
Meanwhile:
  Repeat 4 times:
    Wait for 1 second.
    Add 100 to Rex's walks.
To go:
  On the customer device:
    Try:
      On the server:
        Add 1 to Rex's walks.
        Try:
          Add 5 to Rex's walks.
          If Rex's walks is 0:
            Wait for 1 second.
          Fail because "early".
        If that fails:
          Add 10 to Rex's walks.
        Wait for 1.5 seconds.
        Add 1,000 to Rex's walks.
      Wait for 1 second.
      Fail because "after".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
  Say Rex's walks.
Go.
Wait for 3 seconds.
Say Rex's walks.
""", """\
after
1,211
1,411
"""),
    "rules and things made there beside a strand": ("""\
A dog has a walks (number).
No two dogs may have the same walks.
A dog's walks may never decrease.
A dog can be fed.
A dog lives on the server.
There is a dog called Rex whose walks is 0.
There is a dog called Fay whose walks is 50.
Let the beats be 0.
Meanwhile:
  Wait for 9 seconds.
To go for an amount (number):
  On the customer device:
    Try:
      On the server:
        Add the amount to Rex's walks.
        Now Rex is fed.
        Let the pup be a new dog whose walks is 1,000 + the amount.
      Add 1 to the beats.
      Fail because "after".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
  Say "{Rex's walks} {whether Rex is fed} {the number of dogs} {the beats}".
Go for 5.
Go for 7.
Go for -3.
Go for 38.
""", """\
after
5 yes 3 0
after
12 yes 4 0
That would break a rule: "A dog's walks may never decrease."
12 yes 4 0
This breaks "No two dogs may have the same walks": Fay already has walks 50.
12 yes 4 0
"""),
    "a place that comes back to itself beside a strand": ("""\
A dog has a walks (number) and a runs (number).
A dog lives on the server.
There is a dog called Rex whose walks is 0 and whose runs is 0.
Meanwhile:
  Wait for 9 seconds.
To go:
  On the customer device:
    Try:
      On the server:
        Add 5 to Rex's walks.
        Add 5 to Rex's runs.
        On the customer device:
          Try:
            On the server:
              Add 1 to Rex's walks.
              Set Rex's runs to 3.
          If that fails because of a network outage:
            Say "out".
        Fail because "x".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
  Say "{Rex's walks} {Rex's runs}".
Go.
""", """\
x
1 3
"""),
    "kept values, a race and a reaction": ("""\
A dog has a walks (number) and a twice (number).
Keep each dog's twice as its walks * 2.
A dog lives on the server.
There is a dog called Rex whose walks is 0 and whose twice is 0.
Let the seen be 0.
Whenever a dog's walks changes:
  Add 1 to the seen.
Meanwhile:
  Wait for 1 second.
  Say "other {Rex's walks} {Rex's twice}".
To go for a pause (number):
  On the customer device:
    Try:
      On the server:
        Add 1 to Rex's walks.
      Wait for the pause * 1 second.
      Fail because "after".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Go for 2.
Say "{Rex's walks} {Rex's twice}".
Whichever succeeds first:
  Go for 5.
  Wait for 1 second.
Say "{Rex's walks} {Rex's twice}".
""", """\
other 1 2
after
1 2
2 4
"""),
    "a retry": ("""\
A dog has a walks (number).
A dog lives on the server.
There is a dog called Rex whose walks is 0.
Let the tries be 0.
To go:
  On the customer device:
    Try up to 3 times:
      On the server:
        Add 1 to Rex's walks.
      Fail because "again".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Go.
Say Rex's walks.
Go.
Say Rex's walks.
""", """\
again
1
again
2
"""),
    "three strands at one place": ("""\
A dog has a walks (number).
A dog lives on the server.
There is a dog called Rex whose walks is 0.
To go by a step size (number):
  On the customer device:
    Try:
      On the server:
        Add the step size to Rex's walks.
        Wait for 1 second.
        Add the step size to Rex's walks.
        If the step size is 100, fail because "body".
      On the server:
        Add 1 to Rex's walks.
      Fail because "after".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
At the same time:
  Go by 10.
  Go by 100.
  Go by 1,000.
Say Rex's walks.
""", """\
body
after
after
2,022
"""),
    "a failure between two crossings": ("""\
A dog has a walks (number).
A dog lives on the server.
There is a dog called Rex whose walks is 0.
To go:
  On the customer device:
    Try:
      Try:
        On the server:
          Set Rex's walks to 5.
        Fail because "in".
      If that fails because of a network outage:
        Say "offline".
      On the server:
        Add 1 to Rex's walks.
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Go.
Say Rex's walks.
Meanwhile:
  Wait for 1 second.
Go.
Say Rex's walks.
""", """\
in
5
in
5
"""),
    "a retry beside a strand": ("""\
A dog has a walks (number).
A dog lives on the server.
There is a dog called Rex whose walks is 0.
Let the tries be 0.
To go:
  On the customer device:
    Try up to 3 times:
      On the server:
        Add 1 to Rex's walks.
      Fail because "again".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Meanwhile:
  Wait for 9 seconds.
Go.
Say Rex's walks.
Go.
Say Rex's walks.
""", """\
again
1
again
2
"""),
    "a list in two crossings": ("""\
A dog has a toys (list of text).
A dog lives on the server.
There is a dog called Rex.
Let the beats be 0.
Meanwhile:
  Repeat 3 times:
    Wait for 1 second.
    Add 1 to the beats.
To go for a word (text):
  On the customer device:
    Try:
      On the server:
        Add the word to Rex's toys.
        Try:
          Add "bad" to Rex's toys.
          Fail because "x".
        If that fails:
          Add "sorry" to Rex's toys.
      On the server:
        Add "two" to Rex's toys.
      Fail because "after".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
  Say Rex's toys joined with "-".
Go for "a".
Go for "b".
""", """\
after
a-sorry-two
after
a-sorry-two-b-sorry-two
"""),
    "a list with no strand": ("""\
A dog has a toys (list of text).
A dog lives on the server.
There is a dog called Rex whose toys is a list of "a", "b".
To go:
  On the customer device:
    Try:
      On the server:
        Remove "a" from Rex's toys.
        Add "c" to Rex's toys.
      Fail because "after".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
  Say Rex's toys joined with "-".
Go.
Go.
""", """\
after
b-c
after
b-c-c
"""),
    "a list the Try also adds to, dropped": ("""\
A dog has a toys (list of text).
A dog lives on the server.
A bank has a sum (number).
A bank lives on the payment service.
There is a dog called Rex whose toys is a list of "a", "b".
There is a bank called Main whose sum is 0.
To meddle:
  Wait for 1 second.
  Add "other" to Rex's toys.
To work:
  On the server:
    Try:
      Add "own" to Rex's toys.
      On the payment service:
        Add 1 to Main's sum.
        On the server:
          Add "there" to Rex's toys.
      Say Rex's toys joined with "-".
      Wait for 2 seconds.
      Say Rex's toys joined with "-".
      Fail because "late".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Meanwhile:
  Meddle.
Work.
Say Rex's toys joined with "-".
""", """\
a-b-there-own
a-b-there-other-own
late
a-b-there-other
"""),
    "a list the Try also adds to, kept": ("""\
A dog has a toys (list of text).
A dog lives on the server.
A bank has a sum (number).
A bank lives on the payment service.
There is a dog called Rex whose toys is a list of "a", "b".
There is a bank called Main whose sum is 0.
To meddle:
  Wait for 1 second.
  Add "other" to Rex's toys.
To work:
  On the server:
    Try:
      Add "own" to Rex's toys.
      On the payment service:
        Add 1 to Main's sum.
        On the server:
          Add "there" to Rex's toys.
      Say Rex's toys joined with "-".
      Wait for 2 seconds.
      Say Rex's toys joined with "-".
      Say "ok".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Meanwhile:
  Meddle.
Work.
Say Rex's toys joined with "-".
""", """\
a-b-there-own
a-b-there-other-own
ok
a-b-there-other-own
"""),
    "an item set twice, dropped": ("""\
A dog has a toys (list of text).
A dog lives on the server.
A bank has a sum (number).
A bank lives on the payment service.
There is a dog called Rex whose toys is a list of "a", "b".
There is a bank called Main whose sum is 0.
To meddle:
  Wait for 1 second.
  Add "other" to Rex's toys.
To work:
  On the server:
    Try:
      Set item 1 of Rex's toys to "own".
      On the payment service:
        Add 1 to Main's sum.
        On the server:
          Set item 1 of Rex's toys to "there".
      Say Rex's toys joined with "-".
      Wait for 2 seconds.
      Say Rex's toys joined with "-".
      Fail because "late".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Meanwhile:
  Meddle.
Work.
Say Rex's toys joined with "-".
""", """\
there-b
there-b-other
late
there-b-other
"""),
    "an item set twice, kept": ("""\
A dog has a toys (list of text).
A dog lives on the server.
A bank has a sum (number).
A bank lives on the payment service.
There is a dog called Rex whose toys is a list of "a", "b".
There is a bank called Main whose sum is 0.
To meddle:
  Wait for 1 second.
  Add "other" to Rex's toys.
To work:
  On the server:
    Try:
      Set item 1 of Rex's toys to "own".
      On the payment service:
        Add 1 to Main's sum.
        On the server:
          Set item 1 of Rex's toys to "there".
      Say Rex's toys joined with "-".
      Wait for 2 seconds.
      Say Rex's toys joined with "-".
      Say "ok".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Meanwhile:
  Meddle.
Work.
Say Rex's toys joined with "-".
""", """\
there-b
there-b-other
ok
there-b-other
"""),
    "a held item taken away again": ("""\
A dog has a toys (list of text).
A dog lives on the server.
A bank has a sum (number).
A bank lives on the payment service.
There is a dog called Rex whose toys is a list of "a", "b".
There is a bank called Main whose sum is 0.
To meddle:
  Wait for 1 second.
  Add "other" to Rex's toys.
To work:
  On the server:
    Try:
      Add "own" to Rex's toys.
      On the payment service:
        Add 1 to Main's sum.
        On the server:
          Remove the last item from Rex's toys.
      Say Rex's toys joined with "-".
      Wait for 2 seconds.
      Say Rex's toys joined with "-".
      Say "ok".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Meanwhile:
  Meddle.
Work.
Say Rex's toys joined with "-".
""", """\
This "Try" could clash over "toys": what was done to it at another place builds on a change that isn't kept yet, or that something else has changed since.
a-b
"""),
    "a held removal": ("""\
A dog has a toys (list of text).
A dog lives on the server.
A bank has a sum (number).
A bank lives on the payment service.
There is a dog called Rex whose toys is a list of "a", "b".
There is a bank called Main whose sum is 0.
To meddle:
  Wait for 1 second.
  Add "other" to Rex's toys.
To work:
  On the server:
    Try:
      Remove "a" from Rex's toys.
      On the payment service:
        Add 1 to Main's sum.
        On the server:
          Add "there" to Rex's toys.
      Say Rex's toys joined with "-".
      Wait for 2 seconds.
      Say Rex's toys joined with "-".
      Fail because "late".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Meanwhile:
  Meddle.
Work.
Say Rex's toys joined with "-".
""", """\
b-there
b-there-other
late
a-b-there-other
"""),
    "a list set after a held add": ("""\
A dog has a toys (list of text).
A dog lives on the server.
A bank has a sum (number).
A bank lives on the payment service.
There is a dog called Rex whose toys is a list of "a", "b".
There is a bank called Main whose sum is 0.
To meddle:
  Wait for 1 second.
  Add "other" to Rex's toys.
To work:
  On the server:
    Try:
      Add "own" to Rex's toys.
      On the payment service:
        Add 1 to Main's sum.
        On the server:
          Set Rex's toys to a list of "z".
      Say Rex's toys joined with "-".
      Wait for 2 seconds.
      Say Rex's toys joined with "-".
      Say "ok".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Meanwhile:
  Meddle.
Work.
Say Rex's toys joined with "-".
""", """\
z
z-other
ok
z-other
"""),
    "a held amount taken back": ("""\
A dog has a walks (number).
A dog lives on the server.
A bank has a sum (number).
A bank lives on the payment service.
There is a dog called Rex whose walks is 10.
There is a bank called Main whose sum is 0.
To meddle:
  Wait for 1 second.
  Add 100 to Rex's walks.
To work:
  On the server:
    Try:
      Add 1 to Rex's walks.
      On the payment service:
        Add 1 to Main's sum.
        On the server:
          Subtract 1 from Rex's walks.
      Say Rex's walks.
      Wait for 2 seconds.
      Say Rex's walks.
      Say "ok".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Meanwhile:
  Meddle.
Work.
Say Rex's walks.
""", """\
10
110
ok
110
"""),
    "a held value set back": ("""\
A dog has a walks (number).
A dog lives on the server.
A bank has a sum (number).
A bank lives on the payment service.
There is a dog called Rex whose walks is 10.
There is a bank called Main whose sum is 0.
To meddle:
  Wait for 1 second.
  Add 100 to Rex's walks.
To work:
  On the server:
    Try:
      Set Rex's walks to 3.
      On the payment service:
        Add 1 to Main's sum.
        On the server:
          Set Rex's walks to 10.
      Say Rex's walks.
      Wait for 2 seconds.
      Say Rex's walks.
      Say "ok".
    If that fails because of a network outage:
      Say "offline".
    If that fails:
      Say the problem.
Meanwhile:
  Meddle.
Work.
Say Rex's walks.
""", """\
10
110
ok
110
"""),
}


class CrossingsDone(unittest.TestCase):
    def test_each_program(self):
        for name, (source, expected) in PROGRAMS.items():
            with self.subTest(program=name):
                said = []
                compile_source(source).run(out=lambda text: said.append(str(text)), simulated=True, seed=1)
                self.assertEqual(said, expected.splitlines())


if __name__ == "__main__":
    unittest.main()
