#!/usr/bin/env python3
"""Tests for pics_merge.py: a save changes only what changed. Every version of these files stays in
git history, and until Dec 2026 each save rewrote nearly all of them (~12 MB) for ~700 changed
games: the field order came from a frozenset, so it differed from run to run, and companies.json
numbered its names alphabetically, so one new name renumbered the rest. No network."""
import json, os, pathlib, subprocess, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
import pics_merge as P

fails = []


def check(name, cond):
    print(("  PASS  " if cond else "  FAIL  ") + name)
    if not cond:
        fails.append(name)


def decoded(co):
    """{role: {appid: [name]}}: what the page gets out of the file."""
    return {r: {a: [co["names"][i] for i in ids] for a, ids in co[r].items()} for r in ("pub", "dev")}


print("== companies.json: names keep their positions ==")
one = {"pub": {"10": ["Valve"], "20": ["Acme"]}, "dev": {"10": ["Valve"], "20": ["Zed"]}}
a = P.intern_companies(one)
check("first build: every name once", sorted(a["names"]) == ["Acme", "Valve", "Zed"] and decoded(a) == one)
two = {"pub": dict(one["pub"], **{"30": ["Aardvark"]}), "dev": one["dev"]}
b = P.intern_companies(two, a["names"])
check("a new name goes on the end", b["names"] == a["names"] + ["Aardvark"])
check("...so no other game's row changes", all(b["pub"][k] == a["pub"][k] for k in a["pub"]) and b["dev"] == a["dev"])
check("...and every game decodes to its own names", decoded(b) == two)
three = {"pub": {"10": ["Valve"], "30": ["Aardvark"]}, "dev": {"10": ["Valve"], "20": ["Newco"]}}
c = P.intern_companies(three, b["names"])
check("a name no game uses gives its place to a new one", len(c["names"]) == 4 and c["names"].index("Newco") == b["names"].index("Acme"))
check("...with nothing pointing at the wrong name", decoded(c) == three)
check("no name appears twice", len(set(c["names"])) == len(c["names"]))

print("\n== the same input gives the same bytes in every process ==")
with tempfile.TemporaryDirectory() as t:
    t = pathlib.Path(t)
    (t / "pics").mkdir()
    rec = {k: 1 for k in P.FRONTEND_KEYS} | {"name": "Game", "dev": ["D1", "D2"], "pub": ["P"], "langs": ["x"]}
    (t / "pics" / "shard_00.json").write_text(json.dumps({"apps": {"10": rec, "20": rec}}))
    (t / "upcoming.json").write_text(json.dumps({"games": [{"appid": 20}]}))
    seen = []
    for seed in "1", "2", "3":
        subprocess.run([sys.executable, str(HERE / "pics_merge.py")], cwd=t, check=True, capture_output=True,
                       env=dict(os.environ, PYTHONHASHSEED=seed))
        apps = json.loads((t / "pics.json").read_text())["apps"]
        seen.append((json.dumps(apps), (t / "pics_upcoming.json").read_text(), (t / "companies.json").read_text()))
    check("pics.json records, pics_upcoming.json, companies.json", seen[0] == seen[1] == seen[2])
    check("only the page's fields are kept", list(apps["10"]) == list(P.FRONTEND_KEYS))
    (t / "games.json").write_text(json.dumps({"games": [{"appid": 20}]}))
    subprocess.run([sys.executable, str(HERE / "pics_merge.py")], cwd=t, check=True, capture_output=True)
    check("a stored game stays in pics.json though upcoming.json still lists it",
          "20" in json.loads((t / "pics.json").read_text())["apps"]
          and not json.loads((t / "pics_upcoming.json").read_text())["apps"])
    (t / "companies.json").write_text("not json")
    subprocess.run([sys.executable, str(HERE / "pics_merge.py")], cwd=t, check=True, capture_output=True)
    check("an unreadable companies.json is rebuilt", decoded(json.loads((t / "companies.json").read_text()))["dev"]["10"] == ["D1", "D2"])

print("\n" + ("ALL PASS" if not fails else f"{len(fails)} FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
