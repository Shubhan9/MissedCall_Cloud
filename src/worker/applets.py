"""Live, dated public information and deterministic SMS applets."""

from __future__ import annotations

import hashlib
import math
import json
import os
import re
import urllib.parse
import urllib.request
import unicodedata
from urllib.error import HTTPError, URLError
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

DATA_GOV_API_KEY = os.environ.get("DATA_GOV_API_KEY", "")
AGMARKNET_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"

HISTORICAL_RESOURCE_ID = "35985678-0d79-46b4-9ed6-6f13308a1d24"
COMMODITIES = {
    "ONION": "Onion", "KANDA": "Onion", "PYAZ": "Onion",
    "TOMATO": "Tomato", "TAMATAR": "Tomato", "POTATO": "Potato",
    "BATATA": "Potato", "ALOO": "Potato", "SOYBEAN": "Soyabean",
    "SOYABEAN": "Soyabean", "COTTON": "Cotton", "KAPAS": "Cotton",
    "GRAPES": "Grapes", "DRAKSHA": "Grapes", "POMEGRANATE": "Pomegranate",
    "DALIMB": "Pomegranate",
}
MARKETS = {
    "Lasalgaon": "Nashik", "Pimpalgaon": "Nashik", "Pune": "Pune",
    "Vashi": "Thane", "Nashik": "Nashik", "Solapur": "Solapur",
    "Nagpur": "Nagpur", "Kolhapur": "Kolhapur", "Ahmednagar": "Ahmednagar",
    "Jalgaon": "Jalgaon",
}
MARKET_ALIASES = {name.upper(): name for name in MARKETS}
MARKET_ALIASES.update({"LASALGAON(VINCHUR)": "Lasalgaon", "PIMPALGAON BASWANT": "Pimpalgaon",
                       "PIMPALGAON(BASWANT)": "Pimpalgaon", "MUMBAI": "Vashi",
                       "VASHI(NEW MUMBAI)": "Vashi", "VASHI (NAVI MUMBAI)": "Vashi",
                       "NASIK": "Nashik", "AHILYANAGAR": "Ahmednagar"})


def india_today():
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()


def canonical_market(value):
    value = " ".join(str(value).upper().split())
    value = re.sub(r"\s+(APMC|MARKET)$", "", value)
    return MARKET_ALIASES.get(value, value.title())


RAIL_CORRIDORS = {
    "CENTRAL": ("Central", "cr.indianrailways.gov.in"),
    "HARBOUR": ("Harbour", "cr.indianrailways.gov.in"),
    "WESTERN": ("Western", "wr.indianrailways.gov.in"),
}
WATER_WARDS = {
    "WARD_4": ("Thane Ward 4", "thanecity.gov.in"),
    "K_WEST": ("Mumbai K-West", "portal.mcgm.gov.in"),
}
WELFARE_KB = {
    "PM_KISAN": "PM-KISAN: Eligible families get Rs6000/year in 3 instalments. For e-KYC visit a CSC or pmkisan.gov.in.",
    "MAHADBT": "MahaDBT: Post-matric scholarships vary by scheme. For eligibility and applications: mahadbt.maharashtra.gov.in.",
    "DEFAULT": "Try ASK PM KISAN or ASK MAHADBT for official scheme information.",
}
WELFARE_FOLLOWUPS = {
    "PM_KISAN": {
        "HOW MUCH": "PM-KISAN: Eligible families receive Rs6000/year in 3 instalments of Rs2000. Source: pmkisan.gov.in.",
        "HOW DO I APPLY": "PM-KISAN: Use New Farmer Registration at pmkisan.gov.in or ask a Common Service Centre (CSC) for help.",
        "HOW DO I DO EKYC": "PM-KISAN e-KYC: Use OTP on pmkisan.gov.in or visit a Common Service Centre for biometric e-KYC.",
    },
    "MAHADBT": {
        "HOW MUCH": "MahaDBT: Scholarship amounts vary by scheme. Check your scheme's benefits at mahadbt.maharashtra.gov.in.",
        "HOW DO I APPLY": "MahaDBT: Register at mahadbt.maharashtra.gov.in, complete your profile and choose an eligible scholarship.",
    },
}
FOLLOWUP_ALIASES = {
    "HOW MUCH": "HOW MUCH",
    "HOW DO I APPLY": "HOW DO I APPLY",
    "HOW TO APPLY": "HOW DO I APPLY",
    "HOW DO I DO EKYC": "HOW DO I DO EKYC",
    "HOW TO DO EKYC": "HOW DO I DO EKYC",
    "SOURCE": "SOURCE",
    "WHEN": "WHEN",
    "WHEN WAS IT UPDATED": "WHEN",
    "WHAT ABOUT PUNE": "WHAT ABOUT PUNE",
    "WHAT ABOUT VASHI": "WHAT ABOUT VASHI",
    "WHAT ABOUT LASALGAON": "WHAT ABOUT LASALGAON",
    "WHAT ABOUT HARBOUR": "WHAT ABOUT HARBOUR",
    "WHAT ABOUT CENTRAL": "WHAT ABOUT CENTRAL",
}
SCHEME_COMMANDS = {"ASK PM KISAN": "PM_KISAN", "ASK MAHADBT": "MAHADBT"}
TOPIC_SOURCES = {
    "PM_KISAN": "PM-KISAN official source: pmkisan.gov.in.",
    "MAHADBT": "MahaDBT official source: mahadbt.maharashtra.gov.in.",
    "MANDI": "Mandi source: AGMARKNET at data.gov.in. Every price includes its reporting market and date.",
    "RAIL": "Official suburban timetables: cr.indianrailways.gov.in. Live delay data is unavailable here.",
    "WATER": "Municipal sources: thanecity.gov.in for Thane and portal.mcgm.gov.in for Mumbai. No live feed is connected.",
}


