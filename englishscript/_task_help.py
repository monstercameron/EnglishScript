from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

from . import SYNTAX_MAJOR, SYNTAX_MINOR, __version__, _command_line
from ._doctor import HEADER, Diagnosis, shareable, typed
from ._help_entries import COMMANDS, EXAMPLES, PROPOSALS, SYNONYMS
from ._languages import detect_language
from ._languages.base import strip_line_comment
from .lexer import RULES

FORMAT = 'englishscript.help'
FORMAT_VERSION = 1
REFERENCE = 'https://monstercameron.github.io/EnglishScript/reference.html'
SHOWN = 5
FOUND = 0.5
NEAR = 0.25
RULE_MATCH = 0.85
STOP = frozenset('a an the to i me my we our you it its is are be been do does did how can could should would of in on '
                 'for with and or that this there what which so some something want need get make please'.split())
IRREGULAR = {'paid': 'pay', 'gave': 'give', 'given': 'give', 'kept': 'keep', 'went': 'go', 'failed': 'fail', 'proven': 'prove'}


class HelpError(ValueError):
    pass


def _stem(word):
    word = IRREGULAR.get(word, word)
    for ending, least in (('ing', 6), ('ies', 5), ('ed', 5), ('es', 5), ('s', 4)):
        if word.endswith(ending) and len(word) >= least and not word.endswith('ss'):
            word = word[:-len(ending)] + ('y' if ending == 'ies' else '')
            break
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in 'els':
        word = word[:-1]
    return word[:-1] if len(word) > 4 and word.endswith('e') else word


CANONICAL = {_stem(word): _stem(group[0]) for group in SYNONYMS for word in group if ' ' not in word}


def words(text):
    found = []
    for word in re.findall(r"[^\W_]+", text.casefold().replace("'s", '')):
        if word not in STOP:
            stem = _stem(word)
            found.append(CANONICAL.get(stem, stem))
    return frozenset(found)


def _rules():
    return [{'id': f'rule:{key}', 'kind': 'rule', 'title': rule, 'summary': f'A rule the compiler refers to as {key}.',
             'phrases': (rule,), 'section': section, 'key': key} for key, (_, rule, section) in RULES.items()]


ENTRIES = (*EXAMPLES, *COMMANDS, *PROPOSALS)
BY_ID = {entry['id']: entry for entry in ENTRIES}
PHRASES = {entry['id']: [words(phrase) for phrase in entry['phrases']] for entry in ENTRIES}
RULE_ENTRIES = _rules()


def _weights():
    counts = {}
    for phrases in PHRASES.values():
        for word in frozenset().union(*phrases):
            counts[word] = counts.get(word, 0) + 1
    return {word: math.log(1 + len(PHRASES) / count) for word, count in counts.items()}


WEIGHTS = _weights()
UNKNOWN = math.log(1 + len(PHRASES))


def _weight(found):
    return sum(WEIGHTS.get(word, UNKNOWN) for word in found)


def _score(asked, phrases):
    best = 0
    for phrase in phrases:
        shared = _weight(asked & phrase)
        if shared:
            best = max(best, 0.7 * shared / _weight(asked) + 0.3 * shared / _weight(phrase))
    return round(best, 6)


def rank(query):
    text = ' '.join(query.casefold().split())
    exact = [entry for entry in (*ENTRIES, *RULE_ENTRIES)
             if text in (entry['id'].casefold(), entry.get('key'), entry['id'].partition(':')[2] or None)]
    if exact:
        related = [entry for entry in EXAMPLES if exact[0].get('key') in entry['rules']]
        return 'found', exact[:1] + related
    asked = words(query)
    if not asked:
        return 'nothing', []
    scored = [(-_score(asked, PHRASES[entry['id']]), place, entry) for place, entry in enumerate(ENTRIES)]
    scored += [(-score, len(ENTRIES) + place, entry) for place, entry in enumerate(RULE_ENTRIES)
               if (score := _score(asked, [words(entry['title'])])) >= RULE_MATCH]
    scored.sort(key=lambda item: item[:2])
    best = -scored[0][0]
    if best < NEAR:
        return 'nothing', []
    status = 'found' if best >= FOUND else 'alternatives'
    least = max(FOUND, best * 0.75) if status == 'found' else max(NEAR, best * 0.75)
    return status, [entry for score, _, entry in scored if -score >= least][:SHOWN]


