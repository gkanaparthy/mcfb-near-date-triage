#!/usr/bin/env python3
"""Near-date morning triage for the Montgomery County Food Bank (Impact Lab, Problem 1).

Reads warehouse/partner exports, ranks the pallets that die first, suggests up to
3 partners for each with plain-word reasons, and writes a sheet staff approve.
Nothing is sent and nothing is written to Primarius. Standard library only.

    python3 triage.py --as-of 2026-12-11
    python3 triage.py --print-approved out/triage.csv   # pull sheet from staff-approved rows
"""
import argparse
import csv
import html
import os
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

URGENT_DAYS = 3          # est_days_left <= this is urgent
SAME_DAY_DAYS = 2        # 1..this = same-day section
LBS_PER_HOUSEHOLD_FLAG = 40    # above this: "large for this site" warning
LBS_PER_HOUSEHOLD_MAX = 100    # above this (incl. pallets already proposed this run): partner is out
TODAY_MIN_START = "12:00"   # today: time to approve, get a YES, and move the food
TRUCK_MIN_WINDOW_START = "10:00"   # earlier trucks leave before staff can get a YES
MOBILE_MARKET_EXTRA = 2     # most extra pallets to add to one mobile market
FAIR_PENALTY = 15           # per pallet already given to a partner in this run
GROUP_ORDER = {"Same-day": 0, "Soon": 1, "Inspect": 2}


# ---------------------------------------------------------------- loading

def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# Columns the tool reads from each export. If a real export renames or drops one,
# the run stops with a plain message instead of a Python traceback.
REQUIRED_COLUMNS = {
    "p1_inventory_on_hand.csv": ["pallet_id", "item_code", "item_description", "category", "storage",
                                 "received_date", "donation_date_on_record", "sorted_on", "est_days_left",
                                 "est_basis", "cases_on_hand", "cases_on_open_orders", "lbs", "location"],
    "shared_partners.csv": ["partner_id", "town", "zip", "gets_food_by", "has_cooler", "has_freezer",
                            "cold_storage_pallets", "dry_storage_pallets", "can_take_same_day_offer"],
    "shared_distribution_calendar.csv": ["date", "partner_id", "distribution_type", "start_time",
                                         "food_drop_time", "expected_households", "pallets_planned", "cancelled"],
    # optional: the feature that needs them is skipped (with a note) if missing
    "p3_delivery_sheets.csv": ["date", "who", "stop_type", "window_given"],
    "p1_store_pickups_week.csv": ["pickup_date", "store_id", "store_type", "store_zip", "chain",
                                  "collected_by", "category_as_entered", "pounds"],
    "shared_zip_codes.csv": ["zip", "town"],
    "triage.csv": ["group", "status", "pallet_id", "item_code", "item_description", "storage", "location",
                   "lbs_on_pallet", "lbs_to_place", "cases_to_place", "approved_partner", "response"],
}


def load_export(folder, name, optional=False):
    """Read an export and check its columns. Returns rows, or None if an optional file is unusable."""
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        if optional:
            print(f"  note: {name} not found in {folder}; skipping the part that uses it.")
            return None
        sys.exit(f"STOPPED: can't find {name} in {folder}.\n"
                 f"Put the morning export there with exactly this name, or use --data to point to its folder.")
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header = [h.strip() for h in (reader.fieldnames or [])]
        missing = [c for c in REQUIRED_COLUMNS.get(name, []) if c not in header]
        if missing:
            msg = (f"{name} is missing column(s): {', '.join(missing)}.\n"
                   f"  Columns found: {', '.join(header) or '(none: is the file empty?)'}\n"
                   f"  If the export renamed a column, rename it back in Excel, or tell whoever maintains this tool.")
            if optional:
                print(f"  note: {msg}\n  Skipping the part that uses {name}.")
                return None
            sys.exit("STOPPED: " + msg)
        reader.fieldnames = header
        return [{k: (v or "").strip() for k, v in r.items() if k is not None} for r in reader]


def d(s):
    return date.fromisoformat(s) if s else None


def num(s, default=0.0):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def fmt_day(dt, as_of):
    if dt == as_of:
        return "today"
    if dt == as_of + timedelta(days=1):
        return "tomorrow (" + dt.strftime("%a") + ")"
    return dt.strftime("%a %b ") + str(dt.day)


def fmt_time(hhmm):
    h, m = map(int, hhmm.split(":"))
    return f"{(h - 1) % 12 + 1}:{m:02d} {'AM' if h < 12 else 'PM'}"


# ---------------------------------------------------------------- step 1: morning list

def build_morning_list(inventory, as_of):
    by_item = defaultdict(list)
    for p in inventory:
        if p["est_days_left"]:
            by_item[p["item_code"]].append(p)

    urgent = []
    for p in inventory:
        if not p["est_days_left"]:
            continue
        days = int(p["est_days_left"])
        if days > URGENT_DAYS:
            continue
        cases = int(num(p["cases_on_hand"]))
        promised = int(num(p["cases_on_open_orders"]))
        free_cases = max(cases - promised, 0)
        lbs = int(num(p["lbs"]))
        lbs_free = round(lbs * free_cases / cases) if cases else lbs
        group = "Inspect" if days <= 0 else ("Same-day" if days <= SAME_DAY_DAYS else "Soon")
        flags = []
        if p["sorted_on"] and p["donation_date_on_record"] < p["received_date"]:
            flags.append(f"Sorted box: donated {p['donation_date_on_record']}, sorted {p['sorted_on']}. "
                         "Donation date is older than the box.")
        # "oldest first" trap: same item, older donation date, but MORE days left
        for o in by_item[p["item_code"]]:
            if (o is not p and o["donation_date_on_record"] < p["donation_date_on_record"]
                    and int(o["est_days_left"]) > days):
                flags.append(f"Oldest-first would pull {o['pallet_id']} first "
                             f"(donated {o['donation_date_on_record']}, {o['est_days_left']} days left).")
                break
        if p["category"] == "Unsorted":
            flags.append("Unsorted contents: check storage needs by eye.")
        if p["est_basis"] != "label":
            flags.append("No label date: days left is a category estimate.")
        urgent.append({
            **p,
            "days": days,
            "group": group,
            "last_good": as_of + timedelta(days=max(days, 1) - 1),
            "cases": cases,
            "promised": promised,
            "free_cases": free_cases,
            "lbs_int": lbs,
            "lbs_free": lbs_free,
            "flags": flags,
        })
    urgent.sort(key=lambda u: (GROUP_ORDER[u["group"]], u["days"], -u["lbs_free"]))
    return urgent


