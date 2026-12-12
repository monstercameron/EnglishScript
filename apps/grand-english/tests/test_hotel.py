import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

from demo import Client, friday, running
from engine import ROOT, Rejected, evaluate, initial
from englishscript import prove_source


class HotelTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.folder = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.server = self.stack.enter_context(running(self.folder))
        self.guest, self.host, self.owner = [Client(self.server, actor) for actor in ("guest1","host1","manager1")]

    def test_full_shift(self):
        friday(self.server, lambda text: None)

    def test_failed_inspection(self):
        friday(self.server, lambda text: None, rework=True)

    def test_repair_does_not_expose_guests_or_skip_inspection(self):
        tech = Client(self.server, "maintenance1")
        replies = tech.act("roomwork.close_room", room="104", reason="leaking tap")["results"]
        self.assertEqual(len(replies), 1)
        repair = replies[0]
        self.assertEqual(set(repair), {"id", "room", "owner", "reason", "status"})
        self.assertEqual(repair["status"], "open")
        self.assertTrue(any(r["room"] == "104" for r in self.host.get("/alerts")["results"]))
        self.assertEqual(tech.act("roomwork.sign_repair", repair=repair["id"])["results"][0]["status"], "signed")
        tech.act("roomwork.sign_repair", repair=repair["id"], expected=409)
        rooms = self.host.get("/rooms")["results"]
        self.assertEqual(next(r["condition"] for r in rooms if r["id"] == "104"), "dirty")

    def test_budget_policy_at_margin_boundaries(self):
        for sales, cost, decision in [(0, 100, "recovery review"), (10000, 9376, "pause optional"),
                                      (10000, 9375, "hold distributions"), (10000, 9000, "continue budget")]:
            month = f"case-{cost}"
            for kind, value in [("revenue", sales), ("expense", cost)]:
                self.owner.act("finance.record", month=month, category=kind, kind=kind,
                               budget=value, actual=value, status="confirmed")
            statement = self.owner.get("/months/" + month)["results"][-1]
            self.assertTrue(statement["policy"].startswith(decision), statement)

    def test_private_stays_and_control_access(self):
        visitor = Client(self.server)
        visitor.get("/stays", 401)
        result = visitor.get("/availability?arrival=3&departure=4&category=king&party=2")["results"]
        self.assertEqual(result, [{"category":"king","count":3,"rate":180}])
        self.assertEqual(self.guest.get("/stays/rose")["results"], [])
        self.guest.get("/bills/rose",409)
        self.guest.get("/payroll",403)
        self.guest.act("treasury.commit",expected=403)
        self.guest.act("activity.message", stay="eden", body="Please call the desk.")
        self.assertEqual(Client(self.server,"guest2").get("/inbox")["results"],[])
        self.assertEqual(len(self.host.get("/inbox")["results"]),1)
        self.owner.act("control.restore",actor="guest1",expected=409)
        self.owner.act("control.revoke",actor="guest1")
        self.guest.get("/stays",401)
        self.owner.act("control.revoke",actor="guest1",expected=409)
        self.owner.act("control.restore",actor="guest1")
        self.guest.get("/stays",401)
        self.assertEqual(len(Client(self.server,"guest1").get("/stays")["results"]),1)

    def test_forged_session_and_duplicate_commands(self):
        secret = self.guest.csrf
        self.guest.csrf = "forged"
        self.guest.post("/stays/eden/requests",checkout=810,expected=403)
        self.guest.csrf = secret
        url = "/stays/eden/requests"
        original = self.guest.post(url,key="r",checkout=810)
        self.assertEqual(original,self.guest.post(url,key="r",checkout=810))
        self.guest.post(url,key="r",checkout=840,expected=409)
        audit = self.owner.get("/decisions/"+original["request"])["results"][0]
        self.assertEqual(audit["effects"], ["requests"])
        self.guest.post("/session/logout")
        self.guest.get("/stays",401)

    def test_last_accessible_room_race_and_expired_capture(self):
        options = dict(arrival=3,departure=5,category="king",party=2,accessible=True,parking=True)
        def book(name):
            client = Client(self.server,name)
            try:
                return client.post("/quotes",**options)["results"][0],client
            except AssertionError as err:
                self.assertEqual(err.args[0][3],409)
                self.assertIn("compatible",err.args[0][4]["error"])
                return None
        with ThreadPoolExecutor(2) as pool:
            wins = [r for r in pool.map(book,["guest1","guest2"]) if r]
        self.assertEqual(len(wins),1)
        quote, client = wins[0]
        self.assertEqual((quote["total"],quote["balance"]),(449.20,269.20))
        self.owner.post("/clock", minute=615)
        path = "/quotes/"+quote["id"]+"/confirm"
        client.post(path, accepted=True,payment_reference="ref",payment="success")
        client.post(path, accepted=True,payment_reference="ref2",payment="success",expected=409)
        refunds = client.get("/stays/"+quote["id"]+"/refunds")["results"]
        self.assertEqual([r["amount"] for r in refunds],[180])

    def test_restart_between_acceptance_and_delivery(self):
        ticket = self.guest.post("/stays/eden/requests",checkout=810)["results"][0]
        offer = self.host.post("/requests/"+ticket["id"]+"/offers",cleaner="keeper1",inspector="keeper2")["results"][0]
        path = "/offers/"+offer["id"]+"/accept"
        original = self.guest.post(path,version=1,key="same")
        self.assertEqual(self.guest.get("/receipts")["results"],[])
        with running(self.folder) as restarted:
            self.guest.server = restarted
            self.owner.server = restarted
            self.assertEqual(original,self.guest.post(path,version=1,key="same"))
            for _ in range(2):
                self.owner.post("/clock",minute=600)
            self.assertEqual(len(self.guest.get("/receipts")["results"]),1)

    def test_disputes_share_one_payment_limit(self):
        def dispute(client, step, expected=200, **fields):
            return client.act("accounts.dispute", stay="eden", step=step, expected=expected, **fields)

        payment = dict(payment="eden-deposit", evidence="duplicate capture")
        first = dispute(self.guest, "open", amount=125, **payment)["results"][0]
        dispute(self.guest, "open", 409, amount=55.01, **payment)
        second = dispute(self.guest, "open", amount=55, **payment)["results"][0]
        dispute(self.guest, "settle", 409, dispute=first["id"], reason="confirmed")
        dispute(self.owner, "settle", dispute=first["id"], reason="confirmed")
        dispute(self.owner, "settle", 409, dispute=first["id"], reason="duplicate")
        dispute(self.owner, "reject", dispute=second["id"], reason="not duplicated")
        dispute(self.guest, "open", 409, amount=55.01, **payment)
        dispute(self.guest, "open", amount=55, **payment)
        self.assertEqual(self.guest.get("/bills/eden")["results"][0]["refunds"], 125)

    def test_refund_retry_and_overpayment(self):
        self.owner.post("/bookings/rose/cancel",waive=True)
        request = self.host.get("/stays/rose/refunds")["results"][0]
        path = "/stays/rose/refunds/"+request["id"]
        self.host.post(path,step="settle",expected=409)
        for step, state in [("approve","pending"),("failure","failed"),("retry","pending"),("settle","settled")]:
            self.assertEqual(self.host.post(path,step=step)["results"][0]["status"],state)
        self.host.post(path,step="settle",expected=409)
        summary = self.host.get("/bills/rose")["results"][0]
        self.assertEqual((summary["refunds"],summary["balance"]),(180,0))

    def test_qualified_relief_and_desk_must_move_together(self):
        ticket = self.guest.post("/stays/eden/requests",checkout=840)["results"][0]
        offer = self.host.post("/requests/"+ticket["id"]+"/offers",checkout=810,cleaner="keeper1",inspector="keeper2")["results"][0]
        self.guest.post("/offers/"+offer["id"]+"/accept",version=1)
        self.owner.post("/clock",minute=805)
        duty = dict(task=offer["id"]+"-inspect",host="host1")
        before = self.host.act("rota.overview")["results"]
        self.owner.act("rota.cover",**duty,available=False,expected=409)
        self.assertEqual(before,self.host.act("rota.overview")["results"])
        self.owner.act("rota.cover",**duty,available=True)
        self.assertEqual(self.host.get("/my-tasks")["results"][0]["owner"],"host1")

    def test_payroll_protects_earned_overtime(self):
        self.assertEqual(self.owner.get("/payroll")["results"][-1]["cost"],24500)
        self.owner.act("payroll.hours",staff="host1",week=1,hours=42)
        slip = self.host.act("payroll.payslip")["results"][0]
        self.assertEqual((slip["gross"],slip["breach"]),(2934,True))
        self.owner.act("payroll.pay",expected=409)
        self.owner.act("payroll.review")
        self.owner.act("payroll.approve",expected=403)
        Client(self.server,"reviewer1").act("payroll.approve")
        self.owner.act("payroll.pay")
        self.owner.act("payroll.pay",expected=409)

    def test_cash_shock_isolated_in_copy(self):
        other = self.owner.post("/runs")["results"][0]["run"]
        fork = Client(self.server,"manager1",run=other)
        fork.act("treasury.delay",source="card-settlement",day=9)
        forecast = fork.get("/cash")["results"][0]
        self.assertEqual((forecast["low"],forecast["shortfall"]),(5500,4500))
        self.assertEqual(self.owner.get("/cash")["results"][0]["low"],10500)
        month = self.owner.act("finance.close",month="sample")["results"][-1]
        self.assertEqual((month["profit"],month["available"]),(3400,22400))
        self.assertEqual(self.owner.act("treasury.reserve",month="sample")["results"][0]["missed"],500)
        self.owner.act("treasury.reserve",month="sample",expected=409)

    def test_purchase_dispute_and_ceiling(self):
        fields = dict(job="repair",supplier="plumber",scope="repair drain",evidence="written",selection="price",
                      total=350,due=3,budget=True)
        order = self.owner.act("procurement.propose",**fields)["results"][0]["id"]
        self.owner.act("procurement.authorize",purchase=order)
        self.assertEqual(self.owner.get("/cash")["results"][0]["low"],10150)
        fields["job"] = "linen"
        other = self.owner.act("procurement.propose",**fields)["results"][0]["id"]
        self.owner.act("procurement.authorize",purchase=other,expected=409)
        self.assertEqual(self.owner.get("/cash")["results"][0]["low"],10150)
        bill = self.owner.act("procurement.invoice",purchase=order,invoice="pl1",amount=410,contact=2,evidence="signed")["results"][0]
        self.assertEqual(bill["disputed"],60)
        self.owner.post("/clock",minute=4320)
        self.owner.act("procurement.pay",bill=bill["id"],day=3)
        self.owner.act("procurement.pay",bill=bill["id"],day=3,expected=409)
        self.owner.act("procurement.credit",bill=bill["id"],amount=60,evidence="credit")

    def test_money_input_and_probabilities(self):
        self.host.act("accounts.payment",stay="eden",amount="0.005",expected=422)
        self.host.act("accounts.payment",stay="eden",amount=23.60)
        self.assertEqual(self.guest.get("/bills/eden")["results"][0]["balance"],0)
        first = self.host.get("/compare")["results"][0]
        self.assertEqual((first["direct"],first["partner"],first["preferred"]),(162.31,158,"partner"))
        self.assertEqual(self.host.get("/compare?direct=95&partner=80")["results"][0]["preferred"],"direct")

    def test_waiting_in_order_without_double_holds(self):
        for name in ("guest3","guest4"):
            self.host.act("waiting.record",guest=name,category="king",party=2,accessible=True,arrival=3,departure=4)
        for _ in range(2):
            self.host.act("waiting.reconnect")
        tickets = self.host.act("waiting.overview")["results"]
        self.assertEqual([r["status"] for r in tickets],["held","waitlisted"])

    def test_breakfast_shortage(self):
        data = initial()
        data["postings"] = {}
        stays = [data["stays"]["stay" + room] for room in ("101","102","201","106","204","205")]
        for visit in stays:
            visit.update(status="present",arrival=0,departure=2)
        data["stays"] = {visit["id"]:visit for visit in stays}
        for index, visit in enumerate(stays * 2):
            def run(lane, action, **fields):
                return evaluate(lane, action, data, actor="manager1", role="hotel manager",
                                now=600, fields=fields)[0]
            if index < len(stays):
                two_nights = 2 * (round(visit["rate"] * 1.12, 2) + 2)
                run("accounts","payment",stay=visit["id"],amount=round(two_nights, 2))
            order = run("services","reserve",stay=visit["id"],kind="breakfast",day=1,
                        restricted=index==11,compatible=index in (7,8,9),consent=index in (7,8))
            run("services","commit",extra=order["id"])
            run("accounts","payment",stay=visit["id"],amount=15.75)
        def reconcile():
            return evaluate("breakfast","reconcile",data,actor="manager1",role="hotel manager",
                            now=1980,fields=dict(day=1,baskets=8,replacements=2,supplier_approved=True))
        outcome = reconcile()
        self.assertEqual(outcome[-2]["position"],1)
        report = outcome[-1]
        self.assertEqual((report["delivered"],report["credited"],report["bakery"],report["backup"],report["revenue"]),
                         (10,31.50,64,24,150))
        self.assertEqual(sum(item["amount"] for item in data["returns"].values()),31.50)
        with self.assertRaises(Rejected):
            reconcile()

    def test_revision_rechecks_inventory_and_preserves_original(self):
        guest = Client(self.server,"guest2")
        guest.post("/stays/rose/revisions",arrival=0,departure=3,party=2,room="106",expected=409)
        extension = guest.post("/stays/rose/revisions",arrival=0,departure=3,party=2)["results"][0]
        self.assertEqual(extension["difference"],203.60)
        other = self.guest.post("/quotes",arrival=2,departure=3,party=1,category="king",accessible=True)
        path = "/revisions/"+extension["id"]+"/accept"
        guest.post(path,accepted=True,expected=409)
        self.assertEqual(guest.get("/stays/rose")["results"][0]["departure"],2)
        self.assertEqual(other["results"][0]["deposit"],180)
        self.owner.post("/clock",minute=615)
        guest.post(path,accepted=True,expected=409)
        replacement = guest.post("/stays/rose/revisions",arrival=0,departure=3,party=2)["results"][0]
        guest.post("/revisions/"+replacement["id"]+"/accept",accepted=True)
        self.assertEqual(guest.get("/stays/rose")["results"][0]["departure"],3)

    def test_delegated_access_expires_and_keys_do_not_duplicate(self):
        self.guest.act("stays.delegate",stay="eden",guest="guest2",expires=610)
        second = Client(self.server,"guest2")
        self.assertEqual(len(second.get("/stays/eden")["results"]),1)
        second.get("/bills/eden",expected=409)
        self.host.act("stays.issue-key",stay="eden",guest="guest2",expected=409)
        first = self.host.act("stays.issue-key",stay="eden",guest="guest1")
        self.host.act("stays.issue-key",stay="eden",guest="guest1",expected=409)
        replacement = self.host.act("stays.replace-key",stay="eden",guest="guest1")
        self.assertNotEqual(first["results"][0]["id"],replacement["results"][0]["id"])
        self.owner.post("/clock",minute=610)
        self.assertEqual(second.get("/stays/eden")["results"],[])

    def test_withdrawal_reverses_fee_once(self):
        ticket = self.guest.post("/stays/eden/requests",checkout=840)["results"][0]
        path = "/requests/"+ticket["id"]+"/offers"
        proposal = dict(cleaner="keeper1",inspector="keeper2",checkout=810)
        offer = self.host.post(path,**proposal)["results"][0]
        self.host.post(path,**proposal,expected=409)
        path = "/offers/"+offer["id"]
        self.guest.post(path+"/accept",version=1)
        self.guest.post(path+"/withdraw",reason="change",expected=409)
        self.host.post(path+"/withdraw",reason="Room needed for repairs")
        self.host.post(path+"/withdraw",reason="Duplicate",expected=409)
        self.assertEqual(self.guest.get("/bills/eden")["results"][0]["balance"],23.60)

    def test_wedding_and_late_agreement(self):
        data = initial()
        data["stays"] = {}
        data["postings"] = {}
        store = self.server.hotel.store
        with store.transaction() as query:
            store.create(query,"wedding",600,data)
        for client in (self.guest,self.host,self.owner):
            client.run = "wedding"
        order = dict(quantity=3,category="king",party=2,arrival=3,departure=4)
        group = self.guest.post("/groups",**order)["results"][0]["id"]
        self.guest.post("/groups/"+group+"/confirm",accepted=True)
        self.owner.post("/clock",minute=5220)
        for index in (1,2):
            self.host.post(f"/stays/{group}-{index}/checkin",guest="guest1")
        other = self.owner.post("/runs")["results"][0]["run"]
        path = "/groups/"+group+"/bill"
        self.owner.post("/clock",minute=5880)
        self.assertEqual(self.owner.get("/day?day=3")["results"][0]["pending"],1)
        self.owner.post("/clock",minute=6120)
        statement = self.guest.get(path)["results"][0]
        self.assertEqual((statement["paid"],statement["balance"]),(540,47.20))
        for client in (self.guest,self.host,self.owner):
            client.run = other
        self.host.act("night.arrange",stay=group+"-3",deadline=6180)
        self.owner.post("/clock",minute=6140)
        self.host.post(f"/stays/{group}-3/checkin",guest="guest1")
        self.owner.post("/clock",minute=6140)
        self.assertEqual(self.guest.get(path)["results"][0]["balance"],70.80)


class Rules(unittest.TestCase):
    def test_closed_authority(self):
        for operation, role, status in (("payroll approve", "hotel manager", "active"),
                                        ("payroll approve", "independent reviewer", "suspended"),
                                        ("payroll review", "unknown", "active"),
                                        ("payrol review", "hotel manager", "active")):
            with self.subTest(operation=operation, role=role), self.assertRaises(Rejected):
                evaluate("access",operation,{},actor="account",role=role,status=status)
        evaluate("access","payroll approve",{},actor="reviewer1",role="independent reviewer")

    def test_promises(self):
        results, _, _ = prove_source((ROOT/"rules/limits.english").read_text())
        self.assertEqual(len(results),11)
        self.assertTrue(all(row.status=="holds" for row in results))

    def test_bad_room_allocation(self):
        data = initial()
        data["stays"]["rose"]["accessible"] = True
        data["stays"]["rose"]["room"] = "106"
        with self.assertRaises(Rejected):
            evaluate("integrity","check",data,actor="manager1",role="manager")
