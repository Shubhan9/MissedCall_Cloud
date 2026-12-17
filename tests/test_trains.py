from datetime import datetime, timedelta, timezone

import pytest

from fakes import FakeTable, load

load("gsm_guard", "src/worker/gsm_guard.py")
load("scam", "src/worker/scam.py")
trains = load("trains", "src/worker/trains.py")
from gsm_guard import sanitize_and_fit_sms  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 17, 16, 30, tzinfo=IST).timestamp()

STATIONS = {"Pune": [{"code": "PUNE", "name": "Pune Jn", "popularity": 90, "isActive": True}],
            "Mumbai": [{"code": "CSMT", "name": "Mumbai CSMT", "popularity": 99, "isActive": True},
                       {"code": "DR", "name": "Dadar", "popularity": 80, "isActive": True}]}


def between(day):
    if day != "2026-12-17":
        return {"trains": [{"train": {"number": "12128", "name": "Intercity Express"},
                            "from": {"departure": "06:45"}, "live": {}}]}
    return {"trains": [
        {"train": {"number": "12124", "name": "Deccan Queen"}, "from": {"departure": "17:15"}, "live": {"delayMinutes": 5}},
        {"train": {"number": "11008", "name": "Deccan Express"}, "from": {"departure": "15:15"}, "live": {}},
        {"train": {"number": "12128", "name": "Intercity Express"}, "from": {"departure": "18:35"}, "live": {"delayMinutes": 0}},
        {"train": {"number": "11030", "name": "Koyna Express"}, "from": {"departure": "16:10"}, "live": {"type": "upcoming", "delayMinutes": 40}},
        {"train": {"number": "12134", "name": "Thane Majn CSMT Superfast Express"}, "from": {"departure": "11:50"},
         "live": {"type": "upcoming", "delayMinutes": 341}},
        {"train": {"number": "96612", "name": "Titwala - Mumbai CSMT Local"}, "from": {"departure": "16:35", "sequence": 9},
         "to": {"sequence": 12}, "live": {"type": "upcoming", "delayMinutes": 2}},
        {"train": {"number": "96611", "name": "Mumbai CSMT - Titwala Local"}, "from": {"departure": "16:40", "sequence": 8},
         "to": {"sequence": 3}, "live": {"type": "upcoming"}},
        {"train": {"number": "17031", "name": "Hyderabad Express"}, "from": {"departure": "17:00"}, "live": {"type": "not-running"}},
        {"train": {"number": "22106", "name": "Indrayani Express"}, "from": {"departure": "18:00"}, "live": {"type": "cancelled"}},
    ]}


@pytest.fixture
def api(monkeypatch):
    calls = []
    monkeypatch.setenv("RAILRADAR_API_KEY", "rg_test")

    def fake_get(path, params=None):
        calls.append(path)
        if path == "/lookup/search/stations":
            return STATIONS.get(params["q"], [])
        if path.startswith("/trains/between/"):
            return between(params["date"])
        if path == "/trains/12124/live":
            return {"trainName": "Deccan Queen", "status": "running", "isLive": True, "delayMinutes": 12,
                    "currentLocation": {"status": "running"},
                    "previousHalt": {"stationName": "Lonavala"}, "nextHalt": {"stationName": "Karjat"}}
        if path == "/trains/99999/live":
            raise trains.NotFound("TRAIN_NOT_FOUND")
        raise trains.Unavailable("unexpected " + path)

    monkeypatch.setattr(trains, "_get", fake_get)
    return calls


@pytest.mark.parametrize("text,expected", [
    ("TRAIN PUNE MUMBAI", {"kind": "BETWEEN", "from": "PUNE", "to": "MUMBAI"}),
    ("train pune to nashik road", {"kind": "BETWEEN", "from": "PUNE", "to": "NASHIK ROAD"}),
    ("TRAIN 12124", {"kind": "LIVE", "number": "12124"}),
    ("GADI PUNE>CSMT", {"kind": "BETWEEN", "from": "PUNE", "to": "CSMT"}),
])
def test_parse(text, expected):
    assert trains.parse(text) == expected


@pytest.mark.parametrize("text", ["TRAIN CENTRAL", "CENTRAL TRAIN LATE 20", "TRAIN LATE 20", "RAIL HARBOUR", "TRAIN", "KANDA LASALGAON"])
def test_community_reports_and_others_are_not_taken(text):
    assert trains.parse(text) is None


def test_next_trains_only_after_now_with_delay(api):
    out = trains.handle(FakeTable(), "TRAIN PUNE MUMBAI", now=NOW)
    reply = out["reply"]
    assert out["intent"] == "TRAIN_NEXT"
    # In the order they will actually come: expected time = timetable + delay.
    assert reply.startswith("PUNE>CSMT next: 16:37 Titwala-CSMT Local, 16:50 11030 Koyna (40m late), "
                            "17:20 12124 Deccan Queen (5m late)")
    assert "Mumbai CSMT-Titwala" not in reply  # goes the other way
    assert "12134" not in reply  # 11:50 + 5h41 = 17:31, after three earlier trains
    assert "11008" not in reply  # left at 15:15, before 16:30
    assert "17031" not in reply  # not running today
    assert sanitize_and_fit_sms(reply)["segments"] == 1


def test_lookups_are_cached(api):
    table = FakeTable()
    trains.handle(table, "TRAIN PUNE MUMBAI", now=NOW)
    first = len(api)
    trains.handle(table, "TRAIN PUNE MUMBAI", now=NOW + 60)
    assert len(api) == first  # stations and the timetable came from DynamoDB


def test_no_more_trains_today_shows_tomorrow(api):
    late = datetime(2026, 12, 17, 23, 30, tzinfo=IST).timestamp()
    reply = trains.handle(FakeTable(), "TRAIN PUNE MUMBAI", now=late)["reply"]
    assert reply.startswith("No more PUNE>CSMT today. Tomorrow: 06:45 12128 Intercity")


def test_live_status(api):
    out = trains.handle(FakeTable(), "TRAIN 12124", now=NOW)
    assert out["intent"] == "TRAIN_LIVE"
    assert out["reply"].startswith("12124 Deccan Queen: 12 min late, after Lonavala, next Karjat.")
    assert sanitize_and_fit_sms(out["reply"])["segments"] == 1


def test_unknown_train_and_station(api):
    assert "not found" in trains.handle(FakeTable(), "TRAIN 99999", now=NOW)["reply"]
    assert "station was not found" in trains.handle(FakeTable(), "TRAIN ATLANTIS PUNE", now=NOW)["reply"]


def test_without_key_points_to_139(monkeypatch):
    monkeypatch.delenv("RAILRADAR_API_KEY", raising=False)
    reply = trains.handle(FakeTable(), "TRAIN PUNE MUMBAI", now=NOW)["reply"]
    assert "139" in reply and "unavailable" in reply


def test_api_failure_points_to_139(api, monkeypatch):
    monkeypatch.setattr(trains, "_get", lambda *a, **k: (_ for _ in ()).throw(trains.Unavailable("down")))
    assert "139" in trains.handle(FakeTable(), "TRAIN 12124", now=NOW)["reply"]


def test_daily_budget_stops_calls():
    class Counter:
        n = 0

        def update_item(self, **_):
            Counter.n += 1
            return {"Attributes": {"n": Counter.n}}

    table = Counter()
    for _ in range(trains.DAILY_BUDGET):
        trains._spend(table)
    with pytest.raises(trains.Unavailable):
        trains._spend(table)


def test_short_names_end_on_a_word():
    assert trains._short("CSMT PRAGATI EXPRESS", 16) == "Csmt Pragati"
