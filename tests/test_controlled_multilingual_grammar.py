import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from englishscript.compiler import compile_source
from englishscript._controlled_diagnostics import (
    ControlledDiagnosticError,
    compile_controlled_with_diagnostics,
)
from englishscript._controlled_language import (
    Arithmetic,
    Comparison,
    ControlledLanguageError,
    DateLiteral,
    Decimal,
    FieldRead,
    ForEach,
    IfStmt,
    InstanceDecl,
    Integer,
    KindDecl,
    KindRule,
    Let,
    Logical,
    Money,
    Name,
    Negate,
    Program,
    Property,
    RecordDecl,
    RecordValue,
    Say,
    SetField,
    SetVar,
    Text,
    VerbCall,
    VerbDecl,
    VerbPromise,
    VerbRole,
    WorkOut,
    WorkOutDecl,
    compile_controlled,
    lower,
    parse,
    prove_controlled,
    render,
)


GLOSSARY = {
    "receipt": {"en": "receipt", "es": "recibo", "gender": "m"},
    "total": {"en": "total", "es": "total", "gender": "m"},
    "label": {"en": "label", "es": "etiqueta", "gender": "f"},
    "bill": {"en": "bill", "es": "cuenta", "gender": "f"},
    "product": {"en": "product", "es": "producto", "gender": "m"},
    "price": {"en": "price", "es": "precio", "gender": "m"},
    "stock": {"en": "stock", "es": "inventario", "gender": "m"},
    "budget": {"en": "budget", "es": "presupuesto", "gender": "m"},
    "raise": {"en": "raise", "es": "subir"},
    "item": {"en": "item", "es": "articulo", "gender": "m"},
    "box": {"en": "box", "es": "caja", "gender": "f"},
    "crate": {"en": "crate", "es": "cajon", "gender": "m"},
    "inner": {"en": "inner", "es": "interior", "gender": "m"},
    "tag": {"en": "tag", "es": "marca", "gender": "f"},
    "account": {"en": "account", "es": "cuenta", "gender": "f"},
    "balance": {"en": "balance", "es": "saldo", "gender": "m"},
    "sender": {"en": "sender", "es": "origen", "gender": "m"},
    "receiver": {"en": "receiver", "es": "destino", "gender": "m"},
    "amount": {"en": "amount", "es": "monto", "gender": "m"},
    "fee": {"en": "fee", "es": "tarifa", "gender": "f"},
    "transfer": {"en": "transfer", "es": "transferir"},
    "mapitem": {"en": "mapitem", "es": "mapa", "gender": "m"},
    "hand": {"en": "hand", "es": "mano", "gender": "f"},
    "report": {"en": "report", "es": "informe", "gender": "m"},
    "metrics": {"en": "metrics", "es": "datos", "gender": "m", "number": "p"},
    "notes": {"en": "notes", "es": "notas", "gender": "f", "number": "p"},
    "day": {"en": "day", "es": "dia", "gender": "m"},
    "double": {"en": "double", "es": "doble", "gender": "m"},
    "num": {"en": "num", "es": "num", "gender": "m"},
    "cutoff": {"en": "cutoff", "es": "corte", "gender": "m"},
    "msg": {"en": "msg", "es": "mensaje", "gender": "m"},
    "score": {"en": "score", "es": "puntaje", "gender": "m"},
    "ledger": {"en": "ledger", "es": "libro", "gender": "m"},
}

FULL_GLOSSARY = {
    k: GLOSSARY[k]
    for k in ("receipt", "total", "label", "bill", "product", "price", "stock", "budget", "raise", "item")
}

FUZZ_GLOSSARY = {k: v for k, v in GLOSSARY.items() if k != "bill"}

ENGLISH_FULL = """A receipt is a record with a total (money) and a label (text).
Let bill (receipt) be a receipt whose total is $12.00 and whose label is "coffee".
Say bill's total.
A product has a price (money) and a stock (number).
A product's price is never less than $0.00.
There is a product called Alpha whose price is $5.00 and whose stock is 2.
There is a product called Beta whose price is $12.00 and whose stock is 1.
Let budget (money) be $10.00 plus $5.00.
Set budget to budget minus $2.00.
Say budget.
To raise an item (product):
  This verb never fails.
  This verb produces no external effects.
  This verb works only when item's price is at least $1.00.
  On success, item's price is at least $2.00.
  Set item's price to item's price plus $1.00.
Raise Beta.
For each product:
  If the product's price is at least $10.00 and the product's stock is greater than 0:
    Say the product's price.
  Otherwise:
    Say $0.00.
"""

