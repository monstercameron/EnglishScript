import unittest

from engine import Rejected, evaluate, initial


class BookingsTests(unittest.TestCase):
    def setUp(self):
        self.data = initial()
        self.data['rooms'] = {
            '101': dict(id='101', category='king', capacity=2, rate=180, minutes=45, accessible=False, condition='ready', revision=1),
            '105': dict(id='105', category='king', capacity=2, rate=180, minutes=45, accessible=True, condition='ready', revision=1),
        }
        for name in ('stays', 'postings', 'extras', 'booking_attempts', 'returns'):
            self.data[name] = {}

    def run_action(self, action, fields, *, now=600, fresh='booking1', actor='guest1', role='hotel guest'):
        return evaluate('bookings', action, self.data, actor=actor, role=role, now=now, fresh=fresh, fields=fields)

    def quote(self, **changes):
        fields = dict(arrival=2, departure=4, party=2, category='king', accessible='no', parking='no')
        fields.update(changes)
        return self.run_action('quote', fields)

    def confirm(self, payment='success', reference='attempt1', now=601, actor='guest1'):
        return self.run_action('confirm', dict(stay='booking1', payment_reference=reference, payment=payment, accepted='yes'), now=now, actor=actor)

    def test_parking_credit_reduces_balance_before_it_creates_a_refund(self):
        self.quote(parking="yes")
        self.confirm()

        def desk(lane, action, **fields):
            return evaluate(lane, action, self.data, actor="host1", role="desk host", fields=fields)

        def bill():
            return desk("accounts", "bill", stay="booking1")[0]

        first, second = self.data["extras"]
        self.assertEqual((bill()["charges"], bill()["unposted"], bill()["balance"]), (42, 407.20, 269.20))
        desk("services", "cancel", extra=first)
        self.assertEqual(bill()["balance"], 248.20)
        self.assertFalse(self.data["returns"])
        desk("accounts", "payment", stay="booking1", amount=248.20)
        desk("services", "cancel", extra=second)
        self.assertEqual(bill()["balance"], -21)
        self.assertEqual([r["amount"] for r in self.data["returns"].values()], [21])

    def test_cancellation_at_six_and_one_minute_later(self):
        for minute, expected in [(2520, [180]), (2521, [])]:
            with self.subTest(minute=minute):
                self.setUp()
                self.quote()
                self.confirm()
                evaluate("cancellations", "cancel", self.data, actor="guest1", role="hotel guest",
                         now=minute, fields={"stay": "booking1"})
                self.assertEqual([r["amount"] for r in self.data["returns"].values()], expected)

    def test_quote_confirm_and_parking(self):
        result = self.quote(parking='yes')
        self.assertEqual(self.data['stays']['booking1']['room'], '101')
        self.assertEqual(self.data['stays']['booking1']['expires'], 615)
        self.assertEqual(result[0]['total'], 449.20)
        self.assertEqual(len(self.data['extras']), 2)
        self.confirm()
        self.assertEqual(self.data['stays']['booking1']['status'], 'confirmed')
        self.assertEqual(self.data['postings']['booking1-deposit']['amount'], 180)
        self.assertTrue(all(e['status'] == 'reserved' for e in self.data['extras'].values()))
        self.assertEqual(len(self.data['postings']), 3)
        self.confirm()
        self.assertEqual(len(self.data['postings']), 3)

    def test_overlap_and_accessibility(self):
        self.quote(accessible='yes')
        self.assertEqual(self.data['stays']['booking1']['room'], '105')
        with self.assertRaises(Rejected):
            self.run_action('quote', dict(arrival=3, departure=5, party=2, category='king', accessible='yes'), fresh='booking2')
        result = self.run_action('quote', dict(arrival=4, departure=5, party=2, category='king', accessible='yes'), fresh='booking2')
        self.assertEqual(self.data['stays']['booking2']['room'], '105')

    def test_unknown_blocks_new_attempt_and_can_resolve(self):
        self.quote()
        self.confirm('unknown')
        with self.assertRaises(Rejected):
            self.confirm('success', 'attempt2')
        self.confirm('success')
        self.assertEqual(self.data['stays']['booking1']['status'], 'confirmed')

    def test_failure_and_expired_payment(self):
        self.quote()
        self.confirm('failed')
        self.assertEqual(self.data['stays']['booking1']['expires'], 615)
        self.confirm('success', 'attempt2', now=615)
        self.assertEqual(self.data['stays']['booking1']['status'], 'expired')
        self.assertEqual(self.data['returns']['booking1-late-return']['amount'], 180)
        self.assertEqual(self.data['returns']['booking1-late-return']['status'], 'requested')

    def test_other_guest_cannot_confirm(self):
        self.quote()
        with self.assertRaises(Rejected):
            self.confirm(actor='guest2')
        self.assertEqual(self.data['stays']['booking1']['status'], 'held')
        self.assertFalse(self.data['postings'])

    def test_room_closure_between_quote_and_payment_returns_the_capture(self):
        self.quote()
        self.data["rooms"]["101"]["condition"] = "closed"
        result = self.confirm()
        self.assertEqual(result[0]["status"], "expired")
        refund = self.data["returns"]["booking1-late-return"]
        self.assertEqual((refund["amount"], refund["reason"]), (180, "The room is no longer available."))
        self.assertNotIn("letters", self.data)

    def test_incomplete_payment_cannot_issue_receipts(self):
        self.quote()
        self.confirm(payment="unknown")
        self.assertNotIn("letters", self.data)
        self.confirm()
        self.confirm()
        self.assertEqual(len(self.data["letters"]), 2)
