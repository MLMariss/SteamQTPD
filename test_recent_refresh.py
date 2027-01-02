#!/usr/bin/env python3
"""The 30-day review scores (recent_refresh.py): who is asked how often, and that a failed call
never erases a score. Until Jan 2027 a game without a recent update waited 30 days, so a score
could be as old as the window it describes. Steam is stubbed: no network, no git."""
import sys, time, types

if "requests" not in sys.modules:
    try:
        import requests  # noqa: F401
    except ImportError:
        m = types.ModuleType("requests")
        m.Session = lambda: types.SimpleNamespace(headers={}, cookies={})
        m.RequestException = Exception
        sys.modules["requests"] = m

import recent_refresh as R
import coverage as CV

R.STEAM_DELAY = 0
LOG = []
R.log = LOG.append
R.git_checkpoint = lambda msg: None
fails = []
DAY = 86400
NOW = int(time.time())


def check(name, cond):
    print(("  PASS  " if cond else "  FAIL  ") + name)
    if not cond:
        fails.append(name)


scored = lambda days, pct=80: {"recent_pct": pct, "recent_count": 40, "recent_scraped_at": int(NOW - days * DAY)}
blank = lambda days: {"recent_pct": None, "recent_count": 0, "recent_scraped_at": int(NOW - days * DAY)}
game = lambda a, reviews=5000, age=2000, updated=None: {
    "appid": a, "review_count": reviews, "release_ts": int(NOW - age * DAY),
    "last_update_ts": updated and int(NOW - updated * DAY)}
cd = lambda rec, **k: (lambda g: R.cooldown_days(rec, g["review_count"], g["release_ts"], g["last_update_ts"], NOW))(game(1, **k))

print("\n== how often ==")
check("a score, never patched: daily",              cd(scored(2)) == 1)
check("a score on a tiny game: daily",              cd(scored(2), reviews=40) == 1)
check("no score, 100+ reviews: weekly",             cd(blank(2), reviews=100) == 7)
check("no score, out 3 months: weekly",             cd(blank(2), reviews=20, age=90) == 7)
check("no score, just patched: weekly",             cd(blank(2), reviews=20, updated=10) == 7)
check("no score, small, old and quiet: monthly",    cd(blank(2), reviews=20, updated=400) == 30)

print("\n== who costs a call ==")
check("9 reviews in all: none, a month can't hold 10", not R.can_have_score(9, NOW - 900 * DAY, NOW))
check("44 days old: none, Steam shows no score yet",   not R.can_have_score(900, NOW - 44 * DAY, NOW))
check("45 days old: one",                              R.can_have_score(900, NOW - 45 * DAY, NOW))

print("\n== the order ==")
G = [game(1), game(2), game(3), game(4), game(5, reviews=3), game(6), game(7, reviews=3)]
REC = {"1": scored(0.5), "2": scored(3), "3": scored(20), "4": blank(25), "7": scored(2)}
w = R.select_work(G, REC, NOW)
check("a score under a day old waits",              1 not in [a for a, _ in w])
check("never looked at, oldest score, newer score, then no score",
      [a for a, c in w if c] == [6, 3, 2, 7, 4])
check("a game that can't have one costs no call",   (5, False) in w)
check("...but a stored score is only cleared by Steam", (7, True) in w)

print("\n== Steam's replies ==")
buckets = lambda up, down, days=1: {"success": 1, "results": {"recent": [
    {"date": NOW - days * DAY, "recommendations_up": up, "recommendations_down": down}], "rollups": []}}
for name, reply, want in (("30 up, 10 down -> 75% of 40", buckets(30, 10), (75, 40)),
                          ("9 reviews -> no score", buckets(9, 0), (None, 0)),
                          ("reviews older than 30 days don't count", buckets(50, 0, 31), (None, 0)),
                          ("no reply -> FAILED", None, R.FAILED),
                          ("success 2 -> FAILED", {"success": 2}, R.FAILED),
                          ("no buckets at all -> FAILED", {"success": 1, "results": {"recent": [], "rollups": []}}, R.FAILED)):
    R.get = lambda url, _r=reply, **k: _r
    got = R.recent_score(1)
    check(name, got is want if want is R.FAILED else got == want)


def run(games, recent, replies):
    """main() over a stubbed catalogue; returns (saved recent.json, appids asked)."""
    asked, out = [], {}
    def get(url, **k):
        asked.append(int(url.rsplit("/", 1)[1]))
        return replies(asked[-1])
    R.get, R.load_games, R.load_recent = get, lambda: games, lambda: {k: dict(v) for k, v in recent.items()}
    R.save_recent = lambda rec: out.update(rec)
    R.main()
    return out, asked


print("\n== a run ==")
out, asked = run(G, REC, lambda a: buckets(20, 20) if a != 2 else None)
check("a new score is stored with its time",        out["3"]["recent_pct"] == 50 and out["3"]["recent_scraped_at"] >= NOW)
check("a failed call keeps the old score",          out["2"] == REC["2"])
check("a game that can't have one is stamped, not asked", 5 not in asked and out["5"]["recent_pct"] is None)
out, asked = run([game(i) for i in range(1, 40)], {str(i): scored(3) for i in range(1, 40)}, lambda a: None)
check("Steam down: the run stops after 5 and every score survives",
      len(asked) == 5 and all(out[str(i)]["recent_pct"] == 80 for i in range(1, 40)))
check("...and says so on the run page",             any(x.startswith("::warning::") for x in LOG))

print("\n== the report follows the same schedule ==")
b = CV.schedule_recent(G, REC)
check("overdue = what a run would ask, minus the never-asked", b["overdue"] == 3 and b["never"] == 1)
check("games that can't have a score are not work", b["empty"] == 2)

print("\n" + ("ALL PASS" if not fails else f"{len(fails)} FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
