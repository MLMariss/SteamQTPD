#!/usr/bin/env python3
"""
price_history.py — every price change, in one small file a day (ARCHITECTURE.md §7.1)
====================================================================================
prices.json holds only today's price. This keeps the changes: the day a game's full price moved,
the day a sale started and at what discount, the day it ended.

Built so that years of it stay cheap. What bloats this repository is not the data but REWRITING
it: git keeps every version of a file, and prices.json is saved ~30 times a day. So:

  * one file a day, price_log/<year>/<month>-<day>.jsonl, written once and never touched again.
    History already saved can't be damaged by a later bug, and never costs anything again.
  * only what changed, grouped by the new value. 60,000 games starting a sale on the same day are
    a few dozen lists of appids, about 1.7 bytes a game.
  * no summaries and no per-game files here. Anything a page needs is built from this log.

Measured on 29 Jun - 30 Dec 2026 (124,840 games, three big sales): about 2 MB a year.

A line is one day:
  {"d": 20817,                        days since 1970
   "base": {"1499": [ids]},           full price is now $14.99 (or the game is new here)
   "sale": {"40": [ids],              on sale at -40%, price = full price less 40%, rounded down
            "51+1": [ids]},           ... and 1 cent more, where Steam rounded up
   "end":  [ids],                     back to full price
   "off":  [ids]}                     no price of its own any more (delisted, or only in a bundle)
Ids are sorted appids, each stored as the step from the one before it.

A "day" runs from 19:00 UTC to 19:00 UTC. Steam changes prices at 17:00 UTC (18:00 in winter), so
the first full pass after 19:00 sees the whole day's change settled. A sale that starts and ends
between two of those passes is missed.

price_and_sale.py calls record() after every pass and is the only writer. pages.yml builds
what the page needs from the log each time it publishes, and none of it is ever committed:
price_low.json, the lowest price behind the label under each price, and price_hist/, every game's
changes for the chart that opens from the label.

  python price_history.py 292030         print one game's history
  python price_history.py --site _site   write the page's files into that folder
"""

import json
import sys
from datetime import datetime, timezone
from itertools import accumulate
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "price_log"
DAY = 86400
DAY_STARTS = 19 * 3600             # UTC, see above
COMPLETE = 0.95                    # share of prices read since then before the day is written
NO_SALE_DAYS = 90                  # "no sale seen" needs this long a look at the game
CHART_FILES = 256                  # price_hist/<n>.json, n = appid // 10 % 256 (index.html PH_FILES)


def day_of(ts):
    return int(ts - DAY_STARTS) // DAY


def path_of(day, root=ROOT):
    return root / datetime.fromtimestamp(day * DAY, timezone.utc).strftime("%Y/%m-%d.jsonl")


def sale_key(full, price, pct):
    """The discount as the log stores it, None at full price. Any gap between the real price and
    "full price less pct, rounded down" is kept, so the exact price always comes back."""
    if price == full and not pct:
        return None
    extra = price - full * (100 - pct) // 100
    return f"{pct}{extra:+d}" if extra else str(pct)


def sale_price(full, key):
    """(price, pct) for a sale_key()."""
    if key is None:
        return full, 0
    at = max(key.find("+"), key.find("-"))
    pct, extra = (int(key[:at]), int(key[at:])) if at > 0 else (int(key), 0)
    return full * (100 - pct) // 100 + extra, pct


def pack(ids):
    ids = sorted(ids)
    return [b - a for a, b in zip([0] + ids, ids)]


def read_log(root=ROOT):
    """Every day in the log, oldest first."""
    lines = (json.loads(line) for f in root.glob("*/*.jsonl")
             for line in f.read_text(encoding="utf-8").splitlines())
    return sorted(lines, key=lambda x: x["d"])


def apply(state, line):
    """Move `state` ({appid: (full price, sale key)}) on by one day. Returns the appids touched."""
    touched = set()
    for full, ids in line.get("base", {}).items():
        for a in accumulate(ids):
            state[a] = (int(full), state[a][1] if a in state else None)
            touched.add(a)
    for key, ids in [*line.get("sale", {}).items(), (None, line.get("end", []))]:
        for a in accumulate(ids):
            state[a] = (state[a][0], key)
            touched.add(a)
    for a in accumulate(line.get("off", [])):
        del state[a]
        touched.add(a)
    return touched


def changes(state, prices, since=0):
    """What differs between `state` and prices.json's rows, as a log line without its day. Rows
    last read before `since` say nothing about the day, and neither does a game with no row."""
    base, sale, end, off = {}, {}, [], []
    for a, row in prices.items():
        if (row.get("scraped_at") or 0) < since:
            continue
        a, was = int(a), state.get(int(a))
        if row.get("price_final") is None or row.get("price_initial") is None:
            if was and row.get("avail"):       # a verdict, not just a failed read
                off.append(a)
            continue
        full, price = round(row["price_initial"] * 100), round(row["price_final"] * 100)
        key = sale_key(full, price, row.get("discount_pct") or 0)
        if not was or was[0] != full:
            base.setdefault(str(full), []).append(a)
        if key != (was[1] if was else None):
            (sale.setdefault(key, []) if key else end).append(a)
    out = {}
    for name, groups in (("base", base), ("sale", sale)):
        if groups:
            out[name] = {k: pack(groups[k]) for k in sorted(groups)}
    for name, ids in (("end", end), ("off", off)):
        if ids:
            out[name] = pack(ids)
    return out


