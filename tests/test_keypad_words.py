"""One word is what people type on a keypad phone: each must point to a service, in one SMS."""
import pytest

from fakes import FakeTable, load

load("community", "src/worker/community.py")
understand = load("understand", "src/worker/understand.py")
facts = load("facts", "src/worker/facts.py")
applets = load("applets_kp", "src/worker/applets.py")
from gsm_guard import measure_raw_sms  # noqa: E402


@pytest.mark.parametrize("word,expected", [("KISAN", "Farmers:"), ("kisan", "Farmers:"), ("शेतकरी", "Farmers:"),
                                           ("YOJANA", "Yojana:"), ("योजना", "Yojana:"), ("PIN", "PIN code:")])
def test_single_words_point_to_a_service(word, expected):
    reply = understand.menu_reply(word)
    assert reply.startswith(expected)
    assert measure_raw_sms(reply + " -MCC")["segments"] == 1 and measure_raw_sms(reply)["encoding"] == "GSM-7"


def test_bare_hava_is_plain_text_one_sms():
    reply = facts.handle(FakeTable(), "HAVA")["reply"]
    assert reply.startswith("Air quality: send HAVA + city") and measure_raw_sms(reply)["encoding"] == "GSM-7"


def test_bare_mausam_asks_for_place():
    assert applets.get_weather("")["reply"].startswith("Weather: send MAUSAM + village or city")
