"""Exercise the public HTTP API in a disposable hotel."""
import json
import os
import tempfile
import threading
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from uuid import uuid4

from serve import build


class Client:
    def __init__(self, server, actor=None, run="main"):
        self.server = server
        self.cookie = self.csrf = ""
        self.run = run
        if actor:
            self.post("/session/challenge", actor=actor)
            code = (server.hotel.inbox / actor).read_text()
            self.csrf = self.post("/session/verify", actor=actor, code=code)["csrf"]

    def send(self, method, path, data=None, key=None, expected=200):
        client = HTTPConnection("127.0.0.1", self.server.server_port, timeout=30)
        try:
            headers = {"Cookie":self.cookie, "X-CSRF-Token":self.csrf, "X-Run":self.run,
                       "Idempotency-Key":key or uuid4().hex,"Content-Type":"application/json"}
            client.request(method, "/api/v1"+path, json.dumps(data) if data is not None else None, headers)
            response = client.getresponse()
            body = json.loads(response.read())
            if response.status != expected:
                raise AssertionError((method, path, expected, response.status, body))
            cookie = response.getheader("Set-Cookie")
            if cookie:
                self.cookie = cookie.split(";")[0]
            return body
        finally:
            client.close()

    def get(self, path, expected=200):
        return self.send("GET", path, expected=expected)

    def post(self, path, key=None, expected=200, **fields):
        return self.send("POST", path, fields, key, expected)

    def act(self, operation, **fields):
        return self.post("/actions/" + operation, **fields)


@contextmanager
def running(folder, database=None):
    with build(database or Path(folder)/"hotel.sqlite", Path(folder)/"inbox") as server:
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval":.05}, daemon=True)
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()


def check(actual, expected):
    if actual != expected:
        raise AssertionError((actual, expected))


def friday(server, show=print, rework=False):
    guest, incoming, host, first, second, owner = [
        Client(server, name) for name in ("guest1","guest2","host1","keeper1","keeper2","manager1")
    ]
    def clock(minute):
        return owner.post("/clock", minute=minute)["results"]

    request = guest.post("/stays/eden/requests", checkout=840)["results"][0]["id"]
    check(incoming.get("/requests")["results"], [])
    path = f"/requests/{request}/offers"
    staff = dict(cleaner="keeper1", inspector="keeper2")
    refusal = host.post(path, checkout=840, expected=409, **staff)
    show("10:00  14:00 declined. " + refusal["error"])
    offer = host.post(path, checkout=810, **staff)["results"][0]
    path = "/offers/"+offer["id"]+"/accept"
    incoming.post(path, version=1, expected=409)
    guest.post(path, version=2, expected=409)
    accepted = guest.post(path, version=1, key="accept")
    check(guest.post(path, version=1, key="accept"), accepted)
    guest.post(path, version=1)
    bill = guest.get("/bills/eden")["results"]
    check(bill[0]["balance"], 55.10)
    check(sum(row.get("kind") == "late" for row in bill), 1)
    show("10:00  13:30 accepted. Two retries, one $31.50 charge and one pair of tasks.")
    clock(660)
    check(len(guest.get("/receipts")["results"]), 1)
    check(incoming.get("/receipts")["results"], [])
    for stay in ("wren","oak"):
        host.post(f"/stays/{stay}/checkout")
    tasks = {(row["room"],row["kind"]):row["id"] for row in host.get("/tasks")["results"]}
    check(len(tasks), 6)
    for room, cleaner, inspector in (("103","keeper1","keeper2"),("202","keeper2","keeper1")):
        for kind, person in (("clean",cleaner),("inspect",inspector)):
            host.act("roomwork.assign", task=tasks[room,kind], owner=person)
    clock(695)
    for client, room in ((first,"103"),(second,"202")):
        client.post("/tasks/"+tasks[room,"clean"]+"/complete")
    clock(710)
    for client, room in ((second,"103"),(first,"202")):
        client.post("/tasks/"+tasks[room,"inspect"]+"/inspect", passed=True)
    show("11:50  Both Classic rooms passed independent inspections.")
    clock(810)
    host.act("accounts.payment", stay="eden", amount=55.10)
    host.post("/stays/eden/checkout")
    host.post("/stays/rose/checkin",guest="guest2",expected=409)
    clock(855)
    first.post("/tasks/"+tasks["105","clean"]+"/complete")
    clock(870)
    second.post("/tasks/"+tasks["105","inspect"]+"/inspect", passed=not rework, **staff)
    if rework:
        alerts = host.get("/alerts")["results"]
        check(len(alerts),1)
        clock(880)
        first.act("roomwork.complete",task=first.get("/my-tasks")["results"][0]["id"])
        clock(895)
        second.act("roomwork.inspect",task=second.get("/my-tasks")["results"][0]["id"],passed=True)
        show("14:55  Rework passed after the desk received a warning.")
    clock(900)
    for visit in host.get("/stays")["results"]:
        if visit["status"] == "confirmed":
            host.post("/stays/"+visit["id"]+"/checkin", guest=visit["guest"])
    check(sum(row["occupied"] for row in host.get("/rooms")["results"]),11)
    host.act("activity.note", body="Room 203 remains closed. Check the repair before reopening.")
    show("15:00  Five arrivals checked in. All 11 rooms in service are occupied.")
    check(len(clock(1560)),11)
    check(clock(1560),[])
    day = owner.get("/day?day=0")["results"][0]
    check(day, {"day":0,"occupied":11,"physical":12,"closed":1,"room revenue":1900,
                "services":30,"taxes":251.50,"total":2181.50,"pending":0,"final":True})
    show("02:00  $1,900 rooms + $30 services + $251.50 taxes = $2,181.50. Night replay posted nothing.")
    return day


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        with running(folder, os.getenv("GRAND_DEMO_DATABASE")) as server:
            friday(server)
            manager = Client(server, "manager1")
            month = manager.get("/months/sample")["results"][-1]
            check(month["profit"],3400)
            check(manager.get("/payroll")["results"][-1]["cost"],24500)
            check(manager.get("/cash")["results"][0]["low"],10500)
            print("Books  Sample month net $3,400. Employment cost $24,500. Forecast low $10,500.")
