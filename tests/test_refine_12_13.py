import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from englishscript import EnglishError, compile_file, compile_source, lint, models  # noqa: E402


def run(source, **listeners):
    out = []
    compile_source(source).run(out.append, **listeners)
    return out


class Base(unittest.TestCase):
    def refuses(self, source, fragment, stage="compile", **listeners):
        with self.assertRaises(EnglishError) as caught:
            run(source, **listeners)
        error = caught.exception
        self.assertIn(fragment, error.message + " " + (error.hint or ""))
        self.assertEqual(error.stage, stage)
        self.assertIsNotNone(error.line)
        return error

    def chapters(self, files):
        folder = Path(tempfile.mkdtemp())
        for name, text in files.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text, encoding="utf-8")
        return folder


MOVES = """A missing move is a kind of problem.
A full move list is a kind of problem.
A fighter has some moves (list of text).
There is a fighter called Newcomer whose moves is a list of "Tackle", "Growl", "Bide" and "Ember".
The battle moves give a power (number) for a move (text):
  "Tackle" gives 35.
  "Bide" gives 0.

To draw the battle screen:
  Say "drawn"

To teach a move (text) to a fighter (fighter):
  Let the entry be the battle moves for the move or else fail because of a missing move, saying "No battle data for {the move}.".
  If the number of items in the fighter's moves is 4:
    Fail because of a full move list, saying "{the fighter} already knows 4 moves.".
  Add the move to the fighter's moves.

To attempt a move (text):
  Try:
    Teach the move to Newcomer.
  If that fails because of a full move list:
    Say "Forget a move to make room?".
  If that fails because of a missing move:
    Say "Something went wrong: {the problem}".
  Either way:
    Draw the battle screen.
"""


