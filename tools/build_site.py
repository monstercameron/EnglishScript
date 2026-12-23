"""Bundle the compiler and the example programs for the project page in docs/.

    python tools/build_site.py

The page (docs/index.html) runs the real compiler in the browser with Pyodide.
A browser can only fetch what GitHub Pages serves, which is the docs folder, so
this script copies what the page needs into docs/play/:

    englishscript.zip   the englishscript package, as Pyodide unpacks it
    examples.json       the programs offered in the playground

It also runs every program printed in docs/index.html through the compiler and
writes what it says into the page, so that the page never shows an output the
compiler would not give.

Run it again after changing the compiler, an example, or a program on the
page. A test compares all three with the source and fails if one is out of date.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import importlib.util
import io
import json
import py_compile
import re
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAY = ROOT / "docs" / "play"
PYODIDE_CACHE_TAG = "cpython-312"

# The programs offered in the playground, in order: (file, title, note).
EXAMPLES = [
    ("helloworld", "Hello, world", "One sentence."),
    ("fizzbuzz", "FizzBuzz", "Loops, branches and “is divisible by”."),
    ("dragons", "Dragons, treasure and tax", "Kinds, adjectives, worked-out properties, verbs and rules."),
    ("invoices", "Late fees", "The same structures in a business setting."),
    ("tournament", "A tournament", "Values that may be missing, worked-out values, and leaving early."),
    ("triangle", "A shaded triangle", "The steps of a Vulkan program, drawn in characters."),
    ("todo", "A to-do list", "It asks for commands. Try: add Buy milk, done 1, list, quit."),
    ("sha256", "SHA-256 from first principles", "It takes a few seconds to set up, then asks for text to hash."),
    ("primes", "Primes and perfect numbers", "Testing, listing and factoring, all built on “is divisible by”."),
    ("euclid", "Euclid’s greatest common measure", "Two methods, by subtracting and by halving, and fractions in lowest terms."),
    ("fibonacci", "Fibonacci numbers", "A loop, a definition that uses itself, and a number of twenty-one digits."),
    ("roots", "Square roots and pi", "Exact fractions: Heron’s method, a search by halving, and Machin’s formula."),
    ("sorting", "Sorting and searching", "A row of things sorted by swapping, then searched by halving."),
    ("hanoi", "The Tower of Hanoi", "A verb that uses itself, moving four discs in fifteen moves."),
    ("collatz", "The Collatz puzzle", "While loops, skipping a round and stopping early."),
    ("caesar", "A cipher and a palindrome", "Taking text apart a letter at a time."),
    ("roman", "Roman numerals", "Into numerals and back, with a table made of things."),
    ("bank", "A small bank", "Money, percentages, a rule that is never broken, and Try."),
    ("life", "The Game of Life", "Forty-nine cells, each a thing, and a glider that walks."),
    ("almanac", "An almanac, from the chapters of a book",
     "It uses three chapters of the almanac book: a calendar, Roman numerals and the feasts of the year."),
    ("triage", "Sorting the post with a model",
     "A model judges which team each letter belongs to, and the program decides in three bands. Here you answer as the model."),
    ("web_counters", "Three counters for the web",
     "One thing made three times: a kind that holds its own note and buttons, a verb that builds it, and one answer for them all."),
    ("web_almanac", "An almanac for the web",
     "A menu, a table and a link over the chapters of the almanac book. Run it, and its page appears under what it says."),
    ("web_todo", "A to-do list for the web",
     "The program behind “A page”, in four chapters of the tasks book. Run it, and its page appears under what it says."),
    ("state_machine", "Maps, sets, tagged unions and JSON",
     "Typed maps and sets, Go/TS-style tagged unions with exhaustive narrowing, catchless Try/Either way cleanup, inline conditionals, and JSON round-tripping."),
    ("release_calendar", "Release calendar (dates, ordering & stats)",
     "Exact calendar dates, date arithmetic, sorting things by property, projection, and list statistics."),
    ("web_components", "Reusable components & keyed lists",
     "Encapsulated Inside each component widgets with private state and declarative Keep a ... for each keyed list reconciliation."),
    ("web_async_demo", "Async, fetch & components in Pyodide",
     "Debounced search with cancellation, live browser fetch, background clock ticks, dates, tagged unions, and keyed components."),
    ("mini_compiler", "Mini expression compiler (0.1.0)",
     "A complete lexer, mutually recursive descent parser, recursive AST evaluator, and Python emitter written in EnglishScript 0.1.0."),
    ("four_systems", "Four systems together (0.1.0)",
     "Immutable value records, System 1 Judge, System 2 Ask the model, returning verbs, and System 3 compile-time proofs in one file."),
    ("showcase_1_0", "EnglishScript 1.0 showcase",
     "Refinement types, multi-word kinds, generics, behavioral contracts, privacy, atomic blocks, retries, multi-currency, seeded randomness, and System 3 proofs in EnglishScript 1.0.0."),
    ("revision_lab", "Live Discount Revision Lab",
     "Two proved rewrites, observed results, and restoration to revision 1. Edit a candidate body in the playground to try the same sealed contract."),
]

REVISION_CANDIDATE_FIXTURES = [
    "site/revision_lab/rejected/aggressive.english",
    "site/revision_lab/rejected/negative.english",
    "site/revision_lab/rejected/fixed.english",
]


# Programs a page of the site fetches as they are, from examples/ into docs/play/.
COPIES = ["web_todo.english"]


def copy_text(name):
    return (ROOT / "examples" / name).read_text(encoding="utf-8").replace("\r\n", "\n")


# The books a program in the browser can use: folders of chapters in examples/.
SHELF = ["almanac", "tasks"]


def shelf_text():
    """Every chapter of every book on the shelf, as {"almanac/calendar.english": its text}."""
    files = {}
    for book in SHELF:
        for path in sorted((ROOT / "examples" / book).glob("*.english")):
            files[f"{book}/{path.name}"] = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return json.dumps(files, indent=1, ensure_ascii=False) + "\n"


# The playground's "How to say it" list: (what you want, the sentences, a note).
# Read in order they make one program, which a test compiles and runs.
PHRASES = [
    ("Describe a kind of thing",
     "A pet has an age (number) and a home (text).",
     "The type goes in brackets: number, money, text, percent, or another kind."),
    ("Make a thing",
     'There is a pet called Rex whose age is 3 and whose home is "the kitchen".',
     "Every property the kind has must be given."),
    ("Say something",
     'Say "{Rex} is {Rex\'s age} and lives in {Rex\'s home}."',
     "Anything in {braces} is worked out and filled in."),
    ("Remember a value",
     "Let the total be 0.",
     "A name means one thing: to change it later, use Set or Add."),
    ("Change a value",
     "Add 5 to the total.\nSet Rex's age to 4.",
     "Also: Subtract ... from ..., Multiply ... by ..., Divide ... by ..."),
    ("Decide",
     'If Rex\'s age is more than 3:\n  Say "Rex is grown."\nOtherwise:\n  Say "Rex is a pup."',
     "Compare with: is, is not, is less than, is more than, is at least, is at most, is divisible by."),
    ("Describe with an adjective",
     "A pet is old when its age is at least 10.",
     "Then you can write: If Rex is old:  or  For each old pet:"),
    ("Go through every thing",
     'For each pet:\n  Say "{its name} is {its age}."',
     "Inside the block, “it” and “the pet” mean the current one."),
    ("Repeat",
     'Repeat 3 times:\n  Say "Again."',
     "Or: While the total is less than 10:"),
    ("Count and add up",
     "Say the number of pets.\nSay the total age of all pets.",
     "A group can be narrowed: the number of old pets."),
    ("Teach a verb",
     'To feed a pet with a treat (text):\n  Say "{the pet} eats the {the treat}."\n\nFeed Rex with "biscuit".',
     "Prepositions name the roles: with, to, from, for, on, at, by, against..."),
    ("Work out a value",
     "To work out the double (number) of a count (number):\n  The answer is the count * 2.\n\nSay the double of 21.",
     "Working out may not change anything or say anything."),
    ("Ask a question",
     'Ask "What is your name?" and let the visitor (text) be the reply.\nSay "Hello, {the visitor}."',
     "The reply can be text, a number, money, a percent, or yes or no."),
    ("Something that may be missing",
     'A child has an age (number) and a friend (pet, if any).\nThere is a child called Sam whose age is 7.\n\nIf Sam has a friend:\n  Say "Sam\'s friend is {Sam\'s friend}."\nOtherwise:\n  Say "Sam has no pet yet."',
     "“if any” means the compiler makes you check before using it."),
    ("State a rule",
     "A pet's age is never less than 0.",
     "Checked every time a pet's age changes. Also: always."),
    ("Keep a map and a set",
     'Let stock be an empty map from text to number.\nSet the entry for "apples" in stock to 6.\nLet tags be a set of "fresh", "local" and "fresh".',
     "Look up safely with: the entry for \"apples\" in stock or else 0."),
    ("Work with dates",
     'Let launch be the date "2026-03-01".\nLet deadline be 14 days after launch.\nSay "{the days from launch to deadline} days ({the weekday of launch})."',
     "Also: days before, comes before, comes after, today."),
    ("Model states with a tagged union",
     'A parcel is one of:\n  waiting.\n  sent with a courier (text).\nLet shipment (parcel) be sent whose courier is "NorthPost".\nDepending on shipment:\n  For waiting:\n    Say "Waiting."\n  For sent:\n    Say "Sent via {shipment\'s courier}."',
     "Each branch narrows shipment so variant fields are checked before running."),
    ("Choose inline",
     'Let status be "ready" if (the entry for "apples" in stock or else 0) is more than 0, otherwise "empty".\nSay status.',
     "Also: Try: ... Either way: for cleanup, and the json of ... for JSON."),
    ("Define an immutable value record",
     'A point is a record with an x (number) and a y (number).\nLet origin be a point whose x is 0 and whose y is 0.\nLet shifted be a copy of origin whose x is 3.\nSay "{shifted\'s x}, {shifted\'s y}."',
     "Value records compare by field values, copy cleanly, and work with JSON, models, and proofs."),
    ("Teach a verb that gives a value",
     'To bump a count (number), giving (number):\n  The answer is the count + 1.\nBump 4 and let next count be the result.\nSay next count.',
     "Handle the result with \"and let ... be the result\", \"and set ... to the result\", or \"and ignore the result\"."),
    ("Slice text and inspect characters",
     'Let greeting be letters 1 to 5 of "Hello, world".\nLet code be the character code of "A".\nIf "9" is a digit and " " is a space:\n  Say "{greeting} ({code})."',
     "Also: split by, trimmed, the position of ... in ..., the character for, numerator, denominator, and greatest common divisor."),
    ("Constrain a value type (1.0)",
     'A discount is a percent between 0% and 100%.\nA quantity is a whole number that is never negative.\nLet deal cut (discount) be 15%.\nSay "{deal cut} off."',
     "Checked at compile time, runtime, JSON, and Ask the model, and assumed automatically by System 3."),
    ("Define a generic record or choice (1.0)",
     'A box of any item type is a record with a content of that type.\nLet parcel box (box of text) be a box of text whose content is "books".\nSay parcel box\'s content.',
     "Also works for generic tagged unions: A result of any value type is one of: success with a value of that type. failure with a reason (text)."),
    ("Require a behavioral contract (1.0)",
     'A pricing rule must know how to:\n  work out the fee (USD) for a base (USD).\nFlat Fee is a pricing rule:\n  To work out the fee (USD) for a base (USD):\n    The answer is $2.\nSay Flat Fee\'s fee for $20.',
     "Add must promise that: to verify effects, frames, and System 3 postconditions on every conforming provider."),
    ("Protect private data and group atomic changes (1.0)",
     'A vault has a permanent label (text), a balance (USD) and a private key (text).\nThere is a vault called Main Vault whose label is "V-1" and whose balance is $50 and whose key is "SECRET".\nTogether as one change:\n  Subtract $10 from Main Vault\'s balance.\nSay "{Main Vault\'s label}: {Main Vault\'s balance}."',
     "Private/confidential fields cannot leak to models, web, files, or JSON; atomic blocks roll back cleanly on failure."),
    ("Convert currencies and check every item (1.0)",
     'Let euro tag be €20.\nLet dollar tag be euro tag converted to USD at 1.1.\nLet fees be a list of $5 and $12.\nIf every fee in fees is at least $1:\n  Say "{euro tag} = {dollar tag}."',
     "Strict currency isolation (USD, EUR, GBP, JPY, custom); add Use the random library. at the top for seeded replayable randomness."),
    ("Retry a flaky step (1.0)",
     'Try up to 3 times:\n  Say "Attempt succeeded."\nIf that fails:\n  Say "All attempts failed."',
     "Add waiting 1 second between attempts: for paced retries with full state rollback between attempts."),
    ("Test your program",
     "For example, Rex's age is 4.",
     "If it is not true when the program gets here, the program stops and says so."),
]


def phrases_program():
    """Every phrase in order, as one program."""
    return "\n\n".join(sentences for _, sentences, _ in PHRASES) + "\n"


def phrases_text():
    rows = [{"want": want, "sentences": sentences, "note": note} for want, sentences, note in PHRASES]
    return json.dumps(rows, indent=1, ensure_ascii=False) + "\n"


def package_sources():
    """(name inside the zip, bytes) for every Python file of the package, in a fixed order."""
    package = ROOT / "englishscript"
    # The language server and the rename tool are for an editor. A browser has no use for them.
    files = sorted(path for path in package.rglob("*.py")
                   if "__pycache__" not in path.parts and path.name not in ("server.py", "rename.py"))
    return [(path.relative_to(ROOT).as_posix(), path.read_bytes().replace(b"\r\n", b"\n")) for path in files]


def bytecode(name, source, folder):
    path = Path(folder) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(source)
    cached = Path(importlib.util.cache_from_source(path))
    py_compile.compile(path, cfile=cached, dfile=name, doraise=True,
                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
    return cached.relative_to(folder).as_posix(), cached.read_bytes()


def package_files():
    """The package's sources and, so that Pyodide need not compile them on each load, their bytecode."""
    if sys.implementation.cache_tag != PYODIDE_CACHE_TAG:
        raise SystemExit(f"Pyodide runs {PYODIDE_CACHE_TAG}: build the bundle with that Python, "
                         f"not {sys.implementation.cache_tag}.")
    sources = package_sources()
    with tempfile.TemporaryDirectory() as folder:
        return sources + [bytecode(name, source, folder) for name, source in sources]


