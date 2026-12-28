from __future__ import annotations

import argparse
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath

from . import __version__


class ProjectError(ValueError):
    pass


@dataclass(frozen=True)
class Library:
    name: str
    minimum_version: str | None = None
    path: Path | None = None
    exact_version: str | None = None


@dataclass(frozen=True)
class Argument:
    name: str
    kind: str
    default: object = None
    minimum: float | None = None
    maximum: float | None = None


@dataclass
class Project:
    root: Path
    name: str
    version: str
    programs: dict[str, Path] = field(default_factory=dict)
    resources: dict[str, Path] = field(default_factory=dict)
    libraries: dict[str, Library] = field(default_factory=dict)
    settings: dict[str, object] = field(default_factory=dict)
    arguments: dict[str, Argument] = field(default_factory=dict)
    permissions: dict[str, bool] = field(default_factory=dict)
    glossary: Path | None = None
    requires: str | None = None
    lines: dict[tuple[str, str], int] = field(default_factory=dict)

    def parse_arguments(self, argv: list[str]) -> dict[str, object]:
        parser = argparse.ArgumentParser(prog=self.name, allow_abbrev=False)
        for key, argument in self.arguments.items():
            options = {"dest": key, "default": argument.default}
            if argument.kind == "option":
                options["action"] = "store_false" if argument.default else "store_true"
            elif argument.kind == "number":
                def bounded(value, spec=argument):
                    try:
                        number = float(value)
                    except ValueError:
                        raise argparse.ArgumentTypeError("expected a number")
                    if not spec.minimum <= number <= spec.maximum:
                        raise argparse.ArgumentTypeError(f"expected a number from {spec.minimum:g} through {spec.maximum:g}")
                    return int(number) if number.is_integer() else number
                options["type"] = bounded
            elif argument.kind == "percentage":
                def percentage(value):
                    try:
                        number = float(value.removesuffix("%"))
                    except ValueError:
                        raise argparse.ArgumentTypeError("expected a percentage")
                    if not 0 <= number <= 100:
                        raise argparse.ArgumentTypeError("expected a percentage from 0 to 100")
                    return int(number) if number.is_integer() else number
                options["type"] = percentage
            flag = "--no-" + key if argument.kind == "option" and argument.default else "--" + key
            parser.add_argument(flag, **options)
        return vars(parser.parse_args(argv))


def _version(value: str) -> tuple[int, int, int]:
    if not re.fullmatch(r"\d+\.\d+\.\d+", value):
        raise ProjectError(f"invalid version: {value}")
    return tuple(map(int, value.split(".")))


def _key(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip()).casefold()


def _path(root: Path, value: str) -> Path:
    windows = PureWindowsPath(value)
    if not value or windows.is_absolute() or windows.drive or ".." in windows.parts or ".." in Path(value).parts:
        raise ProjectError(f"unsafe project path: {value}")
    path = (root / Path(*windows.parts)).resolve()
    if not path.is_relative_to(root):
        raise ProjectError(f"project path escapes its root: {value}")
    return path


def _put(mapping: dict, key: str, value: object) -> None:
    if key in mapping:
        raise ProjectError(f"duplicate declaration: {key}")
    mapping[key] = value


def _number(value: str) -> int | float:
    number = float(value)
    if not math.isfinite(number):
        raise ProjectError("number must be finite")
    return int(number) if number.is_integer() else number


