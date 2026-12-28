from __future__ import annotations

import argparse
import copy
import re
import sys
from pathlib import Path

from .lexer import EnglishError
from .project import Library, ProjectError, load_project
from ._project_lock import _resolved, check_lock, write_lock

COMMANDS = {'run', 'check', 'test', 'prove', 'outline', 'install', 'update', 'add', 'build', 'build-hybrid', 'decision', 'describe', 'diff', 'questions', 'why', 'what-if-removed', 'eval', 'challenge', 'lint'}


def _root(path):
    path = Path(path)
    return path.parent if path.name.casefold() == 'project.english' else path


def dispatch(argv, main):
    command, *rest = argv
    parser = argparse.ArgumentParser(prog=f'python -m englishscript {command}')
    if command == 'add':
        parser.add_argument('name')
        parser.add_argument('--version')
        parser.add_argument('--project', default='.')
    elif command == 'decision':
        parser.add_argument('name')
        parser.add_argument('--project', default='.')
        parser.add_argument('--program', default='main')
    elif command == 'diff':
        parser.add_argument('old')
        parser.add_argument('new')
        parser.add_argument('--project', default='.')
        parser.add_argument('--samples', type=int, default=500)
        parser.add_argument('--seed', type=int, default=0)
        parser.add_argument('--baseline-pin')
        parser.add_argument('--change')
        parser.add_argument('--maintaining')
        parser.add_argument('--reviewed')
        parser.add_argument('--json', action='store_true')
    elif command in ('why', 'what-if-removed'):
        parser.add_argument('line', type=int)
        parser.add_argument('--project', default='.')
        parser.add_argument('--program', default='main')
        parser.add_argument('--json', action='store_true')
    elif command == 'questions':
        parser.add_argument('project', nargs='?', default='.')
        parser.add_argument('--program', default='main')
        parser.add_argument('--json', action='store_true')
        parser.add_argument('--critic', action='store_true')
        parser.add_argument('--model')
    elif command == 'eval':
        parser.add_argument('project', nargs='?', default='.')
        parser.add_argument('--program', default='main')
        parser.add_argument('--model', required=True)
        parser.add_argument('--json', action='store_true')
    elif command == 'challenge':
        parser.add_argument('project', nargs='?', default='.')
        parser.add_argument('--program', default='main')
        parser.add_argument('--actor')
        parser.add_argument('--runs', type=int, default=500)
        parser.add_argument('--max-depth', type=int, default=12)
        parser.add_argument('--seed', type=int, default=0)
        parser.add_argument('--red-team', action='store_true')
        parser.add_argument('--model')
        parser.add_argument('--write-case')
        parser.add_argument('--json', action='store_true')
    elif command == 'lint':
        parser.add_argument('project', nargs='?', default='.')
        parser.add_argument('--program', default='main')
        parser.add_argument('--style', choices=('mixed', 'english-only', 'ascii-only'), default='mixed')
        parser.add_argument('--json', action='store_true')
    else:
        parser.add_argument('project', nargs='?', default='.')
        if command == 'run':
            parser.add_argument('--program', default='main')
        if command == 'build':
            parser.add_argument('--output')
        if command == 'build-hybrid':
            parser.add_argument('--output')
            parser.add_argument('--pyodide')
            parser.add_argument('--interactive-routes')
            parser.add_argument('--program', default='main')
            parser.add_argument('--web', nargs='*', metavar='HOST')
        if command == 'describe':
            parser.add_argument('--format', default='markdown')
            parser.add_argument('--actor', '--role', dest='actor')
            parser.add_argument('--program', default='main')
        if command == 'check':
            parser.add_argument('--strict-a11y', action='store_true')
            parser.add_argument('--partial', action='store_true')
            parser.add_argument('--json', action='store_true')
        if command == 'prove':
            parser.add_argument('--explain-proof', metavar='LINE')
            parser.add_argument('--json', action='store_true')
    if command == 'run':
        project_path = rest.pop(0) if rest and not rest[0].startswith('-') else '.'
        selected = 'main'
        strict_a11y = False
        revision_ledger = None
        program_args = []
        while rest:
            item = rest.pop(0)
            if item == '--':
                program_args.extend(rest)
                break
            if item == '--program':
                if not rest:
                    parser.error('--program needs a value')
                selected = rest.pop(0)
            elif item.startswith('--program='):
                selected = item.split('=', 1)[1]
            elif item == '--strict-a11y':
                strict_a11y = True
            elif item == '--revision-ledger':
                if not rest:
                    parser.error('--revision-ledger needs a value')
                revision_ledger = rest.pop(0)
            elif item.startswith('--revision-ledger='):
                revision_ledger = item.split('=', 1)[1]
            else:
                program_args.append(item)
        args = argparse.Namespace(project=project_path, program=selected, strict_a11y=strict_a11y,
                                  revision_ledger=revision_ledger)
    else:
        args = parser.parse_args(rest)
    try:
        project = load_project(_root(args.project))
        if command == 'add':
            name = args.name.casefold()
            if not re.fullmatch(r'[a-z][a-z0-9_-]*', name):
                raise ProjectError('library name must contain only letters, digits, underscores or hyphens')
            if name in project.libraries:
                raise ProjectError(f'the {name} library is already declared')
            if args.version and not re.fullmatch(r'\d+\.\d+\.\d+', args.version):
                raise ProjectError('library version must be three dotted numbers')
            local = project.root / 'libraries' / name
            version = args.version
            if local.is_dir() and version is None:
                version = load_project(local).version
            dependency = Library(name, path=local if version else None, exact_version=version)
            candidate = copy.copy(project)
            candidate.libraries = {**project.libraries, name: dependency}
            _resolved(candidate)
            path = project.root / 'project.english'
            text = path.read_text(encoding='utf-8')
            declaration = f'Use the {name} library' + (f' version {version}' if version else '') + '.'
            with path.open('a', encoding='utf-8', newline='') as handle:
                if text and not text.endswith(('\n', '\r')):
                    handle.write('\n')
                handle.write(declaration + '\n')
            print(f'Added the {name} library.')
            return 0
        if command in ('install', 'update'):
            lock = project.root / 'dependencies.lock'
            result = check_lock(project) if command == 'install' and lock.exists() else write_lock(project)
            print(f'Dependencies locked: {result}')
            return 0
        if command == 'build':
            from ._project_bundle import build_project
            stem = re.sub(r'[^\w-]+', '-', project.name).strip('-') or 'project'
            output = Path(args.output) if args.output else project.root / 'dist' / f'{stem}-{project.version}.zip'
            result = build_project(project, output)
            print(f'Built {result}')
            return 0
        if command == 'diff':
            old_path = str((project.root / args.old).resolve())
            new_path = str((project.root / args.new).resolve())
            forwarded = ['--diff', old_path, new_path, '--samples', str(args.samples), '--seed', str(args.seed)]
            if args.baseline_pin is not None:
                forwarded.extend(['--baseline-pin', args.baseline_pin])
            if args.change is not None:
                forwarded.extend(['--change', str((project.root / args.change).resolve())])
            for option in ('maintaining', 'reviewed'):
                if getattr(args, option) is not None:
                    forwarded.extend([f'--{option}', getattr(args, option)])
            if args.json:
                forwarded.append('--json')
            return main(forwarded)
        if command in ('questions', 'why', 'what-if-removed'):
            program_key = args.program.casefold()
            if program_key not in project.programs:
                raise ProjectError(f'the {program_key} program is not declared')
            selected = str(project.programs[program_key])
            if command == 'questions':
                forwarded = [selected, '--questions']
                if args.json:
                    forwarded.append('--json')
                if args.critic:
                    forwarded.append('--critic')
                    if args.model:
                        forwarded.extend(['--model', args.model])
                return main(forwarded)
            option = '--why' if command == 'why' else '--what-if-removed'
            forwarded = [selected, option, str(args.line)]
            if args.json:
                forwarded.append('--json')
            return main(forwarded)
        if command in ('eval', 'challenge', 'lint'):
            program_key = args.program.casefold()
            if program_key not in project.programs:
                raise ProjectError(f'the {program_key} program is not declared')
            selected = str(project.programs[program_key])
            if command == 'eval':
                forwarded = [selected, '--eval', '--model', args.model]
                if args.json:
                    forwarded.append('--json')
                return main(forwarded)
            if command == 'lint':
                forwarded = [selected, '--lint', '--style', args.style]
                if args.json:
                    forwarded.append('--json')
                return main(forwarded)
            forwarded = [selected, '--challenge', '--runs', str(args.runs), '--max-depth', str(args.max_depth),
                         '--seed', str(args.seed)]
            if args.actor:
                forwarded.extend(['--actor', args.actor])
            if args.red_team:
                forwarded.append('--red-team')
                if args.model:
                    forwarded.extend(['--model', args.model])
            if args.write_case:
                forwarded.extend(['--write-case', args.write_case])
            if args.json:
                forwarded.append('--json')
            return main(forwarded)
        if command in ('decision', 'describe', 'build-hybrid'):
            key = args.program.casefold()
            if key not in project.programs:
                raise ProjectError(f'the {key} program is not declared')
            selected = str(project.programs[key])
            if command == 'decision':
                return main([selected, '--decision', args.name])
            if command == 'describe':
                forwarded = [selected, '--describe', '--format', args.format]
                if args.actor:
                    forwarded.extend(['--actor', args.actor])
                return main(forwarded)
            stem = re.sub(r'[^\w-]+', '-', project.name).strip('-') or 'project'
            output = args.output or str(project.root / 'dist' / f'{stem}-{project.version}-hybrid')
            forwarded = [selected, '--build-hybrid', output]
            if args.pyodide:
                forwarded.extend(['--pyodide', args.pyodide])
            if args.interactive_routes:
                forwarded.extend(['--interactive-routes', args.interactive_routes])
            if args.web is not None:
                forwarded.append('--web')
                forwarded.extend(args.web)
            return main(forwarded)
        key = args.program.casefold() if command == 'run' else ('test' if command == 'test' and 'test' in project.programs else 'main')
        if key not in project.programs:
            raise ProjectError(f'the {key} program is not declared')
        selected = str(project.programs[key])
        if command == 'run':
            prefix = [selected]
            if args.strict_a11y:
                prefix.append('--strict-a11y')
            if args.revision_ledger is not None:
                prefix.extend(['--revision-ledger', args.revision_ledger])
            return main([*prefix, '--', *program_args])
        if command == 'check' and args.json and not args.partial:
            parser.error('--json goes with --partial')
        if command == 'check' and args.partial:
            return main([selected, '--check', '--partial', *(['--json'] if args.json else [])])
        if command == 'check' and args.strict_a11y:
            return main([selected, '--strict-a11y', '--check'])
        if command == 'prove' and (args.explain_proof is not None or args.json):
            if args.explain_proof is None:
                parser.error('--json goes with --explain-proof')
            return main([selected, '--prove', '--explain-proof', args.explain_proof, *(['--json'] if args.json else [])])
        return main([selected, '--' + command])
    except (ProjectError, EnglishError, OSError) as error:
        print(f'Project error: {error}', file=sys.stderr)
        return 1
