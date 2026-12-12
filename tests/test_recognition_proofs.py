import unittest

from englishscript import compile_source, prove_source


class RecognitionProofTests(unittest.TestCase):
    def test_nonempty_recognition_result_implies_reported_likelihood_meets_threshold(self):
        results, _, _ = prove_source('''
A sentiment is one of positive, neutral or negative.
Let note be "Mixed feedback.".
Recognize the sentiment of note with at least 65% confidence and let mood be the result and let confidence be the likelihood.
If mood is not nothing:
  In every case, confidence is at least 65%.
''')
        self.assertEqual([result.status for result in results], ["holds"])

    def test_margin_abstention_does_not_claim_the_likelihood_is_below_threshold(self):
        results, _, _ = prove_source('''
A sentiment is one of positive, neutral or negative.
Let note be "Close race.".
Recognize the sentiment of note with at least 65% confidence and a margin of at least 60% and let mood be the result and let confidence be the likelihood.
If mood is nothing:
  In every case, confidence is less than 65%.
''')
        self.assertEqual([result.status for result in results], ["unknown"])

    def test_threshold_fact_is_forgotten_when_likelihood_is_replaced(self):
        results, _, _ = prove_source('''
A sentiment is one of positive, neutral or negative.
Let note be "Mixed feedback.".
Recognize the sentiment of note with at least 65% confidence and let mood be the result and let confidence be the likelihood.
Set confidence to 0%.
If mood is not nothing:
  In every case, confidence is at least 65%.
''')
        self.assertEqual(results[0].status, "fails")

    def test_zero_total_judge_distribution_can_produce_zero_likelihood(self):
        recognized = '''
A sentiment is one of positive, neutral or negative.
Let note be "Mixed feedback.".
Recognize the sentiment of note and let mood be the result and let confidence be the likelihood.
Say confidence.
'''
        judged = '''
A rating is one of low, medium or high.
Let note be "Mixed feedback.".
Judge "Rate it" about the note and let rating (rating) be the verdict and confidence (percent) be the likelihood.
Say confidence.
'''
        zero_chances = {"positive": 0, "neutral": 0, "negative": 0}
        outputs = []
        compile_source(recognized).run(out=outputs.append, judge=lambda *_: zero_chances)
        self.assertEqual(outputs, ["0%"])

        outputs = []
        compile_source(judged).run(out=outputs.append, judge=lambda *_: {"low": 0, "medium": 0, "high": 0})
        self.assertEqual(outputs, ["0%"])

    def test_zero_total_judge_does_not_prove_a_positive_likelihood_floor(self):
        recognized = '''
A sentiment is one of positive, neutral or negative.
To inspect a note (text):
  Recognize the sentiment of the note and let mood be the result and let confidence be the likelihood.
  In every case, confidence is at least 33%.
'''
        judged = '''
A rating is one of low, medium or high.
To inspect a note (text):
  Judge "Rate it" about the note and let rating (rating) be the verdict and confidence (percent) be the likelihood.
  In every case, confidence is at least 33%.
'''
        for source in (recognized, judged):
            results, _, _ = prove_source(source)
            self.assertEqual(results[0].status, "fails")

    def test_judge_recognition_and_extraction_failures_caught_by_try_do_not_break_never_fails(self):
        recognized = '''
A sentiment is one of positive, neutral or negative.
To inspect safely:
  This verb never fails.
  Let note be "Mixed feedback.".
  Try:
    Recognize the sentiment of note with at least 65% confidence and let mood be the result.
  If that fails:
    Say "no judge".
Inspect safely.
'''
        extracted = '''
An invoice info is a record with:
  an amount (USD).
To extract safely:
  This verb never fails.
  Let raw be "Invoice for $250.".
  Try:
    Extract an invoice info from raw and let found be the result.
  If that fails:
    Say "no model".
Extract safely.
'''
        judged = '''
A rating is one of low, medium or high.
To sample:
  This verb never fails.
  Let note be "Mixed feedback.".
  Try:
    Judge "Rate it" about the note and let rating (rating) be the verdict.
  If that fails:
    Say "no judge".
Sample.
'''
        for source, expected in ((recognized, "no judge"), (extracted, "no model"), (judged, "no judge")):
            results, _, _ = prove_source(source)
            self.assertEqual(results[0].status, "holds")
            output = []
            compile_source(source).run(out=output.append)
            self.assertEqual(output, [expected])

    def test_uncaught_recognition_and_extraction_break_never_fails(self):
        recognized = '''
A sentiment is one of positive, neutral or negative.
To inspect:
  This verb never fails.
  Let note be "Mixed feedback.".
  Recognize the sentiment of note with at least 65% confidence and let mood be the result.
'''
        extracted = '''
An invoice info is a record with:
  an amount (USD).
To gather:
  This verb never fails.
  Let raw be "Invoice for $250.".
  Extract an invoice info from raw and let found be the result.
'''
        judged = '''
A rating is one of low, medium or high.
To inspect:
  This verb never fails.
  Let note be "Mixed feedback.".
  Judge "Rate it" about the note and let rating (rating) be the verdict.
'''
        for source in (recognized, extracted, judged):
            results, _, _ = prove_source(source)
            self.assertEqual(results[0].status, "fails")

    def test_semantic_filter_failure_is_recorded_and_a_try_catches_it(self):
        definitely_empty = '''
An article has a status (text).
To find useful articles:
  This verb never fails.
  Let candidates be an empty list of articles.
  Let matches be candidates where:
    The article's status is "published".
    According to a judge, the article is useful with at least 80% confidence.
    Judge at most 1 articles.
'''
        uncaught = '''
An article has a status (text).
There is an article called Alpha whose status is "published".
Let candidates be a list of Alpha.
To find useful articles:
  This verb never fails.
  Let matches be candidates where:
    The article's status is "published".
    According to a judge, the article is useful with at least 80% confidence.
    Judge at most 1 articles.
'''
        caught = '''
An article has a status (text).
There is an article called Alpha whose status is "published".
Let candidates be a list of Alpha.
To find useful articles:
  This verb never fails.
  Try:
    Let matches be candidates where:
      The article's status is "published".
      According to a judge, the article is useful with at least 80% confidence.
      Judge at most 1 articles.
  If that fails:
    Say "failed".
'''
        self.assertEqual(prove_source(uncaught)[0][0].status, "fails")
        self.assertEqual(prove_source(caught)[0][0].status, "holds")
        self.assertEqual(prove_source(definitely_empty)[0][0].status, "holds")

    def test_declared_unknown_choice_is_a_value_and_not_the_absent_result(self):
        results, _, _ = prove_source('''
A sentiment is one of positive, negative or unknown.
Let note be "Unclear feedback.".
Recognize the sentiment of note with at least 65% confidence and let mood be the result.
In every case, mood is one of unknown or positive or negative.
''')
        self.assertEqual([result.status for result in results], ["holds"])

    def test_every_multilabel_result_is_from_its_declared_choice_set(self):
        results, _, _ = prove_source('''
A topic is one of billing, delivery or support.
Let note be "A late parcel and a wrong charge.".
Recognize all applicable topics in note with at least 60% confidence and let found topics be the result.
In every case, for every topic in found topics, topic is one of billing or delivery or support.
''')
        self.assertEqual([result.status for result in results], ["holds"])

    def test_grounded_offsets_are_bounded_only_when_the_value_is_present(self):
        source = '''
An invoice info is a record with:
  an amount (USD).
Let raw be "Invoice for $250.".
Extract an invoice info from raw and let found be the result.
If found's amount's value is not nothing:
  In every case, found's amount's start is at least 1.
  In every case, found's amount's start is at most found's amount's end.
  In every case, found's amount's end is at most the length of raw.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"] * 3)

        results, _, _ = prove_source(source.replace(
            "found's amount's start is at least 1",
            "found's amount's start is less than 1",
        ))
        self.assertEqual(results[0].status, "fails")


if __name__ == "__main__":
    unittest.main()
