import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

from englishscript import compile_source
from englishscript.__main__ import main
from englishscript.libraries.page import _rewrite_prose_href

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["README.md", *(f"docs/{name}.md" for name in (
    "CONCERNS", "CONTINUATION", "EDITORS", "HELP", "LANGUAGES", "NATIVE", "PAGE", "PROOFS", "READER_STUDY", "REPORTS",
    "VULKAN", "WEB"))]
PAGE_LIBRARY = "Use the page library.\n"
FORMS = {
    "plural": """A person (plural people) has an age (number).
""",
    "stored": """A task can be done.
A task has a title (text).
There is a task called Mow whose title is "m".
Now Mow is done.
""",
    "worked": """A dragon has a hoard (money).
The tax of a dragon is 10% of its hoard.
""",
    "rule": """A knight has a purse (money).
A knight's purse is never less than $0.
""",
    "new": """A dragon has an age (number) and a lair (text).
A treasure has a worth (money) and an owner (dragon).
The hoard of a dragon is the total worth of its treasures.
A dragon is ancient when its age is at least 500.
There is a dragon called Smaug whose age is 771 and whose lair is "Erebor".
There is a treasure called Goblet whose worth is $12,000 and whose owner is Smaug.
Let the chick be a new dragon whose age is 0 and whose lair is "x".
Let found be the dragon called "Smaug".
""",
    "shapes": """A dragon has an age (number) and a lair (text).
A treasure has a worth (money) and an owner (dragon).
The hoard of a dragon is the total worth of its treasures.
A dragon is ancient when its age is at least 500.
There is a dragon called Smaug whose age is 771 and whose lair is "Erebor".
There is a treasure called Goblet whose worth is $12,000 and whose owner is Smaug.
A knight has a purse (money).
To send a knight against a dragon:
  Say "go".
To send a sum (money) to a knight:
  Add the sum to the knight's purse.
There is a knight called Gawain whose purse is $5.
Send Gawain against Smaug.
Send $5 to Gawain.
""",
    "vars": """Let the total be 0.
Set the total to 4.
Add 1 to the total.
Subtract 1 from the total.
Multiply the total by 2.
Divide the total by 2.
Let the tax rate always be 10%.
""",
    "missing": """A horse has a speed (number).
A rider has a mount (horse, if any).
There is a rider called Wat.
If Wat has a mount:
  Say "yes".
Say Wat's mount's speed or else 0.
""",
    "bounty": """A dragon has an age (number) and a lair (text).
A treasure has a worth (money) and an owner (dragon).
The hoard of a dragon is the total worth of its treasures.
A dragon is ancient when its age is at least 500.
There is a dragon called Smaug whose age is 771 and whose lair is "Erebor".
There is a treasure called Goblet whose worth is $12,000 and whose owner is Smaug.
To work out the bounty (money) for a dragon:
  The answer is $5.
Say the bounty for Smaug.
""",
    "text": """Say the length of "abc".
Say "abc" in upper case.
Say the first 3 letters of "abcdef".
Say "3" as a number or else 0.
If "abc" contains "b":
  Say "x{new line}y".
If "abc" starts with "a":
  Say "y".
If "a" comes before "b":
  Say "z".
""",
    "yn": """A dragon has an age (number) and a lair (text).
A treasure has a worth (money) and an owner (dragon).
The hoard of a dragon is the total worth of its treasures.
A dragon is ancient when its age is at least 500.
There is a dragon called Smaug whose age is 771 and whose lair is "Erebor".
There is a treasure called Goblet whose worth is $12,000 and whose owner is Smaug.
Let ready (yes or no) be no.
Let old be whether Smaug is ancient.
If ready is yes:
  Say "r".
""",
    "lists": """Let the scores be a list of 3, 8 and 5.
Let blank be an empty list of numbers.
Add 10 to the scores.
Say item 2 of the scores or else 0.
Set item 2 of the scores to 9.
Say the total of the scores.
Let ranked be the scores in order.
Say the smallest of scores or else 0.
Let the names be a list of "a" and "b".
Say the names joined with ", ".
If 10 is in the scores:
  Say "in".
""",
    "item2": """Let the scores be a list of 3, 8 and 5.
Say item 2 of the scores.
""",
    "sorted": """An event is a record with a label (text) and a due (number).
Let schedule be a list of (an event whose label is "a" and whose due is 2).
Say the number of items in (schedule in order of due).
Let labels be the label of each item in schedule.
""",
    "maps": """Let stock be an empty map from text to number.
Set the entry for "lantern" in stock to 5.
Say the entry for "lantern" in stock or else 0.
Let shelf be the keys of stock.
Let tags be a set of "a", "b".
Add "c" to tags.
Say the json of stock.
""",
    "dates": """Let kickoff be the date "2026-03-01".
Let launch be 14 days after kickoff.
Let freeze be 3 days before launch.
Say the days from kickoff to launch.
Say the weekday of kickoff.
If freeze comes before launch:
  Say "ok".
Say today.
""",
    "union": """A loadstate is one of:
  waiting.
  ready with a count (number).
Let state (loadstate) be ready whose count is 4.
Depending on state:
  For waiting:
    Say "w".
  For ready:
    Say state's count.
""",
    "inline": """Let n be 3.
Let verdict be "yes" if n is more than 0, otherwise "no".
Say n clamped between 0 and 100.
Let encoded be "{{""a"":1}}".
Let back be encoded from json as (map from text to number).
""",
    "arith": """Say the remainder of 17 divided by 5.
Say 17 rounded up to the nearest 5.
Say 2 raised to the power of 10.
Say the square root of 81.
Say the larger of $5 and $8.
Say the absolute value of -4.
""",
    "mood": """A mood is one of sleepy, grumpy or content.
A cat has a mood (mood).
""",
    "try": """Try:
  Fail because "x".
If that fails:
  Say the problem.
Either way:
  Say "z".
""",
    "again": """Try:
  Try:
    Fail because "x".
  If that fails:
    If the problem is a broken rule:
      Say "b".
    Fail again.
If that fails:
  Say "q".
""",
    "model": """A letter has a body (text).
There is a letter called Note whose body is "x".
Ask the model "In one line, what does the customer want?" about Note's body and let the gist (text) be the reply.
""",
    "judge": """A team is one of sales or repairs.
Let the letter be "x".
Judge "Which team should handle this?" about the letter and let the pick (team) be the verdict and the sureness (percent) be the likelihood.
""",
    "when": """Use the page library.
There is a button called Adder whose label is "A".
There is a field called Entry.
Whenever Adder becomes pressed:
  Say "p".
Whenever a card becomes not ticked:
  Say "n".
Whenever everything has settled:
  Say "s".
Whenever Adder is pressed or Entry is entered:
  Say "q".
""",
    "keep": """Use the page library.
A card is open when it is not ticked.
There is a note called Tally.
Let the showing be "open".
To work out the standing (number) of a card:
  The answer is 1.
Keep Tally's wording as "{the number of open cards} left".
Keep each card's order as the standing of the card.
Keep each card hidden when the showing is "open" and the card is ticked.
""",
    "past": """A patient has a chart version (number).
A patient's chart version may never decrease.
An order has a cost (money).
An order can be shipped.
An order can be cancelled.
An order can be paid.
Once an order is shipped, it may never become cancelled.
An order may never become shipped before it is paid.
""",
    "relation": """A clinician has a rank (number).
There is a clinician called Ana whose rank is 1.
There is a clinician called Lin whose rank is 2.
A junior (clinician) reports to a senior (clinician) when:
  The junior's rank is less than the senior's rank.
If Ana reports to Lin:
  Say "r".
""",
    "comp": """Let the numbers be a list of 1, 5 and 6.
Let big be the list of n * 2 for each n in the numbers where n is more than 4.
Let odd be the set of n * 2 for each n in the numbers where n is more than 4.
Say the total of n * 2 for each n in the numbers where n is more than 4.
Say the product of n * 2 for each n in the numbers where n is more than 4.
""",
    "before": """Let the squares (list of numbers) always be worked out before running:
  Let base be a list of 1 and 2.
  The answer is the list of n * n for each n in base.
""",
    "find": """Find whole numbers x and y at least 0 where:
  x + y is at most 4.
Maximize x.
If none exists:
  Say "n".
""",
    "suppose": """Let n be 1.
Suppose:
  Set n to 2.
Say n.
""",
    "undo": """Let n be 1.
Do as a step called "new chart":
  Set n to 2.
Undo the step called "new chart".
Say n.
""",
    "gen": """To count the evens up to a limit (number), giving each (number):
  Let n be 2.
  While n is at most the limit:
    Give the next value n.
    Add 2 to n.
""",
    "domain": """EnglishScript 1.35.
A probability belongs to [0, 1].
A quantity is ℕ₀.
""",
    "units": """A metre is a unit of length.
A kilometre is 1,000 metres.
""",
    "defaults": """A status is one of ready or done.
A fighter has a level (number) and a status (status).
A fighter also has some moves (list of text).
A fighter starts with a level of 1 and a status of ready.
""",
    "component": """Use the page library.
A task has a title (text) and a priority (number).
A task can be done.
A task is open when it is not done.
A taskrow is a kind of panel.
A taskrow has a job (task).
A look called Card has:
  Padding is 8 pixels.
Inside each taskrow:
  There is a note called Words.
There is a panel called Board.
Inside Board:
  Keep a taskrow, dressed as Card, for each open task in order of priority:
    job is the task.
""",
    "email": """Use the page library.
A person has a contact (email, if any).
A short email is an email whose length is at most 20.
""",
    "remove": """Use the page library.
There is a panel called Desk.
Inside Desk:
  A paragraph saying "x".
Remove Desk and everything inside it.
""",
    "provdis": """Use the page library.
A quantity is a whole number between 1 and 99.
There is a field called Quantity Box whose label is "Q", expecting a quantity.
There is a button called Submit whose label is "Order".
Keep Submit disabled when Quantity Box is not valid.
Submit is provably disabled when Quantity Box's value is nothing.
""",
    "the hoards": """A dragon has an age (number).
A treasure has a worth (money) and an owner (dragon).
The hoard of a dragon is the total worth of its treasures.
A dragon is ancient when its age is at least 500.
A dragon is poor when its hoard is less than $1,000.
There is a dragon called Smaug whose age is 771.
There is a treasure called Goblet whose worth is $12,000 and whose owner is Smaug.
Let the chick be a new dragon whose age is 0.
Say the number of ancient dragons.
Say the total worth of Smaug's treasures.
To announce a dragon:
  Say "{its name} is {its age}.".
For each poor dragon:
  Say "poor".
For each rival in dragons:
  Say "rival".
For each treasure:
  Skip this treasure.
If 9 is divisible by 3:
  Say "yes".
Otherwise if 2 is 3:
  Say "no".
Otherwise:
  Say "never".
For example, the hoard of Smaug is $12,000.
""",
    "the hall": """A treasure has a worth (money).
A hall has a shelf (list of treasures).
""",
    "the list": """A task has a position (number).
A task can be done.
Let the caption be "Sweep".
There is a new task called the caption whose position is 1.
For each task:
  Now the task is done.
  Remove the task.
""",
    "the words": """Let the line be "a b".
Let the parts be the words of the line.
Say the number of items in the parts.
For each word in the words of the line:
  Say the word.
Repeat 3 times:
  Stop repeating.
Let x be 7.
Say x clamped between 0 and 100.
Let done (yes or no) be no.
If done is yes:
  Say "done".
To pause:
  Stop.
End the program.
""",
    "the asking": """Ask "Age?" and let the age (number) be the reply.
Let the notes be the text of the file "notes.txt".
""",
    "the waiting": """Use the page library.
There is a field called Query.
Wait 120 milliseconds.
Whenever Query is changed, after 250 milliseconds of stillness, stopping any earlier run:
  Say "searching".
Let the rounds be 0.
Meanwhile:
  Every 500 milliseconds until the rounds is 3:
    Add 1 to the rounds.
""",
    "the web": """A status is a record with a label (text).
Use the web library.
Ask the web for "status.json" and let the report (status) be the reply.
""",
    "the letter": """A letter has a body (text).
There is a letter called Note whose body is "x".
To read a letter:
  Ask the model "In one line, what does the customer want?" about the letter and let the gist (text) be the reply.
""",
    "the broke": """A knight has a purse (money).
A knight is broke when its purse is $0.
Whenever a knight becomes broke:
  Say "broke".
""",
    "the ticked": """Use the page library.
Keep each card hidden when the card is ticked.
""",
    "the vulkan": """Use the vulkan library.
""",
    "the spanish": """Este programa está escrito en español.
Diga "hola".
""",
    "the dish": """Find whole numbers x and y at least 0 where:
  x + y is at least 4.
Minimize x + y.
If none exists:
  Say "none".
""",
    "a new": """A task has a position (number).
Let the title be "Sweep".
There is a new task called the title whose position is 1.
""",
    "a counted": """Let the words be "a b" split by " ".
Say the number of items in the words.
""",
    "a prefer": """Find an x (whole number between 1 and 5) and a y (whole number between 1 and 5) where:
  x + y is 6.
Prefer:
  The largest x.
If none exists:
  Fail because "none".
""",
    "a maybe": """Let score be 0.
Consider these possibilities:
  Possibility "One":
    Set score to 1.
  Possibility "Two":
    Set score to 2.
Carry out the possibility with the smallest score.
""",
    "a nothing": """To greet a guest (text):
  This verb changes nothing.
  Say "Hi, {guest}".
""",
}
CHAPTERS = {
    "calendar.english": """This chapter shares only leapness and weekday.
To work out the leapness (yes or no) of a year (number):
  The answer is yes.
To work out the weekday (text) of a year (number):
  The answer is "Monday".
""",
    "billing.english": """This chapter shares only fee.
To work out the fee (money) of a year (number):
  The answer is $1.
""",
}
CHAPTER_USES = ("Use the calendar chapter.\nSay the weekday of 3.\n", "Use the billing chapter as billing.\nSay billing's fee of 3.\n",
                "Use the calendar chapter of the almanac book.\nSay the weekday of 3.\n")
