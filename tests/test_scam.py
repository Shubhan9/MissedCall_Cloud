import json
from unittest.mock import patch

import pytest

from fakes import FakeTable, load

load("gsm_guard", "src/worker/gsm_guard.py")
load("community", "src/worker/community.py")
scam = load("scam", "src/worker/scam.py")
worker = load("worker_app_s", "src/worker/app.py")
telemetry = load("telemetry_app_s", "src/telemetry/app.py")
from gsm_guard import measure_raw_sms  # noqa: E402

NOW = 1797400000
ELEC_1 = ("Dear Consumer your electricity power will be disconnected tonight at 9.30pm from electricity office because "
          "your previous month bill was not updated. Please immediately contact our electricity officer 9876543210")
ELEC_2 = ("DEAR CUSTOMER YOUR ELECTRICITY CONNECTION WILL BE CUT TODAY AT 9:30 PM AS LAST MONTH BILL IS NOT UPDATED. "
          "CALL ELECTRICITY OFFICER 8765432109 IMMEDIATELY")


def one_sms(text):
    return measure_raw_sms(text + " -MCC") == {**measure_raw_sms(text + " -MCC"), "encoding": "GSM-7", "segments": 1}


@pytest.mark.parametrize("text,kind", [
    (ELEC_1, "ELECTRICITY"), (ELEC_2, "ELECTRICITY"),
    ("PM Kisan eKYC pending. Your Rs 6000 installment will stop. Download PM Kisan Yojana.apk from bit.ly/pmk and update today", "PM_KISAN"),
    ("Congratulations! You have won Rs 25,00,000 in KBC lottery. To claim call 9123456780 on WhatsApp", "PRIZE"),
    ("Your SBI account will be blocked today. Update KYC at sbi-kyc-update.xyz immediately", "KYC"),
    ("Your parcel is held at customs due to illegal items. CBI case registered against your Aadhaar. Call 9988776655", "ARREST"),
    ("Part time job: earn Rs 3000 per day by liking YouTube videos. WhatsApp 9000011111", "JOB"),
    ("Install the app from this link to get your electricity refund: tinyurl.com/x1 today", "APK"),
])
def test_known_scams_are_high_risk_one_sms(text, kind):
    result = scam.handle(FakeTable(), "+919800000001", text, True, now=NOW, use_ai=False)
    assert result["scam_type"] == kind and result["scam_risk"] == "HIGH"
    assert result["reply"].startswith("SCAM ALERT") and "1930" in result["reply"] and one_sms(result["reply"])


@pytest.mark.parametrize("text", [
    "Dear customer, your OTP for login is 482910. Do not share it with anyone. -SBI",
    "Your electricity bill of Rs 1240 is due on 20-12-2026. Pay at mahadiscom.in or your nearest office. MSEDCL",
])
def test_genuine_looking_messages_are_never_called_safe(text):
    reply = scam.handle(FakeTable(), "+919800000001", text, True, now=NOW, use_ai=False)["reply"]
    assert reply.startswith("No common scam signs found") and "safe" not in reply.lower() and one_sms(reply)


@pytest.mark.parametrize("text", ["PM Kisan ka paisa kitna milta hai", "KANDA LASALGAON", "SAFE ADD 9876543210",
                                  "hava thane", "उत्पन्नाचा दाखला कसा काढायचा", "FAKE UNI MAHARASHTRA", "FRAUD",
                                  "mere paise kat gaye otp", "PIN 400601", "central train late 20"])
def test_ordinary_questions_are_not_taken(text):
    assert scam.handle(FakeTable(), "+919800000001", text, True, now=NOW, use_ai=False) is None


def test_reworded_copies_join_one_campaign_and_warn_the_district_once():
    t = FakeTable()
    t.put_item(Item={"PK": "ALERTS#SUBSCRIBERS", "SK": "ALL",
                     "by_place": json.dumps({"thane": ["+919800000001", "+919811111111"], "pune": ["+919822220000"]})})
    first = scam.handle(t, "+919800000001", ELEC_1, True, now=NOW, use_ai=False)
    assert first["fanout"] == []
    second = scam.handle(t, "+919833333333", ELEC_2, True, now=NOW + 60, use_ai=False)
    assert "2 people reported it today" in second["reply"]
    assert [p for p, _ in second["fanout"]] == ["+919811111111"]  # Thane subscriber; reporters and Pune are not texted
    assert second["fanout"][0][1].startswith("SCAM WARNING Thane: Fake electricity disconnection")
    assert one_sms(second["fanout"][0][1])
    third = scam.handle(t, "+919844444444", ELEC_1, True, now=NOW + 120, use_ai=False)
    assert third["fanout"] == []  # never the same warning twice
    [campaign] = scam.public_campaigns(t, now=NOW + 120)
    assert campaign["reports"] == 3 and campaign["districts"] == ["Thane"]
    assert campaign["numbers"] == ["87xxxxx109", "98xxxxx210"] and campaign["warned"] == 1


