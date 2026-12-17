"""MissedCall Cloud Worker Lambda (Arm64, Python 3.12).

Consumes SQS messages, checks DynamoDB TTL cache, resolves grounded Bharat OS
applets, synthesizes concise vernacular replies via Amazon Bedrock Nova Micro
(APAC cross-region inference profile), enforces the deterministic GSM-7/UCS-2
guard, dispatches SMS via the Dual-Mode Telecom Strategy, and logs live
telemetry traces to DynamoDB.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import ClientError

from applets import FOLLOWUP_ALIASES, SCHEME_COMMANDS, build_deterministic_fallback_reply, classify_intent, resolve_applet_data
from gsm_guard import sanitize_and_fit_sms
import alerts
import community
import facts
import rights
import scam
import checkin
import cases
import safety
import stats
import trains
import understand

REGION = os.environ.get("AWS_REGION", "ap-south-1")
DDB_TABLE = os.environ["DDB_TABLE_NAME"]
BEDROCK_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "apac.amazon.nova-micro-v1:0")
SMS_MODE = os.environ.get("SMS_MODE", "EMULATOR_ONLY")  # EMULATOR_ONLY | TEXTBEE_P2P | SNS_DLT

# Initialized outside handler for Lambda warm-start reuse
ddb = boto3.resource("dynamodb", region_name=REGION).Table(DDB_TABLE)
bedrock = boto3.client("bedrock-runtime", region_name=REGION)
sns = boto3.client("sns", region_name=REGION)


def mask_phone(phone: str) -> str:
    if len(phone) <= 6:
        return "****"
    return f"{phone[:3]}****{phone[-4:]}"


def invoke_nova_micro(
    user_query: str,
    grounded_data: dict[str, Any],
    lang_mode: str = "mr-latn",
) -> tuple[str, int, int, int]:
    """Keep structured market facts deterministic, including market and full date."""
    intent = "MANDI" if "modal_price" in grounded_data else "ASK"
    return build_deterministic_fallback_reply(intent, grounded_data, lang_mode), 0, 0, 0


def dispatch_sms(phone_e164: str, message: str, *, textbee_test: bool = False) -> str:
    """Dual-Mode Telecom Strategy: SNS_DLT | TEXTBEE_P2P | EMULATOR_ONLY."""
    if SMS_MODE == "SNS_DLT" and not textbee_test:
        sns.publish(
            PhoneNumber=phone_e164,
            Message=message,
            MessageAttributes={
                "AWS.SNS.SMS.SMSType": {"DataType": "String", "StringValue": "Transactional"},
                "AWS.MM.SMS.EntityId": {"DataType": "String", "StringValue": os.environ["DLT_ENTITY_ID"]},
                "AWS.MM.SMS.TemplateId": {"DataType": "String", "StringValue": os.environ["DLT_TEMPLATE_ID"]},
            },
        )
        return "SENT_SNS_DLT"

    if textbee_test:
        endpoint = os.environ.get("TEXTBEE_SEND_URL") or "https://api.textbee.dev/api/v1/gateway/send-sms"
        body = json.dumps({
            "recipients": [phone_e164],
            "message": message,
            "deviceId": os.environ["TEXTBEE_DEVICE_ID"],
        }).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=body,
            headers={
                "x-api-key": os.environ["TEXTBEE_API_KEY"],
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            return f"ACCEPTED_TEXTBEE_{resp.status}"

    return "EMULATOR_ONLY"


def estimate_aws_cost_inr(cache_hit: bool, in_tokens: int, out_tokens: int) -> Decimal:
    """Estimate per-query AWS serverless cost in INR (1 USD = 85 INR)."""
    base_aws_inr = Decimal("0.00054")  # API GW + SQS + Lambda Arm64 + DDB
    if cache_hit:
        return base_aws_inr
    bedrock_usd = (Decimal(in_tokens) * Decimal("0.000000035")) + (
        Decimal(out_tokens) * Decimal("0.00000014")
    )
    bedrock_inr = bedrock_usd * Decimal("85")
    return (base_aws_inr + bedrock_inr).quantize(Decimal("0.00001"))


def inject_rupee_trap(text: str) -> str:
    """Ensure raw LLM text contains Unicode '₹' U+20B9 and >67 chars to prove the 2-segment trap."""
    trapped = text.replace("Rs ", "₹").replace("Rs", "₹")
    if "₹" not in trapped:
        trapped = f"₹ {trapped}"
    if len(trapped) < 75:
        trapped = f"{trapped} Kalpeksha +₹120. Pudhche update sathi SMS pathva."
    return trapped


def claim_dispatch(source_id: str) -> bool:
    """Idempotency: return False if this inbound SMS or missed call was already answered."""
    try:
        ddb.put_item(
            Item={"PK": f"TEXTBEE#{source_id}", "SK": "DISPATCH", "expires_at": int(time.time()) + 31 * 86400},
            ConditionExpression="attribute_not_exists(PK)",
        )
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return False


def handle_safety(job: dict[str, Any], phone: str, command: str, source_id: str | None,
                  via_missed_calls: bool, t0: float) -> None:
    """SAFE / SOS path: no cache, no LLM. Reply to the user and alert trusted contacts."""
    if source_id and not claim_dispatch(source_id):
        return
    result = safety.handle(ddb, phone, command, session=job.get("session"), via_missed_calls=via_missed_calls)
    send_direct(job, phone, result, source_id, t0, "DDB_SAFE",
                raw_query="3 MISSED CALLS" if via_missed_calls else command)


def send_direct(job: dict[str, Any], phone: str, result: dict[str, Any], source_id: str | None, t0: float,
                ddb_step: str | None, raw_query: str) -> None:
    """Reply without cache or LLM (menu, SAFE/SOS, community reports), alert any contacts, and trace it."""
    trace_id = job.get("trace_id") or uuid.uuid4().hex[:12]
    real_phone = bool(source_id)
    result.setdefault("fanout", [])
    fanout_status = []
    for number, message in result["fanout"]:
        if not real_phone:
            fanout_status.append("EMULATOR_ONLY")  # the public browser demo never texts real numbers
            continue
        try:
            fanout_status.append(dispatch_sms(number, str(sanitize_and_fit_sms(message)["text"]), textbee_test=True))
        except Exception:
            fanout_status.append("DISPATCH_ERROR")
    sms_pkg = sanitize_and_fit_sms(result["reply"])
    try:
        delivery_status = dispatch_sms(phone, str(sms_pkg["text"]), textbee_test=real_phone)
    except Exception:
        delivery_status = "DISPATCH_ERROR_FALLBACK"
    now_epoch = int(time.time())
    tokens = int(result.get("tokens", 0))
    entry = ["EVENTBRIDGE", "LAMBDA"] if job.get("channel") == "SCHEDULED" else ["API_GW", "SQS", "LAMBDA"]
    steps = entry + (["BEDROCK"] if tokens else []) + ([ddb_step] if ddb_step else [])
    kind = result.get("fanout_kind")
    warnings = kind == "SCAM_WARNING"
    if result["fanout"]:
        steps.append({"SCAM_WARNING": "SCAM_WARNING", "CHECKIN": "FAMILY_SMS"}.get(kind, "SOS_FANOUT"))
    steps.extend(["GSM_GUARD", "SMS_OUT"])
    trace_item = {
        "PK": f"{'PRIVATE_TRACE' if real_phone else 'TRACE'}#{datetime.now(timezone.utc).strftime('%Y-%m-%d')}",
        "SK": f"TS#{int(time.time() * 1000)}#{trace_id[:8]}",
        "trace_id": trace_id,
        "channel": job.get("channel", "EMULATOR"),
        "phone_masked": mask_phone(phone),
        "raw_query": raw_query,
        "intent": result["intent"],
        "reply": sms_pkg["text"],
        "cache_hit": False,
        "encoding": sms_pkg["encoding"],
        "units": sms_pkg["units"],
        "segments": sms_pkg["segments"],
        "raw_encoding": sms_pkg["raw_encoding"],
        "raw_segments": sms_pkg["raw_segments"],
        "saved_segments_vs_raw": sms_pkg["saved_segments_vs_raw"],
        "tokens": tokens,
        "latency_ms": max(1, int((time.time() - t0) * 1000)),
        "cost_inr": estimate_aws_cost_inr(not tokens, tokens, 0),
        "status": delivery_status,
        "sos_alerts": 0 if kind else len(result["fanout"]),
        "family_alerts": len(result["fanout"]) if kind == "CHECKIN" else 0,
        "scam_warnings": len(result["fanout"]) if warnings else 0,
        **({"scam_risk": result["scam_risk"], "scam_type": result["scam_type"]} if "scam_risk" in result else {}),
        "sos_alert_status": fanout_status,
        "pipeline_steps": steps,
        "expires_at": now_epoch + 604800,
    }
    ddb.put_item(Item=trace_item)
    stats.record(ddb, trace_item)


def handler(event: dict[str, Any], context: Any) -> dict[str, int]:
    for record in event.get("Records", []):
        t0 = time.time()
        job = json.loads(record["body"])
        trace_id = job.get("trace_id") or str(uuid.uuid4())[:12]
        phone = job["phone"]
        textbee_sms_id = job.get("textbee_sms_id")
        channel = job.get("channel", "EMULATOR")
        raw_text = job.get("text", "KANDA LASALGAON").strip()
        lang_mode = job.get("lang", "mr-latn")
        simulate_rupee_trap = bool(job.get("simulate_rupee_trap", False))
        allow_unicode = lang_mode.endswith("-deva")

        # Replies to real phones (SMS or missed call) go out through the gateway phone.
        missedcall_id = job.get("missedcall_id")
        if missedcall_id:
            textbee_sms_id = missedcall_id
        via_missed_calls = False
        if missedcall_id:
            calls_in_window = safety.record_missed_call(ddb, phone)
            if calls_in_window >= safety.SOS_MISSED_CALLS:
                raw_text, via_missed_calls = "SOS", True
            elif calls_in_window > 1:
                # Probably the start of an SOS pattern: stay silent instead of sending another reply.
                continue
            else:
                # With daily check-in on, one missed call means "I am OK today".
                checked = checkin.mark_missed_call(ddb, phone)
                if checked:
                    if claim_dispatch(textbee_sms_id):
                        job["channel"] = "MISSED_CALL"
                        send_direct(job, phone, checked, textbee_sms_id, t0, "DDB_CHECKIN", "MISSED CALL")
                    continue
                # A missed call refreshes the caller's last price or weather query; new callers get HELP.
                last = ddb.get_item(Key={"PK": f"PROFILE#{phone}", "SK": "LAST"}).get("Item") or {}
                raw_text = str(last.get("command") or "HELP")
        command_upper = " ".join(raw_text.upper().split()).rstrip("?.! ")
        if safety.is_safety_command(command_upper):
            handle_safety(job, phone, command_upper, textbee_sms_id, via_missed_calls, t0)
            continue
        if not via_missed_calls:
            care = (checkin.handle(ddb, phone, command_upper, session=job.get("session"))
                    or cases.handle(ddb, phone, command_upper, session=job.get("session")))
            if care:
                if not textbee_sms_id or claim_dispatch(textbee_sms_id):
                    step = "DDB_CHECKIN" if care["intent"].startswith("CHECKIN") else "DDB_CASES"
                    send_direct(job, phone, care, textbee_sms_id, t0, step, raw_text)
                continue
            real = bool(textbee_sms_id)
            verdict = scam.handle(ddb, phone, raw_text, real,
                                  reporter_key=phone if real else f"web:{job.get('session') or trace_id}")
            if verdict:
                if not textbee_sms_id or claim_dispatch(textbee_sms_id):
                    send_direct(job, phone, verdict, textbee_sms_id, t0, "DDB_SCAM", raw_text)
                continue
        menu = understand.menu_reply(raw_text)
        if menu:
            if not textbee_sms_id or claim_dispatch(textbee_sms_id):
                send_direct(job, phone, {"intent": "HELP", "reply": menu}, textbee_sms_id, t0, None, raw_text)
            continue
        train = trains.handle(ddb, raw_text)
        if train:
            if not textbee_sms_id or claim_dispatch(textbee_sms_id):
                send_direct(job, phone, train, textbee_sms_id, t0, "DDB_TRAINS", raw_text)
            continue
        fact = alerts.handle(ddb, phone, raw_text) or rights.handle(ddb, raw_text) or facts.handle(ddb, raw_text)
        if fact:
            if not textbee_sms_id or claim_dispatch(textbee_sms_id):
                step = {"AIR": "DDB_AQI", "ALERT": "DDB_ALERTS", "ALERT_SUB": "DDB_ALERTS", "PIN": "DDB_AQI"}.get(fact["intent"])
                send_direct(job, phone, fact, textbee_sms_id, t0, step, raw_text)
                if textbee_sms_id and fact["intent"] == "AIR" and not via_missed_calls:
                    # A later missed call refreshes this city's air quality, like prices and weather.
                    ddb.put_item(Item={"PK": f"PROFILE#{phone}", "SK": "LAST", "command": raw_text,
                                       "expires_at": int(time.time()) + 90 * 86400})
            continue
        report = community.handle(ddb, phone, raw_text, session=job.get("session"))
        if report:
            if not textbee_sms_id or claim_dispatch(textbee_sms_id):
                send_direct(job, phone, report, textbee_sms_id, t0, "DDB_REPORTS", raw_text)
            continue
        # Free-form price/weather messages in any script become commands; everything else is unchanged.
        original_text = raw_text  # what the person typed, shown in traces and counted by script
        raw_text = understand.normalize(raw_text)

        now_epoch = int(time.time())
        scheme = SCHEME_COMMANDS.get(raw_text) if textbee_sms_id else None
        route_text = f"CHAT {raw_text}" if scheme else raw_text
        conversation_key = {"PK": f"CONVERSATION#{phone}", "SK": "SCHEME"}
        remember_topic = bool(textbee_sms_id)
        if textbee_sms_id and raw_text in FOLLOWUP_ALIASES:
            conversation = ddb.get_item(Key=conversation_key, ConsistentRead=True).get("Item") or {}
            if conversation.get("expires_at", 0) <= now_epoch:
                conversation = {}
            topic = conversation.get("scheme", "NONE")
            question = FOLLOWUP_ALIASES[raw_text]
            route_text = f"FOLLOWUP {topic} {question}"
            remember_topic = False
            location = question.removeprefix("WHAT ABOUT ")
            if topic == "MANDI" and question in {"WHEN", "HOW MUCH"} and conversation.get("command"):
                route_text = conversation["command"]
            elif topic == "MANDI" and question.startswith("WHAT ABOUT ") and location in {"PUNE", "VASHI", "LASALGAON"} and conversation.get("commodity"):
                route_text = f"{conversation['commodity']} {location}"
                remember_topic = True
            elif topic == "RAIL" and question.startswith("WHAT ABOUT ") and location in {"HARBOUR", "CENTRAL"}:
                route_text = f"RAIL {location}"
                remember_topic = True
        route = classify_intent(route_text, channel)
        intent = route["intent"]
        cache_pk = route["cache_pk"]
        cache_sk = f"LANG#{lang_mode}#{'SOURCE_V4' if intent == 'ASK' else 'SOURCE_V2'}"
        if intent == "MANDI" and os.environ.get("DATA_GOV_API_KEY"):
            cache_sk += "#AGMARKNET"
        mandi_record = None

        cached = None
        if not simulate_rupee_trap:
            cached = ddb.get_item(Key={"PK": cache_pk, "SK": cache_sk}).get("Item")

        if (
            cached
            and int(cached.get("expires_at", 0)) > now_epoch
            and (intent != "MANDI" or cached.get("mandi_record"))
        ):
            mandi_record = cached.get("mandi_record")
            sms_pkg = {
                "text": cached["sms_text"],
                "encoding": cached["encoding"],
                "units": int(cached.get("units", len(cached["sms_text"]))),
                "segments": int(cached.get("segments", 1)),
                "raw_encoding": cached.get("raw_encoding", cached["encoding"]),
                "raw_segments": int(cached.get("raw_segments", 1)),
                "saved_segments_vs_raw": int(cached.get("saved_segments_vs_raw", 0)),
            }
            raw_llm_reply = cached.get("raw_llm_reply", cached["sms_text"])
            cache_hit = True
            tokens_used = 0
            in_tokens = 0
            out_tokens = 0
            pipeline_steps = ["API_GW", "SQS", "LAMBDA", "DDB_HIT", "GSM_GUARD", "SMS_OUT"]
        else:
            assistant_result = None
            bedrock_used = False
            tokens_used, in_tokens, out_tokens = 0, 0, 0
            query = route["params"].get("query", "")
            if intent == "ASK" and not query.startswith("FOLLOWUP "):
                from assistant import answer_free_text
                assistant_result = answer_free_text(raw_text, lang_mode)
                raw_llm_reply = assistant_result["reply"]
                in_tokens, out_tokens = assistant_result["in_tokens"], assistant_result["out_tokens"]
                tokens_used = in_tokens + out_tokens
                if "get_weather" in assistant_result["tools_used"]:
                    route["ttl_seconds"] = 10800
                elif "get_mandi_price" in assistant_result["tools_used"]:
                    route["ttl_seconds"] = 21600
                # Only show Bedrock in the pipeline when the model actually answered (not the offline fallback).
                bedrock_used = tokens_used > 0
                # Input script wins over the emulator's default language hint.
                allow_unicode = any("\u0900" <= ch <= "\u097f" for ch in raw_llm_reply)
                grounded_data = {"source": "ASSISTANT_GROUNDED" if assistant_result["grounded"] else "UNAVAILABLE"}
            else:
                grounded_data = resolve_applet_data(route)
                raw_llm_reply = build_deterministic_fallback_reply(intent, grounded_data, lang_mode)
                allow_unicode = any("\u0900" <= ch <= "\u097f" for ch in raw_llm_reply)
            if intent == "MANDI":
                mandi_record = {
                    field: str(grounded_data[field])
                    for field in ("source", "market", "commodity", "arrival_date", "modal_price")
                    if grounded_data.get(field) is not None
                }

            if simulate_rupee_trap and not allow_unicode and grounded_data.get("source") != "UNAVAILABLE":
                raw_llm_reply = raw_llm_reply.replace("Rs", "₹")

            sms_pkg = sanitize_and_fit_sms(raw_llm_reply, allow_unicode=allow_unicode)
            cache_hit = False
            pipeline_steps = ["API_GW", "SQS", "LAMBDA", "DDB_MISS"]
            if bedrock_used:
                pipeline_steps.append("BEDROCK")
            if assistant_result and assistant_result["guardrail"] != "SKIPPED":
                pipeline_steps.append("GUARDRAIL")
            pipeline_steps.extend(["GSM_GUARD", "SMS_OUT"])

            if (
                not simulate_rupee_trap
                and grounded_data.get("source") != "UNAVAILABLE"
            ):
                cache_item = {
                    "PK": cache_pk,
                    "SK": cache_sk,
                    "sms_text": sms_pkg["text"],
                    "encoding": sms_pkg["encoding"],
                    "units": sms_pkg["units"],
                    "segments": sms_pkg["segments"],
                    "raw_encoding": sms_pkg["raw_encoding"],
                    "raw_segments": sms_pkg["raw_segments"],
                    "saved_segments_vs_raw": sms_pkg["saved_segments_vs_raw"],
                    "raw_llm_reply": raw_llm_reply,
                    "source_ts": now_epoch,
                    "expires_at": now_epoch + int(route["ttl_seconds"]),
                }
                if mandi_record:
                    cache_item["mandi_record"] = mandi_record
                ddb.put_item(Item=cache_item)

        if textbee_sms_id:
            if not claim_dispatch(textbee_sms_id):
                continue
            if intent in {"MANDI", "WEATHER"}:
                ddb.put_item(Item={"PK": f"PROFILE#{phone}", "SK": "LAST", "command": route["normalized_query"],
                                   "expires_at": now_epoch + 90 * 86400})
            topic = scheme or (intent if intent in {"MANDI", "RAIL", "WATER"} else None)
            if remember_topic and topic:
                context_item = {
                    **conversation_key, "scheme": topic, "expires_at": now_epoch + 1800,
                    "command": route["normalized_query"],
                }
                if intent == "MANDI":
                    context_item["commodity"] = route["params"]["commodity"]
                ddb.put_item(Item=context_item)
        try:
            delivery_status = dispatch_sms(phone, str(sms_pkg["text"]), textbee_test=bool(textbee_sms_id))
        except Exception:
            delivery_status = "DISPATCH_ERROR_FALLBACK"

        latency_ms = max(1, int((time.time() - t0) * 1000))
        cost_inr = estimate_aws_cost_inr(cache_hit, in_tokens, out_tokens)
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        epoch_ms = int(time.time() * 1000)

        trace_item = {
                "PK": f"{'PRIVATE_TRACE' if textbee_sms_id else 'TRACE'}#{today_str}",
                "SK": f"TS#{epoch_ms}#{trace_id[:8]}",
                "trace_id": trace_id,
                "channel": channel,
                "phone_masked": mask_phone(phone),
                "raw_query": original_text or raw_text or route["normalized_query"],
                "intent": intent,
                "reply": sms_pkg["text"],
                "raw_llm_reply": raw_llm_reply,
                "cache_hit": cache_hit,
                "encoding": sms_pkg["encoding"],
                "units": sms_pkg["units"],
                "segments": sms_pkg["segments"],
                "raw_encoding": sms_pkg["raw_encoding"],
                "raw_segments": sms_pkg["raw_segments"],
                "saved_segments_vs_raw": sms_pkg["saved_segments_vs_raw"],
                "tokens": tokens_used,
                "latency_ms": latency_ms,
                "cost_inr": cost_inr,
                "status": delivery_status,
                "pipeline_steps": pipeline_steps,
                **({"mandi_record": mandi_record} if mandi_record else {}),
                "expires_at": now_epoch + 604800,  # 7-day TTL
        }
        ddb.put_item(Item=trace_item)
        stats.record(ddb, trace_item)

    return {"statusCode": 200}


def send_scheduled(job: dict[str, Any]) -> None:
    """Send one message raised by a scheduled sweep (missed check-in, late application) and trace it.

    Browser sessions are traced like any browser reply and never text a real number.
    """
    step = "DDB_CHECKIN" if job["result"]["intent"].startswith("CHECKIN") else "DDB_CASES"
    send_direct({"channel": "SCHEDULED"}, job["phone"], job["result"], "SCHEDULED" if job["real"] else None,
                time.time(), step, "SCHEDULED CHECK")
