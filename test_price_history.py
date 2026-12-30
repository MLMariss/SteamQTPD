#!/usr/bin/env python3
"""price_history.py: the log gives back exactly the prices that went in, one file a day is
written once and never touched again, and a failure never stops the price job."""

import json
import random
import sys
import tempfile
import types
import zlib
from pathlib import Path

try:
    import requests                                      # noqa: F401
except ImportError:                                      # price_and_sale needs it only to fetch
    m = types.ModuleType("requests")
    m.Session = lambda: types.SimpleNamespace(headers={})
    sys.modules["requests"] = m

import price_and_sale as P
import price_history as H

FAILED = []


def check(name, cond):
    print(f"  {'PASS ' if cond else 'FAIL '} {name}")
    if not cond:
        FAILED.append(name)


def row(full, price, pct, at=0, **more):
    return {"price_initial": full, "price_final": price, "discount_pct": pct, "scraped_at": at, **more}


GONE = {"price_initial": None, "price_final": None, "discount_pct": 0}

print("\n== prices come back exactly ==")
for full, price, pct, key in ((1499, 1499, 0, None), (1499, 899, 40, "40"), (99, 49, 51, "51+1"), (5999, 1500, 75, "75+1"),
                              (999, 0, 100, "100"), (1000, 748, 25, "25-2"), (1000, 950, 0, "0-50"), (0, 0, 0, None)):
    got = H.sale_key(full, price, pct)
    check(f"${full / 100} at -{pct}% = ${price / 100} is stored as {key}", got == key and H.sale_price(full, got) == (price, pct))
check("ids survive packing", H.pack([730, 10, 400]) == [10, 390, 330])

print("\n== what counts as a change ==")
days = [{"10": row(14.99, 14.99, 0), "20": row(0.99, 0.49, 51), "30": row(9.99, 9.99, 0)},   # 20 is new and on sale
        {"10": row(14.99, 8.99, 40), "20": row(0.99, 0.49, 51)},                              # 10 on sale; 30 missing
        {"10": row(19.99, 11.99, 40), "20": row(0.99, 0.99, 0), "30": dict(GONE)},            # 10 dearer mid-sale; 20 over; 30 unread
        {"10": row(19.99, 9.99, 50), "20": row(0.99, 0.99, 0), "30": dict(GONE, avail="notsold")},   # deeper; 30 delisted
        {"10": row(19.99, 9.99, 50), "20": row(0.99, 0.99, 0), "30": dict(GONE, avail="notsold")},   # nothing
        {"10": row(19.99, 19.99, 0), "20": row(0.99, 0.99, 0), "30": row(4.99, 4.99, 0)}]     # 30 is back
root = Path(tempfile.mkdtemp())
state, lines = {}, []
for n, prices in enumerate(days):
    lines.append(H.changes(state, prices))
    H.apply(state, lines[-1])
check("day 1 holds every price", lines[0] == {"base": {"1499": [10], "99": [20], "999": [30]}, "sale": {"51+1": [20]}})
check("a sale starting is one entry, and a game with no row says nothing", lines[1] == {"sale": {"40": [10]}})
check("a new full price in the same sale, a sale ending, a failed read ignored", lines[2] == {"base": {"1999": [10]}, "end": [20]})
check("a deeper cut and a delisting", lines[3] == {"sale": {"50": [10]}, "off": [30]})
check("no change, no entries", lines[4] == {})
(root / "2026").mkdir()
(root / "2026" / "a.jsonl").write_text("".join(H.dump(100 + n, x) for n, x in enumerate(lines)))
h = H.history(root)
check("a game's history reads back", h[10] == [(100, 1499, 1499, 0), (101, 899, 1499, 40), (102, 1199, 1999, 40), (103, 999, 1999, 50), (105, 1999, 1999, 0)])
check("a delisted game that returned", h[30] == [(100, 999, 999, 0), (103, None, None, 0), (105, 499, 499, 0)])

print("\n== one file a day, written once ==")
root = Path(tempfile.mkdtemp())
D = H.day_of(1798745000)                                 # 31 Dec 2026, 19:23 UTC
start = D * H.DAY + H.DAY_STARTS
check("a day starts at 19:00 UTC", H.day_of(start) == D and H.day_of(start - 1) == D - 1)
check("the file is named after it", H.path_of(D, root) == root / "2026" / "12-31.jsonl")
old = {str(a): row(9.99, 9.99, 0, start - 60) for a in range(1, 101)}
check("prices read before the day began write nothing", H.record(old, start + 60, root) is None and not list(root.rglob("*.jsonl")))
half = {**old, **{str(a): row(9.99, 9.99, 0, start) for a in range(1, 61)}}
check("nor does a pass that got through 60%", H.record(half, start + 60, root) is None)
full = {**old, **{str(a): row(9.99, 9.99, 0, start) for a in range(1, 100)}}
first = H.record(full, start + 3000, root)
check("a full pass writes the day", first == H.path_of(D, root))
check("...without the one price not read that day", len(H.history(root)) == 99)
saved = first.read_bytes()
sale = {str(a): row(9.99, 4.99, 50, start + 3600) for a in range(1, 101)}
check("the next pass that day writes nothing", H.record(sale, start + 7200, root) is None and first.read_bytes() == saved)
later = {k: dict(v, scraped_at=start + 3 * H.DAY) for k, v in sale.items()}
second = H.record(later, start + 3 * H.DAY + 3000, root)
check("after two missed days the next file catches up", H.history(root)[7] == [(D, 999, 999, 0), (D + 3, 499, 999, 50)])
check("...in the new year's folder, and the old file is untouched", second == root / "2027" / "01-03.jsonl" and first.read_bytes() == saved)
quiet = {k: dict(v, scraped_at=start + 4 * H.DAY) for k, v in sale.items()}
check("a day without changes is still marked as checked", json.loads(H.record(quiet, start + 4 * H.DAY + 60, root).read_text()) == {"d": D + 4})