class CatchingOneKindOfProblem(Base):
    def test_the_specs_moves(self):
        source = MOVES + 'Attempt "Bide".\nAttempt "Splash".'
        self.assertEqual(run(source), ["Forget a move to make room?", "drawn",
                                       "Something went wrong: No battle data for Splash.", "drawn"])

    def test_a_problem_no_clause_catches_goes_on_unchanged(self):
        source = ("Try:\n  Try:\n    Say 1 / 0.\n  If that fails because of no model:\n    Say 2.\n"
                  "  Either way:\n    Say \"inner either\"\nIf that fails:\n  Say \"outer: {the problem}\"\n"
                  "  Say whether (the problem is a division by zero).")
        self.assertEqual(run(source), ["inner either", "outer: I can't divide by zero.", "yes"])
        self.refuses("Try:\n  Say 1 / 0.\nIf that fails because of a bad reply:\n  Say 2.",
                     "I can't divide by zero.", stage="run")

    def test_or_joins_kinds_and_the_first_clause_that_fits_is_taken(self):
        source = ("Try:\n  Say 1 / 0.\nIf that fails because of no model or a division by zero:\n  Say \"first\"\n"
                  "If that fails:\n  Say \"plain\"")
        self.assertEqual(run(source), ["first"])
        source = ("Try:\n  Say 1 / 0.\nIf that fails because of no model or a bad reply:\n  Say \"first\"\n"
                  "If that fails:\n  Say \"plain: {the problem}\"")
        self.assertEqual(run(source), ["plain: I can't divide by zero."])

    def test_the_world_is_put_back_whether_a_clause_catches_or_not(self):
        source = ("A purse has a gold (number).\nThere is a purse called Bag whose gold is 1.\n"
                  "Try:\n  Try:\n    Set Bag's gold to 5.\n    Say 1 / 0.\n"
                  "  If that fails because of a bad reply:\n    Say 2.\n"
                  "If that fails:\n  Say Bag's gold.")
        self.assertEqual(run(source), ["1"])

    def test_own_kinds_are_failures(self):
        source = ("A full move list is a kind of problem.\nA dragon problem is a kind of problem.\n"
                  "Try:\n  Fail because of a full move list.\nIf that fails because of a failure:\n"
                  "  Say \"{the problem}\"\n  Say whether (the problem is a full move list).\n"
                  "  Say whether (the problem is a dragon problem).\n  Say whether (the problem is a failure).\n"
                  "Try:\n  Fail because of a dragon problem, saying \"Smaug.\".\nIf that fails:\n  Say the problem.\n"
                  "Try:\n  Fail because \"plain\".\nIf that fails because of a dragon problem:\n  Say 1.\n"
                  "If that fails because of a failure:\n  Say \"failure: {the problem}\"")
        self.assertEqual(run(source), ["A full move list.", "yes", "no", "yes", "Smaug.", "failure: plain"])

    def test_fail_again_passes_an_own_kind_on(self):
        source = ("A missing move is a kind of problem.\nTry:\n  Try:\n    Fail because of a missing move.\n"
                  "  If that fails because of a missing move:\n    Say \"inner\"\n    Fail again.\n"
                  "If that fails because of a missing move:\n  Say \"outer: {the problem}\"")
        self.assertEqual(run(source), ["inner", "outer: A missing move."])
        error = self.refuses("A missing move is a kind of problem.\nFail because of a missing move, saying \"gone\".",
                             "gone", stage="run")
        self.assertEqual(error.kind, "missing move")

    def test_or_else_fail_because_of_a_kind(self):
        source = ("A missing horse is a kind of problem.\nLet the mount (text, if any) be nothing.\n"
                  "Try:\n  Let the horse be the mount or else fail because of a missing horse, saying \"No horse.\".\n"
                  "If that fails because of a missing horse:\n  Say the problem.")
        self.assertEqual(run(source), ["No horse."])

    def test_kinds_of_problem_are_names_of_their_own(self):
        source = ("A dragon has an age (number).\nThere is a dragon called Smaug whose age is 3.\n"
                  "A dragon problem is a kind of problem.\nTry:\n  Fail because of a dragon problem.\n"
                  "If that fails because of a dragon problem:\n  Say Smaug's age.")
        self.assertEqual(run(source), ["3"])

    def test_refused_forms(self):
        cases = [
            ("A failure is a kind of problem.", "already a kind of problem of the language's own"),
            ("A timeout is a kind of problem.", "already a kind of problem of the language's own"),
            ("An interruption is a kind of problem.", "already a kind of problem of the language's own"),
            ("A failed request is a kind of problem.", "already a kind of problem of the language's own"),
            ("A no web is a kind of problem.", "already a kind of problem of the language's own"),
            ("A no horse is a kind of problem.", 'start with "no"'),
            ("Missing move is a kind of problem.", 'named with "a" or "an"'),
            ("A missing move is a kind of problem.\nA missing move is a kind of problem.",
             '"A missing move" is already a kind of problem.'),
            ("To check:\n  A missing move is a kind of problem.", "belongs at the top level"),
            ("Try:\n  Say 1.\nIf that fails because of a division by zero or a division by zero:\n  Say 2.",
             '"a division by zero" is named twice: this clause catches it first.'),
            ("Try:\n  Say 1.\nIf that fails because of a division by zero:\n  Say 2.\n"
             "If that fails because of a division by zero:\n  Say 3.", "the clause on line 3 catches it first"),
            ("A missing move is a kind of problem.\nTry:\n  Say 1.\nIf that fails because of a failure:\n  Say 2.\n"
             "If that fails because of a missing move:\n  Say 3.", '"a missing move" is a kind of failure'),
            ("Try:\n  Say 1.\nIf that fails:\n  Say 2.\nIf that fails because of a division by zero:\n  Say 3.",
             'A plain "If that fails:" is the last part of a "Try:"'),
            ("Try:\n  Say 1.\nIf that fails:\n  Say 2.\nIf that fails:\n  Say 3.",
             'A plain "If that fails:" is the last part of a "Try:"'),
            ("Fail because of a division by zero.", "raised only by the language itself"),
            ("Fail because of no model.", "raised only by the language itself"),
            ("A missing move is a kind of problem.\nFail because of an missing move.", 'Write "a missing move".'),
            ("A missing move is a kind of problem.\nFail because of a missing move, saying 3.", "The reason is text"),
            ("Try:\n  Say 1.\nIf that fails because of a missing mvoe:\n  Say 2.",
             '"a missing mvoe" is not a kind of problem.'),
            ("Try:\n  Say 1.\nIf that fails because of no model:\n  Say 2.\nEither way:\n  Say 3.\nIf that fails:\n"
             "  Say 4.", '"If that fails" has to come straight after a "Try:" block.'),
        ]
        for source, fragment in cases:
            with self.subTest(source):
                self.refuses(source, fragment)
        for kind in ("a timeout", "an interruption"):
            with self.subTest(kind=kind):
                self.assertEqual(run(f"Try:\n  Say 1.\nIf that fails because of {kind}:\n  Say 2."), ["1"])

    def test_a_chapter_shares_a_kind_of_problem(self):
        folder = self.chapters({
            "rules.english": ('This chapter shares only missing move and teach.\n'
                              'A missing move is a kind of problem.\nA hidden problem is a kind of problem.\n'
                              'To teach a move (text):\n  Fail because of a missing move, saying "No {the move}.".\n'),
            "main.english": ('Use the rules chapter.\nTry:\n  Teach "Bide".\n'
                             'If that fails because of a missing move:\n  Say the problem.\n'),
            "hidden.english": ('Use the rules chapter.\nTry:\n  Teach "Bide".\n'
                               'If that fails because of a hidden problem:\n  Say the problem.\n'),
        })
        out = []
        compile_file(folder / "main.english").run(out.append)
        self.assertEqual(out, ["No Bide."])
        with self.assertRaises(EnglishError) as caught:
            compile_file(folder / "hidden.english")
        self.assertIn("which does not share it", caught.exception.message)


