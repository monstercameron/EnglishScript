import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from englishscript import EnglishError, compile_source, lint
from englishscript.__main__ import main


class BookProgram(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="program with spaces ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, filename, source):
        path = self.root / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("Use structured English.\n" + source, encoding="utf-8")
        return path

    def compile(self, source, read=None):
        return compile_source("Use structured English.\n" + source, folder=self.root, name="main.english", read=read)

    def test_sibling_group_inside_a_book_and_a_shared_dependency(self):
        self.write("sales/billing.english", 'Use Rates and Charges.\nSay "ready".')
        self.write("sales/rates.english", 'Say "rates".')
        self.write("sales/charges.english", 'Use Rates.\nSay "charges".')
        self.write("rates.english", 'Say "wrong book".')
        out = []
        self.compile('From Sales, use Billing.').run(out.append)
        self.assertEqual(out, ["rates", "charges", "ready"])

    def test_source_library_and_qualified_import(self):
        self.write("libraries/commerce/sales/billing.english",
                   'This chapter shares only invoice.\nTo invoice:\n  Say "paid".')
        self.write("libraries/commerce/sales/taxes.english", 'Say "tax".')
        out = []
        self.compile('From the Sales book of the Commerce library, use Billing and Taxes.\nInvoice.').run(out.append)
        self.assertEqual(out, ["tax", "paid"])
        self.write("sales/billing.english", 'To invoice:\n  Say "local".')
        program = self.compile('Use Billing from Sales as Bills.\nIn Bills, invoice.')
        program.run(out.append)
        self.assertEqual(out[-1], "local")
        self.assertEqual(program.outline()["files"][0]["aliases"], {"bills": "sales/billing.english"})

    def test_editor_overlay_supplies_a_finite_domain(self):
        overlay = {self.root / "sorting" / "ratings.english":
                   "Use structured English.\nChapter Ratings.\nA rating is one of low or high."}
        source = """From Sorting, use Ratings.
To show a rating (rating):
  Depending on the rating, covering every case:
    For low:
      Say "first".
    For high:
      Say "last".
Show low."""
        self.compile(source, overlay.get)
        issues = lint("Use structured English.\n" + source, self.root, 'main.english', read=overlay.get)
        self.assertFalse([issue for issue in issues if issue.kind == 'error'], issues)
        with self.assertRaisesRegex(EnglishError, 'high'):
            self.compile(source.replace('    For high:\n      Say "last".\n', ''), overlay.get)

    def test_duplicate_and_circular_paths(self):
        self.write("accounts/totals.english", 'Say "one".')
        with self.assertRaisesRegex(EnglishError, "already uses"):
            self.compile("From Accounts, use Totals.\nUse the totals chapter of the accounts book.")
        self.write("accounts/totals.english", 'From Sales, use Ledger.')
        self.write("sales/ledger.english", 'From Accounts, use Totals.')
        with self.assertRaisesRegex(EnglishError, "circle"):
            self.compile("From Accounts, use Totals.")

    def test_outline_links_real_calls_and_targets_without_running(self):
        self.write("devices/lamps.english", """Chapter Lamps.
This chapter shares only signal.
Section Lighting.
A lamp has a glow (number).
A lamp can be shining.
There is a lamp called Lantern whose glow is 0.
To brighten:
  Change only Lantern.
  Add 1 to Lantern's glow.
  Now Lantern is shining.
To signal:
  Brighten.""")
        entry = self.write("main.english", 'From Devices, use Lamps.\nWhen the program starts:\n  Say "do not run".')
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main([str(entry), "--outline"]), 0)
        root, lamps = json.loads(out.getvalue())["files"]
        self.assertEqual(root["uses"], ["devices/lamps.english"])
        self.assertEqual(lamps["shares"], ["signal"])
        self.assertEqual(lamps["sections"][0]["start_line"], 4)
        signal = next(a for a in lamps["actions"] if a["name"] == "signal")
        self.assertIn("Lantern's glow", signal["changes"])
        self.assertEqual(signal["calls"], [{"file": "devices/lamps.english", "name": "brighten"}])
