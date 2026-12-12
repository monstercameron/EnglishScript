import re
import tempfile
import unittest
from pathlib import Path

from englishscript._decision_view import _sign_human_review, render_decision
from englishscript.compiler import compile_file


class SignedReviewAttributionTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "pricing.english"
        self.path.write_text(
            'To assess:\n  If 201 is more than 200:\n    Stop.\n  Say "Continue.".\n',
            encoding="utf-8",
        )
        self.program = compile_file(self.path)
        self.key = b"test-only trusted reviewer key material"
        self.trust = {"reviewer@example.test": self.key}

    def tearDown(self):
        self.folder.cleanup()

    def signed_review(self, page, **changes):
        digests = re.findall(r"<code>([0-9a-f]{64})</code>", page)
        self.assertEqual(len(digests), 2)
        payload = {
            "reviewer": "reviewer@example.test",
            "decision": "assess",
            "reviewed_at": "2026-12-12T12:00:00Z",
            "source_digest": digests[0],
            "evidence_digest": digests[1],
        }
        payload.update(changes)
        return _sign_human_review(payload, self.key)

    def test_trusted_signature_is_tied_to_current_decision_and_digests(self):
        page = render_decision(self.program, "assess")
        review = self.signed_review(page)
        reviewed = render_decision(
            self.program, "assess", human_reviews=[review], trusted_reviewers=self.trust
        )
        self.assertIn("reviewer@example.test · reviewed 2026-12-12T12:00:00Z", reviewed)
        self.assertIn("valid signature from a configured trusted reviewer", reviewed)
        self.assertNotIn("review entries were rejected", reviewed)

    def test_untrusted_and_tampered_attributions_are_rejected(self):
        page = render_decision(self.program, "assess")
        valid = self.signed_review(page)
        untrusted = render_decision(
            self.program, "assess", human_reviews=[valid], trusted_reviewers={}
        )
        self.assertNotIn("reviewer@example.test · reviewed", untrusted)
        self.assertIn("1 review entry was rejected", untrusted)

        tampered = dict(valid, reviewed_at="2030-01-01T00:00:00Z")
        forged = render_decision(
            self.program, "assess", human_reviews=[tampered], trusted_reviewers=self.trust
        )
        self.assertNotIn("reviewer@example.test · reviewed", forged)
        self.assertIn("1 review entry was rejected", forged)

    def test_stale_source_withholds_previously_signed_attribution(self):
        page = render_decision(self.program, "assess")
        review = self.signed_review(page)
        self.path.write_text(
            self.path.read_text(encoding="utf-8").replace("more than 200", "more than 250"),
            encoding="utf-8",
        )
        stale = render_decision(
            self.program, "assess", human_reviews=[review], trusted_reviewers=self.trust
        )
        self.assertIn("Stale source detected", stale)
        self.assertIn("Human reviews are withheld", stale)
        self.assertNotIn("reviewer@example.test · reviewed", stale)

    def test_signature_from_trusted_reviewer_with_old_evidence_digest_is_rejected(self):
        page = render_decision(self.program, "assess")
        review = self.signed_review(page, evidence_digest="0" * 64)
        stale_evidence = render_decision(
            self.program, "assess", human_reviews=[review], trusted_reviewers=self.trust
        )
        self.assertNotIn("reviewer@example.test · reviewed", stale_evidence)
        self.assertIn("1 review entry was rejected", stale_evidence)


if __name__ == "__main__":
    unittest.main()
