from ._starter import BUDGET_VERB, HEADER

DESK = 'An account has a balance (USD).\nThere is an account called Atlas whose balance is $40.\n'

ORDERS = '''An order has a price (USD) and a refund (USD).
An order can be late.
There is an order called Lamp whose price is $9 and whose refund is $0.
There is an order called Desk whose price is $50 and whose refund is $0.
Now Lamp is late.
'''


def example(ident, title, summary, source, output, *phrases, run='run', section, limits, rules=(), since=None,
            alternatives=(), kind='example'):
    return {'id': ident, 'kind': kind, 'title': title, 'summary': summary, 'source': f'{HEADER}\n{source}',
            'output': output, 'phrases': (title, *phrases), 'run': run, 'section': section, 'limits': limits,
            'rules': rules, 'since': since, 'alternatives': alternatives}


EXAMPLES = (
    example(
        'imagine', 'Imagine', 'Return a hypothetical value from a private copy. Nothing real changes.',
        DESK + '''
Imagine preview (USD):
  Add $9 to Atlas's balance.
  The answer is Atlas's balance.
Say "After a refund: {preview}. Still: {Atlas's balance}.".
''',
        'After a refund: $49. Still: $40.\n',
        'try a change without saving it', 'try a refund without changing the account', 'simulate on a private copy',
        'private simulation', 'what would happen if', 'preview the effect of an action', 'dry run', 'hypothetical result',
        section='18.8', limits='The answer is marked as imagined, so it cannot be stored in the real account. '
                             'Messages and files are refused inside the block.'),
    example(
        'futures', 'Weigh likely outcomes',
        'State what a choice costs, what may follow and how likely, and read what it is expected to contribute.',
        '''Imagine granting the upgrade over 90 days:
  Spend $8 today.
  Within 7 days, each contact costs $5.
  Within 90 days, a return contributes $50.
  Consider these outcomes:
    70% return without a contact.
    10% return with one contact.
    10% have one contact without a return.
    10% have neither.
  Call the forecast express service.
Say the expected contribution of express service.
''',
        '$31\n',
        'compare futures by probability and cost', 'expected cost of a decision', 'weigh likely outcomes',
        'forecast a choice', 'break-even point between two choices', 'expected value of an upgrade',
        section='18.8', limits='The answer holds only if the stated chances do. It is imagined, so acting on it '
                             'takes "Adapt".', alternatives=('imagine',)),
    example(
        'undo', 'Undo', 'Reverse a recorded step that already happened.',
        DESK + '''
Do as a step called "refund":
  Add $9 to Atlas's balance.
Say "Refunded: {Atlas's balance}.".
Undo the step called "refund".
Say "Taken back: {Atlas's balance}.".
''',
        'Refunded: $49.\nTaken back: $40.\n',
        'try a change without saving it', 'take back a change', 'reverse a step', 'roll back an action', 'cancel what was done',
        section='8.6', rules=('undo_step',),
        limits='The change is real until it is undone, and reactions to it run. A message that was sent needs its own '
               '"To compensate for" sentence.'),
    example(
        'example', 'Example', 'Run checks in a fresh test world.',
        'Use structured English.\n' + DESK + '''
To refund an account:
  Add $9 to the account's balance.

Example "One refund adds nine dollars":
  Refund Atlas.
  Expect Atlas's balance to be $49.

Example "Each example starts afresh":
  Expect Atlas's balance to be $40.
''',
        '''Scenario: One refund adds nine dollars:
  Examples:
  line 11: holds: Expect Atlas's balance to be $49.
Scenario: Each example starts afresh:
  Examples:
  line 14: holds: Expect Atlas's balance to be $40.

2 examples: 2 held, 0 did not.
''',
        'try a change without saving it', 'write a test', 'check one case', 'test a verb', 'expected result', 'unit test',
        run='test', section='18.7',
        limits='An example checks the cases it names. It says nothing about other amounts; a promise does.'),
    example(
        'expected', 'Expect words or a failure', 'Check what an example says, and that a sentence is refused.',
        'Use structured English.\n' + DESK + '''
To pay an amount (USD) from an account:
  If the amount is more than the account's balance, fail because "too little money".
  Subtract the amount from the account's balance.
  Say "Paid {the amount}.".

Example "Paying more than there is":
  Pay $41 from Atlas.
  Expect that to fail because "too little money".
  Pay $40 from Atlas.
  Expect what is said to be "Paid $40.".
''',
        '''Scenario: Paying more than there is:
  Examples:
  line 13: holds: Expect that to fail because "too little money".
  line 15: holds: Expect what is said to be "Paid $40.".

2 examples: 2 held, 0 did not.
''',
        'test what is printed', 'check the output', 'expect an error', 'test that something is refused',
        'assert a failure', 'expected message',
        run='test', section='7.4', rules=('expected_failure', 'expected_words'),
        limits='"That" is the one sentence just above. A sentence that breaks a rule of the language is refused before '
               'any example runs.', alternatives=('example',)),
    example(
        'promise', 'Promise', 'Prove that an answer keeps a limit for every input, before the program runs.',
        BUDGET_VERB + '''
Budget $20 and let the limit be the result.
Say the limit.
''',
        'line 3: holds: By the end, the answer is at most $13.\n\n1 held, 0 did not hold, 0 couldn\'t tell.\n',
        'prove a rule', 'proof', 'guarantee a limit in every case', 'make sure an answer never exceeds an amount',
        'always at most a maximum', 'show it is true for all inputs', 'cap spending',
        run='prove', section='15.1',
        limits='A proof covers what the sentence says, not what was meant. "I can\'t tell" is not a pass.'),
    example(
        'retry', 'Try up to 3 times', 'Do something again when it fails, and say what to do when every attempt failed.',
        '''Try up to 3 times:
  Say "Asking the carrier.".
  Fail because "the carrier did not answer".
If that fails:
  Say "Gave up: {the problem}.".
''',
        'Asking the carrier.\nAsking the carrier.\nAsking the carrier.\nGave up: the carrier did not answer.\n',
        'retry a failed request', 'try again when something fails', 'repeat until it works', 'ask again after no answer',
        'attempt several times', 'keep trying after a timeout', 'ask once more', section='18.6', rules=('try',),
        limits='Stored changes are put back before each new attempt. Messages that were already sent are not.'),
    example(
        'conditional-refund', 'Refund on a condition', 'Let a verb refuse, with a reason, when its condition does not hold.',
        ORDERS + '''
To refund an order:
  If the order is not late:
    Fail because "the order arrived on time".
  Set the order's refund to the order's price.

For each order:
  Try:
    Refund the order.
    Say "Refunded {the order's refund}.".
  If that fails:
    Say "No refund: {the problem}.".
''',
        'Refunded $9.\nNo refund: the order arrived on time.\n',
        'conditional refund', 'refund only if late', 'give money back only when the parcel is late',
        'allow an action only when a condition holds', 'refuse with a reason', 'pay back when',
        section='8.5', rules=('fail_form', 'otherwise'),
        limits='The check runs each time the verb is used. It is not a proof that every refund was deserved.'),
    example(
        'rule', 'Rule that always holds', 'Refuse any change that would break a rule about stored values.',
        '''An account has a balance (USD).
An account's balance is never less than $0.
There is an account called Atlas whose balance is $5.

Try:
  Subtract $8 from Atlas's balance.
If that fails:
  Say "Refused. The balance is still {Atlas's balance}.".
''',
        'Refused. The balance is still $5.\n',
        'stop a balance going below zero', 'forbid an invalid value', 'keep a rule about stored data', 'invariant',
        section='4.5', rules=('rule_form', 'rule_reads'),
        limits='A broken rule is a problem while the program runs. Use --prove to look for a case before it runs.'),
    example(
        'recover', 'Recover from a problem', 'Put changes back and go on when part of the work fails.',
        '''A case has a credit (USD).
There is a case called Atlas whose credit is $5.

Try:
  Set Atlas's credit to $20.
  Fail because "the manager said no".
If that fails:
  Say "{the problem}. Credit is still {Atlas's credit}.".
''',
        'the manager said no. Credit is still $5.\n',
        'handle an error', 'catch a failure', 'exception', 'continue after a problem', 'all or nothing change',
        section='8.5', rules=('try', 'fail_form'),
        limits='Changes to stored values are put back. A message or file written inside the block stays.'),
    example(
        'reaction', 'React to a change', 'Do something whenever a thing changes, wherever the change was made.',
        '''A case has a credit (USD).
A case can be closed.
There is a case called Atlas whose credit is $0.

Whenever a case becomes closed:
  Set the case's credit to $5.

Now Atlas is closed.
Say "Closing Atlas gave a credit of {Atlas's credit}.".
''',
        'Closing Atlas gave a credit of $5.\n',
        'do something when a value changes', 'event handler', 'trigger', 'respond when a case closes', 'automatically update',
        section='9.5', rules=('reaction_form',),
        limits='It runs when the case becomes closed, not each time a closed case is touched.'),
    example(
        'total', 'Add up a group', 'Total one value over every thing of a kind.',
        '''A case has a cost (USD).
There is a case called Atlas whose cost is $8.
There is a case called Birch whose cost is $5.

Say "The cases cost {the total cost of all cases}.".
''',
        'The cases cost $13.\n',
        'sum a list', 'total cost', 'add amounts together', 'aggregate values', section='5.5',
        rules=('number_agreement',), limits='Amounts in different currencies are refused until one is converted.'),
    example(
        'model-fallback', 'Ask a model, with a fallback', 'Use a model\'s wording when there is one, and fixed wording when there is not.',
        '''Try:
  Ask the model "Write one polite sentence that says the parcel is late." and let the letter (text) be the reply.
  Say the letter.
If that fails because of no model or a bad reply:
  Say "Your parcel is late. We are sorry.".
''',
        'Your parcel is late. We are sorry.\n',
        'ask an AI', 'use a language model', 'write a letter with a model', 'llm prompt', 'work without a model',
        section='7.8', limits='Without --model nothing is sent anywhere, and the fallback is used. A reply is wording, not a fact.'),
    example(
        'compare', 'Compare amounts in words', 'Choose what to do by comparing two values.',
        '''Let the cost be $13.
If the cost is at most $13:
  Say "Within the cap.".
Otherwise:
  Say "Over the cap.".
''',
        'Within the cap.\n',
        'if a value is less than another', 'compare numbers', 'choose between two actions', 'branch on an amount',
        section='6', rules=('comparison', 'compare_kinds', 'otherwise'),
        limits='Only values of the same kind can be compared.'),
    example(
        'math-symbols', 'Compare with math symbols', 'Write a comparison with a symbol such as ≤.',
        '''Let the cost be $13.
If the cost ≤ $13:
  Say "Within the cap.".
''',
        'Within the cap.\n',
        'use mathematical notation', 'less than or equal sign', 'unicode math', section='5.3', since='1.25',
        alternatives=('compare',), limits='Every symbol has a form in words that older headers accept.'),
    example(
        'web-page', 'Read a web page', 'Ask one web address for its text.',
        '''Use the web library.
Ask the web for "https://example.com" and let the page (text) be the reply.
Say the page.
''',
        None, 'fetch a url', 'http request', 'download from the internet', 'call an api',
        section='9.4', kind='fragment',
        limits='This is checked for syntax only. The web stays closed unless you add --web example.com to the command, '
               'and a project with "Deny network access." refuses it.'),
)


