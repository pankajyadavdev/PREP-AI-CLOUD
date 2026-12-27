"""Server-side Groq chat client shared by all generation tools."""
import math
import os
import re
import time

import requests

ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-20b"


class AIError(RuntimeError):
    """A message safe to display in the student interface."""


def model_name():
    return os.getenv("GROQ_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL


def settings():
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise AIError("Set a valid GROQ_API_KEY in the server environment or Cloud Run secrets.")
    model = model_name()
    if not re.fullmatch(r"[A-Za-z0-9_./:-]+", model):
        raise AIError("Set GROQ_MODEL to a single Groq chat model ID.")
    try:
        timeout = int(os.getenv("AI_TIMEOUT_SECONDS", "180"))
        if not 10 <= timeout <= 600:
            raise ValueError
    except ValueError:
        raise AIError("AI_TIMEOUT_SECONDS must be an integer from 10 to 600.") from None
    return model, key, timeout


def _retry_delay(response):
    try:
        delay = float(response.headers.get("retry-after", ""))
        return max(1, math.ceil(delay)) if math.isfinite(delay) and delay >= 0 else None
    except (ValueError, TypeError):
        return None


def generate(prompt, max_tokens=2400, temperature=0.2, *, json_object=False):
    model, key, timeout = settings()
    payload = {
        "model": model, "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature, "max_completion_tokens": max_tokens, "stream": False,
    }
    if model in {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}:
        payload.update(include_reasoning=False, reasoning_effort="low")
    if json_object:
        payload["response_format"] = {"type": "json_object"}
    for attempt in range(2):
        try:
            result = requests.post(
                ENDPOINT, json=payload, headers={"Authorization": f"Bearer {key}"},
                timeout=(10, timeout), allow_redirects=False,
            )
        except requests.Timeout:
            raise AIError("Groq timed out. Try a shorter request.") from None
        except requests.RequestException:
            raise AIError("Cannot reach Groq. Check the server's internet connection.") from None
        if result.status_code != 429:
            break
        delay = _retry_delay(result)
        if attempt == 0 and delay is not None and delay <= 12:
            time.sleep(delay)
            continue
        hint = f"Retry in {delay} seconds." if delay else "Check the limits in Groq Console."
        raise AIError(f"Groq rate limit reached (429). {hint}")
    if result.status_code == 401:
        raise AIError("Groq rejected the key (401). Check the GROQ_API_KEY secret and redeploy.")
    if result.status_code in (403, 404):
        raise AIError("Check GROQ_MODEL and model access in your Groq project.")
    if result.status_code == 413:
        raise AIError("This request exceeds the Groq token limit. Shorten your input or split the document.")
    if result.status_code in (400, 422):
        raise AIError("Groq rejected the request. Check the model ID and input size, then retry.")
    if result.status_code != 200:
        raise AIError(f"Groq returned HTTP {result.status_code}. Check the service and your account.")
    try:
        choice = result.json()["choices"][0]
        if choice.get("finish_reason") == "length":
            raise AIError("Groq reached the output limit. Ask for a shorter answer or fewer questions.")
        content = choice["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError
    except (KeyError, IndexError, TypeError, AttributeError, ValueError):
        raise AIError("Groq returned no usable answer. Check the selected chat model.") from None
    return content.strip()


def check_connection():
    generate("Reply with the single word OK.", max_tokens=256)
