#!/usr/bin/env python3
"""Checks for cheat_watch.py scoring. Run: python3 .github/cheat-watch/test_cheat_watch.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cheat_watch import DAY, max_stage, plan, score, stage_name  # noqa: E402

H = 3600000
NOW = 1797271200000  # Dec 14 2026, 18:00 UTC
fails = 0


def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


from datetime import datetime, timezone  # noqa: E402

stats = {}


def ymd(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y%m%d")


def pilot(uid, sb, pw, started_h_ago, paid=0, ev=None, **kw):
    """An arena pilot plus today's stats doc (the start time comes from the stats 'first' day)."""
    stats[uid] = [dict(d=ymd(NOW), best=sb, sec=3600, paid=paid, first=ymd(NOW - started_h_ago * H), ev=ev or {})]
    return dict(n="P", sb=sb, pw=pw, ft=NOW - 60000, **kw)  # ft = last Arena fight: must NOT count as the start


check("stage names", stage_name(87) == "9-7" and stage_name(41) == "5-1" and stage_name(100) == "10-10")
check("max stage grows", max_stage(0.5, False) == 80 and max_stage(7, False) == 145 and max_stage(7, True) == 155)

# normal players around stage 30-60, power ~ the same for the same stage
pilots = {f"n{i}": pilot(f"n{i}", 30 + i % 30, 1e6 * (1 + (i % 30) / 5), 24 * (3 + i % 20)) for i in range(60)}
# real honest heavy players (Dec 12-14 2026): Ftg 6-2 after ~11 h and 9-7 after ~2 days; Kevin 7-4 on day 3; 007 at 12-3
pilots["ftg1"] = pilot("ftg1", 62, 6.1e7, 11, paid=1)
pilots["ftg2"] = pilot("ftg2", 87, 4.3e9, 50, paid=1, ev={"buy_ad_free": 1})
pilots["kevin"] = pilot("kevin", 64, 1.4e8, 60)
pilots["fast007"] = pilot("fast007", 113, 6.4e11, 120)
# cheaters: 15-x after one day; 12-x after half a day
pilots["cheat1"] = pilot("cheat1", 150, 1e12, 24)
pilots["cheat2"] = pilot("cheat2", 120, 1e11, 12)
# a save editor: stage 45 but 1000x the power of everyone near
pilots["hacked"] = pilot("hacked", 45, 1e12, 24 * 10)
stats.update({
    "clock1": [dict(d="20261214", best=20, sec=3600, paid=0, first="20261213", ev={"clock_ahead": 1})],
    "clock3": [dict(d="20261214", best=20, sec=3600, paid=0, first="20261213", ev={"clock_ahead": 2, "clock_back": 1})],
    "jumper": [dict(d="20261213", best=50, sec=7200, paid=0, first="20261201", ev={}),
               dict(d="20261214", best=75, sec=600, paid=0, first="20261201", ev={})],
})
f = score(pilots, stats, NOW)
normal = [u for u in f if u.startswith("n")]
check("no normal player flagged", not normal)
check("honest heavy players not flagged", not {"ftg1", "ftg2", "kevin", "fast007"} & set(f))
check("15-x after a day = very likely", f.get("cheat1", {}).get("lvl") == 2)
check("12-x after half a day = worth a look", f.get("cheat2", {}).get("lvl") == 1)
check("buys listed", f["cheat1"]["paid"] == 0)
check("power outlier flagged", f.get("hacked", {}).get("lvl") == 1 and "Power" in f["hacked"]["why"])
check("one clock change = worth a look", f.get("clock1", {}).get("lvl") == 1)
check("three clock changes = very likely", f.get("clock3", {}).get("lvl") == 2)
check("stage jump flagged", "jumper" in f and "Jumped 25" in f["jumper"]["why"])
from cheat_watch import pace  # noqa: E402
pc = pace(stats, NOW)
check("pace summary has counts only", pc and all(v.count("|") == 3 for v in pc.values()))

# email planning
w, items = plan(f, {}, NOW)
check("new flags all emailed", {u for u, _ in items} == set(f))
old = {u: {"mail": x["lvl"]} for u, x in f.items()}
w, items = plan(f, old, NOW)
check("already emailed: no repeat", not items)
old["clock1"] = {"mail": 1}
f2 = dict(f); f2["clock1"] = dict(f["clock1"], lvl=2, clk=3)
w, items = plan(f2, old, NOW)
check("got worse: emailed again", [u for u, _ in items] == ["clock1"])
old = {"cheat1": {"ok": True, "okSb": 150, "okClk": 0}}
w, items = plan({"cheat1": f["cheat1"]}, old, NOW)
check("looks fine: stays quiet", not items and "ok" not in w["cheat1"])
w, items = plan({"cheat1": dict(f["cheat1"], sb=180)}, old, NOW)
check("looks fine but 10+ more stages: back on the list", items and w["cheat1"]["ok"] is False)
w, items = plan({"cheat1": dict(f["cheat1"], hid=True)}, {}, NOW)
check("hidden pilots not emailed", not items)

print("\n" + ("ALL PASSED" if not fails else f"{fails} FAILED"))
sys.exit(1 if fails else 0)
