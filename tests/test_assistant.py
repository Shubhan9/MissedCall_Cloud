import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "worker"))
import assistant
from gsm_guard import sanitize_and_fit_sms


def message(content, stop="end_turn"):
    return {"output": {"message": {"role": "assistant", "content": content}},
            "stopReason": stop, "usage": {"inputTokens": 20, "outputTokens": 10}}


def call(name="lookup_scheme", args=None, id="tool-1"):
    return {"toolUse": {"toolUseId": id, "name": name, "input": args or {"scheme_id": "PM_KISAN"}}}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("GUARDRAIL_ID", raising=False)
    monkeypatch.delenv("GUARDRAIL_VERSION", raising=False)


def validate(result):
    assert set(result) == {"reply", "grounded", "sources", "tools_used", "in_tokens", "out_tokens", "guardrail"}
    assert len(result["reply"]) <= 140
    assert "₹" not in result["reply"]
    deva = any("\u0900" <= c <= "\u097f" for c in result["reply"])
    sms = sanitize_and_fit_sms(result["reply"], allow_unicode=deva)
    assert sms["segments"] == 1
    assert sms["units"] <= (70 if deva else 160)


@pytest.mark.parametrize("action,grounded", [("NONE", True), ("GUARDRAIL_INTERVENED", False)])
def test_tool_conversation_and_guardrail(monkeypatch, action, grounded):
    monkeypatch.setenv("GUARDRAIL_ID", "guard-id")
    monkeypatch.setenv("GUARDRAIL_VERSION", "1")
    monkeypatch.setenv("ASSISTANT_MODEL_ID", "test-model")
    client = MagicMock()
    client.converse.side_effect = [message([call()], "tool_use"), message([{"text": "PM-KISAN: Rs6000/year for eligible farmers. Src pmkisan.gov.in"}])]
    client.apply_guardrail.return_value = {"action": action, "assessments": [
        {"contextualGroundingPolicy": {"filters": [{"type": "GROUNDING", "action": "NONE"}]}}]}
    with patch("assistant.boto3.client", return_value=client):
        result = assistant.answer_free_text("PM Kisan benefits?", "en")
    validate(result)
    # Blocked model text is never sent; the verified scheme text is sent instead.
    assert result["grounded"]
    assert result["reply"].startswith("PM-KISAN: Rs6000" if grounded else "PM-KISAN: Eligible farmers receive Rs6000")
    assert result["guardrail"] == ("PASSED" if grounded else "BLOCKED")
    assert result["in_tokens"] == 40 and result["out_tokens"] == 20
    assert result["tools_used"] == ["lookup_scheme"]
    assert client.converse.call_args.kwargs["modelId"] == "test-model"
    content = client.apply_guardrail.call_args.kwargs["content"]
    assert [c["text"]["qualifiers"] for c in content] == [["grounding_source"], ["query"], ["guard_content"]]
    assert "6000" in content[0]["text"]["text"]
    assert "PM Kisan benefits?" == content[1]["text"]["text"]


@pytest.mark.parametrize("lang,text", [("en", "PM Kisan"), ("hi-latn", "PM Kisan kaise milega"),
    ("mr-latn", "PM Kisan mahiti"), ("hi-deva", "पीएम किसान"), ("mr-deva", "पीएम किसान काय आहे")])
def test_bedrock_failure_deterministic(lang, text):
    with patch("assistant.boto3.client", side_effect=RuntimeError("offline")):
        result = assistant.answer_free_text(text, lang)
    validate(result)
    assert result["grounded"] and result["sources"] == ["https://pmkisan.gov.in/"]
    assert result["tools_used"] == ["lookup_scheme"]


def test_unknown_and_ambiguous_keyword_not_grounded():
    with patch("assistant.boto3.client", side_effect=RuntimeError("offline")):
        for text in ("Who will win?", "fooPM Kisanbar"):
            result = assistant.answer_free_text(text, "en")
            validate(result)
            assert not result["grounded"]


def model_answer():
    """A model that looks up PM-KISAN and answers from it, so the reply reaches the guardrail."""
    client = MagicMock()
    client.converse.side_effect = [message([call("lookup_scheme", {"scheme_id": "PM_KISAN"})], "tool_use"),
                                   message([{"text": "PM-KISAN: Rs6000/year in 3 instalments. Src pmkisan.gov.in"}])]
    return client


@pytest.mark.parametrize("guard_error", [False, True])
def test_guardrail_failure_no_bypass(monkeypatch, guard_error):
    monkeypatch.setenv("GUARDRAIL_ID", "guard")
    client = model_answer()
    client.apply_guardrail.side_effect = RuntimeError("guard offline") if guard_error else None
    client.apply_guardrail.return_value = {"action": "GUARDRAIL_INTERVENED"}
    with patch("assistant.boto3.client", return_value=client):
        result = assistant.answer_free_text("PM Kisan", "en")
    assert result["guardrail"] == "BLOCKED"
    assert result["reply"] != "PM-KISAN: Rs6000/year in 3 instalments. Src pmkisan.gov.in"
    assert result["reply"].startswith("PM-KISAN: Eligible farmers")
    validate(result)


