#!/usr/bin/env python3
"""Regression tests for the playtime age-ladder + multi-shard scheduler and the
HLTB popularity fast lane. Pure-logic only: no network, no git, no disk."""
import json, sys, time, types

# Stub `requests` so playtime_refresh imports without the dependency present.
if "requests" not in sys.modules:
    m = types.ModuleType("requests")
    class _S:
        def __init__(self): self.headers = {}; self.cookies = {}
        def update(self, *a, **k): pass
        def get(self, *a, **k): raise RuntimeError("no network in tests")
    m.Session = lambda: types.SimpleNamespace(
        headers=type("H", (), {"update": lambda s, d: None})(),
        cookies=type("C", (), {"update": lambda s, d: None})(),
        get=lambda *a, **k: None)
    m.RequestException = Exception
    m.Response = type("Response", (), {})   # howlongtobeatpy type-hints against this
    sys.modules["requests"] = m

import playtime_refresh as P

NOW = int(time.time())
DAY = 86400
fails = []

def check(name, cond):
    print(("  PASS  " if cond else "  FAIL  ") + name)
    if not cond:
        fails.append(name)

print("\n== playtime: cooldown ladder ==")
check("released 2d ago -> 1d cooldown",
      P.cooldown_days(NOW - 2*DAY, None, 50, NOW) == 1)
check("released 20d ago -> 3d cooldown",
      P.cooldown_days(NOW - 20*DAY, None, 50, NOW) == 3)
check("released 60d ago -> 7d cooldown",
      P.cooldown_days(NOW - 60*DAY, None, 50, NOW) == 7)
check("released 400d ago -> 30d cooldown",
      P.cooldown_days(NOW - 400*DAY, None, 50, NOW) == 30)
check(">1k reviews halves the tier (20d old: 3d -> 1.5d)",
      P.cooldown_days(NOW - 20*DAY, None, 5000, NOW) == 1.5)
check(">1k reviews on old game: popularity floor pulls 15d -> 5d (HLTB-aligned)",
      P.cooldown_days(NOW - 400*DAY, None, 5000, NOW) == 5)
check("exactly 1000 reviews: no halving (strict >), but >500 floor applies -> 10d",
      P.cooldown_days(NOW - 400*DAY, None, 1000, NOW) == 10)
check("floor: hot new release never below 12h",
      P.cooldown_days(NOW - 1*DAY, None, 999999, NOW) >= 0.5)

print("\n== playtime: popularity floor (HLTB alignment) ==")
check(">1000 reviews -> 5d floor", P.popular_floor_days(5000) == 5)
check(">500 reviews -> 10d floor", P.popular_floor_days(700) == 10)
check("500 exactly -> no floor (strict >, matches HLTB edge)",
      P.popular_floor_days(500) is None)
check("low reviews -> no floor", P.popular_floor_days(50) is None)
check("mid-popular old game: 30d -> 10d floor",
      P.cooldown_days(NOW - 400*DAY, None, 700, NOW) == 10)
check("floor only pulls FORWARD: fresh popular release keeps its faster 12h, not 5d",
      P.cooldown_days(NOW - 1*DAY, None, 5000, NOW) == 0.5)
check("floor rescues a popular game with NO release date from the 30d dormant tier",
      P.cooldown_days(None, None, 5000, NOW) == 5)
check("unpopular game is untouched by the floor (old 30d stays 30d)",
      P.cooldown_days(NOW - 400*DAY, None, 50, NOW) == 30)
check("no release date + recent patch -> legacy 7d",
      P.cooldown_days(None, NOW - 5*DAY, 50, NOW) == P.COOLDOWN_DAYS)
check("no release date + no patch -> legacy 30d",
      P.cooldown_days(None, None, 50, NOW) == P.NOUPDATE_COOLDOWN_DAYS)
check("future-dated release falls back to legacy, not tier-0",
      P.cooldown_days(NOW + 30*DAY, None, 50, NOW) == P.NOUPDATE_COOLDOWN_DAYS)

print("\n== playtime: eligibility ==")
fresh = {"reviews": {str(i): {} for i in range(500)}, "exhausted": True,
         "scraped_at": NOW - 12*3600}
stale = dict(fresh, scraped_at=NOW - 10*DAY)
# Derived from the constant, not hardcoded: this test asserted `review_count=5` was
# below the floor, which silently became false when the floor moved 10 -> 5.
check("below MIN_REVIEWS_FLOOR is never eligible",
      not P.is_eligible({}, NOW - DAY, None, P.MIN_REVIEWS_FLOOR - 1, NOW, 200))
