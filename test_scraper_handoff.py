#!/usr/bin/env python3
"""End-to-end tests for four scraper.py behaviours, running main() over a temp dir with Steam
stubbed (no network; gitsync commits nothing outside Actions):

  * a stored record with no reviews that Steam now calls "coming soon" (a shell stored before
    the release gate) leaves games.json for the pending room, instead of being re-probed and
    never re-stamped on every run; a real game that answers the same way is kept;
  * a game upcoming_refresh.py reports out mid-run is scraped at the next checkpoint, not at
    the next run (17 games spent ~7h of launch day off the site on 26 Oct 2026);
  * a run that stops on its time budget dispatches the next one; a run that runs out of work
    does not, so an empty queue can never spin;
  * PICS review drift is measured from the PICS % seen at our last scrape (catalog.json
    `pics_seen`), not against our own %, which is a different measure;
  * an app Steam won't answer for collects at most one strike per STRIKE_HOURS."""
import json, os, pathlib, sys, tempfile, time, types

if "requests" not in sys.modules:
    m = types.ModuleType("requests")
    m.Session = lambda: types.SimpleNamespace(
        headers=type("H", (), {"update": lambda s, d: None})(),
        cookies=type("C", (), {"update": lambda s, d: None})(), get=lambda *a, **k: None)
    m.RequestException = Exception
    m.Response = type("Response", (), {})
    sys.modules["requests"] = m

import scraper as S

fails = []


def check(name, cond):
    print(("  PASS  " if cond else "  FAIL  ") + name)
    if not cond:
        fails.append(name)


D = 86400
NOW = int(time.time())
S.log = lambda msg: None
S.load_pics_rev = lambda: {}
S.CHECKPOINT_SECONDS = -1          # every pop runs the mid-run pickups
S.COMMIT_SECONDS = 10 ** 9         # ...but no mid-run commit is needed for these checks


def record(aid, reviews=10):
    return {"appid": aid, "title": f"Game {aid}", "rating_pct": 80, "review_count": reviews,
            "price_initial": 9.99, "price_final": 9.99, "discount_pct": 0, "is_free": False,
            "release_date": "Jan 1, 2020", "release_ts": NOW - 2000 * D, "tags": [],
            "last_update_ts": None}


def run(answers, *, processed, pending, master, upcoming_after=None, stop_after=None, chain="1",
        pics_seen=None, extra=None):
    """main() over a fresh temp dir. `answers` maps appid -> build_record's reply; after the
    first call upcoming.json gains `released: upcoming_after`; after `stop_after` calls the
    run hits its time budget. Returns (games, catalog, appids asked in order, gh calls)."""
    d = pathlib.Path(tempfile.mkdtemp())
    for name in ("GAMES_FILE", "CATALOG_FILE", "SEEDS_FILE", "SEEDS_LOG_FILE", "PICS_FILE",
                 "UPCOMING_FILE"):
        setattr(S, name, d / pathlib.Path(getattr(S, name)).name)
    S.GAMES_FILE.write_text(json.dumps({"games": list(processed.values())}))
    S.CATALOG_FILE.write_text(json.dumps({"pending": {str(k): v for k, v in pending.items()},
                                          "last_sync": NOW - D, "skipped": [],
                                          "pics_seen": pics_seen or {}, **(extra or {})}))
    S.UPCOMING_FILE.write_text(json.dumps({"released": [], "games": []}))
    S.fetch_app_universe = lambda: ({a: 0 for a in master}, True)
    asked, gh = [], []

    def build(aid, prev=None):
        asked.append(aid)
        if len(asked) == 1 and upcoming_after:
            S.UPCOMING_FILE.write_text(json.dumps({"released": upcoming_after, "games": []}))
        if stop_after and len(asked) >= stop_after:
            S.TIME_BUFFER = 10 ** 9            # the next loop check finds the budget spent
        res = answers[aid]
        return dict(res) if isinstance(res, dict) else res
    S.build_record = build
    S.TIME_BUFFER = 120
    real_run = S.subprocess.run
    S.subprocess.run = lambda cmd, **k: gh.append(cmd) or types.SimpleNamespace(returncode=0, stdout="", stderr="")
    S.IN_ACTIONS, os.environ["SCRAPE_CHAIN"] = True, chain
    try:
        S.main()
    finally:
        S.subprocess.run, S.IN_ACTIONS = real_run, False
    games = {g["appid"]: g for g in json.loads(S.GAMES_FILE.read_text())["games"]}
    catalog = json.loads(S.CATALOG_FILE.read_text())
    return games, catalog, asked, gh