LETTER = 'A letter has a wording (text).\nThere is a letter called First whose wording is "I want my money back."\n'


class FallbacksByKind(Base):
    SORT = LETTER + ('To sort a letter:\n  Try:\n'
                     '    Judge "The writer is angry." about the letter and let the anger (percent) be the chance.\n'
                     '    Say "Anger {the anger}."\n'
                     '  If that fails because of no model:\n    Say "No one to judge {the letter}; it waits its turn."\n'
                     '  If that fails because of a bad reply:\n    Say "{the letter} goes to a person to sort."\n'
                     'Sort First.')

    def test_with_nothing_listening(self):
        self.assertEqual(run(self.SORT), ["No one to judge First; it waits its turn."])

    def test_with_a_judgement_that_cant_be_used(self):
        self.assertEqual(run(self.SORT, judge=lambda question, state, choices, meanings: 2),
                         ["First goes to a person to sort."])

    def test_with_a_judgement(self):
        self.assertEqual(run(self.SORT, judge=lambda question, state, choices, meanings: 0.25), ["Anger 25%."])


def judging(chance):
    def judge(question, state, choices, meanings):
        if choices is None:
            return chance
        return {choice: (0.9 if choice == "billing" else 0.05) for choice in choices}
    return judge


class BandsOnAJudgesChance(Base):
    ASKING = LETTER + ('Judge "Is the customer asking for a refund?" about First\'s wording and let the asking '
                       '(percent) be the chance.\nDepending on the asking:\n  For at least 70%:\n'
                       '    Say "A refund request ({the asking})."\n  For at most 30%:\n'
                       '    Say "Not a refund request ({the asking})."\n  Otherwise:\n'
                       '    Say "Held for a person ({the asking})."')

    def test_the_specs_bands(self):
        self.assertEqual(run(self.ASKING, judge=judging(0.8)), ["A refund request (80%)."])
        self.assertEqual(run(self.ASKING, judge=judging(0.5)), ["Held for a person (50%)."])
        source = ('A team is one of billing, support or returns.\n' + LETTER +
                  'Judge "Which team should handle this letter?" about First and let the pick (team) be the verdict '
                  'and the sureness (percent) be the likelihood.\nDepending on the pick and the sureness:\n'
                  '  For billing and at least 85%:\n    Say "Sent to billing."\n'
                  '  For anything and at least 50%:\n    Say "Sent to {the pick}, and held for a person to check."\n'
                  '  Otherwise:\n    Say "Held for a person to decide."')
        self.assertEqual(run(source, judge=judging(0.8)), ["Sent to billing."])

    BANDS = LETTER + ('To sort a letter:\n  Judge "Angry?" about the letter and let the anger (percent) be the chance.\n'
                      '{change}  Depending on the anger:\n    For less than 30%:\n      Stop.\n'
                      '    For 30% to 70%:\n      Stop.\n    For {last}:\n      Stop.\n  Say "after"\nSort First.')

    def test_a_chance_straight_from_a_judge_is_covered_by_its_bands(self):
        source = self.BANDS.format(change="", last="more than 70%")
        warnings = [p.message for p in lint(source) if p.kind == "warning"]
        self.assertIn("This sentence is never reached: the one before it always leaves.", warnings)
        self.assertEqual(run(source, judge=judging(0.705)), [])

    def test_a_gap_between_bands_is_named(self):
        source = self.BANDS.format(change="", last="at least 71%")
        warnings = [p.message for p in lint(source) if p.kind == "warning"]
        self.assertIn("No case takes a chance of more than 70% and less than 71%.", warnings)
        self.assertEqual(run(source, judge=judging(0.705)), ["after"])

    def test_a_changed_chance_is_a_percentage_like_any_other(self):
        source = self.BANDS.format(change="  Set the anger to 150%.\n", last="more than 70%")
        warnings = [p.message for p in lint(source) if p.kind == "warning"]
        self.assertNotIn("This sentence is never reached: the one before it always leaves.", warnings)
        source = LETTER + ('Let the p be 50%.\nTo work out the band (text) of a chance (percent):\n'
                           '  Choose the answer by the chance:\n    For less than 30%, use "low".\n'
                           '    For 30% to 70%, use "middle".\n    For more than 70%, use "high".\n'
                           'Say the band of the p.')
        self.refuses(source, 'needs a final "Otherwise, use ..." row')