check("AT MIN_REVIEWS_FLOOR is eligible (the floor is inclusive)",
      P.is_eligible({}, NOW - DAY, None, P.MIN_REVIEWS_FLOOR, NOW, 200))
check("never-scraped game is eligible",
      P.is_eligible({}, NOW - DAY, None, 50, NOW, 200))
check("new release scraped 12h ago is NOT yet due (1d cooldown)",
      not P.is_eligible(fresh, NOW - 2*DAY, None, 50, NOW, 200))
check("new release scraped 10d ago IS due",
      P.is_eligible(stale, NOW - 2*DAY, None, 50, NOW, 200))
check("old dormant game scraped 10d ago is NOT due (30d cooldown)",
      not P.is_eligible(stale, NOW - 400*DAY, None, 50, NOW, 200))
check("old but POPULAR game scraped 20d ago IS due (30d->5d popularity floor)",
      P.is_eligible(dict(fresh, scraped_at=NOW - 20*DAY),
                    NOW - 400*DAY, None, 5000, NOW, 200))
check("incomplete corpus is eligible regardless of cooldown",
      P.is_eligible({"reviews": {"1": {}}, "exhausted": False, "scraped_at": NOW},
                    NOW - 400*DAY, None, 50, NOW, 200))

print("\n== playtime: priority ordering ==")
p_new = P.priority(stale, NOW - 2*DAY, None, 50, NOW, 200)
p_old = P.priority(stale, NOW - 400*DAY, None, 50, NOW, 200)
check("new release outranks old at equal staleness", p_new > p_old)
p_pop = P.priority(stale, NOW - 400*DAY, None, 5000, NOW, 200)
check("popular outranks unpopular at equal age", p_pop > p_old)
check("never-scraped outranks everything",
      P.priority({}, NOW - 400*DAY, None, 50, NOW, 200) > p_new)
check("sub-10-review game is penalised",
      P.priority(stale, NOW - 2*DAY, None, 5, NOW, 200) < p_new)

print("\n== playtime: multi-shard staleness sweep ==")
# Build a synthetic catalog whose hot games are deliberately scattered across shards.
games = []
for i in range(2000):
    aid = 1000 + i*10                      # realistic: appids are multiples of 10
    games.append({"appid": aid, "review_count": 5000 if i % 7 == 0 else 50,
                  "released_ts": NOW - (2*DAY if i % 5 == 0 else 500*DAY),
                  "last_update_ts": NOW - 10*DAY})
sched = P.build_candidates(games, NOW, 200)
check("due games are spread across many shards", len(sched) > 20)
check("every shard has due work in this synthetic catalog", len(sched) == P.NSHARDS)

# Deterministic staleness stub (hermetic — no shard files touched): higher bucket id is
# OLDER (last scraped further in the past), so the sweep must prefer high bucket ids.
STALE = {b: NOW - b*DAY for b in range(P.NSHARDS)}
ls = lambda b: STALE[b]

chosen = P.select_buckets(sched, anchor=3, last_scraped=ls)
check("selects multiple shards per run", len(chosen) > 1)
check("respects MAX_SHARDS_PER_RUN", len(chosen) <= P.MAX_SHARDS_PER_RUN)
check("no duplicate shards selected", len(chosen) == len(set(chosen)))
check("anchor bucket kept as a floor", 3 in chosen)
# THE FIX: the sweep opens the most-stale shards, NOT the hottest. Anchor b3 is young, so
# it's injected at the end, displacing the youngest of the stale core.
oldest = sorted(sched, key=lambda b: ls(b))          # ascending generated_at = oldest first
expected_core = set(oldest[:P.MAX_SHARDS_PER_RUN - 1])
check("sweep picks the most-stale shards first, not the hottest",
      set(b for b in chosen if b != 3) == expected_core)
# A fresh shard packed with due games must LOSE to older shards — the old bug, inverted.
freshest = max(sched, key=lambda b: ls(b))           # largest generated_at = most recent
check("a fresh shard is NOT grabbed over stale ones (old greedy bug inverted)",
      freshest not in chosen or freshest == 3)

