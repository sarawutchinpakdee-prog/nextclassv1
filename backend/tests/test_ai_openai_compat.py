"""AI Copilot — OpenAI-compatible provider (e.g. tokenme) against a MOCK transport. The real service is never called."""
import json

import httpx
import pytest

from app.config import Settings
from app.copilot.providers import (GeminiProvider, OpenAICompatibleProvider, ProviderError, RuleBasedProvider, anonymise,
                                   get_provider)

from .test_ai_unit import ADMIN, chat, seeded  # noqa: F401  (fixture re-export)

pytestmark = [pytest.mark.mock_ai]
KEY = "SECRET-KEY-456"
CTX = {"teachers": ["T03"], "groups": [], "rooms": [], "subjects": [], "days": ["MON"], "periods": [1],
       "constraint_types": [{"type": "teacher_unavailable", "description": "d", "parameters": {"teacher_id": {}}}]}


def oai(handler, json_mode=False):
    return OpenAICompatibleProvider(KEY, "test-model", "https://ai.invalid/api/v1/", 5, json_mode,
                                    transport=httpx.MockTransport(handler))


def ok(content):
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": content}}]})


@pytest.mark.unit
@pytest.mark.parametrize("json_mode", [False, True])
def test_request_shape_and_key_handling(json_mode):
    seen = {}

    def handler(req: httpx.Request):
        seen["url"], seen["headers"], seen["body"] = str(req.url), req.headers, json.loads(req.content)
        return ok('Here you go:\n```json\n{"intent":"clarify","question":"?"}\n```')

    out = oai(handler, json_mode).interpret("ห้ามครู T03 สอนวันพุธ", CTX, ["earlier"])
    assert json.loads(out)["intent"] == "clarify"           # prose / fence around the JSON is stripped
    assert seen["url"] == "https://ai.invalid/api/v1/chat/completions" and "SECRET" not in seen["url"]
    assert seen["headers"]["authorization"] == f"Bearer {KEY}"
    b = seen["body"]
    assert b["model"] == "test-model" and b["temperature"] == 0 and b["messages"][0]["role"] == "system"
    assert "teacher_unavailable" in b["messages"][0]["content"] and "ห้ามครู T03" in b["messages"][1]["content"]
    assert ("response_format" in b) is json_mode


@pytest.mark.unit
@pytest.mark.parametrize("response,code", [
    (httpx.Response(401, json={"error": {"code": "missing_api_key", "type": "authentication_error"}}), "auth"),
    (httpx.Response(403), "auth"),
    (httpx.Response(429, headers={"retry-after": "20"}), "rate_limited"),
    (httpx.Response(429, json={"error": {"code": "insufficient_quota", "message": "You exceeded your quota"}}), "quota_exhausted"),
    (httpx.Response(402, json={"error": {"message": "Insufficient balance"}}), "quota_exhausted"),
    (httpx.Response(404, json={"error": {"code": "model_not_found"}}), "model_not_found"),
    (httpx.Response(503), "http_error"), (httpx.Response(200, json={"choices": []}), "bad_payload"),
    (httpx.Response(200, json={"choices": [{"message": {"content": None}}]}), "bad_payload"),
    (httpx.Response(200, text="<html>"), "bad_payload"),
])
def test_errors_map_to_polite_thai_messages(response, code):
    with pytest.raises(ProviderError) as e:
        oai(lambda req: response).interpret("x", {"constraint_types": []}, [])
    assert e.value.code == code and "SECRET" not in e.value.message
    if code == "rate_limited":
        assert "20 วินาที" in e.value.message
    if code == "quota_exhausted":
        assert "โควตา" in e.value.message


@pytest.mark.unit
def test_timeout_and_network():
    def boom(req):
        raise httpx.ReadTimeout("slow", request=req)
    with pytest.raises(ProviderError) as e:
        oai(boom).interpret("x", {"constraint_types": []}, [])
    assert e.value.code == "timeout"


@pytest.mark.unit
def test_probe_uses_models_endpoint_without_spending_tokens():
    seen = []

    def handler(req):
        seen.append((req.method, req.url.path))
        return httpx.Response(200, json={"data": [{"id": "test-model"}]})
    oai(handler).probe()
    assert seen == [("GET", "/api/v1/models")]


@pytest.mark.unit
def test_provider_selection_from_settings():
    base = dict(_env_file=None, gemini_api_key="", ai_api_key="", ai_base_url="", ai_model="")
    assert isinstance(get_provider(Settings(**base, ai_provider="auto")), RuleBasedProvider)
    s = Settings(**{**base, "ai_api_key": "k", "ai_base_url": "https://x/api/v1", "ai_model": "m"}, ai_provider="openai_compatible")
    p = get_provider(s)
    assert isinstance(p, OpenAICompatibleProvider) and p.model == "m"
    assert isinstance(get_provider(Settings(**{**base, "ai_api_key": "k", "ai_base_url": "https://x", "ai_model": "m"},
                                            ai_provider="auto")), OpenAICompatibleProvider)
    assert isinstance(get_provider(Settings(**{**base, "gemini_api_key": "g"}, ai_provider="gemini")), GeminiProvider)
    with pytest.raises(ProviderError) as e:
        get_provider(Settings(**{**base, "ai_api_key": "k"}, ai_provider="openai_compatible"))
    assert e.value.code == "not_configured" and "AI_BASE_URL" in e.value.message and "AI_MODEL" in e.value.message


@pytest.mark.unit
def test_anonymise_drops_names_and_replaces_them_with_ids():
    facts = {"rows": [{"teacher_id": "T1", "name": "สมชาย ใจดี", "periods": 4}],
             "notes": ["สมชาย ใจดี สอนเกินภาระ"], "teacher_name": "สมชาย ใจดี"}
    out = anonymise(facts, {"สมชาย ใจดี": "T1"})
    assert "สมชาย" not in json.dumps(out, ensure_ascii=False)
    assert out["rows"][0] == {"teacher_id": "T1", "periods": 4} and out["notes"] == ["T1 สอนเกินภาระ"]


@pytest.mark.integration
def test_real_names_never_reach_the_external_service(seeded, monkeypatch):  # noqa: F811
    sent = []

    def handler(req):
        sent.append(req.content.decode())
        return ok(json.dumps({"intent": "clarify", "question": "ระบุวันด้วยครับ"}))
    prov = oai(handler)
    monkeypatch.setattr("app.copilot.pipeline.get_provider", lambda: prov)
    r = chat(seeded, "Teacher Math ไม่ว่าง")
    assert r["provider"]["name"] == "openai_compatible" and r["status"] == "clarify"
    body = json.loads(sent[0])["messages"][1]["content"]
    assert "Teacher Math" not in "".join(sent) and "T1" in body and KEY not in json.dumps(r)


@pytest.mark.integration
def test_quota_exhausted_falls_back_visibly_to_rule_based(seeded, monkeypatch):  # noqa: F811
    prov = oai(lambda req: httpx.Response(429, json={"error": {"code": "insufficient_quota"}}))
    monkeypatch.setattr("app.copilot.pipeline.get_provider", lambda: prov)
    r = chat(seeded, "ปิดห้อง G1")
    assert r["provider"]["name"] == "rule_based" and "โควตา" in (r.get("provider_note") or "")