def load_project(folder: str | Path, check_minimum: bool = True) -> Project:
    root = Path(folder).resolve()
    try:
        lines = (root / "project.english").read_text(encoding="utf-8-sig").splitlines()
    except OSError as error:
        raise ProjectError(f"cannot read project.english: {error}") from error
    name = version = None
    requires = None
    project = Project(root, "", "")
    sections = set()

    def put(table, key, value):
        _put(getattr(project, table), key, value)
        project.lines[(table, key)] = line_number

    for line_number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            match = re.fullmatch(r"Project (.+)\.", line, re.I)
            if match:
                if name is not None:
                    raise ProjectError("duplicate project name")
                name = match[1].strip()
                if not name:
                    raise ProjectError("empty project name")
                continue
            match = re.fullmatch(r"Version (\d+\.\d+\.\d+)\.", line, re.I)
            if match:
                if version is not None:
                    raise ProjectError("duplicate version")
                version = match[1]
                _version(version)
                continue
            match = re.fullmatch(r"Requires EnglishScript (\d+\.\d+\.\d+) or later\.", line, re.I)
            if match:
                if requires is not None:
                    raise ProjectError("duplicate EnglishScript requirement")
                requires = project.requires = match[1]
                project.lines[("requires", "")] = line_number
                if check_minimum and _version(__version__) < _version(requires):
                    raise ProjectError(f"requires EnglishScript {requires} or later; installed {__version__}")
                continue
            match = re.fullmatch(r"Section ([A-Za-z][A-Za-z ]*)\.", line, re.I)
            if match:
                section = _key(match[1])
                if section in sections:
                    raise ProjectError(f"duplicate section: {section}")
                sections.add(section)
                continue
            match = re.fullmatch(r"The ([A-Za-z][A-Za-z ]*) program is ([A-Za-z][A-Za-z0-9_ -]*)\.", line, re.I)
            if match:
                put("programs", _key(match[1]), _path(root, _key(match[2]).replace(" ", "_") + ".english"))
                continue
            match = re.fullmatch(r"Use the ([A-Za-z][A-Za-z0-9_-]*) library(?: version (\d+\.\d+\.\d+)( or later)?)?\.", line, re.I)
            if match:
                library_name, version_required, or_later = match.groups()
                if version_required:
                    _version(version_required)
                key = _key(library_name)
                put("libraries", key, Library(library_name, version_required if or_later else None, _path(root, "libraries/" + key) if version_required else None, version_required if not or_later else None))
                continue
            match = re.fullmatch(r"Use the (?:([A-Za-z][A-Za-z0-9_ -]*) )?glossary\.", line, re.I)
            if match:
                if project.glossary is not None:
                    raise ProjectError("duplicate glossary")
                project.lines[("glossary", "")] = line_number
                project.glossary = _path(root, _key(match[1] or "glossary").replace(" ", "_") + ".english")
                continue
            match = re.fullmatch(r'The ([A-Za-z][A-Za-z ]*) (?:comes? from|are in) ("(?:[^"\\]|\\.)*")\.', line, re.I)
            if match:
                put("resources", _key(match[1]), _path(root, json.loads(match[2])))
                continue
            match = re.fullmatch(r"The ([A-Za-z][A-Za-z ]*) is text, initially (\"(?:[^\"\\]|\\.)*\")\.", line, re.I)
            if match:
                key = _key(match[1]).replace(" ", "-")
                put("arguments", key, Argument(key, "text", json.loads(match[2])))
                continue
            match = re.fullmatch(r"The ([A-Za-z][A-Za-z ]*) is a percentage, initially (\d+(?:\.\d+)?)%\.", line, re.I)
            if match:
                key = _key(match[1]).replace(" ", "-")
                default = _number(match[2])
                if not 0 <= default <= 100:
                    raise ProjectError("percentage must be from 0 to 100")
                put("arguments", key, Argument(key, "percentage", default))
                continue
            match = re.fullmatch(r"The ([A-Za-z][A-Za-z ]*) is a number from (-?\d+(?:\.\d+)?) through (-?\d+(?:\.\d+)?), initially (-?\d+(?:\.\d+)?)\.", line, re.I)
            if match:
                key = _key(match[1]).replace(" ", "-")
                minimum, maximum, default = map(_number, match.groups()[1:])
                if not minimum <= default <= maximum:
                    raise ProjectError("number default must be within its bounds")
                put("arguments", key, Argument(key, "number", default, minimum, maximum))
                continue
            match = re.fullmatch(r"The ([A-Za-z][A-Za-z ]*) is an optional file\.", line, re.I)
            if match:
                key = _key(match[1]).replace(" ", "-")
                put("arguments", key, Argument(key, "file"))
                continue
            match = re.fullmatch(r"The ([A-Za-z][A-Za-z ]*) option is initially (on|off)\.", line, re.I)
            if match:
                key = _key(match[1]).replace(" ", "-")
                put("arguments", key, Argument(key, "option", match[2].casefold() == "on"))
                continue
            match = re.fullmatch(r'The ([A-Za-z][A-Za-z ]*) is ("(?:[^"\\]|\\.)*")\.', line, re.I)
            if match:
                put("settings", _key(match[1]), json.loads(match[2]))
                continue
            match = re.fullmatch(r"The ([A-Za-z][A-Za-z ]*) is (on|off)\.", line, re.I)
            if match:
                put("settings", _key(match[1]), match[2].casefold() == "on")
                continue
            match = re.fullmatch(r"The ([A-Za-z][A-Za-z ]*) is (-?\d+(?:\.\d+)?)\.", line, re.I)
            if match:
                put("settings", _key(match[1]), _number(match[2]))
                continue
            match = re.fullmatch(r"Allow (reading|writing) the ([A-Za-z][A-Za-z0-9_ -]*) folder\.", line, re.I)
            if match:
                put("permissions", f"{match[1].casefold()}:{_key(match[2])}", True)
                continue
            if re.fullmatch(r"Deny network access\.", line, re.I):
                put("permissions", "network", False)
                continue
            raise ProjectError(f"unrecognized declaration: {line}")
        except (ValueError, TypeError) as error:
            raise ProjectError(f"project.english:{line_number}: {error}") from error
    if name is None or version is None:
        raise ProjectError("project.english must declare a project name and version")
    project.name, project.version = name, version
    return project
