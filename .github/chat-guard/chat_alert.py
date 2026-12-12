#!/usr/bin/env python3
"""Wormzy Galaxy chat alert: emails Kevin when World chat needs a moderator.

Runs right after chat_guard.py (same workflow, every 10 minutes). It reads new reports in
chat_reports and, if any need a look, sends ONE email listing them with a link to the
moderation page. It never mutes, bans or deletes anything: Kevin decides.

What gets emailed:
  - every report from a player
  - Claude's flags with severity 2 or 3 (severity 1 stays on the moderation page only)
At most one email every 30 minutes, so a busy chat doesn't flood the inbox. Anything new in
between is held for the next email. Severity 3 (threats, self-harm, slurs...) is sent at once.

Secrets (repository settings -> Secrets and variables -> Actions):
  FIREBASE_GUARD_KEY   Firebase service-account JSON (already used by the chat guard)
  GMAIL_APP_PASSWORD   16-letter Google app password for the alert Gmail account
Optional variable:
  ALERT_EMAIL          Gmail account that sends and receives the alerts (default below)

This repository is public, so the log prints counts only, never chat text or names.
"""
import html, json, os, smtplib, sys, time
from email.message import EmailMessage

from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

PROJECT = "wild-hunter-58665"
EMAIL = os.environ.get("ALERT_EMAIL") or "wormzygaming@gmail.com"
ADMIN_URL = "https://wormzygaming.com/wormzy-chat-admin.html"
GAP_MS = 30 * 60 * 1000          # at most one email per 30 minutes (severity 3 skips the wait)
FIRST_LOOK_MS = 24 * 3600 * 1000  # first run (or after a long gap): look back one day at most
OVERLAP_MS = 5 * 60 * 1000        # re-read a little before the cursor so late reports are not missed
MAX_LIST = 40                     # reports listed in one email (the rest: "and N more")

BASE = f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)/documents"
NAMES = {"hate": "hate", "sexual": "sexual", "threat": "threat", "bullying": "bullying",
         "self-harm": "SELF-HARM", "personal-info": "personal info", "scam": "scam", "spam": "spam"}


def unval(v):
    k, x = next(iter(v.items()))
    if k == "integerValue": return int(x)
    if k == "doubleValue": return float(x)
    if k == "mapValue": return {a: unval(b) for a, b in x.get("fields", {}).items()}
    if k == "nullValue": return None
    return x


def val(x):
    if isinstance(x, bool): return {"booleanValue": x}
    if isinstance(x, int): return {"integerValue": str(x)}
    return {"stringValue": str(x)}


def get_doc(s, path):
    r = s.get(f"{BASE}/{path}")
    if r.status_code == 404: return None
    r.raise_for_status()
    return {a: unval(b) for a, b in r.json().get("fields", {}).items()}


def set_doc(s, path, data):
    r = s.patch(f"{BASE}/{path}", json={"fields": {k: val(v) for k, v in data.items()}})
    r.raise_for_status()


def reports_after(s, after_ms):
    body = {"structuredQuery": {
        "from": [{"collectionId": "chat_reports"}],
        "where": {"fieldFilter": {"field": {"fieldPath": "at"}, "op": "GREATER_THAN",
                                  "value": {"integerValue": str(int(after_ms))}}},
        "orderBy": [{"field": {"fieldPath": "at"}, "direction": "ASCENDING"}],
        "limit": 1000}}
    r = s.post(f"{BASE}:runQuery", json=body)
    r.raise_for_status()
    out = []
    for row in r.json():
        d = row.get("document")
        if not d: continue
        f = {a: unval(b) for a, b in d.get("fields", {}).items()}
        f["id"] = d["name"].rsplit("/", 1)[1]
        f["at"] = int(float(f.get("at", 0)))
        out.append(f)
    return out


def worth_emailing(r):
    if r.get("by") == "claude":
        return int(r.get("sev", 1)) >= 2
    return True  # every player report


def is_urgent(r):
    return r.get("by") == "claude" and int(r.get("sev", 1)) >= 3


def describe(r):
    if r.get("by") == "claude":
        why = str(r.get("why", "")).replace("Claude: ", "")
        sev = int(r.get("sev", 1))
        label = ("URGENT - " if sev >= 3 else "") + "Claude flagged: " + NAMES.get(why, why)
        note = str(r.get("note", ""))
    else:
        label = "Player report: " + str(r.get("why", "") or "no reason given")
        note = ""
    return label, note