def read_context(path, read=None):
    if path is None:
        return {'kind': 'none', 'path': None, 'source': None, 'project': None, 'header': None, 'language': None}
    if not Path(path).exists() and (read is None or read(Path(path)) is None):
        raise HelpError(f'{path} does not exist.')
    seen = Diagnosis(path, read)
    seen.locate()
    seen.load()
    source_path = Path(path).resolve() if seen.mode == 'standalone' else None
    if source_path is None and seen.project is not None:
        source_path = seen.project.programs.get('main')
    header = language = None
    if source_path is not None:
        try:
            source, _ = seen.text(source_path)
        except (OSError, UnicodeError):
            source = ''
        language = detect_language(source)
        first = next((line for raw in source.splitlines() if (line := strip_line_comment(raw).strip())), '')
        match = HEADER.fullmatch(first)
        header = f'{match[1]}.{match[2]}' if match else None
    return {'kind': 'project' if seen.mode == 'project' else 'file', 'path': str(Path(path).resolve()),
            'source': str(source_path) if source_path else None,
            'project': str(seen.manifest.parent) if seen.manifest else None, 'header': header, 'language': language}


def _pair(version):
    return tuple(int(part) for part in version.split('.'))


def _availability(entry, context):
    if entry['kind'] == 'proposal':
        return {'state': 'proposal', 'message': f'This is proposed in issue #{entry["issue"]} and is not supported.',
                'alternatives': list(entry['alternatives'])}
    if entry['kind'] in ('example', 'fragment') and context['language'] is not None:
        return {'state': 'unavailable', 'message': 'This file is written in a controlled language, which has its own smaller '
                'set of sentences. Put this example in a file of its own.', 'alternatives': []}
    since = entry.get('since')
    if since and context['source'] and _pair(context['header'] or '0.0') < _pair(since):
        said = f'says EnglishScript {context["header"]}' if context['header'] else 'has no version header'
        return {'state': 'unavailable', 'message': f'This needs the header "EnglishScript {since}." or later, and the file {said}.',
                'alternatives': list(entry['alternatives'])}
    return {'state': 'available', 'message': None, 'alternatives': []}


def _command(purpose, tail):
    return {'purpose': purpose, 'command': f'python -m englishscript {tail}'}


def _commands(entry, context):
    source = typed(context['source']) if context['source'] else None
    project = typed(context['project']) if context['project'] else None
    if entry['kind'] == 'command':
        file_command = _command('For this file' if source else 'For one file', entry['file'].format(file=source or 'FILE.english'))
        file_command['note'] = entry['file_note']
        if entry['project'] is None:
            return [file_command]
        project_command = _command('For the project', entry['project'].format(project=project or 'FOLDER'))
        project_command['note'] = entry['project_note']
        if context['kind'] == 'project':
            return [project_command]
        return [file_command, project_command] if project or not source else [file_command]
    if entry['kind'] not in ('example', 'fragment'):
        return []
    name = entry['id'].replace('-', '_') + '_example.english'
    option = {'run': '', 'test': ' --test', 'prove': ' --prove'}[entry['run'] if entry['kind'] == 'example' else 'run']
    if entry['kind'] == 'fragment':
        option = ' --check'
    result = [_command('Save it as a new file', f'help {entry["id"]} --source > {name}'),
              _command('Then try it', name + option)]
    if context['kind'] == 'project' and project:
        verb = entry['run'] if entry['kind'] == 'example' else 'check'
        result.append(_command('After adding it to this project', f'{verb} {project}'))
    elif source:
        result.append(_command('After adding it to this file', source + option))
    return result


def _result(entry, context):
    section = entry.get('section')
    result = {'id': entry['id'], 'kind': entry['kind'], 'title': entry['title'], 'summary': entry['summary'],
              'availability': _availability(entry, context), 'commands': _commands(entry, context), 'section': section,
              'reference': f'{REFERENCE}#s{section.replace(".", "-")}' if section else None}
    if entry['kind'] in ('example', 'fragment'):
        result.update(source=entry['source'], output=entry['output'], limits=entry['limits'], since=entry['since'])
    return result