print("\n== playtime: FORCE_SHARDS override ==")
forced = P.select_buckets(sched, anchor=3, forced=[5, 5, 999], last_scraped=ls)
check("forced shard is included even though it's young/fresh", 5 in forced)
check("forced shard is processed FIRST", forced[0] == 5)
check("out-of-range forced bucket is ignored", 999 not in forced)
check("forcing still respects the cap", len(forced) <= P.MAX_SHARDS_PER_RUN)

print("\n== playtime: bounded full-sweep guarantee ==")
# Simulate consecutive runs, marking each run's chosen shards freshly scraped, and confirm
# EVERY shard is visited within ceil(NSHARDS / MAX_SHARDS_PER_RUN) runs (+ small slack for
# the anchor). This is the property that fixes the 8-day tail: no shard can starve.
state = dict(STALE)
seen, runs_used = set(), 0
for r in range(P.NSHARDS):
    ch = P.select_buckets(sched, anchor=r % P.NSHARDS, last_scraped=lambda b: state[b])
    for b in ch:
        seen.add(b)
        state[b] = NOW + r                 # scraped this run -> now the freshest
    runs_used = r + 1
    if len(seen) == len(sched):
        break
bound = (P.NSHARDS + P.MAX_SHARDS_PER_RUN - 1) // P.MAX_SHARDS_PER_RUN
check("staleness sweep visits EVERY shard (no permanent starvation)",
      seen == set(sched))
check(f"full cycle within ceil({P.NSHARDS}/{P.MAX_SHARDS_PER_RUN})+slack runs (took {runs_used})",
      runs_used <= bound + 2)

# Sub-floor games must never be scheduled.
tiny = [{"appid": 500, "review_count": 2, "released_ts": NOW - DAY}]
check("sub-floor games are excluded from scheduling",
      P.build_candidates(tiny, NOW, 200) == {})

print("\n== playtime: only a finished pass moves a shard's place in the sweep ==")
import pathlib, tempfile
_dir, P.SHARD_DIR = P.SHARD_DIR, pathlib.Path(tempfile.mkdtemp())
P.save_shard(1, {"10": {"scraped_at": NOW - 40 * DAY}}, swept_at=NOW - 40 * DAY)
P.save_shard(1, {"10": {"scraped_at": NOW - 40 * DAY}, "650": {"scraped_at": NOW}})   # the fast lane
check("a fast-lane write keeps the shard's place", P.shard_last_scraped(1) == NOW - 40 * DAY)
P.save_shard(2, {"20": {"scraped_at": NOW - 2 * DAY}}, swept_at=NOW - 2 * DAY)
check("so the longest-unswept shard is still picked first",
      P.select_buckets({1: [0], 2: [0]}, anchor=1) == [1, 2])
P.save_shard(1, {"10": {"scraped_at": NOW}}, swept_at=NOW)
check("a finished pass sends it to the back", P.select_buckets({1: [0], 2: [0]}, anchor=1) == [2, 1])
P.save_shard(3, {str(i): {"scraped_at": NOW - i * DAY} for i in range(1, 6)})
check("no swept_at yet -> the median of its games' scraped_at", P.shard_last_scraped(3) == NOW - 3 * DAY)
P.SHARD_DIR = _dir

print("\n== playtime: header reader + FORCE_SHARDS env parsing ==")
import os as _os
check("missing shard file -> 0 (maximally stale, swept first)",
      P.shard_last_scraped(9999) == 0)
_os.environ["FORCE_SHARDS"] = " 27, 5 ,27,999,foo,-1 "
check("forced_shards() parses CSV, de-dupes, drops junk/out-of-range",
      P.forced_shards() == [27, 5])
_os.environ.pop("FORCE_SHARDS")
check("no FORCE_SHARDS env -> empty (normal path)", P.forced_shards() == [])

print("\n== playtime: shard key sanity ==")
counts = {}
for i in range(64000):
    counts[P.shard_of(1000 + i*10)] = counts.get(P.shard_of(1000 + i*10), 0) + 1
mx, mean = max(counts.values()), sum(counts.values())/len(counts)
check("all 64 buckets used", len(counts) == 64)
check(f"even distribution (max/mean={mx/mean:.2f})", mx/mean < 1.1)

# ---------------------------------------------------------------- HLTB ---- #
import hltb_refresh as H

print("\n== hltb: popularity window ==")
check(">1000 reviews -> 5d", H.popular_window_days(5000) == 5)
check(">500 reviews -> 10d", H.popular_window_days(700) == 10)
check("500 exactly -> no tier (strict >)", H.popular_window_days(500) is None)
check("low reviews -> no tier", H.popular_window_days(50) is None)

