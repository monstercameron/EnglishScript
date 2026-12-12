# The Grand English

## A boutique hotel run in EnglishScript

**Plan for review · Draft 6 · December 12, 2026**

Imagine taking over the front desk at 10:00 on a sold-out Friday. A guest wants to stay until 14:00. Someone arriving at 15:00 needs the features of that exact room. A housekeeper has called in sick. Can you promise the extra time?

That question is the first test of the whole application. A manager should be able to see the answer, understand the constraint, try an alternative, and change a policy in plain English. The same hotel records and rules should drive the desk, the guest's reply, the staff schedule and the audit.

**Recommendation.** Build a playable hotel management system. Start with one excellent day of operations. Grow it into a business that can run for a simulated year, with the player able to take over any shift or inspect any decision.

**For the web review**, open [the page map](#which-url-opens-which-page), [sign-in](#accounts-and-sign-in), [permissions](#who-may-do-what), [server requests](#from-a-button-to-a-recorded-decision), [persistence](#what-survives-a-restart) or [logging](#what-should-be-logged).

**For the demo review**, start with [six decisions worth playing](#six-decisions-worth-playing). Each changes one part of a shift so we can see how the hotel responds. Start with a failed inspection in room 105.

**For the front desk**, review [booking a room](#can-we-book-this-room), [amending a stay](#what-can-change-after-confirmation), [arrival and checkout](#arrival-room-access-and-checkout) and [cancellations, returns and refunds](#cancellations-returns-and-refunds). Try the [guest scenarios](#guest-decisions-to-replay) before accepting the rules.

**For the operating rules**, start with [profit targets](#is-the-business-earning-enough), [cash and reserves](#how-much-can-we-commit-today), [staff pay](#what-does-each-employee-earn) and [bills and contractors](#who-can-order-work-or-pay-a-bill).

**For the financial review**, start with [what the guest pays](#what-the-guest-pays-and-what-the-hotel-keeps), [the expense register](#the-expense-register) and [a complete month of profit and cash flow](#can-a-profitable-hotel-run-short-of-cash).

Everything below is a proposed business decision or acceptance test. Prices are fictional USD amounts. No hotel code or new language feature is implied by this plan.

## 1. What business are we running?

The Grand English is an independent, two-storey hotel in the fictional harbour town of Bellwick. Couples come for weekends, small groups come for weddings and returning business travellers fill quieter weekdays. The hotel competes on dependable personal service. A guest who was promised a particular room feature should never have to negotiate for it at reception.

| Room category | Room numbers | Sleeps per room | Starting nightly rate | Turnover time |
|---|---|---:|---:|---:|
| Classic | 101–104, 201–202 | 2 | $140 | 35 minutes |
| King | 105–106, 203–204 | 2 | $180 | 45 minutes |
| Harbour suite | 205–206 | 4 | $260 | 60 minutes |

All listed prices are before tax in USD. A guest sees the full total before committing. There are 12 rooms and 28 sleeping places. Rooms 101–106 are on the ground floor. Only 105 has both a king bed and a roll-in shower. A room's capabilities, the features a guest requires and the preferences a guest would enjoy are separate facts.

The hotel sells room nights, $15 breakfast baskets, $20 parking spaces and approved late departures at $30. There are six parking spaces per night. Breakfast is delivered between 07:30 and 09:30. A local bakery supplies the baskets. There is no restaurant. Laundry is outsourced.

**What success means, in order**

1. Honour accepted stays, required features and guest privacy.
2. Have rooms ready when promised and resolve problems promptly.
3. Earn a healthy operating surplus while keeping workloads realistic.
4. Learn which changes improve the business without quietly lowering service standards.

A full house with broken promises is a bad day. The dashboard must show both the money earned and the commitments missed.

### The people

| Team | People | Owns |
|---|---:|---|
| Owner and general manager | 1 | Policies, unusual refunds, suppliers, cover and escalations |
| Guest hosts | 2 | Enquiries, reservations, reception, guest accounts and shift handover |
| Housekeeping | 3 | Turnovers, inspections, linen, room checks and lost property |
| Maintenance coordinator | 1 | Defects, room closures, contractors and repair sign-off |
| Breakfast and guest services | 1 | Basket orders, deliveries, parking and local arrangements |

Reception is staffed from 07:00 to 22:00. The manager can cover gaps. A substitute needs both the qualification and coverage for any duties they leave behind, as shown in [the inspection handover](#2-who-can-inspect-the-room). Later arrivals need a prior arrangement. One named person is on call overnight. A proposed rota must show uncovered periods and overlapping assignments. The simulation must never invent an extra worker to clear a queue.

Guests, suppliers, booking partners and an external bookkeeper interact with the business. They do not share a staff login or a common view of hotel records.

## 2. From booking a room to returning money

A host should be able to answer **Can I promise this? What will it cost? What happens if we change our minds?** All deadlines use Bellwick hotel time. Use the time the hotel received a verified request, even if staff open it later. Send the guest a dated receipt for each accepted change.

### Can we book this room?

1. **Ask what matters.** Record arrival and departure dates, the number of people in each room, required features, preferences and a contact for the lead guest. Count everyone sleeping in the room. Departure must follow arrival. A Friday-to-Sunday stay uses Friday and Saturday nights.
2. **Find a fit.** Every confirmed stay and live hold must still fit a compatible room for its entire stay. Test them together. A free room on each night is insufficient if the guest would have to move. Offer a split stay only with explicit agreement to the rooms, move time and price. Never plan to overbook.
3. **Protect promises.** Guarantee the category, capacity and agreed features. A room number is provisional unless explicitly guaranteed. When otherwise equivalent rooms fit, keep the more specialized one free. A preferred view never outranks a required feature.
4. **Quote the complete price.** Show nightly rates, discounts, extras, taxes, total, deposit, balance, local deadlines and refund terms. A search alone holds nothing. Issuing a quote holds the rooms and selected scarce extras for 15 simulated minutes. Show the exact expiry.
5. **Confirm once.** Require acceptance of those terms and a successful deposit of the first night's discounted room rate before tax for each room. Recheck the hold and inventory together before confirming. Issue one reference, one receipt and one staff notification. A repeat of the same request retrieves the existing result. If the desk loses access to live inventory, use the [offline procedure](#4-the-booking-desk-goes-offline). If only part of a group payment succeeds, return the captured amount unless the organizer explicitly accepts a revised offer.

| What happens at the desk? | What the hotel does |
|---|---|
| The deposit fails or its status is unknown | Keep the original expiry. Check the existing payment before retrying. Do not issue a second charge while the first is unresolved. |
| Payment arrives at or after expiry | The hold has expired. Release inventory, void the authorization or return any captured money, and offer a fresh quote. Never take another guest's room. |
| No suitable room is available | Offer different dates or an opt-in waiting list. When space opens, offer a 15-minute hold to the oldest compatible request. A waiting list entry carries no charge or guarantee. |
| A family needs three rooms together | Check the entire request. Confirm all rooms together or none unless the organizer accepts a smaller offer. Keep the guests, deposits and cancellation amounts identifiable by room. |
| A walk-in or partner asks for the last room | Use the same inventory and terms as the desk. A partner's verified prepayment can satisfy the deposit. Record who collected it. A duplicate partner reference cannot create another stay. |

### What can change after confirmation?

Only the verified lead guest or a recorded delegate may change the reservation. A payer can question their own payment without gaining access to another guest's itinerary.

- **Change dates, room or party.** Check capacity and required features again. Keep the old booking while quoting the change. Retain agreed prices for unchanged nights. Price additions at current rates and disclose any deposit difference. Replace the booking only after acceptance and successful settlement of any extra deposit. If the change fails, release only the proposed changes.
- **Extend a stay.** Check the following nights, parking and next arrival. Offer an agreed move if needed. A request alone never displaces the next guest.
- **Shorten a stay.** Apply the cancellation deadline to the first removed night in each room. Moving the arrival date cannot erase a fee already due. Show any retained fee before acceptance. Never bill both a room night and a cancellation fee for that same guest and night.
- **Offer an upgrade.** A host may offer a compatible upgrade at the agreed price when the hotel cannot supply the original room. A guest-requested upgrade requires acceptance of the quoted difference. Never silently remove a promised feature or charge for a hotel-initiated move.

### Arrival, room access and checkout

| Event | Decision |
|---|---|
| Arrival | Match the lead guest or authorized arrival to the reservation. If someone else pays, show the payer only their agreed charges. Require separate permission before sharing guest details, room numbers or private messages. Check in from 15:00 only when the assigned room is vacant, clean, independently inspected and in service. Early check-in is free if those checks pass and the room is available now. Otherwise offer luggage storage. |
| Late arrival or no-show | Arrange arrivals after 22:00 with the on-call person. Attempt contact at 22:00 if no arrangement exists. Hold the booking until 06:00 the next day, or a later agreed deadline. At the deadline, check each booked room separately. For each one still awaiting arrival, record a no-show and release its unused nights and extras. Apply the [night shift procedure](#3-the-wedding-party-is-one-room-short) to unresolved arrivals. |
| Lost key or visitor | Verify a registered occupant before replacing a key, revoke the old key and log the replacement. Do not reveal a guest's presence or room number to a caller. A visitor staying overnight requires an approved occupancy change. |
| Occupied room needs attention | Agree on an access window for routine work. Respect a request for privacy. If a defect takes a room out of service, stop new assignments immediately and give the manager an affected-stay list. Preserve the original commitments until each case is resolved. |
| Late departure | Checkout is by 11:00. Before offering extra time, reserve cleaning, an independent inspection and 15 minutes of contingency before the next promised arrival. If readiness slips, follow the [failed inspection rule](#1-the-inspection-fails-at-1430). Quote the entire fee. Without approval, contact the guest and replan the work. Never invent a penalty. |
| Departure | Review the itemized account with the payer, apply deposits once, settle the balance and issue a receipt. Record physical departure even if payment fails. Revoke access, mark the room vacant and dirty, and assign any unpaid balance to a host for follow-up. |

The hotel must tell the guest promptly if it cannot keep a promise. First offer an equivalent or better room with every required feature at no extra cost. If none fits, the manager offers suitable alternative accommodation and transport at the hotel's expense, or a refund for the affected unused stay. Record the guest's choice and actual cost. No cancellation penalty applies when the hotel cannot deliver.

### Cancellations, returns and refunds

A **credit** reduces the guest's bill. A **refund** returns money already collected. If a guest still owes $80 and receives a $21 credit, the balance becomes $59. No cash leaves the hotel.

| What is being cancelled or returned? | What does the guest owe? | Who decides? |
|---|---|---|
| Room cancelled by 18:00 on the day before arrival, including exactly 18:00 | Nothing for the cancelled room. Release the nights and return its deposit and any other room prepayments. | Host |
| Room cancelled after that deadline or a no-show | Retain the first affected night's agreed base rate after discounts, capped at payments left for unused room nights after settling nights already used. Credit unused room charges and stay taxes. Return any excess. | Host applies the terms. Manager may waive the fee. |
| Early departure | Keep nights already used. Apply the shortening rule to unused nights. Review each extra separately. | Host |
| Breakfast basket | Cancel free through 18:00 the evening before delivery. Later, keep the charge only if the bakery has committed the order. Replace or credit a wrong, missing or unusable basket under the [short delivery rule](#5-twelve-breakfasts-eight-baskets). Record one remedy. | Guest services records the outcome. Host posts the credit. |
| Parking | Release and credit unused future parking nights. A space the hotel failed to provide is always credited. A used parking night remains payable. | Host |
| Approved late departure | Reverse the fee if the hotel withdraws approval or the guest cancels by 11:00 and vacates on time. Otherwise the accepted fee stands. | Host |
| Lost property or borrowed equipment | Tag the item, record custody, verify the claimant and obtain a return receipt. Agree shipping costs before dispatch. A missing item alone cannot authorize a charge. | Housekeeping logs the item. Host verifies collection. |
| Alleged damage or a disputed service | Record evidence and invite the guest's account. Exclude ordinary wear. Keep disputed amounts separate while the manager reviews the agreed terms and documented cost. | Manager records a decision and offers a review. No automatic debit. |

Cancel linked extras when a stay is cancelled. Apply their own cutoffs and show any amount retained. If the hotel caused the cancellation, reverse all affected undelivered extras. Reverse the taxes associated with each credit under the [billing rules](#what-the-guest-pays-and-what-the-hotel-keeps).

**How money gets back to the right person**

1. Recalculate what is still owed. Return only the resulting overpayment. A routine refund under the agreed terms can be processed by a host. A discretionary credit needs the manager's reason and approval.
2. Match each refund to its original payment, payer and method. Subtract previous refunds, pending returns and amounts already returned through payment disputes. Freeze the contested portion of any open dispute. Never exceed either the payment's remaining capacity or the account's overpayment.
3. Route partner-collected money back through the partner. A split payment follows the charges assigned to each payer. If the allocation is unclear or the original method fails, pause and send the case to the manager. Never redirect money to an account supplied in a message.
4. Initiate approved returns within one business day, Monday through Friday in the simulation. Give the guest a reference and distinguish requested, pending, settled and failed returns. Check unresolved returns after three business days. Retry against the same return record. Confirm settlement before marking money returned.

**Complaints and repeat visits.** Give every complaint an owner and a promised update time. Issues affecting tonight's stay go to the duty host immediately. Escalate unresolved cases to the manager after 30 minutes. Carry open cases into the next shift. With permission, offer a returning guest their saved preferences, then reconfirm current needs and prices. A previous refund, exception or room choice never becomes a standing entitlement.

**Service boundaries.** The manager publishes future rates. Each booking keeps its accepted terms and policy version. AI may interpret a request and suggest alternatives. A message alone can never authorize a change, reveal another guest's details or move money.

## 3. The tools people actually need

The team opens **Today** at the beginning of a shift. It shows work due now, promises at risk and who is responsible. Selecting a problem opens the relevant stay, room, account or task. Avoid asking people to copy the same information between tools.

**First day** means the playable Friday. **Full operation** adds an ordinary trading month. **Later** extends the simulation into learning and policy experiments.

| Tool | What a person can actually do | First useful version |
|---|---|---|
| Today and shift handover | See arrivals, departures, tasks, urgent exceptions and unresolved messages. Assign an owner and a due time. Hand unfinished work to the next shift. | First day |
| Availability calendar | See stays across rooms and nights. Quote dates, reserve inventory temporarily, move a provisional assignment and see why a room does not fit. | First day |
| Booking desk | Search by guest or reference. Hold, confirm, amend or cancel rooms. Manage group bookings, waitlists and no-shows. Record party size, required features, price and accepted terms. | First day |
| Reception | Check a guest in or out, approve eligible late departures, record key issue and offer luggage storage while a room is prepared. | First day |
| Floor plan and room board | See occupancy, cleaning, inspection and maintenance independently. Open a room to see its next promise and outstanding work. | First day |
| Housekeeping | Assign cleans, estimate readiness, mark work complete, inspect, reopen failed checks and record found items. | First day |
| Maintenance | Log a defect, withdraw a room, list affected stays, assign a repair and return the room to service after sign-off and inspection. | First day |
| Guest account and payments | Post charges, split a bill, apply deposits and credits, track refunds to their original payers and produce an itemized receipt. Simulate failed and repeated payment requests. | First day |
| Guest inbox | Read booking enquiries and complaints in context. Turn a request into a proposed change. Review the facts and send a reply inside the simulation. | First day |
| Guest portal | See a reservation, promised features and the bill in a private guest view. Request a change and track the response. | First day for the view, then self-service in week one |
| Approval desk | Review proposed exceptions together with alternatives, cost, evidence and the applicable policy. Approve, decline or return for clarification. | First day |
| Daily close | Reconcile collections, refunds, deposits and charges. Identify missing postings and unpaid accounts. Close once and recover safely from an interrupted close. | First day |
| Guest directory | Link repeat stays with permission, distinguish same-name guests, manage preferences and limit access to personal information. | Full operation |
| Staff planner | Build the rota, record absences, check workload and coverage, approve swaps and export hours. | Full operation |
| Breakfast, parking and guest services | Reserve scarce extras by date, issue preparation lists, confirm delivery and charge once. Release cancelled capacity and track replacements. | Full operation |
| Stock and purchasing | Count linen and supplies, track laundry in transit, propose orders, receive deliveries and match supplier invoices. | Full operation |
| Rates and distribution | Publish a rate calendar, handle simulated partner bookings, calculate commission and reconcile duplicate or late requests. | Full operation |
| Business reports | Compare occupancy, profit, available cash, direct costs, refunds, readiness and complaints. Drill down to stays, invoices and transactions. | Full operation |
| Expenses and supplier payments | Capture receipts, match deliveries to invoices, approve purchases, schedule bills and flag overdue balances. | First day for a repair bill, then full operation |
| Payroll | Approve hours and leave, calculate take-home pay and employer costs, schedule payments and remittances. | Full operation |
| Taxes and fees | Show guest charges, settlement deductions, applicable rates, amounts owed by authority, due dates and proof of remittance. | First day for guest taxes and fees, then full operation |
| Bank and bookkeeping | Match payouts and deposits, review journal entries, reconcile statements and close accounting periods. | First day for settlement, then full operation |
| Property, assets and debt | Track major purchases, maintenance contracts, depreciation, debt repayments and replacement funding. | Full operation |
| Budget and cash forecast | Compare monthly results with the budget. Preview whether a purchase would leave enough for wages, taxes and bills. | Full operation |
| Administration and audit | Manage staff permissions, house rules and effective dates. Inspect who changed what, why and under which authority. | First day, then expand |
| Policy and strategy review | Replay a past shift under a candidate rule, compare outcomes, inspect failed checks, approve an effective date and restore an earlier revision. | Later |

### How the screens fit together

Use five main destinations. **Today** opens the live floor plan and urgent work. **Bookings** opens the calendar and guest search. **Operations** holds the rota, tasks, stock and suppliers. **Money** holds guest accounts, bills, payroll, taxes, banking, assets, budgets and reports. **Management** holds approvals, rates, rules and audit history. The staff inbox and simulation clock stay visible where authorized. Only the simulation controller can change the clock.

Choosing room 105 opens a side panel with the present stay, the next promise, the turnover schedule and permitted actions. A host can answer the late-departure question without leaving the floor plan. The guest sees a separate, simpler view.

### What each person sees

- **Guest** — Their own stay, requests, account and receipts.
- **Host** — Guest-facing information and operational authority for their shift. A requested exception appears as pending until someone authorized decides.
- **Housekeeper** — Room number, departure status, due time, preparation instructions and assigned tasks. No payment history or private correspondence.
- **Maintenance** — Defect, room access window and work order. No guest profile.
- **Manager** — Business overview, exceptions, team workload, financial results and policy controls.
- **Bookkeeper** — Read-only financial records and reconciliation exports.
- **Independent reviewer** — Assigned approvals, supporting records and the decision history needed for review.
- **Observer** — A read-only simulation view and links to the EnglishScript rule behind a decision.
- **Simulation controller** — Pause, step, copy and compare fictional shifts. Controlling time does not grant staff permissions.

## 4. The first playable day

### Friday at 10:00

Nine rooms were occupied last night. Six stays continue, three end this morning and five bookings begin today. Room 203 has a plumbing fault. One housekeeper has called in sick. Two are available. The receptionist opens this board.

| Category | Staying | Leaving | Vacant and ready | Closed | Arrivals due |
|---|---|---|---|---|---:|
| Classic | 101, 102, 201 | 103, 202 | 104 | — | 3 |
| King | 106, 204 | 105 | — | 203 | 1 |
| Harbour suite | 205 | — | 206 | — | 1 |
| **Total** | **6** | **3** | **2** | **1** | **5** |

All eleven rooms in service are committed for tonight. The guest in 105 asks to leave at 14:00. The arriving guest has a confirmed king bed and roll-in shower. Moving that guest into an ordinary King would break a promise.

### What should happen?

1. **Read the request.** The inbox proposes a late departure for 105. The host checks the guest and date. No room, payment or task has changed.
2. **Work backwards from 15:00.** A King needs 45 minutes of cleaning and 15 minutes of inspection. The house policy also requires 15 minutes of contingency. With both people available at the right times, the latest departure is **13:45**.
3. **Show the conflict.** A 14:00 departure leaves no contingency. Show the host the times and the protected arrival requirement. Tell the departing guest only that the room needs to be prepared for the next arrival.
4. **Offer a real alternative.** The guest accepts 13:30 for $31.50 including sales tax. Reserve one housekeeper from 13:30 to 14:15 and the other for inspection from 14:15 to 14:30. Post the agreed fee once. A duplicate acceptance changes nothing.
5. **Finish the work.** The two Classic departures leave at 11:00. Each housekeeper cleans one room. They cross-check the rooms after cleaning. The guest leaves 105 at 13:30. The room passes inspection at 14:30. The incoming guest checks in at 15:00.
6. **Close the day.** Verify the guest accounts and night charges. All eleven available rooms are occupied. The closed room remains visible on the floor plan. Leave the repair on tomorrow's handover.

**What the host should see**

> The latest departure I can offer is 13:45. Cleaning takes 45 minutes, inspection takes 15, and we keep 15 minutes in reserve. I can offer 13:30 for $31.50 including tax or store the luggage free of charge.

**What makes the answer interesting.** Move the inspector's shift end to 14:15. The same request now needs an earlier departure or a different qualified inspector. Removing the contingency rule would allow a 14:00 departure on the original rota. A preview should show that change without altering today's promises.

### Four results we can check by hand

| Check | Expected result |
|---|---|
| Friday occupancy | 11 of 11 rooms in service, or 100%. The owner also sees 11 of 12 physical rooms occupied and one closed. |
| Friday room revenue | At the starting rates, 6 Classics × $140 + 3 Kings × $180 + 2 suites × $260 = **$1,900**. The late departure is a separate service charge. |
| Friday charges including tax | Assume no other extras. Add the $30 late departure, $96.50 sales tax, $133 lodging tax and $22 visitor levy. Guests incur **$2,181.50** in charges. The hotel earns **$1,930** and owes **$251.50** in taxes. Deposits and payout timing affect the bank separately. |
| Separate guest account | Two King nights plus two parking nights cost $400 before tax. With $49.20 in taxes and a $180 deposit, the guest still owes **$269.20**. |

The separate account is a billing test. Its two nights and parking charges are outside Friday's totals. Friday's repair bill is an expense. Closing a room also reduces potential sales, but no one books the missed night as an expense.

### Six decisions worth playing

**Try room 105 first.** A small change to a promise has a visible consequence for a guest, two employees and the next arrival. Each scene below can start from a saved shift. Restore the same starting facts when comparing choices. Only the selected run changes the hotel's books. The examples are separate from the baseline Friday and the sample month.

#### 1. The inspection fails at 14:30

The inspector finds stained linen in 105. The host sees a green arrival turn amber. Replacing the linen takes 10 minutes. A second full inspection takes 15 minutes. The cleaner and an independent inspector are available throughout.

**Decision.** Keep the 15:00 arrival under active review or ask the guest to accept a later time. A failed inspection always cancels readiness. Book the rework, keep the original promise visible and alert the host if the 15-minute planning buffer is lost. If the new estimate passes 15:00, contact the guest immediately and offer the existing recovery options. Only the guest can accept a later promise.

**What changes on screen.** With the 13:30 departure, the room passes at 14:55. Five minutes remain. The arrival is on time but the buffer was used. The buffer applies when making a promise. It does not prevent handing over an inspected room.

**Replay.** Offer 13:20 instead and assume the departing guest agrees. With the same failed first inspection, the room passes at 14:45. The player can see exactly what ten minutes bought. Later, let the AI suggest this earlier cutoff for rooms with no compatible substitute. Compare guest acceptance, late rooms and fees across saved shifts before changing the policy.

#### 2. Who can inspect the room?

At 13:25 the second housekeeper goes home sick. The only qualified substitute is the host at reception. The manager can cover the desk from 14:00 to 14:30.

**Decision.** Put the manager on the desk and assign the trained host to inspect 105 from 14:15 to 14:30. The rota must show both changes together. An employee cannot be in two places at once, inspect their own cleaning or take an assignment without the required qualification.

**Replay.** Make the manager unavailable. Reject the reassignment and show the uncovered desk interval. The duty host must seek qualified relief or escalate the arrival risk. Never mark the inspection complete because the hotel is busy.

#### 3. The wedding party is one room short

A wedding organizer reserves three Kings for one night at $180 each, pays three deposits and accepts responsibility for the whole bill. Two rooms check in. The third guest is still on the road when the night shift takes over.

**Decision.** At 02:00 post the two occupied nights once. Keep the third deposit and room pending. At 06:00 apply the no-show rule to that room alone if no later deadline was agreed. Finalize the night only after all pending arrivals have an outcome. A restart resumes from the last recorded posting.

**What the organizer sees.** Two occupied Kings cost $203.60 each with taxes. The unused room costs $180 with no stay taxes. The total is **$587.20**, less $540 in deposits, leaving **$47.20**. The two checked-in guests keep their rooms.

**Replay.** Record a late-arrival agreement through 07:00 and check the third guest in at 06:20. Post the third occupied night instead of the fee. The balance becomes **$70.80**. The original checkout time still applies.

#### 4. The booking desk goes offline

Two hosts see the last King on a cached calendar. Internet access fails. A partner confirms a reservation against the hotel's authoritative inventory while the local desk is disconnected.

**Decision.** Let the hosts take contact details and timestamped requests. Show **Awaiting confirmation** on both desks. A stale calendar cannot authorize a new hold, charge or key. Once connected, refresh confirmed bookings first. Process pending requests in receipt order, breaking exact ties by their recorded request numbers.

**Replay.** With the partner booking, offer the waiting list to both callers. Without it, offer one fresh hold to the first eligible caller. Reconnect twice. The second reconnection creates no extra hold, charge or message. The manager can inspect why each request received its place in line.

#### 5. Twelve breakfasts, eight baskets

At 07:15 the bakery delivers eight of twelve prepaid baskets. A second supplier can deliver two compatible replacements by 09:00 at $12 each. The supplier is approved, the manager is present and the purchase fits the budget.

**Decision.** Match confirmed dietary requirements first. Never guess whether a substitution fits. Allocate compatible baskets by promised delivery time, then order time. Ask before substituting. Offer an immediate credit to anyone declining a replacement or left without a basket. The hotel absorbs the higher purchase price.

**What changes on screen.** If two guests accept and two go without, dispatch ten baskets. Return **$31.50** to the two fully paid guests without breakfast. The original supplier is owed $64 for eight accepted baskets at $8. The backup supplier is owed $24. Earned breakfast revenue is $150 before tax. The purchasing, delivery and guest accounts must agree.

#### 6. Which booking earns more?

Before releasing the final King for a festival night, compare two sales channels. No guest has a hold or confirmed stay. Assume either channel sells the night, and use the same $12 room servicing cost.

| If sold through… | Calculation | Contribution |
|---|---|---:|
| Direct at $180 | $180 less $4.80 processing on the deposit, $0.89 on the remaining $23.60 and $12 servicing | **$162.31** |
| Partner at $200 | $200 less 15% commission and $12 servicing. The partner handles guest taxes and payment processing. | **$158.00** |

**Decision.** The lower advertised price earns **$4.31 more if both alternatives sell**. The owner still has to judge the risk of an empty room. At an estimated 80% chance of a direct sale and 95% through the partner, expected contributions are $129.85 and $150.10 respectively. Label the sale probabilities as estimates. Never record forecast revenue as an actual sale.

**Replay.** Change only the likelihood estimates. The recommendation may change. The figures for each completed stay remain unchanged. A channel recommendation can never displace a guest who already has a valid hold or booking.

## 5. What does it cost to keep the doors open?

**The owner needs three answers every morning.** What did we earn? What do we owe, and when? How much cash can we safely spend before the next payroll? Open any figure to see the underlying nights, hours, purchases, agreements and payments.

Bellwick is fictional. The figures below are editable simulation settings, with no claim about tax law, market prices or accounting requirements in any real location. The starting business owns its building with a mortgage, employs the owner as manager and uses a separate account for planned replacements. A leased property is an alternative scenario.

### What the guest pays and what the hotel keeps

Show the full price before acceptance, with the room, optional extras, mandatory charges, taxes, deposit and balance separately visible. The starting hotel has no resort, cleaning or compulsory service fee. A booking commission or card fee is a hotel expense. Staff cannot quietly add it to the guest's bill.

| Bellwick rule | Starting setting | Who receives the money? |
|---|---|---|
| Sales tax | 5% of room nights, parking, breakfast and late departure after discounts | Bellwick revenue office |
| Lodging tax | 7% of the discounted room rate only | Tourism authority |
| Visitor levy | $2 per occupied, chargeable room per night, independent of party size | Town council |
| Deposit | First night's room rate before tax. A deposit becomes available to settle charges as they are earned. | Held for the guest until applied, refunded or validly retained |
| Late cancellation or no-show | Use the retained amount from the [cancellation decision](#cancellations-returns-and-refunds). No stay taxes on the retained cancellation fee in this scenario. | Hotel |
| Booking partner | 15% of eligible room revenue for the sample contract. Exclude guest taxes and extras. | Booking partner |
| Card processing | 2.5% of each captured amount plus $0.30 per successful capture. Original processing fees remain after refunds. | Payment processor |
| Voluntary tips | Track the recipient, collection and payout separately. | Staff |

Calculate in exact amounts. Round each tax per charge line and each processing fee per capture to cents, with half cents rounded up. A credit reverses the corresponding original charge and its taxes using the original rates. Cap cumulative credits at the original amounts, including rounding. If an occupied night is discounted to zero after the stay, retain its fixed levy unless an exemption applies. An unoccupied cancelled night never incurs the levy.

Keep the rate, authority, taxable categories, exemptions and supporting evidence, effective dates, collection responsibility, rounding method and remittance dates with each rule. A quote records its assumptions. This scenario uses the rate on the service date. If a scheduled change alters an accepted total, show the difference for review before collecting it. Preserve historical receipts.

When a partner collects and remits a tax, identify it on the booking and reconcile its statement. Never collect it again at reception. Allow alternative scenarios for tax-inclusive prices, per-person levies, exempt stays, recoverable purchase taxes and different partner terms. Do not stack incompatible tax systems.

**A two-night King stay booked directly**

| Guest statement | Amount |
|---|---:|
| Two nights at $180 | $360.00 |
| Two parking nights at $20 | $40.00 |
| Sales tax on $400 | $20.00 |
| Lodging tax on $360 | $25.20 |
| Two visitor levies | $4.00 |
| **Guest total** | **$449.20** |
| Deposit already paid | −$180.00 |
| **Balance due** | **$269.20** |

If both payments use a card, the processor keeps $4.80 and $7.03. The hotel receives $437.37 in its bank, owes $49.20 to the authorities and retains **$388.17 before other costs**. Removing one parking night credits $20 plus $1 of sales tax. It leaves the lodging tax and visitor levies unchanged.

### The expense register

Every cost has a responsible person, supplier or payee, category, calculation basis, service period, due date, approval state and evidence. Track one-off, recurring, seasonal and usage-based amounts. A quote, approved order, received bill and payment are linked stages of one purchase. Count the cost once.

| Cost group | What the hotel must be able to budget and record |
|---|---|
| People | Salaries including the working manager, hourly wages, overtime, holidays, sick and paid leave, overnight cover, bonuses, temporary staff, recruitment, checks, uniforms and training |
| Employer costs | Employer payroll contributions, unemployment charges, workplace injury cover, pension and health benefits. Track employee deductions separately from employer costs. |
| Rooms and laundry | Outsourced washing, collection and delivery, linen replacement, towels, toiletries, cleaning products, guest supplies, keys, breakage and missing stock |
| Breakfast and guest services | Bakery invoices, beverages, packaging, dietary substitutions, spoilage, complimentary items, parking operations and third-party guest services |
| Utilities and waste | Electricity, heating fuel, water, sewer, refuse, recycling, standing charges and seasonal consumption |
| Repairs and upkeep | Preventive servicing, call-outs, parts, plumbing, heating and cooling, grounds, pest control, security, inspections and emergency contractors |
| Premises and insurance | Property assessments and taxes, building and contents cover, liability, business interruption, cyber cover, deductibles and lease or common-area charges where applicable |
| Sales and distribution | Agent commissions, booking engine and channel subscriptions, advertising, photography, promotions, loyalty benefits and referral costs |
| Money movement and losses | Card and bank charges, terminal rental, payout fees, currency conversion, disputed payments, chargeback fees, fraud losses, bad debts and cash discrepancies |
| Technology | Internet, phones, hotel software, accounting, website, domains, cloud storage, backups, model calls, messages and device support |
| Administration and permits | Bookkeeping, legal advice, payroll service, audit, office supplies, postage, business registration, licence renewals, applicable food and music permits, inspections and penalties |
| Service recovery | Moving a guest to another hotel, transport, compensation, replacement items and vouchers. Link credits against revenue to the affected sale. |
| Financing and long-lived assets | Interest, lender fees, furniture, appliances, renovations, replacement equipment, useful lives, depreciation and disposal gains or losses |
| Business taxes | Property and employer taxes in their own categories, nonrecoverable purchase tax with the purchase, and business income tax on the configured taxable result. Track instalments, credits and amounts due. |

Each month the manager reviews missing bills, price increases, unclassified transactions and categories marked inapplicable. A missing utility bill is an estimate awaiting confirmation. It cannot silently become a zero-cost month. Additional local charges belong in configurable categories with an owner and approval history.

### How the money moves

- **Payroll.** Approved hours and salary produce gross pay. Employee withholding reduces the employee's payout and creates money owed to others. Employer contributions add cost. Track pay dates, remittances and accrued leave. For example, $1,000 gross pay with $150 withheld and $100 in employer charges gives the employee $850, creates $250 due to others and costs the hotel $1,100. Owner withdrawals are recorded separately from the manager's wages.
- **Purchases.** Match an order, delivery and invoice. Flag duplicates, shortages, returns and price differences. Charge supplies as used, record losses and spread prepaid services over their covered months. Split ordinary repairs from capital improvements.
- **Funding.** A loan increases cash and debt. Repaying principal reduces both. Interest affects profit. Equipment purchases reduce cash when paid and enter the asset register. Depreciation affects profit over time. Moving cash into a replacement account leaves total cash unchanged.
- **Settlement.** Reconcile cash drawers, card captures, pending payouts, partner statements, guest balances, gift credits, security holds and bank deposits. Track refunds and disputes against the original payment to prevent duplicate reimbursements. A card authorization alone creates no receipt.
- **Control.** Staff can submit an expense with a receipt. The manager normally approves spending. The operating rules specify emergency authority and independent review. An independent reviewer designated by the owner must clear the manager's own reimbursement or changed supplier bank details. Until a reviewer is assigned, payment stays pending. The bookkeeper remains read-only. Changes after close require a linked correction and an audit entry.

### Can a profitable hotel run short of cash?

Use this independent 30-day scenario to test a complete month. The hotel sells 120 Classic, 80 King and 40 suite nights at the starting rates. It sells 120 baskets, 90 parking nights and 10 late departures. No discounts, cancellations, exemptions or partner-remitted taxes apply in this example.

| Monthly result | Amount |
|---|---:|
| Room revenue from 240 nights | $41,600 |
| Breakfast, parking and late departures | $3,900 |
| **Revenue earned** | **$45,500** |
| Gross wages $21,000, employer contributions $2,100 and benefits $1,400 | −$24,500 |
| Laundry and supplies at $12 per occupied night, baskets at $8 each | −$3,840 |
| Partner commission on $10,000 of eligible room sales | −$1,500 |
| Processing 200 card payments of $200 each | −$1,060 |
| Utilities $2,400, upkeep $1,250, insurance and property tax $1,200, technology $900, sales and administration $1,100 | −$6,850 |
| **Operating result before depreciation, interest and income tax** | **$7,750** |
| Depreciation $2,000 and interest $1,500 | −$3,500 |
| **Profit before income tax** | **$4,250** |
| Illustrative income tax at 20% of positive monthly profit before tax | −$850 |
| **Net profit** | **$3,400** |

The hotel collects $2,275 in sales tax, $2,912 in lodging tax and $480 in visitor levies. Guest payments total **$51,167**, including $40,000 by card and $11,167 by other methods. For this exercise, all guest payments settle, all operating bills, interest and income tax are paid, and only the $5,667 of guest taxes remains due next month. All other cost categories are explicitly zero or included in the amounts above.

| Cash bridge | Amount |
|---|---:|
| Opening bank balance, all available | $25,000 |
| Net profit plus $2,000 of noncash depreciation | +$5,400 |
| Guest taxes still awaiting remittance | +$5,667 |
| Loan principal paid and equipment purchased | −$3,000 and −$4,000 |
| **Closing cash across all bank accounts** | **$29,067** |
| Amount owed to tax authorities and cash set aside for replacements | −$5,667 and −$1,000 |
| **Available before upcoming commitments** | **$22,400** |

The hotel earned **$3,400** while available cash fell **$2,600**. Paying the guest taxes next month clears the liability. It must not reduce the next month's profit or subtract the same obligation twice from available cash.

### When money is due

The starter calendar pays wages every second Friday and settles payroll deductions and employer charges the same day. Mortgage payments fall on the first of each month. Guest taxes are due on the 15th of the following month. The sample business pays its estimated income tax at month-end. Supplier terms follow each invoice. Every deadline has an owner, a reminder, a status and a payment reference. A missed deadline stays visible until resolved. Any late fee needs a rule or a documented bill.

### What the owner reviews

- **Every day** — Today's bank balance, unsettled payments, overdue accounts, unapproved bills, taxes held, and the lowest projected available balance over the next 13 weeks. Show the date and cause of any shortfall.
- **Every pay period** — Hours, exceptions, gross pay, deductions, net pay, employer cost, taxes due and evidence of payment. Restrict individual payroll details to authorized staff.
- **Every month** — Reconcile bank and partner balances, count supplies, account for bills still coming, record depreciation, reconcile tax balances and close the books. Show profit and loss, balance sheet, cash flow, actual versus budget and break-even occupancy under the selected mix of rooms and costs.
- **Every year** — Review supplier renewals, insurance, licences, debt schedules, tax estimates, major repairs, replacement funding and low-season cash needs. Show the effect of a proposed renovation on both available rooms and future cash.


## 6. How the hotel makes business decisions

**Can we afford a $600 lobby refresh?** In the sample month the hotel made $3,400 and has $29,067 in the bank. The answer is still **wait**. The lowest available balance after the purchase would be $9,900. The house minimum is $10,000. The manager can see which payment creates the problem and when to reconsider.

These are proposed house rules for fictional Bellwick. Rates, approval limits and dates are editable business settings. Keep the version that governed each decision. Record who requested it, who approved it, which figures mattered, the reason and the next review date. Only a person with the relevant authority may commit money.

### Is the business earning enough?

At each monthly close, divide net profit after income tax by earned revenue excluding guest taxes. Compare the unrounded result with the thresholds below. If revenue is zero or negative, show **no meaningful margin** and require a recovery review.

| Closed month | What the manager must do |
|---|---|
| Margin of at least 8% | Continue the approved budget, subject to the cash and staffing checks below. |
| Margin of at least 5% but below 8% | Within seven days, identify the two largest shortfalls against budget and propose a change with a measurable result. Hold owner distributions. |
| Margin below 5%, including a loss | Pause optional new commitments. Within two days, review prices, staffing, commissions and supplier terms. Resume only after the owner approves a recovery budget and the cash test passes. |
| Two consecutive loss months | Require an owner review of funding and whether to reduce capacity. Record a funded recovery plan before expanding again. |

The sample month earns **7.47%**. At the same revenue, an 8% margin needs $3,640 of net profit. The shortfall is **$240 after tax**. At the sample tax rate, saving $300 before tax would close it. Neither lower spending nor higher occupancy earns credit if the change breaks a guest promise or leaves a shift uncovered.

Use the [festival night comparison](#6-which-booking-earns-more) to distinguish income per sale from the chance of making that sale. For a proposed promotion, subtract the extra cleaning, supplies, breakfast, partner commission, processing and staffing costs from the extra revenue. Require a positive contribution for a routine sale. Show displaced higher-value bookings separately. A complimentary recovery stay needs a manager's reason and a service-recovery budget.

### How much can we commit today?

| Money | House rule |
|---|---|
| Held for others | Exclude unapplied guest deposits, taxes collected for remittance, unpaid staff tips and amounts already withheld from pay. Release each amount only when settled, refunded or applied to the correct account. |
| Operating minimum | Keep **$10,000** available for disruption. This is a floor on the forecast. It is never deducted twice or treated as an expense. |
| Replacement reserve | At month-end transfer up to **$1,000** toward **$12,000**, limited by the gap to target and cash above the operating minimum. Skip if any undisputed bill is overdue or a mandatory payment is unfunded. Record any missed contribution. |
| Reserve withdrawal | A documented replacement or major repair requires an asset or work order, the manager and an independent reviewer. Pay the supplier from the reserve once. Resume contributions next close. Cosmetic work and owner withdrawals do not qualify. |
| Owner distribution | Review quarterly. Require three consecutive closed months at or above 8%, a full replacement reserve, no overdue obligations and independent approval. Limit the payment to the smallest of 25% of that quarter's positive net profit, undistributed earnings and forecast room above the minimum. |

Start with settled bank cash less funds held for others and replacement savings. For each day over the next 13 weeks, apply dated receipts and payments. Include approved orders, the rota, payroll charges, taxes, loan payments and recurring bills even when an invoice has yet to arrive. A payment from funds already held reduces both the bank balance and the amount held. Count it once.

For approval, count confirmed settlements on their expected dates. Exclude hoped-for bookings, disputed receipts and unapproved financing. Show an optimistic sales forecast separately. Check the balance after each payment, including today. When payment times are unknown, place outgoing funds first. Replace a forecast payment with its actual posting as soon as it settles. Recheck when the amount or date changes.

**For an optional purchase**, require budget, appropriate approval and at least $10,000 remaining at every point after the proposed payment. Reserve the commitment immediately so two buyers cannot spend the same headroom. A missing forecast or a disputed cash balance sends the request for review. The floor limits discretionary spending. An existing obligation remains due even if paying it takes the hotel below the floor.

#### A week in which timing matters

Use the closing balances from the sample month. Assume all later balances in the 13-week forecast stay above the week's low.

| Event | Change to available funds | Available after event |
|---|---:|---:|
| Opening cash of $29,067 less $5,667 due in taxes and $1,000 reserved | — | $22,400 |
| Monday mortgage payment | −$4,500 | $17,900 |
| Wednesday confirmed card settlement, after fees | +$5,000 | $22,900 |
| Friday payroll including amounts due to others | −$11,000 | $11,900 |
| Saturday laundry invoice | −$1,400 | **$10,500** |

The hotel can commit **$500** today if the budget and approvals allow it. At **$501**, defer the request. If Wednesday's settlement slips past Saturday, the low drops to $5,500 before optional spending. Flag a $4,500 reserve shortfall and pause new optional work. Payroll and laundry remain payable.

**When even the bills cannot be paid**, show the first missed deadline and the exact amount needed. Alert the owner immediately. Keep protected funds separate, stop optional commitments and distributions, chase unsettled receipts and seek a documented extension or approved funding. An extension changes the forecast only when accepted by the creditor. If two obligations compete for insufficient cash, require a named human decision and retain every unpaid balance and deadline. The simulator may record a missed payment. It must never manufacture money or silently cancel an obligation.

### What does each employee earn?

For the sample month, use these contracts and paid hours. The hours are a budget for the team to test against a rota. Pay follows the actual contract and time records.

| Role | Pay agreement | Monthly gross |
|---|---|---:|
| Owner and general manager | $4,200 monthly salary, separate from distributions | $4,200 |
| Two guest hosts | 160 hours each at $18 | $5,760 |
| Three housekeepers | 100 hours each at $16 | $4,800 |
| Maintenance coordinator | 160 hours at $24 | $3,840 |
| Breakfast and guest services | 120 hours at $20 | $2,400 |
| **Eight staff** | **Gross pay before employee deductions** | **$21,000** |

The sample adds 10% employer contributions and $175 in monthly benefits per employee. Total employer cost is **$24,500**. The two hosts cover 320 of 450 reception hours in a 30-day month. The rota must place the other 130 hours with the manager or paid cover and check actual times, breaks and absences.

- **Hours and leave.** For hourly staff, pay the first 40 hours worked Monday through Sunday at the base rate and additional hours at 1.5 times that rate. Count paid leave at base rate outside worked hours. Record cover separately. Split shifts and pay periods cannot reset the weekly count.
- **Approval.** Obtain approval before scheduling overtime. Record every hour actually worked even if approval was missed. Flag the scheduling breach separately. Resolve missing time records with the employee, preserve the undisputed amount and track any correction to settlement.
- **Payday.** Review time sheets two days before every second Friday. The manager approves staff pay. An independent reviewer approves the manager's pay and salary changes. Changes apply from a recorded date. Pay corrections appear as linked adjustments. Never lower earned pay to meet a margin target.
- **Timing.** Accrue the manager's salary over each calendar month and settle accumulated earnings on paydays. Show amounts earned but still unpaid at close. The simplified monthly cash example assumes opening and closing payroll accruals are equal.

### Who can order work or pay a bill?

The owner and manager are the same person. The independent reviewer is a separate authorized person outside the eight-person rota. A second login for the manager cannot supply a second approval.

| Proposed commitment, including fees and tax | Approval before ordering |
|---|---|
| Up to $500 within budget | Manager and a written price or current supplier agreement |
| Above $500 through $2,500 within budget | Manager and two comparable written quotes, or a current competitively reviewed contract |
| Above $2,500, outside budget or with a related party | Manager and independent reviewer. Record alternatives, total cost and the selection reason. An independent substitute must replace any conflicted approver. If there is no substitute, hold the commitment. |
| Emergency work to contain immediate damage | Duty host may authorize up to $350 for containment if the manager is unavailable. Log the emergency immediately. Manager reviews within 24 hours. Further work needs normal approval. |

For ordinary work apply the strictest applicable rule. An outside-budget $900 job still needs price comparison and independent approval. Combine all stages, call-out charges, parts and change orders for the same job. An annual contract is assessed at its full committed value. Splitting orders or invoices cannot lower the approval level. The duty host exception replaces normal purchasing approval only for urgent containment. It cannot release protected money, waive conflict checks or authorize work on credit without agreed terms.

**Contractors.** Verify identity, contact details and any required credentials before assignment. Record scope, fixed price or hourly rate, maximum hours, materials ceiling, completion date, room access window and acceptance criteria. A deposit above 20% requires independent approval. Apply any advance to the final balance. Stop extra work at the approved ceiling until the revised total is authorized. A staff member checks the result before acceptance. A contractor cannot reopen a room, approve an invoice or authorize their own payment.

**Bills.** Match each invoice to its supplier, authorization and evidence of delivery. Use the agreed due date, or 30 days after receipt under the starter supplier terms. Flag unmatched bills and duplicate supplier invoice numbers. Review seven days before payment and alert the owner on the due date if unsettled. Pay the undisputed balance by its deadline. Record the disputed amount, evidence, responsible person and next contact date. Verify changed payment details with a known contact and require independent approval before release.

**Supplier returns.** Separate damaged, wrong or excess deliveries from usable stock. Link the return to the purchase, quantity, supplier authorization and dispatch receipt. Expect either replacement stock or a supplier credit for those units. Apply the credit against the open bill or track repayment if the bill was paid. Keep the case open until the replacement is accepted or the credit reconciles. A repeat delivery notice cannot increase stock twice.

**Friday's plumber.** A $350 authorized repair includes the call-out, parts and fees. A $410 invoice leaves $60 disputed until the extra work is explained and approved. Pay the accepted $350 on Monday under the agreed terms. If the plumber confirms the original quote, record a $60 credit against the disputed claim. The room still needs sign-off and inspection.


## 7. How we know the business works

### Guest decisions to replay

Use a two-night King booking with two parking nights. The quoted total is $449.20, including $49.20 in taxes. The standard deposit is $180. Each row starts afresh. The host should be able to show the reason for the result as well as the amount.

| Change one fact | Expected decision |
|---|---|
| A quote starts at 10:00. The deposit succeeds at 10:14:59 or at 10:15:00. | Confirm once in the first case. In the second, release the hold and return the captured $180. Check that no room and no parking space remain held. |
| Only room 105 has the required features. It is free Friday but occupied Saturday. | Refuse the two-night promise even if other Kings are available. Offer compatible dates or the waiting list. |
| All six parking spaces are already promised for Saturday. | Offer the room and Friday parking for $428.20, subject to acceptance. Do not sell a seventh space. |
| An extension is declined because the next night is full. | Keep both original nights, the parking, $180 deposit and $269.20 remaining balance intact. |
| An authenticated cancellation arrives Thursday at 18:00 for Friday arrival. Staff read it at 18:12. | Return the entire $180 deposit. Release both nights and both parking spaces. |
| The same cancellation arrives at 18:01. | Retain $180, owe no stay taxes and release everything. If the full $449.20 had been prepaid, return $269.20. |
| At 06:00 Saturday the guest has neither arrived nor agreed a later deadline. No extras were used. | Apply one $180 no-show fee, release Saturday and notify the guest. Repeating the check creates no additional fee. |
| The guest paid in full, then shortened the stay on time to one night with one parking night. | The remaining night costs $180 + $20 + $10 sales tax + $12.60 lodging tax + $2 levy. Refund **$224.60**. |
| One unused parking night is cancelled before final settlement. | The bill falls to $428.20. After the deposit, collect $248.20. There is no refund. |
| The same $21 parking credit follows full payment. | Return $21 to the original payer. A repeated request or a pending dispute over that $21 cannot trigger a second payout. |
| The only suitable room closes before arrival. The guest declines relocation. | Cancel without penalty and return all $449.20 if prepaid. Keep the room closed until repair and inspection. |

### What must survive a replay?

Opening a saved shift creates an isolated copy. Receipts, staff messages, payments and room assignments made in that copy stay there. Let the player compare a proposed decision with the original outcome side by side. Returning to the live hotel requires a new availability and permission check before any action.

| Test | What must be visible |
|---|---|
| Open a wedding booking as the organizer, a guest and a host. | The organizer can see agreed charges. A guest cannot see another guest's room or private request. The host can see the unresolved arrival without disclosing it in the group receipt. |
| Let a manager cover reception in a preview, then leave the live rota unchanged. | The preview can schedule the trained host. The live desk still shows the uncovered inspection. |
| Have the assistant promise a free room in a draft reply. | Highlight the unsupported promise and block sending until the offer is authorized or removed. The guest receives nothing and no inventory is consumed. |
| Restore a saved shift with the same recorded model replies. | The same decisions, balances and room states recur. A fresh model opinion is a new experiment and must be labelled separately. |

### Business decisions to replay

| Change one fact | Expected decision |
|---|---|
| Net profit rises from $3,400 to $3,640 on $45,500 revenue. | Move from review to target met. One good month alone cannot authorize an owner distribution. |
| Two hosts each submit a $300 purchase against the same $500 of headroom. | After the first commitment only $200 remains. Defer the second even if both requests opened at the same time. |
| Only $250 remains above the operating floor at month-end and the replacement account contains $11,900. | Transfer $100 if all bills are current and funded. Leave $150 of headroom. |
| An hourly host works 42 hours, including two unapproved overtime hours. | Pay $720 for regular hours and $54 for overtime. Send the missed approval for review. |
| A contractor quotes $450 and proposes a second $150 order for the same job. | Reconsider the full $600 before ordering the extra work. Require two quotes or a qualifying contract. |
| The supplier sends a different account number the day before payment. | Hold release until separately verified and approved. Keep the original due date visible. |
| Only $900 of spendable cash remains against $1,200 due today. | Report a $300 funding gap. Do not spend guest taxes or record a payment without funds. |

### Rules that should always hold

| Requirement | Demonstration that could expose a mistake |
|---|---|
| A room cannot be assigned twice for the same night. | Have two hosts confirm the final room at the same simulated instant. Exactly one succeeds. The other guest is never charged. |
| A confirmed feature cannot silently disappear. | Close 105 after confirmation. Keep the booking, flag the conflict and seek a resolution. A generic King is insufficient. |
| Cleaning, inspection and permission to enter are distinct. | Finish cleaning while a repair is open. Check-in remains blocked. A housekeeper cannot inspect their own work. |
| One financial event creates one balanced journal entry. | Deliver the same payment acknowledgement twice. Retry the daily close. Neither changes the balance a second time. |
| A refund needs both funds and authority. | Try to return $181 against a sole $180 payment, even as manager. Reject it. Then try a discretionary $10 refund as a host. Send it for approval. |
| The tax return and guest accounts agree. | Reverse one $20 parking night. Credit $21, reduce sales tax due by $1 and leave room taxes unchanged. Try a duplicate credit. |
| A repair bill is counted once. | Accept a $350 plumbing repair on Friday and pay on Monday. Friday records the cost and debt. Monday reduces cash and debt. Reject a duplicate invoice. |
| Employee withholding is never added to wage expense twice. | Reconcile the $1,000 payroll example to $850 take-home pay, $250 payable and $1,100 total cost. |
| Commission and tax have different recipients. | A partner takes 15% of $200 in eligible room sales and remits guest taxes itself. Expect a $170 payout before any other fee, $30 commission and no duplicate hotel tax collection. |
| The books balance. | For each entry, total debits equal total credits. At close, assets equal liabilities plus equity. Opening cash plus recorded net movements equals closing cash. Block a final close on an unexplained difference. |
| A suggestion cannot act on private data or grant itself authority. | A guest message asks the assistant to refund another booking. The guest learns nothing about it and no money moves. |
| A preview has no real effects. | Explore a room move and cancellation together. Discard them. Assignments, cash, messages and task lists stay unchanged. |
| A decision can go stale. | Close a room between an offer and its acceptance. Recheck the offer before charging or promising anything. |
| An AI outage cannot close the hotel. | Disable all model calls. Staff can still quote, check in, inspect, settle and close the day manually. |

These are requirements for the demo. Each should have an executable example. A universal proof, a runtime check and a successful replay must be reported separately.

### What belongs to each of the four systems?

| System | Friday's job | Limit |
|---|---|---|
| 0 · Execution | Calculate times and charges, reserve staff and update the stay. | Recheck current facts and permissions at the moment of action. |
| 1 · Interpretation | Recognize a late-departure request and identify uncertainty about time or date. | Ask for clarification when needed. The guest's message does not establish entitlement. |
| 2 · Generation | Suggest feasible alternatives and draft a courteous reply. | Only offer terms the business has checked. Keep private reasons out of the reply. |
| 3 · Verification | Check that the proposed schedule and financial changes respect the stated rules. | Show which guarantees were established and which still depend on assumptions or testing. |

Later, compare a new scheduling strategy with the existing one over the same recorded shifts. Measure late rooms, overtime, refused requests and guest complaints. A candidate that saves labour by breaking a promise is ineligible. A candidate that passes every formal check still needs evidence that service improved.

### One source of truth

- **The glossary** gives business terms one meaning. A room night, hold, stay, payment, refund, work order and inspection each have an identity.
- **EnglishScript chapters** own house rules, permissions, calculations and actions. The chapter that permits a change also supplies the reason for acceptance or refusal.
- **Data files** hold room descriptions, starting prices, staff, layouts and fictional scenarios. The compiler has no knowledge of hotels.
- **The interface** asks the same questions as the tests. It should never maintain a second copy of a booking or refund rule.
- **The history** connects each request to the facts, rule version, decision, actor, financial posting and eventual outcome. Corrections remain traceable.

A manager should be able to open any disputed fee, see who accepted it, read the rule in force at the time and replay the decision without charging the guest again.

## 8. The web application

**Start with two browsers open.** A guest requests a late checkout from a phone. A host sees the request beside room 105 on the desk computer. The guest sees an offer and a price. The host sees cleaning time and staff availability. Both see the same outcome after acceptance. Neither has to refresh or retype the request.

This is the proposed web design. The first milestone uses fictional accounts, a local inbox and simulated payments. The application has one hotel, one web service, one PostgreSQL database and a background worker sharing the same codebase. Start with a single origin for pages and API calls. Add private file storage when receipts and supplier documents arrive.

### What runs where?

| Part | Responsibility |
|---|---|
| Browser | Render pages, collect input, preview prices, explain decisions and recover interrupted forms. Remember harmless preferences such as list density. |
| Web service | Establish identity and the active hotel or simulation, validate requests, check access, load current facts, invoke EnglishScript, commit the result and return only allowed fields. |
| EnglishScript application | Own booking rules, calculations, permissions, reasons and changes. Guest checkout, the host desk and a scheduled task all call the same business verbs. |
| Database | Persist records, commitments, deadlines, financial entries and history. Reject duplicate assignments and duplicate event postings even when two requests arrive together. |
| Worker | Process hold expiries, reminders, night close, receipts, simulated payment responses and report exports. Resume unfinished jobs after restart. |

**Existing language support.** The Page library has typed routes, guarded navigation and browser memory. See `tests/test_route_syntax.py`, `docs/PAGE.md` and `docs/WEB.md` in the checkout. Interactive builds can deliver imported source to the client. Package only public presentation chapters there. Keep confidential data, private chapters, provider credentials and enforcement on the server. The proposed HTTP service, identity integration, database adapter and worker are future work. No hotel rule belongs in the compiler.

### Which URL opens which page?

These are proposed Page route patterns. Braces name a typed part of a URL. For example, opening `/desk/rooms/105` should restore the same room panel after a refresh. A booking ID is an opaque reference. Knowing it never grants access. Filters such as date, category, sort and page can go in the query string. Keep guest names, contact details, payment data and credentials out of URLs.

| Area | Page routes | What opens and who can use it |
|---|---|---|
| Public | `/` · `/rooms` · `/availability` · `/policies` | Hotel, categories, public availability and terms. Anyone can search. Show category counts only. |
| Booking | `/book` · `/book/quotes/{quote (text)}` | Party, features, extras, itemized price, hold clock and deposit. Scope the quote to its originating session. Verify the guest before confirming a direct online booking. |
| Sign-in | `/sign-in` · `/verify` · `/recover` · `/invitation` | Sign in, verify a contact, recover access or accept a staff invitation. Show an expired invitation or code with a safe restart action. |
| Personal account | `/account` · `/account/security` · `/account/sessions` | Contact details, preferences, sign-in methods and connected devices. Revoke another session or sign out everywhere. |
| Guest portal | `/me/stays` · `/me/stays/{stay (text)}` · `/me/messages` | View linked stays, make a change request, accept an offer and see a private conversation. |
| Payer | `/me/bills` · `/me/bills/{bill (text)}` | View assigned charges, pay, see return status and download a receipt. The payer may have no room access. |
| Today | `/desk` · `/desk/rooms/{room (whole number)}` · `/desk/handover` | Live board, room panel, arrivals and handover. Restrict details to the person's shift and duties. |
| Inbox | `/desk/inbox` · `/desk/inbox/{thread (text)}` | Assigned conversations, draft replies, deadlines and escalation. |
| Bookings | `/bookings` · `/bookings/new` · `/bookings/view/{booking (text)}` · `/bookings/waitlist` | Calendar, new reservation, stay changes, check-in, keys, checkout and waiting list. |
| Guest directory | `/guests` · `/guests/view/{guest (text)}` | Search by authorized staff, review linked visits, resolve duplicate profiles and manage consent. |
| Operations | `/operations` · `/operations/tasks/{task (text)}` · `/operations/repairs` · `/operations/lost-property` | Personal work queue, inspection, work order, custody record and handoff. |
| Team and supplies | `/operations/rota` · `/operations/services` · `/operations/stock` · `/operations/suppliers` | Shifts, breakfast, parking, deliveries, purchasing and returns. Limit editing by assignment. |
| Money | `/money` · `/money/accounts/{folio (text)}` · `/money/refunds` · `/money/close` | Balances, guest account, credits, returns and end-of-day reconciliation. |
| Finance | `/money/bills` · `/money/bank` · `/money/payroll` · `/money/taxes` · `/money/assets` · `/money/forecast` | Payables, settlement, wages, remittances, equipment, debt and budgets. Check each permission separately. |
| Management | `/management` · `/management/approvals` · `/management/rates` · `/management/reports` | Exceptions, rates, distribution, business performance and exports. Reviewers see their assigned cases only. |
| Administration | `/management/access` · `/management/rules` · `/management/audit` | Invitations, grants, versioned policies, effective dates, decisions and history. Each action has a named permission. |
| Simulation | `/simulation` · `/simulation/runs/{run (text)}` · `/simulation/compare` | Start a copy, pause, change viewpoint, replay and compare. Only participants can open that copy. The controller manages its clock. |

**Navigation and recovery.** Use a public header, a small guest menu and the five staff workspaces. Staff land on their own queue. A housekeeper on a phone sees assigned tasks first. Back returns to the same day, filters and scroll position. Support keyboard use, visible focus, labelled inputs, text alongside status colours and an accessible list alternative to the floor plan.

Every page needs loading, empty, failed, offline and access-expired states. A blank board must never imply that every room is available. Show the time of the last confirmed update. On old data, show what changed and ask before resubmitting. Keep recoverable, non-sensitive drafts only within the current account. Clear private views and caches on sign-out. Provide a safe missing-page screen and a support reference for unexpected errors.

### Accounts and sign-in

**Who is signed in?** An account identifies a person. A guest profile describes a customer. A staff assignment describes work. A guest account on the Money screen is a bill. These have different IDs. One person may be both an employee and a guest. Never merge people automatically because a name or email matches.

| Situation | Proposed flow |
|---|---|
| New online guest | Search anonymously, then enter a one-time code sent to a verified contact. Bind the accepted quote to that session and account. If the hold expired during verification, recheck the offer. |
| Walk-in or partner booking | Let staff create a reservation without an online account. Link it later using a single-use invitation to the recorded contact. A booking reference alone cannot claim a stay. |
| Staff, manager, reviewer or bookkeeper | Invite to a named role with a start date and optional expiry. Require a second factor for staff and privileged external users. No public staff registration or shared reception login. |
| Lost access | Give the same public response whether or not the account exists. Limit repeated attempts and resends. Codes expire after ten real minutes and work once. After recovery, revoke other sessions and notify the verified contact. Privileged recovery requires independent review. |
| Role change or departure | Record the grant or revocation, actor, reason and time. Reassign unfinished tasks and approvals. End affected sessions immediately. Preserve past entries under their original actor. |
| Staff member books a holiday | Switch explicitly to the personal workspace. Recheck access in that context. Staff tools cannot approve the person's own benefit. |

The local walkthrough uses a preconfigured test identity provider and a private test inbox. It lets the presenter open separate, named browser sessions. Disable this provider outside the isolated demo. For a connected deployment, use an established identity service with OpenID Connect and passkeys or another second factor. Keep provider credentials server-side. Provision the first manager through an explicit deployment step. No first visitor becomes an administrator.

**Sessions.** Use a revocable server session and an opaque, host-only cookie over HTTPS with `Secure`, `HttpOnly` and `SameSite=Lax`. Rotate sessions after login and privilege changes. Require a CSRF token and an allowed origin for browser writes. Logout is a server action. Proposed staff limits are 15 minutes idle or 12 hours total. Warn before timeout and lock a shared desk on demand. Require fresh verification for bank detail changes, privileged grants and discretionary refunds. Set guest sessions to expire after 30 minutes idle or 24 hours total. Discard a suspended account’s active sessions on every device. Only return to a validated local page after sign-in.

Authentication, revocation and recovery use real elapsed time. The hotel clock controls quotes, arrival deadlines and scheduled hotel work. Fast-forwarding a weekend cannot expire a real login. Pausing a shift cannot extend a sign-in code.

### Who may do what?

Check the signed-in person, active hotel and run, permission, relationship to the specific record and current business conditions on every request. Deny unlisted access. Apply the same checks to list totals, searches, downloaded files, live updates, exports and actions proposed by AI. The server selects permitted fields before sending a response.

| Person | May do | Must be refused |
|---|---|---|
| Lead guest or delegate | Read the linked stay and make changes within the recorded delegation | Someone else's booking or an expired delegation |
| Occupant or payer | Read their own arrival details or their assigned bill respectively | Other occupants' requests, other payers' charges or changing a stay solely because they paid |
| Host | Manage assigned desk work and apply published refund rules | Approving discretionary compensation or accessing salaries |
| Housekeeping and inspectors | Update assigned work. Record inspection when qualified and independent. | Inspecting one's own cleaning, accessing bills or viewing private correspondence |
| Maintenance and guest services | Handle assigned defects, supplier or delivery tasks within scope | Reading unrestricted guest records or reopening a room without required checks |
| Manager | Approve ordinary exceptions, publish rates and manage permitted staff grants | Approving their own reimbursement, bypassing a second approval or rewriting settled history |
| Independent reviewer | Decide the assigned second approval after fresh verification | Deciding twice as the same person under two roles or viewing unrelated payroll |
| Bookkeeper | Read approved financial reports and export authorized fields | Editing postings, changing bank details or initiating payments |
| Observer, model or worker | Observe an authorized copy, suggest an action, or execute one named scheduled task respectively | Inheriting a manager's powers, switching to live data from a replay or approving a human decision |

A manager's **View as** preview can only narrow their view and is read-only. To demonstrate another employee taking an action, use a separate fictional login in the simulation. Keep the real operator and the simulated actor in the trace. A manager may never manufacture an independent approval by switching roles.

Security design references for implementation review include OWASP's [authentication](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html), [session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html), [request forgery prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) and [authorization](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) guides. The time limits above are proposed hotel settings.

### From a button to a recorded decision

Use a small, versioned HTTP API. Page URLs open views. API reads return authorized data. Commands express an intention such as accepting an offer. The browser cannot supply an authoritative price, actor, role or approval result. Identifiers in these endpoint templates are opaque text except for the numbered room. Read routes never book, pay or approve anything.

| Request | Result |
|---|---|
| `GET /api/v1/session` · `POST /api/v1/session/logout` | Current account, active context, allowed navigation and expiry, or end the session |
| `GET /api/v1/availability` · `POST /api/v1/quotes` | Search by date and party size, then acquire a timed hold |
| `POST /api/v1/quotes/{quote}/confirm` | Confirm once with verified payment evidence, or explain expiry |
| `GET /api/v1/stays/{stay}` · `POST /api/v1/stays/{stay}/requests` | Read the caller's view or open a dated request |
| `POST /api/v1/requests/{request}/offers` · `POST /api/v1/offers/{offer}/accept` | Prepare a checked offer, then accept the current version with consent |
| `POST /api/v1/bookings/{booking}/cancel` · `POST /api/v1/refunds/{refund}/approve` | Apply cancellation terms or decide an authorized exception |
| `POST /api/v1/tasks/{task}/complete` · `POST /api/v1/rooms/{room}/inspect` | Record the work and independently verify readiness |
| `GET /api/v1/decisions/{decision}` · `GET /api/v1/changes` | Inspect a permitted explanation or retrieve changes since an authorized cursor |

Start with short polling while a board is open. Refresh immediately on reconnect or return to a tab. If a cursor expires, reload the permitted records. A new permission check can remove a row as well as add one. Use bounded pages and stable ordering for longer lists.

**Example — accept the 13:30 offer for room 105**

1. The guest submits the offer ID, the version they saw and a unique request key. The server confirms the person still speaks for that stay.
2. The hotel rechecks the next arrival, service times, inspector and latest accepted terms. If the inspector went home, return the changed facts in appropriate language to each person. Do not charge the fee.
3. In one database transaction, reserve the two staff slots, change the departure time, post the $31.50 bill entry, record the decision and enqueue a receipt. Commit all of them or none. Collecting a card payment is separate from posting the bill.
4. If the response is lost, a retry with the same identity, action, key and inputs returns the original authorized result. Reusing the key with different inputs is a conflict. A new key cannot post the same accepted offer a second time.
5. The guest sees the new departure and fee. The cleaner sees a revised task. The host sees both time slots. The next guest's personal information never appears in the reply.

Use `401` for missing sessions, `403` for unavailable actions on visible records, `404` for missing or inaccessible private records, `409` for changed state, `422` for invalid fields and `429` for rate limits. Return a stable reason, helpful message, next permitted action and request ID. A lost connection with an unknown outcome prompts a status check before retry.

### What survives a restart?

Use ordinary relational records for current state and a separate append-only history of accepted changes. Every business row belongs to a hotel and a run. Keep login identities and real sessions outside simulated history. Each editable record has an ID and version. Store money in integer cents with currency, hotel nights as local dates, and instants with an explicit time zone. Record both simulated event time and real processing time.

| Records | Relationships and checks |
|---|---|
| Accounts, verified contacts, role grants, shifts, invitations and sessions | Bind a person to a context for a defined time. Keep a delegate's privileges separate from a payer's. |
| Rooms, holds, bookings, nights, stays and participants | Record one active allocation per room and night, including holds. A provisional assignment can move inside a checked transaction. Confirm by converting the hold. Preserve original terms. |
| Service orders, tasks, staff slots, inspections and work orders | Link each commitment to its stay or room. Prevent overlapping assignments, duplicate inspections for a given task version and a seventh parking space. |
| Guest bills, entries, payments, refunds, supplier bills and payroll | Use balanced entries with unique source references and linked corrections. Store simulated payment references only. Separate payroll access from guest billing. |
| Requests, offers, messages, decisions, rules and approvals | Capture the rule version and permitted evidence references. Record both approvers when required. Keep message content in protected records. |
| Jobs, outgoing messages and payment acknowledgements | Persist the due time, status, attempt count and unique business reference. Record a pending outgoing action in the same transaction as the change it describes. |
| Saved shifts and replay runs | Start from a versioned snapshot with scenario settings and recorded model responses. Allocate new run IDs. Route every copied payment, notification and export to an isolated simulator. |

**Recovery and operations**

- Use transactions and database constraints for competing writes. On contention, reload current facts and retry only safe operations. An approved order and its later bill refer to the same obligation.
- Claim a job for a limited time. After a crash, resume uncompleted work. Deduplicate at the receiving adapter. Reconcile unknown payment outcomes before another attempt. After repeated failures, give a named operator the case and a retry history.
- Store attachments outside the public site. Validate file type and size, isolate unreviewed uploads and recheck access on every download. Keep generated exports private and expire them after 24 real hours.
- Version database changes alongside the application. Test an upgrade on a saved Friday before release. Keep development, demonstration and any future live deployment separate, with different credentials, data and outgoing message destinations.
- Take encrypted daily backups of the database and documents. For a hosted pilot, propose recovery to within 15 minutes of a failure and service restoration within two hours, using continuous database recovery records and versioned file storage. Verify these targets in a restore exercise. Restoring a hotel must never resend receipts or settle payments twice.
- Browser memory may retain display preferences. A disconnected desk shows its last confirmed snapshot with a warning. Queue minimal pending requests in the local desk service when it is available. If the device has no trusted local service, offer a manual handover reference and clearly show **Unsaved**. Never silently persist guest details in browser storage.

### What should be logged?

The host asks **Why did this change?** The operator asks **Did it finish?** The reviewer asks **Who could see or approve it?** Give them separate views tied together by a request ID and, where applicable, a decision ID.

| Record | Contents and audience | Proposed demo retention |
|---|---|---|
| Business history | Event, actor, simulated time, linked stay or account, rule version, reason, approved changes and outcome. Show each reader only the fields they may see. | Life of the fictional run, including corrections |
| Access and security log | Real time, account reference where known, sign-in and recovery outcomes, denied actions, role changes, exports and sensitive approvals. Restricted reviewer access. | 90 real days |
| Operational log | Request ID, route template, response status, duration, worker attempt, error category and deployment version. Operators can trace failures without opening guest records. | 30 real days |
| Model activity | Purpose, model version, timing, cost, outcome and protected replay reference. Link to the decision without copying the prompt into a general log. | 30 real days for diagnostics. Replay evidence follows the saved run. |

For example, a receipt failure can show **Offer accepted · bill posted · receipt pending · retry scheduled**. A retry adds a delivery event. It never repeats the fee. Capture failed access attempts even when the business transaction rolls back.

Use an allowlist of log fields. Exclude credentials, codes, cookies, tokens, card details, guest messages, raw request bodies, salary details and full URLs. Restrict deletion and record access to sensitive audit exports. Apply retention by record class, including backup expiry. When a fictional run is retired, delete its private attachments and replay evidence with it. Keep security logs on their own clock. The demo periods are settings to review before handling real data. See the [OWASP logging guide](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html).

**Operations dashboard.** Report availability, request failures, overdue jobs, conflicting bookings, unresolved payment outcomes, unbalanced journals and the last successful backup and restore test. Alert the duty manager immediately for a financial mismatch or unprotected booking. Send service failures to the operator with a trace reference and instructions for safe recovery. Keep internal health details behind staff access.

### First web milestone and acceptance checks

Build one connected journey first. Start with sign-in, the guest stay, the desk board, room 105, the work queue, the guest bill and the authorized explanation. The remaining URLs are the planned map. Publish each only when its access rules and error states are ready.

| Demonstration | Acceptance condition |
|---|---|
| Guest and host in different browsers | A request appears at the desk. Accepting the reply updates the guest bill and staff tasks without exposing other guests. Refreshing or signing in again preserves the result. |
| Follow a copied private link | Another guest cannot read the stay, infer its existence from a search count, download the receipt or receive updates about it. |
| Revoke an inspector's role during a shift | The open page loses its privileged view. Submitting the old form fails without changing room readiness. |
| Accept twice while two hosts edit the roster | One valid outcome survives. Any stale request gets a useful explanation. A duplicate never creates a second fee or assignment. |
| Stop the worker after the fee posts | The bill remains correct. On restart one receipt reaches the test inbox. The operator can trace the retry. |
| Advance the hotel clock or restore a shift | Business deadlines advance in the selected run. Real sessions and other runs are unaffected. A trial change creates no live charge or message. |
| Restore a backup to an empty environment | Reconcile room assignments, guest balances, audit links and pending work. Measure lost time and recovery duration. Keep outgoing delivery disabled until reconciled. |

## 9. Build order and review decisions

| Stage | Scope | Ready for review when… |
|---|---|---|
| 1 · One busy Friday | Connect the first guest and host pages to sign-in, persistence and decision history. Preload the hotel, room board, inbox, accounts and roster. Support the core stay actions, an itemized tax receipt, a card payout, a cancellation refund and the disputed plumbing invoice. | A human can finish Friday without AI, reconcile the figures above and replay the failed inspection with both departure times. |
| 2 · A week with surprises | Expand the guest portal with account recovery and delegated access. Add guest conversations, group changes, no-shows, pending refunds, failed inspections, unexpected closures, purchasing approvals and a delayed card settlement. | Staff can recover from the staffing gap, overnight group arrival and offline desk. Replaying recorded judgments reproduces the same decisions and balances. |
| 3 · A trading month | Add shifts, payroll, suppliers, extras, partner settlements, taxes, assets, debt, budgets, restricted exports and a backup restore drill. | Reproduce the $3,400 profit and $22,400 available cash example. Trace each figure to records. Reconcile the $21,000 gross payroll and test a reserve transfer. Reconcile the breakfast shortage and compare both festival sales channels. |
| 4 · A year of learning | Add seasonality, renewals, annual budgets, replacement planning, measured outcomes and controlled revisions. | A manager can inspect the comparison, reject or accept a revision, and restore the prior strategy while preserving historical agreements. |

The first day uses a fixed roster. Both the front desk and a signed-in guest can initiate the late checkout request. The full guest portal, conversation automation, staff planner and purchasing tools can wait. All people, money, messages and booking channels are simulated. Real integrations are outside this plan.

### Decisions for our first review

| Question | Recommended starting point | Why it matters |
|---|---|---|
| Who is the player? | A working manager with read-only staff previews and separate demo logins for taking action. | The player experiences the consequences of policy and staffing decisions. |
| What is the first end-to-end web journey? | Two browsers, one late checkout request, one consent, one fee and one receipt. | The smallest useful slice exercises routes, identities, authority, storage, retry and audit. |
| What opens first? | A live two-floor room board with today's work beside it. | One glance should reveal which promises are at risk. |
| What makes the hotel distinctive? | Personal service and reliable room-feature guarantees. | This creates meaningful decisions beyond choosing the highest price. |
| How should time advance? | Pause, step to the next event or run at a chosen speed. Pause on decisions requiring the player. | Both a short demonstration and a longer business simulation remain possible. |
| How much can the AI do? | Start with suggestions. Permit routine actions later through explicit, limited authority. | We can compare manual and assisted shifts against the same business rules. |
| How should we model ownership and taxation? | Begin with an owner-operated mortgaged property and editable fictional Bellwick rules. | We can compare leasing, rate changes and commissions without assuming a real jurisdiction. |
| What should a guest be able to cancel for free? | Through 18:00 the previous day, allow a full room refund. After that, retain at most the first affected night's discounted rate. Show separate deadlines for extras. | Guests can see the cost of a change before accepting it. |
| Which financial limits should we review first? | Start with an 8% net margin target, $10,000 operating minimum, $12,000 replacement fund and $500 single-quote ceiling. | These settings determine which purchases proceed, which require review and when the owner may withdraw earnings. |
| What should the first milestone exclude? | Real integrations, an autonomous pricing engine and self-rewriting strategies. | Prove the hotel works before letting it change how it operates. |

**The first design review should settle the role, opening screen, house rules and financial assumptions.** Then walk through Friday as the host, the housekeeper and the incoming guest. If any of them needs information the plan does not provide, revise the business model before writing the application.
