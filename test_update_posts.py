#!/usr/bin/env python3
"""Which Steam news posts count as an update, and the one-time recheck after the rule changed
(scraper.py _is_update_item / recheck_updates, ARCHITECTURE §9.5).

Civilization III showed "last content update 2026-12-17": a 2K sale post whose body wished an
"extra cozy gaming season". Its last update post is from April 2015. The titles below are real.
Steam is stubbed: no network, no git."""
import sys, time, types

if "requests" not in sys.modules:
    try:
        import requests  # noqa: F401
    except ImportError:
        m = types.ModuleType("requests")
        m.Session = lambda: None
        m.RequestException = Exception
        m.Response = type("Response", (), {})
        sys.modules["requests"] = m

import scraper as S

S.NEWS_DELAY = 0
S.log = lambda msg: None
fails = []


def check(name, cond):
    print(("  PASS  " if cond else "  FAIL  ") + name)
    if not cond:
        fails.append(name)


OWN = "steam_community_announcements"
post = lambda title, feed=OWN, tags=None, **k: {"title": title, "feedname": feed, "tags": tags, **k}

print("\n== updates ==")
for t in ["New update available", "Civilization III Multiplayer Update Now Available",
          "Patch 1.01 IS LIVE (I stayed up all night, so hopefully it's good!)", "Version 1.07 is Out!",
          "[Windows Only] Civilization V Hotfix: November 2026", "Updated [ver1.0.1]", "v 1.2 is now live!",
          "Hot Fix: translation errors, seafarer, audio", "Prodigy Tactics - Patch #5 is now live!",
          "Patch 2.1 and the Summer Sale", "1.4.2 更新日志"]:
    check(t, S._is_update_item(post(t)))
check("the patchnotes tag, whatever the title", S._is_update_item(post("Hello again", tags=["patchnotes"])))
check("Valve's own update feed", S._is_update_item(post("Sequence Updated", "steam_updates")))

print("\n== not updates ==")
check("the 2K sale post, by its body", not S._is_update_item(
    post("Winter Deals on the Best of 2K!", contents="settle in for an extra cozy gaming season!")))
for t in ["Civilization 35th Anniversary Franchise Sale", "45% discount! + updates", "Winter Sale: 25% off!",
          "Huntsman - The Orphanage now $9.99!", "UPCOMING UPDATE 2.0", "Update Postponed: The Heart of Altai",
          "An update on ctrl", "DEV DIVE | 2026 Recap, Development Update & Holiday Special",
          "See the Hades Art Exhibition!", "2026.12.24 (KST) New Identity, E.G.O Preview"]:
    check(t, not S._is_update_item(post(t)))
check("a tag Steam's moderators set", not S._is_update_item(post("Franchise Sale", tags=["mod_reviewed"])))
check("a press article about an update",
      not S._is_update_item(post("Stardew Valley players are theorizing next year's 1.7 update", "pcgamer")))

print("\n== the request ==")
SENT = []
S.get = lambda url, **k: SENT.append(k["params"]) or {"appnews": {"newsitems": [
    post("Winter Deals on the Best of 2K!", date=300), post("New update available", date=200), post("Update 1", date=100)]}}
check("the newest update post wins, not the newest post", S.last_update_from_news(3910) == 200)
check("only the game's own feeds are asked for", SENT[0]["feeds"] == "steam_community_announcements,steam_updates")

print("\n== the recheck ==")
NOW = time.time()
game = lambda a, reviews, date=900: {"appid": a, "review_count": reviews, "last_update_ts": date, "scraped_at": int(NOW) - 5000}
P = {str(g["appid"]): g for g in (game(1, 10), game(2, 9000), game(3, 500), game(4, 70, None))}
asked, answer = [], {1: 100, 2: None, 3: S.FAILED}
S.last_update_from_news = lambda a: asked.append(a) or answer[a]
S.NEWS_RECHECK_THREADS = 1
cat = {}
# One pass: 1 and 2 answer, 3 fails and goes to the back; then it is asked alone, fails again, and the run moves on.
S.recheck_updates(P, cat, NOW + 60)
check("most-reviewed games first", asked[:3] == [2, 3, 1])
check("a game without a date isn't asked", 4 not in asked)
check("a new date is stored", P["1"]["last_update_ts"] == 100)
check("...and so is 'no update posts'", P["2"]["last_update_ts"] is None)
check("no answer keeps the date", P["3"]["last_update_ts"] == 900)
check("...and keeps the game queued", cat["news_recheck"] == [3])
check("an API that stays down isn't asked forever", asked == [2, 3, 1, 3])

asked.clear(); S.recheck_updates(P, cat, NOW - 1)
check("out of time: nothing asked, nothing lost", asked == [] and cat["news_recheck"] == [3])
answer[3] = 800; S.recheck_updates(P, cat, NOW + 60)
check("the next run asks only what is left", asked == [3] and P["3"]["last_update_ts"] == 800 and not cat["news_recheck"])
asked.clear(); S.recheck_updates(P, cat, NOW + 60)
check("done: the queue is gone and nothing is asked", asked == [] and "news_recheck" not in cat)
cat["news_recheck"] = [1]; P["1"]["scraped_at"] = cat["news_rule_at"] + 1; S.recheck_updates(P, cat, NOW + 60)
check("a game scraped since the change isn't asked again", asked == [])

print("\n" + ("ALL PASS" if not fails else f"{len(fails)} FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