def normalize_command(raw_text: str, channel: str = "SMS") -> str:
    text = " ".join((raw_text or "").strip().upper().split())
    shortcuts = {key: command for number, command in
                 (("1", "KANDA LASALGAON"), ("2", "MAUSAM LASALGAON"))
                 for key in (number, "*" + number, "MISSED_CALL_" + number)}
    return shortcuts.get(text, text or "HELP")


def classify_intent(raw_text: str, channel: str = "SMS") -> dict[str, Any]:
    cmd = normalize_command(raw_text, channel)
    words = cmd.split()
    first = words[0].rstrip("?")
    params = {"query": cmd}
    intent, ttl = "ASK", 86400
    if first in {"MAUSAM", "HAVAMAN", "WEATHER"}:
        intent, ttl = "WEATHER", 10800
        params = {"place": " ".join(words[1:]).strip("?.!")}
    elif first in COMMODITIES or first in {"MANDI", "BHAV"}:
        intent, ttl = "MANDI", 21600
        commodity = next((COMMODITIES[w] for w in words if w in COMMODITIES), "Onion")
        market = next((MARKET_ALIASES[a] for a in sorted(MARKET_ALIASES, key=len, reverse=True)
                       if re.search(r"(?<!\w)" + re.escape(a) + r"(?!\w)", cmd)), "Lasalgaon")
        params = {"commodity": commodity, "market": market}
    elif first in {"RAIL", "TRAIN", "LOCAL"}:
        intent, ttl = "RAIL", 900
        params = {"corridor": next((w for w in words if w in RAIL_CORRIDORS), "CENTRAL")}
    elif first in {"PANI", "PAANI", "WATER"}:
        intent, ttl = "WATER", 43200
        params = {"ward": "K_WEST" if any(w in cmd for w in ("BMC", "ANDHERI", "K_WEST")) else "WARD_4"}
    elif first == "HELP":
        intent = "HELP"
    # Versioned keys invalidate pre-live prices and avoid Unicode/truncated-query collisions.
    key = hashlib.sha256(json.dumps(params, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if intent in {"MANDI", "WEATHER", "ASK"}:
        key += "#" + india_today().isoformat()
    return {"intent": intent, "cache_pk": f"CACHE#{intent}#LIVE_V1#{key}",
            "ttl_seconds": ttl, "params": params, "normalized_query": cmd}


class AgmarknetError(Exception):
    """An upstream failure with a message safe to display without the API key."""


def _get_json(url, params):
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": "MissedCallCloud/1.0"})
    with urllib.request.urlopen(req, timeout=4.0) as response:
        data = json.loads(response.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object")
    return data


def _valid_records(payload, commodity):
    records = payload.get("records", [])
    if not isinstance(records, list):
        return []
    valid = []
    for record in records:
        if not isinstance(record, dict):
            continue
        rec = {str(k).lower(): v for k, v in record.items()}
        try:
            date = datetime.strptime(rec["arrival_date"], "%d/%m/%Y").date()
            price = Decimal(str(rec["modal_price"]))
            if (str(rec["commodity"]).casefold() != commodity.casefold() or
                    not rec.get("market") or not price.is_finite() or price <= 0 or date > india_today()):
                continue
        except (KeyError, TypeError, ValueError, InvalidOperation):
            continue
        valid.append((date, price, rec))
    return valid


def drop_outliers(rows):
    """Drop data-entry errors (e.g. Rs8/qtl onion) by comparing with today's median across markets."""
    if len(rows) < 3:
        return rows
    prices = sorted(Decimal(str(r["modal_price"])) for r in rows)
    median = prices[len(prices) // 2]
    return [r for r in rows if median / 5 <= Decimal(str(r["modal_price"])) <= median * 5]


def fetch_live_agmarknet(commodity: str, market: str = "Lasalgaon", *, diagnose=False):
    """One nationwide daily fetch, ranked locally; one historical fetch at most.

    A state-filtered request would require a third request for nationwide + history.
    Daily commodity results (up to 10,000) therefore include all states. Nationwide
    alternatives are the cheapest three returned modal prices, never called nearest.
    """
    key = os.environ.get("DATA_GOV_API_KEY", DATA_GOV_API_KEY)
    if not key:
        return None
    commodity = COMMODITIES.get(commodity.upper(), commodity.title())
    market = canonical_market(market)
    common = {"api-key": key, "format": "json", "limit": "10000"}
    errors = []
    try:
        payload = _get_json(f"https://api.data.gov.in/resource/{AGMARKNET_RESOURCE_ID}",
                            {**common, "filters[commodity]": commodity})
        today = drop_outliers([r for date, price, r in _valid_records(payload, commodity) if date == india_today()])
        district = MARKETS.get(market)
        groups = [
            ("market", [r for r in today if canonical_market(r["market"]) == market]),
            ("district", [r for r in today if district and str(r.get("district", "")).casefold() == district.casefold()
                          and str(r.get("state", "")).casefold() == "maharashtra"]),
            ("state", [r for r in today if str(r.get("state", "")).casefold() == "maharashtra"]),
            ("national", today),
        ]
        for level, rows in groups:
            if rows:
                rows.sort(key=lambda r: (Decimal(str(r["modal_price"])), str(r["market"])))
                if level == "national":
                    # The cheapest market in another state misleads; report the spread instead.
                    prices = [Decimal(str(r["modal_price"])) for r in rows]
                    mid = len(prices) // 2
                    median = prices[mid] if len(prices) % 2 else (prices[mid - 1] + prices[mid]) / 2
                    return {**rows[mid], "source": "DATA_GOV_IN_LIVE", "requested_market": market,
                            "resolution": level, "alternatives": rows[:3],
                            "national_count": len(rows), "national_median": str(median.quantize(Decimal("1"))),
                            "national_min": str(prices[0]), "national_max": str(prices[-1]),
                            "coverage_complete": int(payload.get("total", len(today))) <= len(payload.get("records", []))}
                return {**rows[0], "source": "DATA_GOV_IN_LIVE", "requested_market": market,
                        "resolution": level, "alternatives": rows[:3] if level == "national" else [],
                        "coverage_complete": int(payload.get("total", len(today))) <= len(payload.get("records", []))}
    except (OSError, ValueError, TypeError):
        errors.append("daily")
    try:
        payload = _get_json(f"https://api.data.gov.in/resource/{HISTORICAL_RESOURCE_ID}",
                            {**common, "limit": "100", "filters[Commodity]": commodity,
                             "filters[Market]": market, "sort[Arrival_Date]": "desc"})
        rows = [r for r in _valid_records(payload, commodity) if canonical_market(r[2]["market"]) == market]
        if rows:
            _, _, rec = max(rows, key=lambda r: r[0])
            return {**rec, "source": "DATA_GOV_IN_HISTORICAL", "requested_market": market,
                    "resolution": "historical"}
    except (OSError, ValueError, TypeError):
        errors.append("historical")
    if diagnose and errors:
        raise AgmarknetError("AGMARKNET unavailable: " + ", ".join(errors))
    return None


def get_weather(place: str):
    place = " ".join(place.split())
    if not place:
        return {"source": "UNAVAILABLE", "reply": "Weather: send MAUSAM + village or city, e.g. MAUSAM NASHIK. "
                                                  "Rain chance + temperature for 2 days"}
    unavailable = {"source": "UNAVAILABLE", "reply": f"{place}: Weather unavailable, try later."}
    if not place:
        return unavailable
    try:
        geo = _get_json("https://geocoding-api.open-meteo.com/v1/search",
                        {"name": place, "count": 1, "countryCode": "IN"})
        loc = geo["results"][0]
        if loc.get("country_code") != "IN":
            return unavailable
        forecast = _get_json("https://api.open-meteo.com/v1/forecast", {
            "latitude": loc["latitude"], "longitude": loc["longitude"],
            "daily": "precipitation_probability_max,precipitation_sum,temperature_2m_max,temperature_2m_min",
            "timezone": "Asia/Kolkata", "forecast_days": 3})["daily"]
        dates = [(india_today() + timedelta(days=i)).isoformat() for i in range(3)]
        if forecast["time"] != dates:
            return unavailable
        values = {}
        for key in ("precipitation_probability_max", "precipitation_sum", "temperature_2m_max", "temperature_2m_min"):
            values[key] = [float(v) for v in forecast[key]]
            if len(values[key]) != 3 or not all(math.isfinite(v) for v in values[key]):
                return unavailable
        rain, later = values["precipitation_probability_max"][1:]
        if not all(0 <= v <= 100 for v in values["precipitation_probability_max"]) or min(values["precipitation_sum"]) < 0:
            return unavailable
        amount = values["precipitation_sum"][1]
        high, low = values["temperature_2m_max"][1], values["temperature_2m_min"][1]
        advice = "Avoid spraying tomorrow." if rain >= 60 else "Check conditions before spraying."
        display_name = unicodedata.normalize("NFKD", loc["name"]).encode("ascii", "ignore").decode() or place
        reply = (f"{display_name}: Tomorrow rain {rain:g}%, {amount:g}mm, {high:g}/{low:g}C. "
                 f"Day after {later:g}%. {advice} Src Open-Meteo")
        return {"source": "Open-Meteo", "place": loc["name"], "daily": forecast, "reply": reply}
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return unavailable


def resolve_applet_data(route: dict[str, Any]) -> dict[str, Any]:
    """Fetch grounded JSON facts for the routed Bharat OS applet."""
    intent = route["intent"]
    params = route["params"]

    if intent == "MANDI":
        commodity = params["commodity"]
        market = params["market"]
        live = fetch_live_agmarknet(commodity, market)
        if live:
            return live
        return {"commodity": commodity, "market": market, "source": "UNAVAILABLE"}

    if intent == "WEATHER":
        return get_weather(params["place"])

    if intent == "RAIL":
        area, portal = RAIL_CORRIDORS[params["corridor"]]
        return {"source": "UNAVAILABLE", "reply": f"{area}: Live suburban status unavailable. Official timetable: {portal}."}

    if intent == "WATER":
        area, portal = WATER_WARDS[params["ward"]]
        return {"source": "UNAVAILABLE", "reply": f"{area}: No verified water notice in this service. Check {portal}."}

    query = params["query"]
    if query == "HELP":
        return {
            "source": "OFFICIAL_GUIDANCE",
            "reply": "Try KANDA LASALGAON, MAUSAM PUNE or ASK your question. Schemes: ASK PM KISAN, ASK MAHADBT. Reply SOURCE for a scheme source.",
        }
    if query.startswith("CHAT ") and query[5:] in SCHEME_COMMANDS:
        scheme = SCHEME_COMMANDS[query[5:]]
        topic = "PM-KISAN" if scheme == "PM_KISAN" else "MahaDBT"
        summary = "Income support for eligible farmers." if scheme == "PM_KISAN" else "Maharashtra student scholarships."
        return {"source": "OFFICIAL_GUIDANCE", "reply": f"{topic}: {summary} Reply HOW MUCH? or HOW DO I APPLY?"}
    if query.startswith("FOLLOWUP "):
        scheme, _, question = query[9:].partition(" ")
        reply = TOPIC_SOURCES.get(scheme) if question == "SOURCE" else WELFARE_FOLLOWUPS.get(scheme, {}).get(question)
        if question == "WHEN":
            reply = {
                "RAIL": "No verified departure time or live delay is available here. Check the official railway timetable.",
                "WATER": "No verified water notice is available here, so I cannot confirm a time.",
            }.get(scheme)
        if not reply:
            reply = (
                "Try SOURCE, or start another topic with KANDA LASALGAON, RAIL CENTRAL, PANI WARD 4 or ASK PM KISAN."
                if scheme != "NONE" else
                "Start a topic first: KANDA LASALGAON, RAIL CENTRAL, PANI WARD 4 or ASK PM KISAN."
            )
        return {"source": "OFFICIAL_GUIDANCE", "reply": reply}
    scheme = "DEFAULT"
    if "KISAN" in query:
        scheme = "PM_KISAN"
    elif "DBT" in query or "SCHOLAR" in query:
        scheme = "MAHADBT"
    return {"source": "OFFICIAL_GUIDANCE", "reply": WELFARE_KB[scheme]}


_MSP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "msp.json")
try:
    with open(_MSP_FILE, encoding="utf-8") as _f:
        _MSP = {c["name"].lower(): c for c in json.load(_f)["crops"]}
except (OSError, ValueError, KeyError):
    _MSP = {}
_MSP_NAMES = {"soyabean": "soybean", "cotton": "cotton", "maize": "maize", "bajra(pearl millet/cumbu)": "bajra",
              "bajra": "bajra", "wheat": "wheat", "paddy(dhan)(common)": "paddy", "arhar (tur/red gram)(whole)": "tur",
              "bengal gram(gram)(whole)": "gram", "groundnut": "groundnut", "mustard": "rapeseed-mustard"}


def msp_note(commodity: str, price: Any) -> str:
    """' Rs400 below MSP Rs5708.' when a mandi price is under the government's minimum support price."""
    crop = _MSP.get(_MSP_NAMES.get(str(commodity).lower(), str(commodity).lower()))
    try:
        price = int(Decimal(str(price)))
    except (InvalidOperation, ValueError):
        return ""
    if not crop:
        return ""
    msp = min(v for _, v in crop["msp"])
    return f" Rs{msp - price} below MSP Rs{msp}." if price < msp else ""


def build_deterministic_fallback_reply(intent: str, data: dict[str, Any], lang_mode: str) -> str:
    """Keep source, market and full date ahead of optional detail in one SMS."""
    if intent == "MANDI":
        if data.get("source") == "UNAVAILABLE":
            return f"{data['market']} {data['commodity']}: Price unavailable, try later."
        if data.get("resolution") == "national":
            note = msp_note(data["commodity"], data["national_median"])
            span = "" if note else f" (Rs{data['national_min']}-{data['national_max']})"
            return (f"{data['requested_market']}: no report yet today. {data['commodity']} across "
                    f"{data['national_count']} mkts in India {data['arrival_date']}: median Rs{data['national_median']}/qtl"
                    f"{span}.{note} Src AGMARKNET.")
        prefix = "Historical " if data.get("resolution") == "historical" else ""
        if data.get("resolution") == "district":
            prefix = f"{data['requested_market']}: no report today. Same district: "
        elif data.get("resolution") == "state":
            prefix = f"{data['requested_market']}: no report today. In Maharashtra: "
        where = data["market"]
        if data.get("resolution") in {"district", "state"} and data.get("district"):
            where = f"{data['market']} ({data['district']})"
        reply = (f"{prefix}{data['commodity']} {where} {data['arrival_date']}: "
                 f"Rs{data['modal_price']}/qtl.{msp_note(data['commodity'], data['modal_price'])} Src AGMARKNET.")
        return reply
    return data["reply"]
