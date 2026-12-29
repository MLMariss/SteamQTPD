#!/usr/bin/env python3
"""
Steam QHPP — playtime refresher (identity-keyed, sentiment-split)
=================================================================
A SEPARATE, independent job from scraper.py. It captures, per game, how long
reviewers have actually played it — split by whether they recommended it — from
Steam's public review list — `appreviews` until Valve switched it off on 22 Oct 2026,
IUserReviewsService/GetAppReviews since (the "X hrs on record" on each review card).

This maintains the BIG file (playtime_raw.json). A separate script,
playtime_summarize.py, reads this file and writes the small frontend-facing
playtime.json (medians + counts). One writer per file:
  * scraper.py -> games.json, recent_refresh.py -> recent.json, etc.
  * THIS -> playtime_raw.json     (per-review detail; scraper working set)
  * playtime_summarize.py -> playtime.json   (summarized medians for the frontend)

------------------------------------------------------------------------------
WHY IDENTITY-KEYED (recommendationid), not a cursor position
------------------------------------------------------------------------------
`filter=recent` orders reviews newest-first, so a cursor is a position in an
ordering that SHIFTS every time new reviews arrive (they insert at the top). A
saved cursor therefore can't reliably "resume" — after new reviews land it points
at different reviews than before. The fix is to track review IDENTITY, not
position: every review has a stable `recommendationid` that never moves.

Each scrape walks from the top (newest) and, per review:
  * unseen id  -> add it (new review, or deeper-than-before on first pass)
  * known id   -> we've reached reviews we already have. Because new reviews are
                  always at the top, a run of known ids means everything below is
                  also known -> we can stop growing.
This makes every run BOTH an update (new reviews caught at the top) AND, on
demand, a deepening (keep walking past known ids into genuinely-unseen older
reviews via the cursor). Re-runs can't double-count: known ids are recognised.

------------------------------------------------------------------------------
REFRESH-ON-REVISIT (fixes playtime drift)
------------------------------------------------------------------------------
`playtime_forever` is a LIVE value — a reviewer we saw at 40h may now be at 120h
because they kept playing. When a walk passes over a review we already store, we
UPDATE its stored playtime to the freshly-returned value (free — we already
fetched the page). So the reviews most likely to still be changing (recent ones,
near the top) stay current at no extra request cost.

------------------------------------------------------------------------------
GUARDRAILS (keep the in-repo file from ballooning)
------------------------------------------------------------------------------
G1 — per-game cap, laddered: a game's ceiling is not one flat number but a RUNG
     of DEPTH_LADDER (1000 -> 2000 -> 3000), picked from how many reviews it
     already holds. The first touch fills to 1000 and moves on, so the frontier
     drains fast; each later visit — on the game's normal cooldown, no extra
     visits — walks one rung deeper. Only the ~10% of games with >1000 reviews
     ever climb. When at its rung and new reviews arrive, the OLDEST stored are
     dropped (ring-buffer by timestamp) so the window slides forward.
     WHY DEEPEN AT ALL: the newest-N sample is nearly unbiased (measured 1.03x vs
     full history), so this is not a bias fix — it is a NOISE fix. At newest-200,
     51% of games sit >10% off their true median; at 600 that falls to 24%. The
     sharpest win is the MINORITY sentiment side, which on capped games has a
     median of just 158 reviews (61% under 200) — and that thin side is exactly
     what the "played long, still says skip it" signal is computed from.
G2 — low commit churn: this script commits each shard periodically DURING the
     run (every ~30 min) plus once when that shard is finished, rather than on
     every checkpoint.
     Committing during the run (not only at the end) matters because GitHub runners
     are ephemeral: a single end-of-run commit means a cancelled / timed-out /
     evicted 3-hour job loses ALL its work when the runner's disk is destroyed.
     ~30-min commits bound that loss to ~30 min while keeping history growth modest
     (a 3h run makes ~6 commits, not ~18 and not 1).
G3 — history pruning: deferred (add a scheduled squash workflow if/when the repo
     actually grows). Not needed at current scale.

------------------------------------------------------------------------------
RATE-LIMIT ISOLATION
------------------------------------------------------------------------------
Hits store.steampowered.com, sharing a ~200-request / 5-minute / IP budget with
scraper.py, price_and_sale.py, and recent_refresh.py. A 403 soft-limit costs a
5-MINUTE cooldown. This job runs in its OWN cron slot, staggered away from the
other storefront jobs (see playtime.yml), so it runs with the budget to itself.
Do NOT co-schedule it with the other storefront jobs without re-tuning delays.
"""

import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

import gitsync                      # commits this job's own files to main (gitsync.py)

try:
    import requests
except ImportError:                  # pragma: no cover - see note below
    # This module doubles as the SINGLE SOURCE OF TRUTH for the refresh ladder:
    # coverage.py / freshness.py `import playtime_refresh` purely to read
    # cooldown_days() + the tier constants, so their generated docs can never drift
    # from the real gate (they used to hard-copy the constants, and silently rotted —
    # see COVERAGE.md history). Those two jobs are deliberately stdlib-only (no pip
    # install step in coverage.yml / freshness.yml), so a hard `import requests` here
    # would break them. Degrade to None instead: every scraping path below goes
    # through SESSION and fails loudly at first use if requests is genuinely absent,
    # while the pure-logic half of this file stays importable anywhere.
    requests = None

# --------------------------------------------------------------------------- #
# CONFIG
# --------------------------------------------------------------------------- #
HERE = Path(__file__).resolve().parent
GAMES_FILE = HERE / "games.json"                 # read-only here (owned by scraper.py)
RAW_FILE = HERE / "playtime_raw.json"            # LEGACY monolith — split into shards on first run

# --- sharding (GitHub's 100 MB/file hard limit) ---------------------------- #
# A single playtime_raw.json crossed GitHub's 100 MB file-size limit at ~6,850 games
# (98 MB), which made every push get rejected — and because the commit code swallowed
# the error, runs went green with nothing committed and the whole pipeline silently
# froze. The full addressable set (~78k games) would be ~1.1 GB in one file, so the
# per-review working set is split into shards under playtime_raw/NN.json, keyed by
# (appid // 10) % NSHARDS. Each shard tops out ~18 MB at full coverage (raise NSHARDS to
# shrink further). A run processes SEVERAL buckets, chosen hottest-first by how many of
# their games are due under the refresh ladder, with the run-number bucket always
# included as a starvation guard (see MAX_SHARDS_PER_RUN below). Each shard is loaded,
# worked and committed one at a time, so commits stay small, peak memory stays at ~one
# shard, and only a single writer ever touches a given shard.
NSHARDS = 64
SHARD_DIR = HERE / "playtime_raw"                # directory of NN.json shards (replaces the monolith)
# Shard-key version. Bump this whenever shard_of() changes — ensure_sharding() reads the
# version stamped in the shards and does a one-time reshard when it doesn't match.
SHARD_KEY_VER = 2

