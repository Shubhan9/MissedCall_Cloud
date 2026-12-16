"""MissedCall Cloud Ingest Lambda (Arm64, Python 3.12).

Routes:
  POST /webhook             public browser handset (never sends to a real number)
  POST /webhook/textbee     signed inbound SMS from the TextBee Android gateway
  POST /webhook/missedcall  missed call forwarded by the gateway phone (shared secret)

Normalizes E.164 numbers, applies atomic DynamoDB daily limits, enqueues to SQS
and returns HTTP 202 immediately.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import boto3

REGION = os.environ.get("AWS_REGION", "ap-south-1")
DDB_TABLE = os.environ["DDB_TABLE_NAME"]
SQS_QUEUE_URL = os.environ["SQS_QUEUE_URL"]
DEMO_EMULATOR_PHONE = "+910000000000"

# Browser emulator: limit per visitor IP, plus a global ceiling that bounds cost.
# A venue full of judges shares one Wi-Fi IP; the global cap below is the real cost guard.
EMULATOR_IP_DAILY_LIMIT = int(os.environ.get("EMULATOR_IP_DAILY_LIMIT", "400"))
EMULATOR_GLOBAL_DAILY_LIMIT = 5000
# Real phones (SMS through TextBee, or missed calls through the gateway phone).
TEXTBEE_TEST_DAILY_LIMIT = 60
OPEN_NUMBER_DAILY_LIMIT = 8
MISSED_CALL_DAILY_LIMIT = 20
SOS_DAILY_LIMIT = 5
INDIAN_MOBILE = re.compile(r"\+91[6-9]\d{9}")

# Initialized outside handler for Lambda warm-start reuse
ddb = boto3.resource("dynamodb", region_name=REGION).Table(DDB_TABLE)
sqs = boto3.client("sqs", region_name=REGION)


def normalize_e164(raw_phone: str) -> str:
    """Normalize Indian phone numbers to +91XXXXXXXXXX E.164 format."""
    digits = re.sub(r"\D", "", raw_phone or "")
    if not digits:
        return DEMO_EMULATOR_PHONE
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) == 11 and digits.startswith("0"):
        return f"+91{digits[1:]}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    return f"+{digits}"


def normalize_command(text: str) -> str:
    return " ".join(str(text or "").upper().split()).rstrip("?.! ")


def json_response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type,x-api-key",
        },
        "body": json.dumps(body),
    }


def demo_open_until() -> int:
    try:
        return int(os.environ.get("DEMO_OPEN_UNTIL") or 0)
    except ValueError:
        return 0


def real_number_policy(phone_e164: str, command: str) -> tuple[str, int] | None:
    """Return (rate-limit key prefix, daily limit) for a real phone, or None if not allowed.

    The approved test phone is always allowed. Any Indian mobile is allowed while
    the demo window (DEMO_OPEN_UNTIL, epoch seconds) is open, so judges can use
    their own phones. SOS gets its own small bucket so it is never blocked by
    ordinary queries.
    """
    is_test = bool(os.environ.get("TEXTBEE_TEST_PHONE")) and phone_e164 == os.environ.get("TEXTBEE_TEST_PHONE")
    is_open = time.time() < demo_open_until() and bool(INDIAN_MOBILE.fullmatch(phone_e164))
    if not (is_test or is_open):
        return None
    if command == "SOS" or command.startswith("SOS "):
        return "RATE#SOS", SOS_DAILY_LIMIT
    if is_test:
        return "RATE#TEXTBEE_TEST", TEXTBEE_TEST_DAILY_LIMIT
    return "RATE#OPEN", OPEN_NUMBER_DAILY_LIMIT


def increment_counter(key: str, limit: int) -> tuple[bool, int]:
    """Atomically increment a daily counter in DynamoDB and report whether it is within limit."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    resp = ddb.update_item(
        Key={"PK": key, "SK": f"DAY#{today}"},
        UpdateExpression="ADD query_count :inc SET expires_at = if_not_exists(expires_at, :ttl)",
        ExpressionAttributeValues={":inc": 1, ":ttl": int(time.time()) + 2 * 86400},
        ReturnValues="UPDATED_NEW",
    )
    count = int(resp["Attributes"]["query_count"])
    return count <= limit, count


def verify_textbee_signature(event: dict[str, Any], raw_body: str) -> str | None:
    """Return the verified body text, or None when the signature is missing or wrong."""
    secret = os.environ.get("TEXTBEE_WEBHOOK_SECRET", "")
    signature_header = (event.get("headers") or {}).get("x-textbee-signature", "")
    if not secret or not signature_header:
        return None
    try:
        body = base64.b64decode(raw_body, validate=True) if event.get("isBase64Encoded") else raw_body.encode()
        parts = dict(part.strip().split("=", 1) for part in signature_header.split(","))
        timestamp = parts["t"]
        signature = parts["v1"].encode("ascii")
        if abs(time.time() - int(timestamp)) > 300:
            return None
        expected = hmac.digest(secret.encode(), timestamp.encode() + b"." + body, "sha256").hex().encode()
        if not hmac.compare_digest(expected, signature):
            return None
        return body.decode()
    except (AttributeError, KeyError, ValueError):
        return None


def verify_missedcall_secret(event: dict[str, Any]) -> bool:
    secret = os.environ.get("MISSEDCALL_SECRET", "")
    supplied = (event.get("headers") or {}).get("x-missedcall-secret", "")
    return bool(secret) and bool(supplied) and hmac.compare_digest(secret.encode(), supplied.encode())


