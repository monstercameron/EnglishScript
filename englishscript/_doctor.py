from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import platform
import re
import shlex
import shutil
import sys
from pathlib import Path

from . import SYNTAX_MAJOR, SYNTAX_MINOR, __version__
from ._book_imports import import_groups, lower_import
from ._chapter_pin import strip_pin_clause, verify_chapter_pin
from ._languages import detect_language
from ._languages.base import strip_line_comment
from ._project_inputs import _belongs
from ._project_lock import _resolved
from ._structured import is_structured
from .compiler import Compiler
from .lexer import EnglishError
from .project import ProjectError, load_project

FORMAT = 'englishscript.doctor'
FORMAT_VERSION = 1
SHOWN_RESOURCES = 3
HEADER = re.compile(r'EnglishScript (\d+)\.(\d+)\.')
PIN = re.compile(r'\(\s*pinned\s+"([^"]*)"\s*\)', re.I)
MIXED_IMPORT = re.compile(r'Use the .+? librar(?:y|ies),? and (the .+)', re.I)
SECRET_NAME = re.compile(r'KEY|TOKEN|SECRET|PASS|CREDENTIAL|AUTH', re.I)
ENVIRONMENT = ('PYTHONPATH', 'PYTHONSAFEPATH', 'PYTHONHOME', 'VIRTUAL_ENV')
OPTIONAL = (
    ('C compiler', 'build native programs', ('clang', 'zig', 'gcc', 'cc'), ('ziglang',)),
    ('Lean', 'check proofs with --prover lean', ('lean',), ()),
    ('llvmlite', 'build with the LLVM backend', (), ('llvmlite',)),
    ('xDSL', 'build with the MLIR backend', (), ('xdsl',)),
    ('wgpu', 'run kernels on a graphics card', (), ('wgpu',)),
)


def _same(first, second):
    return os.path.normcase(os.path.realpath(first)) == os.path.normcase(os.path.realpath(second))


def typed(path):
    path = Path(path).resolve()
    for base, prefix in ((Path.cwd(), ''), (Path.home().resolve(), '~/')):
        if path.is_relative_to(base) and (os.name != 'nt' or not prefix):
            inside = path.relative_to(base).as_posix()
            return prefix + _quoted(inside) if inside != '.' or not prefix else '~'
    return _quoted(str(path))


def _quoted(path):
    if os.name == 'nt':
        return f'"{path}"' if ' ' in path else path
    return shlex.quote(path)


def _is_checkout(folder):
    return (folder / 'pyproject.toml').is_file() and (folder / 'englishscript' / 'compiler.py').is_file()


def _syntax_of(package):
    try:
        text = (package / 'compiler.py').read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return None
    major = re.search(r'^SYNTAX_MAJOR = (\d+)$', text, re.M)
    minor = re.search(r'^SYNTAX_MINOR = (\d+)$', text, re.M)
    return f'{major[1]}.{minor[1]}' if major and minor else None


def _package_kind(package):
    if _is_checkout(package.parent):
        return 'workspace checkout'
    if any(package.parent.glob('englishscript-*.dist-info')):
        return 'installed package'
    return 'package folder'


def _distribution():
    try:
        found = importlib.metadata.distribution('englishscript')
        return {'version': found.version, 'location': str(Path(found.locate_file('')).resolve())}
    except (importlib.metadata.PackageNotFoundError, OSError):
        return None


def _other_packages(package, places):
    found = {}
    folders = [Path(entry or '.') for entry in sys.path]
    for place in places:
        folders.extend(folder for folder in (place, *place.parents) if _is_checkout(folder))
    for folder in folders:
        other = folder / 'englishscript'
        if (other / 'compiler.py').is_file() and not _same(other, package):
            found.setdefault(str(other.resolve()), {
                'package': str(other.resolve()),
                'kind': _package_kind(other.resolve()),
                'accepts_headers_through': _syntax_of(other),
            })
    return [found[key] for key in sorted(found)]


def compiler_identity(places=()):
    package = Path(__file__).resolve().parent
    return {
        'version': __version__,
        'accepts_headers_through': f'{SYNTAX_MAJOR}.{SYNTAX_MINOR}',
        'package': str(package),
        'kind': _package_kind(package),
        'distribution': _distribution(),
        'interpreter': sys.executable,
        'python': platform.python_version(),
        'other_packages': _other_packages(package, places),
    }