SPANISH_FULL = """Un recibo es un registro con un total (dinero) y una etiqueta (texto).
Sea cuenta (recibo) igual a un recibo cuyo total es $12.00 y cuya etiqueta es "coffee".
Diga el total de cuenta.
Un producto tiene un precio (dinero) y un inventario (número).
El precio de un producto nunca es menor que $0.00.
Hay un producto llamado Alpha cuyo precio es $5.00 y cuyo inventario es 2.
Hay un producto llamado Beta cuyo precio es $12.00 y cuyo inventario es 1.
Sea presupuesto (dinero) igual a $10.00 más $5.00.
Fije presupuesto a presupuesto menos $2.00.
Diga presupuesto.
Para subir un articulo (producto):
  Este verbo nunca falla.
  Este verbo no produce efectos externos.
  Este verbo solo funciona cuando el precio de articulo es al menos $1.00.
  Al tener éxito, el precio de articulo es al menos $2.00.
  Fije el precio de articulo al precio de articulo más $1.00.
Subir Beta.
Para cada producto:
  Si el precio del producto es al menos $10.00 y el inventario del producto es mayor que 0:
    Diga el precio del producto.
  Si no:
    Diga $0.00.
"""


def _run_native(source):
    output = []
    compile_source(source).run(out=output.append)
    return output


def _gen_num_expr(rng, depth, allow_var=True, allow_workout=True):
    if depth <= 0:
        choices = ["int", "dec", "neg_int", "neg_dec"] + (["var"] if allow_var else [])
        pick = rng.choice(choices)
        if pick == "int":
            return Integer(rng.randint(1, 20))
        if pick == "dec":
            return Decimal(f"{rng.randint(0, 9)}.{rng.randint(1, 95)}")
        if pick == "neg_int":
            return Negate(Integer(rng.randint(1, 15)))
        if pick == "neg_dec":
            return Negate(Decimal(f"{rng.randint(0, 5)}.{rng.randint(1, 9)}"))
        return Name("score")
    kind = rng.choice(["arith", "neg", "workout" if allow_workout else "arith", "leaf"])
    if kind == "leaf":
        return _gen_num_expr(rng, 0, allow_var, allow_workout)
    if kind == "neg":
        return Negate(_gen_num_expr(rng, depth - 1, allow_var, allow_workout))
    if kind == "workout":
        return WorkOut("double", _gen_num_expr(rng, depth - 1, allow_var, False))
    op = rng.choice(["+", "-", "*", "/"])
    left = _gen_num_expr(rng, depth - 1, allow_var, allow_workout)
    right = Integer(rng.choice([2, 4, 5, 8])) if op == "/" else _gen_num_expr(rng, depth - 1, allow_var, allow_workout)
    return Arithmetic(op, left, right)


def _gen_money_expr(rng, depth, owners=()):
    if depth <= 0:
        opts = ["lit", "neg_lit", "var"] + (["field"] if owners else [])
        pick = rng.choice(opts)
        if pick == "lit":
            return Money(rng.randint(0, 5000))
        if pick == "neg_lit":
            return Negate(Money(rng.randint(1, 2000)))
        if pick == "field":
            return FieldRead(rng.choice(owners), "price")
        return Name("price")
    pick = rng.choice(["+", "-", "neg", "leaf"])
    if pick == "leaf":
        return _gen_money_expr(rng, 0, owners)
    if pick == "neg":
        return Negate(_gen_money_expr(rng, depth - 1, owners))
    return Arithmetic(pick, _gen_money_expr(rng, depth - 1, owners), _gen_money_expr(rng, depth - 1, owners))