def build_zip():
    """The package as a zip. The dates are fixed, so the same source gives the same file."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in package_files():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 0
            archive.writestr(info, data)
    return buffer.getvalue()


def build_examples():
    examples = []
    for name, title, note in EXAMPLES:
        source = (ROOT / "examples" / f"{name}.english").read_text(encoding="utf-8")
        examples.append({"id": name, "title": title, "note": note, "source": source})
    return examples


def examples_text():
    return json.dumps(build_examples(), indent=1, ensure_ascii=False) + "\n"


# A program printed on the page, and the place just after it for what it says.
SNIPPET = re.compile(
    r'(<pre class="program" data-expect="(ok|refused)">)(.*?)(</pre>\s*<pre class="output[^"]*">)(.*?)(</pre>)',
    re.S,
)


def snippet_output(source, expect):
    """What the compiler says for a program on the page: its lines, or its refusal."""
    sys.path.insert(0, str(ROOT))
    from englishscript import EnglishError, compile_source

    said, refusal = [], None
    try:
        # Chapters and books are looked for in examples/, as the tests and the browser do.
        compile_source(source, folder=ROOT / "examples").run(said.append, lambda question: None)
    except EnglishError as error:
        refusal = error.render()
    if (refusal is not None) != (expect == "refused"):
        found = "refused" if refusal is not None else "accepted"
        raise SystemExit(f"A program on the page is marked {expect!r} but was {found}:\n\n{source}\n\n{refusal or ''}")
    if refusal is not None:
        said = said + ([""] if said else []) + [refusal]
    return "\n".join(said)


SITE_DOCS = (
    "docs/SYNTAX.md",
    "docs/OPPOSITION.md",
    "docs/VULKAN.md",
    "docs/PAGE.md",
    "docs/WEB.md",
    "docs/EDITORS.md",
    "docs/CONCERNS.md",
    "docs/RESEARCH.md",
    "docs/PROOFS.md",
    "docs/V1_DESIGN.md",
)

SPA_REDIRECTS = (
    ("playground.html", "/playground", "The playground — EnglishScript",
     "Write and run EnglishScript live in the browser."),
    ("demos.html", "/demos", "Demos & new syntax — EnglishScript",
     "Runnable demos of maps, sets, dates, tagged unions, components, keyed lists, and live Pyodide async."),
    ("todo.html", "/todo", "A page — EnglishScript",
     "A live to-do list written in EnglishScript."),
    ("compare.html", "/compare", "Beside JavaScript and Java — EnglishScript",
     "Compare EnglishScript with JavaScript and Java."),
    ("opposition.html", "/opposition", "The opposition — EnglishScript",
     "Seventy years of English-like programming languages."),
    ("systems.html", "/systems", "Four systems — EnglishScript",
     "Exact rules, statistical judges, language models, and compile-time proofs."),
    ("proofs.html", "/proofs", "Live proofs — EnglishScript",
     "Compile-time verification of EnglishScript promises and invariants."),
    ("reference.html", "/reference", "The grammar — EnglishScript",
     "Every sentence the EnglishScript compiler accepts."),
    ("how.html", "/how", "The machinery — EnglishScript",
     "How the EnglishScript compiler, prover, and single-HTML runtime work."),
    ("fizzbuzz.html", "/fizzbuzz", "FizzBuzz, every way — EnglishScript",
     "EnglishScript FizzBuzz beside seventy years of English-like languages."),
    ("vulkan.html", "/vulkan", "The Vulkan library — EnglishScript",
     "Draw shaded triangles on a graphics card from EnglishScript."),
    ("page.html", "/page", "The page library — EnglishScript",
     "Web pages written in EnglishScript."),
    ("editors.html", "/editors", "In an editor — EnglishScript",
     "Language server diagnostics, hover, completion, and safe renaming."),
    ("concerns.html", "/concerns", "Risks and open questions — EnglishScript",
     "Forty-two concerns measured against the EnglishScript compiler."),
)


def site_extra_files():
    files = {}
    for name, _, _ in EXAMPLES:
        path = ROOT / "examples" / f"{name}.english"
        files[f"examples/{name}.english"] = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    for name in REVISION_CANDIDATE_FIXTURES:
        path = ROOT / name
        files[name] = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    studio = ROOT / "examples" / "web_studio.english"
    if studio.is_file():
        files["examples/web_studio.english"] = studio.read_text(encoding="utf-8").replace("\r\n", "\n")
    for book in SHELF:
        for path in sorted((ROOT / "examples" / book).glob("*.english")):
            text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
            files[f"{book}/{path.name}"] = text
            files[f"examples/{book}/{path.name}"] = text
    for rel in SITE_DOCS:
        path = ROOT / rel
        if path.is_file():
            files[rel] = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    content_dir = ROOT / "site" / "content"
    if content_dir.is_dir():
        for path in sorted(content_dir.glob("*.md")):
            files[f"content/{path.name}"] = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return files


def build_site_pages(runtime_zip=None):
    sys.path.insert(0, str(ROOT))
    from englishscript.app_builder import build_hybrid_app_site

    entry = ROOT / "site" / "main.english"
    return build_hybrid_app_site(
        entry.read_text(encoding="utf-8"),
        folder=entry.parent,
        name=entry.name,
        runtime_zip=runtime_zip,
        extra_files=site_extra_files(),
        flat_html=True,
        reserved_files=("studio.html", "async_demo.html"),
        postprocess_html=site_metadata,
    )


def spa_page(runtime_zip=None):
    return build_site_pages(runtime_zip=runtime_zip).files["index.html"].decode("utf-8")


def studio_page(runtime_zip=None):
    sys.path.insert(0, str(ROOT))
    from englishscript.app_builder import build_app_html

    entry = ROOT / "examples" / "web_studio.english"
    rendered = build_app_html(
        entry.read_text(encoding="utf-8"),
        folder=entry.parent,
        name=entry.name,
        runtime_zip=runtime_zip,
    )
    return site_metadata(rendered, "studio.html")


def async_demo_page(runtime_zip=None):
    sys.path.insert(0, str(ROOT))
    from englishscript.app_builder import build_app_html

    entry = ROOT / "examples" / "web_async_demo.english"
    rendered = build_app_html(
        entry.read_text(encoding="utf-8"),
        folder=entry.parent,
        name=entry.name,
        runtime_zip=runtime_zip,
    )
    return site_metadata(rendered, "async_demo.html")


def redirect_page(name, route, title, description):
    target = f"./#{route}"
    page = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title, quote=False)}</title>
<meta name="description" content="{html.escape(description, quote=True)}">
<meta http-equiv="refresh" content="0;url={html.escape(target, quote=True)}">
<style>
  body {{ margin: 0; min-height: 100dvh; display: flex; align-items: center; justify-content: center;
         background: #f5eedc; color: #2a2118; font: 1.25rem/1.5 Georgia, serif; text-align: center; padding: 24px; }}
  a {{ color: #8f1d14; }}
</style>
<script>location.replace({json.dumps(target)} + (location.hash || ""));</script>
</head>
<body>
<p>Opening <a href="{html.escape(target, quote=True)}">{html.escape(title, quote=False)}</a>…</p>
</body>
</html>
'''
    return site_metadata(page, name)


WRITTEN = []
PRINTED = []


def render_page(page):
    """The page with the output of every printed program filled in from the compiler."""
    def fill(match):
        opening, expect, program, between, _, closing = match.groups()
        output = snippet_output(html.unescape(program), expect)
        return opening + program + between + html.escape(output, quote=False) + closing
    return SNIPPET.sub(fill, page)


def reference_page():
    """docs/reference.html: the syntax reference, printed from docs/SYNTAX.md."""
    import pages

    source = pages.Markdown((ROOT / "docs" / "SYNTAX.md").read_text(encoding="utf-8"))
    return pages.document(
        title="The grammar of EnglishScript",
        description="Every sentence the EnglishScript compiler accepts, with examples that run in the page.",
        current="reference.html",
        heading="The Grammar",
        standfirst="Every sentence the compiler accepts. The examples run where they stand, and each one builds on the "
                   "small world described at the start. Chapters 12 to 14 are designs that have not been built.",
        body=source.render(),
        contents=source.contents(later=("12", "13", "14")),
        colophon='Printed from <a href="' + pages.SOURCE + '/blob/main/docs/SYNTAX.md">docs/SYNTAX.md</a> by '
                 "<code>tools/build_site.py</code>. Every example on this page is run by the test suite.",
    )


def vulkan_page():
    """docs/vulkan.html: the vulkan library's page, printed from docs/VULKAN.md."""
    import pages

    source = pages.Markdown((ROOT / "docs" / "VULKAN.md").read_text(encoding="utf-8"))
    return pages.document(
        title="The vulkan library of EnglishScript",
        description="Draw shaded triangles on a graphics card from EnglishScript, through the real Vulkan API.",
        current="vulkan.html",
        heading="The Vulkan Library",
        standfirst="English sentences that draw on a real graphics card, each beside the Vulkan calls it makes.",
        body=source.render(),
        runnable=False,
        colophon='Printed from <a href="' + pages.SOURCE + '/blob/main/docs/VULKAN.md">docs/VULKAN.md</a> by '
                 "<code>tools/build_site.py</code>.",
    )


