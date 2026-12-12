import ast
import hashlib
import json
from importlib.resources import files
from pathlib import Path

from . import libraries
from .compiler import Compiler
from .lexer import EnglishError


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _version(value):
    try:
        parts = tuple(int(part) for part in value.split('.'))
        if not parts or any(part < 0 for part in parts):
            raise ValueError
        return parts + (0,) * max(0, 3 - len(parts))
    except (ValueError, AttributeError):
        raise EnglishError(f'The version {value!r} is not a dotted number.') from None


def _native_sources(name):
    root = files(libraries)
    pending = [name]
    found = {}
    while pending:
        module = pending.pop()
        if module in found:
            continue
        source = root.joinpath(module + '.py')
        try:
            data = source.read_bytes()
        except (OSError, FileNotFoundError):
            raise EnglishError(f'The source of the {name} library is unavailable.') from None
        found[module] = _digest(data.replace(b"\r\n", b"\n"))
        try:
            tree = ast.parse(data, filename=module + '.py')
        except (SyntaxError, ValueError):
            raise EnglishError(f'The source of the {name} library cannot be read.') from None
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                if node.module:
                    pending.append(node.module.split('.')[0])
                else:
                    pending.extend(alias.name for alias in node.names)
    return {key + '.py': found[key] for key in sorted(found)}


def _local_sources(project):
    root = project.root.resolve()
    result = {}
    for path in sorted(root.rglob('*.english')):
        resolved = path.resolve()
        if not resolved.is_relative_to(root):
            raise EnglishError(f'A source of {project.name} leaves its library folder.')
        if 'libraries' in path.relative_to(root).parts:
            continue
        if path.is_file():
            result[path.relative_to(root).as_posix()] = _digest(path.read_bytes())
    return result


def _resolved(project):
    from .project import ProjectError, load_project

    native_names = set(Compiler.library_names())
    found = {}
    active = []

    def visit(owner, dependency):
        name = dependency.name.casefold()
        if name in active:
            raise EnglishError('The libraries form a cycle: ' + ' -> '.join(active + [name]) + '.')
        if dependency.path is None:
            if name not in native_names:
                raise EnglishError(f'The {dependency.name} library is not available.')
            entry = {'name': name, 'kind': 'native', 'sources': _native_sources(name)}
        else:
            folder = Path(dependency.path)
            if not folder.resolve().is_relative_to(owner.root.resolve() / 'libraries'):
                raise EnglishError(f'The {dependency.name} library leaves its libraries folder.')
            if not folder.is_dir():
                raise EnglishError(f'The {dependency.name} library is missing from {folder}.')
            try:
                child = load_project(folder)
            except ProjectError as error:
                raise EnglishError(f'Cannot read the {dependency.name} library: {error}') from error
            if child.name.casefold() != name:
                raise EnglishError(f'The {dependency.name} library has a different project name: {child.name}.')
            if dependency.exact_version is not None and _version(child.version) != _version(dependency.exact_version):
                raise EnglishError(f'The {dependency.name} library needs version {dependency.exact_version}, but has {child.version}.')
            if dependency.minimum_version is not None and _version(child.version) < _version(dependency.minimum_version):
                raise EnglishError(f'The {dependency.name} library needs version {dependency.minimum_version} or later, but has {child.version}.')
            entry = {'name': name, 'kind': 'local', 'version': child.version,
                     'sources': _local_sources(child)}
            active.append(name)
            try:
                for nested in sorted(child.libraries.values(), key=lambda item: item.name.casefold()):
                    visit(child, nested)
            finally:
                active.pop()
        previous = found.get(name)
        if previous is not None and previous != entry:
            raise EnglishError(f'The {dependency.name} library resolves to conflicting sources or versions.')
        found[name] = entry

    for dependency in sorted(project.libraries.values(), key=lambda item: item.name.casefold()):
        visit(project, dependency)
    return {'format': 1, 'libraries': [found[name] for name in sorted(found)]}


def write_lock(project):
    result = _resolved(project)
    path = project.root / 'dependencies.lock'
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
    return path


def check_lock(project):
    path = project.root / 'dependencies.lock'
    try:
        current = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise EnglishError('The dependencies.lock file is missing. Lock the project dependencies first.') from None
    except (ValueError, OSError):
        raise EnglishError('The dependencies.lock file cannot be read. Lock the project dependencies again.') from None
    if current != _resolved(project):
        raise EnglishError('The dependencies.lock file is out of date. Lock the project dependencies again.')
    return path
