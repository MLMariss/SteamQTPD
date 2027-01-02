#!/usr/bin/env python3
"""
Steam QHPP — recent-review refresher
====================================
A SEPARATE, independent job from scraper.py. It keeps each game's *recent*
(last-30-day) Steam review score fresh, so the frontend can show a recent-vs-all-time
trend (improving / stable / declining).

Why it's its own script + its own file:
  * scraper.py owns games.json (catalog, price, all-time rating, tags, last_update_ts).
  * THIS writes a separate recent.json keyed by appid -> {recent_pct, recent_count,
    recent_scraped_at}. Two Actions writing the same file would collide on push; two
    Actions writing *different* files never do (gitsync.py puts each job's own files on
    main's tip, so nobody's work is lost).

The recent score is a 30-day rolling window, so it drifts daily even with no new reviews.
How often a game is asked depends on whether it HAS a score, not on when it was last
patched (cooldown_days): every game with one is re-read daily, games that could get one
weekly, the long quiet tail monthly. Until Jan 2027 a game without a recent update waited 30
days whatever its reviews did: 4,787 of the 8,339 scores were on that track, and scores 14-30
days old were off by 7 points in the median, 29 of 70 by 10 or more. The job sat idle all the
while: nothing was due. Now ~14k calls a day, ~7 h.

The recent score mirrors Steam's store-page "Recent Reviews": the positive % of
reviews in the past 30 days, shown only once a game is >= 45 days old and has enough
recent reviews. Steam exposes no JSON field for it, so we reproduce its exact
definition from the public appreviewhistogram endpoint (sum the daily up/down buckets
over the trailing 30 days). Same formula + same data => the number matches the store
page, with no fragile HTML scraping.
"""

import json
import os
import sys
import time
from pathlib import Path

import gitsync                      # commits this job's own files to main (gitsync.py)

try:
    import requests
except ImportError:                  # coverage.py / freshness.py import this file for
    requests = None                  # cooldown_days() alone, and install nothing

# --------------------------------------------------------------------------- #
# CONFIG
# --------------------------------------------------------------------------- #
HERE = Path(__file__).resolve().parent
GAMES_FILE = HERE / "games.json"          # read-only here (owned by scraper.py)
RECENT_FILE = HERE / "recent.json"        # THIS file's output (committed)

STEAM_API_KEY = os.environ.get("STEAM_API_KEY", "").strip()   # not required (appreviews is keyless)
RUN_MINUTES = int(os.environ.get("RUN_MINUTES", "180"))
CHECKPOINT_SECONDS = 1800       # was 600: every commit is a new version in git history (§4); recent.json is 15 MB
TIME_BUFFER = 90

RECENT_WINDOW_DAYS = 30          # Steam's "Recent Reviews" window is the past 30 days
MIN_AGE_DAYS = 45                # Steam shows no recent score until a game is this old
SCORE_COOLDOWN_DAYS = 1          # a game with a recent score: daily
WATCH_COOLDOWN_DAYS = 7          # one that could get a score any week (see cooldown_days)
IDLE_COOLDOWN_DAYS = 30          # the rest
WATCH_REVIEWS = 100              # "could get one": this many reviews in all,
WATCH_AGE_DAYS = 180             # ...or released within this many days,
UPDATE_ACTIVE_DAYS = 90          # ...or patched within this many days
RECENT_MIN_COUNT = 10            # Steam suppresses the recent score below ~this many
                                 # reviews in the window (also our noise floor)
MAX_FAILURES = 5                 # unusable replies in a row before the run gives up

STEAM_DELAY = 1.5                # storefront limit (~200/5min) — shared with scraper if co-running
MAX_RETRIES = 4

HEADERS = {"User-Agent": "Mozilla/5.0 (steam-qhpp recent-refresher; github pages dataset builder)",
           "Accept-Language": "en-US,en;q=0.9"}
COOKIES = {"birthtime": "568022401", "mature_content": "1",
           "Steam_Language": "english", "wants_mature_content": "1"}

if requests is not None:
    SESSION = requests.Session()
    SESSION.headers.update(HEADERS)
    SESSION.cookies.update(COOKIES)

# "No usable reply", kept apart from "no score": a failure never overwrites a stored score.
FAILED = object()


def log(msg):
    print(msg, flush=True)