print("\n== hltb <-> playtime: same hot games, same cadence ==")
check("playtime >1k floor matches HLTB >1k window (5d)",
      P.popular_floor_days(5000) == H.popular_window_days(5000) == 5)
check("playtime >500 floor matches HLTB >500 window (10d)",
      P.popular_floor_days(700) == H.popular_window_days(700) == 10)
check("both share the strict-> edge at 1000 and 500",
      P.popular_floor_days(1000) == H.popular_window_days(1000) and
      P.popular_floor_days(500) == H.popular_window_days(500))

print("\n== hltb: effective window (the Black Flag fix) ==")
check("unpopular full entry keeps 365d",
      H.effective_window_days({}, 50, "full") == 365)
check("POPULAR full entry drops 365d -> 5d",
      H.effective_window_days({}, 22000, "full") == 5)
check("popular partial drops 14d -> 5d",
      H.effective_window_days({}, 22000, "partial") == 5)
check("mid-popular partial drops 14d -> 10d",
      H.effective_window_days({}, 700, "partial") == 10)
check("unpopular partial keeps 14d",
      H.effective_window_days({}, 50, "partial") == 14)
check("blank curve preserved for unpopular (attempts=0 -> 3d)",
      H.effective_window_days({"attempts": 0}, 50, "blank") == 3)
check("frozen blank stays frozen when unpopular (attempts=9 -> 180d)",
      H.effective_window_days({"attempts": 9}, 50, "blank") == 180)
check("frozen blank but popular -> pulled forward to 5d",
      H.effective_window_days({"attempts": 9}, 22000, "blank") == 5)
check("window is never LONGER than the bucket's own (min semantics)",
      all(H.effective_window_days({}, rc, "partial") <= 14
          for rc in (0, 50, 500, 501, 1000, 1001, 99999)))
check("comp_grew pulls a cold full entry forward to 5d",
      H.effective_window_days({"comp_grew": True}, 50, "full") == 5)
check("comp_grew never lengthens an already-shorter window",
      H.effective_window_days({"comp_grew": True, "attempts": 0}, 50, "blank") == 3)

print("\n== hltb: count_comp extraction ==")
check("reads count_comp", H._comp_count({"count_comp": 120}) == 120)
check("missing key -> None", H._comp_count({"game_name": "x"}) is None)
check("non-dict -> None", H._comp_count(None) is None)
check("bool is rejected", H._comp_count({"count_comp": True}) is None)
check("string is rejected", H._comp_count({"count_comp": "120"}) is None)

print("\n== hltb: rescrape queue ordering ==")
games_h = [(10, "Black Flag Resynced", 22000), (20, "Tiny Indie", 40),
           (30, "Mid Game", 700)]
hltb = {
    10: {"raw": {"main": 22.5, "extra": 38.5, "complete": 66.5},
         "fetched_at": NOW - 30*DAY},          # popular + full + 30d old
    20: {"raw": {"main": 5.0, "extra": None, "complete": None},
         "fetched_at": NOW - 30*DAY},          # unpopular + partial + 30d old
    30: {"raw": {"main": 8.0, "extra": 12.0, "complete": 20.0},
         "fetched_at": NOW - 30*DAY},          # mid + full + 30d old
}
q = H.build_rescrape_queue(games_h, hltb, NOW)
ids = [aid for aid, _t, _b in q]
check("popular full entry is now queued (was frozen 365d)", 10 in ids)
check("mid-tier full entry queued at 30d > 10d window", 30 in ids)
check("unpopular partial still queued (30d > 14d)", 20 in ids)
check("partial bucket runs before full", ids.index(20) < ids.index(10))
check("within full bucket, more-reviewed first", ids.index(10) < ids.index(30))
# An unpopular full entry must remain frozen.
q2 = H.build_rescrape_queue([(40, "Old Game", 50)],
                            {40: {"raw": {"main": 1.0, "extra": 2.0, "complete": 3.0},
                                  "fetched_at": NOW - 30*DAY}}, NOW)
check("unpopular full entry stays frozen at 30d", q2 == [])

print("\n== playtime: the GetAppReviews walk (appreviews was switched off 22 Oct 2026) ==")
# A fake GetAppReviews: 250 reviews served newest-first, `num_per_page` at a time, behind an
# opaque cursor — the shape measured on a runner on 25 Oct 2026.
FAKE = [{"recommendationid": str(9000 - i), "voted_up": i % 3 != 0,
         "timestamp_created": NOW - i * 60, "timestamp_updated": NOW - i * 60,
         "author": {"playtime_forever": 100 + i}} for i in range(250)]
