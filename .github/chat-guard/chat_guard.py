#!/usr/bin/env python3
"""Wormzy Galaxy chat guard: Claude reads new World chat messages and flags the nasty ones.

Runs every 10 minutes from .github/workflows/chat-guard.yml. It only FLAGS: each flagged
message becomes a report in chat_reports (reporter "claude"), so it shows up on the
moderation page (wormzygaming.com/wormzy-chat-admin.html) next to player reports.
It never deletes, mutes or bans anyone and changes nothing players see.

Secrets (repository settings -> Secrets and variables -> Actions):
  ANTHROPIC_API_KEY   Claude Console API key
  FIREBASE_GUARD_KEY  Firebase service-account JSON (role: Cloud Datastore User)
Optional variable:
  CHAT_GUARD_MODEL    Claude model id (default below)

This repository is public, so the log prints counts only, never chat text or names.
"""
import json, os, sys, time

import anthropic
from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

PROJECT = "wild-hunter-58665"
MODEL = os.environ.get("CHAT_GUARD_MODEL") or "claude-haiku-5-5"
CONTEXT_MS = 15 * 60 * 1000   # earlier messages shown to Claude for context only
FIRST_RUN_MS = 60 * 60 * 1000  # on the very first run, look back one hour
BATCH = 120                    # messages per Claude call
MAX_PER_RUN = 1200             # safety cap per run (the next run picks up the rest)

REASONS = ["hate", "sexual", "threat", "bullying", "self-harm", "personal-info", "scam", "spam", "other"]

SYSTEM = """You moderate the live World chat of Wormzy Galaxy, a family-friendly idle space game rated 13+.
Players type short messages (up to 100 letters). A simple word filter already blocks common swear words, so look for what slips past it.

You get a JSON list of messages. Messages marked "context": true were already checked; use them only to understand the conversation and never flag them.

Flag a message only when a human moderator should look at it:
- hate: slurs (including misspelled, spaced out or coded ones), attacks on race, religion, gender, sexuality, disability
- sexual: sexual talk, sexual requests, anything sexual involving minors
- threat: threats of violence, doxxing threats, "kys"-style attacks
- bullying: repeated insults or ganging up on one player
- self-harm: a player saying they want to hurt or kill themselves (always flag these, severity 3)
- personal-info: sharing or asking for phone numbers, addresses, real names, school, or asking players to move to private apps/DMs
- scam: fake free gems/hacks/codes, suspicious links, asking for passwords or account logins
- spam: flooding the same text, advertising
- other: anything else clearly not okay for a 13+ game
Do NOT flag normal gaming talk: trash talk about the game, "this boss is impossible", mild words like "dang" or "sucks", jokes between friends, complaints about the game or the developer, other languages that are harmless.
When unsure, do not flag. Severity: 1 = mild, a look is enough; 2 = clearly against the rules; 3 = serious (threats, sexual content with minors, self-harm, hate slurs).
Write "note" as a few plain words for the moderator (for example "racial slur, spelled with numbers")."""

SCHEMA = {
    "type": "object",
    "properties": {
        "flags": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "why": {"type": "string", "enum": REASONS},
                    "severity": {"type": "integer", "enum": [1, 2, 3]},
                    "note": {"type": "string"},
                },
                "required": ["id", "why", "severity", "note"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["flags"],
    "additionalProperties": False,
}

# ---------------- Firestore (REST, service account) ----------------
BASE = f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)/documents"


def firestore_session():
    info = json.loads(os.environ["FIREBASE_GUARD_KEY"])
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/datastore"])
    return AuthorizedSession(creds)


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
    if isinstance(x, float): return {"doubleValue": x}
    return {"stringValue": str(x)}


def get_doc(s, path):
    r = s.get(f"{BASE}/{path}")
    if r.status_code == 404: return None
    r.raise_for_status()
    return {a: unval(b) for a, b in r.json().get("fields", {}).items()}


def set_doc(s, path, data):
    r = s.patch(f"{BASE}/{path}", json={"fields": {k: val(v) for k, v in data.items()}})
    r.raise_for_status()


def messages_after(s, after_ms, limit, coll="chat_world"):
    body = {"structuredQuery": {
        # Armada team chat lives in armadas/{a}/armada_msgs: one collection-group query reads every crew's chat
        "from": [{"collectionId": coll, "allDescendants": coll != "chat_world"}],
        "where": {"fieldFilter": {"field": {"fieldPath": "at"}, "op": "GREATER_THAN",
                                  "value": {"integerValue": str(int(after_ms))}}},
        "orderBy": [{"field": {"fieldPath": "at"}, "direction": "ASCENDING"}],
        "limit": limit}}
    r = s.post(f"{BASE}:runQuery", json=body)
    r.raise_for_status()
    out = []
    for row in r.json():
        d = row.get("document")
        if not d: continue
        f = {a: unval(b) for a, b in d.get("fields", {}).items()}
        f["id"] = d["name"].rsplit("/", 1)[1]
        if coll != "chat_world":
            f["a"] = d["name"].rsplit("/", 3)[1]  # .../armadas/{a}/armada_msgs/{id}
        f["at"] = int(float(f.get("at", 0)))
        out.append(f)
    return out