class ChoiceMeanings(Base):
    def test_meanings_are_kept_per_set(self):
        source = ('A team is one of billing or returns.\nA reason is one of damage or returns.\n'
                  'For a team, returns means "the returns desk".\nFor a reason, returns means "the customer sends it back".\n'
                  + LETTER +
                  'Judge "Which team?" about First and let the pick (team) be the verdict.\n'
                  'Judge "Which reason?" about First and let the cause (reason) be the verdict.\n'
                  'Say "{the pick} {the cause}"')
        seen = []

        def judge(question, state, choices, meanings):
            seen.append(meanings)
            return {choice: (0.9 if choice == "returns" else 0.05) for choice in choices}
        self.assertEqual(run(source, judge=judge), ["returns returns"])
        self.assertEqual([m.get("returns") for m in seen], ["the returns desk", "the customer sends it back"])


ORDERS = ('An order code looks like "#" and 6 digits called the figures (number).\n'
          'A clock time looks like 2 digits called the hour (number), ":" and 2 digits called the minute (number).\n'
          'A booking looks like some letters called the day, " at " and a clock time called the time.\n'
          'A ticket has an order (order code).\n' + LETTER)


def model_of(replies, asked):
    def model(question, state, shape, complaint):
        asked.append((shape, complaint))
        return replies.pop(0)
    return model


