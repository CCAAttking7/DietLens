"""Tests for multimodal food image extraction, consent gating, and safety boundaries."""
from __future__ import annotations

import base64
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading

from fastapi.testclient import TestClient
import pytest

import backend.api_server as api_server
from dietlens_mvp.config import Settings
from dietlens_mvp.errors import ToolError
from dietlens_mvp.models import Profile
from dietlens_mvp.store import InMemoryStore
from dietlens_mvp.vision import (
    MAX_IMAGE_BYTES,
    OpenAICompatibleVisionProvider,
    assess_vision_record,
    parse_vision_payload,
    validate_image_data_url,
)

TINY_PNG_B64 = base64.b64encode(
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
).decode("ascii")
TINY_PNG_DATA_URL = f"data:image/png;base64,{TINY_PNG_B64}"


def test_validate_image_data_url_enforces_mime_and_size():
    cleaned = validate_image_data_url(TINY_PNG_DATA_URL)
    assert cleaned.startswith("data:image/png;base64,")

    with pytest.raises(ToolError) as exc:
        validate_image_data_url("data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=")
    assert exc.value.code == "invalid_image_data"

    with pytest.raises(ToolError) as exc:
        validate_image_data_url("data:image/png;base64,not-valid-base64!!!")
    assert exc.value.code == "invalid_image_data"

    oversized = "data:image/jpeg;base64," + base64.b64encode(b"a" * (MAX_IMAGE_BYTES + 1)).decode("ascii")
    with pytest.raises(ToolError) as exc:
        validate_image_data_url(oversized)
    assert exc.value.code == "image_too_large"


def test_parse_and_assess_vision_payload_never_auto_marks_safe():
    peanut_extraction = parse_vision_payload(
        {
            "name": "花生酱全麦饼干",
            "brand": "示例品牌",
            "image_kind": "packaged_label",
            "ingredients": ["全麦粉", "花生酱", "植物油"],
            "allergens": ["花生", "小麦"],
            "ingredients_visible": True,
            "allergens_visible": True,
            "nutrition_basis": "100g",
            "nutrients": {"energy_kcal": 485, "proteins": 11.2, "fat": 22.5, "carbohydrates": 58.1},
            "notes": "配料表清晰可见花生酱与全麦粉。",
        },
        model="qwen4-max",
        input_tokens=820,
        output_tokens=140,
    )
    assert peanut_extraction.record.source == "vision_image_extract"
    assert peanut_extraction.record.nutrients["energy-kcal_100g"] == 485.0
    blocked = assess_vision_record(peanut_extraction.record, ["花生"], constraints_confirmed=True)
    assert blocked.status == "blocked"
    assert "explicit_hard_constraint_match" in blocked.reasons
    assert "image_extraction_requires_verification" in blocked.reasons

    # Even when all fields are visible and no allergy matches, image extraction stays needs_confirmation.
    chicken_extraction = parse_vision_payload(
        {
            "name": "水煮鸡胸肉",
            "image_kind": "packaged_label",
            "ingredients": ["鸡胸肉", "饮用水", "食用盐"],
            "allergens": [],
            "ingredients_visible": True,
            "allergens_visible": True,
            "nutrition_basis": "100g",
            "nutrients": {"energy_kcal": 118, "proteins": 23.1, "fat": 2.4, "carbohydrates": 0.5},
        },
        model="qwen4-max",
    )
    needs_verify = assess_vision_record(chicken_extraction.record, ["花生"], constraints_confirmed=True)
    assert needs_verify.status == "needs_confirmation"
    assert "image_extraction_requires_verification" in needs_verify.reasons


