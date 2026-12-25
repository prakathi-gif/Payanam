"""The only place that talks to a language model.

LLM_PROVIDER=groq | ollama | rules. "rules" means no model at all: every agent
then uses its plain Python fallback. It is the default in replay mode.
"""
import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from ..config import DATA, mode, setting
from ..tracing import mask, observe

T = TypeVar("T", bound=BaseModel)

CACHE = DATA / "cache" / "llm"
USAGE = DATA / "cache" / "llm_usage.json"
MAX_CALLS_PER_RUN = 12
GROQ_DAILY_LIMIT = 100  # free plan, https://console.groq.com/docs/rate-limits
GROQ_SECONDS_BETWEEN_CALLS = 6.5  # free plan allows 10 a minute


class LLMUnavailable(RuntimeError):
    """No usable answer. The caller falls back to plain rules and says so."""


class QuotaReached(LLMUnavailable):
    """The daily limit is used up. Evaluation runs stop here and resume later."""


def strict_schema(model: type[BaseModel]) -> dict:
    """Strict mode needs every field required and no extra fields."""
    def fix(node):
        if isinstance(node, dict):
            node = {k: fix(v) for k, v in node.items() if k not in ("default", "title")}
            if node.get("type") == "object" and "properties" in node:
                node["required"] = list(node["properties"])
                node["additionalProperties"] = False
            return node
        return [fix(v) for v in node] if isinstance(node, list) else node
    schema = model.model_json_schema()
    # A field could itself be called "title", so protect property names.
    names = {k for d in [schema, *schema.get("$defs", {}).values()] for k in d.get("properties", {})}
    assert not names & {"default", "title"}, "rename this field"
    return fix(schema)


class LLM:
    _pace = threading.Lock()
    _last_call = 0.0

    def __init__(self, provider: str | None = None, model: str | None = None,
                 max_calls: int = MAX_CALLS_PER_RUN, use_cache: bool = True):
        self.provider = provider or setting("LLM_PROVIDER") or ("groq" if mode() == "live" else "rules")
        if self.provider not in ("groq", "ollama", "rules"):
            raise ValueError("LLM_PROVIDER must be groq, ollama or rules")
        self.model = model or setting("LLM_MODEL") or \
            ("openai/gpt-oss-120b" if self.provider == "groq" else "qwen3:4b")
        self.max_calls = max_calls
        self.use_cache = use_cache
        self.calls = self.tokens = 0
        self.seconds = 0.0

    def ask(self, agent: str, system: str, user: str, answer: type[T], check=None) -> T:
        """Get a validated answer. A bad answer is sent back once with the error.

        check(answer) may raise ValueError for rules a schema cannot express.
        """
        if self.provider == "rules":
            raise LLMUnavailable("no language model is switched on")
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        for attempt in (1, 2):
            text = self._complete(agent, messages, strict_schema(answer), answer.__name__)
            try:
                result = answer.model_validate_json(text)
                if check:
                    check(result)
                return result
            except (ValidationError, ValueError) as error:
                messages += [{"role": "assistant", "content": text},
                             {"role": "user", "content": f"That answer is not valid: {str(error)[:600]}. Answer again."}]
        raise LLMUnavailable("the model gave an invalid answer twice")

    def _complete(self, agent: str, messages: list[dict], schema: dict, name: str) -> str:
        body = {"model": self.model, "messages": messages, "temperature": 0, "seed": 7,
                "response_format": {"type": "json_schema",
                                    "json_schema": {"name": name, "strict": True, "schema": schema}}}
        if "gpt-oss" in self.model and self.provider == "groq":
            body |= {"reasoning_effort": "low", "max_completion_tokens": 2000}
        key = hashlib.sha256(json.dumps([self.provider, body], sort_keys=True).encode()).hexdigest()
        path = CACHE / f"{key}.json"
        if self.use_cache and path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
        else:
            if self.calls >= self.max_calls:
                raise LLMUnavailable(f"the limit of {self.max_calls} model calls per run was reached")
            with observe(agent, "generation", model=self.model, input=mask(messages[-1]["content"])) as span:
                saved = self._send(body)
                span.update(output=saved["text"], usage_details=saved["usage"])
            if self.use_cache:
                CACHE.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(saved), encoding="utf-8")
        # Cached answers still count, so evaluation numbers do not depend on
        # how many times a run was interrupted.
        self.calls += 1
        self.tokens += saved["usage"]["input"] + saved["usage"]["output"]
        self.seconds += saved["seconds"]
        return saved["text"]

    def _send(self, body: dict) -> dict:
        if self.provider == "groq":
            url, key = "https://api.groq.com/openai/v1/chat/completions", setting("GROQ_API_KEY")
            if not key:
                raise LLMUnavailable("GROQ_API_KEY is not set")
        else:
            url, key = "http://localhost:11434/v1/chat/completions", "ollama"
        request = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "travel-planner"})
        for attempt in range(3):
            if self.provider == "groq":
                self._wait_and_count()
            started = time.monotonic()
            try:
                with urllib.request.urlopen(request, timeout=120) as reply:
                    data = json.load(reply)
                return {"text": data["choices"][0]["message"]["content"] or "",
                        "seconds": round(time.monotonic() - started, 2),
                        "usage": {"input": data["usage"]["prompt_tokens"],
                                  "output": data["usage"]["completion_tokens"]}}
            except urllib.error.HTTPError as error:
                if error.code == 429:
                    wait = float(error.headers.get("retry-after") or 30)
                    if wait > 90:
                        raise QuotaReached("the model's rate limit needs a long wait") from None
                    time.sleep(wait + 1)
                elif error.code >= 500 and attempt < 2:
                    time.sleep(3)
                else:
                    raise LLMUnavailable(f"the model answered HTTP {error.code}") from None
            except (OSError, ValueError, KeyError, IndexError) as error:
                raise LLMUnavailable(f"the model could not be reached ({type(error).__name__})") from None
        raise QuotaReached("the model kept refusing because of its rate limit")

    def _wait_and_count(self) -> None:
        with LLM._pace:
            today, used = datetime.now().strftime("%Y-%m-%d"), {}
            if USAGE.exists():
                used = json.loads(USAGE.read_text()).get(today, {})
            if used.get(self.model, 0) >= GROQ_DAILY_LIMIT:
                raise QuotaReached("today's Groq calls are used up")
            time.sleep(max(0, LLM._last_call + GROQ_SECONDS_BETWEEN_CALLS - time.monotonic()))
            LLM._last_call = time.monotonic()
            used[self.model] = used.get(self.model, 0) + 1
            USAGE.parent.mkdir(parents=True, exist_ok=True)
            USAGE.write_text(json.dumps({today: used}))