def command(ident, title, summary, file, project, *phrases, file_note=None, project_note=None):
    return {'id': f'command:{ident}', 'kind': 'command', 'title': title, 'summary': summary, 'file': file,
            'project': project, 'phrases': (title, *phrases), 'file_note': file_note, 'project_note': project_note}


COMMANDS = (
    command('test', 'Run tests', 'Check every example and say which ones hold.', '{file} --test', 'test {project}',
            'run the tests', 'check my examples', 'which examples fail',
            file_note='--test checks the examples written in this one file. It says nothing else, asks nothing and writes no '
                      'file. No model is connected.',
            project_note='The test program named in project.english is used, or the main program when none is named.'),
    command('run', 'Run a program', 'Carry out a program.', '{file}', 'run {project}', 'start my program', 'execute a file',
            'launch the application'),
    command('check', 'Check without running', 'Read every sentence and report the first problem.', '{file} --check',
            'check {project}', 'compile only', 'validate syntax', 'does it compile'),
    command('prove', 'Prove the promises', 'Check every promise and rule for all cases.', '{file} --prove', 'prove {project}',
            'run the proofs', 'verify promises', 'prove a rule'),
    command('lint', 'List every problem', 'Show all problems, with advice and warnings.', '{file} --lint', 'lint {project}',
            'find mistakes', 'show warnings', 'get suggestions'),
    command('explain', 'See how sentences were read', 'Print the meaning chosen for each sentence.', '{file} --explain', None,
            'how was my sentence read', 'explain what a line means', 'show the parse'),
    command('outline', 'List what a program contains', 'Print files, sections, imports and actions as JSON.',
            '{file} --outline', 'outline {project}', 'program structure', 'show the chapters'),
    command('describe', 'Describe what a program can do', 'Print its actions and effects without running it.',
            '{file} --describe', 'describe {project}', 'document the interface', 'what can a customer do'),
    command('questions', 'Find missing requirements', 'List cases the program leaves open.', '{file} --questions',
            'questions {project}', 'what did I forget', 'unanswered design questions'),
    command('doctor', 'Find out which compiler and project are in use', 'Show the compiler, entry, chapters, locks and limits.',
            'doctor {file}', 'doctor {project}', 'wrong version', 'diagnose my setup', 'why does it fail in my editor',
            'which compiler is running'),
    command('extract', 'Move calculations into a verb', 'Preview a new verb made from sentences you choose. It is refused unless '
            'the result is proved the same.', 'extract {file} FIRST-LAST', None, 'extract a verb', 'extract a function',
            'refactor repeated calculations', 'split a long verb',
            file_note='FIRST-LAST are the line numbers of the sentences, such as 5-6. Nothing is written until you add --write.'),
)

