"""Optional LLM hook. OFF by default: Ripple works fully offline with its built-in language rules.

Turn on with  RIPPLE_LLM=anthropic  and  ANTHROPIC_API_KEY=...  (model: RIPPLE_LLM_MODEL, default claude-haiku-5-5).
Safety rule: the LLM is only ever given text the RECIPIENT is cleared to see (see translate.py). The key is read from the
environment and never logged or stored.
"""
from __future__ import annotations

import json
import os
import urllib.request

API_URL = "https://api.anthropic.com/v1/messages"


class AnthropicLLM:
    name = "anthropic"

    def __init__(self, api_key: str, model: str = "claude-haiku-5-5", post=None):
        self._key, self.model = api_key, model
        self._post = post or self._http_post  # injectable for tests

    def _http_post(self, payload: dict) -> dict:
        req = urllib.request.Request(API_URL, data=json.dumps(payload).encode(), method="POST", headers={
            "content-type": "application/json", "x-api-key": self._key, "anthropic-version": "2023-06-01"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())

    def complete(self, prompt: str, max_tokens: int = 300) -> str:
        out = self._post({"model": self.model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]})
        return "".join(b.get("text", "") for b in out.get("content", [])).strip()


def llm_from_env():
    if os.environ.get("RIPPLE_LLM", "").lower() != "anthropic":
        return None
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError("RIPPLE_LLM=anthropic needs ANTHROPIC_API_KEY")
    return AnthropicLLM(key, os.environ.get("RIPPLE_LLM_MODEL", "claude-haiku-5-5"))