def _generate_program(rng, index):
    has_special_text = index % 3 == 0
    msg_val = (
        rng.choice([
            'Let If Otherwise "quote" {score} \\slash',
            'Sea Si no Para cada cuyo cuya al del "hola"',
            'nested "" and {price} } end',
        ])
        if has_special_text
        else rng.choice(["plain text", "Let If Otherwise Sea Si no", "cuyo cuya al del"])
    )
    inner_box = RecordValue(
        "box",
        (("label", Text("item")), ("price", Money(rng.randint(100, 900))), ("day", DateLiteral("2026-03-10"))),
    )
    op1 = rng.choice(["==", "!=", ">", "<", ">=", "<="])
    op2 = rng.choice(["==", "!=", ">", "<", ">=", "<="])
    join = rng.choice(["and", "or"])
    stmts = (
        WorkOutDecl("double", "num", Arithmetic("*", Name("num"), Integer(2))),
        RecordDecl("box", (Property("label", "text"), Property("price", "money"), Property("day", "date"))),
        RecordDecl("crate", (Property("inner", "box"), Property("tag", "text"))),
        KindDecl("account", (Property("balance", "money"), Property("label", "text"))),
        KindDecl("product", (Property("price", "money"), Property("stock", "number"), Property("label", "text"))),
        KindDecl("report", (Property("metrics", "number"), Property("notes", "text"))),
        KindDecl("mapitem", (Property("label", "text"),)),
        KindDecl("hand", (Property("label", "text"),)),
        KindRule("account", "balance", "at_least", Money(0)),
        KindRule("product", "price", "at_least", Money(0)),
        KindRule("report", "metrics", "at_least", Integer(0)),
        InstanceDecl("account", "Alice", (("balance", Money(rng.randint(5000, 15000))), ("label", Text("main")))),
        InstanceDecl("account", "Bob", (("balance", Money(rng.randint(1000, 5000))), ("label", Text("save")))),
        InstanceDecl("product", "Alpha", (("price", Money(rng.randint(500, 3000))), ("stock", Integer(rng.randint(1, 5))), ("label", Text("tea")))),
        InstanceDecl("product", "Beta", (("price", Money(rng.randint(500, 3000))), ("stock", Integer(rng.randint(0, 5))), ("label", Text("coffee")))),
        InstanceDecl("report", "First", (("metrics", Integer(rng.randint(1, 20))), ("notes", Text("ok")))),
        InstanceDecl("mapitem", "Atlas", (("label", Text("north")),)),
        InstanceDecl("hand", "Left", (("label", Text("grip")),)),
        Let("score", _gen_num_expr(rng, 2, allow_var=False), "number"),
        Let("price", Money(rng.randint(100, 1000)), "money"),
        Let("cutoff", DateLiteral(rng.choice(["2026-01-15", "2026-05-01", "2026-12-31"])), "date"),
        Let("msg", Text(msg_val), "text"),
        Say(Name("msg")),
        Let("ledger", RecordValue("crate", (("inner", inner_box), ("tag", Text("fragile")))), "crate"),
        Say(FieldRead("ledger", "tag")),
        VerbDecl(
            "transfer",
            (
                VerbRole(None, "amount", "money"),
                VerbRole("from", "sender", "account"),
                VerbRole("to", "receiver", "account"),
                VerbRole("with", "fee", "money"),
            ),
            (
                VerbPromise("never_fails"),
                VerbPromise("no_external"),
                VerbPromise(
                    "requires",
                    Logical(
                        "and",
                        Comparison(">=", Name("amount"), Money(0)),
                        Comparison(">=", FieldRead("sender", "balance"), Arithmetic("+", Name("amount"), Name("fee"))),
                    ),
                ),
                VerbPromise("ensures", Comparison(">=", FieldRead("receiver", "balance"), Money(0))),
            ),
            (
                SetField("sender", "balance", Arithmetic("-", Arithmetic("-", FieldRead("sender", "balance"), Name("amount")), Name("fee"))),
                SetField("receiver", "balance", Arithmetic("+", FieldRead("receiver", "balance"), Name("amount"))),
            ),
        ),
        VerbCall(
            "transfer",
            (
                (None, Money(rng.randint(100, 1000))),
                ("from", Name("Alice")),
                ("to", Name("Bob")),
                ("with", Money(rng.randint(0, 200))),
            ),
        ),
        SetVar("score", _gen_num_expr(rng, 2, allow_var=True)),
        Say(Name("score")),
        Say(_gen_money_expr(rng, 1, owners=("Alpha", "Beta"))),
        IfStmt(
            Logical(
                join,
                Comparison(op1, FieldRead("First", "metrics"), Integer(rng.randint(1, 15))),
                Comparison(op2, Name("cutoff"), DateLiteral("2026-05-01")),
            ),
            (
                IfStmt(
                    Comparison(rng.choice([">", "<=", "!="]), Name("price"), FieldRead("Alpha", "price")),
                    (Say(FieldRead("Atlas", "label")), Say(Name("price"))),
                    (Say(FieldRead("Left", "label")),),
                ),
            ),
            (Say(FieldRead("First", "notes")), Say(Name("cutoff"))),
        ),
        ForEach(
            "product",
            (
                IfStmt(
                    Comparison(">=", FieldRead("product", "price"), Name("price")),
                    (
                        SetField("product", "price", Arithmetic("+", FieldRead("product", "price"), Money(100))),
                        Say(FieldRead("product", "price")),
                        Say(FieldRead("product", "label")),
                    ),
                    (Say(Money(0)),),
                ),
            ),
        ),
        ForEach("account", (Say(FieldRead("account", "balance")), Say(FieldRead("account", "label")))),
    )
    return Program(stmts), has_special_text