def test_number_check():
    t = FakeTable()
    assert "no scam reports here yet. That does not make it safe" in scam.handle(t, "+91980", "CHECK 9876543210", True, now=NOW)["reply"]
    scam.handle(t, "+919800000001", ELEC_1, True, now=NOW, use_ai=False)
    reply = scam.handle(t, "+919800000002", "check +91 98765 43210", True, now=NOW)["reply"]
    assert reply.startswith("WARNING: 98xxxxx210 reported by 1 person") and one_sms(reply)


def test_explicit_scam_prefix_and_bare_word():
    t = FakeTable()
    assert scam.handle(t, "+91980", "SCAM", True, now=NOW)["reply"].startswith("Scam check: forward")
    assert scam.handle(t, "+91980", "SCAM you won a lottery prize claim now", True, now=NOW, use_ai=False)["scam_type"] == "PRIZE"


def test_ai_only_labels_what_rules_miss():
    text = "Respected sir your gas connection subsidy is pending please share details with agent on 9812345678 now"
    with patch.object(scam, "ai_classify", return_value=({"type": "OTHER_SCAM", "risk": "HIGH"}, 50)):
        result = scam.handle(FakeTable(), "+91980", text, True, now=NOW)
    assert result["scam_risk"] == "LOW"  # an unknown label never becomes a verdict
    with patch.object(scam, "ai_classify", return_value=({"type": "KYC", "risk": "HIGH"}, 50)):
        result = scam.handle(FakeTable(), "+91980", text, True, now=NOW)
    assert result["scam_type"] == "KYC" and result["tokens"] == 50 and result["reply"].startswith("SCAM ALERT")


@pytest.fixture
def worker_env(monkeypatch):
    table, sent = FakeTable(), []
    monkeypatch.setattr(worker, "ddb", table)
    monkeypatch.setattr(worker.scam, "ai_classify", lambda text: (None, 0))
    monkeypatch.setattr(worker, "dispatch_sms", lambda phone, msg, textbee_test=False: sent.append((phone, msg)) or "SENT")
    return table, sent


def run(job):
    worker.handler({"Records": [{"body": json.dumps(job)}]}, None)


def test_worker_sends_verdict_and_warning_and_traces_it(worker_env, monkeypatch):
    table, sent = worker_env
    table.put_item(Item={"PK": "ALERTS#SUBSCRIBERS", "SK": "ALL",
                         "by_place": json.dumps({"thane": ["+919800000001", "+919811111111"]})})
    run({"trace_id": "s1", "phone": "+919800000001", "channel": "SMS", "text": ELEC_1.upper(), "textbee_sms_id": "s1"})
    run({"trace_id": "s2", "phone": "+919833333333", "channel": "SMS", "text": ELEC_2, "textbee_sms_id": "s2"})
    assert sent[0][0] == "+919800000001" and sent[0][1].startswith("SCAM ALERT")
    assert ("+919811111111", sent[1][1]) in sent and sent[1][1].startswith("SCAM WARNING Thane")
    trace = [i for k, i in table.items.items() if k[0].startswith("PRIVATE_TRACE#") and i["trace_id"] == "s2"][0]
    assert trace["intent"] == "SCAM_CHECK" and trace["scam_warnings"] == 1 and trace["sos_alerts"] == 0
    assert "SCAM_WARNING" in trace["pipeline_steps"] and "DDB_SCAM" in trace["pipeline_steps"]
    counts = table.items[("STATS#ALL", "COUNTS")]
    assert counts["scam_checks"] == 2 and counts["scam_high"] == 2 and counts["scam_warnings"] == 1
    assert counts["topic_scams"] == 2

    monkeypatch.setattr(telemetry, "ddb", table)
    body = json.loads(telemetry.handler({"rawPath": "/scams"}, None)["body"])
    [c] = body["campaigns"]
    assert c["label"] == "Fake electricity disconnection" and c["districts"] == ["Thane"]
    assert "9876543210" not in json.dumps(body) and "reporters" not in c and "+9198" not in json.dumps(body)


def test_browser_reports_never_text_real_phones(worker_env):
    table, sent = worker_env
    table.put_item(Item={"PK": "ALERTS#SUBSCRIBERS", "SK": "ALL", "by_place": json.dumps({"thane": ["+919811111111"]})})
    run({"trace_id": "w1", "phone": "+910000000000", "channel": "EMULATOR", "text": ELEC_1, "session": "a"})
    run({"trace_id": "w2", "phone": "+910000000000", "channel": "EMULATOR", "text": ELEC_2, "session": "b"})
    assert all(p == "+910000000000" for p, _ in sent)
    assert "2 people reported it today" in sent[1][1]
