#!/usr/bin/env python3
"""
pics_refresh.py — SteamQTPD PICS metadata scraper (Layer 1 / raw archive)

Opens ONE anonymous Steam CM session, batch-fetches the PICS `common` app-info
block for a list of appids, trims confirmed-junk fields at ingest, and writes
the trimmed blocks (plus a per-game `_ts` fetch timestamp) into the 64 shards of
pics_raw/ — the PERMANENT Layer 1 archive (PICS_METADATA_PIPELINE.md §4.2), not
scratch. Everything downstream re-derives from it without re-scraping.

Shape (see spec §4.4, "as built"):
  - SEQUENTIAL, single-threaded; batched by CHUNK appids per get_product_info
    call, NOT parallel and NOT partitioned by shard
  - results accumulate in `pending`, then flush() writes only TOUCHED shards
    (atomic temp + os.replace) on the checkpoint interval and at the end
  - shard key = (appid // 10) % 64  (existing SteamQTPD invariant)

One-writer-per-file: this script is the sole writer of pics_raw/shard_NN.json.
It holds trivially — one process, no concurrency. The spec's older two-phase
"fetchers write scratch, a partition step writes shards" design was never built;
it would only be needed if fetching ever goes parallel.

Env / deps (see spec §8):
  pip install steam gevent gevent-eventemitter "protobuf<3.21" websocket-client
  # or set PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python
Requires open network egress to Steam CM + api.steampowered.com. The CM session runs over
WebSocket, not the library's raw TCP (see new_client).

Usage:
  python pics_refresh.py --appids appids.txt
  python pics_refresh.py --top 500                # pull live top-N as the list
  python pics_refresh.py --catalog games.json --catalog upcoming.json   # released + upcoming
  python pics_refresh.py --appids ids.txt --out ./data/pics_raw --chunk 150
  python pics_refresh.py --appids ids.txt --stale-days 30   # incremental: skip
                                                            # games fetched < N days ago
  python pics_refresh.py --catalog games.json --stale-days 14 --changes pics_state.json
                                    # change-driven: also fetch every game Steam says changed

Change-driven refresh (--changes, Nov 2026)
-------------------------------------------
Without it, a stored game is re-fetched only once its copy is --stale-days old, so a game that
added an AI disclosure, gained a custom EULA or got a new Steam Deck rating showed it up to 14
days late. PICS keeps a change feed: every app's info carries a change number, and
ClientPICSChangesSinceRequest returns every app changed since a given number. --changes keeps
the last number we synced through in a small state file, asks for everything changed since,
and fetches those games whatever their age — after never-seen games, before the stale
backstop. One call per run; the backstop stays, for anything the feed cannot vouch for.

  * The feed covers ALL app info, builds included, so a game that only pushed a patch is
    fetched again too. That is the price of the signal: every game that changed that day, at
    150 per call.
  * When Steam cannot answer from that far back (`force_full_update` /
    `force_full_app_update`, or no number stored yet) the run takes the new number and falls
    back to the backstop alone: nothing is lost, and the next run is change-driven again.
  * A changed game the run did not reach (time budget, a failed chunk) is CARRIED in the
    state file and fetched first next time, so advancing the number can never drop a change.
  * If the feed call itself fails, the number is not advanced.
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

import gevent  # hard wall-clock watchdog around CM calls (see fetch_chunk)

SHARD_COUNT = 64

# Fields dropped at ingest (spec §2.5 tier-0 junk). Everything else is kept
# verbatim so the summarizer can derive from a faithful trimmed archive.
DROP_KEYS = {
    "clienticon", "clienttga", "clienticns", "linuxclienticon",
    "logo", "logo_small", "gameid", "controllertagwizard",
    "icon", "small_capsule",
    "library_assets", "library_assets_full",
    "community_hub_visible", "community_visible_stats",
    "name_localized", "name_linux",
    "languages",   # redundant: strict keyset subset of supported_languages
    # store art / client plumbing already sourced elsewhere
}
# NOT dropped (was, until the store-art fix): `header_image`. The old rationale here
# claimed store art was "already sourced elsewhere" — it isn't. index.html only ever
# DERIVED art from the appid ({CDN}/{appid}/header.jpg), which 404s for every game on
# Steam's store_item_assets scheme, where the path carries a per-asset SHA1 that cannot
# be computed from the appid. Measured: capsule_231x87.jpg 404s even for games whose
# header.jpg works, and e.g. Bookshop Simulator (3467040) ships only
# `<sha1>/header_alt_assets_1.jpg` — no plain header.jpg at all, so it rendered broken.
# PICS `header_image` is a per-language dict of ready-to-use "<sha1>/<file>" or bare
# "<file>" values, which is exactly what we need; summarize picks one (see `hdr`).

# --- Steam Deck compatibility nested-trim (spec §3, evidence: 41% of payload) ---
# Keep the filterable top-level scalars; drop the ~1.4 KB of per-test display
# detail (tests / steam_machine_tests / steamos_tests) and most of configuration.
# Option B: also lift two genuinely-filterable flags out of `configuration`.
DECK_KEEP_SCALARS = {
    "category",                    # 1/2/3 = unknown/playable/verified (the main filter)
    "steamos_compatibility",       # SteamOS support level
    "steam_machine_compatibility", # Steam Machine support level
    "test_timestamp",              # when tested (staleness signal)
}
DECK_CONFIG_LIFT = {
    "requires_internet_for_singleplayer",  # always-online-even-solo filter
    "hdr_support",                          # HDR filter
}


def nested_trim(rec: dict) -> dict:
    """Reduce steam_deck_compatibility to filterable fields only (in place)."""
    deck = rec.get("steam_deck_compatibility")
    if isinstance(deck, dict):
        slim = {k: v for k, v in deck.items() if k in DECK_KEEP_SCALARS}
        cfg = deck.get("configuration")
        if isinstance(cfg, dict):
            for k in DECK_CONFIG_LIFT:
                if k in cfg:
                    slim[k] = cfg[k]
        rec["steam_deck_compatibility"] = slim
    return rec

SCHEMA = "pics_raw_v2"  # v2: dropped `languages`, nested-trimmed steam_deck_compatibility


STATE_FORMAT = "pics_state_v1"
# How long a game stays in the state file's `recent` list after the feed reported it changed.
# The list is for OTHER jobs (notices.py): a daily reader needs one day, the rest is slack for a
# missed run. Bounded so the file cannot grow with the catalogue.
RECENT_DAYS = 4


def load_state(path: str) -> dict:
    """The change-feed state: {change_number, carry, recent}. Missing or unreadable -> a fresh
    start (change_number 0, which makes the first run learn the current number and use the
    backstop). `recent` is {appid: unix ts} — catalogue games the feed reported changed in the
    last RECENT_DAYS, kept for other jobs to read; this script never acts on it."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        return {"change_number": int(doc.get("change_number") or 0),
                "carry": [int(a) for a in (doc.get("carry") or [])],
                "recent": {int(a): int(t) for a, t in (doc.get("recent") or {}).items()}}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"change_number": 0, "carry": [], "recent": {}}