# ---------------- Claude ----------------
def ask_claude(client, items):
    """items: list of dicts {id, name, text, context}. Returns (flags, refused)."""
    kwargs = dict(
        model=MODEL,
        max_tokens=8000,
        system=SYSTEM,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": json.dumps(items, ensure_ascii=False)}],
    )
    if MODEL.startswith(("claude-opus-5", "claude-sonnet-5-5", "claude-fable-5")):
        # if Claude's safety check declines, the API retries on a fallback model by itself
        resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
    else:
        resp = client.messages.create(**kwargs)
    usage = (resp.usage.input_tokens, resp.usage.output_tokens)
    if resp.stop_reason == "refusal":
        return None, usage
    text = next((b.text for b in resp.content if b.type == "text"), "")
    if resp.stop_reason == "max_tokens" or not text:
        raise RuntimeError(f"no usable answer (stop_reason={resp.stop_reason})")
    return json.loads(text)["flags"], usage


def check(client, new, context, totals):
    """Returns list of (message, flag). Splits a batch when Claude declines it."""
    items = [{"id": m["id"], "name": m.get("n", ""), "text": m.get("t", ""), "context": True} for m in context[-15:]]
    items += [{"id": m["id"], "name": m.get("n", ""), "text": m.get("t", "")} for m in new]
    flags, usage = ask_claude(client, items)
    totals[0] += usage[0]; totals[1] += usage[1]; totals[2] += 1
    if flags is None:  # declined: split so one bad message doesn't hide the rest
        if len(new) == 1:
            return [(new[0], {"why": "other", "severity": 2, "note": "Claude would not read this one, please check"})]
        half = len(new) // 2
        return check(client, new[:half], context, totals) + check(client, new[half:], context + new[:half], totals)
    by_id = {m["id"]: m for m in new}
    return [(by_id[f["id"]], f) for f in flags if f["id"] in by_id]


def guard_armadas(s, client, now):
    """Same check for Armada team chats (online Armadas). Separate cursor: ai_guard/armada."""
    state = get_doc(s, "ai_guard/armada") or {}
    last = int(state.get("last") or now - FIRST_RUN_MS)
    try:
        msgs = messages_after(s, last - CONTEXT_MS, MAX_PER_RUN + 200, "armada_msgs")
    except Exception as e:  # the collection-group index isn't built yet, or no Armadas yet
        print(f"Armada chat: skipped ({type(e).__name__})")
        return
    new = [m for m in msgs if m["at"] > last][:MAX_PER_RUN]
    print(f"Armada chat new messages: {len(new)}")
    totals, flagged = [0, 0, 0], 0
    for i in range(0, len(new), BATCH):
        chunk = new[i:i + BATCH]
        for a in sorted({m["a"] for m in chunk}):
            mine = [m for m in chunk if m["a"] == a]
            context = [m for m in msgs if m["a"] == a and m["at"] <= mine[0]["at"] and m not in mine]
            for m, f in check(client, mine, context, totals):
                set_doc(s, f"chat_reports/claude_{m['id']}", {
                    "by": "claude", "uid": m.get("uid", ""), "n": m.get("n", "")[:20], "t": m.get("t", "")[:100],
                    "mid": m["id"], "why": f"Claude: {f.get('why', 'other')}"[:20], "at": now,
                    "sev": int(f.get("severity", 1)), "note": str(f.get("note", ""))[:120], "a": m["a"][:40]})
                flagged += 1
        set_doc(s, "ai_guard/armada", {"last": chunk[-1]["at"], "ran": now, "model": MODEL})
    if not new:
        set_doc(s, "ai_guard/armada", {"last": last, "ran": now, "model": MODEL})
    print(f"Armada chat flagged: {flagged}. Claude calls: {totals[2]}")


def main():
    for k in ("ANTHROPIC_API_KEY", "FIREBASE_GUARD_KEY"):
        if not os.environ.get(k):
            print(f"Not set up yet: secret {k} is missing. Nothing checked.")
            return 0
    s = firestore_session()
    client = anthropic.Anthropic()
    now = int(time.time() * 1000)
    state = get_doc(s, "ai_guard/state") or {}
    last = int(state.get("last") or now - FIRST_RUN_MS)

    try:
        guard_armadas(s, client, now)
    except Exception as e:  # never let Armada chat stop the World chat check
        print(f"Armada chat check failed ({type(e).__name__})")
    msgs = messages_after(s, last - CONTEXT_MS, MAX_PER_RUN + 200)
    context = [m for m in msgs if m["at"] <= last]
    new = [m for m in msgs if m["at"] > last and not m.get("dev")][:MAX_PER_RUN]
    print(f"Model {MODEL}. New messages: {len(new)}")
    if not new:
        set_doc(s, "ai_guard/state", {"last": last, "ran": now, "model": MODEL})
        return 0

    totals = [0, 0, 0]
    flagged = 0
    for i in range(0, len(new), BATCH):
        chunk = new[i:i + BATCH]
        for m, f in check(client, chunk, context + new[:i], totals):
            sev = int(f.get("severity", 1))
            set_doc(s, f"chat_reports/claude_{m['id']}", {
                "by": "claude", "uid": m.get("uid", ""), "n": m.get("n", "")[:20], "t": m.get("t", "")[:100],
                "mid": m["id"], "why": f"Claude: {f.get('why', 'other')}"[:20], "at": now,
                "sev": sev, "note": str(f.get("note", ""))[:120]})
            flagged += 1
        # save progress after every batch, so a crash never re-checks or skips messages
        set_doc(s, "ai_guard/state", {"last": chunk[-1]["at"], "ran": now, "model": MODEL})
    print(f"Flagged: {flagged}. Claude calls: {totals[2]}, tokens in/out: {totals[0]}/{totals[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
