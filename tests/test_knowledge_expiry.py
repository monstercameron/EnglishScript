import unittest
from englishscript import prove_source


class KnowledgeWaitHelperTests(unittest.TestCase):
    def test_waiting_helper_does_not_preserve_positive_ttl_proof(self):
        source = '''To pass time:
  Wait for 2 days.
Let debt be known no from "report" for 1 day.
Pass time.
In every case, debt is current.
'''
        results, _, _ = prove_source(source)
        claim = next(result for result in results if result.line is not None
                     and result.line.text.strip() == "In every case, debt is current.")
        self.assertNotEqual(claim.status, "holds")

    def test_nonwaiting_helper_keeps_positive_ttl_proof(self):
        source = '''To pass time:
  Say "done".
Let debt be known no from "report" for 1 day.
Pass time.
In every case, debt is current.
'''
        results, _, _ = prove_source(source)
        claim = next(result for result in results if result.line is not None
                     and result.line.text.strip() == "In every case, debt is current.")
        self.assertEqual(claim.status, "holds")


if __name__ == "__main__":
    unittest.main()