def merge_recent(recent: dict, changed, now: float) -> dict:
    """Stamp `changed` with `now` and drop anything older than RECENT_DAYS."""
    out = {a: t for a, t in recent.items() if t >= now - RECENT_DAYS * 86400}
    out.update({int(a): int(now) for a in changed})
    return out


def save_state(path: str, state: dict) -> bool:
    """Write the state atomically, and only when it differs from what is on disk, so a run
    that learned nothing new makes no commit of its own. Returns True if written."""
    doc = {"_format": STATE_FORMAT, "change_number": int(state["change_number"]),
           "carry": sorted(set(int(a) for a in state["carry"])),
           "recent": {str(a): int(t) for a, t in sorted((state.get("recent") or {}).items())}}
    old = load_state(path)
    if os.path.exists(path) and old["change_number"] == doc["change_number"] \
            and sorted(set(old["carry"])) == doc["carry"] \
            and {str(a): t for a, t in sorted(old["recent"].items())} == doc["recent"]:
        return False
    doc["updated_at"] = int(time.time())
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"))
        f.write("\n")
    os.replace(tmp, path)
    return True


def read_changes(resp):
    """(current_change_number, changed appids or None) from a ChangesSince response body.
    None for the set means Steam could not list changes from that far back (or there was no
    starting number): the caller falls back to the stale backstop for this run."""
    if resp is None:
        return None, None
    current = int(getattr(resp, "current_change_number", 0) or 0)
    if not current:
        return None, None
    if getattr(resp, "force_full_update", False) or getattr(resp, "force_full_app_update", False):
        return current, None
    return current, {int(c.appid) for c in getattr(resp, "app_changes", [])}