# ---------------------------------------------------------------- step 2: match

def storage_fit(pallet, partner):
    """Return (ok, phrase, capacity)."""
    s = pallet["storage"]
    cold = num(partner["cold_storage_pallets"])
    dry = num(partner["dry_storage_pallets"])
    if pallet.get("needs_freezer") and partner["has_freezer"] != "yes":
        return False, "no freezer for the meat", 0
    if s == "Refrigerated":
        if partner["has_cooler"] != "yes":
            return False, "no cooler", 0
        if cold < 1:
            return False, f"cooler holds only {partner['cold_storage_pallets']} pallet", cold
        extra = " + freezer for the meat" if pallet.get("needs_freezer") else ""
        return True, f"has cooler ({partner['cold_storage_pallets']} pallet(s)){extra}", cold
    if s == "Frozen":
        if partner["has_freezer"] != "yes":
            return False, "no freezer", 0
        if cold < 1:
            return False, f"cold space only {partner['cold_storage_pallets']} pallet", cold
        return True, f"has freezer ({partner['cold_storage_pallets']} cold pallets)", cold
    if dry < 1:
        return False, "no dry storage", dry
    return True, f"dry space for {partner['dry_storage_pallets']} pallet(s)", dry


def move_day_for(dist_date, as_of):
    """Latest weekday on/before the distribution (and not before today) when MCFB can move food.
    Assumption: the dock and trucks run Mon-Fri only."""
    day = dist_date
    while day > as_of and day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def logistics(partner, dist, as_of, truck_today, store=None):
    """Can the food physically get there in time? Returns (ok, how_phrase, fail_phrase)."""
    dist_date = d(dist["date"])
    if dist_date == as_of and dist["start_time"] < TODAY_MIN_START:
        return False, None, f"opens {fmt_time(dist['start_time'])} today, too soon to approve and move food"
    if store:
        return True, f"collects at store {store} today", None
    move = move_day_for(dist_date, as_of)
    dock = partner["gets_food_by"].startswith("Pickup")
    on_truck = partner["partner_id"] in truck_today
    if move > as_of:
        if dock:
            return True, f"picks up at dock {fmt_day(move, as_of)}", None
        return True, f"needs a delivery stop {fmt_day(move, as_of)}", None
    # food has to leave the warehouse today
    if dock:
        return True, "picks up at dock today", None
    window = truck_today.get(partner["partner_id"])
    if window and window[0] < TRUCK_MIN_WINDOW_START:
        return False, None, f"today's truck stop ({window[0]}-{window[1]}) leaves before a YES can come back"
    if window and (dist_date > as_of or window[1] <= dist["start_time"]):
        return True, f"MCFB truck already stops there today ({window[0]}-{window[1]}; confirm with dispatch)", None
    if window:
        return False, None, f"today's truck arrives {window[0]}-{window[1]}, after doors open"
    return False, None, "delivery partner, not on today's truck"


def space_key(pallet):
    return "dry" if pallet["storage"] == "Dry" else "cold"


def candidates_for(pallet, ctx):
    """Rank partners for one pallet (or one store's expected perishables).
    Returns (top 3, partners that failed only on getting the food there)."""
    partners, cal_by_partner, as_of = ctx["partners"], ctx["cal_by_partner"], ctx["as_of"]
    truck_today, given, used, given_lbs = ctx["truck_today"], ctx["given"], ctx["used"], ctx["given_lbs"]
    store = pallet.get("store_id")
    ranked, phone_push = [], []
    for pid, partner in partners.items():
        dists = [r for r in cal_by_partner.get(pid, [])
                 if as_of <= d(r["date"]) <= pallet["last_good"]]
        if not dists:
            continue                                   # filter: no distribution in time
        ok, store_phrase, capacity = storage_fit(pallet, partner)
        if not ok:
            continue                                   # filter: storage
        if used[(pid, space_key(pallet))] + 1 > capacity:
            continue                                   # filter: space already filled this run
        same_day = partner["can_take_same_day_offer"]
        if same_day == "no":
            continue                                   # filter: said no to same-day
        if store and partner["town"] != pallet["town"] and pallet.get("collector") != pid:
            continue                                   # filter: store-direct = same town (or already collects there)
        best, fails = None, []
        for dist in sorted(dists, key=lambda r: (r["date"], r["start_time"])):
            ok, how, fail = logistics(partner, dist, as_of, truck_today, store)
            if ok:
                best = (dist, how)
                break
            fails.append(fail)
        if not best:
            phone_push.append((pid, fails[0]))
            continue                                   # filter: can't get it there
        dist, how = best
        dist_date = d(dist["date"])
        days_out = (dist_date - as_of).days
        hh = max(int(num(dist["expected_households"])), 1)
        per_hh = (pallet["lbs_free"] + given_lbs[pid]) / hh
        if per_hh > LBS_PER_HOUSEHOLD_MAX:
            continue                                   # filter: far too much food for this site

        score, parts = 0, []
        pts = max(30 - 10 * days_out, 0)
        score += pts; parts.append(f"distribution {fmt_day(dist_date, as_of)} +{pts}")
        pts = {"yes": 20, "call first": 10}.get(same_day, 0)
        score += pts; parts.append(f"same-day '{same_day or 'unknown'}' +{pts}")
        if "truck already" in how:
            score += 15; parts.append("truck already going +15")
        if per_hh <= LBS_PER_HOUSEHOLD_FLAG:
            pts = 15
        elif per_hh <= 2 * LBS_PER_HOUSEHOLD_FLAG:
            pts = 5
        else:
            pts = 0
        score += pts; parts.append(f"size {per_hh:.0f} lbs/household +{pts}")
        if capacity >= 2:
            score += 5; parts.append("room for 2+ pallets +5")
        flips = ctx["flips"][pid]
        if flips >= 2:
            pts = min(5 * flips, 15)
            score += pts; parts.append(f"distributes {flips}x this week +{pts}")
        if store:
            if partner["zip"] == pallet["store_zip"]:
                score += 20; parts.append("same ZIP as store +20")
            elif partner["town"] == pallet["town"]:
                score += 10; parts.append("same town as store +10")
            if pallet.get("collector") == pid:
                score += 15; parts.append("already collects here +15")
        if given[pid]:
            score -= FAIR_PENALTY * given[pid]
            parts.append(f"already offered {given[pid]} today -{FAIR_PENALTY * given[pid]}")

        reason = [f"Distributes {fmt_day(dist_date, as_of)} {fmt_time(dist['start_time'])} "
                  f"({dist['distribution_type']}, {hh} households)", store_phrase, how]
        reason.append({"yes": "same-day: yes", "call first": "same-day: call first"}.get(
            same_day, "same-day: unknown"))
        if flips >= 2:
            reason.append(f"distributes {flips}x this week")
        if store:
            if partner["zip"] == pallet["store_zip"]:
                reason.append("same ZIP as the store")
            elif partner["town"] == pallet["town"]:
                reason.append(f"same town ({partner['town']})")
            if pallet.get("collector") == pid:
                reason.append("already collects from this store")
        if per_hh > LBS_PER_HOUSEHOLD_FLAG:
            reason.append(f"large for this site (~{per_hh:.0f} lbs/household)")
        if given[pid]:
            reason.append(f"already offered {given[pid]} pallet(s) today")
        ranked.append({
            "partner_id": pid, "score": score, "score_detail": "; ".join(parts),
            "reason": ", ".join(reason) + ".", "dist": dist, "how": how,
            "same_day": same_day or "unknown",
        })
    ranked.sort(key=lambda c: (-c["score"], c["dist"]["date"], c["partner_id"]))
    return ranked[:3], phone_push