def test_blocked_without_known_scheme_says_unsure(monkeypatch):
    monkeypatch.setenv("GUARDRAIL_ID", "guard")
    client = model_answer()
    client.apply_guardrail.return_value = {"action": "GUARDRAIL_INTERVENED"}
    with patch("assistant.boto3.client", return_value=client):
        result = assistant.answer_free_text("tell me about my benefits", "en")
    assert not result["grounded"] and result["reply"].startswith("No verified answer")


def test_guardrail_without_grounding_policy_fails_closed(monkeypatch):
    monkeypatch.setenv("GUARDRAIL_ID", "guard")
    client = model_answer()
    client.apply_guardrail.return_value = {"action": "NONE"}
    with patch("assistant.boto3.client", return_value=client):
        result = assistant.answer_free_text("PM Kisan", "en")
    assert result["guardrail"] == "BLOCKED" and result["reply"].startswith("PM-KISAN: Eligible farmers")


@pytest.mark.parametrize("text,lang,expected", [
    ("Pension kaise milega?", "auto", "Old-age pension in Maharashtra: Shravanbal or Sanjay Gandhi Niradhar"),
    ("वृद्ध पेन्शन कशी मिळेल", "auto", "Old-age pension in Maharashtra"),
    ("vidhwa pension kaise milegi", "hi-latn", "NSAP includes widow pension"),
    ("आयुष्मान कार्ड कसे काढायचे?", "auto", "PM-JAY: Eligible families have hospital cover up to Rs5 lakh"),
])
def test_unsure_model_falls_back_to_verified_scheme(text, lang, expected):
    """Live 16 Dec: Bedrock said 'not sure' / the grounding check blocked these demo questions."""
    client = MagicMock()
    client.converse.side_effect = [message([{"text": "I am not sure."}])]
    with patch("assistant.boto3.client", return_value=client):
        result = assistant.answer_free_text(text, lang)
    assert result["grounded"] and result["reply"].startswith(expected), result["reply"]
    assert result["in_tokens"] == 20  # Bedrock was asked first
    validate(result)


@pytest.mark.parametrize("lang", ["mr-deva", "hi-deva"])
def test_devanagari_unsure_fits_one_sms_uncut(lang):
    reply = assistant._unsure(lang)
    assert sanitize_and_fit_sms(reply, allow_unicode=True)["text"] == reply + " -MCC"  # nothing cut off


def test_offline_fallback_is_verified_text_and_skips_guardrail(monkeypatch):
    monkeypatch.setenv("GUARDRAIL_ID", "guard")
    client = MagicMock()
    client.converse.side_effect = RuntimeError("account not verified")
    client.apply_guardrail.side_effect = RuntimeError("guard offline")
    with patch("assistant.boto3.client", return_value=client):
        result = assistant.answer_free_text("PM Kisan", "en")
    client.apply_guardrail.assert_not_called()
    assert result["grounded"] and result["guardrail"] == "SKIPPED" and "6000" in result["reply"]
    validate(result)


@pytest.mark.parametrize("content", [[{"text": "Invented Rs9999 benefit"}], [call(args={"scheme_id": "unknown"})],
                                      [call(name="run_shell", args={"command": "bad"})]])
def test_no_successful_tool_cannot_answer(content):
    client = MagicMock()
    client.converse.side_effect = [message(content), message([{"text": "Invented Rs9999 benefit"}])]
    with patch("assistant.boto3.client", return_value=client):
        result = assistant.answer_free_text("question", "en")
    assert not result["grounded"] and "9999" not in result["reply"]
    validate(result)


def test_live_tool_budget_and_result_protocol():
    client = MagicMock()
    client.converse.side_effect = [message([call("get_weather", {"place": "Pune"}),
        call("get_mandi_price", {"commodity": "Onion", "market": "Pune"}, "tool-2")], "tool_use"),
        message([{"text": "Pune: rain 70%. Src Open-Meteo"}])]
    with patch("assistant.boto3.client", return_value=client), patch("assistant.get_weather", return_value={"source": "Open-Meteo", "reply": "rain 70%"}) as weather, patch("assistant.fetch_live_agmarknet") as mandi:
        result = assistant.answer_free_text("rain in Pune", "en")
    weather.assert_called_once_with(place="Pune")
    mandi.assert_not_called()
    assert result["grounded"]
    outputs = client.converse.call_args.kwargs["messages"][-1]["content"]
    assert [r["toolResult"]["status"] for r in outputs] == ["success", "error"]
    validate(result)


def test_mandi_tool_and_repeated_tool_loop():
    client = MagicMock()
    client.converse.side_effect = [message([call("get_mandi_price", {"commodity": "Onion", "market": "Pune"})]), message([call()])]
    with patch("assistant.boto3.client", return_value=client), patch("assistant.fetch_live_agmarknet", return_value={"source": "DATA_GOV_IN_LIVE", "modal_price": "1000"}) as mandi:
        result = assistant.answer_free_text("price", "en")
    mandi.assert_called_once_with(commodity="Onion", market="Pune")
    assert client.converse.call_count == 2 and not result["grounded"]


