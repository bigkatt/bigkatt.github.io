#!/usr/bin/env python3
"""Wormzy Galaxy cheat watch: every hour, flags pilots who look like they hack or cheat.

It only FLAGS. It never hides, bans or changes anyone: Kevin decides on the moderation page
(wormzygaming.com/wormzy-chat-admin.html, tab "Suspicious").

What it reads (Firebase project wild-hunter-58665, with the chat guard's service account):
  arena_pilots/{uid}   public ship build: n name, sb best stage, pw power, ft first upload (server-checked time), hid
  game_stats/wg_<yyyymmdd>_<uid>   one doc per player per day: best, sec play seconds, paid, first day, ev events
What it writes:
  cheat_flags/{uid}    one doc per flagged pilot (admin-only in the Firestore rules)
  cheat_flags/_run     last run time + counts (shown on the moderation page)

Signals (stage N = chapter-level, 9-7 is stage 87):
  speed   best stage far past what the fastest big spender can reach in that much time
  clock   the game caught the phone clock being changed (events clock_ahead / clock_behind / clock_back, game 1.0.6+)
  jump    a big stage jump in very little play time
  power   Power far above every other pilot around the same stage
Levels: 2 = very likely cheating, 1 = worth a look.

Then it emails Kevin about NEW flags (one email per run at most, so at most one an hour).
Secrets: FIREBASE_GUARD_KEY (already set for the chat guard), GMAIL_APP_PASSWORD (shared with chat alerts).
This repository is public, so the log prints counts only, never names or IDs.
"""
import html, json, os, smtplib, statistics, sys, time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

PROJECT = "wild-hunter-58665"
EMAIL = os.environ.get("ALERT_EMAIL") or "wormzygaming@gmail.com"
ADMIN_URL = "https://wormzygaming.com/wormzy-chat-admin.html?tab=cheat"
BASE = f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)/documents"
DAY = 86400000
STATS_DAYS = 3        # game_stats days read each run (today and the 2 days before)
TOP_PILOTS = 500      # arena pilots read each run, highest stage first

# Highest believable best stage after this many days since the pilot started (straight lines in between).
# From the balance bots (Dec 6-14 2026): $139/week spender 5-1 day 1, 6-6 day 4, 7-6 day 7; free 7-7 day 14, 9-9 day 30.
# These are kept a good bit ABOVE the bots on purpose, so real fast players are not flagged.
# Dec 17 2026: real players turned out MUCH faster than the bots (an honest heavy player reached 6-2 in ~11 h and
# 9-7 in ~2 days), so the line now sits well above the fastest honest players seen. See cheat_flags/_pace for real pacing.
MAX_STAGE = [(0, 40), (0.5, 80), (1, 95), (2, 110), (3, 120), (5, 135), (7, 145), (14, 175), (30, 235), (60, 320)]
PAID_BONUS = 10       # paying players get a few more stages of room
BIG_OVER = 25         # this many stages past the line = "very likely"


def stage_name(n):
    n = max(1, int(n))
    return f"{(n - 1) // 10 + 1}-{(n - 1) % 10 + 1}"


def max_stage(days, paid):
    pts = MAX_STAGE
    if days <= pts[0][0]:
        v = pts[0][1]
    elif days >= pts[-1][0]:
        v = pts[-1][1] + (days - pts[-1][0]) * 2
    else:
        for (d0, s0), (d1, s1) in zip(pts, pts[1:]):
            if d0 <= days <= d1:
                v = s0 + (s1 - s0) * (days - d0) / (d1 - d0)
                break
    return int(v) + (PAID_BONUS if paid else 0)


def ymd_ms(s):
    """'20261212' -> ms at 00:00 UTC that day (minus 14 h: the earliest a local day can start anywhere; earlier start = more lenient)."""
    try:
        return int(datetime.strptime(str(s), "%Y%m%d").replace(tzinfo=timezone.utc).timestamp() * 1000) - 14 * 3600 * 1000
    except Exception:
        return None


