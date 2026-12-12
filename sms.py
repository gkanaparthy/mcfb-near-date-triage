#!/usr/bin/env python3
"""Automatic texting for in-field partner pickups (Impact Lab, Problem 1).

A partner who had to take 100% of a store's donation texts the food bank's number.
This script reads the text by rules (store ID, food words, pounds, "cold", "keep"),
adds the load to the in-field file, runs triage.py's matcher, and then texts
partners within rules staff approved ahead of time:

  - first-call partners get a heads-up at once ("reply STOP if you can't");
  - other matches get an offer with a reply deadline; NO or no reply moves the
    share to the next choice automatically;
  - the partner who picked up gets the plan, and an update as each partner confirms;
  - anything the rules can't handle (unreadable text, non-food, nobody can take it,
    unknown number) goes to a short "needs a person" list for staff.

Two modes:
    python3 sms.py simulate              # default: sample inbox in, transcript out, no account
    python3 sms.py simulate --require-approval   # every outgoing text waits for a staff tap
    python3 sms.py live                  # Twilio (NOT YET TESTED): polls for texts, sends replies
    python3 sms.py test-send --demo-phone +1XXXXXXXXXX       # one test text to check Twilio settings
    python3 sms.py live --demo-phone +1XXXXXXXXXX --reply-min 2 --poll 5   # demo: one phone plays every partner

Live mode reads TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER from the
environment. Never put them in a file in this repo. Standard library only; no LLM calls.
"""
import argparse
import base64
import contextlib
import csv
import html
import io
import json
import os
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import triage  # noqa: E402  (same folder)
REPLY_MIN = 30          # minutes a partner has to answer an offer (or to STOP a heads-up)
PALLET_LBS = 900        # "2 pallets" in a text = about 1,800 lbs (estimate, flagged)

# Food words partners actually use -> the food bank's categories (first match wins).
CATEGORY_WORDS = [
    ("Non-food", r"non.?food|chair|noodle|furniture|toy|table|decor|pool|sofa|couch|lamp|cleaning|paper towel"),
    ("Deli / prepared", r"deli|sandwich|tray|prepared|salad kit|rotisserie|sushi|wrap"),
    ("Meat / protein", r"meat|chicken|beef|pork|turkey|ham|protein|sausage|fish"),
    ("Dairy", r"dairy|milk|yogurt|yoghurt|cheese|egg|butter|cream"),
    ("Bakery", r"bread|bagel|bakery|pastr|bun|roll|cake|muffin|donut|tortilla"),
    ("Produce", r"produce|fruit|veg|berr|salad|lettuce|banana|apple|potato|onion|tomato|greens|melon"),
    ("Dry grocery", r"canned|can |cereal|pasta|rice|dry|snack|chip|soup|beans"),
]
COLD_DEFAULT = {"Produce": "Refrigerated", "Dairy": "Refrigerated", "Deli / prepared": "Refrigerated",
                "Meat / protein": "Refrigerated", "Bakery": "Dry", "Dry grocery": "Dry"}
UNCHECKED = r"can'?t see|cannot see|unknown|not sure|mixed|unchecked|didn'?t check"


def hhmm(t):
    return t.strftime("%H:%M")


def clock(t):
    return triage.fmt_time(hhmm(t))


# ---------------------------------------------------------------- reading a partner's text