def page_library_page():
    """docs/page.html: the page library's page, printed from docs/PAGE.md."""
    import pages

    source = pages.Markdown((ROOT / "docs" / "PAGE.md").read_text(encoding="utf-8"))
    return pages.document(
        title="The page library of EnglishScript",
        description="Web pages written in EnglishScript: seven kinds of thing that are elements of a page, bound both ways.",
        current="page.html",
        heading="The Page Library",
        standfirst="Things that are elements of a web page, and the sentences that answer a press or a keystroke.",
        body=source.render(),
        runnable=False,
        colophon='Printed from <a href="' + pages.SOURCE + '/blob/main/docs/PAGE.md">docs/PAGE.md</a> by '
                 "<code>tools/build_site.py</code>.",
    )


def concerns_page():
    """docs/concerns.html: the risks and open questions, printed from docs/CONCERNS.md."""
    import pages

    source = pages.Markdown((ROOT / "docs" / "CONCERNS.md").read_text(encoding="utf-8"))
    return pages.document(
        title="Risks and open questions about EnglishScript",
        description="Forty-two concerns about EnglishScript, each measured or probed against the compiler and given a verdict.",
        current="concerns.html",
        heading="Risks and Open Questions",
        standfirst="Forty-two concerns raised about the language, and what measuring the compiler says about each.",
        body=source.render(),
        runnable=False,
        colophon='Printed from <a href="' + pages.SOURCE + '/blob/main/docs/CONCERNS.md">docs/CONCERNS.md</a> by '
                 "<code>tools/build_site.py</code>.",
    )