SPANISH = """Este programa está escrito en español.
Un caballero tiene un valor (número) y un bolso (dinero).
Una caja es un registro con una etiqueta (texto) y un precio (dinero).
Un producto tiene un precio (dinero) y un inventario (número).
Un caballero puede ser valiente.
Un caballero es veterano cuando su valor es mayor que 5.
El precio de un producto nunca es menor que $0.00.
El inventario de un producto siempre es al menos 0.
Hay un caballero llamado Ana cuyo valor es 8 y cuyo bolso es $20.00.
Hay un producto llamado Alpha cuyo precio es $1.00 y cuyo inventario es 3.
Ahora Ana es valiente.
Ahora Ana no es valiente.
Sea total (dinero) igual a $5.00.
Fije total a total más $1.00.
Fije el precio de Alpha al precio de Alpha más $1.00.
Para cada caballero valiente:
  Diga "x".
Cuando Ana se vuelve valiente:
  Diga "y".
Repita 1 vez:
  Diga "r".
Intente:
  Falle porque "z".
Si eso falla:
  Diga el problema.
De cualquier manera:
  Diga "w".
Para subir un articulo (producto) con un ajuste (dinero):
  Fije el precio de articulo a $3.00.
Para calcular el neto (dinero) de un precio (dinero) con una rebaja (dinero):
  La respuesta es $1.00.
En todos los casos, total es $6.00.
Por ejemplo, total es $6.00.
"""
BEFORE = {
    ("docs/REPORTS.md", "To withdraw an amount"): "An account has a balance (money).\n",
    ("docs/PAGE.md", "Keep Tally's wording"): (
        PAGE_LIBRARY + 'A card is open when it is not ticked.\nThere is a note called Tally.\nLet the showing be "open".\n'
        "To work out the standing (number) of a card:\n  The answer is 1.\n"),
}
NOT_PROGRAMS = {
    "docs/CONCERNS.md": ("python tools/research/",),
    "docs/PAGE.md": ("Remember <text>", "$ python"),
    "docs/REPORTS.md": ("Proved. Add after", '"score", score.english'),
    "docs/VULKAN.md": ("the pixel of <picture>",),
    "docs/NATIVE.md": ("Native build error",),
    "docs/EDITORS.md": ("To price a quantity",),
}
EXCERPT = "Who guards this square in Viridian Forest?"
SITE_FORMS = re.compile(r"^\| [^|]+ \| (.*) \|$", re.M)


