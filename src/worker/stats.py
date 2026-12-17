"""Impact counters: one small DynamoDB item per day (plus an all-time item), and CloudWatch metrics.

Every answered message adds to counters such as how many questions were answered, what they were
about, which script people typed in, how fast and how cheaply they were answered. Nothing personal
is stored here: no phone numbers, no message text.

CloudWatch metrics are written with the Embedded Metric Format: a JSON line in the Lambda log that
CloudWatch turns into metrics, with no extra API calls and no extra IAM permissions.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))
NAMESPACE = "MissedCallCloud"
TOPICS = {
    "MANDI": "prices", "WEATHER": "weather", "ASK": "schemes", "HELP": "menu", "SAFE": "safety", "SOS": "safety",
    "WATER_REPORT": "community", "WATER_STATUS": "community", "TRAIN_REPORT": "community",
    "TRAIN_STATUS": "community", "RAIL": "community", "WATER": "community",
    "AIR": "air", "MSP": "msp", "CERTIFICATE": "certificates",
    "ALERT": "alerts", "ALERT_SUB": "alerts", "FRAUD": "rights", "WAGE": "rights", "RATION_HAQ": "rights",
    "PIN": "other", "FAKE_UNI": "rights", "SCAM_CHECK": "scams", "NUMBER_CHECK": "scams",
    "TRAIN": "trains", "TRAIN_NEXT": "trains", "TRAIN_LIVE": "trains",
    "CHECKIN": "checkin", "CHECKIN_OK": "checkin", "CHECKIN_MISSED": "checkin", "CASE": "deadlines", "CASE_LATE": "deadlines",
}


def script_of(text: str) -> str:
    if re.search(r"[ऀ-ॿ]", text or ""):
        return "devanagari"
    return "latin" if (text or "").strip() else "none"


def record(table: Any, trace: dict[str, Any], *, now: float | None = None) -> None:
    """Add one answered message to today's and the all-time counters. Never raises."""
    try:
        now = now or time.time()
        day = datetime.fromtimestamp(now, IST).strftime("%Y-%m-%d")
        real = str(trace.get("PK", "")).startswith("PRIVATE_TRACE")
        channel = str(trace.get("channel") or "EMULATOR")
        counters = {
            "answered": 1,
            "real_phone": 1 if real else 0,
            "web_demo": 0 if real else 1,
            "missed_call": 1 if channel == "MISSED_CALL" else 0,
            f"topic_{TOPICS.get(str(trace.get('intent')), 'other')}": 1,
            f"script_{script_of(str(trace.get('raw_query') or ''))}": 1,
            "one_sms": 1 if int(trace.get("segments", 1)) <= 1 else 0,
            "latency_ms_total": int(trace.get("latency_ms", 0)),
            "bedrock_answers": 1 if int(trace.get("tokens", 0)) > 0 else 0,
            "bedrock_tokens": int(trace.get("tokens", 0)),
            "cache_hits": 1 if trace.get("cache_hit") else 0,
            "sos_alerts": int(trace.get("sos_alerts", 0)),
            "scam_checks": 1 if trace.get("scam_risk") else 0,
            "scam_high": 1 if trace.get("scam_risk") == "HIGH" else 0,
            "scam_warnings": int(trace.get("scam_warnings", 0)),
            "checkins_ok": 1 if trace.get("intent") == "CHECKIN_OK" else 0,
            "checkins_missed": 1 if trace.get("intent") == "CHECKIN_MISSED" else 0,
            "family_alerts": int(trace.get("family_alerts", 0)),
            "cases_late": 1 if trace.get("intent") == "CASE_LATE" else 0,
            "cost_inr_micro": int(Decimal(str(trace.get("cost_inr", 0))) * 1_000_000),
        }
        names = {f"#k{i}": k for i, k in enumerate(counters)}
        values = {f":v{i}": v for i, v in enumerate(counters.values())}
        expression = "ADD " + ", ".join(f"#k{i} :v{i}" for i in range(len(counters)))
        for pk, ttl in ((f"STATS#{day}", int(now) + 90 * 86400), ("STATS#ALL", None)):
            extra_names, extra_values, set_ttl = {}, {}, ""
            if ttl:
                extra_names, extra_values, set_ttl = {"#ttl": "expires_at"}, {":ttl": ttl}, " SET #ttl = :ttl"
            table.update_item(Key={"PK": pk, "SK": "COUNTS"}, UpdateExpression=expression + set_ttl,
                              ExpressionAttributeNames={**names, **extra_names},
                              ExpressionAttributeValues={**values, **extra_values})
        print(json.dumps({
            "_aws": {"Timestamp": int(now * 1000), "CloudWatchMetrics": [{
                "Namespace": NAMESPACE, "Dimensions": [[]],
                "Metrics": [{"Name": "Answered", "Unit": "Count"}, {"Name": "ReplyLatency", "Unit": "Milliseconds"},
                            {"Name": "OneSmsReply", "Unit": "Count"}, {"Name": "BedrockTokens", "Unit": "Count"},
                            {"Name": "SosAlerts", "Unit": "Count"}, {"Name": "RealPhone", "Unit": "Count"}]}]},
            "Answered": 1, "ReplyLatency": counters["latency_ms_total"], "OneSmsReply": counters["one_sms"],
            "BedrockTokens": counters["bedrock_tokens"], "SosAlerts": counters["sos_alerts"],
            "RealPhone": counters["real_phone"], "topic": TOPICS.get(str(trace.get("intent")), "other"),
        }))
    except Exception as exc:  # counters must never stop a reply
        print(json.dumps({"stats_error": str(exc)[:200]}))