random.seed(1)
state, big = {}, {str(a * 10): row(9.99, 9.99, 0) for a in random.sample(range(1, 450000), 120000)}
H.apply(state, H.changes(state, big))
for a in random.sample(sorted(big), 65000):
    pct = random.choice((20, 25, 30, 40, 50, 50, 60, 75, 80, 90))
    big[a] = row(9.99, 999 * (100 - pct) // 100 / 100, pct)
size = len(zlib.compress(H.dump(1, H.changes(state, big)).encode(), 6))
check(f"65,000 games going on sale in one day take {size / 1024:.0f} KB (150 or less)", size <= 150 * 1024)

print("\n== the lowest price behind the labels ==")
root = Path(tempfile.mkdtemp())
(root / "2026").mkdir()
state = {}


def day(d, **prices):                                    # one log day: g1=(full, price, pct), a sold-out game = None
    rows = {k[1:]: row(*v) if v else dict(GONE, avail="notsold") for k, v in prices.items()}
    line = H.changes(state, rows)
    H.apply(state, line)
    with (root / "2026" / "x.jsonl").open("a") as f:
        f.write(H.dump(d, line))


day(1000, g1=(20, 20, 0), g2=(20, 10, 50), g3=(20, 20, 0), g4=(20, 20, 0), g5=(10, 10, 0), g6=(20, 5, 75), g7=(20, 20, 0))
day(1010, g1=(20, 10, 50), g2=(20, 20, 0), g6=None, g7=(20, 0, 100))
day(1020, g1=(20, 20, 0), g5=(30, 30, 0), g7=(20, 20, 0))
day(1100, g1=(20, 8, 60), g2=(20, 10, 50), g3=(20, 15, 25), g5=(30, 15, 50), g6=(20, 10, 50), g8=(20, 18, 10))
now = {"1": row(20, 8, 60), "2": row(20, 10, 50), "3": row(20, 15, 25), "4": row(20, 20, 0), "5": row(30, 15, 50),
       "6": row(20, 10, 50), "7": row(20, 20, 0), "8": row(20, 18, 10), "9": row(5, 5, 0)}
games = H.history(root)
low = H.lows(now, games)
check("a sale is compared with the ones before it, not with itself", low[1] == (1000, 1019))
check("the same low again", low[2] == (1000, 1009))
check("a first sale has nothing to compare with", low[3] == (0, 1000))
check("nor has a game never on sale in 100 days", low[4] == (0, 1000))
check("an old full price counts", low[5] == (1000, 1019))
check("time off sale does not stretch the last day of a low", low[6] == (500, 1009))
check("a giveaway is not a low", low[7] == (0, 1000))
check("a game first seen on sale, or not on file, says nothing", 8 not in low and 9 not in low)
ended = H.lows({**now, "1": row(20, 20, 0)}, games)
check("a sale over since the last file is history already", ended[1] == (800, 1100))
site, a, back = json.loads(H.low_file(now, games)), 0, {}
for step, cents, d in zip(site["ids"], site["low"], site["day"]):
    a += step
    back[a] = (cents, site["from"] + d)
check("price_low.json holds exactly that", back == low)
files, back = H.chart_files(games), {}
for n, text in files.items():
    doc = json.loads(text)
    for a, flat in doc["g"].items():
        at, back[int(a)] = doc["from"], []
        for i in range(0, len(flat), 4):
            at += flat[i]
            back[int(a)].append((at, None if flat[i + 1] < 0 else flat[i + 1], flat[i + 2] or None, flat[i + 3]))
check("the chart files hold every change", len(files) == 256 and back == games and doc["to"] == 1100)
check("...each game in the file the page asks for", "7" in json.loads(files[0])["g"])

print("\n== the price job ==")
tmp = Path(tempfile.mkdtemp())
P.HERE = tmp
sent = []
P.gitsync = types.SimpleNamespace(commit=lambda paths, msg: sent.append((paths, msg)) or ok)


def fake(prices, now):
    f = tmp / "price_log" / "2026" / "12-31.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("x")
    return f


P.price_history = types.SimpleNamespace(record=fake)
ok = True
P.log_changes({})
check("only the new day's file is committed", sent == [(["price_log/2026/12-31.jsonl"], "price log: 2026-12-31")])
ok = False
P.log_changes({})
check("a day that did not reach main is tried again", not (tmp / "price_log/2026/12-31.jsonl").exists())


def broken(prices, now):
    raise ValueError("bad line")


P.price_history = types.SimpleNamespace(record=broken)
check("a failure does not stop the job", P.log_changes({}) is None)

print(f"\n{len(FAILED)} CHECKS FAILED: {FAILED}" if FAILED else "\nALL CHECKS PASSED")
sys.exit(1 if FAILED else 0)