def page(name):
    return (ROOT / name).read_text(encoding="utf-8")


def fences(name):
    found = re.findall(r"^( *)```([\w-]*)\n(.*?)^ *```", page(name), re.M | re.S)
    return [(language, re.sub(rf"^{indent}", "", body, flags=re.M)) for indent, language, body in found]


def starting(name, words):
    return next(body for _, body in fences(name) if body.startswith(words))


def command(*arguments):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = main([str(one) for one in arguments])
        except SystemExit as stopped:
            code = stopped.code
    return code, out.getvalue()


class DocumentedProgramTests(unittest.TestCase):
    def test_every_program_shown_compiles(self):
        checked = 0
        for name in PAGES:
            if name == "docs/PROOFS.md":
                continue
            for language, body in fences(name):
                if language not in ("", "text", "english") or body.startswith(("$ ", *NOT_PROGRAMS.get(name, ()))):
                    continue
                if body.startswith(EXCERPT):
                    self.assertIn(body, page("apps/red-syntax/adventure/story.english"))
                    continue
                with self.subTest(page=name, program=body.splitlines()[0]):
                    before = next((text for (where, words), text in BEFORE.items()
                                   if where == name and body.startswith(words)), "")
                    if name in ("docs/PAGE.md", "docs/WEB.md") and "Use the page library." not in before + body:
                        before = PAGE_LIBRARY
                    if body.startswith("A look called Primary Button"):
                        before += starting(name, "Load fonts from")
                    compile_source(before + body, prove=not body.startswith("Let packed"))
                    checked += 1
        self.assertGreater(checked, 30)

    def test_every_sentence_form_in_the_readme(self):
        for name, program in FORMS.items():
            with self.subTest(name):
                compile_source(program)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "almanac").mkdir()
            for name, chapter in CHAPTERS.items():
                (Path(folder) / name).write_text(chapter, encoding="utf-8")
            (Path(folder) / "almanac" / "calendar.english").write_text(CHAPTERS["calendar.english"], encoding="utf-8")
            for program in CHAPTER_USES:
                with self.subTest(program):
                    compile_source(program, folder=folder)
        table = page("README.md").split("<summary><b>The sentence forms</b></summary>")[1].split("</details>")[0]
        spoken = " ".join([*FORMS.values(), *CHAPTERS.values(), *CHAPTER_USES]).casefold().replace("\n", " ")
        missed = []
        for row in SITE_FORMS.findall(table):
            for form in re.findall(r"`([^`]+)`", row):
                if "..." in form or form == "Form":
                    continue
                if form.casefold() not in spoken:
                    missed.append(form)
        self.assertEqual(missed, [], "add these forms to FORMS")

    def test_the_sentences_of_the_web_guide(self):
        before = (PAGE_LIBRARY + starting("docs/WEB.md", "Load fonts from") + starting("docs/WEB.md", "A look called Primary") + '''\
A look called Alert has:
  Bold text.
A look called Highlight has:
  Bold text.
There is a header called Masthead.
There is a card called Card whose wording is "x".
There is a note called Status.
There is a panel called Grid.
There is a dialog called Modal.
There is a field called Entry.
There is a panel called Preview.
There is a button called Save whose label is "Save".
There is a checkbox called Agree whose label is "Agree".
Let the draft be "x".
Let the csv be "y".
''').replace("called Card whose", "called Ticket whose")
        text = page("docs/WEB.md").split("3. **Zero new reserved words.**")[0]
        forms = [form for form in re.findall(r"`([^`]+)`", text.split("2. **Both declarative")[1])
                 if "..." not in form and form.endswith(".") and "Stage" not in form and "Card" not in form
                 and "Serif uses" not in form]
        self.assertGreater(len(forms), 18)
        for form in forms:
            with self.subTest(form):
                compile_source(before + form + "\n")
        for form in ("Inside Masthead:\n  A divider.", "Style Ticket:\n  Opacity is 50%.", "Layer Highlight onto Ticket."):
            compile_source(before + form + "\n")

    def test_the_spanish_page(self):
        text = page("docs/LANGUAGES.md")
        program = SPANISH
        compile_source(program)
        shown = [line for line in program.splitlines() if f"`{line.strip()}`" in text]
        self.assertGreater(len(shown), 18)


class DocumentedOutputTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def write(self, name, text):
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return path

    def shows(self, expected, *arguments):
        code, said = command(*arguments)
        for line in expected.splitlines():
            self.assertIn(line.strip(), said)
        return code

    def test_the_first_program_of_the_readme(self):
        _, said = command(self.write("dragons.english", starting("README.md", "A dragon has an age")))
        self.assertIn("Smaug now sits on $2,700.", said)

    def test_a_missing_loop_sentence(self):
        program = starting("docs/REPORTS.md", "Let packed")
        self.shows(starting("docs/REPORTS.md", "Proved. Add after"), self.write("packing.english", program), "--suggest-invariants")
        self.shows("packed goes from 0 to 2, remaining goes from 10 to 9",
                   self.write("two.english", program.replace("Add 1", "Add 2")), "--suggest-invariants")

    def test_a_proof_profile(self):
        path = self.write("score.english", starting("docs/REPORTS.md", "To score"))
        self.assertEqual(self.shows(starting("docs/REPORTS.md", '"score", '), path, "--prove", "--proof-profile"), 0)

    def test_an_extracted_verb(self):
        path = self.write("order.english", starting("docs/EDITORS.md", "Let units"))
        code = self.shows(starting("docs/EDITORS.md", "To price"), "extract", path, "5-6", "price", "--called",
                          "units=a quantity", "--called", "unit cost=at a rate")
        self.assertEqual(code, 0)

    def test_a_page_with_no_browser(self):
        shown = starting("docs/PAGE.md", "$ python").split("\n", 1)[1]
        self.shows(shown, ROOT / "examples" / "web_todo.english")

    def test_what_a_native_build_refuses(self):
        path = self.write("ask.english", 'Let count be 1.\nSay count.\nAsk the model "Hi?" and let greeting (text) be the reply.\n')
        self.assertEqual(self.shows(starting("docs/NATIVE.md", "Native build error"), "native", path, "-o", self.folder / "ask"), 1)

    def test_patterns_proposed_from_a_trace(self):
        trace = self.write("warehouse.jsonl", next(body for language, body in fences("README.md") if language == "jsonl"))
        self.shows('demand <= replenished\n"ordered" precedes "shipped"', "--mine-specs", trace, "--min-support", "3")
        rows = [{"cycle": day, "event": "counted", "state": {"opening": day, "received": 2 * day * day, "closing": day + 2 * day * day}}
                for day in range(1, 6)]
        trace = self.write("stock.jsonl", "".join(json.dumps(row) + "\n" for row in rows))
        self.shows("opening + received == closing", "--mine-specs", trace, "--min-support", "3")

    def test_the_tour_refuses_eleven_sentences(self):
        self.assertRegex(command()[1], r"\n  11\. (?!.*\n  12\. )")

    def test_a_ticket_at_its_limit(self):
        _, said = command(ROOT / "apps" / "maintenance" / "desk.english", "--decision", "assess")
        said = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", said))
        self.assertRegex(said, r"At exactly \$200 ?, this condition is false")
        self.assertRegex(said, r"Above \$200 ?, this condition is true")


