from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import secrets
import shutil
import sys
from pathlib import Path, PurePosixPath

from . import SYNTAX_MAJOR, SYNTAX_MINOR, __version__

HEADER = f'EnglishScript {SYNTAX_MAJOR}.{SYNTAX_MINOR}.'
FORMAT = 'englishscript.new'
FORMAT_VERSION = 1

BUDGET_VERB = '''To budget a surplus (USD), giving (USD):
  By the end, the answer is at most $13.
  If the surplus is less than $0:
    The answer is $0.
  If the surplus is more than $13:
    The answer is $13.
  The answer is the surplus.
'''

CHECKING = '''```console
python -m englishscript run .
python -m englishscript check .
python -m englishscript test .
python -m englishscript prove .
```
'''

DOCTOR = '''If a command reads a different EnglishScript from the one you expect, ask which one is in use:

```console
python -m englishscript doctor .
```
'''

SERVICE = {
    'project.english': f'''Project NAME.
Version 0.1.0.
Requires EnglishScript {__version__} or later.

The main program is Desk.
The test program is Checks.

Deny network access.
''',
    'desk.english': f'''{HEADER}
Use the budgets chapter.

Budget $20 and let the limit be the result.
Say "The desk may spend {{the limit}} on this case.".
''',
    'budgets.english': f'''{HEADER}
This chapter shares only budget.

{BUDGET_VERB}''',
    'checks.english': f'''{HEADER}
Use structured English.
Use the budgets chapter.

Example "Thirteen dollars is within the cap":
  Budget $13 and let the limit be the result.
  Expect the limit to be $13.

Example "Fourteen dollars meets the cap":
  Budget $14 and let the limit be the result.
  Expect the limit to be $13.

Example "A shortfall leaves nothing to spend":
  Budget -$5 and let the limit be the result.
  Expect the limit to be $0.
''',
    'GUIDE.md': f'''# NAME

A service desk may spend part of a surplus on a case, up to $13. The rule is written once, in `budgets.english`. The program in `desk.english` and the tests in `checks.english` both use it.

Run these commands in this folder:

{CHECKING}
## Your first edit

1. Open `budgets.english`. Under `If the surplus is more than $13:`, change `The answer is $13.` to `The answer is $14.`
2. Run `python -m englishscript prove .` again. It now fails and gives a case that breaks the promise:

   ```text
   When the surplus is $100, the answer is $14.
   ```

3. Change the line back to `The answer is $13.` All four commands pass again.

## An example and a promise

`checks.english` holds examples. Each one checks a single amount: $13, then $14, then a shortfall of $5.

`By the end, the answer is at most $13.` in `budgets.english` is a promise. It is checked for every surplus, before the program runs. That is why the wrong cap was refused with an amount that no example mentions. `check`, `test` and `run` refuse a program whose promise fails, too.

{DOCTOR}''',
}

MINIMAL = {
    'project.english': f'''Project NAME.
Version 0.1.0.
Requires EnglishScript {__version__} or later.

The main program is Main.

Deny network access.
''',
    'main.english': f'''{HEADER}

To double a count (number), giving (number):
  By the end, the answer is 2 * the count.
  The answer is the count + the count.

Double 4 and let the outcome be the result.
Say "Twice 4 is {{the outcome}}.".
For example, the outcome is 8.
''',
    'GUIDE.md': f'''# NAME

One program, `main.english`, with one verb, one example and one promise.

Run these commands in this folder:

{CHECKING}
## Your first edit

1. Open `main.english`. Change `The answer is the count + the count.` to `The answer is the count + 3.`
2. Run `python -m englishscript prove .` again. It now fails and gives a count for which the answer is wrong.
3. Change the line back. All four commands pass again.

`For example, the outcome is 8.` checks one count. `By the end, the answer is 2 * the count.` is a promise about every count.

{DOCTOR}''',
}

TEMPLATES = {
    'minimal': {
        'title': 'One program with one example and one promise', 'files': MINIMAL,
        'first_edit': ('main.english', '  The answer is the count + the count.', '  The answer is the count + 3.'),
        'test': ('main.english', 'For example, the outcome is 8.'),
    },
    'service': {
        'title': 'A service desk with a shared spending rule, tests and a promise', 'files': SERVICE,
        'first_edit': ('budgets.english', '    The answer is $13.', '    The answer is $14.'),
        'test': ('checks.english', 'Example "Fourteen dollars meets the cap":'),
    },
}


class StarterError(ValueError):
    pass


def project_name(folder):
    words = re.findall(r'[A-Za-z0-9]+', folder)
    return ' '.join(word[:1].upper() + word[1:] for word in words) or 'New Project'


