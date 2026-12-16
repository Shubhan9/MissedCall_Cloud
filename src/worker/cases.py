"""Deadline watch: tell us when you applied, and we SMS you the day the legal deadline passes.

Government deadlines only help if someone counts the days. Most applicants never learn that a
certificate has a legal time limit (Maharashtra Right to Public Services Act 2015) or that an RTI
reply is due in 30 days (RTI Act 2005, section 7(1)), so a late office faces no pressure.

  APPLIED UTPANNA            applied today for an income certificate
  APPLIED JAAT 02-12         applied on 2 Dec for a caste certificate
  APPLIED RTI 01-12-2026     filed an RTI on 1 Dec
  APPLIED RTI URGENT         RTI about life or liberty: 48 hours (section 7(1) proviso)
  GOT UTPANNA / GOT RTI      received it: stop watching
  CASES                      list what is being watched

If the date has already passed, the reply says so at once with what to do. Otherwise the scheduled
sweep sends one SMS on the first day after the deadline. Deadlines and officers come from
certificates.json (checked against Aaple Sarkar service pages). No fees are stated anywhere.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import safety
import shared

IST = timezone(timedelta(hours=5, minutes=30))
INDEX_KEY = {"PK": "CASES#ALL", "SK": "LIST"}
MAX_CASES_PER_USER = 5
MAX_USERS = 500
REMIND_FROM_MINUTE = 9 * 60  # late reminders go out from 9 AM IST

# id -> (short name, legal days, deciding officer, first appeal to). Matches certificates.json replies.
SERVICES: dict[str, tuple[str, int, str, str]] = {
    "income": ("Income certificate", 15, "Nayab Tahsildar", "Tahsildar"),
    "domicile": ("Domicile certificate", 15, "Tahsildar", "SDO"),
    "caste": ("Caste certificate", 45, "SDO", ""),
    "ncl": ("Non-creamy layer cert", 21, "SDO", "Addl Collector"),
    "senior": ("Senior citizen cert", 7, "Tahsildar", "SDO"),
    "birth": ("Birth certificate", 5, "Gram Sevak", "Asst BDO"),
    "rti": ("RTI reply", 30, "PIO", "First Appellate Authority"),
    "rti_urgent": ("Urgent RTI (life/liberty)", 2, "PIO", "First Appellate Authority"),
}
RTI_WORDS = {"RTI", "MAHITI", "MAHITI ADHIKAR", "SUCHNA", "SOOCHNA", "माहिती", "माहिती अधिकार", "सूचना", "सूचना का अधिकार"}
APPLY_WORDS = ("APPLIED", "APPLY KIYA", "ARJ KELA", "ARJI DI", "ARJ", "ARJI", "अर्ज केला", "अर्ज किया", "अर्ज")
GOT_WORDS = ("GOT", "MILA", "MILALA", "MILALE", "मिळाला", "मिळाले", "मिला")
DATE_RE = re.compile(r"(\d{1,2})[-/.](\d{1,2})(?:[-/.](\d{2,4}))?")


def _aliases() -> dict[str, str]:
    data = json.loads((Path(__file__).with_name("certificates.json")).read_text(encoding="utf-8"))
    out = {}
    for svc in data["services"]:
        if svc["id"] in SERVICES:
            for word in svc.get("aliases", []):
                out[word.upper()] = svc["id"]
    return out


ALIASES = _aliases()
FILLER = {"DAKHLA", "DAKHALA", "CERTIFICATE", "CERT", "PRAMANPATRA", "दाखला", "प्रमाणपत्र", "FOR", "KA", "CHA", "CHE"}


def _today(now: float) -> date:
    return datetime.fromtimestamp(now, IST).date()


def _fmt(d: date) -> str:
    return d.strftime("%d %b").lstrip("0")


class Doc(dict):
    """The whole list, plus the version it was read at (for a safe write)."""
    ver = 0


def _load(table: Any) -> dict[str, list[dict[str, Any]]]:
    item, ver = shared.read(table, INDEX_KEY)
    try:
        doc = Doc(json.loads(item.get("data") or "{}"))
    except ValueError:
        doc = Doc()
    doc.ver = ver
    return doc


def _save(table: Any, users: dict[str, list[dict[str, Any]]]) -> None:
    ver = getattr(users, "ver", 0)
    users = Doc({k: v for k, v in users.items() if v})
    if len(users) > MAX_USERS:
        users = Doc(sorted(users.items(), key=lambda kv: max(c["added"] for c in kv[1]))[-MAX_USERS:])
    users.ver = ver
    shared.write(table, INDEX_KEY, {"data": json.dumps(users, separators=(",", ":"))}, getattr(users, "ver", 0))


def _parse_date(text: str, today: date) -> date | None | str:
    """Returns a date, None when no date was given, or 'BAD' when the date is unusable."""
    m = DATE_RE.search(text)
    if not m:
        return None
    d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
    year = (int(y) + 2000 if len(y) == 2 else int(y)) if y else today.year
    try:
        when = date(year, mo, d)
    except ValueError:
        return "BAD"
    if not y and when > today:
        when = date(year - 1, mo, d)
    if when > today or (today - when).days > 365:
        return "BAD"
    return when


def _service(words: list[str]) -> str | None:
    words = [w for w in words if w not in FILLER and not DATE_RE.fullmatch(w)]
    text = " ".join(words)
    if any(w in RTI_WORDS for w in words) or text in RTI_WORDS:
        urgent = any(w in {"URGENT", "LIFE", "JEEVAN", "48", "48HR", "48HRS"} for w in words)
        return "rti_urgent" if urgent else "rti"
    for w in words:
        if w in ALIASES:
            return ALIASES[w]
    return ALIASES.get(text)


def _strip_prefix(command: str, prefixes: tuple[str, ...]) -> str | None:
    for p in prefixes:
        if command == p or command.startswith(p + " "):
            return command[len(p):].strip()
    return None


def late_message(case: dict[str, Any]) -> str:
    name, days, officer, appeal = SERVICES[case["svc"]]
    due = date.fromisoformat(case["due"])
    if case["svc"].startswith("rti"):
        return (f"LATE: {name} was due {_fmt(due)}; no reply = refusal (s7(2)). First Appeal to the "
                f"senior officer there in 30 days (s19(1)). Got it: GOT RTI")
    word = case.get("word") or "it"
    step = (f"Appeal to {appeal} with your application number." if appeal
            else f"Ask the {officer} office for a decision, citing the RTS Act time limit.")
    return f"LATE: {name} was due {_fmt(due)} ({days} days by law, RTS Act). {step} Got it? GOT {word}"


def handle(table: Any, phone: str, command: str, *, session: str | None = None,
           now: float | None = None) -> dict[str, Any] | None:
    return shared.retry(lambda: _handle(table, phone, command, session=session, now=now))


def _handle(table: Any, phone: str, command: str, *, session: str | None = None,
            now: float | None = None) -> dict[str, Any] | None:
    now = now or time.time()
    today = _today(now)
    key = safety.owner_key(phone, session)

    if command in {"CASES", "MY CASES", "APPLIED"}:
        cases = _load(table).get(key, [])
        if not cases:
            return {"intent": "CASE", "reply": ("Deadline watch: send APPLIED UTPANNA 05-12 (or JAAT, RAHIVASI, RTI + date). "
                                                "We SMS you the day the legal time limit passes, with who to appeal to")}
        listed = "; ".join(f"{SERVICES[c['svc']][0]} due {_fmt(date.fromisoformat(c['due']))}" for c in cases)
        return {"intent": "CASE", "reply": f"Watching: {listed}. Received one? Send GOT + its name"}

    rest = _strip_prefix(command, GOT_WORDS)
    if rest:
        svc = _service(rest.split())
        if not svc:
            return None
        users = _load(table)
        before = users.get(key, [])
        kept = [c for c in before if not (c["svc"] == svc or (svc.startswith("rti") and c["svc"].startswith("rti")))]
        if len(kept) == len(before):
            return {"intent": "CASE", "reply": f"{SERVICES[svc][0]} was not being watched. Send CASES to see the list."}
        users[key] = kept
        _save(table, users)
        return {"intent": "CASE", "reply": f"Great, {SERVICES[svc][0]} received. Stopped watching it."}

    rest = _strip_prefix(command, APPLY_WORDS)
    if rest is None:
        return None
    words = rest.split()
    svc = _service(words)
    if not svc:
        return {"intent": "CASE",
                "reply": "Say what you applied for: APPLIED UTPANNA, APPLIED JAAT, APPLIED RAHIVASI, APPLIED RTI, + date e.g. 05-12"}
    when = _parse_date(rest, today)
    if when == "BAD":
        return {"intent": "CASE", "reply": "Send the date you applied as DD-MM, e.g. APPLIED UTPANNA 05-12 (within the last year)."}
    applied = when or today
    name, days, officer, _ = SERVICES[svc]
    due = applied + timedelta(days=days)
    word = "RTI" if svc.startswith("rti") else next(w for w in words if ALIASES.get(w) == svc or w in ALIASES)
    case = {"svc": svc, "word": word, "applied": applied.isoformat(), "due": due.isoformat(), "added": int(now),
            "phone": phone, "web": bool(session), "reminded": False}
    users = _load(table)
    cases = [c for c in users.get(key, []) if c["svc"] != svc][-(MAX_CASES_PER_USER - 1):]
    if today > due:
        case["reminded"] = True
        users[key] = cases + [case]
        _save(table, users)
        return {"intent": "CASE_LATE", "reply": late_message(case).replace("LATE:", f"{(today - due).days} days LATE:")}
    users[key] = cases + [case]
    _save(table, users)
    what = f"RTI filed {_fmt(applied)}. Reply by law" if svc.startswith("rti") else f"{name} applied {_fmt(applied)}. By law"
    return {"intent": "CASE",
            "reply": (f"Saved: {what} due {_fmt(due)} ({days} days). "
                      f"If late, we SMS you on {_fmt(due + timedelta(days=1))} who to appeal to. Got it? GOT {word}")}


def sweep(table: Any, *, now: float | None = None) -> list[dict[str, Any]]:
    return shared.retry(lambda: _sweep(table, now=now))


def _sweep(table: Any, *, now: float | None = None) -> list[dict[str, Any]]:
    """Once per case, on the first day after the deadline (from 9 AM IST), send the late message."""
    now = now or time.time()
    today = _today(now)
    if datetime.fromtimestamp(now, IST).hour * 60 + datetime.fromtimestamp(now, IST).minute < REMIND_FROM_MINUTE:
        return []
    users = _load(table)
    jobs, changed = [], False
    for cases in users.values():
        for case in cases:
            if case.get("reminded") or today <= date.fromisoformat(case["due"]):
                continue
            case["reminded"] = True
            changed = True
            jobs.append({"phone": case["phone"], "real": not case.get("web"),
                         "result": {"intent": "CASE_LATE", "reply": late_message(case), "fanout": []}})
    if changed:
        _save(table, users)
    return jobs


def watched_count(table: Any) -> int:
    return sum(len(v) for v in _load(table).values())