def parse_pickup(body):
    """Return (store_id, lines, unread_parts). Each line: category, storage, est_lbs, kept, basis, checked, note."""
    store = re.search(r"\bS-?(\d{1,3})\b", body, re.I)
    store_id = f"S-{int(store.group(1)):02d}" if store else ""
    text = body[store.end():] if store else body
    parts = [p.strip(" .:!") for p in re.split(r"[,;\n]|\bplus\b|\band\b(?=\s+\d|\s+(?:a|some)\s)", text) if p.strip(" .:!")]
    lines, unread = [], []
    for part in parts:
        low = part.lower()
        cat = next((c for c, rx in CATEGORY_WORDS if re.search(rx, low)), None)
        keep_only = re.search(r"keep(?:ing)?\s+(\d[\d,]*)", low)
        if not cat and keep_only and lines:              # "we keep 60" belongs to the line before
            lines[-1]["kept"] = min(int(keep_only.group(1).replace(",", "")), lines[-1]["est_lbs"])
            continue
        if not cat:
            if re.search(r"\d", low) or len(low) > 3:
                unread.append(part)
            continue
        keep = re.search(r"keep(?:ing)?\s+(\d[\d,]*)", low)
        kept = int(keep.group(1).replace(",", "")) if keep else 0
        rest = low[:keep.start()] + low[keep.end():] if keep else low
        basis = "estimated"
        pal = re.search(r"(\d+(?:\.\d+)?)\s*pallets?", rest)
        lbs = re.search(r"(\d[\d,]*)\s*(?:lbs?|#|pounds?)?", rest)
        if cat == "Non-food":
            est = 0
            basis = "not weighed"
        elif pal:
            est = int(float(pal.group(1)) * PALLET_LBS)
            basis = "estimated from pallets"
        elif lbs:
            est = int(lbs.group(1).replace(",", ""))
        else:
            unread.append(part)
            continue
        storage = "Frozen" if re.search(r"frozen|frz|freezer", low) else (
            "Refrigerated" if re.search(r"\bcold\b|cooler|fridge|refrig", low) else COLD_DEFAULT.get(cat, "Dry"))
        if cat == "Non-food":
            storage = "Non-food"
        lines.append({"category": cat, "storage": storage, "est_lbs": est, "kept": min(kept, est),
                      "basis": basis, "checked": "partial" if re.search(UNCHECKED, low) else "yes",
                      "note": part})
    return store_id, lines, unread


REPLY_RX = re.compile(r"^\s*(yes|y|no|n|stop)\b\s*(?:#|f)?\s*(\d+)?", re.I)


# ---------------------------------------------------------------- the engine

