"""Train enquiry by SMS, from the RailRadar API (third-party, crowdsourced; not Indian Railways).

  TRAIN PUNE MUMBAI     next direct trains from A to B today, with live delay where known
  TRAIN PUNE TO CSMT    same; place names or station codes
  TRAIN 12124           live position and delay of one train

The free RailRadar plan allows 500 requests a month, so every lookup is cached in DynamoDB
and the whole service stops calling the API after DAILY_BUDGET requests in a day.
Official fallback in every failure reply: Indian Railways enquiry, 139 (call or SMS).
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

from scam import fit

BASE = "https://api.railradar.in/v1"
IST = timezone(timedelta(hours=5, minutes=30))
DAILY_BUDGET = int(os.environ.get("RAILRADAR_DAILY_BUDGET", "40"))
KEYWORDS = {"TRAIN", "TRAINS", "GADI", "GAADI", "RAIL"}
OFFICIAL = "Rly enquiry: 139"
HELP = "Trains: TRAIN PUNE MUMBAI for next trains, TRAIN 12124 for live delay. " + OFFICIAL


class Unavailable(Exception):
    pass


class NotFound(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def parse(command: str) -> dict[str, Any] | None:
    """TRAIN <number> or TRAIN <from> [TO] <to>. Returns None for anything else (e.g. community reports)."""
    words = " ".join(command.upper().replace(">", " TO ").split()).split()
    if len(words) < 2 or words[0] not in KEYWORDS:
        return None
    rest = words[1:]
    if len(rest) == 1 and re.fullmatch(r"\d{5}", rest[0]):
        return {"kind": "LIVE", "number": rest[0]}
    if "TO" in rest:
        i = rest.index("TO")
        src, dst = " ".join(rest[:i]), " ".join(rest[i + 1:])
    elif len(rest) == 2:
        src, dst = rest
    else:
        return None
    if not src or not dst or not re.fullmatch(r"[A-Z ]{2,30}", src) or not re.fullmatch(r"[A-Z ]{2,30}", dst):
        return None
    # Words that belong to community train reports (CENTRAL TRAIN LATE 20, TRAIN CENTRAL) are not places.
    if {src, dst} & {"LATE", "OK", "CANCEL", "CANCELLED", "CENTRAL", "WESTERN", "HARBOUR"}:
        return None
    return {"kind": "BETWEEN", "from": src, "to": dst}


def handle(table: Any, command: str, *, now: float | None = None) -> dict[str, Any] | None:
    parsed = parse(command)
    if not parsed:
        return None
    now = now or time.time()
    global _TABLE
    _TABLE = table
    try:
        if not os.environ.get("RAILRADAR_API_KEY"):
            raise Unavailable("no key")
        if parsed["kind"] == "LIVE":
            return {"intent": "TRAIN_LIVE", "reply": live_reply(table, parsed["number"], now)}
        return {"intent": "TRAIN_NEXT", "reply": between_reply(table, parsed["from"], parsed["to"], now)}
    except NotFound as missing:
        if missing.code == "TRAIN_NOT_RUNNING":
            return {"intent": "TRAIN", "reply": f"Train {parsed.get('number', '')} does not run today. {OFFICIAL}"}
        what = "That train number" if missing.code == "TRAIN_NOT_FOUND" else "That station"
        return {"intent": "TRAIN", "reply": f"{what} was not found. Try TRAIN PUNE MUMBAI or TRAIN 12124. {OFFICIAL}"}
    except Unavailable:
        return {"intent": "TRAIN", "reply": f"Train data is unavailable right now. {OFFICIAL} (call or SMS)."}


# ---------- replies ----------

def between_reply(table: Any, src: str, dst: str, now: float) -> str:
    a, b = station(table, src, now), station(table, dst, now)
    today = datetime.fromtimestamp(now, IST)
    now_min = today.hour * 60 + today.minute
    upcoming = sorted((t for t in trains_between(table, a["code"], b["code"], today.date().isoformat(), now)
                       if _still_to_leave(t, now_min)), key=_expected)
    head = f"{a['code']}>{b['code']}"
    if upcoming:
        parts = [f"{head} next:"] + [_train_text(t, i > 0) for i, t in enumerate(upcoming[:3])]
        express = [t for t in upcoming[:3] if not t["name"].endswith("Local")]
        return _tidy(fit(parts + (["?Live: TRAIN " + express[0]["number"]] if express else [])))
    tomorrow = (today + timedelta(days=1)).date().isoformat()
    later = trains_between(table, a["code"], b["code"], tomorrow, now)
    if not later:
        return fit([f"No direct train {head} found.", "?Try a bigger station nearby.", "?" + OFFICIAL])
    return _tidy(fit([f"No more {head} today. Tomorrow:"] + [_train_text(t, i > 0) for i, t in enumerate(later[:3])]))


def _tidy(text: str) -> str:
    """The last train in the list ends the sentence: '..., 18:05,' -> '..., 18:05.'"""
    return re.sub(r",(\s+Live:|$)", r".\1", text)


def _expected(t: dict[str, Any]) -> int:
    """Minutes after midnight the train is expected to leave: timetable time plus live delay."""
    dep = _minutes(t["dep"])
    if dep is None:
        return 9999
    late = t.get("delay") if t.get("state") not in {"departed", "not-running", "cancelled"} else 0
    return dep + (late or 0)


def _still_to_leave(t: dict[str, Any], now_min: int) -> bool:
    """Not yet left, judged by the expected time (a train 5 h late has not come yet), not the timetable."""
    if _minutes(t["dep"]) is None or t.get("state") in {"departed", "not-running"}:
        return False
    return _expected(t) >= now_min


def _train_text(t: dict[str, Any], optional: bool) -> str:
    """Shows the time the train is expected, so the list reads in the order trains will come."""
    exp = _expected(t)
    when = f"{exp // 60 % 24:02d}:{exp % 60:02d}"
    if t.get("cancelled"):
        live = " CANCELLED"
    elif isinstance(t.get("delay"), int) and t["delay"] >= 60:
        live = f" ({t['delay'] // 60}h{t['delay'] % 60:02d} late)"
    elif isinstance(t.get("delay"), int) and t["delay"] >= 5:
        live = f" ({t['delay']}m late)"
    else:
        live = ""
    number = "" if t["name"].endswith("Local") else t["number"] + " "
    text = f"{when} {number}{t['name']}{live},"
    return ("?" if optional else "") + text


def live_reply(table: Any, number: str, now: float) -> str:
    data = cached(table, f"RAILLIVE#{number}", 180, now, lambda: _get(f"/trains/{number}/live"))
    name = _short(data.get("trainName") or (data.get("train") or {}).get("name") or "")
    head = f"{number} {name}".strip()
    status = str(data.get("status") or "").lower()
    if status in {"not-started", "not_started", "scheduled"} or data.get("isLive") is False and not data.get("currentLocation"):
        return fit([f"{head}: not started yet today.", "?" + OFFICIAL])
    if status in {"completed", "reached", "terminated"}:
        return fit([f"{head}: reached its destination.", "?" + OFFICIAL])
    delay = data.get("delayMinutes")
    if delay is None:
        delay = (data.get("currentLocation") or {}).get("delayMinutes")
    late = "running on time" if delay == 0 else f"{delay} min late" if isinstance(delay, (int, float)) and delay > 0 else "delay not known"
    loc = data.get("currentLocation") or {}
    prev, nxt = data.get("previousHalt") or {}, data.get("nextHalt") or {}
    if loc.get("status") == "at-station" and loc.get("stationName"):
        where = f"at {_short(loc['stationName'], 18)}"
    elif prev.get("stationName") and nxt.get("stationName"):
        where = f"after {_short(prev['stationName'], 16)}, next {_short(nxt['stationName'], 16)}"
    else:
        where = ""
    return fit([f"{head}: {late}" + (f", {where}." if where else "."), "?Crowdsourced (RailRadar).", "?" + OFFICIAL])


# ---------- data ----------

def station(table: Any, place: str, now: float) -> dict[str, str]:
    def lookup():
        rows = _get("/lookup/search/stations", {"q": place.title(), "limit": 5})
        rows = rows if isinstance(rows, list) else []
        active = [r for r in rows if r.get("isActive", True) and r.get("code")]
        if not active:
            raise NotFound("STATION_NOT_FOUND")
        exact = [r for r in active if str(r["code"]).upper() == place.replace(" ", "")]
        best = exact[0] if exact else max(active, key=lambda r: r.get("popularity") or 0)
        return {"code": str(best["code"]).upper(), "name": str(best.get("name") or best["code"])}
    return cached(table, f"RAILSTN#{place}", 30 * 86400, now, lookup)


def trains_between(table: Any, a: str, b: str, day: str, now: float) -> list[dict[str, Any]]:
    def lookup():
        # Exact stations only: byCity treats Thane and Kurla both as "Mumbai" and mixes in trains going the other way.
        data = _get(f"/trains/between/{a}/{b}", {"date": day, "live": "true"})
        out = []
        for item in (data or {}).get("trains", []) if isinstance(data, dict) else []:
            train, frm, live = item.get("train") or {}, item.get("from") or {}, item.get("live") or {}
            to = item.get("to") or {}
            if isinstance(frm.get("sequence"), int) and isinstance(to.get("sequence"), int) and to["sequence"] <= frm["sequence"]:
                continue  # wrong direction
            delay = live.get("delayMinutes")
            out.append({
                "number": str(train.get("number") or ""), "name": _name(str(train.get("name") or "")),
                "dep": str(frm.get("departure") or "")[:5],
                "delay": int(delay) if isinstance(delay, (int, float)) else None,
                "cancelled": str(live.get("type") or live.get("status") or "").lower() == "cancelled",
                "state": str(live.get("type") or "").lower(),
            })
        return sorted([t for t in out if t["number"]], key=lambda t: _minutes(t["dep"]) if _minutes(t["dep"]) is not None else 9999)
    return cached(table, f"RAILBTW2#{a}#{b}#{day}", 600, now, lookup)


def cached(table: Any, key: str, ttl: int, now: float, fetch) -> Any:
    item = table.get_item(Key={"PK": key, "SK": "DATA"}).get("Item")
    if item and int(item.get("expires_at", 0)) > now:
        return json.loads(item["json"])
    value = fetch()
    table.put_item(Item={"PK": key, "SK": "DATA", "json": json.dumps(value), "expires_at": int(now) + ttl})
    return value


def _spend(table: Any) -> None:
    """Shared daily budget so a busy day cannot use up the month's free quota."""
    day = datetime.now(IST).strftime("%Y-%m-%d")
    try:
        res = table.update_item(Key={"PK": f"RAILRADAR#{day}", "SK": "COUNT"},
                                UpdateExpression="ADD n :one SET expires_at = if_not_exists(expires_at, :ttl)",
                                ExpressionAttributeValues={":one": 1, ":ttl": int(time.time()) + 3 * 86400},
                                ReturnValues="UPDATED_NEW")
        if int(res.get("Attributes", {}).get("n", 0)) > DAILY_BUDGET:
            raise Unavailable("daily budget")
    except Unavailable:
        raise
    except Exception:
        pass  # never block a reply because the counter failed