class ControlledMultilingualGrammarTests(unittest.TestCase):
    def test_full_bilingual_program_shares_ir_round_trips_runs_and_proves(self):
        en_prog = parse(ENGLISH_FULL, "en", FULL_GLOSSARY)
        es_prog = parse(SPANISH_FULL, "es", FULL_GLOSSARY)
        self.assertEqual(en_prog, es_prog)
        self.assertEqual(lower(en_prog), lower(es_prog))
        self.assertIsInstance(en_prog.statements[0], RecordDecl)
        self.assertIsInstance(en_prog.statements[1].value, RecordValue)
        self.assertIsInstance(en_prog.statements[4], KindRule)
        self.assertIsInstance(en_prog.statements[8], SetVar)
        self.assertIsInstance(en_prog.statements[10], VerbDecl)
        self.assertIsInstance(en_prog.statements[10].body[0], SetField)
        self.assertIsInstance(en_prog.statements[12], ForEach)
        self.assertIsInstance(en_prog.statements[12].body[0], IfStmt)

        es_rendered = render(en_prog, "es", FULL_GLOSSARY)
        self.assertIn("cuya etiqueta es", es_rendered)
        self.assertNotIn("cuyo etiqueta", es_rendered)
        self.assertIn("del producto", es_rendered)
        en_round_trip = render(parse(es_rendered, "es", FULL_GLOSSARY), "en", FULL_GLOSSARY)
        self.assertEqual(parse(en_round_trip, "en", FULL_GLOSSARY), en_prog)
        self.assertEqual(_run_native(en_round_trip), ["$12", "$13", "$0", "$13"])

        for source, lang in ((ENGLISH_FULL, "en"), (SPANISH_FULL, "es"), (en_round_trip, "en")):
            output = []
            compile_controlled(source, lang, FULL_GLOSSARY).run(out=output.append)
            self.assertEqual(output, ["$12", "$13", "$0", "$13"])
            results, proved_rules, _ = prove_controlled(source, lang, FULL_GLOSSARY)
            self.assertTrue(results)
            self.assertTrue(all(r.status == "holds" for r in results))
            self.assertIn("A product's price is never less than $0.00.", proved_rules)

    def test_all_comparators_and_logical_operators_round_trip(self):
        english = """Let x (number) be 5.
If x is not 3 and x is less than 10:
  Set x to x plus 1.
If x is greater than 5 or x is at most 2:
  Say x.
"""
        spanish = """Sea x (número) igual a 5.
Si x no es 3 y x es menor que 10:
  Fije x a x más 1.
Si x es mayor que 5 o x es como máximo 2:
  Diga x.
"""
        en_prog = parse(english, "en")
        es_prog = parse(spanish, "es")
        self.assertEqual(en_prog, es_prog)
        self.assertEqual(parse(render(en_prog, "es"), "es"), en_prog)
        self.assertEqual(parse(render(es_prog, "en"), "en"), en_prog)
        self.assertEqual(_run_native(render(es_prog, "en")), ["6"])
        for src, lang in ((english, "en"), (spanish, "es")):
            out = []
            compile_controlled(src, lang).run(out=out.append)
            self.assertEqual(out, ["6"])

    def test_generated_programs_round_trip_and_match_real_compiler(self):
        rng = random.Random(95001)
        direct_checked = 0
        for index in range(60):
            prog, has_special_text = _generate_program(rng, index)
            en1 = render(prog, "en", FUZZ_GLOSSARY)
            ast_en1 = parse(en1, "en", FUZZ_GLOSSARY)
            self.assertEqual(ast_en1, prog)

            es = render(ast_en1, "es", FUZZ_GLOSSARY)
            ast_es = parse(es, "es", FUZZ_GLOSSARY)
            self.assertEqual(ast_es, prog)

            en2 = render(ast_es, "en", FUZZ_GLOSSARY)
            self.assertEqual(parse(en2, "en", FUZZ_GLOSSARY), prog)
            self.assertEqual(en1, en2)
            self.assertEqual(lower(ast_en1), lower(ast_es))

            out_en = _run_native(lower(ast_en1))
            out_es = _run_native(lower(ast_es))
            self.assertEqual(out_en, out_es)
            if not has_special_text:
                self.assertEqual(_run_native(en2), out_en)
                direct_checked += 1
        self.assertEqual(direct_checked, 40)

    def test_no_two_distinct_trees_render_to_the_same_sentence(self):
        prefix = (
            WorkOutDecl("double", "num", Arithmetic("*", Name("num"), Integer(2))),
            KindDecl("product", (Property("price", "money"), Property("stock", "number"))),
            RecordDecl("box", (Property("label", "text"), Property("price", "money"))),
            RecordDecl("crate", (Property("inner", "box"), Property("tag", "text"))),
            InstanceDecl("product", "Alpha", (("price", Money(500)), ("stock", Integer(3)))),
            Let("score", Integer(4), "number"),
        )
        atoms = [
            Integer(1),
            Integer(2),
            Decimal("1.5"),
            Name("score"),
            FieldRead("Alpha", "stock"),
            Negate(Integer(2)),
            Negate(Name("score")),
            Negate(FieldRead("Alpha", "stock")),
            WorkOut("double", Integer(2)),
            WorkOut("double", Negate(Integer(2))),
            WorkOut("double", FieldRead("Alpha", "stock")),
            WorkOut("double", WorkOut("double", Integer(2))),
        ]
        exprs = list(atoms)
        rng = random.Random(95002)
        for _ in range(250):
            a = rng.choice(exprs[:40])
            b = rng.choice(exprs[:40])
            op = rng.choice(("+", "-", "*", "/"))
            exprs.append(Arithmetic(op, a, b))
            if rng.random() < 0.3:
                exprs.append(Negate(Arithmetic(op, a, b)))
            if rng.random() < 0.2:
                exprs.append(WorkOut("double", Arithmetic(op, a, b)))
        exprs.extend([
            Negate(Negate(Integer(3))),
            Arithmetic("-", Integer(8), Arithmetic("-", Integer(3), Integer(2))),
            Arithmetic("-", Arithmetic("-", Integer(8), Integer(3)), Integer(2)),
            Arithmetic("-", Integer(8), Negate(Integer(3))),
            Arithmetic("/", Arithmetic("*", Integer(6), Integer(2)), Integer(3)),
            Arithmetic("*", Integer(6), Arithmetic("/", Integer(2), Integer(3))),
            Arithmetic("/", Integer(6), Arithmetic("/", Integer(4), Integer(2))),
            Arithmetic("/", Arithmetic("/", Integer(6), Integer(4)), Integer(2)),
        ])
        unique_exprs = list(dict.fromkeys(exprs))
        seen_en = {}
        seen_es = {}
        for expr in unique_exprs:
            prog = Program(prefix + (Say(expr),))
            en = render(prog, "en", FUZZ_GLOSSARY)
            es = render(prog, "es", FUZZ_GLOSSARY)
            self.assertNotIn(en, seen_en)
            self.assertNotIn(es, seen_es)
            seen_en[en] = expr
            seen_es[es] = expr
            self.assertEqual(parse(en, "en", FUZZ_GLOSSARY), prog)
            self.assertEqual(parse(es, "es", FUZZ_GLOSSARY), prog)

        single = parse("To show a num (number): Say num.\n", "en")
        multi = parse("To show a num (number):\n  Say num.\n", "en")
        self.assertEqual(single, multi)

        bad_logical = Program((
            Let("score", Integer(1), "number"),
            IfStmt(
                Logical("and", Comparison("==", Name("score"), Integer(1)), Logical("and", Comparison("==", Name("score"), Integer(1)), Comparison("==", Name("score"), Integer(1)))),
                (Say(Integer(1)),),
            ),
        ))
        with self.assertRaisesRegex(ValueError, "left-associated"):
            render(bad_logical, "en")

        with self.assertRaises(ValueError):
            Integer(-5)
        with self.assertRaises(ValueError):
            Money(-100)

    def test_spanish_gender_number_contractions_and_declared_gender_requirement(self):
        good_es = """Una caja tiene una etiqueta (texto) y un precio (dinero).
Un informe tiene unos datos (número) y unas notas (texto).
Un mapa tiene una etiqueta (texto).
Una mano tiene una etiqueta (texto).
El precio de una caja nunca es menor que $0.00.
Los datos de un informe nunca son menores que 0.
Hay una caja llamada Primera cuya etiqueta es "té" y cuyo precio es $5.00.
Hay un informe llamado Boletin cuyos datos son 10 y cuyas notas son "ok".
Hay un mapa llamado Atlas cuya etiqueta es "norte".
Hay una mano llamada Izquierda cuya etiqueta es "agarre".
Sea fechauno (fecha) igual a la fecha "2026-05-01".
Sea montouno (dinero) igual al precio de Primera.
Sea textoetiqueta (texto) igual a la etiqueta de Primera.
Para cada caja:
  Fije el precio de la caja al precio de la caja más $1.00.
  Fije la etiqueta de la caja a la etiqueta de la caja.
  Diga la etiqueta de la caja.
  Diga el precio de la caja.
Si los datos de Boletin son mayores que 5:
  Diga los datos de Boletin.
  Diga las notas de Boletin.
Diga fechauno.
"""
        prog = parse(good_es, "es")
        out = _run_native(lower(prog))
        self.assertEqual(out, ["té", "$6", "10", "ok", "2026-05-01"])
        en_text = render(prog, "en")
        self.assertEqual(_run_native(en_text), out)

        bad_spanish = (
            ("cuyo etiqueta", 'Una caja tiene una etiqueta (texto).\nHay una caja llamada Primera cuyo etiqueta es "x".\n'),
            ("cuya precio", 'Un producto tiene un precio (dinero).\nHay un producto llamado Alpha cuya precio es $1.\n'),
            ("cuyos etiqueta", 'Una caja tiene una etiqueta (texto).\nHay una caja llamada Primera cuyos etiqueta es "x".\n'),
            ("cuyas datos", 'Un informe tiene unos datos (número).\nHay un informe llamado Boletin cuyas datos son 1.\n'),
            ("cuyos datos es", 'Un informe tiene unos datos (número).\nHay un informe llamado Boletin cuyos datos es 1.\n'),
            ("cuyo precio son", 'Un producto tiene un precio (dinero).\nHay un producto llamado Alpha cuyo precio son $1.\n'),
            ("llamado on fem", 'Una caja tiene una etiqueta (texto).\nHay una caja llamado Primera cuya etiqueta es "x".\n'),
            ("llamada on masc", 'Un producto tiene un precio (dinero).\nHay un producto llamada Alpha cuyo precio es $1.\n'),
            ("glossary fem mismatch", "Un caja es un tipo de cosa.\n"),
            ("glossary masc mismatch", "Una producto es un tipo de cosa.\n"),
            ("el mapa fem", "Una mapa es un tipo de cosa.\n"),
            ("la mano masc", "Un mano es un tipo de cosa.\n"),
            ("el etiqueta", 'Una caja tiene una etiqueta (texto).\nHay una caja llamada Primera cuya etiqueta es "x".\nDiga el etiqueta de Primera.\n'),
            ("la precio", 'Un producto tiene un precio (dinero).\nHay un producto llamado Alpha cuyo precio es $1.\nDiga la precio de Alpha.\n'),
            ("los precio", 'Un producto tiene un precio (dinero).\nHay un producto llamado Alpha cuyo precio es $1.\nDiga los precio de Alpha.\n'),
            ("uncontracted de el", "Un producto tiene un precio (dinero).\nPara cada producto:\n  Diga el precio de el producto.\n"),
            ("del on fem", "Una caja tiene una etiqueta (texto).\nPara cada caja:\n  Diga la etiqueta del caja.\n"),
            ("uncontracted a el", "Un producto tiene un precio (dinero).\nHay un producto llamado Alpha cuyo precio es $1.\nSea p (dinero) igual a el precio de Alpha.\n"),
            ("al on fem", 'Una caja tiene una etiqueta (texto).\nHay una caja llamada Primera cuya etiqueta es "x".\nSea t (texto) igual al etiqueta de Primera.\n'),
            ("al fecha", 'Sea d (fecha) igual al fecha "2026-05-01".\n'),
            ("Diga al", "Un producto tiene un precio (dinero).\nHay un producto llamado Alpha cuyo precio es $1.\nDiga al precio de Alpha.\n"),
            ("a al", "Un producto tiene un precio (dinero).\nHay un producto llamado Alpha cuyo precio es $1.\nSea p (dinero) igual a al precio de Alpha.\n"),
            ("al minus symbol", "Sea x (número) igual a 5.\nSi x es al - 5:\n  Diga 1.\n"),
            ("todos el casos", "En todos el casos, 1 es 1.\n"),
            ("plural comparator mismatch", "Un informe tiene unos datos (número).\nHay un informe llamado Boletin cuyos datos son 5.\nSi los datos de Boletin es mayores que 1:\n  Diga 1.\n"),
            ("singular comparator on plural", "Un informe tiene unos datos (número).\nHay un informe llamado Boletin cuyos datos son 5.\nSi los datos de Boletin son mayor que 1:\n  Diga 1.\n"),
        )
        for label, src in bad_spanish:
            with self.subTest(label=label), self.assertRaises(ControlledLanguageError):
                parse(src, "es", FUZZ_GLOSSARY)

        unknown = parse("A widget has a badge (text).\n", "en")
        with self.assertRaisesRegex(ControlledLanguageError, "género gramatical"):
            render(unknown, "es")

    def test_compiler_parity_for_scoping_names_rounding_and_nested_records(self):
        shared_field_and_var = """A product has a price (money).
There is a product called Alpha whose price is $10.00.
Let price (money) be $5.00.
Say price.
Say Alpha's price.
For each product:
  Set the product's price to the product's price plus price.
Say Alpha's price.
"""
        prog = parse(shared_field_and_var, "en")
        rendered_en = render(prog, "en")
        self.assertEqual(_run_native(lower(prog)), ["$5", "$10", "$15"])
        self.assertEqual(_run_native(rendered_en), ["$5", "$10", "$15"])

        rounding_and_negatives = """Let exact (number) be 1 divided by 3.
In every case, exact times 3 is 1.
Let dec (number) be 0.1 plus 0.2.
In every case, dec is 0.3.
Let neg (number) be -5 plus 3.
In every case, neg is -2.
Say exact.
Say dec.
Say neg.
Say -$1.50 plus $2.00.
"""
        rprog = parse(rounding_and_negatives, "en")
        self.assertEqual(_run_native(lower(rprog)), ["0.3333", "0.3", "-2", "$0.50"])
        self.assertEqual(_run_native(render(rprog, "en")), ["0.3333", "0.3", "-2", "$0.50"])
        results, _, _ = prove_controlled(rounding_and_negatives, "en")
        self.assertEqual([r.status for r in results], ["holds", "holds", "holds"])

        bad_compiler_mismatches = (
            ("var eq kind", "A product has a price (money).\nLet product (number) be 5.\n"),
            ("var eq kind plural", "A product has a price (money).\nLet products (number) be 5.\n"),
            ("var eq record", "A box is a record with a size (number).\nLet box (number) be 5.\n"),
            ("var eq instance", "A product has a price (money).\nThere is a product called Alpha whose price is $5.\nLet Alpha (number) be 1.\n"),
            ("workout eq field", "A product has a price (money).\nTo work out the price (number) of a num (number):\n  The answer is num * 2.\n"),
            ("nested same foreach", "A product has a price (money).\nFor each product:\n  For each product:\n    Say the product's price.\n"),
            ("non-const kind rule", "A product has a price (money).\nLet floor (money) be $5.\nA product's price is never less than floor.\n"),
            ("assert inside foreach", "A product has a price (money).\nFor each product:\n  In every case, 1 is 1.\n"),
            ("unparenthesized nested record", 'A box is a record with a tag (text).\nA crate is a record with an inner (box) and a tag (text).\nLet c (crate) be a crate whose inner is a box whose tag is "a" and whose tag is "b".\n'),
            ("dup verb role prep", "To move a x (number) from a p (number) from a q (number):\n  Say x.\n"),
            ("invalid calendar date", 'Let d (date) be the date "2026-02-30".\n'),
        )
        for label, src in bad_compiler_mismatches:
            with self.subTest(label=label), self.assertRaises(ControlledLanguageError):
                parse(src, "en")

    def test_cli_round_trip_execution_and_proving_end_to_end(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            glossary_path = folder / "glossary.json"
            glossary_path.write_text(json.dumps(FULL_GLOSSARY, ensure_ascii=False), encoding="utf-8")
            en_path = folder / "shop.en"
            en_path.write_text(ENGLISH_FULL, encoding="utf-8")

            to_es = subprocess.run(
                [sys.executable, "-m", "englishscript", "--language", "en", "--glossary", str(glossary_path),
                 "--translate-to", "es", str(en_path)],
                cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(to_es.returncode, 0, to_es.stderr)
            self.assertIn("cuya etiqueta es", to_es.stdout)
            es_path = folder / "tienda.es"
            es_path.write_text(to_es.stdout, encoding="utf-8")

            to_en = subprocess.run(
                [sys.executable, "-m", "englishscript", "--language", "es", "--glossary", str(glossary_path),
                 "--translate-to", "en", str(es_path)],
                cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(to_en.returncode, 0, to_en.stderr)
            self.assertEqual(parse(to_en.stdout, "en", FULL_GLOSSARY), parse(ENGLISH_FULL, "en", FULL_GLOSSARY))

            direct_path = folder / "shop_direct.english"
            direct_path.write_text(to_en.stdout, encoding="utf-8")
            run_direct = subprocess.run(
                [sys.executable, "-m", "englishscript", str(direct_path)],
                cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(run_direct.returncode, 0, run_direct.stderr)
            self.assertEqual(run_direct.stdout, "$12\n$13\n$0\n$13\n")

            run_es = subprocess.run(
                [sys.executable, "-m", "englishscript", "--language", "es", "--glossary", str(glossary_path), str(es_path)],
                cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(run_es.returncode, 0, run_es.stderr)
            self.assertEqual(run_es.stdout, "$12\n$13\n$0\n$13\n")

            prove_es = subprocess.run(
                [sys.executable, "-m", "englishscript", "--language", "es", "--glossary", str(glossary_path),
                 "--prove", str(es_path)],
                cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(prove_es.returncode, 0, prove_es.stderr)
            self.assertIn("holds", prove_es.stdout)
            self.assertIn("1 rule proved", prove_es.stdout)

    def test_localized_refusal_for_unsupported_or_invalid_constructs(self):
        cases = (
            ("en", 'A box is a record with a size (number).\nLet b (box) be a box whose size is 1.\nSet b\'s size to 2.', "immutable"),
            ("es", 'Una caja es un registro con un tamaño (número).\nSea b (caja) igual a una caja cuyo tamaño es 1.\nFije el tamaño de b a 2.', "inmutable"),
            ("en", 'If 1 is 1:\nSay 1.', "indented block"),
            ("es", 'Si 1 es 1:\nDiga 1.', "bloque con sangría"),
            ("en", 'If "a" is less than "b":\n  Say 1.', "ordering comparisons"),
            ("es", 'Si "a" es menor que "b":\n  Diga 1.', "comparaciones de orden"),
            ("en", 'Whenever 1 is 1:\n  Say 1.', "expected Let"),
            ("es", 'Cuando 1 es 1:\n  Diga 1.', "se esperaba Sea"),
            ("en", 'To act a x (number):\n  This verb sleeps.\n  Say x.', "unsupported verb promise"),
            ("es", 'Para actuar un x (número):\n  Este verbo duerme.\n  Diga x.', "promesa de verbo no admitida"),
            ("en", 'If 1 is 1 and 2 is 2 or 3 is 3:\n  Say 1.', "do not mix"),
            ("es", 'Si 1 es 1 y 2 es 2 o 3 es 3:\n  Diga 1.', "no mezcle"),
        )
        for language, source, expected in cases:
            with self.subTest(language=language, expected=expected):
                with self.assertRaises(ControlledLanguageError) as caught:
                    parse(source, language)
                self.assertEqual(caught.exception.language, language)
                self.assertIn(expected, str(caught.exception))

    def test_broken_external_effect_promise_reports_spanish_diagnostic(self):
        spanish = """Para hablar un monto (número):
  Este verbo no produce efectos externos.
  Diga monto.
"""
        with self.assertRaises(ControlledDiagnosticError) as caught:
            compile_controlled_with_diagnostics(spanish, "es")
        self.assertIn("Línea 1", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
