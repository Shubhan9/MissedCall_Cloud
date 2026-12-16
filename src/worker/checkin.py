"""Daily check-in for people who live alone: one free missed call a day says "I am OK".

Idea from Japan Post's "Mimamori" watch service (an automated daily call to older people living
alone, with family told when nobody answers), rebuilt for a keypad phone: the person gives one
missed call each day, which costs them nothing. If no call or OK arrives by their chosen time,
their trusted contacts (SAFE ADD) get one SMS asking them to call. If the person checks in later,
the contacts are told they are OK.

Commands (SMS):
  CHECKIN ON [time]   start, e.g. CHECKIN ON, CHECKIN ON 8PM, CHECKIN ON 1730 (default 8 PM, IST)
  CHECKIN OFF         stop
  CHECKIN             status
  OK / CHECKIN OK     check in by SMS (a single missed call does the same)

The scheduled sweep (every 15 minutes, with the alert poller) raises missed check-ins.
Browser sessions get the same replies, but the sweep never texts real numbers for them.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import safety
import shared

IST = timezone(timedelta(hours=5, minutes=30))
INDEX_KEY = {"PK": "CHECKIN#ALL", "SK": "LIST"}
DEFAULT_DUE = 20 * 60  # 8 PM IST
MAX_USERS = 500
OK_WORDS = {"OK", "OKAY", "THEEK", "THIK", "THEEK HAI", "THIK HAI", "BARA", "BARA AAHE", "ठीक", "ठीक है", "बरा", "बरा आहे"}


def _today(now: float) -> str:
    return datetime.fromtimestamp(now, IST).strftime("%Y-%m-%d")


def _minutes(now: float) -> int:
    t = datetime.fromtimestamp(now, IST)
    return t.hour * 60 + t.minute


def clock(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}{':%02d' % m if m else ''} {suffix}"


def parse_time(text: str) -> int | None:
    """'8PM', '8 PM', '20', '2000', '1730', '17:30', '7:30PM' -> minutes after midnight."""
    t = text.upper().replace(" ", "").replace(".", ":")
    m = re.fullmatch(r"(\d{1,2})(?::?(\d{2}))?(AM|PM)?", t)
    if not m:
        return None
    hour, minute, half = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "PM" else 0)
    if hour > 23 or minute > 59:
        return None
    return hour * 60 + minute


class Doc(dict):
    """The whole list, plus the version it was read at (for a safe write)."""
    ver = 0


def _load(table: Any) -> dict[str, dict[str, Any]]:
    item, ver = shared.read(table, INDEX_KEY)
    try:
        doc = Doc(json.loads(item.get("data") or "{}"))
    except ValueError:
        doc = Doc()
    doc.ver = ver
    return doc


def _save(table: Any, users: dict[str, dict[str, Any]]) -> None:
    if len(users) > MAX_USERS:
        ver = users.ver
        users = Doc(sorted(users.items(), key=lambda kv: kv[1].get("since", 0))[-MAX_USERS:])
        users.ver = ver
    shared.write(table, INDEX_KEY, {"data": json.dumps(users, separators=(",", ":"))}, getattr(users, "ver", 0))


def is_command(command: str) -> bool:
    return command == "CHECKIN" or command.startswith("CHECKIN ") or command in {"CHECK IN", "CHECK-IN"}


def _sender(phone: str) -> str:
    return "A MissedCall Cloud user" if phone.endswith("0000000000") else f"+{phone[1:]}"


def _mark_ok(table: Any, users: dict[str, Any], key: str, phone: str, now: float) -> dict[str, Any]:
    entry = users[key]
    today = _today(now)
    was_alerted = entry.get("alerted") == today
    entry["ok"] = today
    _save(table, users)
    contacts = safety.load_contacts(table, key)
    fanout = [(c, f"Update: {_sender(phone)} checked in and says they are OK. Thank you for checking.")
              for c in contacts] if was_alerted else []
    reply = (f"Thank you, checked in for today. Your {len(contacts)} contact{'s were' if len(contacts) != 1 else ' was'} told you are OK."
             if was_alerted else
             f"Thank you, checked in for today. Next check-in: tomorrow before {clock(entry.get('due', DEFAULT_DUE))}.")
    return {"intent": "CHECKIN_OK", "reply": reply, "fanout": fanout, "fanout_kind": "CHECKIN"}


def mark_missed_call(table: Any, phone: str, *, now: float | None = None) -> dict[str, Any] | None:
    return shared.retry(lambda: _mark_missed_call(table, phone, now=now))


def _mark_missed_call(table: Any, phone: str, *, now: float | None = None) -> dict[str, Any] | None:
    """A single missed call from someone with check-in on counts as today's check-in."""
    now = now or time.time()
    users = _load(table)
    key = safety.owner_key(phone, None)
    if key not in users:
        return None
    return _mark_ok(table, users, key, phone, now)


