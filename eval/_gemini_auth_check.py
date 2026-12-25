"""Temporary Gemini auth check. Prints status only, never the API key."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()
settings = get_settings()
key = settings.gemini_api_key or ""


def redact(text: object) -> str:
    value = str(text)
    if key:
        value = value.replace(key, "[REDACTED]")
    value = re.sub(r"(key=)[^&\s\"']+", r"\1[REDACTED]", value)
    value = re.sub(r"AIza[0-9A-Za-z_\-]+", "[REDACTED]", value)
    value = re.sub(r"AQ\.[0-9A-Za-z_\-]+", "[REDACTED]", value)
    return value


print("gemini_configured", bool(key) and not key.startswith("your-"))
print("gemini_model", settings.gemini_model)
print("key_length", len(key))

from google import genai  # noqa: E402

client = genai.Client(api_key=key)
try:
    resp = client.models.generate_content(
        model=settings.gemini_model,
        contents="Reply with the single word pong.",
    )
    text = (getattr(resp, "text", None) or "").strip()
    print("auth_call", "ok")
    print("reply_is_pong", text.lower() == "pong")
    print("reply_length", len(text))
except Exception as exc:  # noqa: BLE001
    print("auth_call", "failed")
    print("error_type", type(exc).__name__)
    print("error", redact(exc)[:800])

try:
    names = []
    for model in client.models.list():
        name = getattr(model, "name", "") or ""
        if "gemini" in name.lower():
            names.append(name)
    print("gemini_model_count", len(names))
    print("model_sample", ", ".join(names[:20]))
except Exception as exc:  # noqa: BLE001
    print("list_models", "failed")
    print("list_error_type", type(exc).__name__)
    print("list_error", redact(exc)[:500])