PROPOSALS = ()

SYNONYMS = (
    ('try', 'attempt', 'test out', 'experiment'),
    ('save', 'keep', 'store', 'commit', 'persist'),
    ('change', 'edit', 'modify', 'update', 'alter', 'affect'),
    ('simulate', 'simulation', 'pretend', 'rehearse', 'sandbox', 'hypothetical', 'hypothetically'),
    ('prove', 'proof', 'verify', 'guarantee', 'ensure', 'certify'),
    ('again', 'retry', 'retries', 'reattempt'),
    ('fail', 'failure', 'error', 'break', 'broken', 'exception', 'timeout', 'crash'),
    ('refund', 'reimburse', 'repay'),
    ('money', 'cash', 'amount', 'funds'),
    ('maximum', 'max', 'limit', 'cap', 'ceiling', 'exceed', 'exceeds', 'bound'),
    ('run', 'execute', 'launch', 'start'),
    ('test', 'tests', 'testing', 'spec'),
    ('undo', 'reverse', 'revert', 'rollback'),
    ('if', 'when', 'unless', 'condition', 'conditional', 'conditionally', 'provided'),
    ('model', 'ai', 'llm', 'gpt', 'claude', 'chatbot'),
    ('sum', 'total', 'aggregate'),
    ('web', 'internet', 'http', 'url', 'online'),
    ('every', 'all', 'always', 'any'),
    ('account', 'balance'),
    ('parcel', 'order', 'delivery', 'package', 'shipment'),
)