old = NOW - 100 * D                        # past the 30-day floor
shell = {"appid": 100, "title": "Shell", "review_count": 0, "release_date": "To be announced",
         "release_ts": None, "scraped_at": old}
ninja = {"appid": 300, "title": "Mark of the Ninja", "review_count": 15873, "rating_pct": 95,
         "release_date": None, "release_ts": None, "scraped_at": old}
real = dict(record(200), scraped_at=old)
answers = {100: ("pending", "To be announced", None), 300: ("pending", "Coming soon", None),
           200: record(200), 700: record(700), 500: record(500)}

print("\n== shells leave games.json; a real game answering 'coming soon' stays ==")
games, catalog, asked, gh = run(answers, processed={100: shell, 200: real, 300: ninja},
                                pending={500: None, 600: NOW + 30 * D}, master=[100, 200, 300, 500, 600, 700],
                                upcoming_after=[500])
check("the shell was asked", 100 in asked)
check("the shell is gone from games.json", 100 not in games)
check("...and waits in the pending room", "100" in catalog["pending"])
check("the reviewed game answering 'coming soon' is kept", 300 in games and games[300]["review_count"] == 15873)
check("an ordinary refresh still lands", games[200]["scraped_at"] >= NOW)

print("\n== a game reported out mid-run is scraped in this run ==")
check("500 was not in the queue at the start, yet was asked", 500 in asked)
check("...and is stored, out of the pending room", 500 in games and "500" not in catalog["pending"])
check("the still-future pending game was not asked", 600 not in asked)

print("\n== chaining ==")
check("a run that ran out of work does not dispatch the next one", gh == [])
games, catalog, asked, gh = run(answers, processed={200: real}, pending={}, master=[200, 700],
                                stop_after=1)
check("a run that stopped on its budget dispatches the next one",
      gh and gh[0][:3] == ["gh", "workflow", "run"] and "scrape.yml" in gh[0])
_, _, _, gh2 = run(answers, processed={200: real}, pending={}, master=[200, 700], stop_after=1, chain="0")
check("SCRAPE_CHAIN=0 switches it off", gh2 == [])
_, _, _, gh3 = run(answers, processed={200: real}, pending={}, master=[200, 700], stop_after=1, chain="")
check("an unset SCRAPE_CHAIN (empty in the env) chains", len(gh3) == 1)

print("\n== PICS drift baseline ==")
# 200 is past the floor (scraped); 800 and 900 were scraped yesterday. PICS puts 800 far from
# our 80% but exactly where it was at that scrape; 900's PICS % moved 5 points since.
fresh = NOW - D
S.PICS_REV_DELTA, keep_rev = 3, S.load_pics_rev
S.load_pics_rev = lambda: {200: 70, 800: 95, 900: 90}
try:
    games, catalog, asked, gh = run(
        {**answers, 800: record(800), 900: record(900)},
        processed={200: real, 800: dict(record(800), scraped_at=fresh),
                   900: dict(record(900), scraped_at=fresh)},
        pending={}, master=[200, 800, 900], pics_seen={"800": 95, "900": 85})
finally:
    S.load_pics_rev = keep_rev
check("PICS unmoved since our scrape -> not re-scraped, however far from our %", 800 not in asked)
check("PICS moved 3+ points since our scrape -> re-scraped", 900 in asked)
check("a scrape stores this run's PICS % as the new baseline",
      catalog["pics_seen"].get("200") == 70 and catalog["pics_seen"].get("900") == 90)