def editors_page():
    """docs/editors.html: using EnglishScript from an editor, printed from docs/EDITORS.md."""
    import pages

    source = pages.Markdown((ROOT / "docs" / "EDITORS.md").read_text(encoding="utf-8"))
    return pages.document(
        title="EnglishScript in an editor",
        description="A language server and a rename tool for EnglishScript: marks as you type, corrections, hover, completion and safe renaming.",
        current="editors.html",
        heading="In an Editor",
        standfirst="A language server that marks a program as you write it, and a rename that the compiler checks.",
        body=source.render(),
        runnable=False,
        colophon='Printed from <a href="' + pages.SOURCE + '/blob/main/docs/EDITORS.md">docs/EDITORS.md</a> by '
                 "<code>tools/build_site.py</code>.",
    )


def opposition_page():
    """docs/opposition.html: the other English-like languages, printed from docs/OPPOSITION.md."""
    import pages

    source = pages.Markdown((ROOT / "docs" / "OPPOSITION.md").read_text(encoding="utf-8"))
    return pages.document(
        title="EnglishScript and its rivals",
        description="The English-like programming languages since 1955, and the new languages that ask a model: what each did with ambiguity, and what EnglishScript should borrow or fear.",
        current="opposition.html",
        heading="The Opposition",
        standfirst="Seventy years of programming in English, and the new languages that ask a model, set beside this one.",
        body=source.render(),
        contents=source.contents(),
        runnable=False,
        colophon='Printed from <a href="' + pages.SOURCE + '/blob/main/docs/OPPOSITION.md">docs/OPPOSITION.md</a> by '
                 "<code>tools/build_site.py</code>. Gathered in November 2026; every claim that matters links to its source.",
    )


