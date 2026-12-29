"""A built page can't keep a secret, so the build says what is private and which file holds it."""

import unittest

from englishscript._location_build import build_places
from englishscript.web_targets import build_hybrid_site, build_web_app

PAGE = '''Use structured English.
Use the page library.
A clerk has a tag (text) and a private pin (number).
{residence}There is a clerk called Ann whose tag is "t" and whose pin is 90817263.
There is a button called Go whose label is "Go".
Whenever Go becomes pressed:
  Say "hi".
'''


class BuiltPagePrivate(unittest.TestCase):
    def test_a_web_build_names_what_it_holds(self):
        built = build_web_app(PAGE.format(residence=""))
        self.assertIn(b"90817263", built.files["app.js"])
        (note,) = built.notes
        self.assertTrue(note.startswith("app.js holds what is private"), note)
        self.assertIn("a clerk's pin", note)
        self.assertIn("--build-places", note)

    def test_a_hybrid_build_names_the_file_that_holds_it(self):
        built = build_hybrid_site(PAGE.format(residence=""))
        self.assertIn(b"90817263", built.files["es-app.json"])
        self.assertTrue(built.notes[0].startswith("es-app.json holds"), built.notes)

    def test_where_the_program_says_it_lives_the_note_says_to_build_by_place(self):
        note = build_web_app(PAGE.format(residence="A clerk lives on the server.\n")).notes[0]
        self.assertIn("what lives on the server stays there", note)

    def test_a_page_without_anything_private_says_nothing(self):
        source = PAGE.format(residence="").replace("private pin", "pin")
        self.assertEqual(build_web_app(source).notes, ())

    def test_building_by_place_leaves_it_on_the_server(self):
        source = PAGE.format(residence="A clerk lives on the server.\n")
        built = build_places(source)
        self.assertFalse(any(b"90817263" in data for path, data in built.files.items()
                             if not path.startswith("server/")))
        self.assertFalse(any("clerk's pin" in note for note in built.notes), built.notes)


if __name__ == "__main__":
    unittest.main()