def plan_worklist(catalog_ids, known, fresh, changed, only_new):
    """Split the catalog into the three groups a run fetches, in this order:
      unseen  — never fetched: the only games the page cannot draw at all (no `art`);
      changed — stored, and Steam says their info changed: fetched WHATEVER their age;
      stale   — the backstop: stored, unchanged, and older than --stale-days (`fresh` holds
                the ones that are not). Dropped entirely by --only-new.
    Catalog order is kept within each group, and each appid appears once."""
    unseen = [a for a in catalog_ids if a not in known]
    chg = [a for a in catalog_ids if a in known and a in changed]
    stale = [] if only_new else [a for a in catalog_ids
                                 if a in known and a not in changed and a not in fresh]
    return unseen, chg, stale


def shard_of(appid: int) -> int:
    return (appid // 10) % SHARD_COUNT


def trim_common(common: dict) -> dict:
    return {k: v for k, v in common.items() if k not in DROP_KEYS}


def load_appids(args) -> list:
    """Resolve the appid worklist from --appids, --catalog, and/or --top."""
    ids = []
    if args.appids:
        with open(args.appids, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    try:
                        ids.append(int(line.split(",")[0]))
                    except ValueError:
                        pass
    for path in args.catalog or []:              # repeatable: games.json + upcoming.json
        ids.extend(load_catalog_appids(path))
    if args.top:
        ids.extend(get_live_top_appids(args.top))
    # dedupe, preserve order
    return list(dict.fromkeys(ids))


def load_catalog_appids(path: str) -> list:
    """Read appids from the canonical catalog/games JSON (list, dict, or
    {"apps": {...}} / {"games": [...]} shapes are all tolerated)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        print(f"  catalog load failed ({e})", file=sys.stderr)
        return []
    ids = []
    if isinstance(data, dict):
        # {"12345": {...}} or {"apps": {"12345": ...}} or {"games": [...]}
        container = data.get("apps") or data.get("games") or data
        if isinstance(container, dict):
            for k in container:
                try:
                    ids.append(int(k))
                except (ValueError, TypeError):
                    pass
        elif isinstance(container, list):
            for row in container:
                aid = row.get("appid") if isinstance(row, dict) else row
                try:
                    ids.append(int(aid))
                except (ValueError, TypeError):
                    pass
    elif isinstance(data, list):
        for row in data:
            aid = row.get("appid") if isinstance(row, dict) else row
            try:
                ids.append(int(aid))
            except (ValueError, TypeError):
                pass
    print(f"  catalog: {len(ids)} appids from {path}")
    return ids


def get_live_top_appids(n: int) -> list:
    import urllib.request
    url = "https://api.steampowered.com/ISteamChartsService/GetMostPlayedGames/v1/"
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            data = json.loads(r.read().decode())
        ranks = data.get("response", {}).get("ranks", [])
        out = [row["appid"] for row in ranks[:n]]
        print(f"  live top pull: {len(out)} appids")
        return out
    except Exception as e:
        print(f"  live top pull failed: {e}", file=sys.stderr)
        return []


def read_existing_shard(out_dir: str, shard: int) -> dict:
    path = os.path.join(out_dir, f"shard_{shard:02d}.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        return doc.get("apps", {})
    except (json.JSONDecodeError, OSError):
        return {}


def write_shard(out_dir: str, shard: int, apps: dict):
    """Sole writer of shard_NN.json. Atomic via temp + replace."""
    path = os.path.join(out_dir, f"shard_{shard:02d}.json")
    tmp = path + ".tmp"
    doc = {
        "_schema": SCHEMA,
        "_shard": shard,
        "_updated": datetime.now(timezone.utc).isoformat(),
        "apps": apps,
    }
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"), ensure_ascii=False)
    os.replace(tmp, path)


def ensure_logged_on(client) -> bool:
    """Re-establish the anonymous CM session if it dropped. Retrying a call on a
    dead socket just hangs again, so recovery means a fresh login, not a repeat.
    Returns True once logged on."""
    if client.logged_on:
        return True
    try:
        client.disconnect()
    except Exception:
        pass
    try:
        client.anonymous_login()
    except Exception as e:
        print(f"  reconnect failed: {e}", file=sys.stderr)
    return bool(client.logged_on)


def new_client():
    """A SteamClient whose CM session runs over WebSocket instead of the library's raw TCP.

    Since 2026-12-15 every anonymous logon over TCP is refused (`ServiceUnavailable` /
    `TryAnotherCM`, every attempt, every run), and Steam's current directory
    (GetCMListForConnect) lists WebSocket CMs only, no TCP ones. ValvePython/steam 1.4.4 speaks
    TCP only, so this swaps in a WebSocket transport: one binary frame per CM message, no VT01
    header, and no channel-encryption handshake (TLS does that job, so no ChannelEncryptRequest
    ever arrives and the channel counts as secured once the socket is up). Servers come from
    the directory, and the post-logon ClientCMList is ignored: it lists TCP addresses, which
    would replace these and break the reconnect in ensure_logged_on.
    """
    import websocket  # websocket-client
    from steam import webapi
    from steam.client import SteamClient
    from steam.core.connection import Connection
    from steam.enums.emsg import EMsg

    class WebSocketConnection(Connection):
        def _new_socket(self):
            self.ws = None

        def _connect(self, server_addr):
            host, port = server_addr
            try:
                self.ws = websocket.create_connection(f"wss://{host}:{port}/cmsocket/", timeout=15)
            except websocket.WebSocketException as e:
                raise OSError(e)   # Connection.connect() treats OSError as "try the next CM"
            self.ws.settimeout(None)
            self.socket = self.ws.sock   # Connection.disconnect() closes it; local_address reads it

        def _writer_loop(self):
            while True:
                message = self.send_queue.get()
                try:
                    self.ws.send_binary(message)
                except Exception:
                    self.disconnect()
                    return

        def _reader_loop(self):
            while True:
                try:
                    message = self.ws.recv()   # b"" on a close frame
                except Exception:
                    message = None
                if not message:
                    self.disconnect()
                    return
                self.recv_queue.put(message)

    resp = webapi.get("ISteamDirectory", "GetCMListForConnect", 1, params={"cellid": 0})
    servers = []
    for s in resp["response"]["serverlist"]:
        if s["type"] == "websockets":
            host, port = s["endpoint"].rsplit(":", 1)
            servers.append((host, int(port)))
    if not servers:
        raise RuntimeError("Steam's CM directory lists no WebSocket servers")

    client = SteamClient()
    client.connection = WebSocketConnection()
    client.cm_servers.clear()
    client.cm_servers.merge_list(servers)
    client.remove_listener(EMsg.ClientCMList, client._handle_cm_list)

    def channel_secured(*_):
        client.channel_secured = True
        client.emit(client.EVENT_CHANNEL_SECURED)
    client.on(client.EVENT_CONNECTED, channel_secured)
    return client


LOGIN_ATTEMPTS = 4
LOGIN_WAIT_S = 15        # before retry n: n * this


def anonymous_login(client, attempts=LOGIN_ATTEMPTS):
    """Log on anonymously, retrying from a fresh connection, and print what Steam answered
    each time (`anonymous_login()` returns an EResult). Until Dec 2026 one refused logon
    failed the run and the reason was dropped: three runs in 7h said only "anonymous login
    failed". Returns True once logged on."""
    for i in range(1, attempts + 1):
        try:
            result = client.anonymous_login()
        except Exception as e:
            result = f"{type(e).__name__}: {e}"
        if client.logged_on:
            return True
        print(f"  anonymous login attempt {i}/{attempts}: {result!r}", file=sys.stderr)
        try:
            client.disconnect()
        except Exception:
            pass
        if i < attempts:
            time.sleep(LOGIN_WAIT_S * i)
    return False


def fetch_chunk(client, chunk, timeout):
    """`get_product_info` wrapped in a hard `gevent.Timeout` a few seconds beyond
    the library's own timeout. The library timeout does not fire when the CM
    socket is dead, so without this backstop one wedged call freezes the whole
    run indefinitely (and defeats the --run-minutes budget). Raises
    gevent.Timeout on wedge, or the underlying exception on other errors."""
    with gevent.Timeout(timeout + 5):
        return client.get_product_info(apps=chunk, timeout=timeout)


def main():
    ap = argparse.ArgumentParser(description="SteamQTPD PICS raw metadata scraper")
    ap.add_argument("--appids", help="file of appids (one per line, # comments ok)")
    ap.add_argument("--catalog", action="append",
                    help="catalog/games JSON to read appids from; repeat to merge several "
                         "(pics.yml passes games.json and upcoming.json)")
    ap.add_argument("--top", type=int, help="also pull live top-N most-played")
    ap.add_argument("--out", default="pics_raw", help="output dir for raw shards")
    ap.add_argument("--chunk", type=int, default=150, help="appids per PICS call")
    ap.add_argument("--only-new", action="store_true",
                    help="fetch ONLY appids the archive has never seen (cheap catch-up pass "
                         "for freshly-listed games; see pics-new.yml)")
    ap.add_argument("--stale-days", type=float, default=0,
                    help="skip games whose stored fetch ts is younger than N days (0=refresh all)")
    ap.add_argument("--run-minutes", type=float, default=0,
                    help="time budget: stop fetching after N minutes, checkpoint-committing (0=unbounded)")
    ap.add_argument("--checkpoint-min", type=float, default=10,
                    help="write shards to disk every N minutes during a budgeted run")
    ap.add_argument("--timeout", type=int, default=60, help="per-call PICS timeout (s)")
    ap.add_argument("--changes", metavar="STATE",
                    help="change-driven refresh: fetch every game Steam's PICS change feed "
                         "reports changed since the number saved in STATE (a JSON file), "
                         "whatever its age, then save the new number (see the docstring)")
    args = ap.parse_args()

    # protobuf shim (spec §8) — set before importing steam if not already set
    os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")

    catalog_ids = load_appids(args)
    if not catalog_ids:
        print("no appids to fetch (use --appids, --catalog and/or --top)", file=sys.stderr)
        sys.exit(2)
    print(f"catalog: {len(catalog_ids)} appids")

    os.makedirs(args.out, exist_ok=True)

    # --- what the archive already holds, and how old each copy is ---
    now = time.time()
    existing_by_shard = {}
    known = set()          # every appid the archive already holds, at any age
    fresh = set()          # ...and the ones younger than --stale-days (the backstop skips them)
    cutoff = now - args.stale_days * 86400 if args.stale_days > 0 else None
    for shard in range(SHARD_COUNT):
        existing_by_shard[shard] = read_existing_shard(args.out, shard)
        for aid_str, rec in existing_by_shard[shard].items():
            aid = int(aid_str)
            known.add(aid)
            if cutoff is not None and rec.get("_ts", 0) >= cutoff:
                fresh.add(aid)

    # Without --changes the plan is known before any Steam call, so an empty one ends here
    # rather than logging in for nothing (pics-new.yml's usual case: no new listings).
    if not args.changes and not any(plan_worklist(catalog_ids, known, fresh, set(), args.only_new)):
        print("nothing stale to fetch; done.")
        return

    client = new_client()
    if not anonymous_login(client):
        print(f"anonymous login failed ({LOGIN_ATTEMPTS} attempts)", file=sys.stderr)
        sys.exit(1)
    print("logged in anonymously")

    # --- change feed (--changes): which stored games changed since the last run ---
    # One call. Anything it cannot vouch for is left to the stale backstop, and a failed call
    # never advances the saved number (see the docstring).
    state = load_state(args.changes) if args.changes else None
    changed, next_cn, listed = set(), None, set()   # listed: what the feed itself named this run
    if state is not None:
        resp = None
        for attempt in (1, 2):
            try:
                with gevent.Timeout(args.timeout + 5):
                    resp = client.get_changes_since(state["change_number"],
                                                    app_changes=True, package_changes=False)
                if resp is not None:
                    break
                print(f"  changes: no reply (attempt {attempt})", file=sys.stderr)
            except gevent.Timeout:
                print(f"  changes: timed out (attempt {attempt})", file=sys.stderr)
            except Exception as e:
                print(f"  changes: error {e} (attempt {attempt})", file=sys.stderr)
            if attempt == 1 and not ensure_logged_on(client):
                break
        next_cn, feed = read_changes(resp)
        if next_cn is None:
            print(f"  changes: no answer from Steam; keeping change number "
                  f"{state['change_number']} for the next run")
        elif feed is None:
            print(f"  changes: Steam can't list changes since {state['change_number']} "
                  f"(first run, or too long ago); now at {next_cn}, backstop only this run")
        else:
            print(f"  changes: {len(feed)} apps changed since {state['change_number']} "
                  f"(now {next_cn})")
            changed |= feed
            listed = feed
        if state["carry"]:
            print(f"  changes: {len(state['carry'])} carried over from the last run")
            changed |= set(state["carry"])

    # --- the worklist: never-seen, then changed, then the stale backstop ---
    # Never-seen goes first because those games have NO row, and the frontend cannot draw a
    # game without one (`art` is the only path to a modern app's capsule); a game with a row a
    # fortnight old still draws while it waits. Catalog order is appid-ascending, which puts
    # new appids last, so this has to be an explicit partition. Changed games come next: they
    # are what the feed is for. A run that stops on --run-minutes drops only backstop work.
    unseen, chg, stale = plan_worklist(catalog_ids, known, fresh, changed, args.only_new)
    worklist = unseen + chg + stale
    up_to_date = len(known & set(catalog_ids)) - len(chg) - len(stale)
    print(f"  plan: {len(unseen)} never-fetched, {len(chg)} changed, {len(stale)} stale backstop"
          + (f" (>= {args.stale_days:g}d)" if cutoff is not None else "")
          + (" [--only-new: no backstop]" if args.only_new else "")
          + f"; {up_to_date} skipped as up to date")

    def finish_state(answered, max_seen):
        """Save the feed state: the new number when the feed answered (else the old one), and
        every changed game this run did not reach, so advancing the number never drops one.
        Bootstrap only: if there is no number at all yet and the feed gave none, start from the
        highest change number among the apps this run fetched, so the next run can ask."""
        if state is None:
            return
        carry = [a for a in chg if a not in answered]
        cn = next_cn if next_cn is not None else state["change_number"]
        if not cn and max_seen:
            cn = max_seen
            print(f"  changes: no number from the feed; starting from {cn}, the newest seen")
        # `recent` stamps every catalogue game the feed NAMED this run — reached or not (the
        # reader cares that Steam changed it, not whether this job re-fetched it), but not the
        # carried ones: their change was stamped by the run that first heard of it.
        recent = merge_recent(state["recent"], listed & set(catalog_ids), time.time())
        if save_state(args.changes, {"change_number": cn, "carry": carry, "recent": recent}):
            print(f"  changes: saved change number {cn}, {len(carry)} carried to the next run")

    start = time.time()
    budget = args.run_minutes * 60 if args.run_minutes > 0 else None
    checkpoint = args.checkpoint_min * 60
    last_flush = start

    fetched_total = 0
    answered = set()   # appids whose chunk came back (fetched, or answered without a block)
    max_seen = 0       # highest per-app change number fetched (bootstraps --changes)
    pending = {}  # appid -> rec, not yet flushed to shards
    total = len(worklist)

    def flush(pending_map):
        """Merge pending records into shards and write touched shards (sole writer)."""
        touched = set()
        for appid, rec in pending_map.items():
            shard = shard_of(appid)
            existing_by_shard[shard][str(appid)] = rec
            touched.add(shard)
        for shard in sorted(touched):
            write_shard(args.out, shard, existing_by_shard[shard])
        return len(touched)

    stopped_early = False
    for i in range(0, total, args.chunk):
        if budget is not None and (time.time() - start) >= budget:
            print(f"  time budget reached ({args.run_minutes} min); stopping at {i}/{total}")
            stopped_early = True
            break
        chunk = worklist[i:i + args.chunk]
        resp = None
        for attempt in (1, 2):
            try:
                resp = fetch_chunk(client, chunk, args.timeout)
                break
            except gevent.Timeout:
                print(f"  chunk {i}: timed out after ~{args.timeout}s "
                      f"(attempt {attempt})", file=sys.stderr)
            except Exception as e:
                print(f"  chunk {i}: fetch error {e} (attempt {attempt})",
                      file=sys.stderr)
            # Recover before retrying: a dropped CM session needs a fresh login,
            # not another call on the same dead socket.
            if attempt == 1:
                if not ensure_logged_on(client):
                    print(f"  chunk {i}: session down, reconnect failed; skipping",
                          file=sys.stderr)
                    break
                time.sleep(3)
        if resp is None:
            # A hang/skip must not defeat the time budget: re-check it here so a
            # run of dead chunks still stops on schedule instead of wedging.
            if budget is not None and (time.time() - start) >= budget:
                print(f"  time budget reached during recovery; stopping at {i}/{total}")
                stopped_early = True
                break
            continue
        apps = resp.get("apps", {})
        ts = int(time.time())
        answered.update(chunk)
        for appid in chunk:
            app = apps.get(appid)
            if app:
                max_seen = max(max_seen, int(app.get("_change_number") or 0))
            if app and "common" in app:
                rec = nested_trim(trim_common(app["common"]))
                rec["_ts"] = ts
                pending[appid] = rec
                fetched_total += 1
        print(f"  fetched {min(i + args.chunk, total)}/{total}")

        # periodic checkpoint so a crash / runner interruption loses <=1 interval
        if (time.time() - last_flush) >= checkpoint and pending:
            n = flush(pending)
            print(f"  checkpoint: flushed {len(pending)} games to {n} shards")
            pending = {}
            last_flush = time.time()

    try:
        client.logout()
    except Exception:
        pass

    # final flush of anything still pending
    if pending:
        n = flush(pending)
        print(f"final flush: {len(pending)} games to {n} shards")
    print(f"got {fetched_total} common blocks{' (partial run)' if stopped_early else ''}")
    # Saved only now, after the shards are on disk: a run that dies before this point leaves
    # the old number in place, so the next run asks for the same changes again.
    finish_state(answered, max_seen)

    # tiny run summary
    ai = sum(
        1 for shard in existing_by_shard.values()
        for r in shard.values()
        if isinstance(r, dict) and "aicontenttype" in r
    )
    print(f"summary: {fetched_total} games this run; {ai} games with aicontenttype in archive")


if __name__ == "__main__":
    # websocket-client does blocking stdlib socket I/O; patched, it yields to gevent, so the
    # CM reader keeps running and fetch_chunk's gevent.Timeout can still fire. Here, not at
    # import: nothing above has imported socket/ssl yet, and the test stubs gevent.
    from gevent import monkey
    monkey.patch_all()
    main()
