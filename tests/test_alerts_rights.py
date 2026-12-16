from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from fakes import FakeTable, load

load("gsm_guard", "src/worker/gsm_guard.py")
load("community", "src/worker/community.py")
load("understand", "src/worker/understand.py")
alerts = load("alerts", "src/worker/alerts.py")
rights = load("rights", "src/worker/rights.py")
applets = load("applets_msp", "src/worker/applets.py")
from gsm_guard import measure_raw_sms  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
NOW = int(datetime(2026, 12, 16, 12, 0, tzinfo=IST).timestamp())


def one_sms(text):
    return measure_raw_sms(text + " -MCC")["segments"] == 1


def cap(identifier, sender, event, severity, areas, headline_en="", hours=4, status="Actual"):
    expires = datetime.fromtimestamp(NOW + hours * 3600, IST).isoformat()
    en = (f"<cap:info><cap:language>EN</cap:language><cap:event>{event}</cap:event><cap:severity>{severity}"
          f"</cap:severity><cap:expires>{expires}</cap:expires><cap:headline>{headline_en}</cap:headline>"
          f"<cap:area><cap:areaDesc>{areas}</cap:areaDesc></cap:area></cap:info>") if headline_en else ""
    hi = (f"<cap:info><cap:language>HI</cap:language><cap:event>{event}</cap:event><cap:severity>{severity}"
          f"</cap:severity><cap:expires>{expires}</cap:expires><cap:headline>हिंदी</cap:headline>"
          f"<cap:area><cap:areaDesc>{areas}</cap:areaDesc></cap:area></cap:info>")
    return (f'<cap:alert xmlns:cap="urn:oasis:names:tc:emergency:cap:1.2"><cap:identifier>{identifier}</cap:identifier>'
            f"<cap:sender>{sender}</cap:sender><cap:status>{status}</cap:status><cap:msgType>Alert</cap:msgType>"
            f"{hi}{en}</cap:alert>")


CAPS = {
    "1": cap("IN-1_1", "Maharashtra-SDMA", "Heavy Rain", "Severe", "8 districts of Maharashtra",
             "Heavy rain likely over Thane, Palghar and Raigad in next 3 hours"),
    "2": cap("IN-2_1", "Rajasthan-SDMA", "Cold Wave", "Moderate", "Sikar district of Rajasthan"),
    "3": cap("IN-3_1", "Uttarakhand-SDMA", "Dense Fog", "Moderate", "Haridwar, US Nagar", hours=-1),
    "4": cap("IN-4_1", "IMD", "Test", "Minor", "Pune", status="Exercise"),
}


@pytest.fixture
def live():
    with patch.object(alerts, "feed_ids", return_value=list(CAPS)), \
         patch.object(alerts, "http_get", side_effect=lambda url, timeout=8: CAPS[url.split("=")[-1]].encode()):
        yield


def test_poll_keeps_actual_unexpired_alerts(live):
    t = FakeTable()
    assert alerts.poll(t, None, NOW) == {"new": 2, "active": 2, "pushed": 0}
    assert alerts.poll(t, None, NOW)["new"] == 0  # already seen


@pytest.mark.parametrize("query,expected", [
    ("ALERT THANE", "OFFICIAL ALERT Thane: Heavy Rain (Severe)"),        # district named in English headline
    ("इशारा ठाणे", "OFFICIAL ALERT Thane: Heavy Rain"),                  # Devanagari place, Latin reply
    ("alert maharashtra", "OFFICIAL ALERT Maharashtra: Heavy Rain"),     # state from sender
    ("ALERT SIKAR", "OFFICIAL ALERT Sikar: Cold Wave (Moderate)"),
    ("ALERT HARIDWAR", "No active official alert for Haridwar"),         # expired
    ("ALERT PUNE", "No active official alert for Pune"),                 # exercise, not actual
    ("ALERT NASHIK", "No active official alert for Nashik"),
])
def test_alert_answers(live, query, expected):
    t = FakeTable()
    alerts.poll(t, None, NOW)
    reply = alerts.handle(t, "+919800000001", query, now=NOW)["reply"]
    assert reply.startswith(expected), reply
    assert one_sms(reply), reply