SENT = []
def fake_steam(reply=None):
    def get(url, *, params=None, timeout=30):
        body = json.loads(params["input_json"])
        SENT.append((url, body))
        if reply is not None:
            return reply
        start = 0 if body["cursor"] == "*" else int(body["cursor"][1:])
        page = FAKE[start:start + body["num_per_page"]]
        nxt = f"c{start + len(page)}" if page else body["cursor"]
        return {"response": {"query_summary": {"num_reviews": len(page)},
                             "reviews": page, "cursor": nxt}}
    return get
P.STEAM_DELAY = 0
P.get = fake_steam()
held = {}
added, refreshed, exhausted = P.scrape_game(236390, held, 200)
url, body = SENT[0]
check("calls GetAppReviews on the Web API host",
      url == "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/")
check("asks for every language (languages: ['all'], not `language`)", body.get("languages") == ["all"])
check("asks for every purchase (purchase_type 1, not \"all\")", body.get("purchase_type") == 1)
check("asks newest-first (filter 1 — the string \"recent\" is ignored)", body.get("filter") == 1)
check("100 a page, first cursor '*'", body.get("num_per_page") == 100 and body.get("cursor") == "*")
check("walks to the rung: 200 added", added == 200 and len(held) == 200)
check("second page followed the cursor", SENT[1][1]["cursor"] == "c100")
check("kept the newest 200", min(int(k) for k in held) == 9000 - 199)
check("playtime read from author.playtime_forever", held["9000"]["pt"] == 100)
held = {}
added, refreshed, exhausted = P.scrape_game(236390, held, 1000)
check("end of list (empty page) -> all 250 held, exhausted", len(held) == 250 and exhausted is True)
# get() returns None for no reply AND for a non-JSON body — the old endpoint's HTML.
for name, get in [("no reply / the old endpoint's HTML", lambda *a, **k: None),
                  ("empty response", fake_steam({"response": {}}))]:
    P.get = get
    held = {"1": {"pt": 5, "up": True, "ts": NOW}}
    added, refreshed, exhausted = P.scrape_game(236390, held, 200)
    check(f"{name}: nothing added, nothing lost, NOT exhausted",
          added == 0 and held == {"1": {"pt": 5, "up": True, "ts": NOW}} and exhausted is False)

print("\n== playtime: quick checks between full walks, below the ceiling ==")
def full_held():
    h = {}
    P.get = fake_steam(); P.scrape_game(236390, h, 1000)
    return h
held = full_held(); del held["9000"]; del SENT[:]
added, refreshed, exhausted = P.scrape_game(236390, held, 1000, quick=True)
check("quick check: one request, new review caught, still exhausted",
      len(SENT) == 1 and added == 1 and len(held) == 250 and exhausted is True)
held = full_held(); held = {k: held[k] for k in list(held)[150:]}; del SENT[:]
added, _, exhausted = P.scrape_game(236390, held, 1000, quick=True)
check("quick check walks on through 150 new reviews", added == 150 and len(SENT) == 2 and len(held) == 250)
small, FAKE_ALL = FAKE[:13], FAKE
FAKE = small; held = full_held(); del SENT[:]
added, _, exhausted = P.scrape_game(236390, held, 1000, quick=True)
check("a 13-review game stops after its one page", len(SENT) == 1 and exhausted is True)
FAKE = FAKE_ALL
check("reaching the rung is not reported as exhausted",
      P.scrape_game(236390, {"1": {"pt": 1, "up": True, "ts": 1}}, 100, quick=True)[2] is False)
P.get = lambda *a, **k: None
check("no reply on a quick check is NOT exhausted",
      P.scrape_game(236390, {"1": {"pt": 5, "up": True, "ts": NOW}}, 1000, quick=True)[2] is False)
revs = {str(i): {} for i in range(500)}
old = NOW - 800 * DAY
r = {"reviews": revs, "exhausted": True, "scraped_at": NOW - 6 * DAY}
check("full walk 6d ago -> quick, clock = scraped_at", P.quick_check_ok(r, old, NOW) == (True, NOW - 6 * DAY))
check("full walk 30d ago -> full", P.quick_check_ok(dict(r, walk_at=NOW - 30 * DAY), old, NOW)[0] is False)
check("quick checks do not reset the clock",
      P.quick_check_ok(dict(r, walk_at=NOW - 29 * DAY), old, NOW) == (True, NOW - 29 * DAY))
