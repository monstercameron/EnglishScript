import base64
import binascii
import hashlib
import os
import sys
from pathlib import Path

from ..lexer import EnglishError

CHANGES = {"make the folder": ()}

SOURCE = """
To work out the command line arguments (list of text) is done by the library.
To work out the current folder (text) is done by the library.
To work out the environment value (text, if any) of a key (text) is done by the library.
To work out the files (list of text) under a folder (text) is done by the library.
To work out the folders (list of text) under a folder (text) is done by the library.
To work out the parent folder (text) of a target (text) is done by the library.
To work out the filename (text) of a target (text) is done by the library.
To work out the file stem (text) of a target (text) is done by the library.
To work out the file extension (text) of a target (text) is done by the library.
To work out the path (text) of a leaf (text) under a folder (text) is done by the library.
To work out the base64 (text) of a content (text) is done by the library.
To work out the decoded base64 (text, if any) of a content (text) is done by the library.
To work out the sha256 (text) of a content (text) is done by the library.
To make the folder a target (text) is done by the library.
"""

_RESERVED_ENVIRONMENT_KEYS = frozenset((
    "ENGLISHSCRIPT_REVISION_LEDGER_KEY",
    "ENGLISHSCRIPT_REVISION_LEDGER_MINIMUM_EPOCH",
))


def value_command_line_arguments(world):
    return tuple(world.cli_args)


def value_current_folder(world):
    return os.getcwd()


def value_environment_value(world, key):
    norm = key.casefold() if sys.platform == "win32" else key
    reserved = {name.casefold() for name in _RESERVED_ENVIRONMENT_KEYS} if sys.platform == "win32" else _RESERVED_ENVIRONMENT_KEYS
    if norm in world.blocked_env or norm in reserved:
        return None
    return os.environ.get(key)


def _list_folder(world, folder, want_dir):
    target = Path(world.project.resolve_read(folder) if world.project else folder)
    if not target.is_dir():
        raise EnglishError(f'There is no folder "{folder}".', stage="run", recoverable=True, teach="file")
    try:
        entries = sorted(p.name for p in target.iterdir() if (p.is_dir() if want_dir else p.is_file()))
    except OSError as error:
        raise EnglishError(f'I could not read the folder "{folder}": {error.strerror}.', stage="run",
                           recoverable=True, teach="file") from None
    return tuple(entries)


def value_files(world, folder):
    return _list_folder(world, folder, False)


def value_folders(world, folder):
    return _list_folder(world, folder, True)


def value_parent_folder(world, target):
    return str(Path(target).parent)


def value_filename(world, target):
    return Path(target).name


def value_file_stem(world, target):
    return Path(target).stem


def value_file_extension(world, target):
    return Path(target).suffix


def value_path(world, leaf, folder):
    return str(Path(folder) / leaf)


def value_base64(world, content):
    return base64.b64encode(content.encode("utf-8")).decode("ascii")


def value_decoded_base64(world, content):
    try:
        raw = base64.b64decode(content.encode("ascii"), validate=True)
        return raw.decode("utf-8")
    except (ValueError, UnicodeError, binascii.Error):
        return None


def value_sha256(world, content):
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def verb_make_the_folder(world, target):
    place = world.project.resolve_write(target) if world.project else target
    if not world.may_write("make folders"):
        return
    try:
        Path(place).mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise EnglishError(f'I could not make the folder "{target}": {error.strerror}.', stage="run",
                           recoverable=True, teach="file") from None


def read_file_base64(path):
    try:
        data = Path(path).read_bytes()
    except OSError as error:
        raise EnglishError(f'I could not read the file "{path}": {error.strerror}.', stage="run",
                           recoverable=True, teach="file") from None
    return base64.b64encode(data).decode("ascii")


def write_file_base64(path, encoded):
    try:
        raw = base64.b64decode(str(encoded).encode("ascii"), validate=True)
    except (ValueError, UnicodeError, binascii.Error):
        raise EnglishError("That text is not valid base64.", stage="run", recoverable=True, teach="fail") from None
    try:
        Path(path).write_bytes(raw)
    except OSError as error:
        raise EnglishError(f'I could not write the file "{path}": {error.strerror}.', stage="run",
                           recoverable=True, teach="file") from None