def test_alert_by_pin(live):
    t = FakeTable()
    alerts.poll(t, None, NOW)
    with patch.object(alerts, "place_from_pin", return_value=("Thane", "Maharashtra")):
        assert alerts.handle(t, "+919800000001", "ALERT 400601", now=NOW)["reply"].startswith("OFFICIAL ALERT Thane")


def test_subscribe_push_once_and_unsubscribe(live):
    t, sent = FakeTable(), []
    assert "Subscribed" in alerts.handle(t, "+919800000002", "ALERT ON THANE", now=NOW)["reply"]
    alerts.handle(t, "+919800000003", "इशारा चालू सिकर", now=NOW)
    alerts.poll(t, lambda p, m: sent.append((p, m)), NOW)
    assert sorted(p for p, _ in sent) == ["+919800000002", "+919800000003"]
    assert all(one_sms(m) for _, m in sent)
    t.items.pop(("ALERTS#SACHET", "STATE"))
    alerts.poll(t, lambda p, m: sent.append((p, m)), NOW)
    assert len(sent) == 2  # never the same alert twice
    alerts.handle(t, "+919800000002", "ALERT OFF", now=NOW)
    assert "+919800000002" not in str(t.items[("ALERTS#SUBSCRIBERS", "ALL")])


def test_browser_cannot_subscribe():
    t = FakeTable()
    assert alerts.handle(t, "+910000000000", "ALERT ON THANE", now=NOW)["reply"].startswith("Demo:")
    assert ("ALERTS#SUBSCRIBERS", "ALL") not in t.items


def test_feed_failure_does_not_claim_no_alerts():
    with patch.object(alerts, "feed_ids", side_effect=OSError("unavailable")):
        reply = alerts.answer(FakeTable(), "Thane", NOW)
    assert "Cannot verify current alerts" in reply
    assert "No active official alert" not in reply
    assert one_sms(reply)


def test_stale_feed_does_not_claim_current_verification(live):
    table = FakeTable()
    alerts.poll(table, None, NOW)
    with patch.object(alerts, "feed_ids", side_effect=OSError("unavailable")):
        reply = alerts.answer(table, "Thane", NOW + alerts.STALE_SECONDS + 1)
    assert "Cannot verify current alerts" in reply


@pytest.mark.parametrize("text,expected", [
    ("FRAUD", "Fraud debit? Call 1930 + your bank NOW. Reported in 3 working days"),
    ("mere paise kat gaye otp", "Fraud debit? Call 1930"),
    ("फसवणूक झाली", "Fraud debit?"),
    ("fraud 2027", "From 1 Jan 2027: Fraud debit? Tell bank + call 1930 within 5 days"),
])
def test_fraud_today(text, expected):
    reply = rights.handle(FakeTable(), text, now=NOW)["reply"]
    assert reply.startswith(expected) and one_sms(reply), reply


def test_fraud_switches_rule_on_1_jan_2027():
    jan = datetime(2027, 1, 1, 9, tzinfo=IST).timestamp()
    reply = rights.handle(FakeTable(), "FRAUD", now=jan)["reply"]
    assert reply.startswith("Fraud debit? Tell bank + call 1930 within 5 days") and "Rs25,000" in reply


@pytest.mark.parametrize("text,expected", [
    ("ROJGAR", "Rural jobs (VB-G RAM G, replaced MGNREGA) Maharashtra: Rs317/day"),
    ("nrega majuri kitni hai", "Rural jobs (VB-G RAM G, replaced MGNREGA) Maharashtra: Rs317/day"),
    ("रोजगार हमी मजुरी", "Rural jobs (VB-G RAM G, replaced MGNREGA) Maharashtra: Rs317/day"),
    ("ROJGAR KERALA", "Rural jobs (VB-G RAM G, replaced MGNREGA) Kerala: Rs401/day"),
    ("रोजगार हमी मजुरी केरळ", "Rural jobs (VB-G RAM G, replaced MGNREGA) Kerala: Rs401/day"),
    ("मनरेगा मध्य प्रदेश", "Rural jobs (VB-G RAM G, replaced MGNREGA) Madhya Pradesh: Rs300/day"),
    ("mgnrega uttar pradesh", "Rural jobs (VB-G RAM G, replaced MGNREGA) Uttar Pradesh: Rs300/day"),
])
def test_wage(text, expected):
    reply = rights.handle(FakeTable(), text, now=NOW)["reply"]
    assert reply.startswith(expected) and "125 days" in reply and one_sms(reply), reply


