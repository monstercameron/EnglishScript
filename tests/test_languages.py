import json
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import unittest

from englishscript._languages import (
    CHAPTER_HEADERS,
    ControlledLanguageError,
    LANGUAGE_HEADERS,
    SPANISH_CATEGORIES,
    SPANISH_RULES,
    detect_language,
    format_source,
    lower_with_map,
    parse,
    render,
    translate_source,
)
from englishscript._languages.ir import (
    AdjectiveComputedDecl,
    AdjectiveStoredDecl,
    AnswerRef,
    Arithmetic,
    AssertCondition,
    AssertEqual,
    BoolLiteral,
    ChapterShares,
    Comparison,
    ControlStmt,
    CountKind,
    DateLiteral,
    Decimal,
    EmptyList,
    EmptyMap,
    EmptySet,
    ExampleStmt,
    FailStmt,
    FieldRead,
    ForEach,
    ForEachInList,
    HasAdjective,
    IfStmt,
    InstanceDecl,
    Integer,
    KindDecl,
    KindRule,
    Let,
    ListAdd,
    ListFirst,
    ListItem,
    ListJoin,
    ListLast,
    ListLength,
    ListLiteral,
    ListRemove,
    ListSetItem,
    ListTotal,
    Logical,
    MapGet,
    MapKeys,
    MapLength,
    MapRemoveEntry,
    MapSetEntry,
    MapValues,
    Membership,
    Money,
    Name,
    Negate,
    PriorValue,
    ProblemText,
    Program,
    Property,
    RecordDecl,
    RecordValue,
    RepeatStmt,
    ReturnAnswer,
    Say,
    SetAdjective,
    SetField,
    SetLiteral,
    SetVar,
    Template,
    Text,
    TryStmt,
    UseChapter,
    VerbCall,
    VerbDecl,
    VerbPromise,
    VerbRole,
    WheneverStmt,
    WhileStmt,
    WorkOut,
    WorkOutDecl,
    list_type,
    map_type,
    set_type,
)
from englishscript.compiler import compile_source, prove_source
from englishscript.lexer import CATEGORIES, EnglishError, RULES
from englishscript.linter import lint, tally
from englishscript.server import Server


ROOT = Path(__file__).resolve().parents[1]

TIENDA_GLOSSARY = {
    "product": {"en": "product", "es": "producto", "gender": "m"},
    "price": {"en": "price", "es": "precio", "gender": "m"},
    "stock": {"en": "stock", "es": "inventario", "gender": "m"},
    "net": {"en": "net", "es": "neto", "gender": "m"},
    "discount": {"en": "discount", "es": "rebaja", "gender": "f"},
    "result": {"en": "result", "es": "resultado", "gender": "m"},
    "raise": {"en": "raise", "es": "subir"},
    "item": {"en": "item", "es": "articulo", "gender": "m"},
    "adjustment": {"en": "adjustment", "es": "ajuste", "gender": "m"},
    "check": {"en": "check", "es": "validar"},
    "amount": {"en": "amount", "es": "monto", "gender": "m"},
    "fees": {"en": "fees", "es": "tarifas", "gender": "f", "number": "p"},
    "summary": {"en": "summary", "es": "listado", "gender": "m"},
    "rounds": {"en": "rounds", "es": "rondas", "gender": "f", "number": "p"},
    "savings": {"en": "savings", "es": "ahorro", "gender": "m"},
    "tags": {"en": "tags", "es": "etiquetas", "gender": "f", "number": "p"},
    "tag": {"en": "tag", "es": "etiqueta", "gender": "f"},
    "verdict": {"en": "verdict", "es": "veredicto", "gender": "m"},
}

GREMIO_GLOSSARY = {
    "knight": {"en": "knight", "es": "caballero", "gender": "m"},
    "courage": {"en": "courage", "es": "valor", "gender": "m"},
    "purse": {"en": "purse", "es": "bolso", "gender": "m"},
    "brave": {"en": "brave", "es": "valiente"},
    "seasoned": {"en": "seasoned", "es": "veterano"},
    "reward": {"en": "reward", "es": "premiar"},
    "hero": {"en": "hero", "es": "heroe", "gender": "m"},
    "coin": {"en": "coin", "es": "moneda", "gender": "f"},
    "tags": {"en": "tags", "es": "etiquetas", "gender": "f", "number": "p"},
    "scores": {"en": "scores", "es": "puntajes", "gender": "m", "number": "p"},
    "anaScore": {"en": "anaScore", "es": "notaAna", "gender": "f"},
    "key": {"en": "key", "es": "clave", "gender": "f"},
}