def _optional_tools():
    tools = []
    for name, purpose, commands, modules in OPTIONAL:
        present = any(shutil.which(command) for command in commands)
        present = present or any(importlib.util.find_spec(module) for module in modules)
        tools.append({'name': name, 'needed_to': purpose, 'available': bool(present)})
    return tools


def _version(text):
    return tuple(int(part) for part in text.split('.'))


class Diagnosis:
    def __init__(self, requested, read=None):
        self.requested = Path(requested)
        self.reader = read
        self.project = None
        self.findings = []
        self.inspected = {}
        self.manifest = None
        self.mode = None
        self.kind = None

    def text(self, path):
        opened = self.reader(path) if self.reader is not None else None
        if opened is not None:
            return opened, 'editor buffer'
        return Path(path).read_text(encoding='utf-8-sig'), 'saved file'

    def find(self, code, severity, message, next_check, modes=('project', 'standalone'), locations=()):
        finding = {'code': code, 'severity': severity, 'message': message, 'modes': list(modes),
                   'locations': [str(location) for location in locations], 'next_check': next_check}
        if finding not in self.findings:
            self.findings.append(finding)

    def locate(self):
        path = self.requested
        if path.is_dir():
            self.kind, self.mode, folder = 'project folder', 'project', path.resolve()
        elif path.name.casefold() == 'project.english':
            self.kind, self.mode, folder = 'manifest', 'project', path.resolve().parent
        else:
            self.kind, self.mode, folder = 'source file', 'standalone', path.resolve().parent
        if self.mode == 'project':
            manifest = folder / 'project.english'
            self.manifest = manifest if manifest.is_file() else None
            return
        self.manifest = next((place / 'project.english' for place in (folder, *folder.parents)
                              if (place / 'project.english').is_file()), None)

    def load(self):
        if self.manifest is None:
            if self.mode == 'project':
                self.find('manifest-missing', 'blocker', f'There is no project.english in {self.requested.resolve()}.',
                          'Name one .english file, or the folder that holds project.english.', ('project',),
                          (self.requested.resolve(),))
            return
        beside = _same(self.manifest.parent, self.requested.resolve().parent)
        modes = ('project', 'standalone') if beside or self.mode == 'project' else ('project',)
        try:
            self.project = load_project(self.manifest.parent, check_minimum=False)
        except (ProjectError, OSError) as error:
            message = re.sub(r'(unrecognized declaration):.*', r'\1.', str(error), flags=re.S)
            self.find('manifest-invalid', 'blocker', f'The manifest cannot be read: {message}',
                      'Correct that line of project.english.', modes, (self.manifest,))
            return
        needed = self.project.requires
        if needed and _version(__version__) < _version(needed):
            self.find('project-minimum-unmet', 'blocker',
                      f'The project needs EnglishScript {needed} or later, and this compiler is {__version__}.',
                      'Run the project with a newer compiler, or review the Requires sentence.', modes,
                      (f'{self.manifest}:{self.project.lines[("requires", "")]}',))
        if self.project.glossary and not self.project.glossary.is_file():
            self.find('glossary-missing', 'blocker', f'The glossary {self.project.glossary.name} is missing.',
                      'Restore the glossary, or remove its sentence from project.english.', ('project',),
                      (self.project.glossary,))
        for name, path in self.project.resources.items():
            if not path.exists():
                self.find('resource-missing', 'warning', f'The {name} resource is missing.',
                          'Restore the file, or correct its sentence in project.english.', ('project',), (path,))

    def applies_to(self, path):
        if self.project is None or not _same(path.parent, self.project.root):
            return False
        try:
            source, _ = self.text(path)
        except (OSError, UnicodeError):
            source = ''
        return _belongs(self.project, is_structured(source), path)

    def inspect(self, path, main_folder, modes, active=()):
        path = path.resolve()
        if path in active:
            return
        known = self.inspected.get(path)
        if known is not None and set(modes) <= known['modes']:
            return
        try:
            source, origin = self.text(path)
        except FileNotFoundError:
            self.find('entry-missing', 'blocker', f'{path.name} does not exist.',
                      'Correct the path, or the sentence that names this program.', modes, (path,))
            return
        except (OSError, UnicodeError) as error:
            self.find('source-unreadable', 'blocker', f'{path.name} cannot be read: {getattr(error, "strerror", None) or "it is not UTF-8"}.',
                      'Check the file and its permissions.', modes, (path,))
            return
        record = self.inspected.setdefault(path, {
            'path': str(path), 'inspected': origin, 'header': None, 'line': None,
            'language': detect_language(source) or 'EnglishScript', 'modes': set(), 'chapters': []})
        record['modes'].update(modes)
        self.header(path, source, record, modes)
        record['chapters'] = []
        for number, chapter, pin in self.chapters(path, source, main_folder):
            record['chapters'].append(str(chapter))
            if not chapter.is_file() and (self.reader is None or self.reader(chapter) is None):
                self.find('chapter-missing', 'blocker', f'{path.name}, line {number} uses a chapter that is not there.',
                          'Correct the Use sentence, or restore the chapter.', modes, (f'{path}:{number}', chapter))
                continue
            if pin is not None:
                self.pin(path, number, chapter, pin, modes)
            self.inspect(chapter, main_folder, modes, (*active, path))

    def header(self, path, source, record, modes):
        for number, raw in enumerate(source.splitlines(), 1):
            line = strip_line_comment(raw).strip()
            if not line:
                continue
            match = HEADER.fullmatch(line)
            if match:
                record['header'], record['line'] = f'{match[1]}.{match[2]}', number
                asked = (int(match[1]), int(match[2]))
                if asked > (SYNTAX_MAJOR, SYNTAX_MINOR):
                    self.find('header-newer-than-compiler', 'blocker',
                              f'{path.name} asks for EnglishScript {match[1]}.{match[2]}, and this compiler accepts headers '
                              f'through {SYNTAX_MAJOR}.{SYNTAX_MINOR}.',
                              'Run it with a newer compiler, or review the header.', modes, (f'{path}:{number}',))
            return

    def chapters(self, path, source, main_folder):
        for number, raw in enumerate(source.splitlines(), 1):
            if raw[:1].isspace():
                continue
            pinned = PIN.search(raw)
            line = strip_pin_clause(strip_line_comment(raw).strip())
            mixed = MIXED_IMPORT.fullmatch(line)
            if mixed:
                line = 'Use ' + mixed[1]
            for library, book, name in import_groups(lower_import(line)):
                folder = path.parent
                if library:
                    folder = main_folder / 'libraries' / '_'.join(library.lower().split())
                elif book and not (folder / '_'.join(book.lower().split())).is_dir():
                    folder = main_folder
                yield number, Compiler.chapter_file(folder, name.split(), book.split()), pinned and pinned[1]

    def pin(self, path, number, chapter, pin, modes):
        try:
            source, _ = self.text(chapter)
            matches, _ = verify_chapter_pin(source, pin, chapter.stem)
        except (OSError, UnicodeError, EnglishError):
            matches = False
        if not matches:
            self.find('chapter-pin-differs', 'blocker',
                      f'The {chapter.stem.replace("_", " ")} chapter differs from the pin in {path.name}, line {number}.',
                      f'Review the chapter, then compare its pin: python -m englishscript {typed(chapter)} --pin', modes,
                      (f'{path}:{number}', chapter))

    def lock(self, modes):
        project = self.project
        if project is None or not project.libraries:
            return {'path': None, 'state': 'not needed'}
        path = project.root / 'dependencies.lock'
        status = {'path': str(path), 'state': 'current'}
        update = f'python -m englishscript update {typed(project.root)}'
        try:
            wanted = {entry['name']: entry for entry in _resolved(project)['libraries']}
        except (EnglishError, ProjectError, OSError) as error:
            status['state'] = 'unresolved'
            self.find('library-unresolved', 'blocker', f'A declared library cannot be used: {getattr(error, "message", error)}',
                      'Restore the library, or correct its Use sentence in project.english.', modes, (self.manifest,))
            return status
        try:
            held = json.loads(path.read_text(encoding='utf-8'))
            held = {entry['name']: entry for entry in held['libraries']}
        except FileNotFoundError:
            status['state'] = 'missing'
            self.find('lock-missing', 'blocker', 'The project declares libraries and has no dependencies.lock.',
                      f'python -m englishscript install {typed(project.root)}', modes, (path,))
            return status
        except (ValueError, OSError, KeyError, TypeError):
            status['state'] = 'unreadable'
            self.find('lock-unreadable', 'blocker', 'The dependencies.lock file cannot be read.', update, modes, (path,))
            return status
        for name, entry in wanted.items():
            if name not in held:
                status['state'] = 'different'
                self.find('lock-entry-missing', 'blocker', f'The lock has no entry for the {name} library.',
                          update, modes, (f'{self.manifest}:{project.lines[("libraries", name)]}'
                                          if ('libraries', name) in project.lines else self.manifest, path))
            elif held[name] != entry:
                status['state'] = 'different'
                self.locked_difference(name, held[name], entry, path, update, modes)
        for name in sorted(set(held) - set(wanted)):
            status['state'] = 'different'
            self.find('lock-differs', 'blocker', f'The lock holds the {name} library, which the project does not use.',
                      update, modes, (path,))
        return status

    def locked_difference(self, name, held, entry, path, update, modes):
        before = held.get('sources') if isinstance(held.get('sources'), dict) else {}
        changed = sorted(key for key in {*before, *entry['sources']} if before.get(key) != entry['sources'].get(key))
        if entry['kind'] == 'native':
            message = f'The {name} library was locked with a different build of the compiler.'
            places = [path, Path(__file__).resolve().parent / 'libraries']
        else:
            what = ', '.join(changed) or 'its version'
            message = f'The locked {name} library differs from the resolved files: {what}.'
            root = self.project.root / 'libraries' / name
            places = [path, *(root / key for key in changed)]
        self.find('lock-differs', 'blocker', message, f'Review the difference, then run: {update}', modes, places)

    def settings(self):
        if self.project is None:
            return []
        result = []
        for (table, name), line in self.project.lines.items():
            result.append({'kind': table, 'name': name, 'from': f'{self.manifest}:{line}'})
        return result

    def restrictions(self, applies):
        if not applies:
            return {'source': None, 'read_folders': None, 'write_folders': None, 'network': 'only with --web'}
        allowed = self.project.permissions
        return {
            'source': str(self.manifest),
            'read_folders': sorted(key[8:] for key in allowed if key.startswith('reading:')),
            'write_folders': sorted(key[8:] for key in allowed if key.startswith('writing:')),
            'network': 'denied' if allowed.get('network') is False else 'only with --web',
        }

    def described_mode(self, mode, entry, applies, command, tests=None):
        project = self.project
        return {
            'mode': mode,
            'command': command,
            'entry': str(entry) if entry else None,
            'tests': str(tests) if tests else None,
            'uses_manifest': applies,
            'glossary': str(project.glossary) if applies and project.glossary else None,
            'resources': {name: str(path) for name, path in project.resources.items()} if applies else {},
            'restrictions': self.restrictions(applies),
        }

    def modes(self):
        result = []
        project = self.project
        if project is not None:
            main = project.programs.get('main')
            if main is None:
                self.find('main-program-undeclared', 'blocker', 'The project does not declare its main program.',
                          'Add a sentence such as "The main program is Main."', ('project',), (self.manifest,))
            for path in project.programs.values():
                self.inspect(path, project.root, ('project',))
            result.append(self.described_mode('project', main, True,
                                              f'python -m englishscript check {typed(project.root)}',
                                              project.programs.get('test', main)))
        entry = self.requested.resolve() if self.mode == 'standalone' else None
        if entry is None and project is not None:
            entry = project.programs.get('main')
        if entry is not None:
            applies = self.applies_to(entry)
            self.inspect(entry, entry.parent, ('standalone',))
            result.append(self.described_mode('standalone', entry, applies,
                                              f'python -m englishscript {typed(entry)} --check', entry))
            if self.manifest is not None and project is not None and not applies and self.mode == 'standalone':
                self.find('manifest-bypassed', 'warning',
                          f'Running {entry.name} on its own does not use {self.manifest}: its settings, resources and '
                          'restrictions do not apply.',
                          f'python -m englishscript doctor {typed(project.root)}', ('standalone',), (entry, self.manifest))
        locked = ['project'] if project is not None else []
        if any(item['mode'] == 'standalone' and item['uses_manifest'] for item in result):
            locked.append('standalone')
        return result, self.lock(tuple(locked))

    def report(self):
        if self.requested.exists() or self.requested.suffix.casefold() == '.english':
            self.locate()
            self.load()
        else:
            self.kind, self.mode = 'missing path', 'standalone'
            self.find('path-missing', 'blocker', f'{self.requested} does not exist.',
                      'Name a project folder, a project.english or a .english file.', locations=(self.requested.resolve(),))
        folder = self.requested.resolve()
        compiler = compiler_identity((folder, Path.cwd()))
        for other in compiler['other_packages']:
            self.find('other-compiler-found', 'warning',
                      f'This run loaded the {compiler["kind"]} at {compiler["package"]}. Another EnglishScript, which accepts '
                      f'headers through {other["accepts_headers_through"] or "an unknown version"}, is at {other["package"]}.',
                      'Check that the loaded location is the one you meant.',
                      locations=(compiler['package'], other['package']))
        modes, lock = ([], {'path': None, 'state': 'not needed'}) if self.kind == 'missing path' else self.modes()
        for finding in self.findings:
            if finding['severity'] == 'blocker' and self.mode not in finding['modes']:
                finding['severity'] = 'warning'
        self.findings.sort(key=lambda finding: finding['severity'] != 'blocker')
        project = self.project
        return {
            'format': FORMAT,
            'format_version': FORMAT_VERSION,
            'working_directory': str(Path.cwd()),
            'requested': {'path': str(folder), 'kind': self.kind, 'mode': self.mode},
            'compiler': compiler,
            'project': None if self.manifest is None else {
                'root': str(self.manifest.parent), 'manifest': str(self.manifest),
                'name': project.name if project else None, 'version': project.version if project else None,
                'minimum_compiler': project.requires if project else None,
            },
            'modes': modes,
            'sources': [{**record, 'modes': sorted(record['modes'])} for record in self.inspected.values()],
            'declarations': self.settings(),
            'lock': lock,
            'environment': sorted(name for name in os.environ if name in ENVIRONMENT or name.startswith('ENGLISHSCRIPT_')),
            'optional_tools': _optional_tools(),
            'findings': self.findings,
            'blockers': [finding['code'] for finding in self.findings if finding['severity'] == 'blocker'],
        }


