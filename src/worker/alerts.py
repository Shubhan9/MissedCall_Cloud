"""Official disaster warnings from NDMA SACHET, by SMS: ask for them, or subscribe and get them pushed.

SACHET is India's Common Alerting Protocol (CAP) system: IMD, state disaster authorities (SDMAs),
CWC, INCOIS and others publish warnings there. Its public feed lists the latest ~100 alerts; each
links to a CAP XML file with the event, severity, expiry time and the districts covered.

- A scheduled Lambda (EventBridge Scheduler, every 15 minutes) reads new alerts into DynamoDB and
  texts subscribers whose district is covered.
- "ALERT THANE" / "ALERT 400601" / "इशारा ठाणे" answers from those stored alerts.
- "ALERT ON THANE" subscribes, "ALERT OFF" unsubscribes.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from community import INDIC_DIGITS, skeleton, to_latin
from understand import PLACES as DEVANAGARI_CITIES

FEED_URL = "https://sachet.ndma.gov.in/cap_public_website/rss/rss_india.xml"
CAP_URL = "https://sachet.ndma.gov.in/cap_public_website/FetchXMLFile?identifier={}"
PIN_RESOURCE_ID = "6176ee09-3d56-4a3b-8115-21841576b2f6"
NS = {"cap": "urn:oasis:names:tc:emergency:cap:1.2"}
IST = timezone(timedelta(hours=5, minutes=30))
UA = {"User-Agent": "MissedCallCloud/1.0"}
STALE_SECONDS = 45 * 60
MAX_PUSH_PER_RUN = 100
SEVERITY_RANK = {"Extreme": 4, "Severe": 3, "Moderate": 2, "Minor": 1}

ALERT_WORDS = {"ALERT", "ALERTS", "WARNING", "SAVDHAN", "SAWDHAN", "CHETAVANI", "CHETAWANI", "ISHARA", "DISASTER",
               "AAPATTI", "APATTI", "TOOFAN", "TUFAN", "CYCLONE", "BAADH", "PUR", "इशारा", "चेतावणी", "चेतावनी",
               "सावधान", "आपत्ती", "आपदा", "अलर्ट", "तूफान", "चक्रीवादळ"}
ON_WORDS = {"ON", "START", "SUBSCRIBE", "CHALU", "SURU", "चालू", "सुरू"}
OFF_WORDS = {"OFF", "STOP", "UNSUBSCRIBE", "BAND", "बंद"}
ALIASES = {"thana": "thane", "bombay": "mumbai", "mumbaicity": "mumbai", "mumbaisuburban": "mumbai",
           "nasik": "nashik", "ahilyanagar": "ahmednagar", "chhatrapatisambhajinagar": "aurangabad",
           "sambhajinagar": "aurangabad", "dharashiv": "osmanabad", "gurugram": "gurgaon", "prayagraj": "allahabad",
           "bengaluru": "bangalore", "bengaluruurban": "bangalore", "poona": "pune", "vagale": "wagle",
           "usnagar": "udhamsinghnagar"}
STATES = ["Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
          "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur",
          "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
          "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal", "Delhi", "Jammu and Kashmir", "Ladakh",
          "Puducherry", "Chandigarh", "Andaman and Nicobar", "Lakshadweep"]


def key_of(name: str) -> str:
    k = re.sub(r"[^a-z]", "", to_latin(name).lower())
    k = re.sub(r"(district|dist|city|rural|urban)$", "", k) or k
    return ALIASES.get(k, k)


STATE_KEYS = {key_of(s): s for s in STATES}
DEVANAGARI_STATES = {"महाराष्ट्र": "Maharashtra", "उत्तर प्रदेश": "Uttar Pradesh", "राजस्थान": "Rajasthan",
                     "गुजरात": "Gujarat", "बिहार": "Bihar", "मध्य प्रदेश": "Madhya Pradesh", "दिल्ली": "Delhi",
                     "उत्तराखंड": "Uttarakhand", "हिमाचल प्रदेश": "Himachal Pradesh", "पंजाब": "Punjab",
                     "हरियाणा": "Haryana", "कर्नाटक": "Karnataka", "केरळ": "Kerala", "केरल": "Kerala",
                     "तमिळनाडू": "Tamil Nadu", "गोवा": "Goa", "ओडिशा": "Odisha", "आसाम": "Assam", "असम": "Assam",
                     "पश्चिम बंगाल": "West Bengal", "छत्तीसगड": "Chhattisgarh", "छत्तीसगढ़": "Chhattisgarh",
                     "झारखंड": "Jharkhand", "तेलंगणा": "Telangana", "तेलंगाना": "Telangana", "आंध्र प्रदेश": "Andhra Pradesh"}


def http_get(url: str, timeout: float = 8) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def feed_ids() -> list[str]:
    """Alert identifiers in the national feed, newest first (served as RSS or rendered HTML)."""
    text = http_get(FEED_URL, timeout=10).decode("utf-8", "ignore")
    seen, ids = set(), []
    for i in re.findall(r"FetchXMLFile\?identifier=(\d+)", text):
        if i not in seen:
            seen.add(i)
            ids.append(i)
    return ids


def parse_cap(xml_text: str) -> dict[str, Any] | None:
    root = ET.fromstring(xml_text)
    get = lambda el, tag: (el.findtext(f"cap:{tag}", default="", namespaces=NS) or "").strip()  # noqa: E731
    infos = root.findall("cap:info", NS)
    if not infos or get(root, "status") != "Actual":
        return None
    info = next((i for i in infos if get(i, "language").upper().startswith("EN")), infos[0])
    areas = []
    for area in info.findall("cap:area", NS):
        areas += [a.strip() for a in re.split(r"[,;]", get(area, "areaDesc")) if a.strip()]
    expires = get(info, "expires")
    try:
        expires_at = int(datetime.fromisoformat(expires).timestamp())
    except ValueError:
        expires_at = int(time.time()) + 6 * 3600
    # English headline + area text, used to find districts named in "Heavy rain in Thane, Palghar..."
    english = " ".join(get(i, "headline") for i in infos if get(i, "language").upper().startswith("EN"))
    text = re.sub(r"[^a-z ]", " ", f"{english} {' '.join(areas)}".lower())
    return {"id": get(root, "identifier"), "sender": get(root, "sender"), "msg_type": get(root, "msgType"),
            "event": get(info, "event") or "Warning", "severity": get(info, "severity"),
            "areas": areas[:40], "text": " ".join(text.split())[:1500], "expires_at": expires_at}


def fetch_alert(identifier: str) -> dict[str, Any] | None:
    try:
        return parse_cap(http_get(CAP_URL.format(identifier), timeout=8).decode("utf-8", "ignore"))
    except Exception:
        return None


def norm_place(place: str) -> str:
    """'Thane', 'ठाणे', 'THANE DIST' -> 'thane' (spaces kept, for whole-word matching in alert text)."""
    place = " ".join(place.split())
    place = DEVANAGARI_STATES.get(place, place)
    place = " ".join(DEVANAGARI_CITIES.get(w.upper(), w).title() if re.search(r"[\u0900-\u097f]", w) else w
                     for w in place.split())
    words = re.sub(r"[^a-z ]", " ", to_latin(place).lower()).split()
    words = [w for w in words if w not in {"district", "dist", "city", "zilla", "jilha"}]
    joined = " ".join(words)
    return ALIASES.get(joined.replace(" ", ""), joined)


def covers(alert: dict[str, Any], place: str) -> bool:
    """True if the alert names this district or state (as an area, in its English text, or as the sender's state)."""
    place = norm_place(place)
    if not place:
        return False
    key = place.replace(" ", "")
    if key in {key_of(a) for a in alert["areas"]}:
        return True
    if key in STATE_KEYS and (key in key_of(alert.get("sender", "")) or key in alert.get("text", "").replace(" ", "")):
        return True
    if re.search(rf"\b{re.escape(place)}\b", alert.get("text", "")):
        return True
    # Spelling-tolerant match ("Sikr" from Devanagari vs "Sikar"), only against the district names listed.
    sk = skeleton(place)
    names = [re.sub(r"\s+district\b.*$", "", a.lower()).strip() for a in alert["areas"]]
    return len(sk) >= 3 and any(skeleton(n) == sk for n in names if n)


# ---------------- Storage ----------------

STATE_KEY = {"PK": "ALERTS#SACHET", "SK": "STATE"}
SUBS_KEY = {"PK": "ALERTS#SUBSCRIBERS", "SK": "ALL"}


def load_state(table: Any) -> dict[str, Any]:
    item = table.get_item(Key=STATE_KEY, ConsistentRead=True).get("Item") or {}
    active = json.loads(item.get("active", "[]"))
    return {"seen": list(item.get("seen", [])), "active": active, "polled_at": int(item.get("polled_at", 0))}


def poll(table: Any, send: Callable[[str, str], Any] | None = None, now: float | None = None,
         max_new: int = 100) -> dict[str, int]:
    """Read new alerts from SACHET into DynamoDB and push them to subscribers in covered districts."""
    now = int(now or time.time())
    state = load_state(table)
    seen = set(state["seen"])
    new_ids = [i for i in feed_ids() if i not in seen][:max_new]
    with ThreadPoolExecutor(max_workers=12) as pool:
        fetched = [a for a in pool.map(fetch_alert, new_ids) if a]
    active = [a for a in state["active"] if a["expires_at"] > now]
    known = {a["id"] for a in active}
    fresh = [a for a in fetched if a["expires_at"] > now and a["id"] not in known]
    active = (fresh + active)[:150]
    seen_list = (new_ids + state["seen"])[:400]
    table.put_item(Item={**STATE_KEY, "seen": seen_list, "active": json.dumps(active, ensure_ascii=False),
                         "polled_at": now})
    pushed = push(table, fresh, send, now) if send else 0
    return {"new": len(fresh), "active": len(active), "pushed": pushed}


def push(table: Any, alerts: list[dict[str, Any]], send: Callable[[str, str], Any], now: int) -> int:
    subs = json.loads((table.get_item(Key=SUBS_KEY).get("Item") or {}).get("by_place", "{}"))
    if not subs:
        return 0
    sent = 0
    for alert in alerts:
        base = alert["id"].split("_")[0]  # updates of one alert share this base: text each person once
        for place in sorted(p for p in subs if covers(alert, p)):
            for phone in subs[place]:
                if sent >= MAX_PUSH_PER_RUN:
                    return sent
                try:
                    table.put_item(Item={"PK": f"ALERTPUSH#{base}", "SK": phone, "expires_at": now + 3 * 86400},
                                   ConditionExpression="attribute_not_exists(PK)")
                except Exception:
                    continue  # already told this person about this alert
                try:
                    send(phone, format_alert(alert, subs_label(place), now))
                    sent += 1
                except Exception as exc:
                    print(json.dumps({"alert_push_error": str(exc)[:200]}))
    return sent


def subs_label(place: str) -> str:
    return STATE_KEYS.get(place.replace(" ", ""), place.title())


def set_subscription(table: Any, phone: str, place_key: str | None) -> None:
    import shared
    shared.retry(lambda: _set_subscription(table, phone, place_key))


def _set_subscription(table: Any, phone: str, place_key: str | None) -> None:
    import shared
    item, ver = shared.read(table, SUBS_KEY)
    subs = json.loads(item.get("by_place", "{}"))
    for k in list(subs):
        subs[k] = [p for p in subs[k] if p != phone]
        if not subs[k]:
            del subs[k]
    if place_key:
        subs.setdefault(place_key, []).append(phone)
    shared.write(table, SUBS_KEY, {"by_place": json.dumps(subs)}, ver)


# ---------------- Replies ----------------

def format_alert(alert: dict[str, Any], label: str, now: int, more: int = 0) -> str:
    until = datetime.fromtimestamp(alert["expires_at"], IST).strftime("%d %b %H:%M")
    sender = alert.get("sender", "")[:22]
    sev = f" ({alert['severity']})" if alert.get("severity") and alert["severity"] != "Unknown" else ""
    extra = f" +{more} more." if more else ""
    return f"OFFICIAL ALERT {label}: {alert['event']}{sev} till {until}.{extra} Emergency 112. Src NDMA SACHET/{sender}"


def place_from_pin(pin: str) -> tuple[str, str] | None:
    params = {"api-key": os.environ.get("DATA_GOV_API_KEY", ""), "format": "json", "limit": "1",
              "filters[pincode]": pin}
    url = f"https://api.data.gov.in/resource/{PIN_RESOURCE_ID}?{urllib.parse.urlencode(params)}"
    rows = json.loads(http_get(url)).get("records", [])
    if not rows:
        return None
    return rows[0]["districtname"].title(), rows[0]["statename"].title()


def answer(table: Any, place: str, now: float | None = None) -> str:
    now = int(now or time.time())
    state = load_state(table)
    if now - state["polled_at"] > STALE_SECONDS:
        try:  # the scheduler normally keeps this fresh; refresh inline if it has not run recently
            poll(table, None, now, max_new=40)
            state = load_state(table)
        except Exception:
            pass
    label = subs_label(norm_place(place))
    if not state["polled_at"] or now - state["polled_at"] > STALE_SECONDS:
        return f"Cannot verify current alerts for {label}: NDMA SACHET is unavailable. Try again later. Emergency 112."
    hits = [a for a in state["active"] if a["expires_at"] > now and covers(a, place)]
    if not hits:
        checked = datetime.fromtimestamp(state["polled_at"] or now, IST).strftime("%H:%M")
        return (f"No active official alert for {label} (NDMA SACHET, checked {checked}). "
                f"Get alerts by SMS: ALERT ON {label.upper()[:20]}. Emergency 112")
    hits.sort(key=lambda a: (-SEVERITY_RANK.get(a.get("severity", ""), 0), a["expires_at"]))
    return format_alert(hits[0], label, now, more=len(hits) - 1)


def handle(table: Any, phone: str, text: str, now: float | None = None) -> dict[str, Any] | None:
    words = [w for w in re.split(r"[\s,.;:!?/\-]+", (text or "").translate(INDIC_DIGITS).upper()) if w]
    if not words or not (set(words) & ALERT_WORDS):
        return None
    rest = [w for w in words if w not in ALERT_WORDS and w not in {"KYA", "HAI", "AAHE", "KAY", "ME", "MEIN",
                                                                    "MADHE", "FOR", "IN", "ANY", "आहे", "का", "मध्ये"}]
    turning_on = bool(set(rest) & ON_WORDS)
    if set(rest) & OFF_WORDS:
        set_subscription(table, phone, None)
        return {"intent": "ALERT_SUB", "reply": "Alerts stopped. Send ALERT ON <district> any time to start again."}
    rest = [w for w in rest if w not in ON_WORDS]
    if not rest:
        return {"intent": "ALERT", "reply": "Official disaster alerts: send ALERT THANE or ALERT 400601. "
                                            "To get them by SMS automatically: ALERT ON THANE"}
    place = " ".join(rest)
    if re.fullmatch(r"\d{6}", place):
        try:
            found = place_from_pin(place)
        except Exception:
            found = None
        if not found:
            return {"intent": "ALERT", "reply": f"PIN {place} not found. Send your district, e.g. ALERT THANE"}
        place = found[0]
    if turning_on:
        label = subs_label(norm_place(place))
        if phone.endswith("0000000000"):
            return {"intent": "ALERT_SUB", "reply": f"Demo: real phones that send ALERT ON {label.upper()} get "
                                                    "official alerts pushed by SMS when one is issued."}
        set_subscription(table, phone, norm_place(place))
        return {"intent": "ALERT_SUB", "reply": f"Subscribed: you will get NDMA/IMD official alerts for {label} "
                                                "by SMS. Stop: ALERT OFF. Emergency 112"}
    return {"intent": "ALERT", "reply": answer(table, place, now)}


def poll_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """EventBridge Scheduler entry point: refresh alerts and push to subscribers."""
    import app  # the worker module: same table and SMS sender as replies

    result = poll(app.ddb, lambda phone, msg: app.dispatch_sms(phone, msg, textbee_test=True))
    # The same schedule raises missed daily check-ins and late applications.
    import cases
    import checkin
    for name, sweep in (("checkins", checkin.sweep), ("late_cases", cases.sweep)):
        try:
            jobs = sweep(app.ddb)
            for job in jobs:
                app.send_scheduled(job)
            result[name] = len(jobs)
        except Exception as exc:  # one failing sweep must not stop the others
            result[name] = f"error: {str(exc)[:120]}"
    print(json.dumps({"alerts_poll": result}))
    return result