def score(pilots, stats, now):
    """pilots: {uid: arena_pilots fields}; stats: {uid: [game_stats docs]}. Returns {uid: flag dict}."""
    uids = set(pilots) | set(stats)
    # power neighbours by stage (arena pilots only, hidden ones left out)
    by_stage = sorted((int(p.get("sb") or 0), float(p.get("pw") or 0), u) for u, p in pilots.items() if not p.get("hid"))
    out = {}
    for u in uids:
        p = pilots.get(u) or {}
        docs = sorted(stats.get(u) or [], key=lambda d: str(d.get("d", "")))
        sb = max([int(p.get("sb") or 0)] + [int(d.get("best") or 0) for d in docs])
        if sb <= 0:
            continue
        paid = any(int(d.get("paid") or 0) for d in docs)
        buys = sorted({k[4:] for d in docs for k in (d.get("ev") or {}) if k.startswith("buy_")})
        clk = sum(int((d.get("ev") or {}).get(k) or 0) for d in docs for k in ("clock_ahead", "clock_behind", "clock_back"))
        hrs = sum(float(d.get("sec") or 0) for d in docs) / 3600
        # NOTE: arena_pilots.ft is the time of the LAST Arena fight, not the first upload, so it can't tell when a pilot started.
        starts = [x for x in (ymd_ms(d.get("first")) for d in docs) if x]
        start = min(starts) if starts else None
        days = max(0.0, (now - start) / DAY) if start else None

        why, lvl = [], 0
        if days is not None:
            cap = max_stage(days, paid)
            if sb > cap:
                big = sb - cap >= BIG_OVER
                lvl = max(lvl, 2 if big else 1)
                why.append(f"Stage {stage_name(sb)} after {fmt_days(days)}; even big spenders reach about {stage_name(cap)} by then")
        if clk:
            lvl = max(lvl, 2 if clk >= 3 else 1)
            why.append(f"Phone clock changed {clk} time{'s' if clk != 1 else ''} (caught by the game)")
        for a, b in zip(docs, docs[1:]):
            gain = int(b.get("best") or 0) - int(a.get("best") or 0)
            h = float(b.get("sec") or 0) / 3600
            if int(a.get("best") or 0) >= 40 and gain >= 20 and gain / max(h, 0.1) > 15:
                lvl = max(lvl, 1)
                why.append(f"Jumped {gain} stages in {fmt_hours(h)} of play")
                break
        pw = float(p.get("pw") or 0)
        if pw and sb >= 15 and not p.get("hid"):
            near = [w for s, w, v in by_stage if v != u and abs(s - sb) <= 3 and w > 0]
            if len(near) >= 8:
                med = statistics.median(near)
                if pw > 30 * med:
                    lvl = max(lvl, 1)
                    why.append(f"Power {fmt_big(pw)} is {int(pw / med)}x the usual {fmt_big(med)} around this stage")
        if not lvl:
            continue
        out[u] = {"n": str(p.get("n") or "") or "(no name)", "sb": sb, "pw": int(pw), "lvl": lvl, "why": " | ".join(why),
                  "days": round(days, 2) if days is not None else -1, "hrs": round(hrs, 1), "paid": 1 if paid else 0,
                  "buys": ", ".join(buys)[:300], "clk": clk, "hid": bool(p.get("hid")), "inArena": bool(p)}
    return out


def fmt_days(d):
    h = d * 24
    return f"{h:.0f} hours" if h < 48 else f"{d:.1f} days"


def fmt_hours(h):
    return f"{h * 60:.0f} min" if h < 1 else f"{h:.1f} h"


def fmt_big(n):
    for v, s in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= v:
            return f"{n / v:.1f}{s}"
    return str(int(n))


def pace(stats, now):
    """Real pacing, counts only: best stage of active players by days since they started."""
    buckets = [("d1", 0, 1), ("d2", 1, 2), ("d3", 2, 3), ("d4_7", 3, 7), ("d8_14", 7, 14), ("d15", 14, 9999)]
    got = {k: [] for k, _, _ in buckets}
    for docs in stats.values():
        firsts = [x for x in (ymd_ms(d.get("first")) for d in docs) if x]
        if not firsts:
            continue
        days = (now - min(firsts)) / DAY - 14 / 24   # undo the -14 h leniency for this summary
        best = max(int(d.get("best") or 0) for d in docs)
        for k, lo, hi in buckets:
            if lo <= days < hi:
                got[k].append(best)
    out = {}
    for k, v in got.items():
        v.sort()
        if v:
            out[k] = f"{len(v)}|{v[len(v) // 2]}|{v[min(len(v) - 1, int(len(v) * 0.9))]}|{v[-1]}"
    return out