def fizzbuzz_page():
    """docs/fizzbuzz.html: FizzBuzz in EnglishScript beside FizzBuzz in each rival."""
    import rivals

    return site_metadata(render_page(rivals.page()), "fizzbuzz.html")


def systems_page():
    """docs/systems.html: System 0, 1, 2 and 3, with every example run as the page is built."""
    import systems

    return systems.page()


def proofs_page():
    """docs/proofs.html: passing and failing proof demos, checked live as the page is built."""
    import proofs

    return proofs.page()


def site_metadata(page, name):
    import pages

    head_match = re.search(r"<head\b[^>]*>(.*?)</head\s*>", page, re.S | re.I)
    if not head_match:
        raise ValueError(f"Missing head in {name}")
    head = head_match.group(1)
    managed = (r'<link rel="canonical"[^>]*>|'
               r'<link rel="(?:icon|apple-touch-icon)"[^>]*href="(?:\.\./)*assets/(?:favicon\.ico|favicon-32\.png|apple-touch-icon\.png)"[^>]*>|'
               r'<meta property="og:(?:title|description|url|type|site_name|image|image:alt|image:width|image:height|image:type)"[^>]*>|'
               r'<meta name="twitter:(?:card|title|description|image|image:alt)"[^>]*>')
    head = re.sub(r"(?m)^[ \t]*(?:" + managed + r")[ \t]*\n", "", head)
    title_match = re.search(r"(?m)^([ \t]*)<title>(.*?)</title>", head, re.S | re.I)
    description_match = re.search(r'<meta\s+name="description"\s+content="([^"]*)"\s*/?>', head, re.I)
    if not title_match or not description_match:
        raise ValueError(f"Missing title or description in {name}")
    indent, title = title_match.groups()
    description = html.unescape(description_match.group(1))
    title = html.unescape(title)
    before_title = head[:title_match.start()]
    if not re.search(r'<meta\s+name="theme-color"', head, re.I):
        before_title += indent + f'<meta name="theme-color" content="{pages.THEME_COLOR}">\n'
    tags = pages.share_tags(name, title, description)
    head = before_title + title_match.group() + "\n" + "\n".join(indent + tag for tag in tags) + head[title_match.end():]
    return page[:head_match.start(1)] + head + page[head_match.end(1):]


