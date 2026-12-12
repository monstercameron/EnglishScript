import unittest

from englishscript.describe import build_certificate


def source_with_semantic_filter(*, row_limit=True):
    query = [
        "    Let matches be all articles where:",
        '      The article\'s status is "published".',
        '      According to a judge, the article is useful with at least 80% confidence.',
    ]
    if row_limit:
        query.append("      Judge at most 2 articles.")
    return "\n".join([
        "EnglishScript 1.17.",
        "An article has a status (text).",
        'There is an article called A0 whose status is "published".',
        'There is an article called A1 whose status is "draft".',
        "An allowance called Research has a limit of $1.",
        "Try:",
        "  Within an allowance of $0.04 from Research:",
        *query,
        "    In every case, for every candidate in matches, candidate's status is \"published\".",
        '    Say "finished".',
        "If that fails because of an exhausted allowance:",
        '  Say "refused".',
    ])


class SemanticFilterCertificateTests(unittest.TestCase):
    def test_certificate_tags_query_heading_under_try_and_allowance(self):
        source = source_with_semantic_filter(row_limit=False)
        certificate = build_certificate(source)

        self.assertEqual(len(certificate.empirical), 1)
        item = certificate.empirical[0]
        self.assertEqual(item["category"], "semantic_filter")
        self.assertEqual(item["line"], 8)
        self.assertEqual(item["claim"], "Let matches be all articles where:")
        self.assertIn("model judgement", item["detail"])
        self.assertEqual(certificate.unconditional[0]["claim"],
                         "In every case, for every candidate in matches, candidate's status is \"published\".")
        self.assertNotIn("A0", repr(certificate.empirical))
        self.assertNotIn("A1", repr(certificate.empirical))

    def test_row_cap_is_not_misreported_as_a_second_judgement(self):
        source = source_with_semantic_filter(row_limit=True)
        certificate = build_certificate(source)

        self.assertEqual(len(certificate.empirical), 1)
        self.assertEqual(certificate.empirical[0]["category"], "semantic_filter")
        self.assertEqual(certificate.empirical[0]["line"], 8)
        self.assertEqual(certificate.empirical[0]["claim"], "Let matches be all articles where:")
        self.assertNotIn("Judge at most", repr(certificate.empirical))
        self.assertNotIn("A0", repr(certificate.empirical))
        self.assertNotIn("A1", repr(certificate.empirical))
        self.assertEqual(certificate.unconditional[0]["claim"],
                         "In every case, for every candidate in matches, candidate's status is \"published\".")


if __name__ == "__main__":
    unittest.main()
