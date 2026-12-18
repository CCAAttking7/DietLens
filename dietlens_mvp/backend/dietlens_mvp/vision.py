"""OpenAI-compatible multimodal food image extraction with fail-closed safety gating."""
from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import math
import re
import socket
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from .cleaning import clean_text
from .errors import ToolError
from .food import FoodAssessment, assess_record
from .http_provider import NoRedirect, ResolvedHTTPSHandler
from .sources import FoodRecord

MAX_IMAGE_BYTES = 6 * 1024 * 1024
_DATA_URL_RE = re.compile(r"^data:image/(jpeg|jpg|png|webp);base64,([A-Za-z0-9+/=\s]+)$", re.IGNORECASE)
_IMAGE_KINDS = {"packaged_label", "dish_photo", "menu", "unknown"}

_SYSTEM_PROMPT = (
    "你是 DietLens 的中文食品图片字段提取助手。请严格只输出一个 JSON 对象，不要输出任何额外解释或 Markdown。"
    "根据图片中明确可见的信息提取以下字段：\n"
    "{\n"
    '  "name": "食品或菜品名称（看不清时留空字符串）",\n'
    '  "brand": "品牌名称（如可见，否则 null）",\n'
    '  "image_kind": "packaged_label | dish_photo | menu | unknown",\n'
    '  "ingredients": ["仅列出包装或标签上明确可见的配料，不要凭菜名猜测隐藏配料"],\n'
    '  "allergens": ["仅列出明确可见的致敏原或明显主料，如花生、牛奶、鸡蛋、大豆、小麦、虾、芝麻、坚果等"],\n'
    '  "ingredients_visible": true 或 false（图片中是否能看清完整配料表）,\n'
    '  "allergens_visible": true 或 false（图片中是否明确给出致敏原信息）,\n'
    '  "serving_size": 数字或 null,\n'
    '  "serving_unit": "g" | "ml" | null,\n'
    '  "nutrition_basis": "100g" | "100ml" | null（营养成分表的基准单位）,\n'
    '  "nutrients": {\n'
    '    "energy_kcal": 数字或 null（若是千焦 kJ，请按 1 kcal = 4.184 kJ 换算为千卡并保留1位小数；看不清填 null）,\n'
    '    "proteins": 数字或 null（克）,\n'
    '    "fat": 数字或 null（克）,\n'
    '    "carbohydrates": 数字或 null（克）,\n'
    '    "sugars": 数字或 null（克）,\n'
    '    "sodium": 数字或 null（克；若标签为毫克 mg，请除以 1000 换算为克，看不清填 null）\n'
    "  },\n"
    '  "notes": "一句简体中文说明图片内容，以及哪些配料/过敏原/营养信息看不清或需人工核对"\n'
    "}\n"
    "规则：禁止臆测看不见的配料、价格或营养数值；禁止宣称该食品“安全”或提供医疗建议。"
)


@dataclass(frozen=True)
class VisionExtraction:
    record: FoodRecord
    image_kind: str
    brand: str | None
    notes: str
    model: str
    suggested_query: str
    input_tokens: int | None = None
    output_tokens: int | None = None


def validate_image_data_url(image_data_url: str) -> str:
    """Validate an inline image Data URI and enforce MIME + decoded byte limits."""
    value = (image_data_url or "").strip()
    match = _DATA_URL_RE.match(value)
    if not match:
        raise ToolError("invalid_image_data")
    mime_subtype = match.group(1).lower()
    if mime_subtype == "jpg":
        mime_subtype = "jpeg"
    raw_b64 = re.sub(r"\s+", "", match.group(2))
    try:
        decoded = base64.b64decode(raw_b64, validate=True)
    except Exception:
        raise ToolError("invalid_image_data") from None
    if not decoded:
        raise ToolError("invalid_image_data")
    if len(decoded) > MAX_IMAGE_BYTES:
        raise ToolError("image_too_large")
    return f"data:image/{mime_subtype};base64,{raw_b64}"


