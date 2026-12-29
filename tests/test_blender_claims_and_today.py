import unittest

from englishscript import EnglishError, compile_source

VOUCHER = '''A voucher has a holder (text).
A customer has a nickname (text), a historical credit (money).
There is a customer called Ann whose nickname is "Al" and whose credit is $0.
There is a voucher called Gift whose holder is "none".
A voucher's holder may never depend on the customer's nickname.
'''


def said(source):
    out = []
    compile_source('Use structured English.\n' + source).run(out=out.append, simulated=True, seed=1)
    return out


class AClaimBesideTheCalendar(unittest.TestCase):
    def test_a_dated_change_of_something_else_leaves_it_holding(self):
        self.assertEqual(said(VOUCHER + '''Set Ann's credit to $7, effective on the date "2025-01-01".
Set Gift's holder to "paid".
Say Gift's holder.
'''), ['paid'])

    def test_a_dated_value_does_not_hinder_a_claim_about_a_verbs_answer(self):
        self.assertEqual(said('''A customer has a historical credit (money) and a nickname (text).
There is a customer called Ann whose credit is $0 and whose nickname is "Al".
Set Ann's credit to $7, effective on the date "2025-01-01".
To price a customer, giving (money):
  Changing only the customer's nickname may never change the answer.
  The answer is the customer's credit.
Price Ann and let p be the result.
Say p.
'''), ['$7'])

    def test_today_is_no_dependency_where_nothing_moves_the_clock(self):
        self.assertEqual(said(VOUCHER + '''Let d be today.
Set Gift's holder to "{d}".
Say "ok".
'''), ['ok'])

    def test_it_is_still_one_where_what_is_claimed_decides_the_clock(self):
        for body in ('''If Ann's nickname is "Al":
  Wait for 2 days.
Set Gift's holder to "{today}".
''', '''Using the fixed date Ann's nickname as the clock:
  Set Gift's holder to "{today}".
'''):
            with self.assertRaises(EnglishError, msg=body) as refused:
                said(VOUCHER + body)
            self.assertIn('may never depend on', str(refused.exception))


if __name__ == '__main__':
    unittest.main()
