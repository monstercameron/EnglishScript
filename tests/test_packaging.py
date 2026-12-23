import email
import importlib.util
from importlib.metadata import version
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from englishscript import __version__

ROOT = Path(__file__).resolve().parents[1]


class PackagingTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec('setuptools') and importlib.util.find_spec('pip'),
                         'offline packaging needs setuptools and pip')
    def test_wheel_and_extracted_source(self):
        if int(version('setuptools').split('.')[0]) < 77:
            self.skipTest('offline packaging needs setuptools 77 or later')
        with tempfile.TemporaryDirectory() as temporary:
            scratch = Path(temporary)
            source = scratch / 'source'
            source.mkdir()
            shutil.copy2(ROOT / 'pyproject.toml', source)
            for folder in ('englishscript', 'runtime', 'lean'):
                shutil.copytree(ROOT / folder, source / folder,
                                ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
            output = scratch / 'wheel'
            result = subprocess.run([sys.executable, '-m', 'pip', 'wheel', '--no-build-isolation',
                                     '--no-deps', '--no-index', '--wheel-dir', str(output), str(source)],
                                    cwd=scratch, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            wheel = next(output.glob('*.whl'))
            with zipfile.ZipFile(wheel) as archive:
                names = set(archive.namelist())
                self.assertIn('englishscript/native/build.py', names)
                self.assertIn('englishscript/native/ir.py', names)
                self.assertIn('englishscript/_lean/Core.lean', names)
                self.assertIn('englishscript/_lean/Native.lean', names)
                expected = {p.name for p in (source / 'runtime').iterdir() if p.suffix in ('.c', '.h')}
                actual = {Path(p).name for p in names if p.startswith('englishscript/_runtime/')}
                self.assertEqual(actual, expected)
                self.assertTrue(all(n.startswith(('englishscript/', 'englishscript-')) for n in names))
                metadata = email.message_from_bytes(archive.read(next(n for n in names if n.endswith('.dist-info/METADATA'))))
                self.assertEqual(metadata['Version'], __version__ + '.dev0')
                requirements = metadata.get_all('Requires-Dist', [])
                self.assertEqual(len(requirements), 3)
                self.assertTrue(any('wgpu' in r and 'extra == "gpu"' in r for r in requirements))
                self.assertTrue(any('llvmlite' in r and 'extra == "llvm"' in r for r in requirements))
                self.assertTrue(any('xdsl' in r and 'extra == "mlir"' in r for r in requirements))
            env = dict(os.environ, PYTHONPATH=str(source))
            result = subprocess.run([sys.executable, '-c',
                'from englishscript.native.build import _runtime_dir; print(_runtime_dir())'],
                cwd=scratch, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(Path(result.stdout.strip()), source / 'runtime')


if __name__ == '__main__':
    unittest.main()
