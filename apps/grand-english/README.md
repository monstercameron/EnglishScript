# The Grand English

A runnable boutique hotel backend in EnglishScript. The first question is whether the desk can promise a guest a late checkout when another guest needs the same accessible room at 15:00.

## Run the Friday shift

From the checkout or the extracted EnglishScript folder, use Python 3.12.

```powershell
Set-Location apps/grand-english
python -X utf8 demo.py
python -X utf8 -m unittest discover -s tests
```

The demo starts a local HTTP server, signs in as different people, makes real requests and checks the replies. By default it uses a fresh temporary SQLite database. The bundled interpreter runs the chapters directly. No package installation is needed for SQLite.

| Time | Expected decision |
| --- | --- |
| 10:00 | Decline 14:00. The cleaning, independent inspection and 15-minute buffer would run past check-in. |
| 10:00 | Accept 13:30. Two retries leave one $31.50 charge and two tasks. |
| 11:50 | Two Classic rooms pass inspection. |
| 15:00 | Five arrivals bring occupancy to 11 of 11 available rooms. One of the 12 rooms is closed. |
| 02:00 next day | Eleven room nights post once. Rooms $1,900 plus services $30 plus taxes $251.50 give $2,181.50. |

For the version where inspection fails, run `python -m unittest discover -s tests -k failed_inspection`. The cleaner needs a new time slot and another person has to inspect the work.

## Read the hotel as a program

Start at the end of [Bookings](rules/bookings.english). Each operation names a verb. Read that verb, then follow only the decisions it uses. [Schema](rules/schema.english) defines allowed transitions. A repair can move a closed room to dirty. Only a subsequent clean and successful inspection return it to ready.

| Question | Start here |
| --- | --- |
| Who may act, and whose records may they see? | [Access](rules/access.english) checks the role. [Membership](rules/membership.english), [Stays](rules/stays.english) and [Accounts](rules/accounts.english) check the specific people and records. |
| Can we promise a room, parking or a late checkout? | [Capacity](rules/capacity.english), [Bookings](rules/bookings.english), [Groups](rules/groups.english), [Waiting](rules/waiting.english) and [Offers](rules/offers.english) |
| Who cleans, inspects and covers the desk? | [Roomwork](rules/roomwork.english) and [Rota](rules/rota.english) |
| What happens when the bakery comes up short? | [Breakfast](rules/breakfast.english) and [Services](rules/services.english) allocate the originals, consented replacements and credits. |
| Why did a credit reduce the bill without a refund? | [Prices](rules/prices.english), [Ledger](rules/ledger.english), [Cancellations](rules/cancellations.english) and [Accounts](rules/accounts.english) |
| What did the hotel earn and what can it actually spend? | [Results](rules/results.english), [Finance](rules/finance.english), [Treasury](rules/treasury.english), [Procurement](rules/procurement.english) and [Payroll](rules/payroll.english) |
| Which events survive a restart? | [Night](rules/night.english), [Activity](rules/activity.english), [Integrity](rules/integrity.english) and [the transaction store](store.py) |

A two-night King stay with parking costs $449.20. After the $180 deposit the guest owes $269.20. The bill separates $42 in posted parking charges from $407.20 in unposted room nights. Cancelling one parking night reduces the balance to $248.20. Once that is paid, cancelling the other creates a $21 refund request against an original payment. See [the booking examples](tests/test_bookings.py).

[Limits](rules/limits.english) contains 11 machine-checked promises about bounded refunds and reserve transfers. [The tests](tests/test_hotel.py) exercise those proofs and separate behavioral examples. The examples cover conflicting holds, deadline boundaries, retrying a failed refund, competing disputes, a failed inspection, a supplier dispute, payroll approvals, budget thresholds and alternative histories. The proofs cover the two money calculations only. Transition checks happen as the program runs. The compiler checks the branches marked `covering every case`.

## Try the API

```powershell
python -X utf8 serve.py
```

The server listens on 127.0.0.1 at port 8771 and keeps the hotel in `.local/hotel.sqlite`. In another PowerShell window in this folder, try a public search and then sign in.

```powershell
$api = 'http://127.0.0.1:8771/api/v1'
Invoke-RestMethod "$api/availability?arrival=3&departure=4&category=king&party=2"
Invoke-RestMethod "$api/session/challenge" -Method Post -ContentType application/json -Body '{"actor":"guest1"}'
$login = @{actor='guest1'; code=(Get-Content -Raw .local/inbox/guest1)} | ConvertTo-Json
$session = Invoke-RestMethod "$api/session/verify" -Method Post -ContentType application/json -Body $login -SessionVariable jar
Invoke-RestMethod "$api/bills/eden" -WebSession $jar | Select-Object -ExpandProperty results
$headers = @{'X-CSRF-Token'=$session.csrf; 'Idempotency-Key'=[guid]::NewGuid().ToString('N')}
$stay = @{arrival=3; departure=5; category='king'; party=2; parking=$true} | ConvertTo-Json
Invoke-RestMethod "$api/quotes" -Method Post -WebSession $jar -Headers $headers -ContentType application/json -Body $stay
```

* Open the server root for the [route catalog](routes.json). The prefix is `/api/v1`. Additional commands use `POST /actions/<chapter>.<action>`, for example `/actions/payroll.review`. [demo.py](demo.py) shows a complete client. [principals.json](principals.json) identifies the simulated users.
* Keep the session cookie and send the CSRF token on signed-in writes. Use a fresh idempotency key for each new command. Reusing it with identical inputs replays the response. Changed inputs conflict.
* A manager can copy the current run with `POST /runs` and an empty JSON object. Send the returned run identifier in `X-Run` to try another decision. `POST /clock` takes an absolute minute. Friday is day zero and the hotel opens at minute 600. Intervals include arrival and exclude departure.
* For PostgreSQL, install `python -m pip install -r requirements-postgres.txt` and set `GRAND_DATABASE` to a local PostgreSQL connection URL for the persistent server. The replay uses `GRAND_DEMO_DATABASE` instead. Point that variable only at a new, disposable database. A replay advances the simulated hotel and commits its changes there.

## Scope

EnglishScript owns the business rules. Python handles HTTP, session verification, request formats, persistence, command delivery and the simulation clock. [engine.py](engine.py) stages nested chapter calls and publishes their changes together. A failed command discards the staged changes. The server logs request identifiers, operation class, status and elapsed time. The database stores decisions, changes and authentication events separately.

Use fictional data on a trusted local computer. The private inbox is a local file and card outcomes are simulated. Anyone with access to those files can act as demo users. The sample month, payroll and 91-day forecast are separate fixtures. Amounts use one fictional USD price schedule and the demo's tax rules. There is no live payment processor, tax filing, payroll transfer or public-facing website. [PLAN.md](PLAN.md) describes a wider product roadmap.