def get(url, *, params=None, timeout=30):
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = SESSION.get(url, params=params, timeout=timeout)
            if r.status_code == 429:
                wait = min(90, 5 * attempt)
                log(f"  429 rate-limited, sleeping {wait}s"); time.sleep(wait); continue
            if r.status_code == 403:
                log("  403 (soft-limit); cooling down 5 min"); time.sleep(300); continue
            r.raise_for_status()
            try:
                return r.json()
            except ValueError:
                return None
        except requests.RequestException as e:
            wait = min(30, 3 * attempt)
            log(f"  request error ({attempt}/{MAX_RETRIES}): {e}; retry in {wait}s")
            time.sleep(wait)
    return None


# --------------------------------------------------------------------------- #
# Recent score for one game — mirrors Steam's store-page "Recent Reviews"
# --------------------------------------------------------------------------- #
# Steam's "Recent Reviews" = positive % of reviews in the past 30 days, shown ONLY
# when the game has been on Steam >= 45 days AND has enough reviews in the window.
# There is no JSON field for it (Valve computes it server-side into the page HTML),
# so we reproduce Steam's exact definition from the public appreviewhistogram
# endpoint: sum the daily up/down buckets over the trailing RECENT_WINDOW_DAYS and
# take the positive ratio. Same formula, same data, same suppression rules => the
# number matches the store page to ~the percentage point, with no HTML scraping.
def _bucket_counts(b):
    """Pull (up, down) from one histogram bucket, tolerating field-name variants."""
    up = b.get("recommendations_up", b.get("up", 0))
    down = b.get("recommendations_down", b.get("down", 0))
    try:
        return int(up or 0), int(down or 0)
    except (TypeError, ValueError):
        return 0, 0


def can_have_score(review_count, release_ts, now):
    """Steam shows no recent score before a game is MIN_AGE_DAYS old, and a game with fewer
    reviews than RECENT_MIN_COUNT in all cannot have that many in a month: no call needed."""
    return ((review_count or 0) >= RECENT_MIN_COUNT
            and not (release_ts and now - release_ts < MIN_AGE_DAYS * 86400))


def recent_score(appid):
    """Return (recent_pct, recent_count) mirroring Steam's 30-day Recent Reviews, (None, 0)
    when Steam itself would show no recent score (too few recent reviews), or FAILED when the
    reply is no use. recent_count is the number of reviews in the trailing window."""
    now = time.time()
    data = get(f"https://store.steampowered.com/appreviewhistogram/{appid}",
               params={"l": "english"})
    if not isinstance(data, dict) or data.get("success") != 1:
        return FAILED
    results = data.get("results") or {}
    if not results.get("recent") and not results.get("rollups"):
        return FAILED                  # every game with reviews has buckets, even a dead one

    # Prefer the daily 'recent' series (covers ~the last month) and sum the trailing
    # RECENT_WINDOW_DAYS. Fall back to the most recent monthly rollup if no daily data.
    cutoff = now - RECENT_WINDOW_DAYS * 86400
    pos = neg = 0
    daily = results.get("recent") or []
    if daily:
        for b in daily:
            try:
                ts = int(b.get("date", 0))
            except (TypeError, ValueError):
                continue
            if ts >= cutoff:
                u, d = _bucket_counts(b)
                pos += u; neg += d
    else:
        rollups = results.get("rollups") or []
        if rollups:
            u, d = _bucket_counts(rollups[-1])
            pos += u; neg += d

    total = pos + neg
    # Too few reviews in the window -> Steam shows no recent score.
    if total < RECENT_MIN_COUNT:
        return None, 0
    return round(pos / total * 100), total


# --------------------------------------------------------------------------- #
# State
# --------------------------------------------------------------------------- #
def load_games():
    if not GAMES_FILE.exists():
        return []
    try:
        d = json.loads(GAMES_FILE.read_text(encoding="utf-8"))
    except ValueError:
        return []
    if d.get("sample"):
        return []
    return d.get("games", [])


def load_recent():
    if RECENT_FILE.exists():
        try:
            d = json.loads(RECENT_FILE.read_text(encoding="utf-8"))
            return d.get("recent", {})
        except ValueError:
            pass
    return {}


def save_recent(recent):
    RECENT_FILE.write_text(json.dumps(
        {"generated_at": int(time.time()), "window_days": RECENT_WINDOW_DAYS,
         "count": len(recent), "recent": recent},
        ensure_ascii=False, indent=2), encoding="utf-8")