def _extract_json_object(text: str) -> dict:
    raw = (text or "").strip()
    if not raw:
        raise ToolError("invalid_model_response")
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\s*```$", "", raw).strip()
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except ValueError:
        pass
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(raw[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass
    raise ToolError("invalid_model_response")


def _finite_number(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) and value >= 0 else None
    if isinstance(value, str):
        match = re.search(r"\d+(?:\.\d+)?", value.replace(",", ""))
        if match:
            num = float(match.group())
            return num if math.isfinite(num) and num >= 0 else None
    return None


def _clean_list(values: object, *, limit: int = 40) -> list[str]:
    if not isinstance(values, list):
        return []
    result: list[str] = []
    seen: set[str] = set()
    for item in values:
        if not isinstance(item, str):
            continue
        cleaned = clean_text(item)[:80]
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            result.append(cleaned)
            if len(result) >= limit:
                break
    return result


def parse_vision_payload(
    payload: dict,
    *,
    model: str,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
) -> VisionExtraction:
    """Convert raw model JSON into a traceable, privacy-safe FoodRecord."""
    name = clean_text(str(payload.get("name") or ""))[:120]
    brand_raw = payload.get("brand")
    brand = clean_text(str(brand_raw))[:80] if isinstance(brand_raw, str) and brand_raw.strip() else None
    image_kind = str(payload.get("image_kind") or "unknown").strip().lower()
    if image_kind not in _IMAGE_KINDS:
        image_kind = "unknown"
    ingredients = _clean_list(payload.get("ingredients"))
    allergens = _clean_list(payload.get("allergens"))
    ingredients_visible = bool(payload.get("ingredients_visible"))
    allergens_visible = bool(payload.get("allergens_visible"))
    serving_size = _finite_number(payload.get("serving_size"))
    serving_unit_raw = str(payload.get("serving_unit") or "").strip().lower()
    serving_unit = serving_unit_raw if serving_unit_raw in {"g", "ml"} else None
    basis_raw = str(payload.get("nutrition_basis") or "").strip().lower()
    basis = "100ml" if basis_raw == "100ml" else "100g"

    raw_nutrients = payload.get("nutrients") if isinstance(payload.get("nutrients"), dict) else {}
    nutrients: dict[str, float | None] = {}
    key_map = (
        ("energy_kcal", f"energy-kcal_{basis}"),
        ("proteins", f"proteins_{basis}"),
        ("fat", f"fat_{basis}"),
        ("carbohydrates", f"carbohydrates_{basis}"),
        ("sugars", f"sugars_{basis}"),
        ("sodium", f"sodium_{basis}"),
    )
    for src_key, dst_key in key_map:
        num = _finite_number(raw_nutrients.get(src_key))
        if num is not None:
            nutrients[dst_key] = round(num, 3)

    notes = clean_text(str(payload.get("notes") or ""))[:300]
    if not notes:
        notes = "已按图片可见信息提取，未清晰展示的配料、过敏原和营养值仍需以实物或包装为准。"

    display_name = name or (f"{brand} 食品" if brand else "图片识别食品（名称待核对）")
    # Only mark field keys present in raw when the model explicitly observed them on the label.
    raw_meta: dict[str, object] = {
        "image_kind": image_kind,
        "brand": brand,
        "ingredients_visible": ingredients_visible,
        "allergens_visible": allergens_visible,
        "notes": notes,
        "model": model,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }
    if ingredients_visible:
        raw_meta["ingredients"] = ingredients
    if allergens_visible:
        raw_meta["allergens"] = allergens

    record = FoodRecord(
        name=display_name,
        source="vision_image_extract",
        source_id=f"img-{uuid4().hex[:12]}",
        serving_size=serving_size,
        serving_unit=serving_unit,
        nutrients=nutrients,
        ingredients=ingredients,
        allergens=allergens,
        raw=raw_meta,
        data_version=f"视觉模型提取 · {model}",
    )
    return VisionExtraction(
        record=record,
        image_kind=image_kind,
        brand=brand,
        notes=notes,
        model=model,
        suggested_query=name,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )


def assess_vision_record(
    record: FoodRecord,
    hard_constraints: list[str],
    *,
    constraints_confirmed: bool,
) -> FoodAssessment:
    """Gate image-extracted foods: block hard conflicts, never auto-stamp unverified OCR as safe."""
    if not constraints_confirmed:
        unknown = ["allergies"]
        if not record.ingredients and not (record.raw or {}).get("ingredients_visible"):
            unknown.append("ingredients")
        return FoodAssessment(
            record,
            "needs_confirmation",
            ("hard_constraints_unknown", "image_extraction_requires_verification"),
            tuple(sorted(set(unknown))),
        )
    base = assess_record(record, hard_constraints)
    reasons = tuple(dict.fromkeys([*base.reasons, "image_extraction_requires_verification"]))
    if base.status == "blocked":
        return FoodAssessment(record, "blocked", reasons, base.unknown_fields)
    # Image extraction always requires user verification and must never be marked safe automatically.
    return FoodAssessment(record, "needs_confirmation", reasons, base.unknown_fields)


class OpenAICompatibleVisionProvider:
    """OpenAI-compatible multimodal chat/completions client (DashScope / GLM-4V / OpenAI)."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        timeout_seconds: float = 45,
        resolve_ip: str | None = None,
    ) -> None:
        url = urlsplit(base_url)
        if (
            url.scheme != "https"
            and not (url.scheme == "http" and url.hostname in {"127.0.0.1", "localhost", "::1"})
        ) or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ToolError("invalid_vision_config")
        if not api_key.strip() or not model.strip() or not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= 120:
            raise ToolError("invalid_vision_config")
        if any(c in api_key for c in "\r\n"):
            raise ToolError("invalid_vision_config")
        self._api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.model = model.strip()
        self.timeout_seconds = float(timeout_seconds)
        handlers = [NoRedirect()]
        if resolve_ip:
            if url.scheme != "https":
                raise ToolError("invalid_vision_config")
            handlers.extend([ProxyHandler({}), ResolvedHTTPSHandler(url.hostname, resolve_ip)])
        self._opener = build_opener(*handlers)

    def extract_food(self, image_data_url: str, *, hint: str = "") -> VisionExtraction:
        safe_data_url = validate_image_data_url(image_data_url)
        hint_clean = clean_text(hint)[:160]
        user_text = "请识别这张食品包装、营养标签、菜单或菜品图片中的可见信息，并按要求的 JSON 格式输出。"
        if hint_clean:
            user_text += f" 用户补充提示：{hint_clean}"
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": safe_data_url}},
                        {"type": "text", "text": user_text},
                    ],
                },
            ],
            "stream": False,
        }
        request = Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + self._api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with self._opener.open(request, timeout=self.timeout_seconds) as response:
                raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ToolError("model_response_too_large")
        except HTTPError as exc:
            status = exc.code
            try:
                exc.read(16000)
            except OSError:
                pass
            finally:
                exc.close()
            codes = {
                401: "model_authentication_failed",
                403: "model_access_denied",
                429: "model_rate_limited",
            }
            raise ToolError(codes.get(status, "model_http_failed")) from None
        except (TimeoutError, socket.timeout):
            raise ToolError("model_timeout") from None
        except URLError as exc:
            code = "model_timeout" if isinstance(exc.reason, (TimeoutError, socket.timeout)) else "model_connection_failed"
            raise ToolError(code) from None

        try:
            data = json.loads(raw)
            choice = data["choices"][0]
            content = choice["message"]["content"]
            if isinstance(content, list):
                content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
            if not isinstance(content, str) or not content.strip():
                raise ToolError("invalid_model_response")
            usage = data.get("usage") or {}
            in_tok = usage.get("prompt_tokens") if isinstance(usage.get("prompt_tokens"), int) else None
            out_tok = usage.get("completion_tokens") if isinstance(usage.get("completion_tokens"), int) else None
        except ToolError:
            raise
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ToolError("invalid_model_response") from None

        parsed = _extract_json_object(content)
        return parse_vision_payload(parsed, model=self.model, input_tokens=in_tok, output_tokens=out_tok)
