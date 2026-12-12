import unittest

from englishscript import compile_source


def tool_budget_source(nested=False):
    ask = (
        'Ask the model "Mark completion" and let status (text) be the reply,\n'
        '  allowing up to 1 call, allowing changes under Alice, to:\n'
        '    Mark completion.\n'
    )
    if nested:
        body = 'Try:\n  Try:\n' + ''.join('    ' + line for line in ask.splitlines(keepends=True))
        body += '  If that fails because of a model budget:\n    Say "inner rollback".\n'
        body += 'If that fails because of a model budget:\n  Say "outer rollback".\n'
    else:
        body = 'Try:\n' + ''.join('  ' + line for line in ask.splitlines(keepends=True))
        body += 'If that fails because of a model budget:\n  Say "rolled back".\n'
    return (
        'A person has a title (text).\n'
        'There is a person called Alice whose title is "Lead".\n'
        'Let notes be 0.\n'
        'To mark completion:\n'
        '  This verb changes only notes.\n'
        '  Add 1 to notes.\n'
        'A person may mark completion.\n'
        + body
        + 'Say notes.\n'
    )


def spending_tool_source(nested=False):
    ask = (
        'Ask the model "Charge through the tool" and let status (text) be the reply,\n'
        '  allowing up to 1 call, allowing changes under Helper, to:\n'
        '    Charge a sum for a failure flag.\n'
    )
    if nested:
        ask = 'Try:\n  Try:\n' + ''.join('    ' + line for line in ask.splitlines(keepends=True))
        ask += '  If that fails:\n    Say "inner failed".\n'
        ask += 'If that fails:\n  Say "outer failed".\n'
    return (
        'A person has a title (text).\n'
        'There is a person called Alice whose title is "Lead".\n'
        'There is a person called Helper whose title is "Assistant".\n'
        'Let attempts be 0.\n'
        'To charge a sum (USD) for a failure flag (yes or no):\n'
        '  This verb spends the sum.\n'
        '  Add 1 to attempts.\n'
        '  If the failure flag is yes:\n'
        '    Fail because "simulated failure".\n'
        'Alice may charge a sum for a failure flag.\n'
        'Authorize Helper on behalf of Alice to charge up to $1 until tomorrow.\n'
        'Acting as Alice:\n'
        + ''.join('  ' + line for line in ask.splitlines(keepends=True))
        +
        '  Acting as Helper:\n'
        '    Try:\n'
        '      Charge $1 for no.\n'
        '    If that fails:\n'
        '      Say "the grant was not restored".\n'
        '    Say "the grant is intact".\n'
        '    Say attempts.\n'
        '    Try:\n'
        '      Charge $1 for no.\n'
        '    If that fails:\n'
        '      Say "the grant is now empty".\n'
    )


class ToolBudgetRollbackTests(unittest.TestCase):
    def test_sync_tool_mutation_rolls_back_when_budget_is_exhausted(self):
        replies = iter([
            {'tool_call': {'name': 'mark completion', 'args': {}}},
            {'tool_call': {'name': 'mark completion', 'args': {}}},
        ])
        output = []
        compile_source(tool_budget_source()).run(out=output.append, model=lambda *args: next(replies))
        self.assertEqual(output, ['rolled back', '0'])

    def test_nested_try_rolls_back_tool_mutation_at_inner_boundary(self):
        replies = iter([
            {'tool_call': {'name': 'mark completion', 'args': {}}},
            {'tool_call': {'name': 'mark completion', 'args': {}}},
        ])
        output = []
        compile_source(tool_budget_source(nested=True)).run(out=output.append, model=lambda *args: next(replies))
        self.assertEqual(output, ['inner rollback', '0'])

    def test_failed_spending_tool_restores_grant_inside_nested_transactions(self):
        replies = iter([
            {'tool_call': {'name': 'charge budget', 'args': {}}},
            'the tool failed safely',
        ])
        output = []
        compile_source(spending_tool_source(nested=True)).run(out=output.append, model=lambda *args: next(replies))
        self.assertEqual(output, ['the grant is intact', '1', 'the grant is now empty'])


class AsyncToolBudgetRollbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_async_tool_mutation_rolls_back_when_budget_is_exhausted(self):
        replies = iter([
            {'tool_call': {'name': 'mark completion', 'args': {}}},
            {'tool_call': {'name': 'mark completion', 'args': {}}},
        ])

        def model(*args):
            return next(replies)

        output = []
        await compile_source(tool_budget_source()).run_async(out=output.append, model=model)
        self.assertEqual(output, ['rolled back', '0'])

    async def test_async_run_restores_grant_after_failed_spending_tool(self):
        replies = iter([
            {'tool_call': {'name': 'charge budget', 'args': {}}},
            'the tool failed safely',
        ])

        def model(*args):
            return next(replies)

        output = []
        await compile_source(spending_tool_source()).run_async(out=output.append, model=model)
        self.assertEqual(output, ['the grant is intact', '1', 'the grant is now empty'])


if __name__ == '__main__':
    unittest.main()
