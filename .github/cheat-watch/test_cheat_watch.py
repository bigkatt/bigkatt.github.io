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


def pilot(sb, pw, started_h_ago, **kw):
    return dict(n="P", sb=sb, pw=pw, ft=NOW - started_h_ago * H, **kw)


check("stage names", stage_name(87) == "9-7" and stage_name(41) == "5-1" and stage_name(100) == "10-10")
check("max stage grows", max_stage(0.5, False) == 50 and max_stage(7, False) == 82 and max_stage(7, True) == 87)

# normal players around stage 30-60, power ~ the same for the same stage
pilots = {f"n{i}": pilot(30 + i % 30, 1e6 * (1 + (i % 30) / 5), 24 * (3 + i % 20)) for i in range(60)}
# the bot's fastest big spender: 7-6 (66) on day 5, 6-6 (56) on day 4, 5-4 (44) after 11h
pilots["whale5"] = pilot(66, 1.2e8, 24 * 5)
pilots["whale4"] = pilot(56, 2.1e7, 24 * 4)
pilots["nonstop"] = pilot(44, 1.3e6, 11)
pilots["free30"] = pilot(99, 5e9, 24 * 30)
# Ftg: stage 62 about 11h after starting, then 87 after ~26h
pilots["ftg1"] = pilot(62, 6.1e7, 11)
pilots["ftg2"] = pilot(87, 4.3e9, 26)
# a save editor: stage 45 but 1000x the power of everyone near
pilots["hacked"] = pilot(45, 1e12, 24 * 10)
stats = {
    "clock1": [dict(d="20261214", best=20, sec=3600, paid=0, first="20261213", ev={"clock_ahead": 1})],
    "clock3": [dict(d="20261214", best=20, sec=3600, paid=0, first="20261213", ev={"clock_ahead": 2, "clock_back": 1})],
    "jumper": [dict(d="20261213", best=50, sec=7200, paid=0, first="20261201", ev={}),
               dict(d="20261214", best=75, sec=600, paid=0, first="20261201", ev={})],
    "ftg2": [dict(d="20261213", best=87, sec=40305, paid=1, first="20261212", ev={"buy_ad_free": 1})],
}
f = score(pilots, stats, NOW)
normal = [u for u in f if u.startswith("n")]
check("no normal player flagged", not normal)
check("fast whales not flagged", not {"whale5", "whale4", "nonstop", "free30"} & set(f))
check("Ftg day 1 flagged very likely", f.get("ftg1", {}).get("lvl") == 2)
check("Ftg day 2 flagged very likely", f.get("ftg2", {}).get("lvl") == 2)
check("Ftg buys listed", f["ftg2"]["buys"] == "ad_free" and f["ftg2"]["paid"] == 1)
check("power outlier flagged", f.get("hacked", {}).get("lvl") == 1 and "Power" in f["hacked"]["why"])
check("one clock change = worth a look", f.get("clock1", {}).get("lvl") == 1)
check("three clock changes = very likely", f.get("clock3", {}).get("lvl") == 2)
check("stage jump flagged", "jumper" in f and "Jumped 25" in f["jumper"]["why"])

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
old = {"ftg2": {"ok": True, "okSb": 87, "okClk": 0}}
w, items = plan({"ftg2": f["ftg2"]}, old, NOW)
check("looks fine: stays quiet", not items and "ok" not in w["ftg2"])
w, items = plan({"ftg2": dict(f["ftg2"], sb=97)}, old, NOW)
check("looks fine but 10 more stages: back on the list", items and w["ftg2"]["ok"] is False)
w, items = plan({"ftg2": dict(f["ftg2"], hid=True)}, {}, NOW)
check("hidden pilots not emailed", not items)

print("\n" + ("ALL PASSED" if not fails else f"{fails} FAILED"))
sys.exit(1 if fails else 0)