def red_chapters():
    sys.path.insert(0, str(ROOT))
    from englishscript import compile_file

    program = compile_file(ROOT / "docs" / "red" / "main.english")
    return [unit.file for unit in program.compiler.chapters.values()]


RED_HOST = ["main.js", "worker.js", "audio.js", "save-cache.js", "keys.js",
            "style.css", "source.css", "keys.css", "bridge.py"]


def red_host_version():
    digest = hashlib.sha256()
    for path in [ROOT / "docs" / "red" / name for name in RED_HOST] + [PLAY / "worker-start.js", PLAY / "page-host.js"]:
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:12]


def stamped_red_page():
    page = ROOT / "docs" / "red" / "index.html"
    text = page.read_text(encoding="utf-8")
    return re.sub(r'((?:src|href)="(?:\.\./play/)?[\w-]+\.(?:js|css))(?:\?v=[0-9a-f]+)?"', rf'\1?v={red_host_version()}"', text)


def stamp_red_page():
    page = ROOT / "docs" / "red" / "index.html"
    page.write_text(stamped_red_page(), encoding="utf-8", newline="\n")


def _all_outputs():
    sys.path.insert(0, str(ROOT / "tools"))
    sys.path.insert(0, str(ROOT))
    from englishscript.app_builder import build_runtime_zip

    outputs = {}
    outputs["red/chapters.json"] = (json.dumps(red_chapters(), indent=2) + "\n").encode("utf-8")
    bundle = build_zip()
    outputs["play/englishscript.zip"] = bundle
    outputs["play/examples.json"] = examples_text().encode("utf-8")
    outputs["play/phrases.json"] = phrases_text().encode("utf-8")
    outputs["play/shelf.json"] = shelf_text().encode("utf-8")
    for name in COPIES:
        outputs[f"play/{name}"] = copy_text(name).encode("utf-8")

    app_zip = build_runtime_zip()
    hybrid = build_site_pages(runtime_zip=app_zip)
    for rel, data in hybrid.files.items():
        outputs[rel] = data
    outputs["studio.html"] = studio_page(runtime_zip=app_zip).encode("utf-8")
    outputs["async_demo.html"] = async_demo_page(runtime_zip=app_zip).encode("utf-8")

    red_index = ROOT / "docs" / "red" / "index.html"
    if red_index.exists():
        outputs["red/index.html"] = site_metadata(stamped_red_page(), "red/index.html").encode("utf-8")
    boulder_index = ROOT / "docs" / "boulder" / "index.html"
    if boulder_index.exists():
        outputs["boulder/index.html"] = site_metadata(boulder_index.read_text(encoding="utf-8"), "boulder/index.html").encode("utf-8")
    return outputs, hybrid


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build or check the published EnglishScript site in docs/.")
    parser.add_argument("--check", action="store_true", help="Verify docs/ matches a fresh build without writing files.")
    args = parser.parse_args(argv)

    outputs, hybrid = _all_outputs()
    for report in hybrid.reports:
        print(f"route {report.route} -> docs/{report.file_path} [{report.mode}]: {report.reason}")

    docs = ROOT / "docs"
    if args.check:
        mismatched = []
        for rel, expected in sorted(outputs.items()):
            path = docs / rel
            if not path.exists() or path.read_bytes() != expected:
                mismatched.append(f"docs/{rel}")
        if mismatched:
            print("Site build is out of date:", file=sys.stderr)
            for item in mismatched:
                print(f"  {item}", file=sys.stderr)
            return 1
        print(f"Site build check passed ({len(outputs)} files match).")
        return 0

    PLAY.mkdir(parents=True, exist_ok=True)
    for rel, data in sorted(outputs.items()):
        path = docs / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_bytes() != data:
            path.write_bytes(data)
            print(f"docs/{rel}: updated")
    return 0



if __name__ == "__main__":
    sys.exit(main())
