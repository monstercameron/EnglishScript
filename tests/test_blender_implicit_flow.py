import unittest

from englishscript import EnglishError, compile_source

PATIENT = '''A patient has a private illness (text).
There is a patient called Ann whose illness is "flu".
'''
DRUG = '''A drug has a dose (number) and a private ceiling (number).
There is a drug called D whose dose is 1 and whose ceiling is 3.
'''
CEILING = "A drug's dose is never more than its ceiling.\n"
SAFE = '''A safe has a private cash (number).
There is a safe called S whose cash is 1.
A safe's cash is never less than 0.
'''
BOXES = '''A box has a private code (number) and a size (number).
There is a box called B whose code is 1 and whose size is 1.
There is a box called C whose code is 2 and whose size is 1.
'''
ASK = 'Ask the model "{x}" and let r (text) be the reply.\n'
X = 'Let x be "no".\n'
FLU = 'If Ann\'s illness is "flu":\n'
REFUSED = 'If that fails:\n  Set x to "refused".\n'


class ImplicitFlowTests(unittest.TestCase):
    def refused(self, source, *words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "privacy", caught.exception.message)
        for word in words:
            self.assertIn(word, caught.exception.message)

    def said(self, source):
        out = []
        compile_source(source).run(out=out.append)
        return out

    def test_keeping_an_adjective_from_private_data_is_refused(self):
        self.refused(PATIENT + 'A patient can be flagged.\nKeep each patient flagged when its illness is "flu".\n',
                     'cannot keep "flagged"')
        self.refused(PATIENT + 'A patient can be flagged.\nKeep Ann flagged unless Ann\'s illness is "flu".\n',
                     'cannot keep "flagged"')

    def test_keeping_an_adjective_from_public_data_still_works(self):
        source = ('A patient has an age (number).\nA patient can be flagged.\nThere is a patient called Ann whose age is 9.\n'
                  'Keep each patient flagged when its age is more than 5.\nIf Ann is flagged:\n  Say "yes".\n')
        self.assertEqual(self.said(source), ["yes"])

    def test_a_reaction_to_a_private_change_runs_under_a_private_condition(self):
        self.refused(PATIENT + X + "Whenever a patient's illness changes:\n  Set x to \"yes\".\n" + ASK, "private check")
        self.refused(PATIENT + X + "Whenever Ann's illness changes:\n  Set x to \"yes\".\n" + ASK, "private check")
        self.refused(PATIENT + "Whenever a patient's illness changes:\n"
                     '  Ask the model "changed" and let r (text) be the reply.\n', "Sending to a model")
        self.refused(PATIENT + X + 'To note:\n  Set x to "yes".\nWhenever a patient\'s illness changes:\n  Note.\n',
                     'Calling "note"')

    def test_a_reaction_to_a_private_adjective_runs_under_a_private_condition(self):
        sick = PATIENT + 'A patient is sick when its illness is "flu".\n' + X
        for trigger in ("sick", "not sick"):
            with self.subTest(trigger):
                self.refused(sick + f'Whenever a patient becomes {trigger}:\n  Set x to "yes".\n', "private check")

    def test_a_private_reaction_may_change_private_and_say(self):
        source = (PATIENT + "A tally has a private count (number).\nThere is a tally called T whose count is 0.\n"
                  "Whenever a patient's illness changes:\n  Add 1 to T's count.\n  Say \"changed\".\n"
                  "Set Ann's illness to \"gout\".\n")
        self.assertEqual(self.said(source), ["changed"])

    def test_a_try_that_can_break_a_private_rule_may_not_change_public_state(self):
        direct = DRUG + CEILING + X + "Try:\n  Set D's dose to 5.\n" + REFUSED + ASK
        self.refused(direct, "Try on line 5", "private rule on line 3")
        self.refused(DRUG + CEILING + "Try:\n  Set D's dose to 5.\nIf that fails:\n  Say \"no\".\n",
                     "Changing a drug's dose")

    def test_the_private_rule_is_found_through_verbs_and_when_stated_later(self):
        verb = "To dose:\n  Set D's dose to 5.\n"
        attempt = "Try:\n  Dose.\n" + REFUSED
        self.refused(DRUG + CEILING + X + verb + attempt + ASK, 'Changing "x"')
        self.refused(DRUG + X + verb + attempt + CEILING + ASK, 'Changing "x"')
        self.refused(DRUG + CEILING + verb + 'Try:\n  Dose.\nIf that fails:\n  Say "no".\n', "changes public state")

    def test_other_blocks_inside_the_try_do_not_hide_the_private_rule(self):
        for opening in ("Together as one change:", "Suppose:", 'Do as a step called "s":'):
            with self.subTest(opening):
                self.refused(DRUG + CEILING + X + f"Try:\n  {opening}\n    Set D's dose to 5.\n" + REFUSED + ASK,
                             "private rule")

    def test_a_private_rule_on_private_state_only_still_works_in_a_try(self):
        source = SAFE + 'Try:\n  Subtract 5 from S\'s cash.\nIf that fails:\n  Say "not enough".\nSay "done".\n'
        self.assertEqual(self.said(source), ["not enough", "done"])

    def test_a_try_that_cannot_break_the_private_rule_is_unaffected(self):
        source = SAFE + X + 'Try:\n  Set x to "yes".\nIf that fails:\n  Set x to "maybe".\nSay x.\n'
        self.assertEqual(self.said(source), ["yes"])

    def test_uniqueness_of_a_private_property_is_private(self):
        unique = "No two boxes may have the same code.\n" + X
        self.refused(BOXES + unique + "Try:\n  There is a new box whose code is 1 and whose size is 1.\n"
                     + REFUSED + ASK, "Creating a box")
        self.refused(BOXES + unique + "Try:\n  Set C's code to 1.\n  Set x to \"free\".\n" + REFUSED, 'Changing "x"')

    def test_uniqueness_of_a_public_property_stays_public(self):
        source = (BOXES.replace("whose code is 2 and whose size is 1", "whose code is 2 and whose size is 2")
                  + "No two boxes may have the same size.\n" + X
                  + "Try:\n  There is a new box whose code is 3 and whose size is 1.\n" + REFUSED + "Say x.\n")
        self.assertEqual(self.said(source), ["refused"])

    def test_a_change_that_is_rolled_back_by_an_operation_on_private_data_is_refused(self):
        secret = ('A patient has a private secret (number).\nThere is a patient called Ann whose secret is 0.\n' + X)
        attempt = 'Try:\n  Set x to "yes".\n  FAILS\nIf that fails:\n  Say "bad".\n' + ASK
        self.refused(secret + attempt.replace("FAILS", "Let y be 1 / Ann's secret."), "used on line 6")
        self.refused(secret + "To share:\n  Let y be 1 / Ann's secret.\n" + attempt.replace("FAILS", "Share."),
                     'private data that "share" uses')
        by_argument = "To share a divisor (number):\n  Let y be 1 / the divisor.\n"
        self.refused(secret + by_argument + attempt.replace("FAILS", "Share Ann's secret."), 'Changing "x"')

    def test_comparing_which_thing_it_is_does_not_read_its_private_properties(self):
        source = ('A client has a title (text) and a private card (number).\n'
                  'A ticket has a sender (client), a buyer (client) and a claim (text).\n'
                  'There is a client called Cara whose title is "Cara" and whose card is 0.\n'
                  'There is a ticket called T whose sender is Cara and whose buyer is Cara and whose claim is "no".\n'
                  "To read:\n  If T's buyer is T's sender:\n    Set T's claim to \"yes\".\n"
                  'Try:\n  Read.\nIf that fails:\n  Say "bad".\nSay T\'s claim.\n')
        self.assertEqual(self.said(source), ["yes"])

    def test_a_private_property_that_is_read_still_counts(self):
        source = ('A client has a title (text) and a private card (number).\n'
                  'There is a client called Cara whose title is "Cara" and whose card is 0.\n' + X
                  + "To read:\n  Let y be 1 / Cara's card.\n"
                  + 'Try:\n  Set x to "yes".\n  Read.\nIf that fails:\n  Say "bad".\n' + ASK)
        self.refused(source, 'private data that "read" uses')

    def test_a_list_filtered_by_a_private_property_stays_private(self):
        source = (PATIENT + X + 'Try:\n  Set x to "yes".\n'
                  "  Let ill be all patients where the patient's illness is \"gout\".\n"
                  '  Let y be 1 / the number of items in ill.\nIf that fails:\n  Say "bad".\n' + ASK)
        self.refused(source, "patient's private illness")

    def test_a_policy_that_follows_another_keeps_the_private_mark(self):
        visitor = ('Use structured English.\nA visitor has a private condition (text) and an age (number).\n'
                   'There is a visitor called Kim whose condition is "flu" and whose age is 20.\n')
        private = '  If the visitor\'s condition is "flu", the answer is no.\n'
        base = "Policy for whether entry allowed of a visitor:\n{}  Normally, the answer is yes.\n"
        follows = "Policy for whether {} of a visitor follows {}, except that:\n  If the visitor's age is less than {}, the answer is no.\n"
        night = follows.format("night entry allowed", "entry allowed", 18)
        late = follows.format("late entry allowed", "night entry allowed", 30)
        ask = 'Ask the model "{{the {} of Kim}}" and let r (text) be the reply.\n'
        self.refused(visitor + base.format(private) + night + ask.format("night entry allowed"), "private condition")
        self.refused(visitor + base.format(private) + night + late + ask.format("late entry allowed"), "private condition")
        compile_source(visitor + base.format("") + night + ask.format("night entry allowed"))

    def test_a_policy_cannot_refuse_because_of_private_data(self):
        visitor = ('Use structured English.\nA visitor has a private condition (text) and an age (number).\n'
                   'There is a visitor called Kim whose condition is "flu" and whose age is 20.\n')
        policy = ('Policy for whether entry allowed of a visitor:\n  Refuse when {} because "Unwell".\n'
                  "  Normally, the answer is yes.\n")
        use = 'Try:\n  Let ok be the entry allowed of Kim.\nIf that fails:\n  Say "{the problem}".\n'
        self.refused(visitor + policy.format('the visitor\'s condition is "flu"') + use, "private check")
        self.assertEqual(self.said(visitor + policy.format("the visitor's age is more than 10") + use), ["Unwell."])
        word = ('Policy for whether accepted of a word (text):\n  Refuse when the word is "flu" because "Unwell".\n'
                "  Normally, the answer is yes.\nLet ok be the accepted of Kim's condition.\n")
        self.refused(visitor + word, 'sends "word" to a failure')

    def test_a_reaction_to_a_private_state_runs_under_a_private_condition(self):
        mood = ('A mood is one of calm or angry.\nA patient has a private mood (mood).\n'
                'There is a patient called Ann whose mood is calm.\n')
        self.refused(mood + X + "Whenever a patient's mood becomes angry:\n  Set x to \"yes\".\n", "private check")

    def test_what_look_ahead_picks_is_private_when_a_private_rule_can_refuse_an_option(self):
        search = ('Look 1 steps ahead, giving the first action (text, if any) and the outcome (number, if any):\n'
                  '  Option "small":\n    Set D\'s dose to 2.\n  Option "big":\n    Set D\'s dose to 5.\n'
                  "  Score by D's dose.\n  Search at most 120 states.\n"
                  'Ask the model "{the first action} {the outcome}" and let r (text) be the reply.\n')
        self.refused("Use structured English.\n" + DRUG + CEILING + search, 'an option of "Look ahead"')
        compile_source("Use structured English.\n" + DRUG.replace("private ceiling", "ceiling") + CEILING + search)

    def test_a_reaction_to_private_knowledge_expiring_runs_under_a_private_condition(self):
        customer = ('A customer has a private debt status (known yes or no), considered current for 30 days.\n'
                    'There is a customer called Ann whose debt status is unknown.\n')
        react = '  Set x to "yes".\nWait for 31 days.\n' + ASK
        self.refused(customer + X + "Whenever a customer's debt status is no longer current:\n" + react, "private check")
        self.refused(customer + X + "Let debt be Ann's debt status.\nWhenever debt is no longer current:\n" + react,
                     "private check")
        compile_source(customer.replace("private debt", "debt") + X
                       + "Whenever a customer's debt status is no longer current:\n" + react)

    def test_a_try_fails_on_private_data_inside_any_definition_it_uses(self):
        car = ('A car has a private gap (number) and a size (number).\n'
               'There is a car called Red whose gap is 0 and whose size is 1.\n')
        fast = "A car is fast when 10 / its gap is more than 1.\n"
        ratio = "To work out the ratio (number) of a car:\n  The answer is 10 / the car's gap.\n"
        attempt = lambda step: X + "Try:\n  " + step + "\n" + REFUSED + ASK
        for definition, step in (
                (fast, 'If Red is fast:\n    Say "fast".'),
                ("The ratio of a car is 10 / its gap.\n", "Say the ratio of Red."),
                (ratio, "Let y be the ratio of Red."),
                (fast + 'To check a car:\n  If the car is fast:\n    Say "fast".\n', "Check Red."),
                ("To check a car:\n  Say the ratio of the car.\n" + ratio, "Check Red."),
                ("Whenever a car's size changes:\n  Let y be 10 / the car's gap.\n", "Set Red's size to 2."),
        ):
            self.refused(car + definition + attempt(step), "private data")
            compile_source(car.replace("private gap", "gap") + definition + attempt(step))

    def test_a_simulation_that_divides_by_a_private_value_can_reveal_it(self):
        car = ('Use the dynamics library.\n'
               'A car has a position (approximate length), a velocity (approximate speed), '
               'a private fuel (approximate length) and a private gap (approximate length).\n'
               'Continuously for each car:\n  Its position changes at its velocity.\n'
               '  Its fuel changes at its velocity * 1 metre / its gap.\n' + X +
               'There is a car called Red whose position is 0 metres, whose velocity is 10 metres per second, '
               'whose fuel is 30 metres and whose gap is 0 metres.\n'
               'Try:\n  Simulate every car for 2 seconds with a step of 0.1 seconds.\n' + REFUSED + ASK)
        self.refused(car, "private data")

    def test_what_look_ahead_picks_is_private_when_an_option_can_fail_on_private_data(self):
        source = ('Use structured English.\nA car has a private gap (number) and a rank (number).\n'
                  'There is a car called Red whose gap is 0 and whose rank is 1.\n'
                  "To shrink a car:\n  Let y be 10 / the car's gap.\n  Set the car's rank to 2.\n"
                  'Look 1 steps ahead, giving the first action (text, if any) and the outcome (number, if any):\n'
                  '  Option "shrink":\n    Shrink Red.\n  Option "keep":\n    Set Red\'s rank to 1.\n'
                  "  Score by Red's rank.\n  Search at most 120 states.\n"
                  'Ask the model "{the first action} {the outcome}" and let r (text) be the reply.\n')
        self.refused(source, "shrink")
        compile_source(source.replace("private gap", "gap"))

    def test_changes_a_suppose_makes_do_not_show_whether_a_try_around_it_failed(self):
        head = DRUG + CEILING + X
        for block in ('  Suppose:\n    Set x to "tried".\n    Set D\'s dose to 2.\n',
                      '  Suppose, giving (text) and let z be the result:\n    Set D\'s dose to 2.\n'
                      '    The answer is "tried".\n  Say z.\n'):
            compile_source(head + "Try:\n" + block + 'If that fails:\n  Say "failed".\n' + ASK)
        self.refused(head + 'Try:\n  Suppose:\n    Set D\'s dose to 2.\n  Set x to "done".\n' + REFUSED + ASK,
                     "private rule")

    def test_a_send_before_anything_that_can_fail_in_a_try_is_allowed(self):
        head = DRUG.replace("a private ceiling (number)", "a private ceiling (number) and a private stock (number)")
        head = head.replace("ceiling is 3.", "ceiling is 3 and whose stock is 1.")
        head += "A drug's stock is never more than its ceiling.\n"
        send = 'Ask the model "hello" and let r (text) be the reply.\n'
        risky = "Set D's stock to 2.\n"
        fails = 'If that fails:\n  Say "failed".\n'
        compile_source(head + "Try:\n  " + send + "  " + risky + fails)
        for source in (
                "Try:\n  " + risky + "  " + send + fails,
                "Try up to 3 times:\n  " + send + "  " + risky + fails,
                "Try:\n  Repeat 2 times:\n    " + send + "    " + risky + fails,
                "Try:\n  " + risky + "If that fails:\n  " + send + "Try:\n  Say \"x\".\n" + fails,
                "Repeat 3 times:\n  Try:\n    " + send + "    " + risky + "  If that fails:\n    Stop repeating.\n",
                "Try:\n  Try:\n    " + send + "    " + risky + '  If that fails:\n    Say "inner".\n' + fails,
                "Try:\n  Suppose:\n    " + risky + "  " + send + fails,
        ):
            self.refused(head + source, "private")

    def test_a_model_is_not_asked_after_a_private_failure_in_a_try(self):
        head = 'A member has a private code (number).\nThere is a member called Ann whose code is 1.\n'
        ask = 'Ask the model "hello" and let r (text) be the reply.\n'
        fails = 'If that fails:\n  Say "bad".\n'
        self.refused(head + "Try:\n  Let q be 1 / Ann's code.\n  " + ask + fails, "model")
        self.refused(head + "To go with an n (number):\n  Try:\n    Ask the model \"{the n}\" and let r (text) be the reply.\n"
                     "    Let q be 1 / Ann's code.\n  If that fails:\n    Fail again.\n"
                     "Try:\n  Go with 1.\n  Go with 2.\n" + fails, "model")

    def test_a_verb_passes_on_the_private_failure_of_the_verb_it_calls(self):
        head = ('A member has a private code (number).\nThere is a member called Ann whose code is 1.\nLet score be 0.\n'
                "To check a member:\n  Let q be 1 / the member's code.\n"
                "To outer a member:\n  Check the member.\n")
        self.refused(head + "Try:\n  Outer Ann.\nIf that fails:\n  Set score to 1.\n", "check")

    def test_a_send_before_a_failure_that_leaves_the_try_is_refused(self):
        head = ("A member has a private code (number) and a private mark (number).\n"
                "A member's mark is never more than its code.\n"
                "There is a member called Ann whose code is 1 and whose mark is 0.\n")
        body = ('  Try:\n    Ask the model "hi {X}" and let r (text) be the reply.\n    Set Ann\'s mark to 1.\n'
                "  If that fails:\n    Fail again.\n")
        self.refused(head + "Let xs be a list of 1 and 2.\nFor each v in xs:\n" + body.replace("X", "v"), "model")
        self.refused(head + "To go with an n (number):\n" + body.replace("X", "the n") + "Go with 1.\nGo with 2.\n",
                     "model")

    def test_nothing_is_sent_after_a_private_failure_that_nothing_catches(self):
        head = 'A member has a private code (number).\nThere is a member called Ann whose code is 1.\n'
        ask = 'Ask the model "hello" and let r (text) be the reply.\n'
        risky = "Let q be 1 / Ann's code.\n"
        check = "To check a member:\n  Let q be 1 / the member's code.\n"
        for source in (risky + ask, "Repeat 2 times:\n  " + ask + "  " + risky, check + "Check Ann.\n" + ask,
                       "To go:\n  " + ask + "  " + risky + "Go.\nGo.\n",
                       "Try:\n  " + risky + 'If that fails because of a timeout:\n  Say "bad".\n' + ask):
            self.refused(head + source, "nothing catches that")
        compile_source(head + ask + risky)
        compile_source(head + "Try:\n  " + risky + 'If that fails:\n  Say "bad".\n' + ask)
        compile_source(head + check + ask)
        rule = ('A member has a private code (number) and a private mark (number).\n'
                "A member's mark is never more than its code.\n"
                "There is a member called Ann whose code is 1 and whose mark is 0.\n")
        self.refused(rule + "Set Ann's mark to 1.\n" + ask, "the private rule on line 2")

    def test_a_private_failure_in_a_settled_block_counts_like_any_other(self):
        head = ('A member has a private code (number).\nThere is a member called Ann whose code is 1.\n'
                'Let seen be 0.\n')
        ask = 'Ask the model "hello" and let r (text) be the reply.\n'
        settled = "Whenever everything has settled:\n  Let q be 1 / Ann's code.\n"
        change = "Add 1 to seen.\n"
        bump = "To bump:\n  Add 1 to seen.\n"
        used = "Whenever everything has settled:\n  Bump.\n  Let q be 1 / Ann's code.\n"
        self.refused(head + settled + change + ask, "nothing catches that", "everything has settled")
        self.refused(head + bump + used + "Bump.\n" + ask, "nothing catches that", "everything has settled")
        compile_source(head + settled + ask)
        compile_source(head + "Whenever everything has settled:\n  Try:\n    Let q be 1 / Ann's code.\n"
                       '  If that fails:\n    Say "no".\n' + change + ask)
        compile_source(head + "Whenever everything has settled:\n  If Ann's code is not 0:\n"
                       "    Let q be 1 / Ann's code.\n" + change + ask)

    def test_what_is_known_to_rule_the_failure_out_lets_the_send_go(self):
        ask = 'Ask the model "hello" and let r (text) be the reply.\n'
        member = ('A member has a private code (number).\n'
                  'There is a member called Ann whose code is {}.\n')
        ruled = 'A member has a private code (number).\nA member\'s code is never 0.\nThere is a member called Ann whose code is {}.\n'
        bank = ('A member has a private balance (money).\nA member\'s balance is never less than $0.\n'
                'There is a member called Ann whose balance is ${}.\n')
        stay = 'A patient has a private stay (time).\nThere is a patient called Ann whose stay is {} seconds.\n'
        divide = "Let q be 1 / Ann's code.\n"
        for head, body, one, other in (
                (member, "If Ann's code is not 0:\n  " + divide, 0, 4),
                (member, "If Ann's code is more than 0:\n  " + divide, 0, 4),
                (member, "If Ann's code is 0:\n  Say \"none\".\nOtherwise:\n  " + divide, 0, 4),
                (ruled, divide, 1, 4),
                (bank, "Add $1 to Ann's balance.\n", 0, 5),
                (bank, "If Ann's balance is at least $2:\n  Subtract $2 from Ann's balance.\n", 0, 5),
                (stay, "Wait for Ann's stay.\n", 0, 7),
                (stay, "Set Ann's stay to Ann's stay - 1 second.\n"
                       "If Ann's stay is at least 0 seconds:\n  Wait for Ann's stay.\n", 0, 7)):
            with self.subTest(body, head=head):
                seen = []
                for value in (one, other):
                    asked = []
                    compile_source(head.format(value) + body + ask).run(
                        out=lambda text: None, model=lambda *a, **k: asked.append(a[0]) or "ok", simulated=True)
                    seen.append(asked)
                self.assertEqual(seen[0], seen[1])
                self.assertEqual(len(seen[0]), 1)
        head = member.format(1) + "There is a member called Bob whose code is 0.\n"
        for body in ("If Ann's code is not 1:\n  " + divide, "If Ann's code is not 0:\n  Let q be 1 / Bob's code.\n",
                     "If Ann's code is not 0:\n  Set Ann's code to 0.\n  " + divide,
                     "If Ann's code is not 0:\n  Repeat 2 times:\n    " + divide + "    Set Ann's code to 0.\n",
                     "If Ann's code is not 0:\n  Say \"x\".\n" + divide,
                     "If Ann's code is not 0:\n  Say \"x\".\nOtherwise:\n  " + divide):
            self.refused(head + body + ask, "nothing catches that")
        for head, body in ((bank, "Subtract $2 from Ann's balance.\n"),
                           (bank, "If Ann's balance is at least $1:\n  Subtract $2 from Ann's balance.\n"),
                           (stay, "Set Ann's stay to Ann's stay - 5 seconds.\nWait for Ann's stay.\n"),
                           (stay, "Wait for Ann's stay - 5 seconds.\n")):
            self.refused(head.format(5) + body + ask, "nothing catches that")

    def test_a_thing_that_private_data_picked_is_not_changed_or_stored_in_public(self):
        head = ('A member has a private code (number) and a wins (number).\nA team has a lead (member).\n'
                'A member can be champion.\n'
                'There is a member called Ann whose code is 9 and whose wins is 0.\n'
                'There is a member called Bob whose code is 8 and whose wins is 5.\n'
                'There is a team called Reds whose lead is Bob.\n'
                'Let ranked be members in reverse order of code.\nLet x be the first of ranked or else Bob.\n')
        for change in ("Set x's wins to 3.\n", "Add 3 to x's wins.\n", "Now x is champion.\n", "Remove x.\n",
                       "Set Reds's lead to x.\n", "There is a team called Blues whose lead is x.\n",
                       "For each member in ranked:\n  Set the member's wins to 1.\n",
                       "To promote a member:\n  Set the member's wins to 3.\nPromote x.\n",
                       "To drop a member:\n  Remove the member.\nDrop x.\n"):
            self.refused(head + change, "private")
        self.refused(head + "If Ann's code is 9:\n  Set Reds's lead to Ann.\n", "private check")
        compile_source(head + "To promote a member:\n  Set the member's wins to 3.\n  Now the member is champion.\n"
                       "Promote Ann.\nSet Reds's lead to Ann.\nSet Ann's wins to 3.\nNow Ann is champion.\n"
                       "For each member:\n  Set the member's wins to 1.\nRemove Bob.\nSay Reds's lead.\n")

    def test_a_simulation_length_from_private_data_is_refused(self):
        head = ("Use the dynamics library.\nA tank has a level (approximate number) and a rate (approximate number).\n"
                "Continuously for each tank:\n  Its level changes at its rate / 1 second.\n"
                "There is a tank called T whose level is 0 and whose rate is 1.\n"
                "A member has a private code (number).\nThere is a member called Ann whose code is 3.\n")
        self.refused(head + "Simulate every tank for (Ann's code * 1 second) with a step of 0.1 seconds.\n", "level")
        self.refused(head + "Simulate every tank for 1 second with a step of (Ann's code * 1 second).\n", "level")
        compile_source(head + "Simulate every tank for 3 seconds with a step of 0.1 seconds.\n")

    def test_a_property_that_may_never_leave_can_be_worked_out_from_itself(self):
        compile_source('A payment card has a tries (number).\nA payment card lives on the payment service.\n'
                       'A payment card may never leave the payment service.\n'
                       'There is a payment card called Visa whose tries is 0.\n'
                       'To go:\n  On the payment service:\n    Add 1 to Visa\'s tries.\nGo.\n')

    def test_a_failed_expectation_about_private_data_shows_no_value_in_the_test_report(self):
        program = compile_source('A member has a private code (number) and a wins (number).\n'
                                 'There is a member called Ann whose code is 5173 and whose wins is 1.\n'
                                 'Example "codes":\n  Expect Ann\'s code to be 3.\n  Expect Ann\'s wins to be 3.\n')
        report = program.test_report()
        private, public = [one.fact for run in report.runs for one in run.outcomes]
        self.assertIn("private", private)
        self.assertNotIn("5173", private)
        self.assertIn("1", public)

    def test_undo_and_restore_under_a_private_condition_are_refused(self):
        step = PATIENT + X + 'Do as a step called "s":\n  Set x to "yes".\n'
        self.refused(step + FLU + '  Undo "s".\n', "what the step did")
        saved = PATIENT + X + 'Let saved be a snapshot of the world.\nSet x to "yes".\n'
        self.refused("Use structured English.\n" + saved + FLU + "  Restore the world to saved.\n", "the world")


if __name__ == "__main__":
    unittest.main()
