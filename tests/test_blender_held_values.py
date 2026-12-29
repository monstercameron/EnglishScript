import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import web_targets
from englishscript.compiler import compile_file, compile_source
from englishscript.lexer import EnglishError
from englishscript.native.build import NativeBuildError, _find_compiler
from englishscript.native.c_program import build_c_program

PRE = (
    "A metre is a unit of length.\n"
    "A mood is one of calm or wary.\n"
    "A way is one of:\n  walked with a fare (money).\n  flown.\n"
    "A gait is one of:\n  walked with a fare (number).\n  run.\n"
    "A discount is a percent that is at most 50%.\n"
    "A coin is a record with a value (money), a share (percent).\n"
    "A dog has an age (number).\n"
    "There is a dog called Rex whose age is 1.\n"
)

TYPES = {
    "number": ("number", "numbers", "25 / 18", "1.3889"),
    "money": ("money", "money", "$1,200.50", "$1,200.50"),
    "percent": ("percent", "percentages", "12%", "12%"),
    "refined": ("discount", "discounts", "12%", "12%"),
    "currency": ("EUR", "EUR", "1.5 EUR", "€1.50"),
    "text": ("text", "text", '"hi"', "hi"),
    "truth": ("yes or no", None, "yes", "yes"),
    "date": ("date", "dates", 'the date "2026-03-04"', "2026-03-04"),
    "time": ("time", None, "90 seconds", "90 seconds"),
    "measure": ("length", "lengths", "25 metres / 18", "25/18"),
    "choice": ("mood", "moods", "wary", "wary"),
    "choice with money": ("way", "ways", "(walked whose fare is $2,500)", "walked (fare is $2,500)"),
    "choice with a number": ("gait", "gaits", "(walked whose fare is 2500)", "walked (fare is 2,500)"),
    "record": ("coin", "coins", "(a coin whose value is $3 and whose share is 5%)", "coin (value is $3, share is 5%)"),
    "thing": ("dog", "dogs", "Rex", "Rex"),
}


def have_compiler():
    try:
        _find_compiler(None)
    except NativeBuildError:
        return False
    return True


def holders(type_, plural, written):
    """Each way of holding one value: the sentences that make it, and what is said around the value."""
    bare = written[1:-1] if written.startswith("(") else written
    made = f"Let v be {bare}.\n" if type_ == "coin" else f"Let v ({type_}) be {bare}.\n"
    box = "A box is a record with a held ({0}).\nLet h be a box whose held {1} {2}.\n"
    yield "alone", made, "{}"
    yield "record", made + box.format(type_, "is", "v"), "box (held is {})"
    yield "optional", made + box.format(type_ + ", if any", "is", "v"), "box (held is {})"
    yield "nested", made + box.format(type_, "is", "v") + (
        "A crate is a record with a inner (box).\nLet n be a crate whose inner is h.\nLet h2 be n.\n"
    ), "crate (inner is box (held is {}))"
    yield "choice", made + (
        f"A parcel is one of:\n  sent with a load ({type_}).\n  lost.\nLet h (parcel) be sent whose load is v.\n"
    ), "sent (load is {})"
    yield "map value", made + f'Let h be an empty map from text to {type_}.\nSet the entry for "a" in h to v.\n', "{{a: {}}}"
    if type_ not in ("coin", "way", "gait", "yes or no"):
        yield "map key", made + f"Let h be an empty map from {type_} to number.\nSet the entry for v in h to 1.\n", "{{{}: 1}}"
    if plural:
        if type_ not in ("coin", "way", "gait"):
            yield "set", made + f"Let h be an empty set of {plural}.\nAdd v to h.\n", "{}"
        listed = made + f"Let pile be an empty list of {plural}.\nAdd v to pile.\n"
        yield "list", listed + box.format(f"list of {plural}", "are", "pile"), "box (held is ({}))"


def program(name, made):
    value = {"alone": "v", "nested": "n"}.get(name, "h")
    return PRE + made + f'Say {value}.\nSay "{{{value}}}".\n'


def said(source):
    out = []
    compile_source(source).run(out=out.append)
    return out


def cases():
    for label, (type_, plural, written, expected) in TYPES.items():
        for name, made, around in holders(type_, plural, written):
            yield f"{label} in {name}", program(name, made), around.format(expected)