# ---------------- Firestore REST ----------------
def unval(v):
    k, x = next(iter(v.items()))
    if k == "integerValue": return int(x)
    if k == "doubleValue": return float(x)
    if k == "booleanValue": return bool(x)
    if k == "mapValue": return {a: unval(b) for a, b in x.get("fields", {}).items()}
    if k == "arrayValue": return [unval(b) for b in x.get("values", [])]
    if k == "nullValue": return None
    return x


def val(x):
    if isinstance(x, bool): return {"booleanValue": x}
    if isinstance(x, int): return {"integerValue": str(x)}
    if isinstance(x, float): return {"doubleValue": x}
    return {"stringValue": str(x)}


def query(s, body):
    r = s.post(f"{BASE}:runQuery", json={"structuredQuery": body})
    r.raise_for_status()
    out = []
    for row in r.json():
        d = row.get("document")
        if d:
            f = {a: unval(b) for a, b in d.get("fields", {}).items()}
            f["_id"] = d["name"].rsplit("/", 1)[1]
            out.append(f)
    return out


def patch(s, path, data):
    params = [("updateMask.fieldPaths", k) for k in data]
    r = s.patch(f"{BASE}/{path}", params=params, json={"fields": {k: val(v) for k, v in data.items()}})
    r.raise_for_status()


def load(s, now):
    pilots = {d.pop("_id"): d for d in query(s, {
        "from": [{"collectionId": "arena_pilots"}],
        "orderBy": [{"field": {"fieldPath": "sb"}, "direction": "DESCENDING"}], "limit": TOP_PILOTS})}
    since = (datetime.fromtimestamp(now / 1000, timezone.utc) - timedelta(days=STATS_DAYS)).strftime("%Y%m%d")
    stats = {}
    for d in query(s, {"from": [{"collectionId": "game_stats"}],
                       "select": {"fields": [{"fieldPath": k} for k in ("d", "best", "sec", "paid", "first", "ev")]},
                       "where": {"fieldFilter": {"field": {"fieldPath": "d"}, "op": "GREATER_THAN_OR_EQUAL",
                                                 "value": {"stringValue": since}}}, "limit": 20000}):
        parts = d.pop("_id").split("_", 2)
        if len(parts) == 3 and parts[0] == "wg":
            stats.setdefault(parts[2], []).append(d)
    old = {d.pop("_id"): d for d in query(s, {"from": [{"collectionId": "cheat_flags"}], "limit": 5000})}
    old.pop("_run", None)
    old.pop("_pace", None)
    return pilots, stats, old


def fill_names(s, uids, found):
    """Pilots with no online ship: take their name from their profile card or chat name."""
    for u in uids[:200]:
        for path in (f"pilot_cards/{u}", f"chat_users/{u}"):
            r = s.get(f"{BASE}/{path}")
            if r.status_code == 200:
                n = (r.json().get("fields", {}).get("n") or {}).get("stringValue")
                if n:
                    found[u]["n"] = n
                    break


# ---------------- email ----------------
def build_email(items):
    reds = sum(1 for _, f in items if f["lvl"] >= 2)
    subject = f"Wormzy cheat watch: {len(items)} suspicious pilot{'s' if len(items) != 1 else ''}" + \
        (f" ({reds} very likely)" if reds else "")
    text = [f"The cheat watch flagged {len(items)} pilot(s). Nobody has been hidden.", "",
            f"Open the moderation page (Suspicious tab): {ADMIN_URL}", ""]
    rows = []
    for _, f in items:
        tag = "VERY LIKELY" if f["lvl"] >= 2 else "Worth a look"
        info = f"Stage {stage_name(f['sb'])} · " + (f"Power {fmt_big(f['pw'])} · " if f['pw'] else "") + f"{'paid: ' + (f['buys'] or 'yes') if f['paid'] else 'never paid'}"
        text += [f"{f['n']}  [{tag}]", f"  {info}"] + [f"  - {w}" for w in f["why"].split(" | ")] + [""]
        color = "#c00" if f["lvl"] >= 2 else "#b07800"
        rows.append(f'<div style="border:1px solid #ddd;border-radius:8px;padding:10px 12px;margin:8px 0">'
                    f'<b style="font-size:16px">{html.escape(f["n"])}</b> <span style="color:{color};font-weight:bold">{tag}</span>'
                    f'<div style="color:#555;font-size:13px">{html.escape(info)}</div><ul style="margin:6px 0 0 18px;padding:0">'
                    + "".join(f"<li>{html.escape(w)}</li>" for w in f["why"].split(" | ")) + "</ul></div>")
    text.append("You decide on the moderation page: Hide from rankings, or Looks fine.")
    body = f"""<div style="font-family:Arial,sans-serif;font-size:15px;color:#222;max-width:640px">
<p>The cheat watch flagged <b>{len(items)}</b> pilot(s). Nobody has been hidden.</p>
<p><a href="{ADMIN_URL}" style="display:inline-block;background:#6b3fd4;color:#fff;padding:12px 20px;border-radius:8px;text-decoration:none;font-weight:bold">Open the Suspicious list</a></p>
{''.join(rows)}
<p style="color:#666;font-size:13px;margin-top:18px">You decide on the moderation page: Hide from rankings, or Looks fine.<br>At most one of these emails an hour, only for new or worse flags.</p></div>"""
    m = EmailMessage()
    m["Subject"] = subject
    m["From"] = f"Wormzy Cheat Watch <{EMAIL}>"
    m["To"] = EMAIL
    m.set_content("\n".join(text))
    m.add_alternative(body, subtype="html")
    return m