def shareable(value, home=None):
    homes = {str(home or Path.home())}
    homes.add(os.path.realpath(next(iter(homes))))
    secrets = sorted((text for name, text in os.environ.items() if SECRET_NAME.search(name) and len(text) >= 6),
                     key=len, reverse=True)

    def clean(text):
        for secret in secrets:
            text = text.replace(secret, '[hidden]')
        for folder in homes:
            if len(folder) > 1:
                text = re.sub(r'(?<![\w.])' + re.escape(folder) + r'(?=$|[\\/":])', '~', text)
        return text

    def walk(item):
        if isinstance(item, str):
            return clean(item)
        if isinstance(item, dict):
            return {clean(key): walk(found) for key, found in item.items()}
        if isinstance(item, list):
            return [walk(found) for found in item]
        return item
    return walk(value)


def diagnose(path='.', read=None):
    return shareable(Diagnosis(path, read).report())


def _shown_root(report):
    for part, key in (('project', 'root'), ('requested', 'path')):
        found = report.get(part) if isinstance(report, dict) else None
        if isinstance(found, dict) and isinstance(found.get(key), str):
            return found[key]
    return None


def root_of(report):
    shown = _shown_root(report)
    return os.path.expanduser(shown) if shown else None


def mismatches(report, other):
    if not isinstance(other, dict) or other.get('format') != FORMAT:
        raise ValueError('This is not a report from python -m englishscript doctor --json.')
    if other.get('format_version') != FORMAT_VERSION:
        raise ValueError(f'The report uses format {other.get("format_version")}, and this compiler reads format {FORMAT_VERSION}.')
    if not isinstance(other.get('compiler'), dict):
        raise ValueError('The report does not say which compiler made it.')
    advice = {
        'compiler location': 'Start both from the same installation or checkout.',
        'compiler version': 'Use one version of EnglishScript for both.',
        'Python interpreter': 'Start both with the same Python.',
        'root': 'Open the same folder in both, or name the project in both.',
    }
    pairs = [(label, report['compiler'].get(key), other['compiler'].get(key)) for label, key in (
        ('compiler location', 'package'), ('compiler version', 'version'), ('Python interpreter', 'interpreter'))]
    pairs.append(('root', _shown_root(report), _shown_root(other)))
    return [{'field': label, 'here': here, 'other': there, 'next_check': advice[label]}
            for label, here, there in pairs if here != there]


