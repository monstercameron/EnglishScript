import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

from englishscript import EnglishError, compile_file, compile_source
from englishscript._project_bundle import build_project
from englishscript._project_lock import write_lock
from englishscript.project import load_project

MANIFEST = '''Project Links.
Version 1.0.0.
The main program is main.
Use the system library.
Allow reading the data folder.
Allow writing the out folder.
Deny network access.
'''
READ = 'Say the text of the file "secret.txt".\n'
WRITE = 'Write "changed" to the file "secret.txt".\n'
SYSTEM = 'Use the system library.\n'
UNGRANTED = {
    'reading': (READ, 'does not allow reading'),
    'writing': (WRITE, 'does not allow writing'),
    'listing': (SYSTEM + 'Say the files under "." joined with ",".\n', 'does not allow reading'),
    'listing folders': (SYSTEM + 'Say the folders under "." joined with ",".\n', 'does not allow reading'),
    'making a folder': (SYSTEM + 'Make the folder "made".\n', 'does not allow writing'),
    'asking for a file': (SYSTEM + 'If the file "secret.txt" exists:\n  Say "there".\n', 'does not allow reading'),
    'asking for a folder': (SYSTEM + 'If the folder "data/../.." exists:\n  Say "there".\n', 'must stay inside'),
    'a path with two dots': ('Say the text of the file "data/../secret.txt".\n', 'must stay inside'),
    'a link out of a granted folder': ('Say the text of the file "data/outside.txt".\n', 'contains a link'),
}
CASELESS = 'The file system tells one letter case from another.'


class ThroughAnotherSpelling(unittest.TestCase):
    """Every way to name a project's program keeps the project's limits."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(os.path.realpath(temporary.name))
        self.root = self.base / 'real'
        (self.root / 'data' / 'inner').mkdir(parents=True)
        (self.root / 'out').mkdir()
        (self.base / 'elsewhere').mkdir()
        (self.root / 'project.english').write_text(MANIFEST, encoding='utf-8')
        (self.root / 'main.english').write_text('Say "ready".\n', encoding='utf-8')
        (self.root / 'secret.txt').write_text('kept', encoding='utf-8')
        (self.root / 'data' / 'given.txt').write_text('given', encoding='utf-8')
        self.link(self.base / 'private.txt', self.root / 'data' / 'outside.txt')
        (self.base / 'private.txt').write_text('private', encoding='utf-8')
        write_lock(load_project(self.root))

    def link(self, target, at):
        try:
            at.symlink_to(target, target_is_directory=target.is_dir())
        except OSError as error:
            self.skipTest(f'No links can be made here: {error}')

    def spellings(self):
        self.link(self.root, self.base / 'linked')
        self.link(self.root / 'main.english', self.base / 'elsewhere' / 'tool.english')
        self.link(self.root / 'main.english', self.root / 'again.english')
        found = {
            'the real folder': self.root / 'main.english',
            'a link to the folder': self.base / 'linked' / 'main.english',
            'a link to the program from elsewhere': self.base / 'elsewhere' / 'tool.english',
            'a second name inside the project': self.root / 'again.english',
        }
        self.link(self.root / 'data', self.base / 'hop')
        found['two dots after a link'] = self.base / 'hop' / '..' / 'main.english'
        if (self.root / 'MAIN.english').exists():
            found['another case of the file'] = self.root / 'Main.english'
            found['another case of the folder'] = self.base / 'REAL' / 'MAIN.english'
        return found

    def run_as(self, path, source):
        (self.root / 'main.english').write_text(source, encoding='utf-8')
        said = []
        world = compile_file(path).run(out=said.append)
        return world, said

    def test_what_is_not_granted_is_refused_however_the_program_is_named(self):
        for spelled, path in self.spellings().items():
            for what, (source, refusal) in UNGRANTED.items():
                with self.subTest(spelled=spelled, what=what):
                    with self.assertRaisesRegex(EnglishError, refusal):
                        self.run_as(path, source)
        self.assertEqual((self.root / 'secret.txt').read_text(encoding='utf-8'), 'kept')
        self.assertFalse((self.root / 'made').exists())

    def test_what_is_granted_still_works_however_the_program_is_named(self):
        source = SYSTEM + '''Write "new" to the file "out/note.txt".
Make the folder "out/deeper".
Say the text of the file "data/given.txt".
If the file "out/note.txt" exists:
  Say the folders under "data" joined with ",".
'''
        for spelled, path in self.spellings().items():
            with self.subTest(spelled):
                world, said = self.run_as(path, source)
                self.assertEqual(said, ['given', 'inner'])
                self.assertTrue((self.root / 'out' / 'deeper').is_dir())
                self.assertTrue(world.project.deny_network)

    def test_the_source_of_a_linked_program_is_limited_too(self):
        self.link(self.root, self.base / 'linked')
        program = compile_source(READ, self.base / 'linked', 'main.english')
        with self.assertRaisesRegex(EnglishError, 'does not allow reading'):
            program.run()

    def test_a_program_that_is_a_link_out_of_the_project_is_refused(self):
        (self.base / 'stranger.english').write_text(READ, encoding='utf-8')
        (self.root / 'main.english').unlink()
        self.link(self.base / 'stranger.english', self.root / 'main.english')
        with self.assertRaisesRegex(EnglishError, 'escapes its root'):
            compile_file(self.root / 'main.english')

    def test_the_lock_is_checked_through_a_link(self):
        self.link(self.root, self.base / 'linked')
        (self.root / 'dependencies.lock').unlink()
        with self.assertRaisesRegex(EnglishError, 'dependencies.lock file is missing'):
            compile_file(self.base / 'linked' / 'main.english')

    def test_a_glossary_is_read_through_a_link(self):
        (self.root / 'project.english').write_text(MANIFEST + 'Use the glossary.\n', encoding='utf-8')
        (self.root / 'glossary.english').write_text(
            'Use structured English.\nGlossary.\nA rating is one of low or high.\n', encoding='utf-8')
        (self.root / 'main.english').write_text(
            'Use structured English.\nChapter Main.\nLet the rank be high.\nSay the rank.\n', encoding='utf-8')
        self.link(self.root, self.base / 'linked')
        said = []
        compile_file(self.base / 'linked' / 'main.english').run(out=said.append)
        self.assertEqual(said, ['high'])

    def test_a_bundle_is_built_through_a_link_and_takes_nothing_from_outside(self):
        self.link(self.root, self.base / 'linked')
        project = load_project(self.base / 'linked')
        with ZipFile(build_project(project, self.base / 'links.zip')) as archive:
            self.assertEqual(set(archive.namelist()), {'main.english', 'project.english', 'dependencies.lock'})

    def test_a_run_made_to_confirm_a_proof_writes_nothing_and_keeps_the_limits(self):
        program = compile_file(self.root / 'main.english')
        compiler = program.compiler
        for path, source in (('out/note.txt', 'out'), ('secret.txt', 'root')):
            with self.subTest(source):
                steps = compile_source(f'Write "changed" to the file "{self.root / path}".\n').steps
                case = SimpleNamespace(is_top_level=True, teach='', line=object(),
                                       transcript=[{'kind': 'judge', 'question': 'q', 'value': 'yes'}])
                self.assertFalse(compiler._replay_verify(steps, case))
        self.assertFalse((self.root / 'out' / 'note.txt').exists())
        self.assertEqual((self.root / 'secret.txt').read_text(encoding='utf-8'), 'kept')


if __name__ == '__main__':
    unittest.main()