def enqueue(job: dict[str, Any]) -> dict[str, Any]:
    trace_id = uuid.uuid4().hex[:12]
    job = {"trace_id": trace_id, "ingested_at": int(time.time() * 1000), **job}
    resp = sqs.send_message(QueueUrl=SQS_QUEUE_URL, MessageBody=json.dumps(job))
    return json_response(202, {"status": "QUEUED", "trace_id": trace_id, "sqs_message_id": resp.get("MessageId", "")})


def rate_limited(limit: int, count: int) -> dict[str, Any]:
    return json_response(429, {"error": "Daily query limit exceeded", "limit": limit, "count": count})


def handle_textbee(event: dict[str, Any], raw_body: str) -> dict[str, Any]:
    body = verify_textbee_signature(event, raw_body)
    if body is None:
        return json_response(401, {"error": "Invalid signature"})
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return json_response(400, {"error": "Invalid JSON payload"})
    if not isinstance(payload, dict):
        return json_response(400, {"error": "Expected a JSON object"})

    phone_e164 = normalize_e164(str(payload.get("sender", "")))
    sms_id = payload.get("smsId")
    command = normalize_command(payload.get("message", ""))
    if (
        payload.get("webhookEvent") != "MESSAGE_RECEIVED"
        or not os.environ.get("TEXTBEE_DEVICE_ID")
        or payload.get("deviceId") != os.environ["TEXTBEE_DEVICE_ID"]
        or not isinstance(sms_id, str)
        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", sms_id)
        or not command
    ):
        return json_response(200, {"status": "IGNORED"})
    policy = real_number_policy(phone_e164, command)
    if policy is None:
        return json_response(200, {"status": "IGNORED"})
    prefix, limit = policy
    allowed, count = increment_counter(f"{prefix}#{phone_e164}", limit)
    if not allowed:
        return rate_limited(limit, count)
    return enqueue({
        "phone": phone_e164, "channel": "SMS", "text": command[:600], "lang": "auto",
        "simulate_rupee_trap": False, "textbee_sms_id": sms_id,
    })


def handle_missed_call(event: dict[str, Any], raw_body: str) -> dict[str, Any]:
    """Missed call forwarded by the gateway Android phone (MacroDroid HTTP request)."""
    if not verify_missedcall_secret(event):
        return json_response(401, {"error": "Invalid secret"})
    try:
        payload = json.loads(raw_body or "{}")
    except json.JSONDecodeError:
        return json_response(400, {"error": "Invalid JSON payload"})
    if not isinstance(payload, dict):
        return json_response(400, {"error": "Expected a JSON object"})
    phone_e164 = normalize_e164(str(payload.get("caller") or payload.get("From") or ""))
    if phone_e164 == DEMO_EMULATOR_PHONE or real_number_policy(phone_e164, "") is None:
        return json_response(200, {"status": "IGNORED"})
    allowed, count = increment_counter(f"RATE#MISSEDCALL#{phone_e164}", MISSED_CALL_DAILY_LIMIT)
    if not allowed:
        return rate_limited(MISSED_CALL_DAILY_LIMIT, count)
    missedcall_id = uuid.uuid4().hex
    return enqueue({
        "phone": phone_e164, "channel": "MISSED_CALL", "text": "", "lang": "auto",
        "simulate_rupee_trap": False, "missedcall_id": missedcall_id,
    })


def handle_emulator(event: dict[str, Any], raw_body: str) -> dict[str, Any]:
    """Public browser handset. It can never choose which real number receives an SMS."""
    try:
        payload = json.loads(raw_body or "{}")
    except json.JSONDecodeError:
        return json_response(400, {"error": "Invalid JSON payload"})
    if not isinstance(payload, dict):
        return json_response(400, {"error": "Expected a JSON object"})

    channel = str(payload.get("channel") or "EMULATOR").upper()
    if channel not in {"MISSED_CALL", "EMULATOR"}:
        channel = "EMULATOR"
    text = str(payload.get("text") or "").strip() or ("MISSED_CALL_1" if channel == "MISSED_CALL" else "HELP")
    lang = str(payload.get("lang") or "auto").strip()
    if lang not in {"auto", "mr-latn", "hi-latn", "en", "mr-deva", "hi-deva"}:
        lang = "auto"

    source_ip = event.get("requestContext", {}).get("http", {}).get("sourceIp", "unknown")
    allowed, count = increment_counter(f"RATE#EMULATOR_IP#{source_ip}", EMULATOR_IP_DAILY_LIMIT)
    if not allowed:
        return rate_limited(EMULATOR_IP_DAILY_LIMIT, count)
    allowed, count = increment_counter("RATE#EMULATOR_ALL", EMULATOR_GLOBAL_DAILY_LIMIT)
    if not allowed:
        return rate_limited(EMULATOR_GLOBAL_DAILY_LIMIT, count)

    # An optional session id lets the browser keep SAFE contacts and follow-ups per visitor
    # without ever touching a real number.
    session = re.sub(r"[^a-zA-Z0-9]", "", str(payload.get("session") or ""))[:24]
    return enqueue({
        "phone": DEMO_EMULATOR_PHONE, "channel": channel, "text": text[:600], "lang": lang,
        "simulate_rupee_trap": bool(payload.get("simulate_rupee_trap", False)),
        **({"session": session} if session else {}),
    })


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    method = event.get("requestContext", {}).get("http", {}).get("method", "POST")
    if method == "OPTIONS":
        return json_response(200, {"status": "ok"})
    raw_body = event.get("body") or "{}"
    route = event.get("routeKey")
    if route == "POST /webhook/textbee":
        return handle_textbee(event, raw_body)
    if route == "POST /webhook/missedcall":
        if event.get("isBase64Encoded"):
            raw_body = base64.b64decode(raw_body).decode()
        return handle_missed_call(event, raw_body)
    if event.get("isBase64Encoded"):
        raw_body = base64.b64decode(raw_body).decode()
    return handle_emulator(event, raw_body)
