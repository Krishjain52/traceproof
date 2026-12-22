"""Small Gemini REST client: disk cache, request pacing, retries and token counts."""

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class QuotaExhausted(RuntimeError):
    """The free daily allowance is used up. Stop, and resume later from the cache."""


def read_key(env_file: Path = Path(".env")) -> str:
    if key := os.environ.get("GEMINI_API_KEY"):
        return key
    lines = env_file.read_text().splitlines() if env_file.exists() else []
    values = [
        v.split("=", 1)[1].strip().strip("\"'") for v in lines if v.startswith("GEMINI_API_KEY=")
    ]
    if not values or not values[-1]:
        raise SystemExit("Set GEMINI_API_KEY in .env")
    return values[-1]


class Gemini:
    def __init__(
        self, model: str, cache: Path = Path("data/llm_cache"), rpm: float = 10, seed: int = 7
    ):
        self.model, self.cache, self.gap, self.seed = model, cache, 60 / rpm, seed
        self.next_slot, self.lock = 0.0, threading.Lock()
        cache.mkdir(parents=True, exist_ok=True)

    def generate(self, system: str, contents: list, tools: list, allowed: list[str]) -> dict:
        """Return {content, usage, seconds, cached, version}. The model must call a function."""
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "tools": [{"functionDeclarations": tools}],
            "toolConfig": {
                "functionCallingConfig": {"mode": "ANY", "allowedFunctionNames": allowed}
            },
            "generationConfig": {"temperature": 0, "seed": self.seed, "maxOutputTokens": 8192},
        }
        payload = json.dumps(body, sort_keys=True, default=str).encode()
        name = hashlib.sha256(self.model.encode() + b"\n" + payload).hexdigest()
        path = self.cache / f"{name}.json"
        if path.exists():
            return json.loads(path.read_text()) | {"cached": True}
        raw, seconds = self._post(payload)
        candidate = (raw.get("candidates") or [{}])[0]
        usage = raw.get("usageMetadata", {})
        out = {
            "content": candidate.get("content") or {"role": "model", "parts": []},
            "finish": candidate.get("finishReason"),
            "usage": {
                "input": usage.get("promptTokenCount", 0),
                "output": usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
            },
            "seconds": seconds,
            "version": raw.get("modelVersion"),
        }
        path.write_text(json.dumps(out))
        return out | {"cached": False}

    def _post(self, payload: bytes) -> tuple[dict, float]:
        for attempt in range(6):
            with self.lock:  # threads share one request rate
                slot = max(time.monotonic(), self.next_slot)
                self.next_slot = slot + self.gap
            time.sleep(max(0.0, slot - time.monotonic()))
            began = time.monotonic()
            request = urllib.request.Request(
                URL.format(model=self.model),
                data=payload,
                headers={"x-goog-api-key": read_key(), "Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(request, timeout=120) as r:
                    return json.load(r), round(time.monotonic() - began, 2)
            except urllib.error.HTTPError as e:
                text = e.read().decode(errors="replace")
                if e.code == 429 and "PerDay" in text:
                    raise QuotaExhausted(text[:1500]) from None
                if e.code not in (429, 500, 502, 503, 504):
                    raise RuntimeError(f"HTTP {e.code}: {text[:800]}") from None
            except (urllib.error.URLError, TimeoutError):
                pass
            time.sleep(min(60, 5 * 2**attempt))
        raise RuntimeError("the model service kept failing; rerun to continue from the cache")