def test_openai_compatible_vision_provider_roundtrip_over_localhost():
    captured = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            captured["path"] = self.path
            captured["auth"] = self.headers.get("Authorization")
            captured["body"] = body
            content = (
                "```json\n"
                + json.dumps(
                    {
                        "name": "无糖燕麦饮",
                        "brand": "OatLab",
                        "image_kind": "packaged_label",
                        "ingredients": ["水", "燕麦"],
                        "allergens": [],
                        "ingredients_visible": True,
                        "allergens_visible": False,
                        "nutrition_basis": "100ml",
                        "nutrients": {"energy_kcal": 42, "proteins": 1.0, "fat": 1.5, "carbohydrates": 6.5},
                        "notes": "营养表按每100毫升标注，未见致敏原声明。",
                    },
                    ensure_ascii=False,
                )
                + "\n```"
            )
            resp = json.dumps(
                {
                    "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 500, "completion_tokens": 90},
                }
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        def log_message(self, format, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        provider = OpenAICompatibleVisionProvider(
            api_key="sk-local-test",
            base_url=f"http://127.0.0.1:{port}/compatible-mode/v1",
            model="qwen4-max",
            timeout_seconds=5,
        )
        extracted = provider.extract_food(TINY_PNG_DATA_URL, hint="背面营养表")
        assert captured["path"] == "/compatible-mode/v1/chat/completions"
        assert captured["auth"] == "Bearer sk-local-test"
        assert captured["body"]["model"] == "qwen4-max"
        user_parts = captured["body"]["messages"][1]["content"]
        assert user_parts[0]["type"] == "image_url"
        assert user_parts[0]["image_url"]["url"] == TINY_PNG_DATA_URL
        assert extracted.record.name == "无糖燕麦饮"
        assert extracted.record.nutrients["energy-kcal_100ml"] == 42.0
        assert extracted.input_tokens == 500
        assert extracted.output_tokens == 90
    finally:
        server.shutdown()
        server.server_close()


def test_settings_defaults_vision_to_dashscope_qwen4_max(monkeypatch):
    monkeypatch.delenv("DIETLENS_VISION_BASE_URL", raising=False)
    monkeypatch.delenv("DIETLENS_VISION_MODEL", raising=False)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    monkeypatch.setenv("DIETLENS_VISION_API_KEY", "sk-dashscope-demo")
    cfg = Settings.from_env()
    assert cfg.vision_api_key == "sk-dashscope-demo"
    assert cfg.vision_base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert cfg.vision_model == "qwen4-max"
    assert cfg.create_vision_provider() is not None


def test_api_foods_parse_image_consent_config_and_safety_gate(monkeypatch):
    mem_store = InMemoryStore()
    mem_store.put_profile(
        Profile(
            user_id="vision-user",
            goal="轻一点",
            allergies=["花生"],
            confirmed_fields=["allergies"],
            version=1,
        )
    )
    monkeypatch.setattr(api_server, "store", mem_store)
    monkeypatch.setattr(api_server, "authenticator", None)

    client = TestClient(api_server.app)

    # 1. Missing consent -> 400 image_consent_required
    monkeypatch.setattr(api_server, "vision_provider", None)
    r1 = client.post(
        "/api/foods/parse-image",
        json={"user_id": "vision-user", "image_data_url": TINY_PNG_DATA_URL, "consent_confirmed": False},
    )
    assert r1.status_code == 400
    assert r1.json()["detail"]["code"] == "image_consent_required"

    # 2. Unconfigured provider -> 503 vision_not_configured
    r2 = client.post(
        "/api/foods/parse-image",
        json={"user_id": "vision-user", "image_data_url": TINY_PNG_DATA_URL, "consent_confirmed": True},
    )
    assert r2.status_code == 503
    assert r2.json()["detail"]["code"] == "vision_not_configured"

    # 3. Configured provider returning peanut food -> 200 & status=blocked, no raw base64 persisted
    class FakeVision:
        def extract_food(self, image_data_url: str, *, hint: str = ""):
            validate_image_data_url(image_data_url)
            return parse_vision_payload(
                {
                    "name": "怪味花生",
                    "image_kind": "packaged_label",
                    "ingredients": ["花生", "白砂糖"],
                    "allergens": ["peanut"],
                    "ingredients_visible": True,
                    "allergens_visible": True,
                    "nutrition_basis": "100g",
                    "nutrients": {"energy_kcal": 560, "proteins": 24.0, "fat": 45.0, "carbohydrates": 18.0},
                    "notes": "包装明确标注含有花生。",
                },
                model="qwen4-max",
            )

    monkeypatch.setattr(api_server, "vision_provider", FakeVision())
    r3 = client.post(
        "/api/foods/parse-image",
        json={
            "user_id": "vision-user",
            "image_data_url": TINY_PNG_DATA_URL,
            "hint": "坚果包装",
            "consent_confirmed": True,
        },
    )
    assert r3.status_code == 200
    body = r3.json()
    assert body["personalized"] is True
    assert body["model"] == "qwen4-max"
    assert body["assessment"]["status"] == "blocked"
    assert body["suggested_query"] == "怪味花生"
    # Verify persisted FoodObservation contains no base64 image payload
    obs = mem_store.list_food_observations("vision-user")
    assert len(obs) == 1
    assert "data:image/" not in json.dumps(obs[0].record, ensure_ascii=False)

    # 4. Enforce user ownership when authenticator is active
    class FakeAuth:
        def user_id(self, token: str) -> str:
            return "other-user"

    monkeypatch.setattr(api_server, "authenticator", FakeAuth())
    r4 = client.post(
        "/api/foods/parse-image",
        headers={"Authorization": "Bearer fake-token"},
        json={"user_id": "vision-user", "image_data_url": TINY_PNG_DATA_URL, "consent_confirmed": True},
    )
    assert r4.status_code == 403
    assert r4.json()["detail"]["code"] == "user_ownership_required"