class Engine:
    def __init__(self, as_of, workdir, require_approval, sender, demo_phone=None, demo_partner="P-026",
                 reply_min=REPLY_MIN):
        self.as_of = as_of
        self.demo_phone = demo_phone              # demo: every text goes to this one phone, labeled
        self.demo_partner = demo_partner          # demo: pickups texted from the demo phone come from this partner
        self.reply_min = reply_min
        self.work = workdir
        self.require_approval = require_approval
        self.sender = sender                      # function(phone, body) for live mode, or None
        self.contacts = {r["phone"]: r["partner_id"] for r in triage.read_csv(os.path.join(HERE, "sms", "contacts.csv"))}
        self.phone_of = {p: ph for ph, p in self.contacts.items()}
        self.stores = {}
        for r in triage.read_csv(os.path.join(HERE, "data", "p1_store_pickups_week.csv")):
            self.stores.setdefault(r["store_id"], (r["store_type"], r["store_zip"]))
        self.field_dir = os.path.join(workdir, "field")
        self.run_dir = os.path.join(workdir, "run")
        os.makedirs(self.field_dir, exist_ok=True)
        shutil.copy(os.path.join(HERE, "field", "first_call.csv"), os.path.join(self.field_dir, "first_call.csv"))
        self.field_rows = []
        self.load_count = Counter()
        self.shares = {}                          # code -> share dict
        self.log, self.person = [], []
        self.loads = {}                           # load_id -> {collector, reported, store, codes}

    # ---- messaging
    def send(self, t, partner, body, why):
        phone = self.phone_of.get(partner, "")
        if self.demo_phone:                       # one phone plays every partner: say who it's for
            phone, body = self.demo_phone, f"[to {partner}] {body}"
        status = "sent"
        if self.require_approval:
            status = "queued: staff tap to send"
        elif self.sender and phone:
            status = self.sender(phone, body)
        self.log.append({"time": hhmm(t), "direction": "out", "partner": partner, "phone": phone,
                         "body": body, "action": why, "status": status})

    def need_person(self, t, who, what, why):
        self.person.append({"time": hhmm(t), "who": who, "what": what, "why": why})

    # ---- inbound
    def inbound(self, t, phone, body):
        partner = self.contacts.get(phone)
        if self.demo_phone and phone == self.demo_phone:
            m = REPLY_RX.match(body)
            if m and m.group(2):                  # demo: "YES 4" answers offer 4, whoever it went to
                sh = self.shares.get(f"F{m.group(2)}")
                if sh and sh["partner"]:
                    partner = sh["partner"]
            partner = partner or self.demo_partner
        self.log.append({"time": hhmm(t), "direction": "in", "partner": partner or "unknown", "phone": phone,
                         "body": body, "action": "", "status": "received"})
        if not partner:
            self.need_person(t, phone, body, "Text from a number not in the partner contacts.")
            return
        m = REPLY_RX.match(body)
        if m:
            return self.reply(t, partner, m.group(1).lower(), m.group(2))
        store_id, lines, unread = parse_pickup(body)
        if not lines:
            self.need_person(t, partner, body, "Couldn't read a pickup in this text.")
            self.send(t, partner, "MCFB: Thanks! We couldn't read that one automatically, so a staff member will "
                      "call you shortly. Tip: text the store ID, food and pounds, e.g. \"S-57: bread 900 keep 450, "
                      "produce 900 cold\".", "unreadable text")
            return
        self.new_load(t, partner, store_id, lines, unread)

    def new_load(self, t, partner, store_id, lines, unread):
        self.load_count[partner] += 1
        load_id = f"L-{self.as_of:%m%d}-{partner[2:]}-{self.load_count[partner]:02d}"
        stype, szip = self.stores.get(store_id, ("", ""))
        for i, ln in enumerate(lines, 1):
            self.field_rows.append({
                "load_id": load_id, "reported_at": f"{self.as_of.isoformat()} {hhmm(t)}", "collected_by": partner,
                "how_reported": "text (read automatically)", "store_id": store_id, "store_type": stype,
                "store_zip": szip, "line": i, "category": ln["category"], "storage": ln["storage"],
                "est_lbs": ln["est_lbs"], "kept_by_collector": ln["kept"], "weight_basis": ln["basis"],
                "contents_checked": ln["checked"], "took_all": "yes", "note": ln["note"]})
        if not store_id:
            self.need_person(t, partner, load_id, "No store ID in the text: add it before the daily loads report.")
        for u in unread:
            self.need_person(t, partner, u, f"Part of {load_id} the rules couldn't read.")
        self.write_field()
        rows = self.rerun()
        mine = [r for r in rows if r["load_id"] == load_id]
        self.loads[load_id] = {"collector": partner, "reported": t, "store": store_id, "codes": [], "done": None,
                               "building": True}
        plan = []
        for r in mine:
            what = f"{r['category'].lower()} ~{int(r['lbs_to_place'] or 0):,} lbs"
            if r["status"] == "Kept by collector":
                continue
            if r["status"] == "Needs a person":
                self.need_person(t, partner, f"{load_id}: {r['category']}", r["next_move_detail"])
                plan.append(f"{r['category'].lower()}: staff will call you")
                continue
            code = f"F{len(self.shares) + 1}"
            choices = [r[f"choice{i}_partner"] for i in (1, 2, 3) if r.get(f"choice{i}_partner")]
            ready = t + timedelta(minutes=triage.FIELD_LEAD_MIN)
            sh = {"code": code, "load_id": load_id, "collector": partner, "what": what,
                  "category": r["category"], "storage": r["storage"], "lbs": int(r["lbs_to_place"] or 0),
                  "town": r["pickup_town"], "by": r["must_distribute_by"], "ready": ready,
                  "choices": choices, "idx": -1, "first_call": r["status"] == "Assigned (first call)",
                  "state": "open", "partner": None, "deadline": None,
                  "next_move": r.get("next_move_detail", "") or (
                      f"Send an MCFB refrigerated truck to collect it from {partner}."
                      if r["storage"] != "Dry" or int(r["lbs_to_place"] or 0) >= 500
                      else "Staff call nearby partners or add it to a mobile market."),
                  "history": []}
            self.shares[code] = sh
            self.loads[load_id]["codes"].append(code)
            if choices:
                self.offer_next(t, sh)
                plan.append(f"{sh['what']} -> {sh['partner']} ({'heads-up' if sh['first_call'] and sh['idx'] == 0 else 'asked'})")
            else:
                self.no_taker(t, sh)
                plan.append(f"{sh['what']}: {self.short_next(sh)}")
        self.loads[load_id]["building"] = False
        self.check_done(t, load_id)
        self.send(t, partner, f"MCFB: Thanks for taking all of it{' at ' + store_id if store_id else ''}! "
                  f"Load {load_id}. Plan: " + "; ".join(dict.fromkeys(plan)) + ". We'll text you as partners confirm.",
                  "plan to collecting partner")

    def short_next(self, sh):
        return "MCFB truck will collect" if "MCFB" in sh["next_move"] or "truck" in sh["next_move"] else "staff will call"

    def offer_next(self, t, sh):
        sh["idx"] += 1
        if sh["idx"] >= len(sh["choices"]):
            return self.no_taker(t, sh)
        p = sh["choices"][sh["idx"]]
        sh["partner"], sh["deadline"] = p, t + timedelta(minutes=self.reply_min)
        by = triage.fmt_day(triage.d(sh["by"]), self.as_of) if sh["by"] else "soon"
        where = f"pick up from {sh['collector']} ({sh['town']}) after {clock(sh['ready'])}, hand out by {by}"
        if sh["first_call"] and sh["idx"] == 0:
            sh["state"] = "heads-up"
            self.send(t, p, f"MCFB: Heads-up {sh['code']}: {sh['what']} ({sh['storage'].lower()}) set aside for you "
                      f"under your standing yes. {where[0].upper() + where[1:]}. Reply STOP {sh['code'][1:]} by "
                      f"{clock(sh['deadline'])} if you can't take it.", f"{sh['code']} first-call heads-up")
        else:
            sh["state"] = "offered"
            self.send(t, p, f"MCFB: Offer {sh['code']}: {sh['what']} ({sh['storage'].lower()}), {where}. "
                      f"Reply YES {sh['code'][1:]} or NO {sh['code'][1:]} by {clock(sh['deadline'])}.",
                      f"{sh['code']} offer to choice #{sh['idx'] + 1}")

    def no_taker(self, t, sh):
        sh["state"], sh["partner"] = "needs a person", None
        nm = sh["next_move"] or "No partner in the rules can take it."
        self.need_person(t, sh["collector"], f"{sh['code']} {sh['what']}", nm)
        self.send(t, sh["collector"], f"MCFB: No partner could take {sh['code']} ({sh['what']}) in time. "
                  f"Please hold it: {'an MCFB truck will collect it' if 'truck' in nm else 'staff will call you'}.",
                  f"{sh['code']} no taker")
        self.check_done(t, sh["load_id"])

    def confirm(self, t, sh, how):
        sh["state"] = "confirmed"
        sh["history"].append(f"{hhmm(t)} {sh['partner']} {how}")
        if how == "YES":
            self.send(t, sh["partner"], f"MCFB: Confirmed {sh['code']}, it's yours. {sh['collector']} "
                      f"({sh['town']}) expects you after {clock(sh['ready'])}. Text us if plans change.",
                      f"{sh['code']} confirmed")
        self.send(t, sh["collector"], f"MCFB: {sh['partner']} is taking {sh['code']} ({sh['what']}). "
                  f"Coming after {clock(sh['ready'])}.", f"{sh['code']} update to collecting partner")
        self.check_done(t, sh["load_id"])

    def check_done(self, t, load_id):
        L = self.loads[load_id]
        if L["done"] is None and not L["building"] and all(self.shares[c]["state"] in ("confirmed", "needs a person") for c in L["codes"]):
            L["done"] = t

    def reply(self, t, partner, word, num):
        open_ = [s for s in self.shares.values() if s["partner"] == partner and s["state"] in ("offered", "heads-up")]
        if num:
            open_ = [s for s in open_ if s["code"] == f"F{num}"]
        if len(open_) != 1:
            if not open_:
                self.need_person(t, partner, f"{word.upper()} {num or ''}".strip(), "Reply with no matching open offer.")
                self.send(t, partner, "MCFB: We don't have an open offer under that number for you right now. "
                          "Staff will check.", "reply with no open offer")
            else:
                codes = ", ".join(s["code"][1:] for s in open_)
                self.send(t, partner, f"MCFB: You have more than one open offer ({codes}). Please reply with the "
                          f"number, e.g. YES {open_[0]['code'][1:]}.", "ask which offer")
            return
        sh = open_[0]
        if word in ("yes", "y"):
            return self.confirm(t, sh, "YES")
        sh["history"].append(f"{hhmm(t)} {partner} {word.upper()}")
        self.send(t, partner, f"MCFB: Got it, thanks! We'll find another home for {sh['code']}.",
                  f"{sh['code']} declined")
        self.offer_next(t, sh)

    def tick(self, t):
        """Handle every deadline up to t, earliest first (a re-offer can expire before t too)."""
        while True:
            due = [s for s in self.shares.values()
                   if s["state"] in ("offered", "heads-up") and s["deadline"] and s["deadline"] <= t]
            if not due:
                return
            sh = min(due, key=lambda s: (s["deadline"], int(s["code"][1:])))
            if sh["state"] == "heads-up":               # no STOP in time: the standing yes stands
                self.confirm(sh["deadline"], sh, "standing yes (no STOP)")
            else:
                sh["history"].append(f"{hhmm(sh['deadline'])} {sh['partner']} no reply")
                self.offer_next(sh["deadline"], sh)

    # ---- triage
    def write_field(self):
        cols = ["load_id", "reported_at", "collected_by", "how_reported", "store_id", "store_type", "store_zip",
                "line", "category", "storage", "est_lbs", "kept_by_collector", "weight_basis",
                "contents_checked", "took_all", "note"]
        triage.write_csv(os.path.join(self.field_dir, "field_pickups.csv"), cols, self.field_rows)

    def rerun(self):
        args = argparse.Namespace(as_of=self.as_of.isoformat(), data=os.path.join(HERE, "data"), out=self.run_dir,
                                  field=self.field_dir, reply_by="11:00 AM", print_approved=None)
        with contextlib.redirect_stdout(io.StringIO()):
            triage.run(args)
        return triage.read_csv(os.path.join(self.run_dir, "field_pickups.csv"))

    # ---- outputs
    def write_outputs(self, out):
        os.makedirs(out, exist_ok=True)
        self.log.sort(key=lambda e: e["time"])
        self.person.sort(key=lambda e: e["time"])
        triage.write_csv(os.path.join(out, "sms_log.csv"),
                         ["time", "direction", "partner", "phone", "body", "action", "status"], self.log)
        triage.write_csv(os.path.join(out, "needs_a_person.csv"), ["time", "who", "what", "why"], self.person)
        rows = [{"code": s["code"], "load_id": s["load_id"], "collected_by": s["collector"], "what": s["what"],
                 "final_partner": s["partner"] or "", "state": s["state"], "history": " | ".join(s["history"]),
                 "choices": " > ".join(s["choices"])} for s in self.shares.values()]
        triage.write_csv(os.path.join(out, "assignments.csv"),
                         ["code", "load_id", "collected_by", "what", "final_partner", "state", "history", "choices"], rows)
        with open(os.path.join(out, "transcript.html"), "w", encoding="utf-8") as f:
            f.write(self.transcript_html())
        return rows

    def transcript_html(self):
        esc = lambda x: html.escape(str(x))
        st = Counter(s["state"] for s in self.shares.values())
        auto = sum(1 for e in self.log if e["direction"] == "out")
        loads = "".join(
            f"<div class=k><b>{esc(lid)}</b>{esc(L['collector'])} texted {clock(L['reported'])} · "
            + (f"every share settled by {clock(L['done'])} ({int((L['done'] - L['reported']).total_seconds() // 60)} min)"
               if L["done"] else "still open") + "</div>" for lid, L in self.loads.items())
        threads = defaultdict(list)
        for e in self.log:
            threads[e["partner"]].append(e)
        order = sorted(threads, key=lambda p: threads[p][0]["time"])
        th = []
        for p in order:
            bub = "".join(
                f"<div class='m {'in' if e['direction'] == 'in' else 'out'}'><span>{esc(e['time'])}"
                f"{' · ' + esc(e['action']) if e['action'] else ''}</span>{esc(e['body'])}"
                f"{'<em>' + esc(e['status']) + '</em>' if e['status'] not in ('sent', 'received') else ''}</div>"
                for e in threads[p])
            th.append(f"<section><h3>{esc(p)}</h3>{bub}</section>")
        person = "".join(f"<li><b>{esc(x['time'])} {esc(x['who'])}</b>: {esc(x['what'])} <span class=s>{esc(x['why'])}</span></li>"
                         for x in self.person)
        mode = "every outgoing text waits for a staff tap" if self.require_approval else \
               "texts sent automatically within staff-approved rules"
        return f"""<!doctype html><html><head><meta charset="utf-8"><title>Texting log {self.as_of}</title>
<style>
body {{ font: 14px/1.4 -apple-system, Segoe UI, Roboto, sans-serif; margin: 24px; background: #f4f5f2; color: #17201b; }}
h1 {{ margin: 0; font-size: 22px; }} .s {{ color: #5b6660; }}
.kp {{ display: flex; flex-wrap: wrap; gap: 10px; margin: 14px 0; }}
.k {{ background: #fff; border: 1px solid #dde2de; border-radius: 10px; padding: 10px 14px; }} .k b {{ display: block; }}
.grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 14px; }}
section {{ background: #fff; border: 1px solid #dde2de; border-radius: 12px; padding: 10px 12px; }}
h3 {{ margin: 0 0 8px; font-size: 15px; }}
.m {{ max-width: 88%; padding: 7px 10px; border-radius: 14px; margin: 6px 0; white-space: pre-wrap; }}
.m span {{ display: block; font-size: 11px; opacity: .7; }} .m em {{ display: block; font-size: 11px; color: #b5452c; }}
.in {{ background: #e6ece8; border-bottom-left-radius: 4px; }}
.out {{ background: #12503a; color: #fff; margin-left: auto; border-bottom-right-radius: 4px; }}
ul {{ background: #fff; border: 1px solid #dde2de; border-radius: 12px; padding: 10px 28px; }}
</style></head><body>
<h1>Texting log: in-field pickups</h1>
<div class=s>{self.as_of:%a %b} {self.as_of.day}, {self.as_of.year} · simulated texts · {esc(mode)} · made-up 555 numbers · nothing reaches a real phone</div>
<div class=kp>
<div class=k><b>{len(self.loads)}</b>loads texted in</div>
<div class=k><b>{len(self.shares)}</b>shares to place</div>
<div class=k><b>{st['confirmed']}</b>confirmed automatically</div>
<div class=k><b>{st['needs a person']}</b>need a person</div>
<div class=k><b>{auto}</b>texts sent by the system</div>
<div class=k><b>{len(self.person)}</b>items on the staff list</div>
</div>
<div class=kp>{loads}</div>
<h2>Needs a person</h2><ul>{person or '<li>Nothing.</li>'}</ul>
<h2>Conversations</h2><div class=grid>{''.join(th)}</div>
</body></html>"""


