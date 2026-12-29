import pathlib
import tokenize
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent / "englishscript"


def unreadable(path):
    """The lines whose f-strings Python 3.10 and 3.11 can't read: they reuse the outer quote, or hold a backslash."""
    outer, found = [], []
    with open(path, "rb") as source:
        for token in tokenize.tokenize(source.readline):
            name = tokenize.tok_name[token.type]
            quote = token.string.lstrip("rRfFbBuU")
            if name == "FSTRING_START":
                if any(quote == each or len(each) == 1 and each in quote for each in outer):
                    found.append(token.start[0])
                outer.append(quote)
            elif name == "FSTRING_END":
                outer.pop()
            elif outer and (name == "COMMENT" or name == "STRING" and (
                    quote.startswith(outer[-1]) or len(outer[-1]) == 1 and outer[-1] in quote or "\\" in token.string)):
                found.append(token.start[0])
    return found


class OlderPythons(unittest.TestCase):
    def test_every_supported_python_can_read_the_source(self):
        found = {str(path.relative_to(ROOT)): lines for path in sorted(ROOT.rglob("*.py")) if (lines := unreadable(path))}
        self.assertEqual(found, {}, "pyproject.toml supports Python 3.10")


if __name__ == "__main__":
    unittest.main()
