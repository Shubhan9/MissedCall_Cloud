"""Answers that do not depend on mandis reporting: air quality, MSP and government certificates.

- Air quality: live CPCB station data via data.gov.in (hourly, ~37 Maharashtra cities, ~4000 rows India-wide).
  The feed gives each pollutant's sub-index; a station's AQI is the highest sub-index (CPCB method) and a
  city's AQI is the median of its stations.
- MSP: official minimum support prices from the Cabinet decisions (kharif 2026-27, rabi marketing 2027-28).
- Certificates: what the law says (Maharashtra Right to Public Services Act 2015, as listed on Aaple Sarkar):
  where to apply, the deadline in days, and whom to appeal to if it is late.

People type freely: "hava thane", "ठाणे हवा कशी आहे", "soyabean msp", "हमीभाव कापूस", "utpanna dakhla",
"जातीचा दाखला कसा काढायचा".
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from community import INDIC_DIGITS, skeleton, to_latin

AQI_RESOURCE_ID = "3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
AQI_CACHE_SECONDS = 1800
HERE = Path(__file__).parent
MSP = json.loads((HERE / "msp.json").read_text(encoding="utf-8"))
CERTS = json.loads((HERE / "certificates.json").read_text(encoding="utf-8"))

AIR_WORDS = {"HAVA", "HAWA", "AIR", "AQI", "PRADUSHAN", "PRADUSAN", "POLLUTION", "SMOG", "DHUA", "DHUAN",
             "हवा", "प्रदूषण", "प्रदुषण", "धुराचे", "धुआं", "धुंआ"}
MSP_WORDS = {"MSP", "HAMIBHAV", "HAMIBHAAV", "HAMI", "SAMARTHAN", "SUPPORT", "हमीभाव", "हमी", "समर्थन", "आधारभूत"}
CERT_WORDS = {"DAKHLA", "DAKHALA", "DAKLA", "DAKHLE", "CERTIFICATE", "CERTIFICATES", "CERT", "PRAMANPATRA",
              "PRAMAN", "SARTIFICATE", "SERTIFICATE", "दाखला", "दाखले", "दाखल्यासाठी", "प्रमाणपत्र", "प्रमाण",
              "सर्टिफिकेट"}
RATION_WORDS = {"RATION", "RASHAN", "RESHAN", "SHIDHAPATRIKA", "रेशन", "राशन", "शिधापत्रिका", "रेशनकार्ड", "राशनकार्ड"}
RATION_NEW = {"NEW", "NAYA", "NAYI", "NAI", "NAVIN", "NAVE", "BANWANA", "BANVANA", "KADHAYCHE", "KADHNE",
              "नवीन", "नया", "नई", "नवे", "बनवाना", "काढायचे", "काढणे"}
RATION_ADD = {"NAAV", "NAV", "NAME", "NAAM", "NAM", "ADD", "JODNA", "JODANE", "VADHAVNE", "नाव", "नाम", "जोडणे",
              "जोड़ना", "वाढवणे", "समाविष्ट"}

CATEGORY = [(50, "Good"), (100, "Satisfactory"), (200, "Moderate"), (300, "Poor"), (400, "Very poor"), (10_000, "Severe")]
ADVICE = {
    "Good": "Fine for everyone.",
    "Satisfactory": "Sensitive people may feel minor breathing discomfort.",
    "Moderate": "Elderly, children, asthma/heart patients: limit long outdoor effort.",
    "Poor": "Most people: avoid long outdoor effort. Elderly/asthma: stay indoors.",
    "Very poor": "Avoid outdoor activity. Elderly/asthma: stay indoors, mask outside.",
    "Severe": "Stay indoors. Elderly/asthma: seek care if breathless.",
}
IST = timezone(timedelta(hours=5, minutes=30))
# Neighbourhoods without their own monitor use their city's monitors.
LOCALITIES = {
    "Thane": "WAGLE VAGALE VAGLE KOPARI KOPRI NAUPADA GHODBUNDER MAJIWADA KALWA MUMBRA DIVA MANPADA KOLSHET VARTAK LOKMANYA",
    "Mumbai": "ANDHERI BANDRA DADAR KURLA BORIVALI MALAD GOREGAON CHEMBUR GHATKOPAR POWAI COLABA SION MULUND "
              "BHANDUP VIKHROLI KANDIVALI DAHISAR SANTACRUZ VILE WORLI PAREL BYCULLA MAHIM JOGESHWARI DHARAVI",
    "Navi Mumbai": "VASHI NERUL AIROLI GHANSOLI KHARGHAR SANPADA KOPARKHAIRANE SEAWOODS TURBHE",
    "Pune": "HADAPSAR KOTHRUD SHIVAJINAGAR KATRAJ SWARGATE AUNDH BANER WARJE YERWADA KHARADI VIMAN",
    "Pimpri-Chinchwad": "PIMPRI CHINCHWAD WAKAD HINJEWADI AKURDI NIGDI BHOSARI",
}
SPELLING = {"VAGALE": "Wagle", "VAGLE": "Wagle", "KOPARI": "Kopri"}  # how Devanagari input reads back
# Exact names only: loose matching would send Wagholi (Pune) to Wagle (Thane).
LOCALITY_CITY = {w: city for city, ws in LOCALITIES.items() for w in ws.split()}


def words_of(text: str) -> list[str]:
    return [w for w in re.split(r"[\s,.;:!?/\-]+", (text or "").translate(INDIC_DIGITS).upper()) if w]


# ---------------- Air quality ----------------

def fetch_aqi_rows(filters: dict[str, str], fields: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    params = {"api-key": os.environ.get("DATA_GOV_API_KEY", ""), "format": "json", "limit": str(limit)}
    params.update({f"filters[{k}]": v for k, v in filters.items()})
    if fields:
        params["fields"] = fields
    url = f"https://api.data.gov.in/resource/{AQI_RESOURCE_ID}?{urllib.parse.urlencode(params)}"
    # data.gov.in stalls requests that carry Python's default User-Agent.
    req = urllib.request.Request(url, headers={"User-Agent": "MissedCallCloud/1.0"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.load(r).get("records", [])


def city_aqi(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """CPCB method: a station needs 3+ pollutants including PM2.5 or PM10; its AQI is the max sub-index."""
    stations: dict[str, dict[str, int]] = {}
    updated: dict[str, str] = {}
    for r in rows:
        value = str(r.get("avg_value", "")).strip()
        if value.isdigit():
            stations.setdefault(r["station"], {})[r["pollutant_id"]] = int(value)
            updated[r["station"]] = r.get("last_update", "")
    valid = []
    for name, subs in stations.items():
        if len(subs) >= 3 and ("PM2.5" in subs or "PM10" in subs):
            worst = max(subs, key=subs.get)
            valid.append((subs[worst], worst, name))
    if not valid:
        return None
    valid.sort()
    aqi, main, _ = valid[len(valid) // 2]
    category = next(label for top, label in CATEGORY if aqi <= top)
    when = max(updated[s] for _, _, s in valid)
    return {"aqi": aqi, "main": main, "category": category, "stations": len(valid), "updated": when}


def city_list(table: Any, now: float) -> list[str]:
    """All cities with a CPCB monitor (about 2 s to fetch), cached for a day."""
    key = {"PK": "CACHE#AQI_CITIES", "SK": "LIST"}
    try:
        item = table.get_item(Key=key).get("Item")
        if item and now - int(item["at"]) < 86400:
            return list(item["cities"])
    except Exception:
        pass
    cities = sorted({r["city"] for r in fetch_aqi_rows({}, fields="city", limit=5000) if r.get("city")})
    try:
        table.put_item(Item={**key, "cities": cities, "at": int(now), "expires_at": int(now) + 172800})
    except Exception:
        pass
    return cities


def find_city_rows(table: Any, place: str, now: float) -> list[dict[str, Any]]:
    """Rows for the typed place in any spelling or script; [] if there is no monitor there."""
    latin = to_latin(place).title()
    rows = fetch_aqi_rows({"city": latin})
    if rows:
        return rows
    key = skeleton(latin)
    for city in city_list(table, now):
        if key and (skeleton(city) == key or skeleton(city.split("-")[0]) == key):
            return fetch_aqi_rows({"city": city})
    return []


def air_quality(table: Any, place: str, now: float | None = None) -> str:
    now = now or time.time()
    cache_key = {"PK": f"CACHE#AQI#{skeleton(to_latin(place))}", "SK": "LATEST"}
    try:
        cached = table.get_item(Key=cache_key).get("Item")
        if cached and now - int(cached["at"]) < AQI_CACHE_SECONDS:
            return str(cached["reply"])
    except Exception:
        pass
    near = next((LOCALITY_CITY[w] for w in to_latin(place).upper().split() if w in LOCALITY_CITY), None)
    asked = to_latin(place).title()
    try:
        rows = find_city_rows(table, near or place, now)
    except Exception:
        return "Air quality data is slow to respond right now. Please try again in a few minutes. Src CPCB"
    if not rows:
        return (f"No govt air monitor found for {to_latin(place).title()}. Try a nearby city, e.g. HAVA THANE, "
                "HAVA NASHIK, HAVA PUNE. Src CPCB")
    city = rows[0]["city"]
    if near and skeleton(near) != skeleton(asked):
        first = asked.split()[0]
        city = f"{SPELLING.get(first.upper(), first)} ({near})"
    info = city_aqi(rows)
    if not info:
        return f"{city}: air data not available right now. Try again in an hour. Src CPCB"
    stamp = info["updated"][:16].replace("-2026", "").replace("-2027", "")
    reply = (f"{city} air {stamp}: {info['category']} (AQI {info['aqi']}, {info['main']}). "
             f"{ADVICE[info['category']]} Src CPCB")
    try:
        table.put_item(Item={**cache_key, "reply": reply, "at": int(now), "expires_at": int(now) + 7200})
    except Exception:
        pass
    return reply


# ---------------- MSP ----------------

def msp_reply(words: list[str]) -> str:
    crop = next((c for c in MSP["crops"] if any(w in c["aliases"] for w in words)), None)
    if not crop:
        return "MSP: send crop name, e.g. MSP SOYABEAN, MSP KAPUS, MSP TUR, MSP GAHU, MSP HARBHARA. Src: Govt of India"
    prices = ", ".join(f"{label} Rs{value}" if label else f"Rs{value}" for label, value in crop["msp"])
    return (f"MSP {crop['season']} {crop['name']}: {prices}/qtl. Govt minimum support price. "
            f"Src {crop['source']}")


# ---------------- Certificates ----------------

def cert_reply(words: list[str]) -> str:
    wordset = set(words)
    joined = " ".join(words)
    if wordset & RATION_WORDS:
        key = "ration_add" if wordset & RATION_ADD else "ration_new"
    else:
        key = next((c["id"] for c in CERTS["services"]
                    if any(a in wordset or (len(a) > 4 and a in joined) for a in c["aliases"])), None)
    if not key:
        return CERTS["menu"]
    return next(c["reply"] for c in CERTS["services"] if c["id"] == key)


def is_certificate_question(words: list[str]) -> bool:
    wordset = set(words)
    if wordset & CERT_WORDS:
        return True
    if wordset & RATION_WORDS and wordset & (RATION_NEW | RATION_ADD):
        return True
    return any(w.startswith(("दाखल", "प्रमाणपत्र")) for w in words)


def handle(table: Any, text: str) -> dict[str, Any] | None:
    """Return {"intent", "reply"} for air quality, MSP or certificate questions; None otherwise."""
    words = words_of(text)
    if not words:
        return None
    if set(words) & MSP_WORDS:
        return {"intent": "MSP", "reply": msp_reply(words)}
    if is_certificate_question(words):
        return {"intent": "CERTIFICATE", "reply": cert_reply(words)}
    if set(words) & AIR_WORDS:
        filler = AIR_WORDS | {"KAISI", "KAISA", "KASHI", "KASA", "HAI", "AAHE", "AHE", "KI", "KA", "CHI", "QUALITY",
                              "INDEX", "TODAY", "AAJ", "MADHE", "ME", "MEIN", "IN", "OF", "THE", "कशी", "कसा", "आहे",
                              "कैसी", "है", "की", "आज", "मध्ये", "में", "चे", "ची", "QUALITY?", "KITNA", "KITI", "किती",
                              "कितना", "CHECK", "LEVEL", "STATUS"}
        place = " ".join(w for w in words if w not in filler)
        if not place:
            return {"intent": "AIR", "reply": "Air quality: send HAVA + city, e.g. HAVA THANE, HAVA NASHIK or HAVA PUNE. Live from CPCB monitors"}
        return {"intent": "AIR", "reply": air_quality(table, place)}
    return None
