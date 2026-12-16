"""Daily check-in (missed call = I am OK) and deadline watch (APPLIED ... -> SMS when late)."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from fakes import FakeTable, load

load("gsm_guard", "src/worker/gsm_guard.py")
safety = load("safety", "src/worker/safety.py")
checkin = load("checkin", "src/worker/checkin.py")
cases = load("cases", "src/worker/cases.py")
worker = load("worker_app_c", "src/worker/app.py")
alerts = load("alerts", "src/worker/alerts.py")
from gsm_guard import measure_raw_sms  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
ME, MOM, SON = "+919800000001", "+919811111111", "+919822222222"


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=IST).timestamp()


def one_sms(text):
    m = measure_raw_sms(text + " -MCC")
    return m["encoding"] == "GSM-7" and m["segments"] == 1


def with_contacts(table, phone=ME, contacts=(MOM, SON)):
    safety.save_contacts(table, safety.owner_key(phone, None), list(contacts))
    return table


# ---------- daily check-in ----------

def test_checkin_needs_a_trusted_contact_first():
    r = checkin.handle(FakeTable(), ME, "CHECKIN ON", now=at(16, 9))
    assert "SAFE ADD" in r["reply"] and one_sms(r["reply"])


@pytest.mark.parametrize("text,minutes", [("8PM", 1200), ("8 PM", 1200), ("20", 1200), ("1730", 1050),
                                          ("17:30", 1050), ("7:30PM", 1170), ("9AM", 540), ("12AM", 0)])
def test_parse_time(text, minutes):
    assert checkin.parse_time(text) == minutes


@pytest.mark.parametrize("text", ["25", "13PM", "7:75", "LATE"])
def test_parse_time_rejects_nonsense(text):
    assert checkin.parse_time(text) is None


def test_missed_day_alerts_family_once_then_ok_tells_them():
    table = with_contacts(FakeTable())
    r = checkin.handle(table, ME, "CHECKIN ON 8PM", now=at(16, 9))
    assert "before 8 PM" in r["reply"] and "2 contacts" in r["reply"] and one_sms(r["reply"])
    assert checkin.sweep(table, now=at(16, 19, 59)) == []          # not due yet
    [job] = checkin.sweep(table, now=at(16, 20, 5))
    assert job["phone"] == ME and job["real"] is True
    assert [n for n, _ in job["result"]["fanout"]] == [MOM, SON]
    assert all(one_sms(m) and "+919800000001" in m for _, m in job["result"]["fanout"])
    assert one_sms(job["result"]["reply"])
    assert checkin.sweep(table, now=at(16, 20, 20)) == []          # only once a day
    late = checkin.handle(table, ME, "OK", now=at(16, 21))
    assert late["intent"] == "CHECKIN_OK" and len(late["fanout"]) == 2 and "OK" in late["fanout"][0][1]


def test_missed_call_counts_as_checkin_and_stops_alert():
    table = with_contacts(FakeTable())
    checkin.handle(table, ME, "CHECKIN ON", now=at(16, 9))
    r = checkin.mark_missed_call(table, ME, now=at(16, 11))
    assert r["intent"] == "CHECKIN_OK" and r["fanout"] == [] and "tomorrow before 8 PM" in r["reply"]
    assert checkin.sweep(table, now=at(16, 21)) == []
    assert len(checkin.sweep(table, now=at(17, 20, 1))) == 1       # next day, no call: alert


def test_turning_on_after_todays_time_does_not_alarm_tonight():
    table = with_contacts(FakeTable())
    checkin.handle(table, ME, "CHECKIN ON 8PM", now=at(16, 21))
    assert checkin.sweep(table, now=at(16, 21, 30)) == []


def test_off_stops_and_ok_from_strangers_is_ignored():
    table = with_contacts(FakeTable())
    checkin.handle(table, ME, "CHECKIN ON", now=at(16, 9))
    assert "stopped" in checkin.handle(table, ME, "CHECKIN OFF", now=at(16, 10))["reply"]
    assert checkin.sweep(table, now=at(16, 21)) == []
    assert checkin.handle(table, "+919833333333", "OK", now=at(16, 10)) is None
    assert checkin.mark_missed_call(table, "+919833333333", now=at(16, 10)) is None


def test_status_and_help_fit_one_sms():
    table = with_contacts(FakeTable())
    for cmd in ("CHECKIN", "CHECK IN"):
        assert one_sms(checkin.handle(table, ME, cmd, now=at(16, 9))["reply"])
    checkin.handle(table, ME, "CHECKIN ON 1730", now=at(16, 9))
    assert "5:30 PM" in checkin.handle(table, ME, "CHECKIN", now=at(16, 9))["reply"]


# ---------- deadline watch ----------

def test_applied_today_sets_legal_due_date():
    table = FakeTable()
    r = cases.handle(table, ME, "APPLIED UTPANNA", now=at(16, 10))
    assert r["intent"] == "CASE" and "due 31 Dec (15 days)" in r["reply"] and "1 Jan" in r["reply"]
    assert "GOT UTPANNA" in r["reply"] and one_sms(r["reply"])


@pytest.mark.parametrize("cmd,due", [("APPLIED JAAT DAKHLA 02-12", "16 Jan"), ("APPLIED RTI 01-12-2026", "31 Dec"),
                                      ("APPLIED SENIOR 14/12", "21 Dec"), ("APPLIED RAHIVASI 10.12.26", "25 Dec")])
def test_dates_and_services(cmd, due):
    r = cases.handle(FakeTable(), ME, cmd, now=at(16, 10))
    assert f"due {due}" in r["reply"] and one_sms(r["reply"])


def test_already_late_says_what_to_do_now():
    r = cases.handle(FakeTable(), ME, "APPLIED UTPANNA 20-11", now=at(16, 10))
    assert r["intent"] == "CASE_LATE" and r["reply"].startswith("11 days LATE")
    assert "Appeal to Tahsildar" in r["reply"] and one_sms(r["reply"])
    rti = cases.handle(FakeTable(), ME, "APPLIED RTI 01-11", now=at(16, 10))
    assert "First Appeal" in rti["reply"] and "s19(1)" in rti["reply"] and one_sms(rti["reply"])


def test_urgent_rti_is_48_hours():
    r = cases.handle(FakeTable(), ME, "APPLIED RTI URGENT", now=at(16, 10))
    assert "due 18 Dec (2 days)" in r["reply"]


def test_sweep_reminds_once_after_due_from_9am():
    table = FakeTable()
    cases.handle(table, ME, "APPLIED SENIOR 14-12", now=at(16, 10))
    assert cases.sweep(table, now=at(21, 23)) == []               # due day itself: not late yet
    assert cases.sweep(table, now=at(22, 8)) == []                # before 9 AM
    [job] = cases.sweep(table, now=at(22, 9, 5))
    assert job["result"]["intent"] == "CASE_LATE" and "Appeal to SDO" in job["result"]["reply"]
    assert "GOT SENIOR" in job["result"]["reply"] and one_sms(job["result"]["reply"])
    assert cases.sweep(table, now=at(23, 10)) == []


def test_got_stops_watching_and_list():
    table = FakeTable()
    cases.handle(table, ME, "APPLIED UTPANNA", now=at(16, 10))
    cases.handle(table, ME, "APPLIED RTI", now=at(16, 10))
    assert "Income certificate due 31 Dec" in cases.handle(table, ME, "CASES", now=at(16, 11))["reply"]
    assert "Stopped" in cases.handle(table, ME, "GOT UTPANNA", now=at(16, 11))["reply"]
    assert cases.sweep(table, now=at(31, 12)) == []
    assert cases.watched_count(table) == 1


@pytest.mark.parametrize("cmd", ["APPLIED UTPANNA 31-02", "APPLIED UTPANNA 01-01-2020", "APPLIED UTPANNA 20-12-2026"])
def test_bad_dates_are_refused(cmd):
    assert "DD-MM" in cases.handle(FakeTable(), ME, cmd, now=at(16, 10))["reply"]


def test_unrelated_text_is_not_captured():
    for text in ("KANDA LASALGAON", "GOT IT THANKS", "APPLY PENSION KAISE", "HELP"):
        r = cases.handle(FakeTable(), ME, text, now=at(16, 10))
        assert r is None, text


def test_service_days_match_certificates_json():
    data = json.load(open("src/worker/certificates.json", encoding="utf-8"))
    replies = {s["id"]: s["reply"] for s in data["services"]}
    for sid, (_, days, _, appeal) in cases.SERVICES.items():
        if sid.startswith("rti"):
            continue
        assert f"{days} days" in replies[sid], sid
        if appeal:
            assert appeal in replies[sid], sid


# ---------- worker + scheduler ----------

@pytest.fixture
def worker_env(monkeypatch):
    table, sent = FakeTable(), []
    monkeypatch.setattr(worker, "ddb", table)
    monkeypatch.setattr(worker.scam, "ai_classify", lambda text: (None, 0))
    monkeypatch.setattr(worker, "dispatch_sms", lambda phone, msg, textbee_test=False: sent.append((phone, msg)) or "SENT")
    return table, sent


def clear_ok(table):
    """Due at midnight and not yet checked in today, whatever the real clock says."""
    users = checkin._load(table)
    for entry in users.values():
        entry["ok"] = ""
    checkin._save(table, users)


def run(job):
    worker.handler({"Records": [{"body": json.dumps(job)}]}, None)


def test_worker_routes_checkin_and_missed_call(worker_env):
    table, sent = worker_env
    with_contacts(table)
    run({"trace_id": "c1", "phone": ME, "channel": "SMS", "text": "CHECKIN ON", "textbee_sms_id": "c1"})
    assert sent[-1][0] == ME and "Daily check-in on" in sent[-1][1]
    run({"trace_id": "c2", "phone": ME, "channel": "MISSED_CALL", "missedcall_id": "m1"})
    assert "checked in for today" in sent[-1][1]
    trace = [i for k, i in table.items.items() if k[0].startswith("PRIVATE_TRACE#") and i["trace_id"] == "c2"][0]
    assert trace["intent"] == "CHECKIN_OK" and "DDB_CHECKIN" in trace["pipeline_steps"]
    assert table.items[("STATS#ALL", "COUNTS")]["checkins_ok"] == 1


def test_worker_routes_applied(worker_env):
    table, sent = worker_env
    run({"trace_id": "a1", "phone": ME, "channel": "SMS", "text": "APPLIED UTPANNA", "textbee_sms_id": "a1"})
    assert sent[-1][1].startswith("Saved: Income certificate")


def test_scheduled_sweep_texts_family_and_traces(worker_env, monkeypatch):
    table, sent = worker_env
    with_contacts(table)
    checkin.handle(table, ME, "CHECKIN ON 12AM")
    clear_ok(table)
    monkeypatch.setattr(alerts, "poll", lambda *a, **k: {})
    import sys
    monkeypatch.setitem(sys.modules, "app", worker)
    result = alerts.poll_handler({}, None)
    assert result["checkins"] == 1
    assert {p for p, _ in sent} == {ME, MOM, SON}
    trace = [i for k, i in table.items.items() if k[0].startswith("PRIVATE_TRACE#")][0]
    assert trace["intent"] == "CHECKIN_MISSED" and trace["family_alerts"] == 2 and trace["sos_alerts"] == 0
    assert "FAMILY_SMS" in trace["pipeline_steps"]


def test_browser_checkin_never_texts_real_family(worker_env, monkeypatch):
    table, sent = worker_env
    web = "+910000000000"
    run({"trace_id": "w0", "phone": web, "channel": "EMULATOR", "text": f"SAFE ADD {MOM[3:]}", "session": "s1"})
    run({"trace_id": "w1", "phone": web, "channel": "EMULATOR", "text": "CHECKIN ON 12AM", "session": "s1"})
    clear_ok(table)
    monkeypatch.setattr(alerts, "poll", lambda *a, **k: {})
    import sys
    monkeypatch.setitem(sys.modules, "app", worker)
    sent.clear()
    assert alerts.poll_handler({}, None)["checkins"] == 1
    assert MOM not in {p for p, _ in sent} and sent and all(p == web for p, _ in sent)