class DocumentedFactTests(unittest.TestCase):
    def test_links_lead_somewhere(self):
        for name in PAGES:
            for link in re.findall(r"\]\(([^)\s]+)\)", page(name)):
                if "://" in link or link.startswith("mailto"):
                    continue
                target, _, heading = link.partition("#")
                path = (ROOT / name).parent / unquote(target) if target else ROOT / name
                with self.subTest(page=name, link=link):
                    if not path.suffix == ".html":
                        self.assertTrue(path.exists())
                    if heading and path.suffix == ".md":
                        titles = re.findall(r"^#+ (.*)$", path.read_text(encoding="utf-8"), re.M)
                        plain = [re.sub(r"\]\([^)]*\)", "", one).casefold() for one in titles]
                        self.assertIn(heading, [re.sub(r"[^\w\- ]", "", one).strip().replace(" ", "-") for one in plain])

    def test_a_published_page_links_only_to_published_pages(self):
        published = re.findall(r'from "((?:docs|content)/[\w/-]+\.md)"', page("site/main.english"))
        self.assertGreater(len(published), 14)
        self.assertIn("docs/PROOFS.md", published)
        for name in published:
            path = f"site/{name}" if name.startswith("content/") else name
            for link in re.findall(r"\]\(([^)\s]+)\)", page(path)):
                with self.subTest(page=name, link=link):
                    leads = _rewrite_prose_href(link)
                    self.assertTrue(leads.startswith("https://") or ".md" not in leads, leads)
        self.assertEqual(_rewrite_prose_href("REPORTS.md"), "REPORTS.md")

    def test_flags_and_files_exist(self):
        known = command("help", "--all")[1]
        for name in ("debug", "doctor", "extract", "help", "improve", "migrate", "native", "new", "reduce", "review", "targets",
                     "check-tests", "check-upgrade", "try-verb", "causes"):
            known += command(name, "--help")[1]
        for name in PAGES:
            text = page(name)
            for flag in set(re.findall(r"(?<![\w-])--[a-z][a-z0-9-]+", text)) - {"--port", "--directory"}:
                with self.subTest(page=name, flag=flag):
                    self.assertRegex(known, re.escape(flag) + r"(?![\w-])")
            for path in re.findall(r"(?<![\w/.:-])((?:examples|apps|tests|tools)/[\w/-]+\.\w+)", text):
                with self.subTest(page=name, path=path):
                    self.assertTrue((ROOT / path).exists())

    def test_counts(self):
        compiler = compile_source(PAGE_LIBRARY).compiler
        self.assertEqual(len([one for one in compiler.kinds if not one.startswith("\0")]), 35)
        self.assertEqual(set(compiler.choice_sets), {"format", "shade", "theme"})
        for words in ("adds thirty-five kinds", "takes thirty-five kind names"):
            self.assertIn(words, page("docs/PAGE.md"))
        listed = subprocess.run([sys.executable, "-c", "import build_site; print(len(build_site.EXAMPLES))"], cwd=ROOT / "tools",
                                env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True, check=True)
        self.assertEqual(listed.stdout.strip(), "32")
        self.assertIn("thirty-two examples", page("README.md"))

    def test_the_looks_of_the_web_guide_reach_the_style_sheet(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "site.english"
            path.write_text(next(body for _, body in fences("docs/WEB.md") if "Adaptive" in body), encoding="utf-8")
            self.assertEqual(command(path, "--build-static", Path(folder) / "dist")[0], 0)
            sheet = (Path(folder) / "dist" / "style.css").read_text(encoding="utf-8")
        for words in ("@container es-self-box (max-width: 400px)", "@media (prefers-reduced-motion: reduce)"):
            self.assertIn(words, sheet)


if __name__ == "__main__":
    unittest.main()
