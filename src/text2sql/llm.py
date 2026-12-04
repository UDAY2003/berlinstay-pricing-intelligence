"""Provider-agnostic LLM client (stdlib only). Configure with environment variables or Streamlit secrets:

  LLM_PROVIDER  anthropic | openai | none          (openai = any OpenAI-compatible /chat/completions endpoint)
  LLM_API_KEY   the key (also accepted: ANTHROPIC_API_KEY / OPENAI_API_KEY)
  LLM_MODEL     model id of your provider (required; no default is built in)
  LLM_BASE_URL  optional endpoint override (default: provider's public API)
  LLM_TIMEOUT   seconds (default 30)
The key is read at runtime and never logged, printed or stored.
"""
import json
import os
import time
import urllib.error
import urllib.request


class ProviderError(Exception):
    """LLM call failed; message is safe to show (never contains the key)."""


RETRY_STATUS = {429, 500, 502, 503, 504}      # rate limit and transient server errors are retried; auth/billing/model errors are not


class _Base:
    """Shared HTTP handling. Optional environment settings (all have safe defaults):
      LLM_MAX_RETRIES  retries on 429/5xx/timeouts (default 2: the app must not hang; the evaluation uses more)
      LLM_RETRY_WAIT   first wait in seconds, doubled each retry, capped at 60 (a Retry-After header wins)
      LLM_MIN_INTERVAL minimum seconds between calls, to stay under a free-tier requests-per-minute limit (default 0)"""

    def __init__(self, key, model, base_url, timeout):
        self._key, self.model, self.base_url, self.timeout = key, model, base_url, timeout
        self.max_retries = int(os.environ.get("LLM_MAX_RETRIES", 2))
        self.retry_wait = float(os.environ.get("LLM_RETRY_WAIT", 2))
        self.min_interval = float(os.environ.get("LLM_MIN_INTERVAL", 0))
        self._last = 0.0

    def _post(self, url, headers, payload):
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"content-type": "application/json", **headers})
        attempt = 0
        while True:
            pause = self.min_interval - (time.monotonic() - self._last)
            if pause > 0:
                time.sleep(pause)
            self._last = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.loads(r.read())
            except urllib.error.HTTPError as e:
                if e.code in RETRY_STATUS and attempt < self.max_retries:
                    ra = e.headers.get("Retry-After") if e.headers else None
                    time.sleep(min(float(ra) if ra and ra.replace(".", "", 1).isdigit() else self.retry_wait * 2 ** attempt, 60))
                    attempt += 1
                    continue
                detail = ""
                try:                                   # providers return {"error": {"type"/"code": ...}}; never contains our key
                    err = json.loads(e.read()).get("error", {})
                    err = err if isinstance(err, dict) else {}
                    detail = " (" + ", ".join(str(err[k]) for k in ("type", "code") if err.get(k)) + ")" if (err.get("type") or err.get("code")) else ""
                except Exception:
                    pass
                raise ProviderError(f"LLM provider returned HTTP {e.code}{detail}.")
            except Exception as e:
                if attempt < self.max_retries:                  # timeouts and connection resets are usually transient
                    time.sleep(min(self.retry_wait * 2 ** attempt, 60))
                    attempt += 1
                    continue
                raise ProviderError(f"LLM provider unreachable ({type(e).__name__}).")


class AnthropicProvider(_Base):
    name = "anthropic"

    def complete(self, system: str, user: str, max_tokens: int = 700) -> str:
        r = self._post(f"{self.base_url.rstrip('/')}/v1/messages", {"x-api-key": self._key, "anthropic-version": "2023-06-01"},
                       {"model": self.model, "max_tokens": max_tokens, "temperature": 0, "system": system,
                        "messages": [{"role": "user", "content": user}]})
        try:
            return "".join(b.get("text", "") for b in r["content"])
        except Exception:
            raise ProviderError("Unexpected response format from provider.")


class OpenAICompatProvider(_Base):
    name = "openai"

    def complete(self, system: str, user: str, max_tokens: int = 700) -> str:
        r = self._post(f"{self.base_url.rstrip('/')}/chat/completions", {"authorization": f"Bearer {self._key}"},
                       {"model": self.model, "max_tokens": max_tokens, "temperature": 0,
                        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        try:
            return r["choices"][0]["message"]["content"]
        except Exception:
            raise ProviderError("Unexpected response format from provider.")


def _model(get) -> str:
    m = get("LLM_MODEL")
    if not m:
        raise ProviderError("LLM_MODEL is not set. Set it to the model id offered by your provider.")
    return m


def get_provider(secrets=None, env=None):
    """Return a provider or None (= demo mode). `secrets` may be Streamlit's st.secrets (mapping) or None."""
    env = os.environ if env is None else env
    get = lambda k, d=None: (secrets.get(k) if secrets is not None and k in secrets else None) or env.get(k) or d
    kind = (get("LLM_PROVIDER") or "").lower()
    if kind in ("", "none"):
        return None
    timeout = float(get("LLM_TIMEOUT", 30))
    if kind == "anthropic":
        key = get("LLM_API_KEY") or get("ANTHROPIC_API_KEY")
        return AnthropicProvider(key, _model(get), get("LLM_BASE_URL", "https://api.anthropic.com"), timeout) if key else None
    if kind == "openai":
        key = get("LLM_API_KEY") or get("OPENAI_API_KEY")
        return OpenAICompatProvider(key, _model(get), get("LLM_BASE_URL", "https://api.openai.com/v1"), timeout) if key else None
    raise ProviderError(f"Unknown LLM_PROVIDER '{kind}' (use anthropic, openai or none).")
