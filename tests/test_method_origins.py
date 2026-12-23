import asyncio
import unittest

from englishscript import EnglishError, compile_source, prove_source

READING = '''Let the description be "{raw}".
First, read the description as a date.
If that fails:
  Interpret the description as a date using a model.
If the date remains unknown:
  Ask the user "Which date did you mean?" and let the date (date) be the reply.
If the date was inferred:
  Say "inferred".
If the date was parsed:
  Say "parsed".
If the date is not nothing:
  Say the date.
'''

BOOKING = '''To book a day (text):
  This verb works only when the day was not inferred.
  Say "booked {the day}".
Ask the model "Which day?" and let chosen (text) be the reply.
'''


def run(source, reply="monday", answers=()):
    output, questions, people = [], [], iter(answers)

    def model(*asked):
        questions.append(asked)
        return reply

    compile_source(source).run(output.append, model=model, ask=lambda prompt: next(people))
    return output, len(questions)


def statuses(source):
    return [result.status for result in prove_source(source)[0]]


class ReadingChainTests(unittest.TestCase):
    def test_an_exact_date_never_reaches_the_model(self):
        self.assertEqual(run(READING.format(raw="2026-05-14")), (["parsed", "2026-05-14"], 0))

    def test_the_model_is_asked_only_when_reading_fails(self):
        self.assertEqual(run(READING.format(raw="next Thursday"), '"2026-05-28"'), (["inferred", "2026-05-28"], 1))

    def test_the_person_is_asked_last(self):
        self.assertEqual(run(READING.format(raw="soon"), "nothing", ["2026-06-01"]), (["2026-06-01"], 1))

    def test_a_person_is_asked_again_until_the_reply_is_a_date(self):
        output, _ = run(READING.format(raw="soon"), "nothing", ["June", "2026-06-01"])
        self.assertEqual(output, ["Please answer with a date, such as 2026-05-14.", "2026-06-01"])

    def test_the_chain_waits_for_an_asynchronous_model(self):
        async def model(*asked):
            return '"2026-05-28"'

        output = []
        asyncio.run(compile_source(READING.format(raw="next Thursday")).run_async(output.append, model=model))
        self.assertEqual(output, ["inferred", "2026-05-28"])

    def test_the_result_can_be_named_and_the_chain_used_in_a_verb(self):
        source = '''To plan a phrase (text):
  First, read the phrase as a number and let the amount be the result.
  If that fails:
    Say "unreadable".
  If the amount is not nothing:
    Say the amount.
Plan "12".
Plan "a dozen".
'''
        self.assertEqual(run(source), (["12", "unreadable"], 0))

    def test_a_problem_in_the_block_points_at_its_own_line(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source('First, read "x" as a number and let the amount be the result.\nIf that fails:\n  Say zorp.\n')
        self.assertEqual(caught.exception.line.number, 3)

    def test_a_reply_for_another_name_is_refused(self):
        source = READING.format(raw="soon").replace("let the date (date)", "let the day (date)")
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn('fills in "date"', caught.exception.message)


class OriginPropagationTests(unittest.TestCase):
    def test_origins_travel_through_verbs_answers_text_and_worked_out_values(self):
        source = '''To describe a word (text):
  If the word was inferred:
    Say "from a model: {the word}".
  Otherwise:
    Say "not from a model: {the word}".
To guess a topic (text), giving (text):
  Ask the model "Which {the topic}?" and let found (text) be the reply.
  The answer is found.
To work out the label (text) for a word (text):
  The answer is "[{the word}]".
Guess "day" and let first be the result.
Describe first.
Describe the label for first.
Describe "on {first}".
Describe "sunday".
'''
        output, _ = run(source)
        self.assertEqual(output, ["from a model: monday", "from a model: [monday]", "from a model: on monday",
                                  "not from a model: sunday"])

    def test_a_confirmation_stays_with_the_variable_that_was_shown(self):
        source = '''To check a word (text):
  If the word was confirmed:
    Say "confirmed".
  If the word was not inferred:
    Say "not a guess".
Ask the model "Which day?" and let chosen (text) be the reply.
Confirm chosen with the user.
If chosen was confirmed:
  Check chosen.
'''
        self.assertEqual(run(source, answers=["yes"])[0], ["not a guess"])

    def test_a_worked_out_value_that_asks_a_model_is_inferred(self):
        source = '''To work out the gist (text) of a letter (text), ask the model "Say it.".
Let summary be the gist of "abc".
If summary was inferred:
  Say "inferred".
'''
        self.assertEqual(run(source)[0], ["inferred"])


class OriginProofTests(unittest.TestCase):
    def test_an_unconfirmed_inferred_value_cannot_be_booked(self):
        self.assertEqual(statuses(BOOKING + "Book chosen.\n"), ["fails"])
        with self.assertRaises(EnglishError):
            run(BOOKING + "Book chosen.\n")

    def test_confirmation_makes_the_booking_provable(self):
        confirmed = BOOKING + "Confirm chosen with the user.\n"
        self.assertEqual(statuses(confirmed + "Book chosen.\n"), ["fails"])
        guarded = confirmed + "If chosen was confirmed:\n  Book chosen.\n"
        self.assertEqual(statuses(guarded), [])
        self.assertEqual(run(guarded, answers=["yes"])[0], ["booked monday"])
        self.assertEqual(run(guarded, answers=["no"])[0], [])

    def test_origins_can_be_claimed(self):
        for claim, status in (("label was inferred", "holds"), ("label was not inferred", "fails")):
            with self.subTest(claim=claim):
                source = BOOKING + 'Let label be "on {chosen}".\nIn every case, ' + claim + ".\n"
                self.assertEqual(statuses(source), [status])

    def test_a_verb_that_confirms_a_shared_value_ends_what_was_known_of_it(self):
        source = '''Let pick be "a".
To approve:
  Confirm pick with the user.
Ask the model "Which?" and let found (text) be the reply.
Set pick to found.
In every case, pick was inferred.
Approve.
In every case, pick was inferred.
'''
        self.assertEqual(statuses(source), ["holds", "fails"])

    def test_interpreting_into_a_variable_changes_what_is_known_of_it(self):
        source = '''Let raw be "x".
Let chosen (text, if any) be nothing.
Interpret raw as a text using a model and set chosen to the result.
In every case, chosen is nothing.
'''
        self.assertEqual(statuses(source), ["fails"])


if __name__ == "__main__":
    unittest.main()