RANDOM_GLOSSARY = {
    "product": {"en": "product", "es": "producto", "gender": "m"},
    "price": {"en": "price", "es": "precio", "gender": "m"},
    "stock": {"en": "stock", "es": "inventario", "gender": "m"},
    "label": {"en": "label", "es": "etiqueta", "gender": "f"},
    "featured": {"en": "featured", "es": "destacado"},
    "costly": {"en": "costly", "es": "costoso"},
    "box": {"en": "box", "es": "caja", "gender": "f"},
    "bump": {"en": "bump", "es": "ajustar"},
    "item": {"en": "item", "es": "articulo", "gender": "m"},
    "delta": {"en": "delta", "es": "cambio", "gender": "m"},
    "bonus": {"en": "bonus", "es": "bono", "gender": "m"},
    "base": {"en": "base", "es": "base", "gender": "f"},
    "extra": {"en": "extra", "es": "adicional", "gender": "m"},
    "subtotal": {"en": "subtotal", "es": "subtotal", "gender": "m"},
    "guard": {"en": "guard", "es": "vigilar"},
    "limit": {"en": "limit", "es": "limite", "gender": "m"},
    "nums": {"en": "nums", "es": "numeros", "gender": "m", "number": "p"},
    "words": {"en": "words", "es": "palabras", "gender": "f", "number": "p"},
    "badges": {"en": "badges", "es": "insignias", "gender": "f", "number": "p"},
    "tallymap": {"en": "tallymap", "es": "tabla", "gender": "f"},
    "kvar": {"en": "kvar", "es": "clave", "gender": "f"},
    "vvar": {"en": "vvar", "es": "dato", "gender": "m"},
    "flag": {"en": "flag", "es": "bandera", "gender": "f"},
    "counter": {"en": "counter", "es": "contador", "gender": "m"},
    "entry": {"en": "entry", "es": "entrada", "gender": "f"},
    "joined": {"en": "joined", "es": "cadena", "gender": "f"},
    "saved": {"en": "saved", "es": "guardado", "gender": "m"},
    "day": {"en": "day", "es": "dia", "gender": "m"},
    "crate": {"en": "crate", "es": "cajon", "gender": "m"},
    "seen": {"en": "seen", "es": "visto", "gender": "m"},
}

ENGLISH_SCAFFOLDING = (
    "Grammar (",
    "Vocabulary (",
    "Punctuation (",
    "Layout (",
    "Kinds of value (",
    "Promises (",
    "While running (",
    "Meaning (",
    "Capital letters (",
    "Spelling (",
    "Style (",
    "The rule:",
    "(See section",
    "For example:",
    "Did you mean",
    "In fact,",
    "Write:",
    "a suggestion",
    "(while doing",
    "Nothing to mend",
    "things to mend",
    "thing to mend",
)


def _assert_no_english_scaffolding(test: unittest.TestCase, rendered: str, context: str):
    for phrase in ENGLISH_SCAFFOLDING:
        test.assertNotIn(phrase, rendered, f"English phrase {phrase!r} leaked for {context}:\n{rendered}")
    test.assertIsNone(
        re.search(r"\((?:[^)]*,\s*)?line \d+", rendered),
        f"English 'line N' leaked for {context}:\n{rendered}",
    )
    for key, (_cat, rule_en, _see) in RULES.items():
        if key in SPANISH_RULES:
            test.assertNotIn(rule_en, rendered, f"English rule {key!r} leaked for {context}:\n{rendered}")


def _gen_num(rng: random.Random, depth: int) -> object:
    if depth <= 0:
        pick = rng.choice(["int", "dec", "neg", "var"])
        if pick == "int":
            return Integer(rng.randint(1, 12))
        if pick == "dec":
            return Decimal(f"{rng.randint(0, 5)}.{rng.randint(1, 9)}")
        if pick == "neg":
            return Negate(Integer(rng.randint(1, 8)))
        return Name("counter")
    op = rng.choice(["+", "-", "*"])
    return Arithmetic(op, _gen_num(rng, depth - 1), _gen_num(rng, depth - 1))