class HeldValueTests(unittest.TestCase):
    def test_a_value_is_said_the_same_way_wherever_it_is_held(self):
        for name, source, expected in cases():
            with self.subTest(name):
                self.assertEqual(said(source), [expected, expected])

    @unittest.skipUnless(have_compiler(), "no C compiler")
    def test_a_built_program_says_them_the_same_way(self):
        for name, source, expected in cases():
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                path, built = Path(folder) / "program.english", Path(folder) / "program"
                path.write_text(source, encoding="utf-8")
                build_c_program(compile_file(path), built, source_name=str(path), optimize="O0")
                ran = subprocess.run([str(built)], capture_output=True, text=True, encoding="utf-8", timeout=60)
                self.assertEqual(ran.stdout.splitlines(), [expected, expected])

    @unittest.skipUnless(shutil.which("osascript"), "no JavaScript engine")
    def test_a_web_page_says_them_the_same_way(self):
        pages = []
        for name, source, expected in cases():
            compiled = compile_source(source)
            world = compiled.run(out=lambda line: None)
            compiler = compiled.compiler
            data = web_targets._capture_initial_world_data(world, compiler)
            value = {"alone": "v", "nested": "n"}.get(name.rpartition(" in ")[2], "h")
            tables = {table: data[table] for table in ("currencies", "records", "choices", "bases")}
            type_ = compiler.runtime_type(compiler.globals.names[value].type)
            pages.append((name, [tables, data["vars"][value], type_], expected))
        for (name, _, expected), told in zip(pages, web_said([page for _, page, _ in pages]), strict=True):
            with self.subTest(name):
                self.assertEqual(told, expected)

    def test_an_explanation_says_a_value_as_it_is_said_alone(self):
        source = PRE + (
            "A decision is one of approved or declined.\n"
            "A tag is a record with a price (money), a cut (discount).\n"
            "To decide a tag, giving (decision):\n"
            "  Let floor be $1.50.\n"
            "  If the tag's price is more than floor and the tag's cut is more than 7%:\n"
            "    The answer is declined.\n"
            "  The answer is approved.\n"
            "Let label be a tag whose price is $2,500 and whose cut is 12%.\n"
            "Decide label and let verdict be the result.\n"
            "Explain verdict.\n"
        )
        self.assertEqual(said(source), ["verdict is declined (tag's price was $2,500; floor was $1.50; "
                                        "tag's cut was 12%)."])


def web_said(pages):
    source = next(text for text in vars(web_targets).values()
                  if isinstance(text, str) and "export class Rat {" in text)
    rat = source[source.index("export class Rat {"):source.index("export class UndoLog")].replace("export ", "")
    helpers = "".join(re.search(rf"function {name}\(.*?\n}}\n", source, re.S)[0]
                      for name in ("_gcd", "_groupInt", "_own"))
    methods = source[source.index('  fmt(v, kind = "") {'):source.index("  contains(container, needle)")]
    load = """
function load(v) {
  if (Array.isArray(v)) return v.map(load);
  if (v === null || typeof v !== "object") return v;
  if (v.__es === "none") return null;
  if (v.__es === "rat") return new Rat(BigInt(v.n), BigInt(v.d));
  if (v.__es === "ref") return {serial: v.serial, name: "Rex"};
  if (v.__es === "map") return new Map(v.pairs.map(([k, x]) => [load(k), load(x)]));
  if (v.__es === "set") return {__es: "set", items: v.items.map(load)};
  return {__es: v.__es, kind: v.kind, tag: v.tag, fields: v.fields.map(([k, x]) => [k, load(x)])};
}
"""
    script = ("const _BOOL_KIND = typeof true;\n" + helpers + rat + load + "class Page {\n" + methods + "}\n"
              + f"const pages = {json.dumps(pages)};\n"
              + "pages.map(([tables, value, type]) => Object.assign(new Page(), tables).fmt(load(value), type))"
              + ".join(String.fromCharCode(10))")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "fmt.js"
        path.write_text(script, encoding="utf-8")
        ran = subprocess.run(["osascript", "-l", "JavaScript", str(path)], capture_output=True, text=True, timeout=120)
    return ran.stdout.splitlines()


class CountedConditionTests(unittest.TestCase):
    DOGS = (
        "A dog has an age (number).\nA dog can be barking.\nA dog is young when its age is less than 3.\n"
        "There is a dog called Rex whose age is 1.\n"
    )

    def test_a_count_before_a_group_is_answered_with_the_sentence_that_counts(self):
        for written in ("at most 1 dog is young", "exactly one dog is young", "more than 1 dog is young",
                        "fewer than 2 dogs are young", "no more than 1 dog is young",
                        "at most 1 of the dogs is young", "at most 1 dog whose age is 1 is young",
                        "at most 1 dog is not young", "at least 2 dogs are barking"):
            with self.subTest(written):
                with self.assertRaises(EnglishError) as refused:
                    said(self.DOGS + f'If {written}:\n  Say "yes".\n')
                mend = refused.exception.message.partition("Write: ")[2]
                self.assertTrue(mend, refused.exception.message)
                said(self.DOGS + f'If {mend}:\n  Say "yes".\n')

    def test_at_least_1_is_read_as_at_least_one(self):
        self.assertEqual(said(self.DOGS + 'If at least 1 dog is young:\n  Say "yes".\n'), ["yes"])


if __name__ == "__main__":
    unittest.main()