@pytest.mark.parametrize("text,expected", [
    ("RATION PHH 4", "4 people = 20kg/month"),
    ("ration kitna milta hai", "Ration (NFSA): Priority card 5kg/person/month"),
    ("RATION AAY", "Antyodaya (AAY) card: 35kg"),
    ("रेशन किती मिळते ५ जण", "5 people = 25kg/month"),
])
def test_ration(text, expected):
    reply = rights.handle(FakeTable(), text, now=NOW)["reply"]
    assert expected in reply and one_sms(reply), reply


def test_ration_card_application_still_goes_to_certificates_or_schemes():
    assert rights.handle(FakeTable(), "naya ration card", now=NOW) is None
    assert rights.handle(FakeTable(), "ration card kaise milega", now=NOW) is None


def test_pin_lookup_cached():
    rows = [{"officename": n, "districtname": "THANE", "statename": "MAHARASHTRA"}
            for n in ("Thane Bazar S.O", "Thane R.S. S.O", "Thane H.O")]
    t = FakeTable()
    with patch.object(rights, "pin_rows", return_value=rows) as fetch:
        first = rights.handle(t, "PIN 400601", now=NOW)["reply"]
        rights.handle(t, "400601", now=NOW)
        assert fetch.call_count == 1
    assert first == "PIN 400601: Thane district, Maharashtra. Post offices: Thane Bazar S.O, Thane R.S. S.O +1. Src India Post"


@pytest.mark.parametrize("text,expected", [
    ("FAKE UNI RAJA ARABIC", "WARNING: Raja Arabic University"),
    ("is raja arabic university fake", "WARNING: Raja Arabic University"),
    ("FAKE UNI MAHARASHTRA", "UGC fake list, Maharashtra (2): Raja Arabic University; National Backward Krushi Vidyapeeth"),
    ("FAKE UNI DELHI", "UGC fake list has 12 in Delhi"),
    ("FAKE UNI MUMBAI UNIVERSITY", "Mumbai is not on UGC's fake list"),
    ("UGC", "UGC lists 32 fake universities"),
])
def test_fake_universities(text, expected):
    reply = rights.handle(FakeTable(), text, now=NOW)["reply"]
    assert reply.startswith(expected) and one_sms(reply), reply


def test_below_msp_flag_on_mandi_replies():
    data = {"source": "DATA_GOV_IN_LIVE", "resolution": "market", "commodity": "Soyabean", "market": "Latur",
            "arrival_date": "16/12/2026", "modal_price": "5300"}
    reply = applets.build_deterministic_fallback_reply("MANDI", data, "en")
    assert "Rs408 below MSP Rs5708." in reply and one_sms(reply), reply
    data["modal_price"] = "6000"
    assert "MSP" not in applets.build_deterministic_fallback_reply("MANDI", data, "en")
    national = {"source": "DATA_GOV_IN_LIVE", "resolution": "national", "commodity": "Cotton", "requested_market": "Akola",
                "national_count": 40, "arrival_date": "16/12/2026", "national_median": "7800", "national_min": "6000",
                "national_max": "8500"}
    reply = applets.build_deterministic_fallback_reply("MANDI", national, "en")
    assert "Rs467 below MSP Rs8267." in reply and one_sms(reply), reply
    onion = {**national, "commodity": "Onion"}
    assert "MSP" not in applets.build_deterministic_fallback_reply("MANDI", onion, "en")