def build_email(items, since_ms):
    # group by the player who wrote the message, most reports first
    players = {}
    for r in items:
        players.setdefault(r.get("uid", "?"), []).append(r)
    order = sorted(players.values(), key=lambda rs: (-max(int(x.get("sev", 1)) for x in rs), -len(rs)))
    urgent = any(is_urgent(r) for r in items)
    n_players = len(players)
    subject = ("URGENT: " if urgent else "") + \
        f"Wormzy chat: {len(items)} report{'s' if len(items) != 1 else ''} to check" + \
        f" ({n_players} player{'s' if n_players != 1 else ''})"

    text = [f"Wormzy Galaxy World chat has {len(items)} new report(s) to look at.", "",
            f"Open the moderation page: {ADMIN_URL}", ""]
    rows = []
    shown = 0
    for rs in order:
        name = rs[0].get("n", "") or "(no name)"
        reporters = {x.get("by") for x in rs if x.get("by") != "claude"}
        extra = f"  ({len(reporters)} different players reported them)" if len(reporters) >= 2 else ""
        if len(reporters) >= 3:
            extra += "  - auto-muted for 24h until you decide"
        text.append(f"Player: {name}{extra}")
        rows.append(f'<tr><td colspan="2" style="padding:12px 0 4px;font-weight:bold;font-size:16px">'
                    f'{html.escape(name)}<span style="font-weight:normal;color:#a33">{html.escape(extra)}</span></td></tr>')
        seen_msgs = set()
        for r in rs:
            if shown >= MAX_LIST: break
            label, note = describe(r)
            msg = str(r.get("t", ""))
            key = (r.get("mid"), label)
            if key in seen_msgs: continue
            seen_msgs.add(key)
            shown += 1
            text.append(f'  - {label}: "{msg}"' + (f"  ({note})" if note else ""))
            color = "#c00" if is_urgent(r) else "#555"
            rows.append(f'<tr><td style="padding:2px 10px 2px 0;color:{color};white-space:nowrap;vertical-align:top">'
                        f'{html.escape(label)}</td><td style="padding:2px 0">&ldquo;{html.escape(msg)}&rdquo;'
                        + (f'<br><span style="color:#777;font-size:13px">{html.escape(note)}</span>' if note else "")
                        + '</td></tr>')
        text.append("")
    if len(items) > shown:
        more = len(items) - shown
        text.append(f"...and {more} more on the moderation page.")
        rows.append(f'<tr><td colspan="2" style="padding-top:10px">...and {more} more on the moderation page.</td></tr>')
    text += ["Nothing has been banned. You decide on the moderation page (dismiss, mute or ban).",
             "You get at most one of these emails every 30 minutes (urgent ones come right away)."]

    body_html = f"""<div style="font-family:Arial,sans-serif;font-size:15px;color:#222;max-width:640px">
<p>Wormzy Galaxy World chat has <b>{len(items)}</b> new report(s) to look at.</p>
<p><a href="{ADMIN_URL}" style="display:inline-block;background:#6b3fd4;color:#fff;padding:12px 20px;border-radius:8px;text-decoration:none;font-weight:bold">Open the moderation page</a></p>
<table style="border-collapse:collapse;width:100%">{''.join(rows)}</table>
<p style="color:#666;font-size:13px;margin-top:18px">Nothing has been banned. You decide on the moderation page (dismiss, mute or ban).<br>
You get at most one of these emails every 30 minutes (urgent ones come right away).</p></div>"""

    m = EmailMessage()
    m["Subject"] = subject
    m["From"] = f"Wormzy Chat Alerts <{EMAIL}>"
    m["To"] = EMAIL
    m.set_content("\n".join(text))
    m.add_alternative(body_html, subtype="html")
    return m


def main():
    if not os.environ.get("FIREBASE_GUARD_KEY"):
        print("Not set up yet: secret FIREBASE_GUARD_KEY is missing.")
        return 0
    password = (os.environ.get("GMAIL_APP_PASSWORD") or "").replace(" ", "")
    if not password:
        print("Not set up yet: secret GMAIL_APP_PASSWORD is missing. No email sent.")
        return 0

    info = json.loads(os.environ["FIREBASE_GUARD_KEY"])
    s = AuthorizedSession(service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/datastore"]))
    now = int(time.time() * 1000)
    state = get_doc(s, "ai_guard/alert") or {}
    last = max(int(state.get("last") or 0), now - FIRST_LOOK_MS)
    sent = int(state.get("sent") or 0)
    done = set(filter(None, str(state.get("done") or "").split(",")))

    reports = reports_after(s, last - OVERLAP_MS)
    fresh = [r for r in reports if r["id"] not in done and r["at"] > last - OVERLAP_MS]
    items = [r for r in fresh if worth_emailing(r)]
    newest = max([last] + [r["at"] for r in reports])
    # remember ids inside the overlap window so they are never emailed twice
    keep = [r["id"] for r in reports if r["at"] > newest - OVERLAP_MS - 60000]

    print(f"New reports: {len(fresh)}, worth an email: {len(items)}")
    if not items:
        set_doc(s, "ai_guard/alert", {"last": newest, "sent": sent, "ran": now,
                                      "done": ",".join(sorted(set(keep) | (done & {r['id'] for r in reports})))})
        return 0

    if now - sent < GAP_MS and not any(is_urgent(r) for r in items):
        # hold them for the next email; don't move the cursor past them
        print("Held for the next email (one email per 30 minutes).")
        set_doc(s, "ai_guard/alert", {"last": last, "sent": sent, "ran": now, "done": ",".join(sorted(done))})
        return 0

    msg = build_email(items, last)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(EMAIL, password)
        smtp.send_message(msg)
    print(f"Email sent ({len(items)} reports).")
    all_done = {r["id"] for r in items} | done
    set_doc(s, "ai_guard/alert", {"last": newest, "sent": now, "ran": now,
                                  "done": ",".join(sorted(set(keep) | (all_done & {r['id'] for r in reports})))})
    return 0


if __name__ == "__main__":
    sys.exit(main())