def _generate_extended_program(rng: random.Random, seed_index: int) -> Program:
    n_items = rng.randint(2, 4)
    num_items = tuple(Integer(rng.randint(1, 15)) for _ in range(n_items))
    added_val = Integer(rng.randint(1, 15))
    removed_val = rng.choice(num_items)
    replace_val = Integer(rng.randint(2, 20))
    repeat_times = rng.randint(1, 3)
    while_cap = repeat_times + rng.randint(1, 3)
    op = rng.choice(["==", "!=", ">", "<", ">=", "<="])
    join_op = rng.choice(["and", "or"])
    use_always_rule = seed_index % 2 == 0
    use_either_way = seed_index % 2 == 1
    flag_lit = BoolLiteral(seed_index % 2 == 0)

    stmts = (
        RecordDecl("box", (Property("label", "text"), Property("price", "money"))),
        KindDecl("product", (Property("price", "money"), Property("stock", "number"), Property("label", "text"))),
        AdjectiveStoredDecl("product", "featured"),
        AdjectiveComputedDecl("product", "costly", Comparison(">=", FieldRead("product", "price"), Money(800))),
        KindRule("product", "price", "at_least", Money(0), always=use_always_rule),
        KindRule("product", "stock", "at_least", Integer(0), always=not use_always_rule),
        InstanceDecl("product", "Alpha", (("price", Money(rng.randint(400, 1200))), ("stock", Integer(rng.randint(1, 5))), ("label", Text("tea")))),
        InstanceDecl("product", "Beta", (("price", Money(rng.randint(400, 1200))), ("stock", Integer(rng.randint(0, 4))), ("label", Text("coffee")))),
        Let("seen", Integer(0), "number"),
        WheneverStmt(
            "product",
            None,
            "becomes",
            "featured",
            (SetVar("seen", Arithmetic("+", Name("seen"), Integer(1))),),
        ),
        WorkOutDecl(
            "bonus",
            "base",
            None,
            "money",
            "money",
            (VerbRole("with", "extra", "money"),),
            (
                VerbPromise("value_requires", Logical("and", Comparison(">=", Name("base"), Money(0)), Comparison(">=", Name("extra"), Money(0)))),
                VerbPromise("by_end", Comparison(">=", AnswerRef(), Money(0))),
            ),
            (
                Let("subtotal", Arithmetic("+", Name("base"), Name("extra")), "money"),
                ReturnAnswer(Name("subtotal")),
            ),
        ),
        VerbDecl(
            "bump",
            (VerbRole(None, "item", "product"), VerbRole("with", "delta", "money")),
            (
                VerbPromise("never_fails"),
                VerbPromise("no_external"),
                VerbPromise("requires", Logical("and", Comparison(">=", FieldRead("item", "price"), Money(0)), Comparison(">=", Name("delta"), Money(0)))),
                VerbPromise("by_end", Comparison("==", FieldRead("item", "price"), Arithmetic("+", PriorValue(FieldRead("item", "price")), Name("delta")))),
            ),
            (
                SetField("item", "price", Arithmetic("+", FieldRead("item", "price"), Name("delta"))),
            ),
        ),
        VerbDecl(
            "guard",
            (VerbRole(None, "limit", "number"),),
            (),
            (
                IfStmt(Comparison("<", Name("limit"), Integer(1)), (FailStmt(Text("too small")),)),
                ControlStmt("stop"),
            ),
        ),
        SetAdjective(Name("Alpha"), "featured", False),
        Let("crate", RecordValue("box", (("label", Text("fragile {ok}")), ("price", Money(350)))), "box"),
        Let("day", DateLiteral(rng.choice(["2026-01-10", "2026-06-15", "2026-11-20"])), "date"),
        Let("flag", flag_lit, "yes or no"),
        Let("counter", Integer(0), "number"),
        Let("nums", ListLiteral(num_items), list_type("number")),
        Let("words", EmptyList("text"), list_type("text")),
        Let("badges", SetLiteral((Text("a"), Text("b"), Text("a"))), set_type("text")),
        ListAdd(Text("c"), Name("badges")),
        ListRemove(Text("b"), Name("badges")),
        Let("tallymap", EmptyMap("text", "number"), map_type("text", "number")),
        MapSetEntry(Text("k1"), Name("tallymap"), Integer(rng.randint(1, 9))),
        MapSetEntry(Text("k2"), Name("tallymap"), Integer(rng.randint(1, 9))),
        MapRemoveEntry(Text("k2"), Name("tallymap")),
        ListAdd(added_val, Name("nums")),
        ListRemove(removed_val, Name("nums")),
        ListSetItem(Integer(1), Name("nums"), replace_val),
        ListAdd(Text("x"), Name("words")),
        ListAdd(Text("y"), Name("words")),
        Let("joined", ListJoin(Name("words"), Text("-")), "text"),
        Say(Template((
            "W=", Name("joined"),
            " len=", ListLength(Name("nums")),
            " sum=", ListTotal(Name("nums")),
            " first=", ListFirst(Name("nums"), Integer(0)),
            " last=", ListLast(Name("nums"), Integer(0)),
            " idx1=", ListItem(Integer(1), Name("nums"), Integer(0)),
            " setn=", ListLength(Name("badges")),
            " mapn=", MapLength(Name("tallymap")),
            " featn=", CountKind("product", "featured"),
            " seen=", Name("seen"),
        ))),
        VerbCall("bump", ((None, Name("Alpha")), ("with", Money(rng.randint(50, 300))))),
        Let("saved", WorkOut("bonus", Money(500), (("with", Money(250)),)), "money"),
        Say(Template(("Box ", FieldRead("crate", "label"), " saved=", Name("saved"), " day=", Name("day"), " flag=", Name("flag")))),
        RepeatStmt(
            Integer(repeat_times),
            (SetVar("counter", Arithmetic("+", Name("counter"), Integer(1))),),
            (Comparison(">=", Name("counter"), Integer(0)),),
        ),
        WhileStmt(
            Comparison("<", Name("counter"), Integer(while_cap)),
            (
                SetVar("counter", Arithmetic("+", Name("counter"), Integer(1))),
                IfStmt(Comparison("==", Name("counter"), Integer(while_cap)), (ControlStmt("stop_repeating"),)),
            ),
            (Comparison(">=", Name("counter"), Integer(0)),),
        ),
        IfStmt(
            Logical(
                join_op,
                HasAdjective(Name("Alpha"), "featured", False),
                Comparison(op, Name("counter"), _gen_num(rng, 1)),
            ),
            (Say(Name("counter")),),
            (Say(Integer(0)),),
        ),
        TryStmt(
            (VerbCall("guard", ((None, Integer(0)),)),),
            (Say(Template(("err:", ProblemText()))),),
            (Say(Text("always")),) if use_either_way else (),
        ),
        ForEach(
            "product",
            (Say(Template(("F:", Name("product"), ":", FieldRead("product", "price")))),),
            adjective="featured",
        ),
        ForEachInList("kvar", MapKeys(Name("tallymap")), (Say(Template(("K:", Name("kvar")))),)),
        ForEachInList("vvar", MapValues(Name("tallymap")), (Say(Template(("V:", Name("vvar")))),)),
        ForEachInList("entry", Name("badges"), (Say(Template(("S:", Name("entry")))),)),
        AssertCondition(Comparison(">=", Name("saved"), Money(0))),
        ExampleStmt(Comparison("==", Name("counter"), Integer(while_cap))),
        ExampleStmt(Membership(Text("k1"), Name("tallymap"), False)),
    )
    return Program(stmts)