def test_scheme_metadata():
    schemes = assistant._schemes()
    assert len({e["id"] for e in schemes}) == len(schemes)
    for entry in schemes:
        assert entry["last_verified"] == "2026-12-16"
        assert ".gov.in/" in entry["official_url"] or ".nic.in/" in entry["official_url"]
        assert len(entry["summary_en"]) <= 140
        validate({"reply": entry["summary_en"], "grounded": True, "sources": [entry["official_url"]],
                  "tools_used": [], "in_tokens": 0, "out_tokens": 0, "guardrail": "SKIPPED"})


def test_model_thinking_is_not_part_of_sms():
    client = MagicMock()
    final = "PM-KISAN: Rs6000/year for eligible farmers. Src pmkisan.gov.in"
    client.converse.side_effect = [message([call()]), message([{"text": "<thinking>" + "internal " * 30 + "</thinking>" + final}])]
    with patch("assistant.boto3.client", return_value=client):
        result = assistant.answer_free_text("PM Kisan benefits", "en")
    assert result["reply"] == final and result["grounded"]


def test_unclosed_thinking_fails_closed():
    client = MagicMock()
    client.converse.side_effect = [message([call()]), message([{"text": "<thinking>unfinished"}])]
    with patch("assistant.boto3.client", return_value=client):
        result = assistant._ask_bedrock("PM Kisan benefits", "en")
    assert not result["grounded"] and "thinking" not in result["reply"]
    with patch("assistant.boto3.client", return_value=client):
        client.converse.side_effect = [message([call()]), message([{"text": "<thinking>unfinished"}])]
        fallback = assistant.answer_free_text("PM Kisan benefits", "en")
    assert "thinking" not in fallback["reply"] and "pmkisan.gov.in" in fallback["reply"]  # verified text instead


def test_long_answer_gets_one_bounded_rewrite():
    client = MagicMock()
    final = "PM-KISAN: Rs6000/year. Src pmkisan.gov.in"
    client.converse.side_effect = [message([call()]), message([{"text": "long " * 40}]), message([{"text": final}])]
    with patch("assistant.boto3.client", return_value=client):
        result = assistant.answer_free_text("PM Kisan", "en")
    assert result["reply"] == final and result["grounded"]
    assert client.converse.call_count == 3
    assert result["in_tokens"] == 60 and result["out_tokens"] == 30


def test_oversized_rewrite_fails_closed():
    client = MagicMock()
    client.converse.side_effect = [message([call()]), message([{"text": "long " * 40}]), message([{"text": "still long " * 40}])]
    with patch("assistant.boto3.client", return_value=client):
        result = assistant._ask_bedrock("PM Kisan", "en")
    assert not result["grounded"] and client.converse.call_count == 3


@pytest.mark.parametrize("used,grounded,ttl,text", [
    ([], True, 86400, "PM Kisan"),
    (["get_weather"], True, 10800, "Will it rain?"),
    (["get_mandi_price"], True, 21600, "What is the price?"),
    ([], False, None, "Unknown question"),
    ([], True, 86400, "ASK PM KISAN"),
])
def test_worker_integration_tokens_cache_and_guard(monkeypatch, used, grounded, ttl, text):
    monkeypatch.setenv("DDB_TABLE_NAME", "test")
    table = MagicMock()
    table.get_item.return_value = {}
    resource = MagicMock()
    resource.Table.return_value = table
    with patch("boto3.resource", return_value=resource), patch("boto3.client"):
        spec = importlib.util.spec_from_file_location("test_worker_app", Path(__file__).resolve().parents[1] / "src/worker/app.py")
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
    answer = {"reply": "PM-KISAN: Rs6000/year for eligible farmers.", "grounded": grounded,
              "in_tokens": 25, "out_tokens": 10, "guardrail": "PASSED", "sources": [], "tools_used": used}
    job = {"phone": "+910000000000", "text": text, "lang": "en"}
    if text == "ASK PM KISAN":
        job["textbee_sms_id"] = "test-id"
    with patch("assistant.answer_free_text", return_value=answer) as ask, patch.object(worker, "dispatch_sms", return_value="EMULATOR_ONLY"):
        worker.handler({"Records": [{"body": json.dumps(job)}]}, None)
    ask.assert_called_once_with(text, "en")
    trace = table.put_item.call_args.kwargs["Item"]
    assert trace["tokens"] == 35 and trace["segments"] == 1
    assert trace["pipeline_steps"][-4:] == ["BEDROCK", "GUARDRAIL", "GSM_GUARD", "SMS_OUT"]
    cached = [c.kwargs["Item"] for c in table.put_item.call_args_list if c.kwargs["Item"]["PK"].startswith("CACHE#")]
    assert bool(cached) is grounded
    if grounded:
        assert cached[0]["expires_at"] - cached[0]["source_ts"] == ttl