# ---------------------------------------------------------------- modes

def simulate(args):
    as_of = date.fromisoformat(args.as_of)
    work = os.path.join(args.out, "sms")
    if os.path.isdir(work):
        shutil.rmtree(work)
    eng = Engine(as_of, work, args.require_approval, None, args.demo_phone, args.demo_partner, args.reply_min)
    inbox = sorted(triage.read_csv(args.inbox), key=lambda r: r["received_at"])
    for r in inbox:
        t = datetime.combine(as_of, datetime.strptime(r["received_at"], "%H:%M").time())
        eng.tick(t)
        eng.inbound(t, r["from"], r["body"])
    eng.tick(datetime.combine(as_of, datetime.strptime("23:59", "%H:%M").time()))
    rows = eng.write_outputs(work)
    st = Counter(r["state"] for r in rows)
    out_n = sum(1 for e in eng.log if e["direction"] == "out")
    print(f"Simulated texting · {as_of:%a %b} {as_of.day}, {as_of.year}"
          f"{' · REQUIRE APPROVAL (texts queued for a staff tap)' if args.require_approval else ''}")
    print(f"  texts in: {len(inbox)} · texts out: {out_n} · loads: {len(eng.loads)} · shares: {len(rows)}")
    print(f"  confirmed: {st['confirmed']} · needs a person: {st['needs a person']} · still open: "
          f"{st['offered'] + st['heads-up']}")
    for lid, L in eng.loads.items():
        done = f"settled {clock(L['done'])} ({int((L['done'] - L['reported']).total_seconds() // 60)} min)" if L["done"] else "open"
        print(f"    {lid}: texted {clock(L['reported'])}, {done}")
    print(f"  staff list: {len(eng.person)} items -> {work}/needs_a_person.csv")
    print(f"  wrote {work}/: transcript.html, sms_log.csv, assignments.csv, needs_a_person.csv, run/ (triage outputs)")


