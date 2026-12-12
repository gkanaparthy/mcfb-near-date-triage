# SPEC: Near-Date Morning Triage (MCFB Problem 1)

**One line:** Every morning, this tool tells staff which food dies first and who can take it today.
**For:** Retail Sourcing Coordinator, the staff owner who approves the triage sheet and sends offers. **Also used by:** Operations/warehouse leads, who work from the paper printout.
**Run:** `python3 triage.py --as-of 2026-12-11` → writes `out/`. Plain Python standard library only. No API, no keys, no network. Claude Code is how staff ask "why?" about the outputs; it is not used in the pipeline.

## Inputs (exports only; nothing writes to Primarius)
| File | Fields used |
|---|---|
| `p1_inventory_on_hand.csv` | pallet_id, item_code, item_description, category, storage, received_date, donation_date_on_record, sorted_on, date_on_label, est_days_left, est_basis, cases_on_hand, lbs, location, cases_on_open_orders |
| `shared_partners.csv` | partner_id, type, gets_food_by, has_cooler, has_freezer, cold_storage_pallets, dry_storage_pallets, families_per_week, can_take_same_day_offer |
| `shared_distribution_calendar.csv` | date, partner_id, distribution_type, start_time, food_drop_time, expected_households, pallets_planned, cancelled |
| `p3_delivery_sheets.csv` | date, who, stop_type, window_given (today's delivery stops only: the "truck already going" signal) |
| `p1_store_pickups_week.csv` | pickup_date, store_id, store_type, store_zip, collected_by, category_as_entered, pounds (store-direct, below) |
| `shared_zip_codes.csv` | zip, town (store town) |

`label` (the partner name) is never output. Everything is by ID.

## Rules
1. **Urgent** = `est_days_left` ≤ 3 (48 pallets in the sample). Blank `est_days_left` (non-food) = not urgent.
   - **Inspect:** ≤ 0 days (15). Not offered. Goes to a staff food-safety check list.
   - **Same-day:** 1–2 days. Shown at the top: it can't survive the 48-hour portal cycle.
   - **Soon:** 3 days.
   - Order within each group: days left ascending, then **lbs to place** descending.
2. **Lbs to place** = lbs × (cases_on_hand − cases_on_open_orders) / cases_on_hand. If that's 0, the pallet is marked "covered by open orders" and counts as matched.
3. **Last good day** = as-of + est_days_left − 1. This is a conservative assumption: "1 day left" means it goes out today.
4. **Hard filters** (a partner is dropped if any of these fail):
   - It needs a non-cancelled calendar row between as-of and the last good day.
   - Storage fit: Refrigerated → has_cooler=yes and cold_storage_pallets ≥ 1. Frozen → has_freezer=yes and cold_storage_pallets ≥ 1. Dry → dry_storage_pallets ≥ 1.
   - `can_take_same_day_offer` ≠ no.
   - Can the food get there? If the food must leave today (the distribution is today, or on Saturday, when we assume the dock and trucks are closed):
     - A distribution today must start at 12:00 or later, for any partner. That leaves time to approve, get a YES and move the food.
     - Dock-pickup partners pick it up today.
     - Delivery partners qualify only if they are on today's delivery sheet with a window starting at 10:00 or later (earlier trucks leave before a YES comes back) and ending before their doors open.
   - Space left: pallets already proposed to this partner in this run can't exceed its cold or dry pallet capacity.
   - Size: the total lbs proposed to this partner this run must stay at or under 100 lbs per expected household.
5. **Rank the survivors** (each factor has a visible score, so nothing is hidden):
   - soonest distribution;
   - same-day = yes > call first > unknown;
   - MCFB truck already stopping there today;
   - size fit: lbs to place ÷ expected_households, flagged "large for this site" above ~40 lbs/household;
   - fairness: −15 for each pallet already proposed to that partner in this run.

   Points: distribution today +30 / tomorrow +20 / in 2 days +10. Same-day yes +20 / call first +10. Truck +15. Size ≤ 40 lbs/household +15, ≤ 80 +5. Room for 2+ pallets +5. Flip speed: +5 per distribution in the next 7 days, up to +15 (shown as "distributes 3x this week"). Volunteer-run pantries that distribute often can turn food around fastest.
   Show the **top 3**, each with one plain reason, e.g. *"Distributes today 4:00 PM, has cooler, truck already stops there; same-day: yes."*
6. **No-match** (no partner survives the filters). The tool suggests the first move that applies:
   - (a) a mobile market on the calendar before the last good day (food_drop_time, pallets_planned), at most 2 extra pallets per market;
   - (b) a phone push today to partners that had a distribution in time and the storage, but failed only on getting the food there (timing or truck);
   - (c) offer to Houston Food Bank or other food banks.
   The rule that fired is shown. No pallet is dropped silently.
7. **Date trap:** any pallet with `sorted_on` set and `donation_date_on_record` < `received_date` (14 in the sample) is flagged *"sorted box: donation date is older than the food; oldest-first would mis-rank this."* The demo also shows where "oldest donation date first" ordering differs from days-left ordering.

**Reconciliation, printed and checked by the code:** matched (incl. covered) + no-match + inspect = urgent total. The run fails loudly if the counts don't add up.

8. **Store-direct (the main route for fresh food).** Deli/prepared food lasts about 24 hours, and going through the warehouse adds too much time. Partners already collect at stores with box trucks and pickups, and MCFB still gets credit for the pounds.
   - For each store, the expected perishables today are taken from the **same weekday last week**: Deli/prepared, Bakery, Produce, Dairy and Meat. This is an estimate.
   - It must go to a distribution **today if it includes deli**, otherwise today or tomorrow.
   - Same hard filters as warehouse pallets: cooler (+ freezer if there's meat), space left, size, same-day ≠ no, and today's distributions start ≥ 12:00.
   - Partners must be in the **same town** as the store, unless they already collect there. Same ZIP +20, same town +10, already collects here +15.
   - Warehouse pallets are matched first (that food is already on hand), and store loads share the same fairness and space counters.
   - If nobody fits: "keep on the MCFB retail truck route". If a partner already collects there but can't flip it, the row is flagged "check: should this come to the warehouse?"

9. **In-field partner pickups** (`field/field_pickups.csv`, one row per category of a load a partner already picked up and logged by staff from its text, call or photo).
   - The food sits at the collecting partner's site. Other partners must be in the same town, unless they are first-call partners. Their distribution must start at least 60 minutes after the report.
   - Hand out by: deli today, meat +1 day, bakery and produce +2, dairy +3, dry and frozen +7 (our assumption).
   - Lines over 900 lbs are split into near-equal shares. The collecting partner's kept share is recorded, never offered.
   - Non-food → "Needs a person" (non-food list). No taker → MCFB refrigerated truck if cold, 500+ lbs or a big load (over 4,000 lbs left), else rule 6.
   - Matched after warehouse pallets and before store-direct estimates, sharing the same counters.
   - Reconciliation: first-call + matched + no-match + needs a person + kept lines = lines, and kept + placed + moved lbs = reported lbs.
10. **First-call partners** (`field/first_call.csv`: partner, categories, max lbs a day). Applies to every way in. If every category fits and today's lbs stay under the cap: +40 and the reason says "First-call partner (standing yes ...)". Their drafts are heads-ups ("reply STOP if you can't"), not questions.

11. **Automatic texting** (`sms.py`, simulated by default). Incoming texts are read by rules into in-field rows; unreadable ones get a "staff will call you" reply and go to staff. Each share is texted to choice #1: first-call partners get a heads-up (no STOP within 30 minutes = yes), others an offer (YES/NO within 30 minutes). NO or no reply → next choice; none left → staff list with the next move. The collecting partner gets the plan and each confirmation. `--require-approval` queues every text for a staff tap.

## Outputs (`out/`)
- `triage.csv`: one row per urgent pallet. Columns: group, pallet ID, item, lbs to place, days left, date flag, top-3 partner IDs + reasons, and blank `approved_partner` / `response` columns staff fill in.
- `offers/<pallet>_<partner>.txt`: a draft per #1 match. It ends with *"Reply YES PID… or NO PID… by 11:00 AM."* If the reply is NO or there's no answer, staff offer it to #2. Nothing is sent by the tool.
- `warehouse_pull.html`: one printable page with pull order, pallet ID, location, item, lbs, partner ID, and pickup/truck. Ordered by group, then departure time, then location (C/F/D/DOCK).
- After staff fill in `approved_partner`: `python3 triage.py --print-approved out/triage.csv` writes `warehouse_pull_APPROVED.html` (approved rows only) and `approved_actions.csv`. The CSV has one row per approved warehouse pallet or store pickup, with partner, item code, cases, lbs, pick-from location, how, and hand-out time, for copying into Primarius by hand. It isn't an import format; whether Primarius can import a file is an open question for MCFB.
- Input checks: every export is checked for the columns the tool reads (`REQUIRED_COLUMNS`). A missing file or column, or an unreadable value, stops the run with a plain message. The truck, store-pickup and ZIP files are optional.
- `store_direct.csv`: one row per store, with expected lbs and mix, what storage is needed, top 3 nearby partners with reasons, and blank approval columns.
- `store_offers/<store>_<partner>.txt`: a draft per store's #1 partner. It names the store ID, town and ZIP, expected lbs and mix, and the vehicle needed. It ends with *"Reply YES S-07 or NO S-07"* and asks the partner to report the pounds collected (for poundage credit). Staff fill in the address, pickup time and contact (not in the data). The staff-only footer says whether to drop the MCFB retail-truck stop or tell the current collector.
- `store_direct_today.html`: one printable page for the Coordinator and dispatch, with proposed store → partner pairs, backups, truck stops to drop (only once the partner confirms a pickup time), and boxes for partner YES, pickup time, store told, picked up, and lbs reported. No-show rule: if no pickup time is confirmed by 12:00 noon, or a confirmed time passes without pickup, call the partner; if there's no answer, send the MCFB truck.
- `field_pickups.csv` (one row per in-field share, top 3, next move, approval columns), `daily_loads_report.csv` (one row per store and category for staff to enter into Primarius; non-food kept out of food pounds), `offers/FIELD_*.txt` (in-field offers with a 30-minute reply window, plus one draft to the collecting partner).
- `no_match.csv`, `inspect.csv`, and `demo.html`: input rows on the left, decisions on the right, plus the reconciliation counts.

## What a person still decides
Food-safety calls on the inspect list. Approving each match. Sending each message. The final destination.

## Assumptions to confirm with MCFB staff in the room (what we might have missed)
- **The weekend.** The calendar has 16 Saturday distributions and no Sundays. We assume no trucks run and the dock is closed on Saturday, so Saturday matches need a pickup today and storage overnight. Is that right?
- **est_days_left is the data provider's estimate**, not an MCFB rule. 142 pallets use category shelf life, not a label. Which date field do real pallet records hold?
- **One partner, several offers.** Does a partner getting 3 pallets in one day overwhelm a small pantry's volunteers?
- **Pallet splitting.** We offer the whole unpromised remainder of a pallet. Can the warehouse split by case?
- **Reply cutoff time.** 11:00 AM is a placeholder.
- **Allocation history.** Real fairness needs a log of past offers; the `response` column could become that log.
- **The "Unsorted" category.** 7 pallets of unknown contents can't be matched on storage reliably.
- **Owner and handoff.** Who runs this when the Coordinator is out?

## Staff context (Dec 12, from MCFB staff in the room)
- Shelf-stable food stays on the Primarius ordering portal, where agencies order it anytime. This tool only picks it up when a pallet is within 3 days of its date (2 dry-grocery pallets on the sample).
- Perishable and prepared food needs same-day or next-day distribution.
- Fresh H-E-B deli and bakery food should go store → agency directly, not through the warehouse dock. MCFB still gets poundage credit.
- Truck routes are central to moving quick-flip food; mapping agencies to county locations is the next step.

## Out of scope
Writing to Primarius or the portal. Sending messages. The Meal Connect entry step. Live store data: store-direct uses last week's pickups as an estimate. Truck routing and mapping. The open-pantry model. Store addresses, pickup windows and contacts (not in the data; staff fill them in).
Owner (a role, not a person): Retail Sourcing Coordinator.
Waiting on: MCFB's product shelf-life guide, which would replace the category estimates.

## Schedule
Freeze features at 2:15 PM. README and public repo by 2:45. 90-second video by 3:10. Submit a placeholder early and the final before 3:30. Before going public, scan the git history for keys (`git log -p | grep -i key`).