check("released 60d ago -> full every visit", P.quick_check_ok(r, NOW - 60 * DAY, NOW)[0] is False)
check("no release date -> quick", P.quick_check_ok(r, None, NOW)[0] is True)
check("list not fully held -> full", P.quick_check_ok(dict(r, exhausted=False), old, NOW)[0] is False)
check("at the ceiling -> the deep re-walk rule, not this one",
      P.quick_check_ok(dict(r, reviews={str(i): 0 for i in range(P.PER_GAME_CAP)}), old, NOW)[0] is False)
check("never scraped -> full", P.quick_check_ok({}, old, NOW)[0] is False)

print("\n== scraper: the REVIEW_FLOOR_DAYS floor under the review ladder ==")
import scraper as S
S.PICS_REV_DELTA = 0                       # keep the real pics.json out of it
now = int(S.time.time())
processed = {
    "1": {"appid": 1, "release_ts": now - 800 * DAY, "scraped_at": now - (S.REVIEW_FLOOR_DAYS + 1) * DAY},  # old, past the floor
    "2": {"appid": 2, "release_ts": now - 800 * DAY, "scraped_at": now - (S.REVIEW_FLOOR_DAYS - 1) * DAY},  # old, inside it
    "3": {"appid": 3, "release_ts": now - 100 * DAY, "scraped_at": now - 8 * DAY},   # 90-180d tier (7d), due
    "4": {"appid": 4, "release_ts": now - 800 * DAY, "scraped_at": now - 2 * DAY},   # old, store page moved
    "5": {"appid": 5, "scraped_at": now - 90 * DAY},                                # no release date
}
master = {1: 0, 2: 0, 3: 0, 4: now, 5: 0}
catalog = {"skipped": [], "pending": {}, "priority": [], "force_refresh": [], "recheck": {}}
_, refresh = S.select_work(master, True, processed, catalog)
check("an old game past the floor is queued", 1 in refresh)
check("an old game inside the floor is not", 2 not in refresh)
check("an undated game past the floor is queued", 5 in refresh)
check("the floor queues behind the tiers and last_modified",
      refresh.index(3) < refresh.index(1) and refresh.index(4) < refresh.index(1))
check("within the floor, oldest-scraped first", refresh.index(5) < refresh.index(1))
S.REVIEW_FLOOR_DAYS, keep = 0, S.REVIEW_FLOOR_DAYS
_, refresh = S.select_work(master, True, processed, catalog)
check("REVIEW_FLOOR_DAYS=0 turns it off", 1 not in refresh and 5 not in refresh and 3 in refresh)
S.REVIEW_FLOOR_DAYS = keep

print("\n== scraper: PICS review drift is measured from the PICS % at our last scrape ==")
S.PICS_REV_DELTA = 3
recent = now - 2 * DAY                     # inside the floor, past every tier: no other trigger
processed = {
    "11": {"appid": 11, "release_ts": now - 800 * DAY, "scraped_at": recent, "rating_pct": 89},
    "12": {"appid": 12, "release_ts": now - 800 * DAY, "scraped_at": recent, "rating_pct": 80},
    "13": {"appid": 13, "release_ts": now - 800 * DAY, "scraped_at": recent, "rating_pct": 50},
}
master = {11: 0, 12: 0, 13: 0}
catalog = {"skipped": [], "pending": {}, "priority": [], "force_refresh": [], "recheck": {},
           "pics_seen": {11: 74, 12: 80, 99: 60}}
pics = {11: 74, 12: 84, 13: 90}
_, refresh = S.select_work(master, True, processed, catalog, pics_rev=pics)
check("PICS far from our % but unmoved since our scrape -> not queued (the Dec 2026 loop)",
      11 not in refresh)
check("PICS moved 3+ points since our scrape -> queued", 12 in refresh)
check("no baseline yet -> not queued", 13 not in refresh)
check("...and the baseline starts from today's PICS %", catalog["pics_seen"].get(13) == 90)
check("a game no longer stored loses its baseline", 99 not in catalog["pics_seen"])
S.PICS_REV_DELTA = 0

print("\n" + ("ALL TESTS PASSED" if not fails
              else f"{len(fails)} FAILURE(S): " + "; ".join(fails)))
sys.exit(1 if fails else 0)