def shard_of(appid):
    # Steam appids are ~100% multiples of 10, so `appid % NSHARDS` piles every game into
    # the even buckets (odd buckets get ~nothing) — half the shards wasted, the rest 2x
    # size. Dividing by 10 first strips that factor, so the quotient spreads evenly across
    # all 64 buckets (measured max/mean ~1.05, 0 empty).
    return (int(appid) // 10) % NSHARDS

def shard_path(bucket):
    return SHARD_DIR / f"{bucket:02d}.json"

def rotation_bucket():
    """The round-robin bucket for this run, by CI run number. Kept as a belt-and-braces
    FLOOR under the staleness sweep: the sweep already guarantees the oldest shards are
    served first, but if header timestamps are ever unreadable (all equal), this bucket
    still forces a rotating visit so no shard can be skipped indefinitely. Local / manual
    runs (no GITHUB_RUN_NUMBER) default to 0."""
    try:
        return int(os.environ.get("GITHUB_RUN_NUMBER", "0")) % NSHARDS
    except ValueError:
        return 0


def last_sweep(shard):
    """When the rotation last worked through this shard: its `swept_at`. A shard written
    before that stamp existed answers with the median `scraped_at` of its games."""
    if shard.get("swept_at"):
        return shard["swept_at"]
    ages = sorted(r.get("scraped_at", 0) for r in (shard.get("games") or {}).values())
    return ages[len(ages) // 2] if ages else 0


def _header_swept_at(bucket):
    """`swept_at` read from the first ~200 bytes, so the sweep never parses 24 MB x 64."""
    p = shard_path(bucket)
    if not p.exists():
        return 0
    with p.open("rb") as fh:
        head = fh.read(200).decode("utf-8", "ignore")
    m = re.search(r'"swept_at"\s*:\s*(\d+)', head)
    return int(m.group(1)) if m else 0


def shard_last_scraped(bucket):
    """When the rotation last completed this shard; 0 when the file doesn't exist yet (a
    never-written shard is maximally stale -> swept first).

    NOT `generated_at`, which every write moves: the fast lane rewrites ~12-22 shards a run
    to add one new game each, so sweeping by it sent those shards to the back of the queue
    unworked. By 29 Dec 2026 two shards had gone 50+ days without a pass and 13 over three
    weeks, while every `generated_at` read under two days. Filesystem mtime is no use either:
    a fresh CI checkout stamps every file with the checkout time."""
    swept = _header_swept_at(bucket)
    if swept or not shard_path(bucket).exists():
        return swept
    try:
        return last_sweep(json.loads(shard_path(bucket).read_text(encoding="utf-8")))
    except ValueError:
        return 0


def forced_shards():
    """Buckets pinned into this run via the FORCE_SHARDS env (e.g. '27' or '27,5,60'),
    processed before the sweep. De-duped, in the order given; out-of-range or non-numeric
    tokens are dropped. Empty when the env is unset — the normal path."""
    out = []
    for tok in os.environ.get(FORCE_SHARDS_ENV, "").replace(" ", "").split(","):
        if not tok:
            continue
        try:
            b = int(tok)
        except ValueError:
            continue
        if 0 <= b < NSHARDS and b not in out:
            out.append(b)
    return out


# --- multi-shard, STALENESS-SWEEP scheduling ------------------------------- #
# WHY THIS EXISTS. The original design processed exactly ONE shard per run
# (GITHUB_RUN_NUMBER % 64), which capped any individual game's refresh cadence at
# "once per 64 runs" — ~8 days at 8 runs/day — no matter how hot it was. So a run was
# made to work MANY shards, but chosen HOTTEST-FIRST (most due games per shard). That
# swapped one starvation for another: a stable hot core of ~12 shards won the slots
# every run and stayed fresh (~0.1d), while every shard NOT in that core fell back to
# the once-per-run anchor — i.e. right back to the ~8-day tail. Measured on main: 23 of
# 64 shards >5 days stale, worst 8.4 days. That tail is where Black Flag Resynced
# (shard 27) sat un-refreshed for 8 days even though it was the single most-overdue hot
# game in the catalog — because select ranked by a shard's TOTAL due-count, and one
# blazing game can't lift a shard whose total is below the core's.
#
# THE FIX: select shards by STALENESS, oldest-scraped first — a fair sweep, not a greedy
# grab. Every run drains the shards that have waited longest, so the whole set cycles on
# a BOUNDED schedule (max wait = ceil(NSHARDS / (shards_per_run * runs_per_day))) instead
# of a hot core monopolising the budget. Per-game priority is NOT lost — it just lives at
# the right layer: the overdue-ratio ladder still orders games WITHIN a shard once it is
# open, so hot games are served first; the sweep only decides which shards open, and
# guarantees none is skipped. Because runs finish their shards in ~2 min each and were
# idling ~87% of the 180-min budget, MAX_SHARDS_PER_RUN is also raised well above 12 —
# the time was always there, the cap was leaving it unused.
#
# The load-bearing invariant is unchanged: ONE WRITER PER FILE. The `steam-playtime-raw`
# concurrency group guarantees no two raw runs overlap, so a run may open/mutate/commit
# as many shards as the time budget allows and no other job ever touches them.
#
# SCORING IS HEADER-ONLY. Choosing shards must not read shard bodies (~18 MB each, ~1.1 GB
# total). Due-counts come from games.json alone (loaded once); shard staleness comes from
# a ~200-byte header read per shard (`swept_at`, the second key in each file) — not the
# body. So the sweep stays O(catalog) + 64 tiny reads, never gigabytes.
MAX_SHARDS_PER_RUN = int(os.environ.get("MAX_SHARDS_PER_RUN", "24"))
SHARD_MIN_HOT = int(os.environ.get("SHARD_MIN_HOT", "1"))   # skip shards with fewer due games than this
# Optional manual override, e.g. FORCE_SHARDS="27" or "27,5,60": pin specific buckets into
# this run (processed FIRST), for pushing a known game through on demand without waiting for
# the sweep to reach it. Out-of-range / non-numeric entries are ignored.
FORCE_SHARDS_ENV = "FORCE_SHARDS"

STEAM_API_KEY = os.environ.get("STEAM_API_KEY", "").strip()  # not required (GetAppReviews is keyless)

# Valve switched store.steampowered.com/appreviews off on 22 Oct 2026 (it has redirected to
# the store front page since, so every walk ended on page 1 with "+0 reviews"). GetAppReviews
# replaces it: parameters in input_json, the reply wrapped in "response". Steam IGNORES a
# spelling it doesn't know and counts its defaults instead (English + Steam purchases only),
# so these were measured on a runner (review_probe.py Q0, 25 Oct 2026) — the same values
# scraper.py sends. A string filter ("recent") is ignored the same way and leaves the
# helpful-first order, which would break the newest-first walk below.
REVIEWS_API = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"
REVIEWS_ALL = {"languages": ["all"], "purchase_type": 1}
REVIEWS_NEWEST_FIRST = 1             # measured: newest-first over the whole list, 100/page, clean cursor
RUN_MINUTES = int(os.environ.get("RUN_MINUTES", "180"))
# G2 (revised): commit the raw file to git every COMMIT_SECONDS *during* the run —
# not once at the end. A single end-of-run commit is fragile: GitHub runners are
# ephemeral, so if a 3-hour job is cancelled / times out / gets evicted before the
# final commit, the runner's disk is destroyed and the ENTIRE run's work is lost.
# Committing every ~30 min means an interruption loses at most ~30 min, while still
# keeping history growth modest (a 3h run makes ~6 commits, not ~18 and not 1).
COMMIT_SECONDS = 1800             # 30 min: git-commit the raw file this often
TIME_BUFFER = 90

# --- sampling / growth ----------------------------------------------------- #
# On a normal pass we try to reach TARGET_REVIEWS *stored* reviews per game. New
# reviews at the top are always taken; growth beyond what we have walks deeper.
TARGET_REVIEWS = int(os.environ.get("TARGET_REVIEWS", "200"))
PER_PAGE = 100                    # GetAppReviews hard max is 100/page
# One-off deep pass: `DEEPEN_TARGET=1000 python playtime_refresh.py` raises the
# target for THIS run and prefers games below it. Capped by PER_GAME_CAP.
DEEPEN_TARGET = int(os.environ.get("DEEPEN_TARGET", "0"))

# --- G1: per-game cap, as a DEPTH LADDER ----------------------------------- #
# Rungs a game climbs one step per visit, chosen by how many it already holds.
# 1000 stays the FIRST touchpoint so a fresh game is filled and released quickly
# (the frontier keeps draining); 3000 is the absolute ceiling.
#
# Sizing (measured against the live corpus, 2026-07):
#   * only 8,386 games (10.6% of coverage) have >1000 reviews, so the ladder
#     touches a small, high-value slice — the popular titles people actually open;
#   * at ~50 B/review, 3000 costs +7.8 MB/shard -> ~21 MB max vs GitHub's 100 MB
#     per-file limit, so file size is nowhere near binding;
#   * the one-time climb is ~44 h of scrape time. Spread over the normal 7-day
#     cooldown it lands in ~3 weeks at ~10% of the daily budget, then falls back
#     to roughly today's cost (a game at its rung stops on SEEN_STREAK_STOP).
# The real long-term cost is git growth, not file size: shards are rewritten whole
# on every commit, so raw storage roughly doubles (777 MB -> ~1.3 GB). 3000 was
# chosen over 5000 for exactly that reason — ~70% of the benefit for ~60% of the
# bytes. Raising the ceiling later is a one-line change to DEPTH_LADDER.
DEPTH_LADDER = (1000, 2000, 3000)
PER_GAME_CAP = DEPTH_LADDER[-1]   # absolute ceiling; no game ever exceeds this


def cap_for(held):
    """This visit's depth rung for a game currently holding `held` reviews.

    Returns the first rung strictly above `held`, so a game climbs exactly one step
    per visit and then stops: 0-999 -> 1000, 1000-1999 -> 2000, 2000+ -> 3000.
    Deliberately NOT used for eligibility — `held < cap_for(held)` is true by
    construction, which would make every game permanently due. Deepening piggybacks
    on the normal cooldown instead, so it costs no extra visits (see is_eligible)."""
    for rung in DEPTH_LADDER:
        if held < rung:
            return rung
    return DEPTH_LADDER[-1]


# --- Ceiling staleness: periodic FULL re-walk ------------------------------ #
# THE PROBLEM. Once a game holds the full PER_GAME_CAP, a normal visit only pulls
# the top ~100 new reviews and refreshes only THOSE 100 playtimes (the walk breaks
# as soon as len >= target). Positions 100..CAP then FREEZE — but playtime_forever
# keeps growing, so a game that sits at the ceiling reports ever-staler playtimes.
#
# THE FIX (two triggers, whichever fires first). A game at the ceiling gets a DEEP
# re-walk — every held playtime refreshed, all new reviews caught up — when either:
#   * REWALK_DAYS since its last full walk (the TIME backstop — playtime staleness
#     is clock-driven, so this is the load-bearing one; catches slow-churn back-
#     catalogue that the review-count trigger alone would leave frozen forever), OR
#   * its review_count grew by REWALK_DELTA since the last full walk (the CHURN
#     accelerator — catches trending games sooner than the backstop would).
#
# NOT A BATCH. Each game carries its own `walk_at` / `rc_at_walk` anchors, stamped
# when it last did a full walk — which for most games is when the depth ladder first
# filled them (staggered across the rotation as it fills now). So due-dates are
# spread across the calendar per game; there is no synchronised once-a-month sweep.
# It also adds NO visits: a ceiling game is already visited every cooldown to catch
# new reviews — this just makes roughly every REWALK_DAYS-th of those visits deep.
REWALK_DAYS = int(os.environ.get("REWALK_DAYS", "30"))    # time backstop
REWALK_DELTA = int(os.environ.get("REWALK_DELTA", "1000"))  # +reviews churn accelerator
# The churn accelerator can't fire more often than this, so a mega-game earning
# 1000s of reviews a week can't thrash a deep re-walk every visit (its newest-CAP
# window is already the freshest slice — it does not need constant deep passes).
REWALK_MIN_DAYS = 7

# --- Quick checks: the same rule below the ceiling (Dec 2026) --------------- #
# A game whose whole list we already hold (`exhausted`, under PER_GAME_CAP) was walked to the
# end of that list on EVERY visit, because its rung is always above what it holds. A game with
# 1,000-2,999 reviews is due every 5 days, so 4,800 of them cost ~9 of the ~18 h/day the
# ladder asked for, against ~8.5 h/day of runs, and half the catalogue sat past its window.
# Such a game now gets a QUICK CHECK (stop once the newest reviews are ones we hold) until
# REWALK_DAYS have passed since its last full walk. Games released within QUICK_MIN_AGE_DAYS
# keep the full walk every visit: their reviewers' playtimes are still climbing fast.
QUICK_MIN_AGE_DAYS = 90

# --- stop-on-seen tuning --------------------------------------------------- #
# When growing, stop after this many CONSECUTIVE already-known reviews (a small
# cushion absorbs minor reordering at the boundary without walking the whole list).
SEEN_STREAK_STOP = 50

COOLDOWN_DAYS = 7                 # legacy flat cooldown (kept as the ladder's fallback)
NOUPDATE_COOLDOWN_DAYS = 30       # dormant games: refresh far less often
UPDATE_ACTIVE_DAYS = 90           # "recently updated" = patched within this many days

# --- age-tiered refresh ladder (ported from the review-refresh ladder, ARCHITECTURE §6) --- #
# A flat 7d/30d cooldown treats a game released yesterday the same as one from 2019.
# But review playtime moves fastest exactly where the flat gate is slowest: a brand-new
# release accumulates its entire review corpus in the first days, and each reviewer's
# `playtime_forever` is still climbing. Waiting 7 days there means the medians the
# frontend shows for the most-searched games on the site are the stalest data we hold.
#
# So the cooldown now scales with RELEASE AGE, coarsely (4 tiers, not the 7-tier review
# ladder — playtime costs ~2-20 requests/game vs 2 for a review refresh, so a finer
# ladder at the top would blow the storefront budget for little gain):
#
#   released  0-7d   -> 1d    the corpus is still forming; refresh daily
#   released  7-30d  -> 3d    still moving, but the shape is set
#   released 30-90d  -> 7d    matches the old "actively updated" cooldown
#   older            -> 30d   matches the old dormant cooldown
#
# REVIEW-COUNT BOOST: a game with >1k all-time reviews has both the most churn and the
# most site traffic, so each tier's cooldown is HALVED for it. This is what keeps a
# popular older game (a perennial like a Souls title) fresher than a dead new release.
AGE_TIER_DAYS = [
    (7,   1),      # released within 7 days   -> 1-day cooldown
    (30,  3),      # within 30 days           -> 3-day
    (90,  7),      # within 90 days           -> 7-day
]
AGE_TIER_FALLBACK_DAYS = 30        # older than the last edge
HOT_REVIEWS_BOOST = 1000           # >this many all-time reviews halves the cooldown
HOT_BOOST_FACTOR = 0.5
MIN_COOLDOWN_HOURS = 12            # floor: never re-walk the same game twice in 12h

# POPULARITY FLOOR — aligns playtime cadence with the HLTB fast lane (hltb_refresh.py
# POPULAR_TIERS / ARCHITECTURE §8). The age ladder above keys on RELEASE AGE, so a
# popular perennial (>1k reviews, years old) lands on the 30-day back-catalogue tier —
# even halved that is 15 days. But HLTB re-checks those exact games every 5 days, and
# both signals are driven by the same live player population: if HLTB submissions are
# worth a 5-day look, the reviewers' `playtime_forever` is churning just as fast. Left
# alone this is the very "most-viewed games refreshed least often" anti-pattern the HLTB
# fix was built to kill — playtime just inherited it on the old tiers.
#
# So each game's age-tier cooldown is min()'d against a review-count tier, IDENTICAL in
# shape to HLTB's. min() semantics mean it can only ever pull a refresh FORWARD, never
# delay one: it bites only where the age ladder is too slow for a high-traffic game (the
# 30-90d and older tiers), and leaves the aggressive fresh-release fast lane (halved to
# 12h-1.5d) untouched — those are already faster than the floor. Net effect is a
# REDISTRIBUTION toward hot back-catalogue games within the same rate envelope (the
# overdue-ratio priority keeps genuinely-new releases ahead of them), not more requests.
POPULAR_FLOOR_TIERS = [
    (1000, 5),      # >1000 all-time reviews -> refresh at least every 5 days  (HLTB: 5d)
    (500, 10),      # >500                   -> at least every 10 days         (HLTB: 10d)
]


def popular_floor_days(review_count):
    """The popularity-tier cooldown FLOOR (in days) for a game, or None when it isn't
    popular enough to qualify. Mirrors hltb_refresh.popular_window_days so the two jobs
    re-check the same hot games on the same cadence. Strict `>` matches the HLTB edge."""
    rc = review_count or 0
    for edge, days in POPULAR_FLOOR_TIERS:
        if rc > edge:
            return days
    return None


def cooldown_days(released_ts, last_update_ts, review_count, now):
    """The refresh cooldown (in DAYS, may be fractional) for one game.

    Primary axis is release age via AGE_TIER_DAYS. When `released_ts` is missing (a
    sizeable slice of the catalog has no parsed release date), we fall back to the
    legacy last_update_ts behaviour so those games are never treated as brand-new and
    hammered — unknown age is the conservative case, not the eager one.

    The >1k-review boost halves whichever tier applies; the popularity FLOOR then
    min()'s that against a review-count tier (aligning with HLTB), so a popular
    back-catalogue game can't sit on the slow older tiers. Both are bounded below by
    MIN_COOLDOWN_HOURS so no game can be re-walked more than twice a day even at the top
    of the ladder. Pure function — unit-testable, no I/O."""
    base = None
    if released_ts:
        age_days = (now - released_ts) / 86400.0
        if age_days >= 0:                       # guard against future-dated releases
            for edge, days in AGE_TIER_DAYS:
                if age_days < edge:
                    base = days
                    break
            if base is None:
                base = AGE_TIER_FALLBACK_DAYS
    if base is None:
        # No usable release date -> legacy behaviour keyed off patch activity.
        actively_updated = last_update_ts and (now - last_update_ts) <= UPDATE_ACTIVE_DAYS * 86400
        base = COOLDOWN_DAYS if actively_updated else NOUPDATE_COOLDOWN_DAYS
    if (review_count or 0) > HOT_REVIEWS_BOOST:
        base *= HOT_BOOST_FACTOR
    # Popularity floor: only ever pulls the cooldown FORWARD (min), keeping high-traffic
    # games on the same cadence HLTB re-checks them. Applies on ANY axis (age-tier or the
    # legacy no-release-date path), so a popular game with no parsed release date is
    # rescued from the 30-day dormant cooldown too.
    pop = popular_floor_days(review_count)
    if pop is not None:
        base = min(base, pop)
    return max(base, MIN_COOLDOWN_HOURS / 24.0)


def _released_ts(g):
    """Best-effort release timestamp from a games.json record. The catalog has carried
    a few different key spellings over its life, so we probe them in order rather than
    hard-coding one and silently returning None for older rows. Non-numeric or absent
    -> None, which cooldown_days() treats as 'unknown age' (conservative)."""
    for key in ("released_ts", "release_ts", "release_date_ts", "released_at"):
        v = g.get(key)
        if isinstance(v, (int, float)) and v > 0:
            return int(v)
    return None
MIN_SEGMENT_FOR_MEDIAN = 3        # below this many samples, a segment median is null
# Hard eligibility floor: a sentiment-split median needs a usable sample, so we don't
# spend request budget on games that cannot produce one. This is "skip for now", NOT
# permanent exclusion: eligibility is re-checked every run against the live
# review_count from games.json, so a game re-qualifies the moment it crosses.
#
# FIVE IS THE EXACT MATHEMATICAL FLOOR, not a guess. A median publishes when either
# sentiment side holds at least MIN_SEGMENT_FOR_MEDIAN (3) samples. Split 5 reviews
# into two buckets and one bucket ALWAYS holds >= 3 — pigeonhole, no sampling involved.
# At 4 a 2/2 split yields nothing; at 3 a 2/1 split yields nothing. So 5 is the smallest
# review count at which a usable median is guaranteed, and every game at or above it
# yields one.
#
# This was 10, justified in-comment by "removes ~41k unusable games from the queue,
# leaving budget for the ~52k that can actually yield data". That claim was wrong:
# games in the 5-9 band are not unusable, they yield a median 100% of the time. The
# floor was discarding 15,561 games that each cost ONE page request to cover.
#
# Cost of 10 -> 5: addressable set 81,655 -> 97,216 (+19.1%). One-off first-touch
# backfill ~15,561 requests (~6.5 h of STEAM_DELAY, drained in controlled batches by
# the phase-0 fast lane). Ongoing, 93% of the band is 90 d+ old and lands on the 30-day
# tier, so steady state is ~519 extra visits/day ≈ 13 min/day — about 1.6% of daily
# throughput. It also aligns this gate exactly with ratings_summarize.py's
# MIN_REVIEWS_FOR_RATING = 5, removing a long-standing mismatch between the two.
MIN_REVIEWS_FLOOR = 5

# LOW-YIELD APPIDS (the DLC dead-end loop). A DLC's store page reports the BASE game's
# review count, but `appreviews` for that appid returns almost nothing. Measured live:
# DOOM Eternal: The Ancient Gods Part One (1098292) claims 6,412 reviews in games.json
# and the API serves exactly 1; Part Two (1098293) claims 5,448 and serves 2.
#
# That combination is a permanent budget leak. is_eligible()'s "still filling" fast path
# (`held < target and not exhausted`) bypasses the cooldown entirely, so it returns True
# on EVERY visit, forever — those two records were being re-walked every run, 2.4 h
# apart, to re-fetch the same single review. They can never reach
# MIN_SEGMENT_FOR_MEDIAN, so they are also permanently absent from playtime.json.
#
# The fix is deliberately NOT a permanent retirement flag. `exhausted` already has a
# history of being set wrongly (see the short-page note in scrape_game — one unlucky
# page used to retire a game for good), so this only takes away the FAST PATH: after
# two consecutive visits that grow nothing while holding far less than the catalog
# claims, the game drops back to its normal ladder cooldown instead of every run. It is
# still re-walked, just at 30-day cadence rather than 3-hourly, and any real growth or a
# materially higher catalog count clears the strikes immediately.
LOW_YIELD_RATIO = 0.10       # holding <10% of the catalog's count = the API isn't serving them
LOW_YIELD_STRIKES = 2        # consecutive fruitless visits before dropping the fast path
LOW_YIELD_REOPEN = 1.5       # catalog count growing this many x since re-opens the fast path

# FIRST-TOUCH FAST LANE (phase 0). The gate on a new release getting playtime is not
# its review count — it is WHEN ITS SHARD NEXT OPENS. A never-seen game scores 1300 in
# priority() and would be served immediately, but only once the sweep reaches its
# bucket, and the measured shard-open interval is ~46 h median / ~81 h worst. That is
# the whole day-1..day-5 coverage hole (25% at day 1, ~93% by day 6): the game is not
# starved of budget, it is waiting in a queue that opens twice a week.
#
# A first touch is the cheapest visit there is — for most games ONE page request (page 1
# already satisfies FIRST_TOUCH_TARGET, so the walk breaks immediately), so the entire
# never-seen frontier is minutes of budget. This phase serves it across ALL shards
# before the normal rotation starts, instead of making each game wait for its bucket.
# The exception is a release the catalog already shows as popular, which gets the ladder's
# first rung instead of one page — see first_touch_target() and FIRST_TOUCH_HOT_REVIEWS
# for why one page is not a sample on a game taking reviews by the minute.
#
# It deliberately breaks the "one shard open at a time" rule only in the sense that it
# touches many buckets in one phase — the batch is GROUPED BY SHARD and processed shard
# by shard, so peak memory is still one shard, and one-writer-per-file is untouched
# (this job remains the sole writer of playtime_raw/). A separate workflow was
# considered and rejected: it would either queue forever behind this job's concurrency
# group, or become a second writer to the same shards.
#
# Set FIRST_TOUCH_BATCH=0 to disable the phase entirely.
FIRST_TOUCH_BATCH = int(os.environ.get("FIRST_TOUCH_BATCH", "300"))
FIRST_TOUCH_TARGET = 100          # == PER_PAGE: exactly one page per game

# ONE PAGE IS NOT ALWAYS A SAMPLE. The fast lane's one-page stake is sized for the game it
# usually lands on: a release taking a handful of reviews a day, where 100 reviews is most of
# the game and days of its life. On a big launch it buys something else entirely. Measured on
# WARDOGS (appid 1867240) 2026-09-16: 60,202 reviews at 81%, and its stored sample was the
# 100-review first-touch page — 0.17% of the game, and because it launched into ~14 reviews a
# MINUTE, all 100 were written inside a SEVEN-MINUTE window of launch evening. It rated 48.3%
# off that, 35 points under Steam, and sat there for 5 days waiting for its shard to open
# (~46 h median, ~81 h worst). The frontend now refuses to show such a sample at full
# confidence (ratings_summarize.py's sliver gate), but a grayed number is a number we failed
# to produce — the real fix is not to take a seven-minute sample in the first place.
#
# So the stake is sized by what the CATALOG already knows about the game. A release the store
# says has >= FIRST_TOUCH_HOT_REVIEWS is walked to FIRST_TOUCH_HOT_TARGET — rung 1 of
# DEPTH_LADDER, exactly what its first normal visit would have given it, just taken on day one
# instead of two days later.
#
# Cost is bounded three ways and stays small: games this popular are rare in the frontier
# (measured 2026-09-16: 5 of 95,297 rated games sit at exactly the first-touch 100 with >10k
# reviews), FIRST_TOUCH_HOT_MAX caps how many any single run will deepen, and the sweep's
# existing per-game time_left() check still ends the phase when the budget runs out. A hot
# touch is ~10 pages / ~15 s at STEAM_DELAY against ~1.5 s for a cold one.
FIRST_TOUCH_HOT_REVIEWS = 10_000  # catalog review count at which one page stops being a sample
FIRST_TOUCH_HOT_TARGET = DEPTH_LADDER[0]   # give those the ladder's first rung immediately
FIRST_TOUCH_HOT_MAX = int(os.environ.get("FIRST_TOUCH_HOT_MAX", "25"))   # deep touches per run


def first_touch_target(review_count):
    """Depth for ONE first touch, from the catalog's own review count for that game.

    `review_count` comes from games.json and can be None for a game the scraper has seen but
    not counted — treat that as cold, since we have no evidence it is big."""
    if (review_count or 0) >= FIRST_TOUCH_HOT_REVIEWS:
        return FIRST_TOUCH_HOT_TARGET
    return FIRST_TOUCH_TARGET
# The fast lane spreads a small number of games over MANY shards (80 games hit 40
# buckets in the measured frontier), and one commit per shard would mean ~40 pushes of
# a ~21 MB file per run. Shards are therefore saved as they finish but committed in
# groups. Keep this modest: _robust_commit snapshots each shard's bytes in memory
# before resetting to origin/main, so the group size is also the memory ceiling
# (8 x ~21 MB). Phase 2's one-commit-per-shard cadence is untouched — there each shard
# is minutes of work, so an immediate commit is the right checkpoint.
FIRST_TOUCH_COMMIT_GROUP = int(os.environ.get("FIRST_TOUCH_COMMIT_GROUP", "8"))

STEAM_DELAY = 1.5                 # storefront limit (~200/5min); at 1.5s this run sits AT the
                                  # ceiling (no headroom). Matches recent_refresh.py, which
                                  # already sustains 3h storefront passes at 1.5s — so this is
                                  # proven viable on a dedicated runner. Was 2.0 (150/5min, 50
                                  # headroom); dropped for the 8-slot aggressive backfill. If 403
                                  # log lines spike after deploy, revert to 2.0.
MAX_RETRIES = 4

HEADERS = {"User-Agent": "Mozilla/5.0 (steam-qhpp playtime-refresher; github pages dataset builder)",
           "Accept-Language": "en-US,en;q=0.9"}
COOKIES = {"birthtime": "568022401", "mature_content": "1",
           "Steam_Language": "english", "wants_mature_content": "1"}

if requests is not None:
    SESSION = requests.Session()
    SESSION.headers.update(HEADERS)
    SESSION.cookies.update(COOKIES)
else:
    SESSION = None                   # import-only mode; see the requests import above


def log(msg):
    print(msg, flush=True)


def get(url, *, params=None, timeout=30):
    """Same retry/backoff contract as the other storefront scrapers."""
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
# Per-review extraction
# --------------------------------------------------------------------------- #
# Big-file per-review record (kept minimal — this is the storage cost driver):
#   recommendationid -> {"pt": <playtime_forever minutes>,
#                        "up": <voted_up bool>,
#                        "ts": <timestamp_updated unix>}   # for ring-buffer + future smart-refresh
def _parse_review(rv):
    """Return (recommendationid, record) or None if unusable (no id / no playtime)."""
    rid = rv.get("recommendationid")
    if not rid:
        return None
    a = rv.get("author") or {}
    pt = a.get("playtime_forever")
    try:
        pt = int(pt)
    except (TypeError, ValueError):
        return None
    if pt <= 0:
        return None
    ts = rv.get("timestamp_updated") or rv.get("timestamp_created") or 0
    try:
        ts = int(ts)
    except (TypeError, ValueError):
        ts = 0
    return str(rid), {"pt": pt, "up": bool(rv.get("voted_up")), "ts": ts}


# --------------------------------------------------------------------------- #
# Scrape one game: grow (new + deeper) + refresh-on-revisit, with the G1 cap
# --------------------------------------------------------------------------- #
def scrape_game(appid, stored_reviews, target, deep=False, quick=False):
    """Walk GetAppReviews newest-first, updating `stored_reviews` (a dict keyed by
    recommendationid) IN PLACE. Returns (added, refreshed, exhausted).

      * unseen id           -> add (respecting the per-game cap via compaction)
      * known id            -> refresh its playtime (drift fix); count toward the
                               consecutive-seen streak that decides when to stop
      * stop growing when   -> we hit SEEN_STREAK_STOP consecutive known ids AND
                               we already hold >= target (new reviews all caught),
                               OR Steam runs out of reviews, OR we hit the cap.

    deep=True forces a FULL re-walk of the target window (ceiling staleness — see
    REWALK_* and the call site): the early stops are suppressed so the walk covers
    the whole newest-`target` window, refreshing EVERY held playtime and catching up
    all new reviews. It deliberately stops at exactly the window depth
    (`target // PER_PAGE` pages) and no deeper — walking past it would start adding
    reviews OLDER than the window and evict just-refreshed recent ones, drifting the
    sample backwards in time.

    quick=True (see quick_check_ok) stops as soon as the newest reviews are ones we already
    hold, whatever the rung. `exhausted` is then returned True: the list below them was read
    to its end by an earlier walk."""
    quick_stop = min(SEEN_STREAK_STOP, len(stored_reviews)) if quick else None
    added = refreshed = 0
    seen_streak = 0
    exhausted = False
    cursor = "*"
    pages = 0
    # Absolute page ceiling so a pathological loop can't run forever. Scales with
    # THIS visit's rung (`target`), not the global ceiling, so a first touch still
    # costs ~15 pages while a rung-3 deepen is allowed the ~35 it needs.
    max_pages = (target // PER_PAGE) + 5

    while pages < max_pages:
        data = get(REVIEWS_API, params={"input_json": json.dumps(
                   dict(REVIEWS_ALL, appid=appid, num_per_page=PER_PAGE,
                        filter=REVIEWS_NEWEST_FIRST, cursor=cursor))})
        time.sleep(STEAM_DELAY)
        resp = data.get("response") if isinstance(data, dict) else None
        if not isinstance(resp, dict) or not ("reviews" in resp or "cursor" in resp):
            break                      # no usable answer: stop, but don't call it exhausted
        data = resp
        reviews = data.get("reviews") or []
        if not reviews:
            exhausted = True
            break

        for rv in reviews:
            parsed = _parse_review(rv)
            if parsed is None:
                continue
            rid, rec = parsed
            if rid in stored_reviews:
                # Known review -> refresh its (possibly-grown) playtime for free.
                if stored_reviews[rid]["pt"] != rec["pt"] or stored_reviews[rid]["ts"] != rec["ts"]:
                    stored_reviews[rid] = rec
                    refreshed += 1
                seen_streak += 1
            else:
                # New review -> add, enforcing THIS visit's rung (drop oldest if full).
                if len(stored_reviews) >= target:
                    _evict_oldest(stored_reviews)
                stored_reviews[rid] = rec
                added += 1
                seen_streak = 0        # reset: we're still finding new reviews

        # Stop conditions -------------------------------------------------- #
        # Once we've caught all the new reviews (a solid streak of known ids) and
        # we already hold enough for a stable median, there's no reason to keep
        # walking deeper on a routine run.
        # NOTE the `len >= target` guard is what makes deepening possible: on a
        # re-visit the first ~10 pages are all already-known reviews, so seen_streak
        # hits 50 almost immediately. Without the guard the walk would stop there and
        # a game could never climb past rung 1. A DEEP re-walk suppresses both early
        # stops so it refreshes the whole window rather than bailing on page 1.
        if not deep:
            if seen_streak >= SEEN_STREAK_STOP and len(stored_reviews) >= target:
                break
            if len(stored_reviews) >= target:
                break                  # this visit's rung reached; ring-buffer holds newest
            if quick and seen_streak >= quick_stop:
                exhausted = True
                break

        next_cursor = data.get("cursor")
        pages += 1
        if deep and pages >= target // PER_PAGE:
            break                      # full window depth covered — every held playtime
                                       # refreshed; going deeper would drift the sample older
        if not next_cursor or next_cursor == cursor:
            exhausted = True           # Steam's end-of-list sentinel
            break
        cursor = next_cursor
        # A SHORT PAGE IS NOT THE END OF THE LIST. Measured live 2026-09-02: Steam serves
        # 98-99 on roughly 2% of pages — a gap where a review was deleted between the cursor
        # being issued and the page being served — and the cursor keeps advancing normally
        # afterwards (120 clean pages / 12,000 reviews on both Cyberpunk 2077 and Valheim,
        # zero duplicates). This used to set `exhausted`, which is PERSISTED and gates the
        # re-visit test at `_eligible` — so one unlucky page permanently retired a game from
        # ever growing past the rung it stopped on, while still holding fewer than target.
        # Only an empty page or a non-advancing cursor means Steam is actually out.

    return added, refreshed, exhausted


def _evict_oldest(stored_reviews):
    """G1 ring-buffer: drop the single oldest review (smallest ts) to free a slot.
    Recent reviews matter most for a current median, so the oldest are the safest
    to shed when at the cap."""
    if not stored_reviews:
        return
    oldest_rid = min(stored_reviews, key=lambda k: stored_reviews[k].get("ts", 0))
    del stored_reviews[oldest_rid]


# --------------------------------------------------------------------------- #
# Summary computed alongside the raw store (so the big file is self-describing;
# playtime_summarize.py recomputes from raw, but keeping a summary here makes the
# big file inspectable).
# --------------------------------------------------------------------------- #
def _median_or_none(values):
    if len(values) < MIN_SEGMENT_FOR_MEDIAN:
        return None
    return int(round(statistics.median(values)))


def summarize_game(stored_reviews):
    up = [r["pt"] for r in stored_reviews.values() if r["up"]]
    down = [r["pt"] for r in stored_reviews.values() if not r["up"]]
    combined = up + down
    return {
        "median_up": _median_or_none(up),
        "median_down": _median_or_none(down),
        "median_all": _median_or_none(combined),
        "n_up": len(up), "n_down": len(down), "n_all": len(combined),
    }


# --------------------------------------------------------------------------- #
# State (the BIG file)
# --------------------------------------------------------------------------- #
# Shape:
# { "generated_at": ts, "per_game_cap": 1000,
#   "games": { "<appid>": {
#        "reviews": { "<recommendationid>": {"pt":int,"up":bool,"ts":int}, ... },
#        "summary": {...},                # convenience mirror of summarize_game
#        "exhausted": bool, "scraped_at": ts } } }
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


def load_shard(bucket):
    p = shard_path(bucket)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8")).get("games", {})
        except ValueError:
            pass
    return {}


def save_shard(bucket, games, swept_at=None):
    """Compact separators — machine-only (the frontend reads the summarized
    playtime.json, never the shards). `swept_at` is passed only when the rotation has
    finished the shard; every other write carries the stored one (shard_last_scraped)."""
    swept_at = swept_at or _header_swept_at(bucket)
    SHARD_DIR.mkdir(exist_ok=True)
    shard_path(bucket).write_text(json.dumps(
        {"generated_at": int(time.time()), **({"swept_at": swept_at} if swept_at else {}),
         "per_game_cap": PER_GAME_CAP,
         "bucket": bucket, "nshards": NSHARDS, "shard_ver": SHARD_KEY_VER,
         "count": len(games), "games": games},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _shard_ver_on_disk():
    """The shard_ver stamped in the existing shards (0 if shards exist but predate the
    stamp; None if there are no shards yet)."""
    if not SHARD_DIR.is_dir():
        return None
    for p in sorted(SHARD_DIR.glob("*.json")):
        try:
            return json.loads(p.read_text(encoding="utf-8")).get("shard_ver", 0)
        except ValueError:
            continue
    return None


def ensure_sharding():
    """Idempotently guarantee the shards exist AND use the current shard key. Handles two
    one-time events with the same code path: (1) the initial split of the legacy
    playtime_raw.json monolith, and (2) a RESHARD when shard_of() changes (detected via
    SHARD_KEY_VER). Fast no-op on the common path once shards are current — so it's safe
    to call every run. Doing it here (not a separate script) means a plain file upload is
    all it takes; the next run self-migrates."""
    monolith = RAW_FILE.exists()
    ver = _shard_ver_on_disk()
    if ver == SHARD_KEY_VER and not monolith:
        return                                   # already current

    # Gather every game from wherever it currently lives (monolith and/or existing shards).
    allgames = {}
    if monolith:
        try:
            allgames.update(json.loads(RAW_FILE.read_text(encoding="utf-8")).get("games", {}))
        except ValueError:
            log("  legacy monolith unreadable; skipping it")
    if SHARD_DIR.is_dir():
        for p in sorted(SHARD_DIR.glob("*.json")):
            try:
                allgames.update(json.loads(p.read_text(encoding="utf-8")).get("games", {}))
            except ValueError:
                continue
    if not allgames:
        return                                   # nothing to (re)shard yet — fresh repo

    reason = "monolith split" if monolith else f"reshard to key v{SHARD_KEY_VER}"
    log(f"(Re)sharding {len(allgames):,} games ({reason}) across {NSHARDS} buckets...")
    buckets = {}
    for aid, rec in allgames.items():
        buckets.setdefault(shard_of(aid), {})[aid] = rec
    for n in range(NSHARDS):
        save_shard(n, buckets.get(n, {}))        # rewrites ALL shards with the current key
    if monolith:
        RAW_FILE.unlink(missing_ok=True)
    _robust_commit(f"playtime raw: {reason} ({len(allgames)} games -> {NSHARDS} buckets, key v{SHARD_KEY_VER})",
                   [f"{n:02d}.json" for n in range(NSHARDS)], drop_monolith=monolith)


def _robust_commit(msg, our_shards, drop_monolith=False):
    """Single-writer push of exactly the shards THIS run wrote (gitsync.py): fetch main's tip,
    reset onto it, put only our shard(s) back, push, retrying with backoff. Other buckets'
    shards on main are never clobbered, and nothing walks history — the plain fetch this used
    to do downloaded the whole history of any old-based PR merged mid-run. FAILS LOUD
    (non-zero exit) if it still can't land, so a broken push is a visible RED run, never a
    green one that committed nothing. With drop_monolith the legacy playtime_raw.json, already
    deleted by the caller, is removed on main in the same commit."""
    paths = [f"playtime_raw/{name}" for name in our_shards]
    if drop_monolith:
        paths.append("playtime_raw.json")
    gitsync.commit(paths, msg, fail_loud=True)


def git_commit_shard(bucket, msg):
    _robust_commit(msg, [f"{bucket:02d}.json"])


# --------------------------------------------------------------------------- #
# Eligibility + priority
# --------------------------------------------------------------------------- #
def effective_target():
    return min(PER_GAME_CAP, max(TARGET_REVIEWS, DEEPEN_TARGET) if DEEPEN_TARGET else TARGET_REVIEWS)


def is_eligible(rec, released_ts, last_update_ts, review_count, now, target):
    """Eligible if never scraped; OR holding fewer than target AND not exhausted
    (more to gather); OR past its LADDER cooldown (to catch NEW reviews + refresh drift).

    Gated by MIN_REVIEWS_FLOOR: games below the floor can't produce a usable
    sentiment-split median, so they're skipped regardless of the above until their
    live review_count crosses the floor (re-checked every run — not permanent).

    The cooldown is no longer the flat 7d/30d pair — it comes from cooldown_days(),
    which tiers by release age and halves for >1k-review games (see the ladder above)."""
    if (review_count or 0) < MIN_REVIEWS_FLOOR:
        return False
    if not rec:
        return True
    held = len((rec.get("reviews") or {}))
    if held < target and not rec.get("exhausted") and not is_low_yield(rec, review_count):
        return True
    age = now - rec.get("scraped_at", 0)
    return age >= cooldown_days(released_ts, last_update_ts, review_count, now) * 86400


def quick_check_ok(rec, released_ts, now):
    """(True, last_full_walk_ts) when this visit may be a quick check, else (False, None).

    `walk_at` is stored below the ceiling only by a quick check, so without one the last visit
    WAS the full walk and `scraped_at` is its time."""
    held = len(rec.get("reviews") or {})
    if DEEPEN_TARGET or not rec.get("exhausted") or not 0 < held < PER_GAME_CAP:
        return False, None
    if released_ts and now - released_ts < QUICK_MIN_AGE_DAYS * 86400:
        return False, None
    walked = rec.get("walk_at") or rec.get("scraped_at", 0)
    if REWALK_DAYS > 0 and now - walked >= REWALK_DAYS * 86400:
        return False, None
    return True, walked


def is_low_yield(rec, review_count):
    """True when this appid has repeatedly failed to yield anything close to the review
    count its store page claims — the DLC dead-end case (see LOW_YIELD_* above).

    Only suppresses the "still filling" FAST PATH; the caller still falls through to the
    normal cooldown test, so the game keeps being re-checked on its ladder cadence.
    Reversible: strikes are cleared on any real growth, and a catalog count that has
    grown LOW_YIELD_REOPEN x since we gave up re-opens the fast path immediately (a DLC
    that genuinely starts accumulating its own reviews is not stuck here)."""
    if rec.get("low_yield_strikes", 0) < LOW_YIELD_STRIKES:
        return False
    anchor = rec.get("low_yield_rc")
    if anchor and (review_count or 0) >= anchor * LOW_YIELD_REOPEN:
        return False                     # catalog grew a lot since — worth another look
    return True


def low_yield_strikes(rec, reviews, added, review_count, game_target):
    """(strikes, anchor_rc) to persist after a visit. (0, None) means 'store nothing'.

    A strike means: we WANTED more (held < this visit's rung), we got nothing new, and
    what we hold is a small fraction of what the catalog claims exists. Any one of those
    failing resets to zero, so a game that is merely small (holds 40 of its 50 reviews)
    or genuinely still climbing never accumulates strikes.

    The anchor is the catalog count as it stood when we FIRST gave up, and is then held
    fixed — re-stamping it every visit would move the goalposts and make the
    grown-since-we-gave-up escape hatch in is_low_yield() unreachable. When that escape
    hatch does fire, the assessment restarts from zero against a fresh anchor, so a
    genuinely growing appid is re-evaluated rather than bouncing in and out forever."""
    held = len(reviews)
    rc = review_count or 0
    fruitless = (added == 0 and held < game_target
                 and rc > 0 and held < rc * LOW_YIELD_RATIO)
    if not fruitless:
        return 0, None
    prev = rec.get("low_yield_strikes", 0)
    anchor = rec.get("low_yield_rc")
    if anchor and rc >= anchor * LOW_YIELD_REOPEN:
        prev, anchor = 0, None            # grew a lot since: fresh assessment
    return prev + 1, (anchor or rc)


def priority(rec, released_ts, last_update_ts, all_time_count, now, target):
    """Ordering score WITHIN a shard. Higher = worked first.

    The dominant term is now OVERDUE RATIO — how many multiples of its own cooldown a
    game is past due (age / cooldown). That makes the ladder self-balancing: a
    1-day-cooldown new release 2 days stale outranks a 30-day-cooldown back-catalogue
    game 40 days stale, because the former is proportionally further behind the promise
    the ladder makes about it. Using a raw age here (the old behaviour) would do the
    opposite and let ancient dormant games crowd out the fast lane forever."""
    score = 0.0
    if not rec:
        score += 1000                       # never scraped -> always first
    else:
        held = len((rec.get("reviews") or {}))
        if held < target and not rec.get("exhausted"):
            score += 500                    # incomplete corpus -> still filling

    cd = cooldown_days(released_ts, last_update_ts, all_time_count, now)
    if rec:
        age_days = (now - rec.get("scraped_at", 0)) / 86400.0
        overdue_ratio = age_days / cd if cd > 0 else 0
        score += min(400, overdue_ratio * 100)    # capped so it can't swamp the flags above

    # Fast-lane bonuses: recent release and/or high review volume.
    if released_ts:
        rel_days = (now - released_ts) / 86400.0
        if 0 <= rel_days < 7:
            score += 300
        elif rel_days < 30:
            score += 150
        elif rel_days < 90:
            score += 50
    if (all_time_count or 0) > HOT_REVIEWS_BOOST:
        score += 120                        # popular -> more churn, more site traffic
    if all_time_count is not None and all_time_count < 10:
        score -= 300
    return score


def build_candidates(games, now, target, raw_by_bucket=None, buckets=None):
    """Score every catalog game against the ladder and group DUE ones by shard.

    Returns {bucket: [(score, appid, released_ts, last_update_ts, review_count), ...]}
    with each bucket's list sorted hottest-first.

    Called in two modes:
      * SCHEDULING (raw_by_bucket=None): shard bodies are NOT loaded, so `rec` is
        unknown and treated as {}. That over-counts slightly — a game whose shard record
        is already fresh still scores as due — but it's a header-free O(catalog) pass
        over data already in memory, which is the whole point: picking which shards to
        open must never require opening them. The exact per-game gate is re-applied for
        real once a shard is loaded.
      * EXECUTION (raw_by_bucket supplied): the true eligibility test, with each game's
        stored record in hand.
    `buckets`, when given, restricts scoring to those shard ids."""
    out = {}
    for g in games:
        aid = g["appid"]
        b = shard_of(aid)
        if buckets is not None and b not in buckets:
            continue
        rc = g.get("review_count")
        if (rc or 0) < MIN_REVIEWS_FLOOR:
            continue                        # cheap reject before any further work
        rel = _released_ts(g)
        lu = g.get("last_update_ts")
        rec = {}
        if raw_by_bucket is not None:
            rec = (raw_by_bucket.get(b) or {}).get(str(aid), {})
        if not is_eligible(rec, rel, lu, rc, now, target):
            continue
        out.setdefault(b, []).append(
            (priority(rec, rel, lu, rc, now, target), int(aid), rel, lu, rc))
    for b in out:
        out[b].sort(key=lambda t: -t[0])
    return out


def select_buckets(due_by_bucket, anchor, forced=(), last_scraped=None):
    """Choose which shards this run works — a STALENESS SWEEP, not a greedy hot-first grab.

    Order of assembly:
      1. `forced` buckets (FORCE_SHARDS) go first, unconditionally — a manual override.
      2. then the shards with due work, OLDEST-SCRAPED FIRST, so every run drains whatever
         has waited longest. Ties (equal staleness) break by more due games, to clear the
         most backlog per open. This is the fairness guarantee: with S shards/run over R
         runs/day no shard waits longer than ceil(NSHARDS / (S*R)) — a bounded cycle —
         instead of a hot core hogging the slots and starving the tail to the anchor's
         ~8-day rotation (the bug that left shard 27 / Black Flag 8 days stale).
      3. `anchor` is kept as a floor: if header timestamps are ever unreadable and the sort
         degenerates, the rotating anchor still forces a visit so nothing is skipped forever.

    Per-game priority is intentionally NOT here — the overdue-ratio ladder orders games
    WITHIN a shard once it is loaded, so hot games are still served first; the sweep only
    decides which shards open. Shards with fewer than SHARD_MIN_HOT due games are skipped
    (no point opening an 18 MB file with nothing to do). `last_scraped` is injectable purely
    so the scheduler is unit-testable without shard files on disk; it defaults to the real
    header reader."""
    if last_scraped is None:
        last_scraped = shard_last_scraped
    forced = [b for b in dict.fromkeys(forced) if 0 <= b < NSHARDS]
    eligible = [b for b, items in due_by_bucket.items()
                if len(items) >= SHARD_MIN_HOT and b not in forced]
    eligible.sort(key=lambda b: (last_scraped(b), -len(due_by_bucket[b])))
    chosen = (forced + eligible)[:MAX_SHARDS_PER_RUN]
    if anchor not in chosen and anchor in due_by_bucket:
        chosen = chosen[:max(0, MAX_SHARDS_PER_RUN - 1)] + [anchor]
    return chosen


# --------------------------------------------------------------------------- #
# Phase 0 — first-touch fast lane
# --------------------------------------------------------------------------- #
def shard_appids(bucket):
    """Just the appid KEYS stored in a shard — no record bodies retained.

    The membership scan needs to know which games exist, not what they hold, so the
    parsed body is dropped immediately and only the key set survives. That keeps the
    whole 64-shard scan at one shard's peak memory."""
    p = shard_path(bucket)
    if not p.exists():
        return set()
    try:
        return set((json.loads(p.read_text(encoding="utf-8")).get("games") or {}).keys())
    except ValueError:
        return set()


def find_first_touch(games, now, cap):
    """{bucket: [(appid, review_count), ...]} for addressable games with NO stored
    record, newest-release-first, capped at `cap` games in total.

    Costs one pass over all 64 shards (keys only). That is the price of knowing what
    is missing without opening bodies, and it buys the answer for EVERY bucket rather
    than just the ones this run's rotation happens to reach."""
    want = {}
    for g in games:
        if (g.get("review_count") or 0) < MIN_REVIEWS_FLOOR:
            continue
        aid = int(g["appid"])
        want.setdefault(shard_of(aid), []).append(g)

    missing = []
    for b in sorted(want):
        present = shard_appids(b)
        for g in want[b]:
            if str(g["appid"]) not in present:
                missing.append(g)

    # Newest release first: the whole point of the phase is day-1 coverage. Games with
    # no parsed release date sort last (they are catalog back-fill, not new releases),
    # then by review count so the most-visible ones land first.
    def key(g):
        rel = _released_ts(g)
        return (0 if rel else 1, -(rel or 0), -(g.get("review_count") or 0))

    missing.sort(key=key)
    out = {}
    for g in missing[:cap]:
        out.setdefault(shard_of(int(g["appid"])), []).append(
            (int(g["appid"]), g.get("review_count")))
    return out, len(missing)


def first_touch_sweep(games, now, time_left):
    """PHASE 0: give never-seen games their first page without waiting for the shard
    rotation. Returns (games_done, shards_touched, total_missing)."""
    if FIRST_TOUCH_BATCH <= 0:
        return 0, 0, 0
    t0 = time.time()
    batch, total_missing = find_first_touch(games, now, FIRST_TOUCH_BATCH)
    scan_s = time.time() - t0
    if not batch:
        log(f"Fast lane: no never-seen addressable games (scan {scan_s:.0f}s). Skipping.")
        return 0, 0, 0
    queued = sum(len(v) for v in batch.values())
    log(f"Fast lane: {total_missing} never-seen game(s); taking {queued} across "
        f"{len(batch)} shard(s) (scan {scan_s:.0f}s, cap {FIRST_TOUCH_BATCH})")

    done = shards = 0
    pending = []                          # shard filenames saved but not yet committed
    pending_games = 0

    def flush(final=False):
        """Commit the saved-but-uncommitted shards as one commit."""
        nonlocal pending, pending_games
        if not pending:
            return
        if not final and len(pending) < FIRST_TOUCH_COMMIT_GROUP:
            return
        _robust_commit(f"playtime raw: fast lane, {pending_games} first touch(es) "
                       f"across {len(pending)} shard(s)", pending)
        pending, pending_games = [], 0

    deep_done = 0                     # hot (multi-page) first touches spent this run
    for bucket in sorted(batch):
        if time_left() < TIME_BUFFER:
            log("  fast lane: time budget reached; deferring the rest to the next run.")
            break
        raw = load_shard(bucket)
        got = 0
        for aid, rc in batch[bucket]:
            if time_left() < TIME_BUFFER:
                break
            aids = str(aid)
            if aids in raw:               # filled by an earlier phase/run; don't re-walk
                continue
            # Depth by catalog review count — see first_touch_target(). Once this run has
            # spent its budget of deep touches the rest fall back to the one-page stake and
            # the next run picks them up, rather than one popular bucket eating the phase.
            target = first_touch_target(rc)
            deep = target > FIRST_TOUCH_TARGET
            if deep and deep_done >= FIRST_TOUCH_HOT_MAX:
                target, deep = FIRST_TOUCH_TARGET, False
            reviews = {}
            added, refreshed, exhausted = scrape_game(aid, reviews, target)
            if not reviews and not exhausted:
                continue                  # transient fetch failure — leave it for next run
            raw[aids] = {"reviews": reviews, "summary": summarize_game(reviews),
                         "exhausted": exhausted, "scraped_at": int(time.time())}
            got += 1
            if deep:
                deep_done += 1
            s = raw[aids]["summary"]
            mu = s["median_up"]
            log(f"  first touch {aid:>8}: held {s['n_all']} of {rc or '?'} reviews"
                f"{' (deep — popular release)' if deep else ''} · "
                f"fans {f'{mu/60:.1f}h' if mu is not None else '—'} (n={s['n_up']})")
        if got:
            save_shard(bucket, raw)
            pending.append(f"{bucket:02d}.json")
            pending_games += got
            done += got
            shards += 1
            flush()
        del raw                           # release the shard before opening the next
    flush(final=True)
    log(f"Fast lane done: {done} game(s) across {shards} shard(s).")
    return done, shards, total_missing


def chain_next_run():
    """Ask for the next pass now (same scheme as scraper.py chain_next_run). GitHub delivers
    ~3 of the 8 daily crons, hours apart, so the job sat idle ~15 h a day with a backlog.
    Called only by a run that stopped on its time budget: one that ran out of shards leaves
    the next pass to the cron. Needs `actions: write` and GH_TOKEN in playtime-raw.yml; the
    repository variable PLAYTIME_CHAIN = 0 stops it. A failed dispatch leaves the cron."""
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("PLAYTIME_CHAIN", "").strip() == "0":
        return
    try:
        r = subprocess.run(["gh", "workflow", "run", "playtime-raw.yml", "--ref", "main"],
                           capture_output=True, text=True, timeout=60)
        log("  next run requested (chained)" if r.returncode == 0
            else f"  chain dispatch failed: {(r.stderr or r.stdout).strip()}")
    except Exception as e:
        log(f"  chain dispatch failed: {e}")


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    start = time.time()
    games = load_games()
    if not games:
        log("No real games.json yet (run scraper.py first); nothing to refresh.")
        return 0

    ensure_sharding()                     # one-time: split monolith and/or reshard on key change; no-op afterwards

    now = int(time.time())
    target = effective_target()
    anchor = rotation_bucket()
    forced = forced_shards()

    budget = RUN_MINUTES * 60

    def time_left():
        return budget - (time.time() - start)

    # --- Phase 0: FIRST-TOUCH FAST LANE ------------------------------------- #
    # Runs BEFORE the rotation so a brand-new release does not wait a full sweep for
    # its bucket's turn. Writes straight into the shards, so the phases below see the
    # new records on disk and (being freshly stamped) correctly skip them as not due.
    ft_done, ft_shards, ft_missing = first_touch_sweep(games, now, time_left)

    # --- Phase 1: SCHEDULE (no shard bodies read) --------------------------- #
    # Score the whole catalog against the ladder purely from games.json, group the due
    # games by shard, then pick shards OLDEST-SCRAPED FIRST (staleness sweep). Reading no
    # shard bodies here is the point: choosing among 64 x ~18 MB files must not cost 1.1 GB
    # of I/O — only a ~200-byte header read per shard for its swept_at timestamp.
    sched = build_candidates(games, now, target)
    last = {b: shard_last_scraped(b) for b in range(NSHARDS)}
    chosen = select_buckets(sched, anchor, forced, last_scraped=last.get)
    total_due = sum(len(v) for v in sched.values())

    mode = (f"DEEPEN to {target}" if DEEPEN_TARGET
            else f"floor {target}, ladder {'/'.join(str(r) for r in DEPTH_LADDER)}")
    log(f"Catalog {len(games)} | due by ladder: ~{total_due} across {len(sched)} shard(s)")
    forced_note = f" · forced {[f'b{b:02d}' for b in forced]}" if forced else ""
    log(f"Working {len(chosen)}/{MAX_SHARDS_PER_RUN} shard(s) this run, oldest-scraped first "
        f"(anchor b{anchor:02d} floor{forced_note}): "
        + ", ".join(f"b{b:02d}(~{len(sched.get(b, []))}due,{(now-last[b])//86400}d)"
                    for b in chosen))
    log(f"Budget: {RUN_MINUTES} min · {mode}/game · cap {PER_GAME_CAP} · delay {STEAM_DELAY}s · "
        f"ladder 0-7d/1d · 7-30d/3d · 30-90d/7d · else {AGE_TIER_FALLBACK_DAYS}d "
        f"(>{HOT_REVIEWS_BOOST} reviews: halved; popularity floor >1k/5d, >500/10d — HLTB-aligned)")

    grand_done = grand_added = grand_refreshed = 0
    shards_touched = 0

    # --- Phase 2: EXECUTE, one shard at a time ------------------------------ #
    # Each shard is loaded, worked, and committed before the next is opened, so peak
    # memory stays at ~one shard (never 64) and an interrupted run has already
    # persisted every completed shard. One writer per file is untouched: this job is
    # still the sole writer of playtime_raw/, and the concurrency group means no other
    # run of it is alive at the same time.
    for bucket in chosen:
        if time_left() < TIME_BUFFER:
            log("Time budget reached; stopping before opening another shard.")
            break
        raw = load_shard(bucket)
        # Re-score THIS shard's games for real, now that we hold their stored records.
        # The scheduling pass deliberately guessed (no bodies); this is the exact gate.
        cands = build_candidates(games, now, target,
                                 raw_by_bucket={bucket: raw}, buckets={bucket}).get(bucket, [])
        if not cands:
            log(f"  b{bucket:02d}: nothing actually due once the shard was read; skipping.")
            continue
        shards_touched += 1
        log(f"[b{bucket:02d}] shard holds {len(raw)} games · {len(cands)} due")

        last_commit = time.time()
        done = tot_added = tot_refreshed = tot_deep = tot_quick = 0
        hit_budget = False
        for _score, aid, rel, _lu, _rc in cands:
            if time_left() < TIME_BUFFER:
                hit_budget = True
                break
            aids = str(aid)
            rec = raw.get(aids, {})
            reviews = dict(rec.get("reviews") or {})     # mutate a copy, store on success
            held = len(reviews)
            # Per-game depth rung (G1 ladder). `target` here is the run-wide floor
            # (TARGET_REVIEWS, or DEEPEN_TARGET on a one-off deep pass); the ladder
            # raises it for games that already hold a full rung. Never above the ceiling.
            game_target = min(max(cap_for(held), target), PER_GAME_CAP)

            # Ceiling staleness: decide whether THIS visit is a deep re-walk (see the
            # REWALK_* block). Only a game already at the ceiling can be deep-due, and
            # only once its anchors exist (they're set the first time it fills — the
            # cold-start init below — so a just-filled game is never instantly deep).
            deep = False
            if held >= PER_GAME_CAP and _rc is not None:
                a_rc, a_ts = rec.get("rc_at_walk"), rec.get("walk_at")
                if a_rc is not None and a_ts is not None:
                    # Each trigger is off when its knob is 0 (so REWALK_DAYS=0 disables the
                    # backstop rather than firing every visit).
                    aged = REWALK_DAYS > 0 and (now - a_ts) >= REWALK_DAYS * 86400
                    grew = (REWALK_DELTA > 0 and (_rc - a_rc) >= REWALK_DELTA
                            and (now - a_ts) >= REWALK_MIN_DAYS * 86400)
                    deep = aged or grew

            quick, walked = quick_check_ok(rec, rel, now)

            added, refreshed, exhausted = scrape_game(aid, reviews, game_target, deep=deep,
                                                      quick=quick)
            now_ts = int(time.time())
            rec_out = {"reviews": reviews, "summary": summarize_game(reviews),
                       "exhausted": exhausted, "scraped_at": now_ts}
            # DLC dead-end guard: persist strikes only while they exist, so a healthy
            # record never carries the key at all (see LOW_YIELD_* and is_low_yield).
            strikes, ly_anchor = low_yield_strikes(rec, reviews, added, _rc, game_target)
            if strikes:
                rec_out["low_yield_strikes"] = strikes
                rec_out["low_yield_rc"] = ly_anchor
                if strikes == LOW_YIELD_STRIKES:
                    log(f"  {aid:>8}: low yield — holds {len(reviews)} of a claimed "
                        f"{_rc}; dropping to ladder cadence (was every run)")
            # Anchor the ceiling clocks (rc_at_walk / walk_at). Re-anchor on any FULL
            # refresh — a deep re-walk, OR the ladder climb that first fills the ceiling
            # (`held < game_target` means we just walked deep to grow). On cold start
            # (first time at the ceiling, no anchor yet) we ONLY initialise the clocks —
            # no forced walk — so the REWALK_DAYS countdown simply starts now and the
            # first backstop lands ~REWALK_DAYS out, naturally staggered per game rather
            # than firing for the whole ceiling population at once. On a plain top-up
            # visit the anchors are preserved so the churn/age deltas keep accumulating.
            # A quick check never moves the clock: it carries the last full walk's time.
            if quick and (exhausted or len(reviews) >= PER_GAME_CAP):
                rec_out["walk_at"] = walked
                if len(reviews) >= PER_GAME_CAP:
                    rec_out["rc_at_walk"] = _rc
            elif len(reviews) >= PER_GAME_CAP and _rc is not None:
                if deep or held < game_target or rec.get("rc_at_walk") is None:
                    rec_out["rc_at_walk"], rec_out["walk_at"] = _rc, now_ts
                else:
                    rec_out["rc_at_walk"], rec_out["walk_at"] = rec.get("rc_at_walk"), rec.get("walk_at")
            raw[aids] = rec_out
            summary = rec_out["summary"]
            done += 1; tot_added += added; tot_refreshed += refreshed
            if deep:
                tot_deep += 1
            if quick:
                tot_quick += 1
            mu, md = summary["median_up"], summary["median_down"]
            mu_h = f"{mu/60:.1f}h" if mu is not None else "—"
            md_h = f"{md/60:.1f}h" if md is not None else "—"
            log(f"  {aid:>8}: fans {mu_h} (n={summary['n_up']}) · det {md_h} (n={summary['n_down']})"
                f" · +{added} new, ~{refreshed} refreshed, held {summary['n_all']}"
                f"{' · DEEP re-walk' if deep else ''}")

            # G2: commit to GIT periodically — not just to ephemeral disk — so an
            # interrupted run persists its progress to the repo (see COMMIT_SECONDS).
            if time.time() - last_commit > COMMIT_SECONDS:
                save_shard(bucket, raw)
                git_commit_shard(bucket, f"playtime raw b{bucket:02d}: checkpoint, {done} games so far "
                                 f"(+{tot_added} reviews, ~{tot_refreshed} refreshed; shard {len(raw)})")
                last_commit = time.time()

        # Always commit this shard before moving to the next one (or exiting), so no
        # completed shard's work is ever left only on the ephemeral runner disk.
        # Only a finished shard counts as swept: one the budget cut short keeps its old stamp,
        # so the next run picks it up again first.
        save_shard(bucket, raw, swept_at=None if hit_budget else int(time.time()))
        tag = "budget stop" if hit_budget else "complete"
        git_commit_shard(bucket, f"playtime raw b{bucket:02d}: {tag}, {done} games this run "
                         f"(+{tot_added} reviews, ~{tot_refreshed} refreshed; shard {len(raw)})")
        grand_done += done; grand_added += tot_added; grand_refreshed += tot_refreshed
        log(f"[b{bucket:02d}] done: {done} games (+{tot_added} new, ~{tot_refreshed} refreshed"
            f"{f', {tot_deep} deep re-walks' if tot_deep else ''}"
            f"{f', {tot_quick} quick checks' if tot_quick else ''})")
        if hit_budget:
            log("Time budget reached; wrapping up.")
            break

    ft_note = ""
    if ft_done or ft_missing:
        ft_note = (f" · fast lane {ft_done} first touch(es) across {ft_shards} shard(s)"
                   f"{f', {ft_missing - ft_done} still never-seen' if ft_missing > ft_done else ''}")
    log(f"\nDone. {shards_touched} shard(s), {grand_done} games this run: "
        f"+{grand_added} new reviews, ~{grand_refreshed} refreshed{ft_note}.")
    if time_left() < TIME_BUFFER:
        chain_next_run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