_TABLE: Any = None  # set by the worker so _get can count spend


def _get(path: str, params: dict[str, Any] | None = None) -> Any:
    if _TABLE is not None:
        _spend(_TABLE)
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {os.environ.get('RAILRADAR_API_KEY', '')}",
        "User-Agent": "MissedCallCloud/1.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=4.0) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        code = ""
        try:
            code = json.loads(err.read().decode("utf-8")).get("error", {}).get("code", "")
        except Exception:
            pass
        if err.code == 404 and code in {"TRAIN_NOT_FOUND", "STATION_NOT_FOUND"}:
            raise NotFound(code) from err
        if err.code == 422:
            raise NotFound("TRAIN_NOT_RUNNING") from err
        raise Unavailable(f"http {err.code} {code}") from err
    except Exception as err:
        raise Unavailable(str(err)) from err
    if not isinstance(body, dict) or body.get("success") is False:
        raise Unavailable("bad body")
    return body.get("data")


def _minutes(hhmm: str) -> int | None:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", hhmm or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _name(raw: str) -> str:
    """'Badlapur - Mumbai CSMT Local' -> 'Badlapur-CSMT Local'; 'Konkan Kanya SF Express' -> 'Konkan Kanya SF'."""
    name = " ".join(raw.split())
    name = re.sub(r"\s*-\s*", "-", name)
    name = re.sub(r"\bMumbai CSMT\b|\bMumbai Cst\b", "CSMT", name, flags=re.I)
    name = re.sub(r"\s+(Superfast\s+)?(Express|Exp)$", "", name, flags=re.I)
    if re.search(r"\bLocal$", name, flags=re.I):
        return name[:24]
    return _short(name, 18)


def _short(name: str, n: int = 14) -> str:
    name = " ".join(name.split()).title()
    if len(name) <= n:
        return name
    cut = name[:n + 1].rsplit(" ", 1)[0]  # end on a whole word
    return cut if len(cut) >= 4 else name[:n]
