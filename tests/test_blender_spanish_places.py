import re
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript._editor_phrases import signatures, tokens
from englishscript._languages import lower_with_map
from englishscript._reading import read_at

HEADER = "Este programa está escrito en español.\n"
EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def said(source, english, *, whole=False, glossary=None, nth=0):
    """The author's words for the nth place of some words of the translation, with their line."""
    lowered = lower_with_map(source, glossary=glossary)
    at = [found.start() for found in re.finditer(re.escape(english), lowered.source)][nth]
    find = lowered.source_map.locate_whole if whole else lowered.source_map.locate
    span = find(at, len(english))
    if span is None:
        return None
    return span.line, source.splitlines()[span.line - 1][span.column:span.column + span.width]


class Places(unittest.TestCase):
    def test_names_types_and_the_words_between_them(self):
        source = HEADER + "Sea tarifas (lista de dinero) igual a una lista de $2.00 y $3.00.\nQuite $3.00 de tarifas.\n"
        for english, spanish in (("Let", "Sea"), ("tarifas", "tarifas"), ("the tarifas", "tarifas"),
                                 ("list of money", "lista de dinero"), ("be", "igual a"),
                                 ("a list of", "una lista de"), ("and", "y")):
            with self.subTest(english):
                self.assertEqual(said(source, english), (2, spanish))
        self.assertEqual(said(source, "from"), (3, "de"))

    def test_a_header_has_a_place_for_each_role(self):
        source = HEADER + "Para subir un precio (dinero) con un ajuste (dinero):\n  Diga precio.\n"
        self.assertEqual(said(source, "subir"), (2, "subir"))
        self.assertEqual(said(source, "a precio"), (2, "un precio"))
        self.assertEqual(said(source, "with"), (2, "con"))
        self.assertEqual(said(source, "an ajuste (money"), (2, "un ajuste (dinero"))

    def test_a_property_stands_before_its_owner(self):
        source = (HEADER + "Un producto tiene un precio (dinero).\nEl precio de un producto nunca es menor que $0.00.\n"
                  "Hay un producto llamado Alpha cuyo precio es $5.00.\nFije el precio de Alpha a $9.00.\n")
        self.assertEqual(said(source, "Alpha's precio"), (5, "precio de Alpha"))
        self.assertEqual(said(source, "Set"), (5, "Fije"))
        self.assertEqual(said(source, "is never less than"), (3, "nunca es menor que"))

    def test_each_opening_line_of_a_statement_is_its_own(self):
        source = HEADER + ('Si 1 es 2:\n  Diga "a".\nSi no:\n  Diga "b".\nIntente:\n  Diga "c".\nSi eso falla:\n'
                           '  Diga "d".\nDe cualquier manera:\n  Diga "e".\nSea n (número) igual a 0.\n'
                           "Repita 2 veces:\n  En cada ronda, n es al menos 0.\n  Fije n a n más 1.\n")
        for english, place in (("Otherwise:", (4, "Si no:")), ("If that fails:", (8, "Si eso falla:")),
                               ("Either way:", (10, "De cualquier manera:")), ("Each time round", (14, "En cada ronda"))):
            with self.subTest(english):
                line, words = said(source, english)
                self.assertEqual((line, words.rstrip(":")), (place[0], place[1].rstrip(":")))

    def test_glossary_names_and_plurals_are_found_in_their_own_spelling(self):
        glossary = {"amount": {"es": "monto", "gender": "m"}}
        source = HEADER + "Sea monto (número) igual a 2.\nDiga monto más 1.\n"
        self.assertEqual(said(source, "amount", glossary=glossary), (2, "monto"))
        self.assertEqual(said(source, "amount", glossary=glossary, nth=1), (3, "monto"))

    def test_a_role_named_like_its_type_keeps_the_two_apart(self):
        source = HEADER + "Un producto tiene un precio (dinero).\nPara subir un producto (producto):\n  Diga 1.\n"
        lowered = lower_with_map(source)
        start = lowered.source.index("To subir a producto (producto)") + len("To subir a ")
        name, kind = (lowered.source_map.locate(at, len("producto")) for at in (start, start + len("producto (")))
        header = source.splitlines()[2]
        self.assertEqual((name.column, kind.column), (header.index("producto"), header.index("(producto") + 1))

    def test_part_of_a_phrase_is_never_called_the_whole(self):
        source = HEADER + 'Diga "uno dos".\nDiga 1 más 2.\n'
        self.assertIsNone(said(source, "uno", whole=True))
        self.assertEqual(said(source, '"uno dos"', whole=True), (2, '"uno dos"'))
        self.assertEqual(said(source, "1 + 2", whole=True), (3, "1 más 2"))

    def test_controlled_english_words_stand_where_they_were_written(self):
        source = (EXAMPLES / "tienda_en.english").read_text(encoding="utf-8")
        lowered = lower_with_map(source, "en", folder=EXAMPLES)
        rows, checked = source.splitlines(), 0
        for word in re.finditer(r"[^\W\d_]+", lowered.source):
            span = lowered.source_map.locate_whole(word.start(), len(word[0]))
            if span is None or word[0].lower() in ("the", "a", "an"):
                continue
            there = rows[span.line - 1][span.column:span.column + span.width]
            with self.subTest(word[0], line=span.line):
                self.assertEqual(re.sub(r"\Athe ", "", there.casefold()), word[0].casefold())
            checked += 1
        self.assertGreater(checked, 200)


class Tools(unittest.TestCase):
    PROGRAM = (HEADER + "Para subir un precio (dinero) con un ajuste (dinero):\n  Diga precio más ajuste.\n"
               "Subir $1.00 con $2.00.\n")

    def test_a_refusal_points_at_the_value_that_does_not_fit(self):
        for sentence, wrong in (('Sea total (número) igual a "x".', '"x"'),
                                ('Subir $1.00 con "tres".', '"tres"'),
                                ("Agregue 4 a tarifas.", "4")):
            source = self.PROGRAM + "Sea tarifas (lista de dinero) igual a una lista de $2.00.\n" + sentence + "\n"
            with self.subTest(sentence), self.assertRaises(EnglishError) as caught:
                compile_source(source)
            error = caught.exception
            self.assertEqual(sentence[error.col:error.col + error.width], wrong)

    def test_translated_words_are_coloured(self):
        found = [(self.PROGRAM.splitlines()[line][start:end], sort) for line, start, end, sort, _ in tokens(self.PROGRAM)
                 if line == 1]
        for expected in (("subir", "function"), ("precio", "parameter"), ("dinero", "type"), ("ajuste", "parameter")):
            self.assertIn(expected, found)

    def test_help_follows_the_role_in_spanish(self):
        for column, active in ((8, 0), (17, 1)):
            with self.subTest(column):
                self.assertEqual([item["active"] for item in signatures(self.PROGRAM, 4, column)], [active])

    def test_a_reading_quotes_the_author(self):
        shown = str(read_at(self.PROGRAM, 4))
        self.assertIn("'text': 'con'", shown)
        self.assertNotIn("'text': 'with'", shown)


if __name__ == "__main__":
    unittest.main()
