from fractions import Fraction
import json
import math
import os
from pathlib import Path
import re

from .lexer import EnglishError
from .project import load_project
from ._project_permissions import ProjectPermissions
from ._project_lock import check_lock


def _number(value):
    return Fraction(str(value))


def arguments(project, argv):
    values = project.parse_arguments(list(argv))
    for key, spec in project.arguments.items():
        if spec.kind == "percentage":
            values[key] = _number(values[key]) / 100
        elif spec.kind == "number":
            values[key] = _number(values[key])
    return values


def is_same_file(one, other):
    """Whether two spellings name one file, through links, `..` and the letter case the file system ignores."""
    try:
        return os.path.samefile(one, other)
    except OSError:
        return Path(one).resolve() == Path(other).resolve()


def _belongs(project, structured, path):
    return structured or path is not None and any(is_same_file(path, program) for program in project.programs.values())


def project_beside(source, folder, name):
    """The project a source file would be read with, before it is compiled."""
    from ._structured import is_structured

    if folder is None or not (Path(folder) / "project.english").is_file():
        return None
    try:
        project = load_project(folder)
    except (ValueError, OSError):
        return None
    path = None if name is None else (Path(folder) / Path(name).name).resolve()
    return project if _belongs(project, is_structured(source), path) else None


def configure(compiler, structured):
    """Limit the program by the project it is beside, or by the one that holds the file it is a link to."""
    main = compiler.main
    path = None if main.path is None else main.folder / main.path.name
    folders = [main.folder] if path is None else [main.folder, path.resolve().parent]
    try:
        for folder in dict.fromkeys(folders):
            if not (folder / "project.english").is_file():
                continue
            project = load_project(folder)
            if _belongs(project, structured, path):
                break
        else:
            return
        if project.libraries:
            check_lock(project)
        compiler.project = project
        compiler.permissions = ProjectPermissions.from_project(project)
        for key, value in project.settings.items():
            if isinstance(value, bool):
                kind = "yes or no"
            elif isinstance(value, str):
                kind = "text"
            else:
                value, kind = _number(value), "number"
            compiler.project_values[f"the {key} setting"] = (kind, value, None)
        kinds = {"number": "number", "percentage": "percent", "text": "text",
                 "option": "yes or no", "file": "text?"}
        for key, spec in project.arguments.items():
            label = key.replace("-", " ")
            compiler.project_values[f"the {label} argument"] = (kinds[spec.kind], None, key)
    except (ValueError, OSError) as exc:
        raise EnglishError(str(exc)) from exc


def _unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f'duplicate key "{name}"')
        result[name] = value
    return result


def _invalid(value):
    raise ValueError(f"invalid JSON number {value}")


def resource(project, name):
    path = project.resources.get(name.casefold())
    if path is None:
        raise EnglishError(f'Declare the "{name}" resource in project.english.')
    try:
        if path.suffix.casefold() != ".json" or not path.resolve().is_relative_to(project.root):
            raise ValueError("expected a JSON file inside the project")
        return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique, parse_constant=_invalid)
    except (OSError, ValueError, RecursionError) as exc:
        raise EnglishError(f'Cannot read {path.name} for "{name}": {exc}') from exc


_LIST = re.compile(r'^( *(?:Let .+? be|Set .+? to) )the list of numbers at "([^"\r\n]+)" in ([\w ]+)\.$', re.M)


def expand_lists(source, load):
    def replace(match):
        prefix, key, name = match.groups()
        data = load(name)
        numbers = data.get(key) if isinstance(data, dict) else None
        if not isinstance(numbers, list) or not all(type(n) is int or type(n) is float and math.isfinite(n) for n in numbers):
            raise EnglishError(f'Expected a list of numbers at "{key}" in {name}.')
        if not numbers:
            return prefix + "an empty list of numbers."
        values = [str(n) for n in numbers]
        tail = " and " + values.pop() if len(values) > 1 else ""
        return prefix + "a list of " + ", ".join(values) + tail + "."
    return _LIST.sub(replace, source)


def with_glossary(source, path, project):
    if not project or not project.glossary:
        return source
    if path is not None and is_same_file(path, project.glossary):
        lines = source.splitlines()
        if not lines or lines[0] != "Glossary.":
            raise EnglishError("The glossary needs a Glossary. heading.")
        for line in lines[1:]:
            if line and not line.startswith(("A ", "An ", "The plural of ")):
                raise EnglishError(f"Only definitions belong in a glossary: {line}")
        return "\n".join(lines[1:]) + "\n"
    lines = source.splitlines()
    offset = int(bool(lines) and lines[0].startswith("This chapter shares "))
    name = project.glossary.stem.replace("_", " ")
    lines.insert(offset, f"Use the {name} chapter.")
    return "\n".join(lines) + "\n"
