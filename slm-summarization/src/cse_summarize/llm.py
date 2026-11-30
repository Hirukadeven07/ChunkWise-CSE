"""A small Ollama client: the only file that talks to the model.

Ollama runs the model on this computer (or the Colab machine) and answers HTTP requests on
port 11434. We use its /api/chat endpoint with a JSON schema in `format`, so the model has to
answer in the shape we ask for ("structured output").
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol

from cse_summarize.config import Config

# Some models wrap their reasoning in <think>...</think> before the answer; we drop it.
THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


class LLMError(RuntimeError):
    """Ollama could not be reached, or the model is not available."""


@dataclass
class Answer:
    """One reply from the model: the parsed JSON, or the reason it failed."""

    data: dict | None
    error: str | None
    seconds: float
    attempts: int


class LLM(Protocol):
    """Anything that can answer a prompt with JSON. The tests use a fake one."""

    model: str

    def ask_json(self, prompt: str, schema: dict) -> Answer: ...


class OllamaLLM:
    def __init__(self, config: Config, model: str | None = None):
        self.host = config.ollama.host.rstrip("/")
        self.model = model or config.ollama.model
        self.timeout = config.ollama.timeout_s
        self.options = {
            "temperature": config.generation.temperature,
            "num_ctx": config.ollama.num_ctx,
            "num_predict": config.generation.max_answer_tokens,
        }
        self.max_retries = config.generation.max_retries

    def check(self) -> None:
        """Fail early, with a clear message, if Ollama is not running or the model is missing."""
        try:
            tags = self._request("GET", "/api/tags")
        except LLMError as exc:
            raise LLMError(f"cannot reach Ollama at {self.host}; is `ollama serve` running? ({exc})") from exc
        names = {m.get("name") for m in tags.get("models", [])} | {m.get("model") for m in tags.get("models", [])}
        if self.model not in names and f"{self.model}:latest" not in names:
            raise LLMError(f"model {self.model} is not pulled; run: ollama pull {self.model}")

    def ask_json(self, prompt: str, schema: dict) -> Answer:
        """Ask once, and retry up to max_retries times on an error or a reply that is not valid JSON."""
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "format": schema,
            "options": self.options,
            "stream": False,
        }
        start, error = time.monotonic(), "no attempt"
        for attempt in range(1, self.max_retries + 2):
            try:
                reply = self._request("POST", "/api/chat", body)
                text = THINK.sub("", reply.get("message", {}).get("content", "")).strip()
                data = json.loads(text)
                if isinstance(data, dict):
                    return Answer(data, None, time.monotonic() - start, attempt)
                error = "reply is JSON but not an object"
            except json.JSONDecodeError as exc:
                error = f"reply is not valid JSON: {exc}"
            except LLMError as exc:
                error = str(exc)
        return Answer(None, error, time.monotonic() - start, self.max_retries + 1)

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            self.host + path, data=data, method=method, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise LLMError(str(exc)) from exc