class PatternsAsReplyTypes(Base):
    def test_a_reply_must_match_the_whole_pattern(self):
        source = ORDERS + ('Ask the model "What is the order number in this letter?" about First and let the order '
                           '(order code, if any) be the reply.\nIf the order is not nothing:\n'
                           '  Say "Looking up order {the order\'s figures}."\n  Say the order\'s figures + 1.\n'
                           '  If the order is "#123456":\n    Say "same"')
        asked = []
        self.assertEqual(run(source, model=model_of(["I think it is 123456", " #123456 \n"], asked)),
                         ["Looking up order 123,456.", "123,457", "same"])
        shape = {"type": "text", "choices": None, "items": None, "optional": True, "pattern": '"#" and 6 digits'}
        self.assertEqual(asked, [(shape, None),
                                 (shape, 'I could not read "I think it is 123456". It should look like "#" and 6 digits.')])
        self.assertIn('looks like this, and nothing else: "#" and 6 digits', models.wanted(shape))

    def test_nothing_wins_over_the_pattern(self):
        source = ORDERS + ('Ask the model "Order?" about First and let the order (order code, if any) be the reply.\n'
                           'Say the order.')
        self.assertEqual(run(source, model=model_of(["nothing"], [])), ["nothing"])

    def test_three_bad_replies_are_a_bad_reply(self):
        source = ORDERS + ('Try:\n  Ask the model "Order?" about First and let the order (order code) be the reply.\n'
                           'If that fails because of a bad reply:\n  Say the problem.')
        self.assertEqual(run(source, model=model_of(["a", "b", "c"], [])),
                         ['The model\'s reply could not be read as text that looks like "#" and 6 digits: "c"'])

    def test_a_worked_out_value_and_a_pattern_inside_a_pattern(self):
        source = ORDERS + ('To work out the visit (booking) of a letter, ask the model "When does the writer want to '
                           'come in?".\nLet the slot be the visit of First.\nSay the slot\'s day.\n'
                           'Say the slot\'s time.\nSay the slot.')
        asked = []
        self.assertEqual(run(source, model=model_of(["Monday at 09:30"], asked)),
                         ["Monday", "09:30", "Monday at 09:30"])
        self.assertEqual(asked[0][0]["pattern"], 'some letters, " at " and a clock time')

    def test_a_person_is_held_to_the_pattern(self):
        source = ORDERS + 'Ask "Your order?" and let the order (order code) be the reply.\nSay the order\'s figures.'
        replies, said = ["12", "#000042"], []
        out = []
        compile_source(source).run(out.append, lambda question: said.append(question) or replies.pop(0))
        self.assertEqual(out[-1], "42")
        self.assertIn('It should look like "#" and 6 digits.', out)

    def test_two_patterns_are_two_questions(self):
        source = ('A code looks like 3 digits called the n.\nA tag looks like 3 digits called the m.\n' + LETTER +
                  'Ask the model "Code?" about First and let the c (code) be the reply.\n'
                  'Ask the model "Code?" about First and let the t (tag) be the reply.\n'
                  'Say "{the c} {the t}"')
        asked = []
        self.assertEqual(run(source, model=model_of(["123", "456"], asked)), ["123 456"])
        self.assertEqual(len(asked), 2)

    def test_old_transcripts_replay_and_new_ones_record_the_pattern(self):
        folder = Path(tempfile.mkdtemp())
        old = folder / "old.jsonl"
        old.write_text(json.dumps({"kind": "ask", "question": "Colour?", "state": "I want my money back.",
                                   "answer": "red"}) + "\n", encoding="utf-8")
        source = LETTER + 'Ask the model "Colour?" about First\'s wording and let the c (text) be the reply.\nSay the c.'
        self.assertEqual(run(source, model=models.Transcript(old).model), ["red"])
        recorded = folder / "new.jsonl"
        source = ORDERS + 'Ask the model "Order?" about First and let the o (order code) be the reply.\nSay the o.'
        recorder = models.Transcript(recorded, (model_of(["no", "#000007"], []), None))
        self.assertEqual(run(source, model=recorder.model), ["#000007"])
        entries = [json.loads(line) for line in recorded.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([e["request"]["shape"]["pattern"] for e in entries], ['"#" and 6 digits'] * 2)
        self.assertEqual(run(source, model=models.Transcript(recorded).model), ["#000007"])

    def test_a_text_becomes_a_match_only_by_matching(self):
        source = ORDERS + ('There is a ticket called Parcel whose order is "#123456".\nSay Parcel\'s order\'s figures.\n'
                           'Let the code be "#654321".\n'
                           'Set Parcel\'s order to the code as an order code or else fail because "Not a code.".\n'
                           'Say Parcel\'s order.\nSay whether ("#1" as an order code is nothing).\n'
                           'Let the x (order code) be "#000002".\nLet the y (order code) be the x.\nSay the y\'s figures.\n'
                           'To show an order (order code):\n  Say "order {the order}"\nShow "#000003".\nShow Parcel\'s order.')
        self.assertEqual(run(source), ["123,456", "#654321", "yes", "2", "order #000003", "order #654321"])

    def test_texts_that_are_not_matches_are_refused(self):
        self.refuses(ORDERS + 'There is a ticket called Parcel whose order is "#12".',
                     '"#12" is not an order code: it should look like "#" and 6 digits.')
        error = self.refuses(ORDERS + 'Let the n be 5.\nThere is a ticket called Parcel whose order is "#{the n}".',
                             "is made only by matching")
        self.assertIn('Write: "#{the n}" as an order code', error.hint)
        self.refuses(ORDERS + 'Let the code be "#123456".\nLet the x (order code) be the code.', "made only by matching")


class TheseLines(Base):
    def test_let_set_answer_and_use(self):
        source = ('Let the actor be "Oak".\nLet the instructions be these lines:\n'
                  '  "Speak as {the actor}."\n  "Be kind."\n  ""\n  "Thanks.".\nSay the instructions.\n'
                  'Set the instructions to these lines:\n  "one"\n  "two"\nSay the instructions.\n'
                  'To work out the greeting (text) for a person (text):\n  The answer is these lines:\n'
                  '    "Hello, {the person}."\n    "Welcome."\nSay the greeting for "Red".\n'
                  'To work out the note (text) for a mood (text):\n  Choose the answer by the mood:\n'
                  '    For "calm", use these lines:\n      "All is well."\n      "Rest."\n'
                  '    Otherwise, use "Hm."\nSay the note for "calm".')
        self.assertEqual(run(source), ["Speak as Oak.\nBe kind.\n\nThanks.", "one\ntwo", "Hello, Red.\nWelcome.",
                                       "All is well.\nRest."])

    def test_a_long_question_for_a_model(self):
        source = LETTER + ('Let the question be these lines:\n  "Read the letter."\n  "Answer in one word."\n'
                           'Ask the model the question about First and let the word (text) be the reply.\nSay the word.')
        asked = []

        def model(question, state, shape, complaint):
            asked.append(question)
            return "refund"
        self.assertEqual(run(source, model=model), ["refund"])
        self.assertEqual(asked, ["Read the letter.\nAnswer in one word."])

    def test_refused_forms(self):
        self.refuses('Say these lines:\n  "a"', '"these lines:" is the whole value of')
        self.refuses('Let the x be these lines:\n  Say 1.', "")
        self.refuses('Let the x be these lines:\nSay 1.', '"these lines:" needs its lines under it')

    def test_a_name_these_lines_keeps_its_meaning(self):
        source = 'Let these lines be 3.\nLet the x be these lines.\nSay the x.'
        self.assertEqual(run(source), ["3"])


class SharingVerbsWithThe(Base):
    def test_a_verb_with_the_in_its_name_is_shared(self):
        folder = self.chapters({
            "shelf/keep.english": ('This chapter shares only save the cards.\n\nTo save the cards:\n  Say "saved".\n\n'
                                   'To hide the cards:\n  Say "hidden".\n'),
            "program.english": 'Use the keep chapter of the shelf book.\nSave the cards.\n',
            "hidden.english": 'Use the keep chapter of the shelf book.\nHide the cards.\n',
            "bad/keep.english": 'This chapter shares only the cards.\nA card has a suit (text).\n',
        })
        out = []
        compile_file(folder / "program.english").run(out.append)
        self.assertEqual(out, ["saved"])
        self.assertEqual(lint((folder / "program.english").read_text(), folder, "program.english"), [])
        with self.assertRaises(EnglishError) as caught:
            compile_file(folder / "hidden.english")
        self.assertIn("does not share it", caught.exception.message)
        with self.assertRaises(EnglishError) as caught:
            compile_source("Use the keep chapter.\n", folder / "bad")
        self.assertIn("without an article", caught.exception.message + (caught.exception.hint or ""))


class CurlyApostrophes(Base):
    def test_inside_quoted_text_a_curly_apostrophe_stays(self):
        source = ('A place has a sign (text).\nThere is a place called Lab whose sign is “Oak’s lab”.\n'
                  'Say Lab’s sign.\nSay “it’s {Lab’s sign}”.\nSay "plain\'s".')
        self.assertEqual(run(source), ["Oak’s lab", "it’s Oak’s lab", "plain's"])


class PatternFixes(Base):
    def test_a_pattern_of_the_end_alone(self):
        source = ('A tail looks like the end.\nIf "xy" contains a tail:\n  Say "c".\n'
                  'Say "xy" with each tail replaced by "!".\nIf "xy" ends with a tail:\n  Say "e".')
        self.assertEqual(run(source), ["c", "xy!", "e"])

    def test_a_letter_is_a_letter_of_an_alphabet(self):
        source = ('A mark looks like a letter.\nA other looks like a character other than a letter.\n'
                  'Let the signs be a list of "²", "½", "Ⅷ", "①", "é" and "Ж".\nFor each sign in the signs:\n'
                  '  Say "{the sign} {whether (the sign matches a mark)} {whether (the sign matches a other)}"')
        self.assertEqual(run(source), ["² no yes", "½ no yes", "Ⅷ no yes", "① no yes", "é yes no", "Ж yes no"])

    def test_called_after_one_of_names_the_whole(self):
        source = ('A token looks like one of "a" or perhaps "b" called the pick, "z".\n'
                  'Let the t be the token in "az".\nIf the t is not nothing:\n  Say the t\'s pick.\n'
                  'A maybe looks like "x", perhaps "y" called the tail, "z".\nLet the m be the maybe in "xz".\n'
                  'If the m is not nothing:\n  Say whether (the m\'s tail is nothing).')
        self.assertEqual(run(source), ["a", "yes"])

    def test_counts_of_one_and_of_none(self):
        source = ('A one looks like 1 digit.\nA two looks like at least 1 space, at most 1 digit.\n'
                  'A three looks like 1 space or line break.\n'
                  'Say whether ("5" matches a one).\nSay whether ("  7" matches a two).\nSay whether (" " matches a three).')
        self.assertEqual(run(source), ["yes", "yes", "yes"])
        self.refuses("A none looks like 0 digits.", "matches nothing")
        self.refuses("A none looks like at most 0 digits.", "matches nothing")

    def test_the_words_of_beside_a_pattern_called_word(self):
        source = ('A word looks like some letters.\nLet the line be "hi there".\n'
                  'Say the number of items in the words of the line.\nSay the number of items in the words in the line.')
        self.assertEqual(run(source), ["2", "2"])

    def test_a_part_named_after_a_kind_is_refused(self):
        self.refuses('A knight has a gold (number).\nA tag looks like some letters called the knight.',
                     '"the knight" would read as')

    def test_a_large_pattern_is_refused_and_every_other_is_quick(self):
        self.refuses('A probe looks like at most 100 letters, at most 100 letters, at most 100 letters, "!".',
                     "too large to search with")
        self.refuses('A probe looks like at most 10000 letters, "!".', "too large to search with")
        nested = ['A p0 looks like "ab", some letters.'] + [
            f"A p{k} looks like a p{k - 1}, a p{k - 1}." for k in range(1, 25)]
        started = time.perf_counter()
        self.refuses("\n".join(nested), "too large to search with")
        self.assertLess(time.perf_counter() - started, 1)
        source = ('A probe looks like at most 31 letters, "!".\nTo work out the count (number) of a line (text):\n'
                  '  The answer is the number of items in the probes in the line.\n')
        program = compile_source(source)
        pattern = program.compiler.patterns["probe"][0]
        from englishscript.runtime import pattern_match
        started = time.perf_counter()
        self.assertIsNone(pattern_match(pattern.program, "a" * 100_000))
        self.assertLess(time.perf_counter() - started, 4)

    def test_a_long_quoted_text_is_found_quickly(self):
        source = 'Let the line be "{the filler}".\n'
        wanted = "a" * 60
        source = (f'If "x{wanted}" contains "{wanted}":\n  Say "found"\n'
                  f'If "x{wanted}" ends with "{wanted}" and "x{wanted}" does not start with "{wanted}":\n  Say "ends"')
        self.assertEqual(run(source), ["found", "ends"])

    def test_patterns_follow_what_a_chapter_shares(self):
        folder = self.chapters({
            "pats.english": 'This chapter shares only greeting.\nA greeting looks like "hi", some letters.\nA secret looks like "x".\n',
            "hidden.english": 'This chapter shares nothing.\nA token looks like "t".\n',
            "listed.english": 'Use the pats chapter.\nIf "hiya" matches a greeting:\n  Say "greeted".\n',
            "unlisted.english": 'Use the pats chapter.\nIf "x" matches a secret:\n  Say "secret".\n',
            "own.english": 'Use the hidden chapter.\nA token looks like "u".\nIf "u" matches a token:\n  Say "own token".\n',
            "private.english": 'Use the hidden chapter.\nIf "t" matches a token:\n  Say "seen".\n',
        })
        for name, said in (("listed", ["greeted"]), ("own", ["own token"])):
            out = []
            compile_file(folder / f"{name}.english").run(out.append)
            self.assertEqual(out, said)
        for name in ("unlisted", "private"):
            with self.assertRaises(EnglishError) as caught:
                compile_file(folder / f"{name}.english")
            self.assertIn("which does not share it", caught.exception.message)


KNIGHTS = ('A knight has a nick (text, if any), a friend (knight, if any), a purse (number), a bonus (number, if any).\n'
           'There is a knight called Gawain whose purse is 1.\nThere is a knight called Robin whose purse is 2.\n')


class IsWithValuesThatMayBeNothing(Base):
    def test_is_shows_a_value_there_only_beside_one_that_is_always_there(self):
        for body in ('If Gawain\'s nick is Robin\'s nick:\n  Say the length of Gawain\'s nick.',
                     'If Gawain\'s bonus is Robin\'s bonus:\n  Say Gawain\'s bonus + 1.',
                     'If Gawain\'s friend is Robin\'s friend:\n  Say Robin\'s friend\'s purse + 1.',
                     'If Gawain\'s nick is not Robin\'s nick:\n  Say "x"\nOtherwise:\n  Say the length of Gawain\'s nick.',
                     'If Gawain\'s friend is not Robin:\n  Say Gawain\'s friend\'s purse + 1.',
                     'If Gawain\'s bonus is not 3:\n  Say Gawain\'s bonus + 1.'):
            with self.subTest(body):
                self.refuses(KNIGHTS + body, "may be nothing")
        source = KNIGHTS + ('If Gawain\'s nick is "a":\n  Say the length of Gawain\'s nick.\n'
                            'If Robin is Gawain\'s friend:\n  Say Gawain\'s friend\'s purse + 1.\n'
                            'If Gawain\'s bonus is not 3:\n  Say "not 3"\nOtherwise:\n  Say Gawain\'s bonus + 1.\n'
                            'If Robin\'s purse is Gawain\'s bonus:\n  Say Gawain\'s bonus + 1.\n'
                            'If Gawain\'s nick is Robin\'s nick:\n  Say "both nothing"')
        self.assertEqual(run(source), ["not 3", "both nothing"])


class OldFormsAreStillRefusedWithTheirOwnWords(Base):
    def test_a_name_that_is_not_a_type_in_brackets(self):
        self.refuses("A ticket has an order (order).", "order")


if __name__ == "__main__":
    unittest.main()