def handle(table: Any, phone: str, command: str, *, session: str | None = None,
           now: float | None = None) -> dict[str, Any] | None:
    return shared.retry(lambda: _handle(table, phone, command, session=session, now=now))


def _handle(table: Any, phone: str, command: str, *, session: str | None = None,
            now: float | None = None) -> dict[str, Any] | None:
    now = now or time.time()
    key = safety.owner_key(phone, session)
    if command in OK_WORDS or command == "CHECKIN OK":
        users = _load(table)
        if key not in users:
            return None if command in OK_WORDS else {
                "intent": "CHECKIN", "reply": "Daily check-in is off. Send CHECKIN ON to start it."}
        return _mark_ok(table, users, key, phone, now)
    if not is_command(command):
        return None

    parts = command.replace("CHECK IN", "CHECKIN").replace("CHECK-IN", "CHECKIN").split()
    action = parts[1] if len(parts) > 1 else ""
    users = _load(table)
    if action == "ON":
        due = parse_time("".join(parts[2:])) if len(parts) > 2 else DEFAULT_DUE
        if due is None:
            return {"intent": "CHECKIN", "reply": "Send a time like CHECKIN ON 8PM or CHECKIN ON 1730 (India time)."}
        contacts = safety.load_contacts(table, key)
        if not contacts:
            return {"intent": "CHECKIN",
                    "reply": "First save a family number: SAFE ADD 98xxxxxxxx. Then send CHECKIN ON, so they are told if you miss a day."}
        # Turned on after today's time: today counts as done, so nobody is alarmed tonight.
        users[key] = {"due": due, "since": int(now), "ok": _today(now) if _minutes(now) >= due else "", "alerted": "",
                      "phone": phone, "web": bool(session)}
        _save(table, users)
        return {"intent": "CHECKIN",
                "reply": (f"Daily check-in on. Give 1 missed call (free) every day before {clock(due)}. "
                          f"If you don't, your {len(contacts)} contact{'s get' if len(contacts) != 1 else ' gets'} an SMS. CHECKIN OFF stops it")}
    if action == "OFF":
        if users.pop(key, None) is not None:
            _save(table, users)
        return {"intent": "CHECKIN", "reply": "Daily check-in stopped. Your contacts will not be messaged. CHECKIN ON starts it again."}
    entry = users.get(key)
    if not entry:
        return {"intent": "CHECKIN",
                "reply": "Daily check-in: give 1 free missed call a day; if you miss one, your family gets an SMS. Start: SAFE ADD 98xxxxxxxx, then CHECKIN ON"}
    done = entry.get("ok") == _today(now)
    return {"intent": "CHECKIN",
            "reply": (f"Check-in is on, due daily before {clock(entry['due'])}. Today: "
                      f"{'done, thank you' if done else 'not yet, give 1 missed call or send OK'}. CHECKIN OFF stops it")}


def sweep(table: Any, *, now: float | None = None) -> list[dict[str, Any]]:
    return shared.retry(lambda: _sweep(table, now=now))


def _sweep(table: Any, *, now: float | None = None) -> list[dict[str, Any]]:
    """Find everyone past their check-in time today with no check-in, once per day.

    Returns jobs {"phone", "real", "result"}: the caller sends result["reply"] to phone and
    result["fanout"] to the contacts (only for real phones), and records a trace.
    """
    now = now or time.time()
    today, minute = _today(now), _minutes(now)
    users = _load(table)
    jobs, changed = [], False
    for key, entry in users.items():
        if entry.get("ok") == today or entry.get("alerted") == today or minute < int(entry.get("due", DEFAULT_DUE)):
            continue
        phone = entry.get("phone") or key.split("#")[0]
        contacts = safety.load_contacts(table, key)
        entry["alerted"] = today
        changed = True
        due = clock(entry.get("due", DEFAULT_DUE))
        alert = (f"Check-in missed: {_sender(phone)} has not given their daily missed call (due {due}). "
                 "Please call them. If no answer and you are worried, dial 112.")
        jobs.append({"phone": phone, "real": not entry.get("web"),
                     "result": {"intent": "CHECKIN_MISSED", "fanout": [(c, alert) for c in contacts],
                                "fanout_kind": "CHECKIN",
                                "reply": (f"You missed today's check-in ({due}), so your {len(contacts)} contact"
                                          f"{'s were' if len(contacts) != 1 else ' was'} told. If you are fine, send OK "
                                          "or give 1 missed call.")}})
    if changed:
        _save(table, users)
    return jobs


def active_count(table: Any) -> int:
    return len(_load(table))
