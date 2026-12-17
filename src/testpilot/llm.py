"""Small provider-neutral LLM interface + Gemini implementation (+ a scripted fake for tests).

Agents call only `text(system, prompt)` and `json(system, prompt)`. Every Gemini response is stored in a
record/replay cache, so an interrupted benchmark resumes for free and results can be re-graded offline.
`salt` separates independent samples (run 1, 2, 3) that would otherwise share the same prompt.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

PRICE_IN_PER_M = 0.75    # gemini-3.5-flash, USD per 1M input tokens
PRICE_OUT_PER_M = 3.75   # USD per 1M output tokens (thinking tokens are billed as output)


@dataclass
class UsageStats:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_s: float = 0.0
    retries: int = 0
    cache_hits: int = 0

    def add(self, inp: int, out: int, latency: float) -> None:
        self.calls += 1
        self.input_tokens += inp
        self.output_tokens += out
        self.latency_s += latency

    @property
    def cost_usd(self) -> float:
        return self.input_tokens / 1e6 * PRICE_IN_PER_M + self.output_tokens / 1e6 * PRICE_OUT_PER_M

    def as_dict(self) -> dict:
        return {"calls": self.calls, "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "latency_s": round(self.latency_s, 1), "cost_usd": round(self.cost_usd, 4),
                "retries": self.retries, "cache_hits": self.cache_hits}


def parse_json(text: str):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}


class GeminiLLM:
    """Gemini via the official `google-genai` SDK. Reads GEMINI_API_KEY (or GOOGLE_API_KEY)."""

    def __init__(self, model: str | None = None, temperature: float = 0.2, salt: str = "",
                 cache_dir: str | None = None, max_retries: int = 6):
        from google import genai  # lazy: offline tests need neither the SDK nor a key

        self.client = genai.Client()
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
        self.temperature = temperature
        self.salt = salt
        self.max_retries = max_retries
        self.min_interval_s = float(os.getenv("GEMINI_MIN_INTERVAL_S", "0.5"))
        cache = os.getenv("GEMINI_CACHE_DIR", "results/llm_cache") if cache_dir is None else cache_dir
        self.cache_dir = Path(cache) if cache else None
        self.usage = UsageStats()
        self._lock = threading.Lock()
        self._last_call = 0.0

    def _key(self, system: str, prompt: str, mime: str) -> str:
        blob = json.dumps([self.model, self.temperature, self.salt, mime, system, prompt])
        return hashlib.sha256(blob.encode()).hexdigest()[:32]

    def _generate(self, system: str, prompt: str, mime: str = "text/plain") -> str:
        from google.genai import errors, types

        key = self._key(system, prompt, mime)
        path = self.cache_dir / f"{key}.json" if self.cache_dir else None
        if path and path.exists():
            d = json.loads(path.read_text(encoding="utf-8"))
            with self._lock:
                self.usage.cache_hits += 1
                self.usage.add(d["input_tokens"], d["output_tokens"], d["latency_s"])
            return d["text"]
        config = types.GenerateContentConfig(system_instruction=system, temperature=self.temperature,
                                             response_mime_type=mime)
        for attempt in range(self.max_retries + 1):
            with self._lock:   # gentle client-side pacing shared by all worker threads
                wait = self.min_interval_s - (time.time() - self._last_call)
                if wait > 0:
                    time.sleep(wait)
                self._last_call = time.time()
            t0 = time.time()
            try:
                resp = self.client.models.generate_content(model=self.model, contents=prompt, config=config)
            except (errors.ClientError, errors.ServerError) as e:
                code = getattr(e, "code", None)
                if (code == 429 or (code and code >= 500)) and attempt < self.max_retries:
                    with self._lock:
                        self.usage.retries += 1
                    m = re.search(r"retry in ([\d.]+)s", str(e))
                    time.sleep(min(120, float(m.group(1)) + 1 if m else 5 * 2 ** attempt))
                    continue
                raise
            latency = time.time() - t0
            parts = (resp.candidates[0].content.parts or []) if resp.candidates and resp.candidates[0].content else []
            text = "".join(p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False))
            um = resp.usage_metadata
            inp = (um.prompt_token_count or 0) if um else 0
            out = ((um.candidates_token_count or 0) + (um.thoughts_token_count or 0)) if um else 0
            with self._lock:
                self.usage.add(inp, out, latency)
            if path:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"model": self.model, "text": text, "input_tokens": inp,
                                            "output_tokens": out, "latency_s": round(latency, 2)}), encoding="utf-8")
            return text
        raise RuntimeError("unreachable")

    def text(self, system: str, prompt: str) -> str:
        return self._generate(system, prompt)

    def json(self, system: str, prompt: str):
        return parse_json(self._generate(system, prompt, "application/json"))


class ScriptedLLM:
    """Deterministic stand-in for tests: `fn(role, system, prompt) -> str`, role is 'text' or 'json'."""

    def __init__(self, fn: Callable[[str, str, str], str]):
        self.fn = fn
        self.usage = UsageStats()
        self.prompts: list[tuple[str, str]] = []
        self._lock = threading.Lock()

    def text(self, system: str, prompt: str) -> str:
        with self._lock:
            self.usage.add(0, 0, 0)
            self.prompts.append((system, prompt))
        return self.fn("text", system, prompt)

    def json(self, system: str, prompt: str):
        with self._lock:
            self.usage.add(0, 0, 0)
            self.prompts.append((system, prompt))
        return parse_json(self.fn("json", system, prompt))
