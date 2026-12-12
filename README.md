# Near-Date Morning Triage

**Team:** FEFO (First Expiry, First Out)
**Problem:** Near-date food (Problem 1)
**Built at:** Houston Claude Code Impact Lab, December 12, 2026

▶ **[Watch the demo video (1:34)](https://cdn.jsdelivr.net/gh/gkanaparthy/mcfb-near-date-triage@91b74718f453d9ff15dc8d4b687ad8e6d7df0bbb/docs/demo-video.mp4)**

**Open the pages live, no install:** [Morning list](https://raw.githack.com/gkanaparthy/mcfb-near-date-triage/main/out/demo.html) · [Warehouse pull sheet](https://raw.githack.com/gkanaparthy/mcfb-near-date-triage/main/out/warehouse_pull.html) · [Store-direct sheet](https://raw.githack.com/gkanaparthy/mcfb-near-date-triage/main/out/store_direct_today.html) · [Texting log](https://raw.githack.com/gkanaparthy/mcfb-near-date-triage/main/out/sms/transcript.html)

![The FEFO morning page: save the exports in a folder, press Run](docs/screenshots/app-morning-page.png)

## In one line

Every morning, this tool tells the Retail Sourcing Coordinator which food dies first and who can take it today.

## Who it's for

**The Retail Sourcing Coordinator** (a role, not a named person). Today, bread, deli and produce that can't wait for the portal's 48-hour order cycle get placed by memory. Someone remembers which pantry might take it and makes calls one at a time; when nobody can, it goes to waste. With this tool, the Coordinator starts the day with a ranked list. Every urgent pallet has up to 3 partners, each with a plain reason. There's a draft message ready to send and a one-page printout for the warehouse lead, who has no screen.

![The problem today](docs/problem-today.png)

## What it does

It reads the morning exports (pallets on hand, partners, distribution calendar, today's truck stops, last week's store pickups), plus any loads partners report from the field during the day, and does five things:

1. **Ranks what dies first.** Pallets with 3 days or less are sorted by days left, then pounds. Same-day food (1–2 days) goes at the top. Food at or past its date goes to a staff food-safety check, never to a partner.
2. **Suggests who can use it in time.** Partners are ruled out if they don't distribute before the food's last good day, lack the cooler or freezer it needs, said no to same-day loads, can't physically get it in time, or are already full. The rest are ranked on visible points. Example reason: *"Distributes today 4:00 PM (Pantry day, 29 households), has cooler (2 pallet(s)), picks up at dock today, same-day: yes, distributes 5x this week."*
3. **Never drops a pallet silently.** Anything nobody can take gets a next move: a mobile market, a phone push, or Houston Food Bank. The counts must add up, or the run stops: **matched + covered + no-match + inspect = urgent**.
4. **Store-direct.** Fresh deli, bakery and produce should skip the warehouse entirely. For each store, it estimates today's perishables from the same weekday last week. It then suggests partners in the same town who can collect at the store and hand the food out in time. MCFB still gets poundage credit when food goes store → agency and bypasses the dock, so the 12,034 lbs that store-direct places on the sample (18,067 without the in-field sample loads, which get partner space first) is credited volume with no warehouse handling.

Matching short-life food isn't "who needs tortillas?" but "who has capacity to flip it today?" Many of the 95 agencies are volunteer-run, which is why a distribution before the food expires is a hard filter, and partners marked "no" to same-day offers are excluded ("call first" and unknown are ranked lower, not excluded).

5. **In-field partner pickups.** Partners must take 100% of a store's donation or lose their spot, so they often end up with more than they can use: mixed boxes, a pallet of yogurt, even pool noodles and patio chairs. The partner texts, calls or sends a photo. Staff (with Claude) log it as rows in `field/field_pickups.csv`, and the same rules find who can collect the rest **from that partner's site**:
   - **First-call partners** (`field/first_call.csv`) have a standing yes for certain food up to a daily amount. They're suggested first (+40) and get a heads-up ("reply STOP if you can't") instead of a question.
   - Lines bigger than about one pallet are split into ~900 lb shares, so one site doesn't get it all.
   - Non-food goes to staff for the non-food list. Food with no taker gets a next move: an MCFB refrigerated truck for cold or big loads, else mobile market, phone push or Houston Food Bank.
   - In-field offers have a 30-minute reply window (the food is sitting in a partner's van), and the collecting partner gets a draft with who's coming for what.
   - Counts must add up here too: **kept + placed + moved = pounds reported**.
   - `daily_loads_report.csv` gives staff one row per store and category to enter into Primarius themselves, with "picked up 100%" for the partner's record.

Nothing is sent and nothing is written to Primarius. Staff approve every match.

![What we're building](docs/what-we-build.png)

## What staff see

All screenshots are from the invented sample data (Friday, Dec 11, 2026). The links open the committed pages in your browser.

**1. The morning page** (`app.py`). Staff save the exports into a folder and press **Run**. The page shows that every pallet is accounted for (48 = 32 + 1 + 0 + 15), what spoils first, and the main files it wrote (the rest under **More files**), with buttons to open, print or open in Excel.

![Morning page results: reconciliation donut, key numbers, what spoils first, output files](docs/screenshots/app-results.png)

**2. The morning list** ([open live](https://raw.githack.com/gkanaparthy/mcfb-near-date-triage/main/out/demo.html)). Every urgent pallet, input on the left and suggestion on the right: the top 3 pantries, each with its reasons as green (strength) and amber (caution) labels. Filters for same-day, inspect, no-match and date-trap flags; tabs for in-field and store-direct.

![Morning list: each pallet with its top 3 pantries and plain reasons](docs/screenshots/demo-page.png)

**3. The warehouse pull sheet** ([open live](https://raw.githack.com/gkanaparthy/mcfb-near-date-triage/main/out/warehouse_pull.html)). One landscape page for the warehouse lead, who has no screen: pull order, rack location, cases, pounds, pantry, and checkboxes.

![Warehouse pull sheet: one printed page with checkboxes](docs/screenshots/warehouse-pull-sheet.png)

**4. The store-direct sheet** ([open live](https://raw.githack.com/gkanaparthy/mcfb-near-date-triage/main/out/store_direct_today.html)). Fresh food that can go straight from a store to a nearby pantry, with backups, the no-show check, and boxes for YES, pickup time and pounds reported.

![Store-direct sheet: store to pantry pickups with a no-show check](docs/screenshots/store-direct-sheet.png)

**5. The texting log** ([open live](https://raw.githack.com/gkanaparthy/mcfb-near-date-triage/main/out/sms/transcript.html)). From `sms.py`, simulated: partners text in a pickup, the tool offers shares to nearby pantries, and staff only see the exceptions.

![Texting log: simulated in-field pickup conversations](docs/screenshots/sms-transcript.png)

## How to try it

You need Python 3.9 or later. Nothing to install, no API key, no internet.

### The easy way: the morning page (no terminal)

Double-click **`Start FEFO.command`** (Mac) or **`Start FEFO.bat`** (Windows), or run `python3 app.py`. A page opens in the browser:

1. **Save the morning exports** into the `inbox/` folder (the page shows the full path, with Copy and Open folder buttons). Each file lights up green as it lands, and the page checks its columns right away. For a demo, press **Load sample exports**.
2. **Run the morning triage**: pick the date and reply-by time, press the button.
3. **Review**: the page shows the reconciliation donut (48 = 32 + 1 + 0 + 15), what spoils first, and the output files. Results go to a new dated folder, `results/<date>_<time>/`, shown on the page.
4. **Approve and print**: open the approval sheet in Excel, fill in `approved_partner`, save, and press **Build the approved pull sheet**.

The page runs `triage.py` unchanged, so the rules, counts and error messages are the same as on the command line. It listens on this computer only (127.0.0.1) and refuses requests from other websites. Exports in `inbox/` and everything in `results/` stay on the computer and are never committed.

### The command line

1. `git clone <this repo> && cd <repo>`
2. `python3 triage.py --as-of 2026-12-11`
3. Open `out/demo.html` to see input and output side by side, and `out/warehouse_pull.html` for the printout.
4. Approve: open `out/triage.csv` in Excel and fill in `approved_partner` and `response` (e.g. `YES 9:40 AM`).
5. After approving (in `triage.csv`, and in `store_direct.csv` for stores), run `python3 triage.py --print-approved out/triage.csv`. It writes:
   - `out/warehouse_pull_APPROVED.html`: the printout for the warehouse lead, approved pallets only;
   - `out/approved_actions.csv`: one row per approved action (partner, pallet or store, item code, cases, lbs, pick-from location, how, hand-out time). It's for copying into Primarius by hand. It is **not** an import file: we don't know whether Primarius can import, or in what format, so that's a question for MCFB.

If an export is missing, renamed a column, or has an unreadable value, the tool stops with a plain message saying which file and column, e.g. `STOPPED: p1_inventory_on_hand.csv is missing column(s): est_days_left`. The truck, store-pickup and ZIP files are optional; without them, that part is skipped with a note.

Console output on the sample data:

```
Near-date triage · As of Fri Dec 11, 2026
  urgent pallets (<= 3 days): 48
    matched with reasons:   32  (20,985 lbs to place)
    covered by orders:       1
    no match, next move:     0  (0 lbs)
    inspect (at/past date):  15
  reconciliation: 32 + 1 + 0 + 15 = 48 == 48  OK
  store-direct (expected today, from last Fri 2026-12-04): 48 stores, 41,552 lbs perishables
    a nearby partner could collect at the store: 18 stores, 12,034 lbs (skips the dock) -> store_direct.csv, store_offers/ (18 drafts), store_direct_today.html
  in-field pickups: 3 loads, 17 lines, 13,860 lbs reported
    assigned to first-call partners:   1
    matched with reasons:             13
    no match, next move:               2
    needs a person (non-food):         1
    kept by the collecting partner:  1,710 lbs
  field reconciliation: kept 1,710 + placed 11,150 + moved 1,000 = 13,860 lbs reported  OK
  Nothing was sent. Staff approve in triage.csv / store_direct.csv / field_pickups.csv (approved_partner, response).
```

Options: `--data DIR`, `--out DIR`, `--field DIR` (folder with `field_pickups.csv` and `first_call.csv`, default `field/`), and `--reply-by "11:00 AM"` (the cutoff printed in morning offer drafts).

### Logging an in-field pickup with Claude

When a partner texts something like *"Picked up 4 pallets at the warehouse club: bread, produce, yogurt and milk, plus pool noodles and 6 patio chairs. We can keep half the bread"*, the Coordinator pastes it into Claude and asks:

> Add this to field/field_pickups.csv as one row per category, using the existing columns. Partner P-026, store S-57, reported 2:10 PM today. Estimate pounds and say they're estimated.

Then rerun `python3 triage.py`. Claude only fills in the rows; the matching is the same rule-based code.

### Automatic texting for in-field pickups (`sms.py`)

Copying partner texts into a sheet by hand is the pain point, so `sms.py` does the texting:

```bash
python3 sms.py simulate                      # sample day of texts in, transcript out, no account needed
python3 sms.py simulate --require-approval   # same, but every outgoing text waits for a staff tap
```

1. **A partner texts the food bank's number** after a pickup, e.g. *"Picked up at S-57: bread 900 keep 450, produce 900 cold, yogurt and milk 900 cold, plus 30 pool noodles and 6 patio chairs"*.
2. **Rules read the text** (store ID, food words, pounds or pallets, "cold"/"frozen", "keep") and add the load to the in-field file. No LLM is used. Anything unreadable gets an automatic "staff will call you" reply and goes on the staff list.
3. **`triage.py`'s matcher runs at once** on the new load.
4. **Texts go out within rules staff approved ahead of time.** First-call partners get a heads-up ("reply STOP 3 if you can't"; no STOP in 30 minutes means yes). Others get an offer ("reply YES 4 or NO 4 by 2:55 PM"). NO or no reply moves the share to the next choice automatically. When no choice is left, it goes to staff, with the next move (usually an MCFB refrigerated truck).
5. **The partner who picked up gets the plan**, then a text as each partner confirms. Replies without a number get "which one?" when a partner has several offers.
6. **Staff only see exceptions**: `out/sms/needs_a_person.csv` (non-food, unreadable texts, unknown numbers, shares nobody took).

On the sample day: 23 texts in, 59 sent by the system, 4 loads, 18 shares. 13 were confirmed with no staff action, 5 went to staff, and the 11-pallet load was settled 55 minutes after the text. Open `out/sms/transcript.html` to see every conversation.

**Demo on a real phone (Twilio trial).** After setting the three variables below in your terminal:

```bash
python3 sms.py test-send --demo-phone +1YOURNUMBER                           # one test text
python3 sms.py live --demo-phone +1YOURNUMBER --reply-min 2 --poll 5          # one phone plays every partner
```

Text the Twilio number a pickup from your phone. Every reply comes back to the same phone, labeled `[to P-049]` and so on; answer `YES 1` / `NO 3` to play the receiving partners. Offers expire after 2 minutes in this mode, so you can show a share rolling to the next partner.

**Live mode (Twilio) is written but NOT yet tested.** `python3 sms.py live` checks for new texts every minute and sends replies through Twilio. It reads `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and `TWILIO_FROM_NUMBER` from the environment; never put them in a file here. Texting the public in the US also needs a carrier registration (A2P 10DLC), which usually takes days; a Twilio trial account can only text phone numbers you verify.

### Outputs (`out/`)

| File | Who uses it |
|---|---|
| `triage.csv` | Retail Sourcing Coordinator: every urgent pallet, its top 3 partners with reasons and scores, warnings, and blank approval columns |
| `offers/<pallet>_<partner>.txt` | Staff send it themselves. Ends with "Reply YES PID… or NO PID…"; if the answer is NO or there's no reply, offer to #2. The staff-only footer shows the score breakdown |
| `warehouse_pull.html` | Warehouse lead, printed: one page with pull order, pallet ID, rack location, cases, lbs, partner, and checkboxes |
| `store_direct.csv` | Retail Sourcing Coordinator: which stores' perishables a nearby partner could collect directly |
| `store_offers/<store>_<partner>.txt` | Staff send it themselves: which store, expected pounds and mix, what vehicle to bring, "Reply YES S-07 / NO S-07", and a request to report pounds collected so MCFB keeps the poundage credit. Staff fill in the store address, pickup time and contact, which aren't in the data |
| `store_direct_today.html` | Retail Sourcing Coordinator and dispatch, printed: each proposed store → partner pair, backups, and which MCFB retail-truck stops to drop once the partner confirms a pickup time. It has boxes for partner YES, pickup time, store told, picked up, and lbs reported, plus a **no-show check**: if no pickup time is confirmed by noon, or a confirmed time passes without pickup, call the partner, and if there's no answer, send the MCFB truck |
| `field_pickups.csv` | Retail Sourcing Coordinator: every line of every partner-reported load, its top 3 partners (first-call marked), next move, and blank approval columns |
| `offers/FIELD_*.txt` | Staff send them: heads-ups for first-call partners, offers for others, and one draft back to the collecting partner with the plan |
| `daily_loads_report.csv` | Staff enter it into Primarius themselves: store, category, pounds, where it went, "picked up 100%", non-food kept out of food pounds |
| `sms/transcript.html`, `sms/sms_log.csv`, `sms/assignments.csv`, `sms/needs_a_person.csv` | From `sms.py`: every simulated text in and out, where each share ended up, and the short list staff still handle |
| `inspect.csv` / `no_match.csv` | Staff: food-safety checks, and pallets with a suggested next move |
| `demo.html` | Everyone: input row → decision, for every pallet and store |
| `approved_actions.csv` (after `--print-approved`) | Retail Sourcing Coordinator: the approved actions in one short list, ready to copy into Primarius by hand |

From the morning page, the same files go to `results/<date>_<time>/` instead of `out/`, one folder per run, so earlier mornings are kept.

## What's real and what's faked

**Works today:**

- The full run from the sample exports to every output, with one command and the count check enforced in code.
- Hard filters: calendar timing (cancelled distributions skipped), cooler/freezer/dry storage, same-day "no", 12:00 cutoff for today's distributions, truck window, storage space, and lbs per household.
- **Date-trap flag:** 14 sorted boxes whose donation date is older than the box get flagged. The tool also names the pallet that "oldest first" would wrongly pull first (e.g. PID487170, donated Dec 7 with 5 days left, gets pulled before PID487154, donated Dec 9 with 1 day left).
- Only the unpromised cases are offered (`cases_on_hand − cases_on_open_orders`).
- **Tested by hand:** a no-match test (all coolers removed: 20 pallets went to no-match, each with a next move, and the counts still added up) and the approval → printout path.
- **The morning page** (`app.py`), tested end to end in Chrome on a Mac: empty folder → files land → column check (a renamed column locks the Run button and names the column) → run → approve → APPROVED sheet. Its numbers match the command line exactly. The Windows launcher (`Start FEFO.bat`) is written but not yet tested on Windows.

**Faked, assumed, or stubbed:**

- **Texting is simulated.** Partner phone numbers (`sms/contacts.csv`) are made-up 555 numbers and the sample day of texts (`sms/inbox_sample.csv`) is invented. Live Twilio mode is written but untested.
- **Automatic sending changes rule 4.** The food bank's rule is that staff approve anything before it reaches a partner. `sms.py` treats staff approving the first-call list and offer rules ahead of time as that approval; `--require-approval` restores a tap per text. The food bank needs to agree to this.
- **The text reader is rule-based**, so unusual wording goes to staff instead of being guessed.

- **In-field pickups are made-up examples** (`field/field_pickups.csv`: 3 loads, including an 11-pallet day and non-food). Weights are partner estimates. The first-call list and its daily amounts (`field/first_call.csv`) are examples for staff to replace.
- **In-field shelf life** by category (deli same day, meat 1 day, bread and produce 2, dairy 3) is our assumption, like `est_days_left`.
- **In-field rules to confirm:** another partner can collect 60 minutes after the report; offers get 30 minutes before choice #2; partners collect from the partner who picked up; above 4,000 lbs left, consider an MCFB truck.
- **Store-direct now shares capacity with in-field loads**, and in-field (food already in hand) goes first, so fewer stores show a store-direct match (18 vs 25 before).

- **Days left** is the sample data's own `est_days_left`, not an MCFB rule. 142 pallets go by category shelf life rather than a label. MCFB's shelf-life guide would replace this.
- **Store-direct volumes are an estimate** taken from the same weekday last week. There's no live store feed.
- **Assumptions to confirm with MCFB staff:**
  - the dock and trucks are closed on weekends;
  - today's truck stops count only if their window starts at 10:00 or later;
  - today's distributions need to start at 12:00 or later;
  - 100 lbs per household is too much for one site;
  - the reply cutoff is 11:00 AM.
- **Fairness** only spreads pallets within one run. There's no history of past offers yet.
- **"Truck already going"** uses `p3_delivery_sheets.csv` (a Problem 3 file) as the stand-in for today's route.
- **Nothing is sent.** The offer drafts are text files.

**Data:** invented sample data from the Impact Lab repo, in `data/`. No real partners, stores or people. Output uses partner and pallet IDs only; partner names (`label`) are never printed.

## How it works

`triage.py` is about 1,400 lines of plain Python with no dependencies. `app.py` (about 400 lines, plus one HTML page) is a local web page on top of it: it runs `triage.py` unchanged and shows the results. The ranking is a deliberate set of rules, not a model, so every suggestion can be explained and checked: each reason and score breakdown is printed. Claude's part is twofold. Claude Code built it with us, from interviewing us on the spec to testing its own output and catching bugs (for example, it first offered food to a pantry whose doors opened at 9 AM). It also built the morning page, took these screenshots and made the demo video. And the Coordinator, who already has Claude, can open `triage.csv` and ask "why P-040 and not P-072?" or "draft this offer in Spanish." No API key is used anywhere.

## What the food bank would need to use this

- **Python 3 on the Coordinator's PC**, installed once by IT. After that, the Coordinator double-clicks `Start FEFO` and never sees a terminal. Or the Coordinator, who already has Claude, gives it the exports and asks it to run `triage.py`.
- **Every morning, from Primarius:** an inventory-on-hand export with the same columns as `p1_inventory_on_hand.csv`. A real best-by/use-by date field would make it much stronger.
- **From Airtable:** the partner list and distribution calendar exports, refreshed weekly.
- **Today's delivery sheet** as a CSV, from Transportation.
- **Store pickup logs** for store-direct.
- **An owner:** the Retail Sourcing Coordinator runs it each morning and approves. The warehouse lead works from the printed sheet. Partners need someone to reply YES/NO, by text or email.
- **Confirmation of the assumptions above**, especially weekend operations and truck cutoffs, from the Transportation Supervisor and Operations.

## What we'd build next

1. **Keep the YES/NO replies as an offer history.** That gives real fairness ("took produce last week") and shows which partners actually flip food fast.
2. **Finish the store-direct loop.** Add MCFB's store list (addresses, pickup windows, contacts) so drafts are complete, use today's actual pickups instead of last week's, and log the pounds partners report back. Fresh deli and bakery food would then go store → pantry the same day and skip the dock entirely.
3. **Map the full agency list to county locations**, so quick-flip routing and truck routes can be planned together. Today the tool only knows ZIP codes and towns.

## Team

- Gautham Kanaparthy
- Chris Molineaux
- Jeremiah Blanchard
- Raissa Evans

See [SPEC.md](SPEC.md) for the full rules.