def dump(day, line):
    return json.dumps({"d": day, **line}, separators=(",", ":")) + "\n"


def record(prices, now, root=ROOT):
    """Write the day's file once most prices have been read since the day began. Returns its path,
    or None when there is nothing to do yet. A missed day is caught up by the next one's file."""
    day = day_of(now)
    path = path_of(day, root)
    if path.exists():
        return None
    since = day * DAY + DAY_STARTS
    if sum((r.get("scraped_at") or 0) >= since for r in prices.values()) < COMPLETE * max(len(prices), 1):
        return None
    state, log = {}, read_log(root)
    if log and log[-1]["d"] >= day:
        return None
    for line in log:
        apply(state, line)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(day, changes(state, prices, since)), encoding="utf-8")
    return path


def history(root=ROOT):
    """{appid: [(day, price, full price, pct off)]} in cents, a row for each change, oldest first.
    price is None from the day the game stopped having one."""
    state, out = {}, {}
    for line in read_log(root):
        for a in apply(state, line):
            if a in state:
                full, key = state[a]
                price, pct = sale_price(full, key)
                out.setdefault(a, []).append((line["d"], price, full, pct))
            else:
                out[a].append((line["d"], None, None, 0))
    return out


def lows(prices, games):
    """{appid: (low, day)} for the games priced in prices.json: the lowest price in cents that
    came before the current one, and the last day it held. low is 0 when the log has no earlier
    sale to compare with, and day is then the first day on file. Giveaways don't count. `games` is
    history()."""
    last = max((rows[-1][0] for rows in games.values()), default=0)
    out = {}
    for a, rows in games.items():
        row = prices.get(str(a)) or {}
        if not row.get("price_final"):
            continue
        now, on_sale = round(row["price_final"] * 100), (row.get("discount_pct") or 0) > 0
        runs = []                                      # [price, last day, was it a sale]
        for (day, price, _, pct), after in zip(rows, [r[0] for r in rows[1:]] + [last + 1]):
            if not price:
                continue
            if runs and runs[-1][0] == price and runs[-1][1] == day - 1:
                runs[-1][1:] = [after - 1, runs[-1][2] or pct > 0]
            else:
                runs.append([price, after - 1, pct > 0])
        if runs and runs[-1][0] == now and runs[-1][1] == last:
            runs.pop()                                 # the current price is not its own history
        low = min((r[0] for r in runs), default=None)
        # An earlier full price counts too, but the same full price again is no low.
        if any(r[2] for r in runs) or (low is not None and (low < now or on_sale and low == now)):
            out[a] = (low, max(r[1] for r in runs if r[0] == low))
        elif (on_sale and runs) or (not on_sale and last - rows[0][0] >= NO_SALE_DAYS):
            out[a] = (0, rows[0][0])
    return out


def low_file(prices, games):
    """price_low.json: lows() as three columns (appids as steps, cents, days since `from`),
    which is half the size of a row per game."""
    found = sorted(lows(prices, games).items())
    first = min((day for _, (_, day) in found), default=0)
    return json.dumps({"from": first, "ids": pack([a for a, _ in found]), "low": [v[0] for _, v in found],
                       "day": [v[1] - first for _, v in found]}, separators=(",", ":"))


def chart_files(games):
    """{n: text} for price_hist/<n>.json: {from, to, g: {appid: [step, price, full price, pct, ...]}},
    four numbers per change, step = days since the one before (the first: since `from`). Cents;
    price -1 = not sold from that day. `to` is the last day on file."""
    first = min((rows[0][0] for rows in games.values()), default=0)
    last = max((rows[-1][0] for rows in games.values()), default=0)
    out = {n: {} for n in range(CHART_FILES)}
    for a, rows in games.items():
        flat, before = [], first
        for day, price, full, pct in rows:
            flat += [day - before, -1 if price is None else price, full or 0, pct]
            before = day
        out[a // 10 % CHART_FILES][a] = flat
    return {n: json.dumps({"from": first, "to": last, "g": g}, separators=(",", ":")) for n, g in out.items()}


if __name__ == "__main__":
    if sys.argv[1] == "--site":
        site, games = Path(sys.argv[2]), history()
        prices = json.loads((ROOT.parent / "prices.json").read_text(encoding="utf-8"))["prices"]
        (site / "price_hist").mkdir(exist_ok=True)
        for n, text in chart_files(games).items():
            (site / "price_hist" / f"{n}.json").write_text(text, encoding="utf-8")
        (site / "price_low.json").write_text(low_file(prices, games), encoding="utf-8")   # last: no labels without charts
        sys.exit(0)
    for day, price, full, pct in history().get(int(sys.argv[1]), []):
        date = datetime.fromtimestamp(day * DAY, timezone.utc).date()
        print(date, "not sold" if price is None else f"${price / 100:.2f}" + (f"  -{pct}% of ${full / 100:.2f}" if pct else ""))