def search(query, path=None, read=None):
    context = read_context(path, read)
    status, entries = rank(query)
    listed = list(entries)
    if len(entries) == 1:
        for ident in _availability(entries[0], context)['alternatives']:
            listed.append(BY_ID[ident])
    messages = {'found': None, 'alternatives': 'Nothing matches closely. These are the nearest tasks.',
                'nothing': 'No task matches. Run python -m englishscript help to list every task.'}
    if not query.strip():
        listed, messages['nothing'] = [*EXAMPLES, *COMMANDS], 'Every task:'
    return shareable({
        'format': FORMAT, 'format_version': FORMAT_VERSION,
        'compiler': {'version': __version__, 'accepts_headers_through': f'{SYNTAX_MAJOR}.{SYNTAX_MINOR}'},
        'query': query, 'context': context, 'status': status, 'message': messages[status],
        'results': [_result(entry, context) for entry in listed]})


def _indented(text):
    return '\n'.join('  ' + line if line else '' for line in text.rstrip('\n').split('\n'))


def _notes(result):
    availability = result['availability']
    if availability['state'] == 'available':
        return []
    label = 'Proposal' if availability['state'] == 'proposal' else 'Unavailable here'
    lines = [f'{label}: {availability["message"]}']
    if availability['alternatives']:
        lines.append('Instead: ' + ', '.join(f'python -m englishscript help {ident}' for ident in availability['alternatives']))
    return lines


def _render_commands(result):
    lines = []
    for item in result['commands']:
        lines.append(f'{item["purpose"]}:\n  {item["command"]}')
        if item.get('note'):
            lines.append(f'  {item["note"]}')
    return lines


def render_one(result):
    lines = [f'{result["title"]}', result['summary'], *_notes(result)]
    if 'source' in result:
        lines += ['', 'Syntax fragment, not run:' if result['kind'] == 'fragment' else 'Example:', _indented(result['source'])]
        if result['output'] is not None:
            lines += ['', 'It prints:', _indented(result['output'])]
        lines += ['', f'Limits: {result["limits"]}']
    lines += _render_commands(result)
    if result['reference']:
        lines.append(f'Reference: section {result["section"]}, {result["reference"]}')
    return '\n'.join(lines)


def render(report):
    results = report['results']
    if report['status'] == 'found' and (len(results) == 1 or results[0]['id'].partition(':')[2] == report['query'].casefold()
                                        or results[0]['id'] == report['query'].casefold()):
        lines = [render_one(results[0])]
        results = results[1:]
        if not results:
            return lines[0]
        lines += ['', 'See also']
    else:
        lines = [report['message'] or report['query'].strip().rstrip('?.').capitalize()]
    width = max((len(result['id']) for result in results), default=0) + 2
    for result in results:
        shown = result['title'] if result['kind'] == 'rule' else result['summary']
        lines.append(f'  {result["id"]:<{width}}{shown}')
        lines += [' ' * (width + 2) + note for note in _notes(result)]
        if result['kind'] == 'command' and report['query'].strip():
            lines += [' ' * (width + 2) + item['command'] for item in result['commands']]
            lines += [' ' * (width + 2) + item['note'] for item in result['commands'] if item.get('note')]
    if results:
        lines += ['', f'Open one with its name, such as: python -m englishscript help {results[0]["id"]}']
    return '\n'.join(lines)


def main(argv):
    parser = argparse.ArgumentParser(
        prog='python -m englishscript help',
        description='Find a checked example or the right command by saying what you want to do. Offline; runs nothing.')
    parser.add_argument('query', nargs='*', help='a task in your own words, or the name of a result')
    parser.add_argument('--in', dest='path', metavar='PATH', help='fit the commands to this file or project')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--source', action='store_true', help='print only the example\'s program')
    parser.add_argument('--all', action='store_true', help='list every flag and command')
    args = parser.parse_args(argv)
    if args.all:
        if args.query or args.path or args.json or args.source:
            parser.error("--all doesn't go with anything else")
        from .__main__ import program_parser
        print(_command_line.full_help(program_parser()))
        return 0
    try:
        report = search(' '.join(args.query), args.path)
    except (HelpError, OSError) as error:
        print(f"I couldn't look that up. {error}", file=sys.stderr)
        return 1
    if args.source:
        entry = BY_ID.get(' '.join(args.query).casefold())
        if entry is None or 'source' not in entry:
            print('Name one example with --source, such as: python -m englishscript help imagine --source', file=sys.stderr)
            return 1
        print(entry['source'], end='')
        return 0
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else render(report))
    return 0 if report['results'] else 1
