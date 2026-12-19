#!/usr/bin/env python3
"""Regression tests for pics_refresh.py's change-driven refresh (--changes).

No network: a fake SteamClient stands in for the CM session, so the whole of main() runs —
plan, change-number sweep, fetch loop, shard writes, state file — against a temp directory.
Each case pins one promise the code makes, whatever Steam answers:

  * a stored game whose PICS change number moved past our copy's `_cn` is fetched whatever its
    age, after never-seen games, before the backstop; every fetched record keeps its `_cn`;
  * a changed game the run does not reach is flagged again by the next sweep (no carry);
  * a sweep chunk that fails leaves its games to the backstop and the run goes on;
  * records without `_cn` (fetched before Dec 2026) and non-catalogue games are not swept;
  * `recent` lists what the sweep found changed; a v1 state file loads and is rewritten as v2.

Also: a refused anonymous logon is retried, and each refusal is printed with Steam's answer.
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import types

# ---- stubs: gevent and steam.client, so pics_refresh imports without either installed ----
gev = types.ModuleType("gevent")


class _Timeout(Exception):
    def __init__(self, *a, **k):
        super().__init__()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


gev.Timeout = _Timeout
sys.modules["gevent"] = gev


class FakeClient:
    """Scripted CM session. CN is each app's current change number (default 500 + appid);
    FAIL: appids whose full fetch raises every time; SWEEP_FAIL: appids whose meta-data-only
    chunk raises every time; EMPTY: appids answered with a number but no info block."""
    CN = {}
    FAIL = set()
    SWEEP_FAIL = set()
    EMPTY = set()
    log = None

    def __init__(self):
        self.logged_on = False
        FakeClient.log = {"logins": 0, "swept": [], "fetched": []}

    def anonymous_login(self):
        self.logged_on = True
        FakeClient.log["logins"] += 1

    def disconnect(self):
        pass

    def logout(self):
        pass

    def get_product_info(self, apps, meta_data_only=False, timeout=60):
        cn = lambda a: FakeClient.CN.get(a, 500 + a)
        if meta_data_only:
            FakeClient.log["swept"].append(list(apps))
            if FakeClient.SWEEP_FAIL & set(apps):
                raise RuntimeError("sweep chunk failed")
            return {"apps": {a: {"_change_number": cn(a)} for a in apps}}
        if FakeClient.FAIL & set(apps):
            raise RuntimeError("chunk failed")
        FakeClient.log["fetched"].extend(apps)
        return {"apps": {a: ({"_change_number": cn(a), "_missing_token": True} if a in FakeClient.EMPTY
                             else {"common": {"name": f"App {a}", "type": "game"},
                                   "_change_number": cn(a)}) for a in apps}}


steam = types.ModuleType("steam")
steam_client = types.ModuleType("steam.client")
steam_client.SteamClient = FakeClient
steam.client = steam_client
sys.modules["steam"] = steam
sys.modules["steam.client"] = steam_client

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pics_refresh as P  # noqa: E402

P.new_client = FakeClient   # the real one wires a WebSocket transport into steam.client

fails = []


def check(name, cond, extra=""):
    print(("  PASS  " if cond else "  FAIL  ") + name + (f"  — {extra}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


DAY = 86400
NOW = time.time()
# Catalog: 10 and 20 stored, fresh and with a change number (510, 520); 30 stored, stale and
# from before `_cn` existed; 40 never fetched. 50 is stored with a `_cn` but not in the catalog.
CATALOG = [10, 20, 30, 40]


def setup():
    d = tempfile.mkdtemp()
    out = os.path.join(d, "pics_raw")
    os.makedirs(out)
    by_shard = {}
    for aid, age, cn in ((10, 1, 510), (20, 2, 520), (30, 20, None), (50, 1, 550)):
        rec = {"name": f"old {aid}", "_ts": int(NOW - age * DAY)}
        if cn:
            rec["_cn"] = cn
        by_shard.setdefault(P.shard_of(aid), {})[str(aid)] = rec
    for sh, apps in by_shard.items():
        P.write_shard(out, sh, apps)
    with open(os.path.join(d, "games.json"), "w") as f:
        json.dump({"games": [{"appid": a} for a in CATALOG]}, f)
    return d, out


def run(d, out, *extra, cn=None, fail=(), sweep_fail=(), empty=()):
    FakeClient.CN, FakeClient.FAIL, FakeClient.SWEEP_FAIL = dict(cn or {}), set(fail), set(sweep_fail)
    FakeClient.EMPTY = set(empty)
    sys.argv = ["pics_refresh.py", "--catalog", os.path.join(d, "games.json"), "--out", out,
                "--stale-days", "14", "--chunk", "1", *extra]
    P.main()
    return FakeClient.log


def state(d):
    with open(os.path.join(d, "pics_state.json")) as f:
        return json.load(f)


def record(out, aid):
    with open(os.path.join(out, f"shard_{P.shard_of(aid):02d}.json")) as f:
        return json.load(f)["apps"][str(aid)]


def swept(log):
    return sorted(a for chunk in log["swept"] for a in chunk)


print("\n== pure helpers ==")
u, c, s = P.plan_worklist([1, 2, 3, 4], known={1, 2, 3}, fresh={1, 2}, changed={2, 99}, only_new=False)
check("plan: unseen, then changed (even when fresh), then stale; strangers ignored",
      (u, c, s) == ([4], [2], [3]), (u, c, s))
check("plan: --only-new keeps changed, drops the backstop",
      P.plan_worklist([1, 2, 3, 4], {1, 2, 3}, {1, 2}, {2}, True) == ([4], [2], []))
tmp = tempfile.mkdtemp()
sp = os.path.join(tmp, "s.json")
check("save_state writes a new file", P.save_state(sp, {"recent": {3: 7}}))
check("save_state: same content -> no write (no empty commits)", not P.save_state(sp, {"recent": {3: 7}}))
check("load_state round trip", P.load_state(sp) == {"recent": {3: 7}})
check("load_state: missing file -> empty", P.load_state(os.path.join(tmp, "nope.json")) == {"recent": {}})
with open(sp, "w") as f:
    json.dump({"_format": "pics_state_v1", "change_number": 5, "carry": [3], "recent": {"3": 7}}, f)
check("a v1 file loads (recent kept, the rest ignored)", P.load_state(sp) == {"recent": {3: 7}})
check("a v1 file is rewritten as v2 even with the same recent", P.save_state(sp, {"recent": {3: 7}}))
with open(sp) as f:
    doc = json.load(f)
check("v2 holds recent only", set(doc) == {"_format", "recent", "updated_at"} and doc["_format"] == "pics_state_v2", doc)
r = P.merge_recent({1: int(NOW - 10 * DAY), 2: int(NOW - DAY)}, {3}, NOW)
check("merge_recent: stamps new, keeps recent, drops older than RECENT_DAYS",
      set(r) == {2, 3} and r[3] == int(NOW), r)
shutil.rmtree(tmp)

print("\n== anonymous login: retried, and says why ==")


class Refusing:
    """Refuses the first `n` logons the way the library does: returns an EResult, stays off."""
    def __init__(self, n):
        self.n, self.calls, self.disconnects, self.logged_on = n, 0, 0, False

    def anonymous_login(self):
        self.calls += 1
        if self.calls > self.n:
            self.logged_on = True
            return "<EResult.OK: 1>"
        return "<EResult.TryAnotherCM: 48>"

    def disconnect(self):
        self.disconnects += 1


P.LOGIN_WAIT_S = 0
c, err = Refusing(2), io.StringIO()
with contextlib.redirect_stderr(err):
    ok = P.anonymous_login(c)
check("refused twice, logged on at the third attempt", ok and c.calls == 3)
check("each refusal printed with Steam's answer", err.getvalue().count("TryAnotherCM") == 2, err.getvalue())
check("a fresh connection before each retry", c.disconnects == 2)
c, err = Refusing(99), io.StringIO()
with contextlib.redirect_stderr(err):
    ok = P.anonymous_login(c)
check(f"refused every time -> gives up after {P.LOGIN_ATTEMPTS}", not ok and c.calls == P.LOGIN_ATTEMPTS)

print("\n== first sweep: nothing moved ==")
d, out = setup()
sp = os.path.join(d, "pics_state.json")
log = run(d, out, "--changes", sp)
check("swept the catalogue games that have a _cn (not 30: no _cn; not 50: not in the catalog)",
      swept(log) == [10, 20], swept(log))
check("backstop only: never-fetched 40, then stale 30", log["fetched"] == [40, 30], log["fetched"])
check("fetched records keep their change number", record(out, 30).get("_cn") == 530
      and record(out, 40).get("_cn") == 540, (record(out, 30), record(out, 40)))
check("nothing changed -> recent empty, v2 file", state(d)["recent"] == {}
      and state(d)["_format"] == "pics_state_v2", state(d))

print("\n== a FRESH stored game changed ==")
log = run(d, out, "--changes", sp, cn={20: 600})
check("now sweeps 30 and 40 too", swept(log) == [10, 20, 30, 40], swept(log))
check("changed game 20 fetched though only 2 days old; nothing else due",
      log["fetched"] == [20], log["fetched"])
check("recent lists it", list(state(d)["recent"]) == ["20"], state(d)["recent"])
rec = record(out, 20)
check("game 20's row rewritten at the new number", rec.get("name") == "App 20"
      and rec["_ts"] >= int(NOW) and rec.get("_cn") == 600, rec)
log = run(d, out, "--changes", sp, cn={20: 600})
check("same number next run -> not fetched again", log["fetched"] == [], log["fetched"])

print("\n== a changed game's fetch fails: flagged again next run, no carry ==")
log = run(d, out, "--changes", sp, cn={20: 600, 10: 700}, fail=[10])
check("10 not fetched, still at its old _cn", log["fetched"] == [] and record(out, 10)["_cn"] == 510,
      (log["fetched"], record(out, 10)))
check("10 is in recent although not reached", "10" in state(d)["recent"], state(d)["recent"])
log = run(d, out, "--changes", sp, cn={20: 600, 10: 700})
check("next sweep flags it again and it is fetched", log["fetched"] == [10]
      and record(out, 10)["_cn"] == 700, (log["fetched"], record(out, 10)))

print("\n== a sweep chunk fails: the sweep stops there, the run goes on ==")
P.SWEEP_CHUNK, err = 2, io.StringIO()
with contextlib.redirect_stderr(err):
    log = run(d, out, "--changes", sp, cn={20: 900, 40: 800, 10: 700}, sweep_fail=[30])
P.SWEEP_CHUNK = 5000
check("the failing chunk [30, 40] was retried once", log["swept"].count([30, 40]) == 2, log["swept"])
check("20 (good chunk) fetched; 40 (failed chunk) left alone though it changed",
      log["fetched"] == [20], log["fetched"])
check("the failure is printed", "sweep chunk" in err.getvalue(), err.getvalue())
P.SWEEP_CHUNK, err = 2, io.StringIO()
with contextlib.redirect_stderr(err):
    log = run(d, out, "--changes", sp, cn={20: 900, 40: 801, 10: 700}, sweep_fail=[10])
P.SWEEP_CHUNK = 5000
check("a failed FIRST chunk ends the sweep: [30, 40] never asked",
      log["swept"] == [[10, 20], [10, 20]], log["swept"])
check("so 40's change waits for the next run", log["fetched"] == [], log["fetched"])
log = run(d, out, "--changes", sp, cn={20: 900, 40: 801, 10: 700})
check("...which finds it", log["fetched"] == [40], log["fetched"])

print("\n== a changed game answered without an info block: not refetched every run ==")
log = run(d, out, "--changes", sp, cn={20: 950, 40: 801, 10: 700}, empty=[20])
check("fetched once", log["fetched"] == [20], log["fetched"])
rec = record(out, 20)
check("copy kept, new number taken", rec.get("name") == "App 20" and rec.get("_cn") == 950, rec)
log = run(d, out, "--changes", sp, cn={20: 950, 40: 801, 10: 700}, empty=[20])
check("next run does not fetch it again", log["fetched"] == [], log["fetched"])

print("\n== --only-new --changes (pics-new.yml): new games plus changed ones, no backstop ==")
log = run(d, out, "--only-new", "--changes", sp, cn={20: 950, 40: 802, 10: 700, 30: 999})
check("only the changed games, no stale backstop", log["fetched"] == [30, 40], log["fetched"])
shutil.rmtree(d)

print("\n== no --changes: the old behaviour ==")
d, out = setup()
log = run(d, out)
check("backstop as before: 40 then 30", log["fetched"] == [40, 30], log["fetched"])
check("no sweep without --changes", log["swept"] == [], log["swept"])
check("no state file written", not os.path.exists(os.path.join(d, "pics_state.json")))
FakeClient.log = None
run(d, out, "--only-new")                       # 40 is stored now: nothing new
check("--only-new with nothing new never logs in", FakeClient.log is None)
shutil.rmtree(d)

print()
if fails:
    print(f"{len(fails)} FAILED")
    sys.exit(1)
print("ALL PASS")