def plan(found, old, now):
    """Decide what to write and what to email. Returns (writes {uid: fields}, email items [(uid, flag)])."""
    writes, items = {}, []
    for u, f in found.items():
        o = old.get(u) or {}
        w = dict(f, at=now)
        if not o:
            w["first"] = now
        ok = bool(o.get("ok"))
        if ok and (f["sb"] >= int(o.get("okSb") or 0) + 10 or f["clk"] > int(o.get("okClk") or 0)):
            ok = False      # Kevin said "looks fine" but it got a lot worse: show it again
            w["ok"] = False
        if not ok and not f["hid"] and f["lvl"] > int(o.get("mail") or 0):
            items.append((u, f))
        writes[u] = w
    items.sort(key=lambda x: (-x[1]["lvl"], -x[1]["sb"]))
    return writes, items


def main():
    global BASE
    emu = os.environ.get("CHEAT_WATCH_EMULATOR")  # local testing only, e.g. 127.0.0.1:8080
    if emu:
        import requests
        BASE = f"http://{emu}/v1/projects/demo-wg/databases/(default)/documents"
        s = requests.Session()
        s.headers["Authorization"] = "Bearer owner"
        return run(s)
    if not os.environ.get("FIREBASE_GUARD_KEY"):
        print("Not set up yet: secret FIREBASE_GUARD_KEY is missing.")
        return 0
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account
    info = json.loads(os.environ["FIREBASE_GUARD_KEY"])
    s = AuthorizedSession(service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/datastore"]))
    return run(s)


def delete(s, path):
    r = s.delete(f"{BASE}/{path}")
    if r.status_code not in (200, 404):
        r.raise_for_status()


def run(s):
    now = int(time.time() * 1000)
    pilots, stats, old = load(s, now)
    found = score(pilots, stats, now)
    fill_names(s, [u for u, f in found.items() if not f["inArena"]], found)
    writes, items = plan(found, old, now)
    reds = sum(1 for f in found.values() if f["lvl"] >= 2)
    print(f"Read {len(pilots)} arena pilots, {len(stats)} players' stats. Flagged {len(found)} ({reds} very likely), {len(items)} new for email.")

    password = (os.environ.get("GMAIL_APP_PASSWORD") or "").replace(" ", "")
    mailed = False
    if items and password:
        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
                smtp.login(EMAIL, password)
                smtp.send_message(build_email(items))
            mailed = True
            print("Email sent.")
        except Exception as e:
            print("Email failed:", type(e).__name__)
    elif items:
        print("Not emailed: secret GMAIL_APP_PASSWORD is missing (the list is still on the moderation page).")
    if mailed:
        for u, f in items:
            writes[u]["mail"] = f["lvl"]
    for u, w in writes.items():
        patch(s, f"cheat_flags/{u}", w)
    # no longer suspicious (e.g. after the Dec 17 recalibration): take them off the list, unless Kevin hid them or marked them
    stale = [u for u, o in old.items() if u not in found and not o.get("hid") and not o.get("ok")]
    for u in stale:
        delete(s, f"cheat_flags/{u}")
    if stale:
        print(f"Cleared {len(stale)} old flag(s) that no longer look suspicious.")
    patch(s, "cheat_flags/_pace", dict(pace(stats, now), at=now))
    patch(s, "cheat_flags/_run", {"ran": now, "pilots": len(pilots), "players": len(stats), "flagged": len(found), "reds": reds})
    return 0


if __name__ == "__main__":
    sys.exit(main())
