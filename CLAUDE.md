# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A one-day hackathon build (Houston Claude Code Impact Lab, Dec 12, 2026) for the Montgomery County Food Bank (MCFB), **Problem 1: near-date food**. Every morning it tells the Retail Sourcing Coordinator which food dies first and which partner agencies can use it in time. `SPEC.md` is the source of truth for the rules; `README.md` is the public/judge-facing description, including "what's real and what's faked". Keep all three (code, SPEC, README) in sync when rules change.

## Commands

No dependencies, no build, no API key; plain Python 3.9+ standard library.

```bash
python3 triage.py                                  # default --as-of 2026-12-11, reads data/, writes out/
python3 triage.py --as-of 2026-12-11 --data DIR --out DIR --reply-by "11:00 AM"
python3 triage.py --print-approved out/triage.csv  # pull sheet from rows staff filled in approved_partner
python3 app.py                                     # local web page (127.0.0.1:8765): inbox/ in, results/<date>_<time>/ out
```

`app.py` + `app_page.html` are a front end only: they run `triage.py` as a subprocess (`--data inbox --out results/<id> --field inbox-or-field/`) and summarize from the output CSVs and the console's reconciliation lines. If you change `triage.py`'s CSV columns, status names, or the `reconciliation:` console lines, update `summarize()` in `app.py`. `inbox/*.csv` and `results/` are gitignored.

There is no test suite. Verify changes by rerunning and checking:
- the console reconciliation line (`matched + covered + no-match + inspect == urgent`). The run calls `sys.exit` before writing outputs if it fails;
- `out/demo.html` (input row → decision, side by side) and `out/warehouse_pull.html`, which must print on **one** landscape page (check with headless Chrome `--print-to-pdf`);
- the no-match path, which the sample data never triggers (everything matches). Exercise it by copying `data/` to a temp dir, setting every `has_cooler` to `no` in `shared_partners.csv`, and running with `--data`/`--out` pointing there.

`out/` is committed on purpose so judges can see results without running anything. Regenerate it before committing.

## Architecture (all in `triage.py`)

One pass in `run()`:

0. **Load**: every export is read through `load_export()`, which checks the columns listed in `REQUIRED_COLUMNS` and exits with a plain message (optional files are skipped with a note). If you read a new column anywhere, add it to `REQUIRED_COLUMNS`. `main()` also turns any `ValueError` from bad values into a plain message.
1. **Morning list**: `build_morning_list()` keeps pallets with `est_days_left <= URGENT_DAYS`, groups them Same-day / Soon / Inspect (≤0 days: never offered), computes `lbs_free` from unpromised cases, and attaches date-trap flags (sorted boxes keep the older donation date; "oldest-first" mis-ranks).
2. **Match**: `candidates_for(pallet, ctx)` is the single matcher for both warehouse pallets and store-direct loads (a load is recognized by `pallet["store_id"]`). Hard filters run first (distribution before `last_good`, `storage_fit`, same-day ≠ "no", same town for stores, storage space and lbs-per-household caps using run-wide counters, `logistics()` timing). Survivors get additive points with a human-readable `score_detail` and `reason`. The no-black-box requirement means every scoring change must also update the reason/score text.
3. **Shared run state** lives in `ctx` (`given`, `used`, `given_lbs` Counters). Warehouse pallets are matched first, then store loads, so fairness and capacity span both. The caller, not `candidates_for`, increments the counters for the #1 pick.
4. **No-match**: `next_move()` falls through mobile market (capped by `MOBILE_MARKET_EXTRA`) → phone push (partners that failed only on logistics) → Houston Food Bank.
5. **Store-direct**: `build_store_loads()` estimates today's perishables per store from the same weekday last week in `p1_store_pickups_week.csv`. Deli means it must go to a distribution today.
6. **In-field**: `build_field_lines()` reads `field/field_pickups.csv` (partner-reported loads) and splits lines into ≤ `FIELD_CHUNK_LBS` shares. Each share carries `pickup_site`, which makes `candidates_for` use partner-to-partner logistics, exclude the collector, and require the same town unless the partner is first-call. Matched after warehouse pallets, before store-direct. It has its own reconciliation (lines and lbs) and writes `field_pickups.csv`, `daily_loads_report.csv` and `offers/FIELD_*`.
7. **First-call**: `read_first_call()` loads `field/first_call.csv` into `ctx["first_call"]`. `first_call_ok()` adds `FIRST_CALL_BONUS` in every way in, and drafts switch to a heads-up via `reply_lines()`.
8. **Outputs**: `triage.csv`, `store_direct.csv`, `no_match.csv`, `inspect.csv`, `offers/*.txt` and `store_offers/*.txt` (only for each #1 match; both folders are wiped each run), `warehouse_pull.html` and `store_direct_today.html` (each must print on one landscape page), `demo.html`, plus the in-field files above.

`--print-approved` reads the staff-edited `triage.csv` (plus `store_direct.csv` from the same folder) and writes `warehouse_pull_APPROVED.html` and `approved_actions.csv`. It uses the `choiceN_when`/`choiceN_how` columns to fill in how and when for the approved partner, so keep those columns when changing the sheet.

Tunable assumptions are module constants at the top (`TODAY_MIN_START`, `TRUCK_MIN_WINDOW_START`, `LBS_PER_HOUSEHOLD_MAX`, etc.). They are listed in the README as assumptions to confirm with MCFB staff; update the README if you change them.

9. **Texting** (`sms.py`): `Engine` reads a partner's text with `parse_pickup()` (rules, no LLM), appends rows to a working `field_pickups.csv` under `out/sms/field/`, reruns `triage.run()` into `out/sms/run/`, and turns each share's choices #1-3 into a sequence of texts with `REPLY_MIN` deadlines (`tick()` handles them earliest first). Replies `YES n` / `NO n` / `STOP n` move shares. Simulated inbox: `sms/inbox_sample.csv`; contacts: `sms/contacts.csv` (made-up 555 numbers). Outputs in `out/sms/`.

## Data

`data/` holds byte-for-byte copies of the organizers' invented sample files (upstream: `github.com/Houston-Claude-Community/impact-labs-december-2026`, `data/`). Don't edit them; `data/README.md` documents every column. Don't invent field names; check headers first. Notable quirks:
- `est_days_left` is the organizers' estimate, blank for non-food. An MCFB shelf-life guide may be added upstream later and should replace it.
- `location` `DOCK` starts with "D", like dry racks. `cold_storage_pallets` can be `0.5`. A partner can appear twice on one day's delivery sheet.
- `p3_delivery_sheets.csv` is a Problem 3 file borrowed as the "truck already going today" signal.
- The calendar has Saturday distributions but no Sundays. The code assumes the dock and trucks run Mon–Fri (`move_day_for`).

`field/` holds our made-up in-field sample (`field_pickups.csv`) and the first-call list (`first_call.csv`). Unlike `data/`, these are ours to edit.

## Hard constraints (set by MCFB; do not violate)

- Read-only: nothing writes to Primarius, the portal, or any system; exports in, files out. `triage.py` only drafts. `sms.py` is the one exception: it texts partners, simulated by default, only within staff-approved standing rules (first-call heads-ups, timed offers to choices #1-3), with `--require-approval` to queue every text for a staff tap. Live Twilio mode is untested and needs the food bank's sign-off.
- A human approves every match and makes every food-safety call (Inspect pallets are never offered).
- IDs, not names: never output the partner `label` column; name owners by role (Retail Sourcing Coordinator), never by person.
- Never silently drop a pallet; the reconciliation check must stay.
- No API keys anywhere, including git history; the pipeline is deliberately rule-based with no LLM calls.
- Don't open the organizers' `data/answer-keys/` (Problem 4; not copied here).