def template_files(example, name):
    if example not in TEMPLATES:
        raise StarterError(f'There is no example called {example}. Choose one of: {", ".join(sorted(TEMPLATES))}.')
    files = {}
    for path, text in TEMPLATES[example]['files'].items():
        parts = PurePosixPath(path)
        if parts.is_absolute() or '..' in parts.parts or '\\' in path or ':' in path:
            raise StarterError(f'The template file {path} leaves its folder.')
        key = path.casefold()
        if key in {known.casefold() for known in files}:
            raise StarterError(f'The template names {path} twice.')
        files[path] = text.replace('NAME', name)
    return files


def destination(target, within=None):
    given = Path(target)
    if '..' in given.parts:
        raise StarterError(f'{target} leaves the folder you are in. Name a folder here, or give its full path.')
    base = Path(within) if within is not None else Path.cwd()
    path = base / given
    parent = path.parent.resolve()
    if within is not None and not parent.is_relative_to(base.resolve()):
        raise StarterError(f'{target} is outside the open folder.')
    if not path.name:
        raise StarterError('Name the new folder.')
    if os.path.lexists(path):
        raise StarterError(f'{path} already exists. Choose another name; nothing was changed.')
    if not parent.is_dir():
        raise StarterError(f'There is no folder {parent}. Make it first; nothing was changed.')
    return parent / path.name


def _line(files, place):
    path, sentence = place[:2]
    return {'path': path, 'line': files[path].splitlines().index(sentence) + 1, 'sentence': sentence.strip()}


def _check(folder):
    from .__main__ import main
    for command in ('check', 'test', 'prove'):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = main([command, str(folder)])
        if status:
            raise StarterError(f'The new project does not pass {command} with this compiler, so it was not kept.\n'
                               + output.getvalue().strip())


def _place(prepared, final):
    if os.name == 'nt':
        os.rename(prepared, final)
        return
    os.mkdir(final)
    try:
        os.rename(prepared, final)
    except BaseException:
        os.rmdir(final)
        raise


def create(target, example='minimal', preview=False, within=None):
    final = destination(target, within)
    files = template_files(example, project_name(final.name))
    template = TEMPLATES[example]
    result = {
        'format': FORMAT, 'format_version': FORMAT_VERSION, 'example': example, 'preview': preview,
        'folder': str(final), 'files': [{'path': path, 'text': text} for path, text in files.items()],
        'first_edit': _line(files, template['first_edit']), 'test': _line(files, template['test']),
    }
    if preview:
        return result
    prepared = final.parent / f'.{final.name}-{secrets.token_hex(6)}'
    os.mkdir(prepared)
    try:
        for path, text in files.items():
            written = prepared / path
            written.parent.mkdir(parents=True, exist_ok=True)
            with open(written, 'x', encoding='utf-8', newline='\n') as handle:
                handle.write(text)
        _check(prepared)
        _place(prepared, final)
    except FileExistsError:
        raise StarterError(f'{final} already exists. Choose another name; nothing was changed.') from None
    finally:
        if prepared.exists():
            shutil.rmtree(prepared)
    return result


def main(argv):
    from ._doctor import typed
    parser = argparse.ArgumentParser(
        prog='python -m englishscript new',
        description='Create a small project that already passes its checks, tests and proofs.')
    parser.add_argument('folder', help='the new folder; it must not exist')
    parser.add_argument('--example', choices=sorted(TEMPLATES), default='minimal',
                        help='; '.join(f'{name}: {item["title"].lower()}' for name, item in sorted(TEMPLATES.items())))
    parser.add_argument('--preview', action='store_true', help='list the files and write nothing')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    try:
        result = create(args.folder, args.example, args.preview)
    except (StarterError, OSError) as error:
        print(f"I couldn't create the project. {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    folder = Path(result['folder'])
    print(f'{"Would create" if args.preview else "Created"} {typed(folder)}')
    for item in result['files']:
        print(f'  {item["path"]:<18}{len(item["text"].encode("utf-8")):>6} bytes')
    if args.preview:
        print('Nothing was written.')
        return 0
    edit, test = result['first_edit'], result['test']
    print(f'\nFirst edit  {typed(folder / edit["path"])}:{edit["line"]}   {edit["sentence"]}')
    print(f'Its test    {typed(folder / test["path"])}:{test["line"]}   {test["sentence"]}')
    print(f'Guide       {typed(folder / "GUIDE.md")}')
    print(f'\nNext: python -m englishscript test {typed(folder)}')
    return 0
