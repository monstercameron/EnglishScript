import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import tomllib
except ImportError:
    tomllib = None


REPO = Path(__file__).resolve().parents[1]
IMPORT_ALL = '''
import importlib, pkgutil, englishscript
for found in pkgutil.walk_packages(englishscript.__path__, "englishscript."):
    if not found.name.endswith("__main__"):
        importlib.import_module(found.name)
print(englishscript.__file__)
'''


@unittest.skipIf(tomllib is None, 'reading pyproject.toml needs Python 3.11')
class WheelContents(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.folder = Path(temporary.name).resolve()
        cls.site = cls.folder / 'site'
        settings = tomllib.loads((REPO / 'pyproject.toml').read_text(encoding='utf-8'))['tool']['setuptools']
        cls.packages = settings['packages']
        for package in cls.packages:
            source = REPO / settings['package-dir'].get(package, package.replace('.', '/'))
            target = cls.site / package.replace('.', '/')
            target.mkdir(parents=True, exist_ok=True)
            for pattern in ('*.py', *settings['package-data'].get(package, ())):
                found = list(source.glob(pattern))
                if pattern != '*.py':
                    assert found, f'{package} has no {pattern}'
                for path in found:
                    shutil.copyfile(path, target / path.name)

    def run_there(self, *arguments, cwd=None):
        environment = {key: value for key, value in os.environ.items() if key != 'PYTHONPATH'}
        environment.update(PYTHONPATH=str(self.site), PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1')
        done = subprocess.run([sys.executable, *arguments], cwd=cwd or self.folder, env=environment,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout

    def test_every_source_package_is_listed(self):
        found = {'.'.join(path.parent.relative_to(REPO).parts) for path in (REPO / 'englishscript').rglob('*.py')}
        self.assertEqual(found - set(self.packages), set())

    def test_every_module_can_be_imported(self):
        self.assertIn(str(self.site), self.run_there('-c', IMPORT_ALL))

    def test_the_tour_help_doctor_and_starter_work_without_the_checkout(self):
        self.assertIn('Smaug', self.run_there('-m', 'englishscript'))
        self.assertIn('Imagine', self.run_there('-m', 'englishscript', 'help', 'imagine'))
        self.run_there('-m', 'englishscript', 'new', 'desk', '--example', 'service')
        report = self.run_there('-m', 'englishscript', 'doctor', '.', cwd=self.folder / 'desk')
        self.assertNotIn(str(REPO), report)
        self.assertIn('package folder', report)


if __name__ == '__main__':
    unittest.main()