class MultilingualFrontEndTests(unittest.TestCase):
    def test_header_detection_and_plain_english_passthrough(self):
        self.assertEqual(detect_language(LANGUAGE_HEADERS["es"] + "\nDiga 1.\n"), "es")
        self.assertEqual(detect_language(CHAPTER_HEADERS["es"] + "\nUn valor es un tipo de cosa.\n"), "es")
        self.assertEqual(detect_language("# comentario\n\n" + LANGUAGE_HEADERS["es"] + "\nDiga 1.\n"), "es")
        self.assertEqual(detect_language(LANGUAGE_HEADERS["en"] + "\nSay 1.\n"), "en")
        self.assertEqual(detect_language(CHAPTER_HEADERS["en"] + "\nA value is a kind of thing.\n"), "en")
        self.assertIsNone(detect_language('Say "ordinary EnglishScript".\n'))

        with self.assertRaises(ControlledLanguageError) as caught:
            parse(LANGUAGE_HEADERS["es"] + "\nDiga 1.\n", "en")
        self.assertIn("declares 'es'", str(caught.exception))

    def test_tienda_spanish_and_english_twins_share_tree_and_match_on_cli(self):
        es_path = ROOT / "examples" / "tienda_es.english"
        en_path = ROOT / "examples" / "tienda_en.english"
        es_src = es_path.read_text(encoding="utf-8")
        en_src = en_path.read_text(encoding="utf-8")

        es_tree = parse(es_src, "es", TIENDA_GLOSSARY)
        en_tree = parse(en_src, "en", TIENDA_GLOSSARY)
        self.assertEqual(es_tree, en_tree)

        es_printed = render(en_tree, "es", TIENDA_GLOSSARY, header=True)
        en_printed = render(es_tree, "en", TIENDA_GLOSSARY, header=False)
        self.assertEqual(parse(es_printed, "es", TIENDA_GLOSSARY), es_tree)
        self.assertEqual(parse(en_printed, "en", TIENDA_GLOSSARY), en_tree)

        run_es = subprocess.run(
            [sys.executable, "-m", "englishscript", str(es_path)],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        run_en = subprocess.run(
            [sys.executable, "-m", "englishscript", str(en_path)],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(run_es.returncode, 0, run_es.stderr)
        self.assertEqual(run_en.returncode, 0, run_en.stderr)
        self.assertEqual(run_es.stdout, run_en.stdout)
        self.assertIn("Tarifas (3): $1, $5, $4 | total=$10 | primero=$1", run_es.stdout)
        self.assertIn("Recuperado: monto < $1.00", run_es.stdout)

        prove_es = subprocess.run(
            [sys.executable, "-m", "englishscript", str(es_path), "--prove"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(prove_es.returncode, 0, prove_es.stderr)
        self.assertIn("6 held, 0 did not hold, 0 couldn't tell. 2 rules proved.", prove_es.stdout)
        self.assertIn("line 75: holds: En todos los casos, ahorro es $10.00.", prove_es.stdout)

        test_es = subprocess.run(
            [sys.executable, "-m", "englishscript", str(es_path), "--test"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(test_es.returncode, 0, test_es.stderr)
        self.assertIn("7 examples: 7 held, 0 did not.", test_es.stdout)
        self.assertIn("line 76: holds: Por ejemplo, el precio de Alpha es $8.00.", test_es.stdout)

        lint_es = subprocess.run(
            [sys.executable, "-m", "englishscript", str(es_path), "--lint"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(lint_es.returncode, 0, lint_es.stderr)
        self.assertIn("Nada que corregir", lint_es.stdout)

        translated_en = subprocess.run(
            [sys.executable, "-m", "englishscript", str(es_path), "--translate-to", "en"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(translated_en.returncode, 0, translated_en.stderr)
        self.assertTrue(translated_en.stdout.startswith(LANGUAGE_HEADERS["en"]))

    def test_gremio_adjectives_whenever_maps_sets_and_chapters_twins(self):
        es_path = ROOT / "examples" / "gremio_es.english"
        en_path = ROOT / "examples" / "gremio_en.english"
        chap_es = ROOT / "examples" / "caballeros.english"
        chap_en = ROOT / "examples" / "knights.english"

        chap_es_tree = parse(chap_es.read_text(encoding="utf-8"), "es", GREMIO_GLOSSARY)
        chap_en_tree = parse(chap_en.read_text(encoding="utf-8"), "en", GREMIO_GLOSSARY)
        self.assertEqual(chap_es_tree, chap_en_tree)

        es_tree = parse(es_path.read_text(encoding="utf-8"), "es", GREMIO_GLOSSARY, folder=es_path.parent)
        en_tree = parse(en_path.read_text(encoding="utf-8"), "en", GREMIO_GLOSSARY, folder=en_path.parent)
        self.assertEqual(es_tree.statements[1:], en_tree.statements[1:])

        run_es = subprocess.run(
            [sys.executable, "-m", "englishscript", str(es_path)],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        run_en = subprocess.run(
            [sys.executable, "-m", "englishscript", str(en_path)],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(run_es.returncode, 0, run_es.stderr)
        self.assertEqual(run_en.returncode, 0, run_en.stderr)
        self.assertEqual(run_es.stdout, run_en.stdout)
        self.assertIn("Ana ahora es valiente", run_es.stdout)
        self.assertIn("Caballero valiente: Ana ($25)", run_es.stdout)
        self.assertIn("Conjunto OK", run_es.stdout)
        self.assertIn("Ana=5, entradas=2", run_es.stdout)
        self.assertIn("Ana descansó", run_es.stdout)

        lint_es = subprocess.run(
            [sys.executable, "-m", "englishscript", str(es_path), "--lint"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(lint_es.returncode, 0, lint_es.stderr)
        self.assertIn("Nada que corregir", lint_es.stdout)

    def test_adjectives_whenever_maps_sets_chapters_round_trip_both_ways(self):
        en_prog_src = """This chapter shares only knight, brave, seasoned and reward.
Use the helpers chapter of the guild book.
A knight has a courage (number) and a purse (money).
A knight can be brave.
A knight is seasoned when the knight's courage is greater than 5.
There is a knight called Ana whose courage is 8 and whose purse is $20.00.
Whenever a knight becomes brave:
  Say "{the knight} brave".
Whenever Ana becomes not brave:
  Say "Ana calm".
Whenever Ana's purse changes:
  Say Ana's purse.
Now Ana is brave.
If Ana is brave and Ana is seasoned:
  Say the number of brave knights.
For each brave knight:
  Say the knight.
Let tags (set of text) be a set of "a" and "b".
Let emptyTags (set of numbers) be an empty set of numbers.
Add "c" to tags.
Remove "a" from tags.
Let scores (map from text to number) be an empty map from text to number.
Set the entry for "Ana" in scores to 10.
Say the entry for "Ana" in scores or else 0.
Say the number of entries in scores.
If "Ana" is in scores:
  Remove the entry for "Ana" from scores.
For each k in the keys of scores:
  Say k.
For each v in the values of scores:
  Say v.
"""
        glossary = {
            **GREMIO_GLOSSARY,
            "helpers": {"en": "helpers", "es": "ayudas", "gender": "f", "number": "p"},
            "guild": {"en": "guild", "es": "gremio", "gender": "m"},
            "emptyTags": {"en": "emptyTags", "es": "vacias", "gender": "f", "number": "p"},
            "k": {"en": "k", "es": "k", "gender": "m"},
            "v": {"en": "v", "es": "v", "gender": "m"},
        }
        tree = parse(en_prog_src, "en", glossary)
        es_rendered = render(tree, "es", glossary, header=True)
        self.assertIn("Un caballero puede ser valiente.", es_rendered)
        self.assertIn("Ahora Ana es valiente.", es_rendered)
        self.assertIn("Para cada caballero valiente:", es_rendered)
        self.assertIn("Cuando un caballero se vuelve valiente:", es_rendered)
        self.assertIn("Cuando Ana deja de ser valiente:", es_rendered)
        self.assertIn("Cuando el bolso de Ana cambia:", es_rendered)
        self.assertIn("Este capítulo comparte solo caballero, valiente, veterano y premiar.", es_rendered)
        self.assertIn("Use el capítulo ayudas del libro gremio.", es_rendered)
        self.assertIn("un mapa vacío de texto a número", es_rendered)
        self.assertIn('un conjunto de "a" y "b"', es_rendered)

        self.assertEqual(parse(es_rendered, "es", glossary), tree)
        en_back = render(parse(es_rendered, "es", glossary), "en", glossary)
        self.assertEqual(parse(en_back, "en", glossary), tree)

    def test_diga_expressions_dividido_por_and_helpful_errors(self):
        good = (
            "Este programa está escrito en español.\n"
            "Para mostrar un x (número): Diga x más 1.\n"
            'Para saludar un nombre (texto): Diga "Hola {nombre}".\n'
            "Diga 10 dividido por (2 más 3).\n"
            'Diga "Sin punto final"\n'
            "Mostrar 4.\n"
            'Saludar "Ana".\n'
        )
        out = []
        compile_source(good).run(out=out.append)
        self.assertEqual(out, ["2", "Sin punto final", "5", "Hola Ana"])

        bad_cases = (
            ("empty parens after dividido por", "Este programa está escrito en español.\nDiga 10 dividido por ().\n", "paréntesis"),
            ("missing por after dividido", "Este programa está escrito en español.\nDiga 10 dividido 2.\n", "por"),
            ("unknown word after Diga", "Este programa está escrito en español.\nDiga 10 raro 2.\n", "Diga"),
            ("missing value after Diga", "Este programa está escrito en español.\nDiga.\n", "Diga"),
            ("missing closing paren", "Este programa está escrito en español.\nDiga (10 más 2.\n", "paréntesis"),
            ("extra closing paren", "Este programa está escrito en español.\nDiga 10).\n", "paréntesis"),
            ("unclosed fill-in", 'Este programa está escrito en español.\nDiga "Hola {x".\n', "llave"),
            ("empty fill-in", 'Este programa está escrito en español.\nDiga "Hola {}".\n', "vacía"),
        )
        for label, src, expected in bad_cases:
            with self.subTest(label=label):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(src)
                rendered = caught.exception.render("prog.english")
                self.assertNotIn("ponga un punto entre instrucciones", rendered)
                self.assertIn(expected, rendered)
                _assert_no_english_scaffolding(self, rendered, label)

    def test_all_spanish_refusals_have_no_english_scaffolding_or_rules(self):
        self.assertEqual(set(SPANISH_CATEGORIES), set(CATEGORIES))
        compile_refusals = (
            ("outside grammar", "Calcula el doble de 5.\n"),
            ("missing period", "Sea x (número) igual a 5\n"),
            ("missing colon", "Si 1 es 1\n  Diga 1.\n"),
            ("bad indent", "Si 1 es 1:\nDiga 1.\n"),
            ("tabs", "Si 1 es 1:\n\tDiga 1.\n"),
            ("empty parens", "Diga 10 dividido por ().\n"),
            ("missing close paren", "Diga (1 más 2.\n"),
            ("extra close paren", "Diga 1).\n"),
            ("bad fill-in var", 'Sea x (número) igual a 1.\nDiga "Valor {desconocido}".\n'),
            ("unclosed fill-in", 'Diga "Hola {x".\n'),
            ("unmatched close brace", 'Diga "Hola }".\n'),
            ("bad quotes", 'Diga "sin cerrar.\n'),
            ("semicolon", "Diga 1; Diga 2.\n"),
            ("reserved var", "Sea más (número) igual a 1.\n"),
            ("unknown var", "Diga desconocido.\n"),
            ("unknown kind", "Hay un fantasma llamado X.\n"),
            ("unknown prop", "Un producto tiene un precio (dinero).\nHay un producto llamado A cuyo precio es $1.00.\nDiga el peso de A.\n"),
            ("unknown adj", "Un caballero tiene un valor (número).\nHay un caballero llamado Ana cuyo valor es 5.\nAhora Ana es valiente.\n"),
            ("computed adj now", "Un caballero tiene un valor (número).\nUn caballero es veterano cuando su valor es mayor que 5.\nHay un caballero llamado Ana cuyo valor es 8.\nAhora Ana es veterano.\n"),
            ("gender mismatch", 'Una caja tiene una etiqueta (texto).\nHay una caja llamado A cuya etiqueta es "x".\n'),
            ("uncontracted de el", "Un producto tiene un precio (dinero).\nPara cada producto:\n  Diga el precio de el producto.\n"),
            ("uncontracted a el", "Un producto tiene un precio (dinero).\nHay un producto llamado A cuyo precio es $1.00.\nSea p (dinero) igual a el precio de A.\n"),
            ("type mismatch", 'Sea x (número) igual a "hola".\n'),
            ("ordering text", 'Si "a" es menor que "b":\n  Diga 1.\n'),
            ("immutable record", "Una caja es un registro con un tamaño (número).\nSea c (caja) igual a una caja cuyo tamaño es 1.\nFije el tamaño de c a 2.\n"),
            ("missing try handler", "Intente:\n  Diga 1.\n"),
            ("broken promise", "Sea total (número) igual a 2 más 3.\nEn todos los casos, total es 6.\n"),
            ("broken external effect", "Para hablar un monto (número):\n  Este verbo no produce efectos externos.\n  Diga monto.\n"),
            ("missing workout answer", "Para calcular el bono (dinero) de un monto (dinero):\n  Si monto es mayor que $10.00:\n    La respuesta es $5.00.\n"),
            ("impure workout", "Para calcular el bono (número) de un monto (número):\n  Diga monto.\n  La respuesta es monto.\n"),
            ("missing chapter", "Use el capítulo inexistente.\n"),
        )
        for label, body in compile_refusals:
            src = "Este programa está escrito en español.\n\n" + body
            with self.subTest(stage="compile", label=label):
                with self.assertRaises(EnglishError) as caught:
                    compile_source(src, folder=ROOT / "examples")
                rendered = caught.exception.render("prog.english")
                self.assertIn("La regla:", rendered, rendered)
                self.assertIn("Ver sección", rendered, rendered)
                _assert_no_english_scaffolding(self, rendered, f"compile/{label}")

                problems = lint(src, folder=ROOT / "examples")
                self.assertTrue(problems, f"expected lint problem for {label}")
                lint_rendered = problems[0].render("prog.english") + "\n" + tally(problems, language="es")
                _assert_no_english_scaffolding(self, lint_rendered, f"lint/{label}")

        runtime_refusals = (
            ("div zero", "Sea d (número) igual a 0.\nDiga 10 entre d.\n"),
            ("broken rule", "Un producto tiene un precio (dinero).\nEl precio de un producto nunca es menor que $0.00.\nHay un producto llamado Alpha cuyo precio es $5.00.\nFije el precio de Alpha a -$1.00.\n"),
            ("failed example", "Por ejemplo, 1 es 2.\n"),
            ("uncaught fail", 'Falle porque "fallo directo".\n'),
        )
        for label, body in runtime_refusals:
            src = "Este programa está escrito en español.\n\n" + body
            with self.subTest(stage="run", label=label):
                prog = compile_source(src, prove=False)
                with self.assertRaises(EnglishError) as caught:
                    prog.run(out=lambda _text: None)
                rendered = caught.exception.render("prog.english")
                self.assertIn("En ejecución", rendered, rendered)
                self.assertIn("La regla:", rendered, rendered)
                _assert_no_english_scaffolding(self, rendered, f"run/{label}")

    def test_random_extended_trees_round_trip_and_execute_identically(self):
        rng = random.Random(2026095)
        for index in range(60):
            prog = _generate_extended_program(rng, index)
            en_text = render(prog, "en", RANDOM_GLOSSARY, header=True)
            es_text = render(prog, "es", RANDOM_GLOSSARY, header=True)

            self.assertEqual(parse(en_text, "en", RANDOM_GLOSSARY), prog)
            self.assertEqual(parse(es_text, "es", RANDOM_GLOSSARY), prog)
            self.assertEqual(render(parse(es_text, "es", RANDOM_GLOSSARY), "en", RANDOM_GLOSSARY, header=True), en_text)
            self.assertEqual(render(parse(en_text, "en", RANDOM_GLOSSARY), "es", RANDOM_GLOSSARY, header=True), es_text)

            if index < 20:
                out_en, out_es = [], []
                compile_source(en_text).run(out=out_en.append)
                compile_source(es_text).run(out=out_es.append)
                self.assertEqual(out_en, out_es)

    def test_spanish_errors_point_to_exact_spanish_line_and_column(self):
        syntax_source = (
            "Este programa está escrito en español.\n"
            "\n"
            "Sea total (número) igual a 5.\n"
            "Diga total más .\n"
        )
        with self.assertRaises(EnglishError) as caught:
            compile_source(syntax_source)
        rendered = caught.exception.render("prog.english")
        self.assertIn("línea 4", rendered)
        self.assertIn("Diga total más .", rendered)
        self.assertEqual(caught.exception.line.number, 4)
        self.assertEqual(caught.exception.col, 15)
        _assert_no_english_scaffolding(self, rendered, "syntax_source")

        fillin_bad = (
            "Este programa está escrito en español.\n"
            "Sea x (número) igual a 1.\n"
            'Diga "Hola {desconocido}".\n'
        )
        with self.assertRaises(EnglishError) as caught_fill:
            compile_source(fillin_bad)
        self.assertEqual(caught_fill.exception.line.number, 3)
        self.assertEqual(caught_fill.exception.col, 12)
        self.assertIn("antes de definirse", caught_fill.exception.message)
        _assert_no_english_scaffolding(self, caught_fill.exception.render("fill.english"), "fillin_bad")

        broken_promise = (
            "Este programa está escrito en español.\n"
            "\n"
            "Sea total (número) igual a 2 más 3.\n"
            "En todos los casos, total es 6.\n"
        )
        with self.assertRaises(EnglishError) as caught_proof:
            compile_source(broken_promise)
        rendered_proof = caught_proof.exception.render("prueba.english")
        self.assertIn("línea 4", rendered_proof)
        self.assertIn("En todos los casos, total es 6.", rendered_proof)
        self.assertIn("no se cumple en todos los casos", caught_proof.exception.message)
        _assert_no_english_scaffolding(self, rendered_proof, "broken_promise")

        div_zero = (
            "Este programa está escrito en español.\n"
            "\n"
            "Sea divisor (número) igual a 0.\n"
            "Diga 10 entre divisor.\n"
        )
        prog_div = compile_source(div_zero)
        with self.assertRaises(EnglishError) as caught_div:
            prog_div.run(out=lambda _text: None)
        rendered_div = caught_div.exception.render("div.english")
        self.assertIn("línea 4", rendered_div)
        self.assertIn("Diga 10 entre divisor.", rendered_div)
        self.assertIn("dividir entre cero", caught_div.exception.message)
        _assert_no_english_scaffolding(self, rendered_div, "div_zero")

    def test_source_map_maps_exact_columns_on_lowered_spanish(self):
        source = (
            "Este programa está escrito en español.\n"
            "Un producto tiene un precio (dinero).\n"
            "Hay un producto llamado Alpha cuyo precio es $5.00.\n"
            "Fije el precio de Alpha a $9.00.\n"
        )
        lowered = lower_with_map(source, "es")
        idx_price = lowered.source.index("Alpha's precio")
        span = lowered.source_map.locate(idx_price, len("Alpha's precio"))
        self.assertIsNotNone(span)
        self.assertEqual(span.line, 4)
        self.assertEqual(span.column, source.splitlines()[3].index("precio de Alpha"))
        self.assertEqual(span.width, len("precio de Alpha"))
        idx_val = lowered.source.index("$9.00")
        val_span = lowered.source_map.locate(idx_val, len("$9.00"))
        self.assertIsNotNone(val_span)
        self.assertEqual(val_span.line, 4)
        self.assertEqual(val_span.column, source.splitlines()[3].index("$9.00"))

    def test_linter_and_lsp_diagnostics_and_formatting_on_spanish_files(self):
        broken_spanish = (
            "Este programa está escrito en español.\n"
            "\n"
            "Para calcular el bono (dinero) de un monto (dinero):\n"
            "  Si monto es mayor que $10.00:\n"
            "    La respuesta es $5.00.\n"
        )
        problems = lint(broken_spanish)
        self.assertTrue(problems)
        self.assertEqual(problems[0].kind, "error")
        self.assertEqual(problems[0].line, 3)
        self.assertIn("Para calcular el bono", problems[0].sentence)
        self.assertIn("respuesta", problems[0].message)
        _assert_no_english_scaffolding(self, problems[0].render("bono.english"), "lint_bono")

        messy_spanish = (
            "Este programa está escrito en español.\n"
            "Sea   x   (número)   igual   a   2  +  3.\n"
            "Diga x.\n"
        )
        formatted = format_source(messy_spanish)
        self.assertEqual(
            formatted,
            "Este programa está escrito en español.\nSea x (número) igual a 2 más 3.\nDiga x.\n",
        )

        server = Server()
        init_reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertTrue(init_reply[0]["result"]["capabilities"]["documentFormattingProvider"])

        uri = "file:///tmp/demo_es.english"
        diags_msg = server.handle({
            "jsonrpc": "2.0",
            "method": "textDocument/didOpen",
            "params": {"textDocument": {"uri": uri, "languageId": "englishscript", "version": 1, "text": messy_spanish}},
        })
        self.assertEqual(diags_msg[0]["params"]["diagnostics"], [])

        fmt_reply = server.handle({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "textDocument/formatting",
            "params": {"textDocument": {"uri": uri}, "options": {"tabSize": 2, "insertSpaces": True}},
        })
        edits = fmt_reply[0]["result"]
        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0]["newText"], formatted)

        bad_uri = "file:///tmp/bad_es.english"
        bad_diags = server.handle({
            "jsonrpc": "2.0",
            "method": "textDocument/didOpen",
            "params": {"textDocument": {"uri": bad_uri, "languageId": "englishscript", "version": 1, "text": broken_spanish}},
        })
        published = bad_diags[0]["params"]["diagnostics"]
        self.assertTrue(published)
        self.assertEqual(published[0]["range"]["start"]["line"], 2)

    def test_translate_source_preserves_header_and_verifies_round_trip(self):
        source = (
            "Este programa está escrito en español.\n"
            "Sea total (número) igual a 4 por 5.\n"
            'Diga "Resultado: {total}".\n'
        )
        en = translate_source(source, "en")
        self.assertTrue(en.startswith(LANGUAGE_HEADERS["en"]))
        self.assertIn('Say "Resultado: {total}".', en)
        back = translate_source(en, "es")
        self.assertEqual(parse(back, "es"), parse(source, "es"))

    def test_cli_reports_spanish_heading_line_and_rule_on_failed_spanish_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "error_es.english"
            path.write_text(
                "Este programa está escrito en español.\n"
                "\n"
                "Sea total (número) igual a 2 más 2.\n"
                "En todos los casos, total es 5.\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, "-m", "englishscript", str(path)],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("Promesas", proc.stderr)
            self.assertIn("línea 4", proc.stderr)
            self.assertIn("En todos los casos, total es 5.", proc.stderr)
            self.assertIn("no se cumple en todos los casos", proc.stderr)
            self.assertIn("La regla:", proc.stderr)
            _assert_no_english_scaffolding(self, proc.stderr, "cli_failed_promise")


if __name__ == "__main__":
    unittest.main()