check("an untouched game keeps its baseline", catalog["pics_seen"].get("800") == 95)

print("\n== the forced queue holds only games that can be re-scraped ==")
fresh = dict(record(400), scraped_at=NOW - 60)
gone = dict(record(600), scraped_at=old, unknown=NOW - D)
_, cat, asked, _ = run({400: record(400), 600: "recheck", 800: ("pending", "Coming soon", None)},
                       processed={"400": fresh, "600": gone}, pending={800: None}, master=[400, 600, 800],
                       extra={"force_refresh": [400, 600, 800, 900]})
check("a stored game is re-scraped though nothing else made it due", 400 in asked)
check("...and the queue ends empty: unreleased, unanswered and unlisted games are dropped", cat["force_refresh"] == [])

print("\n== the skip list gives back games that were never non-games ==")
KINDS = {21: {"success": 1, "visible": True, "type": 0},       # a game skipped in an outage
         22: {"success": 1, "visible": True, "type": 4},       # DLC
         23: {"success": 15, "visible": False},                # gone from the store
         24: {"success": 1, "visible": True, "type": 0}}       # a game not out yet
calls = []
def store(url, *, params=None, **k):
    if not url.endswith("GetItems/v1/"):
        return None
    ids = [i["appid"] for i in json.loads(params["input_json"])["ids"]]
    calls.append(ids)
    return {"response": {"store_items": [dict(KINDS[a], appid=a) for a in ids]}} if STEAM_UP else None
real_get, S.get, S.WEBAPI_DELAY = S.get, store, 0
def skip_run(checked_at=None):
    calls.clear()
    return run({21: record(21), 24: ("pending", "Coming soon", None)}, processed={"400": fresh}, pending={},
               master=[400], extra={"skipped": [21, 22, 23, 24, 400], "skips_checked_at": checked_at})
STEAM_UP = True
games, cat, asked, _ = skip_run()
check("the released game is scraped in the same run, though the app list lacks it", 21 in games)
check("the unreleased one stays in the waiting room, undated", cat["pending"] == {"24": None})
check("DLC and gone apps stay skipped, a stored game leaves the list", cat["skipped"] == [22, 23])
check("a stored game is not asked about", calls == [[21, 22, 23, 24]])
check("the check is stamped", cat["skips_checked_at"] >= NOW)
_, cat, _, _ = skip_run(NOW - 3600)
check("not again within SKIP_CHECK_HOURS", calls == [] and cat["skips_checked_at"] == NOW - 3600)
STEAM_UP = False
_, cat, _, _ = skip_run()
check("no answer: nothing freed, not stamped, so the next run tries again",
      cat["skipped"] == [21, 22, 23, 24] and not cat["skips_checked_at"])
S.get = real_get

print("\n== strikes count once per STRIKE_HOURS, however often the scraper runs ==")
def recheck_after(strikes_at, strikes):
    extra = {"recheck": {"900": strikes}, "strikes_at": strikes_at}
    _, cat, asked, _ = run({900: "recheck"}, processed={}, pending={}, master=[900], extra=extra)
    return cat, asked
cat, asked = recheck_after(NOW - 3600, 3)
check("an hour after the last count: asked, no strike", asked == [900] and cat["recheck"] == {"900": 3})
check("...not given up on, and the clock stands", 900 not in cat["skipped"] and cat["strikes_at"] == NOW - 3600)
cat, asked = recheck_after(NOW - 7 * 3600, 3)
check("7 h after: the 4th strike counts and it is skipped", 900 in cat["skipped"] and cat["recheck"] == {})
check("...and the clock restarts", cat["strikes_at"] >= NOW)
cat, _ = recheck_after(None, 1)
check("a catalog from before the clock existed counts", cat["recheck"] == {"900": 2})

print(f"\n{'ALL PASS' if not fails else f'{len(fails)} FAILED: ' + '; '.join(fails)}")
sys.exit(1 if fails else 0)