def twilio_sender():
    sid, tok, frm = (os.environ.get(k) for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"))
    if not (sid and tok and frm):
        sys.exit("Live mode needs TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER in the environment.")
    auth = "Basic " + base64.b64encode(f"{sid}:{tok}".encode()).decode()
    base = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"

    def send(phone, body):
        data = urllib.parse.urlencode({"To": phone, "From": frm, "Body": body}).encode()
        req = urllib.request.Request(base, data=data, headers={"Authorization": auth})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return "sent (" + json.load(r).get("sid", "") + ")"
        except Exception as e:                       # keep running; staff see the failure in the log
            return f"FAILED: {e}"

    def fetch(after):
        q = urllib.parse.urlencode({"To": frm, "DateSent>": after.strftime("%Y-%m-%d"), "PageSize": 100})
        req = urllib.request.Request(f"{base}?{q}", headers={"Authorization": auth})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r).get("messages", [])
    return send, fetch


def live(args):
    """NOT YET TESTED against Twilio. Polls for new texts to the food bank's number and replies."""
    send, fetch = twilio_sender()
    work = os.path.join(args.out, "sms_live")
    if os.path.isdir(work):
        shutil.rmtree(work)
    eng = Engine(date.fromisoformat(args.as_of), work, args.require_approval, send,
                 args.demo_phone, args.demo_partner, args.reply_min)
    seen = {m["sid"] for m in fetch(datetime.utcnow() - timedelta(days=1))}   # ignore texts from before we started
    print(f"Live texting (Twilio), data as of {args.as_of}. Checking every {args.poll}s. Ctrl-C to stop.")
    if args.demo_phone:
        print(f"  DEMO: every text goes to {args.demo_phone}, labeled [to P-xxx]. Pickups texted from it count as "
              f"{args.demo_partner}; reply 'YES 4' / 'NO 4' from it to answer offer 4 as that partner.")
    while True:
        try:
            for m in sorted(fetch(datetime.utcnow() - timedelta(days=1)), key=lambda m: m.get("date_sent", "")):
                if m["sid"] in seen or m.get("direction") != "inbound":
                    continue
                seen.add(m["sid"])
                print(f"  {datetime.now():%H:%M:%S} text from {m['from']}: {m['body']}")
                eng.inbound(datetime.now(), m["from"], m["body"])
        except Exception as e:
            print("  fetch failed:", e)
        eng.tick(datetime.now())
        eng.write_outputs(work)
        time.sleep(args.poll)