def next_move(pallet, mobile_markets, phone_push, as_of, mm_used):
    for mm in mobile_markets:
        key = (mm["date"], mm["partner_id"])
        if as_of <= d(mm["date"]) <= pallet["last_good"] and mm_used[key] < MOBILE_MARKET_EXTRA:
            mm_used[key] += 1
            return ("Mobile market", f"Add to mobile market at {mm['partner_id']} "
                    f"{fmt_day(d(mm['date']), as_of)} (truck drops {fmt_time(mm['food_drop_time'])}, "
                    f"{mm['pallets_planned']} pallets planned).")
    if phone_push:
        ids = ", ".join(f"{pid} ({why})" for pid, why in phone_push[:4])
        return ("Phone push today", f"Call: {ids}. Each has a distribution in time and the storage "
                "but couldn't get the food by the normal route.")
    return ("Offer out", "Offer to Houston Food Bank or other food banks today.")


# ---------------------------------------------------------------- store-direct

PERISHABLE = ("Deli / prepared", "Bakery", "Produce", "Dairy", "Meat / protein")


def build_store_loads(pickups, as_of, town_of_zip):
    """Expected perishables per store today, from the same weekday last week.
    Deli/prepared lasts ~24 hours, so a store with deli must go to a distribution today."""
    ref = (as_of - timedelta(days=7)).isoformat()
    by_store = defaultdict(list)
    for r in pickups:
        if r["pickup_date"] == ref and r["category_as_entered"] in PERISHABLE and int(num(r["pounds"])) > 0:
            by_store[r["store_id"]].append(r)
    loads = []
    for sid, rows in by_store.items():
        cats = Counter()
        for r in rows:
            cats[r["category_as_entered"]] += int(num(r["pounds"]))
        cold = any(c in cats for c in ("Deli / prepared", "Dairy", "Meat / protein"))
        collector = rows[0]["collected_by"]
        loads.append({
            "store_id": sid, "store_type": rows[0]["store_type"], "store_zip": rows[0]["store_zip"],
            "town": town_of_zip.get(rows[0]["store_zip"], ""), "chain": rows[0]["chain"],
            "collected_by_now": collector,
            "collector": collector.replace("Partner ", "") if collector.startswith("Partner") else None,
            "cats": cats, "lbs_free": sum(cats.values()),
            "storage": "Refrigerated" if cold else "Dry",
            "needs_freezer": "Meat / protein" in cats,
            "last_good": as_of if "Deli / prepared" in cats else as_of + timedelta(days=1),
            "ref_date": ref,
        })
    loads.sort(key=lambda x: (x["last_good"], -x["lbs_free"]))
    return loads


STORE_COLUMNS = [
    "store_id", "store_type", "store_zip", "town", "collected_by_now", "expected_lbs", "expected_mix",
    "needs", "must_distribute_by", "status",
    "choice1_partner", "choice1_reason", "choice1_score", "choice1_when", "choice1_how",
    "choice2_partner", "choice2_reason", "choice2_score", "choice2_when", "choice2_how",
    "choice3_partner", "choice3_reason", "choice3_score", "choice3_when", "choice3_how",
    "next_move", "approved_partner", "response", "staff_notes",
]


def store_offer_text(load, c, as_of, reply_by):
    dist = c["dist"]
    sid = load["store_id"]
    mix = ", ".join(f"{cat.lower()} ~{n:,} lbs" for cat, n in load["cats"].most_common())
    lines = [
        f"Subject: Fresh food to collect from store {sid} today for your {dist['distribution_type'].lower()}",
        "",
        f"Hello {c['partner_id']} team,",
        "",
        f"Store {sid} ({load['store_type']}, {load['town']} {load['store_zip']}) usually donates about "
        f"{load['lbs_free']:,} lbs of fresh food on {as_of:%A}s: {mix}.",
        f"It would go straight from the store to your {dist['distribution_type'].lower()} "
        f"{fmt_day(d(dist['date']), as_of)} at {fmt_time(dist['start_time'])}, without coming through our warehouse.",
        "",
        "Pickup details:",
        "   Address:      [staff: store address]",
        "   Pickup time:  [staff: pickup window agreed with the store]",
        "   Ask for:      [staff: store contact / department]",
        "   Bring:        " + ("a cooler or refrigerated vehicle" if load["storage"] == "Refrigerated" else "a vehicle with room for the load")
        + (", and keep the meat frozen" if load["needs_freezer"] else ""),
    ]
    if load["last_good"] == as_of:
        lines.append("   Note:         includes deli/prepared food, so please hand it out today.")
    lines += [
        "",
        "Can you collect it? Just reply:",
        f"   YES {sid}   to collect it",
        f"   NO {sid}    if you can't",
        f"Please reply by {reply_by}, and if YES, tell us the time you'll be at the store.",
        "If anything changes and you can't make it, call or text us right away so we can send our own truck.",
        "",
        f"After pickup, please text or email the pounds you collected by category (e.g. \"{sid}: produce 600, bakery 450\")",
        "so MCFB gets credit for the food.",
        "",
        "Thank you,",
        "[Staff name], Retail Sourcing, Montgomery County Food Bank",
        "",
        "---- STAFF ONLY, delete before sending ----",
        f"Why this partner: {c['reason']}",
        f"Score: {c['score']} ({c['score_detail']})",
        f"Pounds are an estimate from the same weekday last week ({load['ref_date']}).",
        f"Currently collected by: {load['collected_by_now']}. If the partner says YES, tell the store who is coming.",
        ("Only take this stop off today's MCFB retail truck sheet once the partner has confirmed a pickup time."
         if not load["collector"] else f"Tell {load['collector']} (who collects here now) only once the new partner has confirmed a pickup time."),
        "NO-SHOW CHECK: no pickup time confirmed by 12:00 noon, or the confirmed time passes without pickup ->",
        "call the partner; if there's no answer, send the MCFB truck.",
        "If NO or no reply, offer to choice #2 in store_direct.csv.",
    ]
    return "\n".join(lines) + "\n"