def git_checkpoint(msg):
    """Commit recent.json on top of the current main (gitsync.py: tip-only fetch, no rebase)."""
    gitsync.commit(["recent.json"], msg)


# --------------------------------------------------------------------------- #
# Eligibility + priority
# --------------------------------------------------------------------------- #
def cooldown_days(rec, review_count, release_ts, last_update_ts, now):
    """Days before this game is looked at again. coverage.py and freshness.py import this, so
    their reports always measure against the real schedule."""
    age = (now - release_ts) / 86400 if release_ts else None
    if rec.get("recent_pct") is not None:
        return SCORE_COOLDOWN_DAYS
    if age is not None and age < MIN_AGE_DAYS + 1:
        return SCORE_COOLDOWN_DAYS     # costs no call, and picks the game up on day 45
    if ((review_count or 0) >= WATCH_REVIEWS
            or (age is not None and age < WATCH_AGE_DAYS)
            or (last_update_ts and now - last_update_ts <= UPDATE_ACTIVE_DAYS * 86400)):
        return WATCH_COOLDOWN_DAYS
    return IDLE_COOLDOWN_DAYS


def select_work(games, recent, now):
    """Due games as (appid, needs a call), in order: never looked at, then the shortest
    cooldown first, and the oldest first within each."""
    due = []
    for g in games:
        rec = recent.get(str(g["appid"]), {})
        sat = rec.get("recent_scraped_at", 0)
        cd = cooldown_days(rec, g.get("review_count"), g.get("release_ts"),
                           g.get("last_update_ts"), now)
        if now - sat >= cd * 86400:
            call = (rec.get("recent_pct") is not None     # only Steam's answer clears a score
                    or can_have_score(g.get("review_count"), g.get("release_ts"), now))
            due.append((cd if sat else 0, sat, int(g["appid"]), call))
    return [(aid, call) for _cd, _sat, aid, call in sorted(due)]


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    start = time.time()
    games = load_games()
    if not games:
        log("No real games.json yet (run scraper.py first); nothing to refresh.")
        return 0
    recent = load_recent()
    now = int(time.time())

    work = select_work(games, recent, now)
    blank = lambda: {"recent_pct": None, "recent_count": 0, "recent_scraped_at": int(time.time())}
    for aid, call in work:
        if not call:
            recent[str(aid)] = blank()
    work = [aid for aid, call in work if call]

    log(f"Catalog {len(games)} | recent.json has {len(recent)} | to ask now: {len(work)}")
    log(f"Budget: {RUN_MINUTES} min · window {RECENT_WINDOW_DAYS}d · cooldown "
        f"{SCORE_COOLDOWN_DAYS}d with a score, {WATCH_COOLDOWN_DAYS}d / {IDLE_COOLDOWN_DAYS}d without")

    budget = RUN_MINUTES * 60
    last_commit = time.time()
    done = failed = in_a_row = 0
    for aid in work:
        if budget - (time.time() - start) < TIME_BUFFER:
            log("Time budget reached; wrapping up.")
            break
        res = recent_score(aid)
        time.sleep(STEAM_DELAY)
        if res is FAILED:
            # Nothing is written: a stored score stays, and the game is due again next run.
            failed += 1; in_a_row += 1
            if in_a_row >= MAX_FAILURES:
                log(f"::warning::{in_a_row} unusable replies in a row from appreviewhistogram; "
                    f"stopping. Stored scores were kept.")
                break
            continue
        in_a_row = 0
        pct, count = res
        if pct is not None:
            recent[str(aid)] = {"recent_pct": pct, "recent_count": count,
                                "recent_scraped_at": int(time.time())}
            done += 1
            log(f"  recent {aid:>8}: {pct}% ({count} in {RECENT_WINDOW_DAYS}d)")
        else:
            # Steam would show no recent score. Stamp it so the cooldown applies.
            recent[str(aid)] = blank()
            log(f"  recent {aid:>8}: no recent score (suppressed)")

        if time.time() - last_commit > CHECKPOINT_SECONDS:
            save_recent(recent)
            git_checkpoint(f"recent: refreshed {done} this run ({len(recent)} tracked)")
            last_commit = time.time()

    save_recent(recent)
    git_checkpoint(f"recent: refreshed {done} ({len(recent)} tracked)")
    log(f"\nDone. Refreshed {done} recent scores, {failed} failed. {len(recent)} games tracked total.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