def test_send(args):
    """Send one text to check the Twilio settings."""
    if not args.demo_phone:
        sys.exit("Give the phone to text: python3 sms.py test-send --demo-phone +1XXXXXXXXXX")
    send, _ = twilio_sender()
    print(send(args.demo_phone, "MCFB triage: test text. If you got this, live texting is set up."))


def main():
    ap = argparse.ArgumentParser(description="Automatic texting for in-field pickups.")
    ap.add_argument("mode", nargs="?", default="simulate", choices=["simulate", "live", "test-send"])
    ap.add_argument("--as-of", default="2026-12-11")
    ap.add_argument("--inbox", default=os.path.join(HERE, "sms", "inbox_sample.csv"),
                    help="simulated incoming texts: received_at (HH:MM), from, body")
    ap.add_argument("--out", default="out")
    ap.add_argument("--require-approval", action="store_true",
                    help="queue every outgoing text for a staff tap instead of sending")
    ap.add_argument("--demo-phone", help="demo: send every text to this phone (+1...), labeled with the partner")
    ap.add_argument("--demo-partner", default="P-026", help="demo: partner a pickup texted from the demo phone is from")
    ap.add_argument("--reply-min", type=int, default=REPLY_MIN, help="minutes partners have to reply (shorter for demos)")
    ap.add_argument("--poll", type=int, default=60, help="live: seconds between checks for new texts")
    args = ap.parse_args()
    {"simulate": simulate, "live": live, "test-send": test_send}[args.mode](args)


if __name__ == "__main__":
    main()