def store_sheet_html(store_results, as_of):
    """One page for the Retail Sourcing Coordinator and dispatch: proposed store -> partner pairs."""
    esc = lambda x: html.escape(str(x))
    rows = []
    for load, top in store_results:
        if not top:
            continue
        c = top[0]
        dist = c["dist"]
        truck = ("MCFB truck: drop after confirm" if not load["collector"]
                 else ("Same partner as now" if load["collector"] == c["partner_id"]
                       else f"Tell {load['collector']} after confirm"))
        rows.append(
            f"<tr><td><b>{esc(load['store_id'])}</b></td><td>{esc(load['store_type'])}</td>"
            f"<td>{esc(load['town'])} {esc(load['store_zip'])}</td><td class=r>{load['lbs_free']:,}</td>"
            f"<td>{'cooler' if load['storage'] == 'Refrigerated' else 'dry'}{'+freezer' if load['needs_freezer'] else ''}</td>"
            f"<td><b>{esc(c['partner_id'])}</b></td>"
            f"<td class=s>{', '.join(esc(x['partner_id']) for x in top[1:]) or '-'}</td>"
            f"<td>{esc(fmt_day(d(dist['date']), as_of))} {fmt_time(dist['start_time'])}</td>"
            f"<td>{esc(truck)}</td><td class=box></td><td class=box></td><td class=box></td><td class=box></td><td class=box></td></tr>")
    total = sum(l["lbs_free"] for l, t in store_results if t)
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Store-direct today</title>
<style>
@page {{ size: letter landscape; margin: 0.3in; }}
body {{ font: 11px/1.3 Arial, Helvetica, sans-serif; color: #000; margin: 16px; }}
@media print {{ body {{ margin: 0; font-size: 9.5px; line-height: 1.15; }} th, td {{ padding: 2px 4px !important; }} h1 {{ font-size: 15px; }} }}
h1 {{ font-size: 18px; margin: 0; }} .meta {{ margin: 2px 0 8px; }} .s {{ color: #444; }}
.banner {{ border: 2px solid #000; padding: 4px 8px; font-weight: bold; margin-bottom: 8px; display: inline-block; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border: 1px solid #000; padding: 4px 5px; text-align: left; vertical-align: top; }}
th {{ background: #ddd; }} td.r {{ text-align: right; }} td.box {{ width: 40px; }}
td:not(.box) {{ white-space: nowrap; }}
</style></head><body>
<h1>Store-direct today: DRAFT</h1>
<div class="meta">As of {as_of:%a %b} {as_of.day}, {as_of.year} · {len(rows)} stores · ~{total:,} lbs (estimated from the same weekday last week) · Food goes store → partner and skips the dock. MCFB still gets the poundage credit.</div>
<div class="banner">DRAFT: proposed partners only. Confirm each YES and a pickup time, tell the store who is coming, and only then drop the truck stop.<br>
NO-SHOW CHECK: no pickup time by 12:00 noon, or a pickup time passes without "Picked up" ticked → call the partner; no answer → send the MCFB truck.</div>
<table><thead><tr><th>Store</th><th>Type</th><th>Town / ZIP</th><th>~Lbs</th><th>Needs</th><th>Proposed partner</th><th>Backups</th><th>Hands out</th>
<th>Truck / current collector</th><th>Partner YES</th><th>Pickup time</th><th>Store told</th><th>Picked up ✓</th><th>Lbs reported</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
</body></html>"""


# ---------------------------------------------------------------- step 4: outputs

def offer_text(p, c, as_of, reply_by):
    dist = c["dist"]
    lines = [
        f"Subject: Food offer for {fmt_day(d(dist['date']), as_of)}: {p['item_description']}, about {p['lbs_free']:,} lbs ({p['pallet_id']})",
        "",
        f"Hello {c['partner_id']} team,",
        "",
        f"MCFB has {p['item_description']} ({p['free_cases']} cases, about {p['lbs_free']:,} lbs, "
        f"{p['storage'].lower()}). It should be handed out by {fmt_day(p['last_good'], as_of)}.",
        f"We thought of you for your {dist['distribution_type'].lower()} "
        f"{fmt_day(d(dist['date']), as_of)} at {fmt_time(dist['start_time'])}.",
        "",
    ]
    if "truck already" in c["how"]:
        lines.append("Our truck is already stopping at your site today, so we can add it to that load.")
    elif "dock" in c["how"]:
        lines.append(f"It would need to be picked up at the MCFB dock {c['how'].split('dock ')[-1]}.")
    else:
        lines.append(f"We would arrange a delivery stop ({c['how'].replace('needs a delivery stop ', '')}).")
    lines += [
        "",
        f"Can you take it? Just reply:",
        f"   YES {p['pallet_id']}   to take it",
        f"   NO {p['pallet_id']}    if you can't",
        f"Please reply by {reply_by} so we can offer it to another partner if needed.",
        "",
        "Thank you,",
        "[Staff name], Retail Sourcing, Montgomery County Food Bank",
        "",
        "---- STAFF ONLY, delete before sending ----",
        f"Why this partner: {c['reason']}",
        f"Score: {c['score']} ({c['score_detail']})",
        "Check the food yourself before offering. If NO or no reply, offer to choice #2 on the triage sheet.",
    ]
    return "\n".join(lines) + "\n"


TRIAGE_COLUMNS = [
    "group", "status", "pallet_id", "item_code", "item_description", "category", "storage",
    "location", "days_left", "last_good_day", "date_basis", "lbs_on_pallet", "cases_promised",
    "cases_to_place",
    "lbs_to_place", "flags",
    "choice1_partner", "choice1_reason", "choice1_score", "choice1_when", "choice1_how",
    "choice2_partner", "choice2_reason", "choice2_score", "choice2_when", "choice2_how",
    "choice3_partner", "choice3_reason", "choice3_score", "choice3_when", "choice3_how",
    "next_move", "next_move_detail",
    "approved_partner", "response", "staff_notes",
]


def pull_sheet_html(rows, title, banner, as_of_label):
    def zone(loc):
        return {"C": 1, "F": 2}.get(loc[:1], 3) if not loc.startswith("DOCK") else 0
    rows = sorted(rows, key=lambda r: (GROUP_ORDER.get(r["group"], 9), r.get("move_sort", ""),
                                       zone(r["location"]), r["location"]))
    body = "".join(
        f"<tr><td class=n>{i}</td><td><b>{html.escape(r['pallet_id'])}</b></td><td>{html.escape(r['location'])}</td>"
        f"<td>{html.escape(r['item_description'])}</td><td class=r>{html.escape(str(r['cases']))}</td>"
        f"<td class=r>{int(r['lbs']):,}</td><td><b>{html.escape(r['partner'])}</b></td>"
        f"<td>{html.escape(r['how'])}</td><td class=box></td><td class=box></td></tr>"
        for i, r in enumerate(rows, 1))
    total = sum(int(r["lbs"]) for r in rows)
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>
@page {{ size: letter landscape; margin: 0.3in; }}
body {{ font: 11px/1.3 Arial, Helvetica, sans-serif; color: #000; margin: 16px; }}
@media print {{ body {{ margin: 0; font-size: 9.5px; line-height: 1.15; }} th, td {{ padding: 2px 4px !important; }} h1 {{ font-size: 15px; }} }}
h1 {{ font-size: 18px; margin: 0; }} .meta {{ margin: 2px 0 8px; }}
.banner {{ border: 2px solid #000; padding: 4px 8px; font-weight: bold; margin-bottom: 8px; display: inline-block; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border: 1px solid #000; padding: 4px 5px; text-align: left; vertical-align: top; }}
th {{ background: #ddd; }} td.r {{ text-align: right; }} td.n {{ text-align: center; font-weight: bold; }}
td.box {{ width: 46px; }}
.foot {{ margin-top: 8px; }}
</style></head><body>
<h1>{html.escape(title)}</h1>
<div class="meta">{html.escape(as_of_label)} &nbsp;·&nbsp; {len(rows)} pallets &nbsp;·&nbsp; {total:,} lbs &nbsp;·&nbsp; Pull in this order (shortest life first, cooler/freezer before dry).</div>
<div class="banner">{html.escape(banner)}</div>
<table><thead><tr><th>#</th><th>Pallet ID</th><th>Location</th><th>Item</th><th>Cases</th><th>Lbs</th>
<th>To partner</th><th>How it goes</th><th>Pulled ✓</th><th>Initials</th></tr></thead>
<tbody>{body}</tbody></table>
<div class="foot">Pull only the cases not already promised to orders. Any pallet that looks or smells off: set aside and tell the office. Do not load.</div>
</body></html>"""


def write_csv(path, columns, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def store_section(store_results, as_of):
    if not store_results:
        return ""
    esc = lambda x: html.escape(str(x))
    matched = [x for x in store_results if x[1]]
    rows = []
    for load, top in store_results:
        mix = ", ".join(f"{c} {n:,}" for c, n in load["cats"].most_common())
        inp = (f"<b>Store {esc(load['store_id'])}</b> {esc(load['store_type'])}<br>"
               f"<span class=m>ZIP {esc(load['store_zip'])} · {esc(load['town'])} · now collected by {esc(load['collected_by_now'])}</span><br>"
               f"expected <b>{load['lbs_free']:,} lbs</b> (last {as_of:%a} {esc(load['ref_date'])})<br><span class=m>{esc(mix)}</span>")
        if top:
            out = (f"<span class='b ok'>Collect direct</span> <span class=m>distribute by {esc(fmt_day(load['last_good'], as_of))}</span><ol>"
                   + "".join(f"<li><b>{esc(c['partner_id'])}</b> ({c['score']}): {esc(c['reason'])}</li>" for c in top) + "</ol>")
        else:
            out = ("<span class='b warn'>Keep on MCFB route</span> No partner in this town can flip it in time."
                   if not load["collector"] else
                   f"<span class='b warn'>Check</span> {esc(load['collector'])} already collects here but has no "
                   "distribution in time (or no storage): should this come to the warehouse instead?")
        rows.append(f"<tr><td>{inp}</td><td class=arrow>→</td><td>{out}</td></tr>")
    lbs = sum(l["lbs_free"] for l, t in matched)
    return (f"<h1 style='margin-top:28px'>Store-direct: skip the dock</h1>"
            f"<div class=m>Fresh deli, bakery, produce, dairy and meat. Expected per store from the same weekday last week. "
            f"Deli/prepared lasts about 24 hours, so it must go to a distribution today. Partners collect at the store. "
            f"MCFB still gets credit for the pounds.</div>"
            f"<div class=kpis><div class=k><b>{len(store_results)}</b>stores giving perishables</div>"
            f"<div class=k><b>{len(matched)}</b>could go store → partner directly</div>"
            f"<div class=k><b>{lbs:,} lbs</b>that would skip the warehouse</div></div>"
            f"<table><thead><tr><th>Input: store pickups, same weekday last week</th><th></th><th>Output: nearby partner who can flip it (staff decide)</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>")


def demo_html(results, counts, as_of, inputs, store_results=()):
    def esc(x):
        return html.escape(str(x))
    rows = []
    for r in results:
        p = r["pallet"]
        inp = (f"<b>{esc(p['pallet_id'])}</b> {esc(p['item_description'])}<br>"
               f"<span class=m>{esc(p['category'])} · {esc(p['storage'])} · {esc(p['location'])}</span><br>"
               f"est_days_left <b>{p['days']}</b> ({esc(p['est_basis'])})<br>"
               f"{p['lbs_int']:,} lbs · {p['cases']} cases · {p['promised']} on open orders<br>"
               f"<span class=m>donated {esc(p['donation_date_on_record'])} · received {esc(p['received_date'])}"
               f"{' · sorted ' + esc(p['sorted_on']) if p['sorted_on'] else ''}</span>")
        status = r["status"]
        badge = {"Matched": "ok", "Covered by orders": "ok", "No match": "warn", "Inspect": "crit"}[status]
        out = f"<span class='b {badge}'>{esc(status)}</span> <span class=m>{esc(p['group'])}</span>"
        if r["choices"]:
            out += "<ol>" + "".join(f"<li><b>{esc(c['partner_id'])}</b> ({c['score']}): {esc(c['reason'])}</li>"
                                    for c in r["choices"]) + "</ol>"
        if r["next_move"]:
            out += f"<div><b>{esc(r['next_move'][0])}:</b> {esc(r['next_move'][1])}</div>"
        if r["status"] == "Covered by orders":
            out += "<div>All cases are already on open orders. Nothing extra to place.</div>"
        if r["status"] == "Inspect":
            out += "<div>Not offered. Staff food-safety check."
            if p["promised"]:
                out += f" <b>{p['promised']} cases are on open orders: check before they ship.</b>"
            out += "</div>"
        if p["flags"]:
            out += "<div class=f>" + "<br>".join("⚠ " + esc(f) for f in p["flags"]) + "</div>"
        out += f"<div class=m>{p['lbs_free']:,} lbs to place · last good day {esc(fmt_day(p['last_good'], as_of))}</div>"
        rows.append(f"<tr><td>{inp}</td><td class=arrow>→</td><td>{out}</td></tr>")
    c = counts
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Triage demo {as_of}</title>
<style>
body {{ font: 14px/1.4 -apple-system, Segoe UI, Roboto, sans-serif; margin: 24px; color: #191919; background: #f6f6f4; }}
h1 {{ margin: 0 0 4px; font-size: 22px; }} .m {{ color: #666; font-size: 12.5px; }}
.kpis {{ display: flex; gap: 10px; margin: 14px 0; flex-wrap: wrap; }}
.k {{ background: #fff; border: 1px solid #e2e2df; border-radius: 10px; padding: 10px 14px; }}
.k b {{ display: block; font-size: 24px; }}
.eq {{ background: #fff; border: 2px solid #0aac23; border-radius: 10px; padding: 10px 14px; font-weight: 600; }}
table {{ border-collapse: separate; border-spacing: 0 8px; width: 100%; }}
td {{ background: #fff; vertical-align: top; padding: 10px 12px; border-top: 1px solid #e2e2df; border-bottom: 1px solid #e2e2df; }}
td:first-child {{ width: 32%; border-left: 1px solid #e2e2df; border-radius: 10px 0 0 10px; }}
td:last-child {{ border-right: 1px solid #e2e2df; border-radius: 0 10px 10px 0; }}
td.arrow {{ width: 20px; color: #999; font-size: 18px; text-align: center; }}
th {{ text-align: left; font-size: 12px; color: #666; text-transform: uppercase; letter-spacing: .5px; }}
ol {{ margin: 6px 0; padding-left: 20px; }} .f {{ margin-top: 6px; font-size: 12.5px; }}
.b {{ font-weight: 700; font-size: 12px; padding: 1px 8px; border-radius: 99px; border: 1px solid; }}
.ok {{ background: #e6f6e9; border-color: #0aac23; }} .warn {{ background: #fff4d6; border-color: #fbb315; }}
.crit {{ background: #fdecec; border-color: #dc3c3d; }}
</style></head><body>
<h1>Morning triage: input → output</h1>
<div class=m>As of {as_of:%a %b} {as_of.day}, {as_of.year} · inputs: {esc(', '.join(inputs))} · invented sample data · nothing has been sent</div>
<div class=kpis>
<div class=k><b>{c['urgent']}</b>urgent pallets (≤ {URGENT_DAYS} days)</div>
<div class=k><b>{c['matched']}</b>matched with reasons</div>
<div class=k><b>{c['covered']}</b>covered by open orders</div>
<div class=k><b>{c['no_match']}</b>no match: next move given</div>
<div class=k><b>{c['inspect']}</b>inspect (at/past date)</div>
<div class="k eq">matched {c['matched']} + covered {c['covered']} + no-match {c['no_match']} + inspect {c['inspect']} = {c['urgent']} ✓</div>
</div>
<table><thead><tr><th>Input: pallet row from the warehouse export</th><th></th><th>Output: what the tool suggests (staff decide)</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
{store_section(store_results, as_of)}
</body></html>"""


# ---------------------------------------------------------------- main

def run(args):
    as_of = d(args.as_of)
    dd = args.data
    inventory = load_export(dd, "p1_inventory_on_hand.csv")
    partners = {p["partner_id"]: p for p in load_export(dd, "shared_partners.csv")}
    calendar = [r for r in load_export(dd, "shared_distribution_calendar.csv") if r["cancelled"] != "yes"]
    truck_today = {}   # partner_id -> (earliest window start, latest window end)
    for r in (load_export(dd, "p3_delivery_sheets.csv", optional=True) or []):
        if r["date"] == args.as_of and r["stop_type"] == "Delivery" and r["window_given"]:
            a, b = r["window_given"].split("-")
            old = truck_today.get(r["who"], (a, b))
            truck_today[r["who"]] = (min(a, old[0]), max(b, old[1]))
    inputs = ["p1_inventory_on_hand.csv", "shared_partners.csv", "shared_distribution_calendar.csv"] + \
             (["p3_delivery_sheets.csv"] if truck_today else [])
    cal_by_partner = defaultdict(list)
    for r in calendar:
        cal_by_partner[r["partner_id"]].append(r)
    mobile_markets = sorted((r for r in calendar if r["distribution_type"] == "Mobile market"),
                            key=lambda r: r["date"])

    urgent = build_morning_list(inventory, as_of)
    week_end = as_of + timedelta(days=6)
    flips = Counter(r["partner_id"] for r in calendar if as_of <= d(r["date"]) <= week_end)
    ctx = {"partners": partners, "cal_by_partner": cal_by_partner, "as_of": as_of,
           "truck_today": truck_today, "flips": flips,
           "given": Counter(), "used": Counter(), "given_lbs": Counter()}
    given, used, given_lbs = ctx["given"], ctx["used"], ctx["given_lbs"]
    mm_used = Counter()
    results = []
    for p in urgent:
        res = {"pallet": p, "choices": [], "next_move": None}
        if p["group"] == "Inspect":
            res["status"] = "Inspect"
        elif p["free_cases"] == 0:
            res["status"] = "Covered by orders"
        else:
            top, phone_push = candidates_for(p, ctx)
            if top:
                res["status"] = "Matched"
                res["choices"] = top
                given[top[0]["partner_id"]] += 1
                used[(top[0]["partner_id"], space_key(p))] += 1
                given_lbs[top[0]["partner_id"]] += p["lbs_free"]
            else:
                res["status"] = "No match"
                res["next_move"] = next_move(p, mobile_markets, phone_push, as_of, mm_used)
        results.append(res)

    counts = {
        "urgent": len(urgent),
        "matched": sum(r["status"] == "Matched" for r in results),
        "covered": sum(r["status"] == "Covered by orders" for r in results),
        "no_match": sum(r["status"] == "No match" for r in results),
        "inspect": sum(r["status"] == "Inspect" for r in results),
    }
    total = counts["matched"] + counts["covered"] + counts["no_match"] + counts["inspect"]
    if total != counts["urgent"]:
        sys.exit(f"RECONCILIATION FAILED: {counts}. Not writing outputs.")

    out = args.out
    os.makedirs(os.path.join(out, "offers"), exist_ok=True)
    for f in os.listdir(os.path.join(out, "offers")):
        if f.endswith(".txt"):
            os.remove(os.path.join(out, "offers", f))

    triage_rows, nomatch_rows, inspect_rows, pull_rows = [], [], [], []
    for r in results:
        p = r["pallet"]
        row = {
            "group": p["group"], "status": r["status"], "pallet_id": p["pallet_id"],
            "item_code": p["item_code"], "item_description": p["item_description"],
            "category": p["category"], "storage": p["storage"], "location": p["location"],
            "days_left": p["days"], "last_good_day": p["last_good"].isoformat(),
            "date_basis": p["est_basis"], "lbs_on_pallet": p["lbs_int"], "cases_promised": p["promised"],
            "cases_to_place": p["free_cases"] if r["status"] != "Inspect" else "",
            "lbs_to_place": p["lbs_free"] if r["status"] != "Inspect" else "",
            "flags": " | ".join(p["flags"]),
        }
        for i, c in enumerate(r["choices"], 1):
            row[f"choice{i}_partner"] = c["partner_id"]
            row[f"choice{i}_reason"] = c["reason"]
            row[f"choice{i}_score"] = c["score"]
            row[f"choice{i}_when"] = f"{c['dist']['date']} {c['dist']['start_time']}"
            row[f"choice{i}_how"] = c["how"]
        if r["next_move"]:
            row["next_move"], row["next_move_detail"] = r["next_move"]
        if r["status"] == "Covered by orders":
            row["next_move_detail"] = "All cases already on open orders. Nothing extra to place."
        if r["status"] == "Inspect":
            row["next_move"] = "Staff food-safety check"
            row["next_move_detail"] = ("Not offered." + (f" {p['promised']} cases on open orders: check before they ship."
                                                         if p["promised"] else ""))
        triage_rows.append(row)
        if r["status"] == "No match":
            nomatch_rows.append(row)
        if r["status"] == "Inspect":
            inspect_rows.append(row)
        if r["status"] == "Matched":
            c = r["choices"][0]
            fn = os.path.join(out, "offers", f"{p['pallet_id']}_{c['partner_id']}.txt")
            with open(fn, "w", encoding="utf-8") as f:
                f.write(offer_text(p, c, as_of, args.reply_by))
            pull_rows.append({
                "group": p["group"], "pallet_id": p["pallet_id"], "location": p["location"],
                "item_description": p["item_description"], "cases": p["free_cases"], "lbs": p["lbs_free"],
                "partner": c["partner_id"] + " (proposed)", "how": c["how"],
                "move_sort": c["dist"]["date"] + c["dist"]["start_time"],
            })

    write_csv(os.path.join(out, "triage.csv"), TRIAGE_COLUMNS, triage_rows)
    write_csv(os.path.join(out, "no_match.csv"), TRIAGE_COLUMNS, nomatch_rows)
    write_csv(os.path.join(out, "inspect.csv"), TRIAGE_COLUMNS, inspect_rows)

    # ---- store-direct: perishables that should skip the dock (matched after warehouse pallets,
    #      so food already on hand gets first call on partner capacity)
    store_rows, store_results = [], []
    pickups = load_export(dd, "p1_store_pickups_week.csv", optional=True)
    zips = load_export(dd, "shared_zip_codes.csv", optional=True) if pickups is not None else None
    if pickups is not None and zips is not None:
        town_of_zip = {z["zip"]: z["town"] for z in zips}
        for load in build_store_loads(pickups, as_of, town_of_zip):
            top, _ = candidates_for(load, ctx)
            if top:
                given[top[0]["partner_id"]] += 1
                used[(top[0]["partner_id"], space_key(load))] += 1
                given_lbs[top[0]["partner_id"]] += load["lbs_free"]
            store_results.append((load, top))
            row = {
                "store_id": load["store_id"], "store_type": load["store_type"], "store_zip": load["store_zip"],
                "town": load["town"], "collected_by_now": load["collected_by_now"],
                "expected_lbs": load["lbs_free"],
                "expected_mix": "; ".join(f"{c} {n}" for c, n in load["cats"].most_common()),
                "needs": ("cooler" if load["storage"] == "Refrigerated" else "dry space")
                         + (" + freezer" if load["needs_freezer"] else ""),
                "must_distribute_by": load["last_good"].isoformat(),
                "status": "Matched" if top else ("Check: partner collects" if load["collector"] else "Keep on MCFB route"),
                "next_move": "" if top else ("No partner can flip it in time: keep on the MCFB retail truck route."
                                             if not load["collector"] else
                                             f"{load['collector']} already collects here but can't flip it today: "
                                             "check whether it should come to the warehouse instead."),
            }
            for i, c in enumerate(top, 1):
                row[f"choice{i}_partner"] = c["partner_id"]
                row[f"choice{i}_reason"] = c["reason"]
                row[f"choice{i}_score"] = c["score"]
                row[f"choice{i}_when"] = f"{c['dist']['date']} {c['dist']['start_time']}"
                row[f"choice{i}_how"] = c["how"]
            store_rows.append(row)
        write_csv(os.path.join(out, "store_direct.csv"), STORE_COLUMNS, store_rows)
        so_dir = os.path.join(out, "store_offers")
        os.makedirs(so_dir, exist_ok=True)
        for f in os.listdir(so_dir):
            if f.endswith(".txt"):
                os.remove(os.path.join(so_dir, f))
        for load, top in store_results:
            if top:
                with open(os.path.join(so_dir, f"{load['store_id']}_{top[0]['partner_id']}.txt"), "w", encoding="utf-8") as f:
                    f.write(store_offer_text(load, top[0], as_of, args.reply_by))
        with open(os.path.join(out, "store_direct_today.html"), "w", encoding="utf-8") as f:
            f.write(store_sheet_html(store_results, as_of))
    label = f"As of {as_of:%a %b} {as_of.day}, {as_of.year}"
    with open(os.path.join(out, "warehouse_pull.html"), "w", encoding="utf-8") as f:
        f.write(pull_sheet_html(pull_rows, "Near-date pull sheet: DRAFT",
                                "DRAFT: not yet approved. Pull only after the office confirms the partner said YES.",
                                label))
    with open(os.path.join(out, "demo.html"), "w", encoding="utf-8") as f:
        f.write(demo_html(results, counts, as_of, inputs, store_results))

    lbs = lambda st: sum(r["pallet"]["lbs_free"] for r in results if r["status"] == st)
    print(f"Near-date triage · {label}")
    print(f"  urgent pallets (<= {URGENT_DAYS} days): {counts['urgent']}")
    print(f"    matched with reasons:  {counts['matched']:>3}  ({lbs('Matched'):,} lbs to place)")
    print(f"    covered by orders:     {counts['covered']:>3}")
    print(f"    no match, next move:   {counts['no_match']:>3}  ({lbs('No match'):,} lbs)")
    print(f"    inspect (at/past date):{counts['inspect']:>4}")
    print(f"  reconciliation: {counts['matched']} + {counts['covered']} + {counts['no_match']} + "
          f"{counts['inspect']} = {total} == {counts['urgent']}  OK")
    print(f"  today's truck stops read: {len(truck_today)} partners")
    print(f"  wrote {out}/: triage.csv, no_match.csv, inspect.csv, offers/ ({counts['matched']} drafts), "
          "warehouse_pull.html, demo.html")
    if store_rows:
        sm = [r for r in store_rows if r["status"] == "Matched"]
        print(f"  store-direct (expected today, from last {as_of:%a} {store_rows and store_results[0][0]['ref_date']}): "
              f"{len(store_rows)} stores, {sum(r['expected_lbs'] for r in store_rows):,} lbs perishables")
        print(f"    a nearby partner could collect at the store: {len(sm)} stores, "
              f"{sum(r['expected_lbs'] for r in sm):,} lbs (skips the dock) -> store_direct.csv, "
              f"store_offers/ ({len(sm)} drafts), store_direct_today.html")
    print("  Nothing was sent. Staff approve in triage.csv / store_direct.csv (approved_partner, response).")


ACTION_COLUMNS = [
    "action", "partner_id", "pallet_or_store", "item_code", "item_description", "cases", "lbs",
    "storage", "pick_from", "how", "hand_out", "partner_response", "staff_check",
]


def chosen(r, partner):
    """(when, how) for the approved partner, if staff picked one of the tool's top 3."""
    for i in (1, 2, 3):
        if r.get(f"choice{i}_partner") == partner:
            return r.get(f"choice{i}_when", ""), r.get(f"choice{i}_how", "")
    return "", ""


def print_approved(args):
    folder = os.path.dirname(os.path.abspath(args.print_approved))
    name = os.path.basename(args.print_approved)
    REQUIRED_COLUMNS.setdefault(name, REQUIRED_COLUMNS["triage.csv"])
    rows = [r for r in load_export(folder, name) if r["approved_partner"]]
    pull, actions = [], []
    for r in rows:
        partner = r["approved_partner"]
        when, how = chosen(r, partner)
        pull.append({
            "group": r["group"], "pallet_id": r["pallet_id"], "location": r["location"],
            "item_description": r["item_description"], "cases": r["cases_to_place"] or "?",
            "lbs": r["lbs_to_place"] or r["lbs_on_pallet"], "partner": partner,
            "how": how or r["response"], "move_sort": when,
        })
        actions.append({
            "action": "Warehouse pallet to partner", "partner_id": partner, "pallet_or_store": r["pallet_id"],
            "item_code": r["item_code"], "item_description": r["item_description"],
            "cases": r["cases_to_place"], "lbs": r["lbs_to_place"], "storage": r["storage"],
            "pick_from": r["location"], "how": how, "hand_out": when, "partner_response": r["response"],
            "staff_check": "" if when else "Partner not in the tool's top 3: fill in how and when",
        })
    store_count = 0
    if os.path.exists(os.path.join(folder, "store_direct.csv")):
        for r in read_csv(os.path.join(folder, "store_direct.csv")):
            partner = (r.get("approved_partner") or "").strip()
            if not partner:
                continue
            when, how = chosen(r, partner)
            store_count += 1
            actions.append({
                "action": "Store-direct pickup", "partner_id": partner, "pallet_or_store": r["store_id"],
                "item_code": "", "item_description": r["expected_mix"], "cases": "",
                "lbs": r["expected_lbs"], "storage": r["needs"],
                "pick_from": f"Store {r['store_id']} ({r['town']} {r['store_zip']})", "how": how,
                "hand_out": when, "partner_response": r.get("response", ""),
                "staff_check": "Estimated lbs: record the actual pounds the partner reports"
                               + ("" if when else "; partner not in the tool's top 3: fill in how and when"),
            })
    write_csv(os.path.join(folder, "approved_actions.csv"), ACTION_COLUMNS, actions)
    path = os.path.join(folder, "warehouse_pull_APPROVED.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(pull_sheet_html(pull, "Near-date pull sheet: APPROVED", "Approved by office staff.",
                                "From " + os.path.basename(args.print_approved)))
    print(f"wrote {path} ({len(pull)} approved pallets)")
    print(f"wrote {os.path.join(folder, 'approved_actions.csv')}: {len(pull)} pallets + {store_count} store pickups, "
          "one row per action, to copy into Primarius by hand (not an import file)")


def main():
    ap = argparse.ArgumentParser(description="Near-date morning triage (read-only; nothing is sent).")
    ap.add_argument("--as-of", default="2026-12-11", help="morning of the export, YYYY-MM-DD")
    ap.add_argument("--data", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
    ap.add_argument("--out", default="out")
    ap.add_argument("--reply-by", default="11:00 AM", help="reply cutoff printed in offer drafts")
    ap.add_argument("--print-approved", metavar="TRIAGE_CSV",
                    help="build the pull sheet from rows staff filled in approved_partner")
    args = ap.parse_args()
    try:
        if args.print_approved:
            print_approved(args)
        else:
            run(args)
    except ValueError as e:
        sys.exit(f"STOPPED: a value in the exports couldn't be read ({e}).\n"
                 "  Check that dates look like 2026-12-11, times like 13:00, and numbers have no text in them.")


if __name__ == "__main__":
    main()