def render(report):
    compiler = report['compiler']
    lines = []
    root = report['project']['root'] if report['project'] else None

    def row(label, text):
        lines.append(f'{label:<12}{text}')

    def short(path):
        inside = root is not None and path.startswith((root + '/', root + '\\'))
        return path[len(root) + 1:] if inside else path

    chosen = next((mode for mode in report['modes'] if mode['mode'] == report['requested']['mode']), None)
    row('Requested', f'{report["requested"]["path"]} ({report["requested"]["kind"]})')
    if report['project']:
        row('Project', report['project']['manifest'])
        if report['project']['minimum_compiler']:
            row('Minimum', f'EnglishScript {report["project"]["minimum_compiler"]}')
    row('Compiler', f'{compiler["kind"]} · accepts headers through {compiler["accepts_headers_through"]}')
    row('Loaded from', compiler['package'])
    row('Python', f'{compiler["python"]} at {compiler["interpreter"]}')
    if compiler['distribution']:
        row('Installed', f'version {compiler["distribution"]["version"]} at {compiler["distribution"]["location"]}')
    for mode in report['modes']:
        lines.append('')
        row('Mode', f'{mode["mode"]}{" (this request)" if mode is chosen else ""}: {mode["command"]}')
        row('Entry', short(mode['entry']) if mode['entry'] else 'not declared')
        source = next((item for item in report['sources'] if item['path'] == mode['entry']), None)
        if source:
            row('Header', f'{source["header"] or "none"} · {source["language"]} · read from the {source["inspected"]}')
        if mode['tests'] and mode['tests'] != mode['entry']:
            row('Tests', short(mode['tests']))
        if mode['glossary']:
            row('Glossary', short(mode['glossary']))
        for name, path in list(mode['resources'].items())[:SHOWN_RESOURCES]:
            row('Resource', f'{name}: {short(path)}')
        if len(mode['resources']) > SHOWN_RESOURCES:
            row('', f'and {len(mode["resources"]) - SHOWN_RESOURCES} more; --json lists them all')
        limits = mode['restrictions']
        if limits['source'] is None:
            row('Limits', 'no manifest applies · network only with --web')
        else:
            row('Limits', f'reads {", ".join(limits["read_folders"]) or "nothing"} · writes '
                          f'{", ".join(limits["write_folders"]) or "nothing"} · network {limits["network"]} '
                          f'(from {short(limits["source"])})')
    missing = [tool['name'] for tool in report['optional_tools'] if not tool['available']]
    lines.append('')
    if missing:
        row('Optional', f'not installed: {", ".join(missing)}. Programs run without them.')
    if report['lock']['path']:
        row('Lock', f'{report["lock"]["state"]} · {short(report["lock"]["path"])}')
    for finding in report['findings']:
        row('Blocker' if finding['severity'] == 'blocker' else 'Warning', f'{finding["message"]} [{finding["code"]}]')
        for location in finding['locations']:
            row('', short(location))
        row('Next check', finding['next_check'])
    for item in report.get('mismatches', ()):
        row('Mismatch', f'{item["field"]}: here {item["here"]}, in the other report {item["other"]}')
        row('Next check', item['next_check'])
    if not report['blockers']:
        row('Blockers', 'none found')
    return '\n'.join(lines)


def main(argv):
    parser = argparse.ArgumentParser(
        prog='python -m englishscript doctor',
        description='Say which compiler, project, chapters and limits are in use. Reads files only; runs nothing.')
    parser.add_argument('path', nargs='?', default='.', help='a project folder, a project.english or a .english file')
    parser.add_argument('--json', action='store_true', help='print a report to share or to compare')
    parser.add_argument('--compare', metavar='REPORT', help='name what differs from a report saved with --json')
    args = parser.parse_args(argv)
    report = diagnose(args.path)
    if args.compare:
        try:
            other = json.loads(Path(args.compare).read_text(encoding='utf-8'))
            report['mismatches'] = shareable(mismatches(report, other))
        except (OSError, UnicodeError, ValueError) as error:
            print(f"I couldn't compare {args.compare}: {error}", file=sys.stderr)
            return 1
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else render(report))
    return 1 if report['blockers'] else 0
