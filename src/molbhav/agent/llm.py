"""Frontier LLM backends with spend metering. Default: `claude-sonnet-5-5`, medium effort, prompt
caching on. `claude -p` is the dev fallback (recorded as model "claude-cli").
Every call is checked against the budget before and recorded after."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass

API_MODEL = "claude-sonnet-5-5"


def api_key_available() -> bool:
    """True when ANTHROPIC_API_KEY is in the environment or in ./.env. A key found in .env is loaded
    into this process's environment (never printed) so the SDK sees it."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return True
    from pathlib import Path

    env = Path(".env")
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("ANTHROPIC_API_KEY=") and line.split("=", 1)[1].strip():
                os.environ["ANTHROPIC_API_KEY"] = line.split("=", 1)[1].strip().strip("\"'")
                return True
    return False


@dataclass
class Reply:
    text: str
    tokens_in: int = 0  # total input = uncached + cache_read + cache_write
    tokens_out: int = 0
    cache_read: int = 0
    cache_write: int = 0


def _spend():
    try:
        from molbhav.eval import spend

        return spend
    except ImportError:  # eval not landed: run unmetered rather than fail
        return None


class AnthropicBackend:
    name = "anthropic"

    def __init__(self, model: str = API_MODEL, effort: str = "medium", run_id: str = "dev",
                 label: str = "agent"):
        import anthropic

        self.client, self.model, self.effort = anthropic.Anthropic(), model, effort
        self.run_id, self.label = run_id, label

    def complete(self, system: str, messages: list[dict], images: list[str] | None = None) -> Reply:
        if images:  # the frontier reads the picture itself: attach it to the last user message
            import base64
            from pathlib import Path

            blocks = []
            for im in images:
                data = base64.standard_b64encode(Path(im).read_bytes()).decode()
                ext = Path(im).suffix.lower().lstrip(".")
                if ext == "pdf":
                    blocks.append({"type": "document", "source": {
                        "type": "base64", "media_type": "application/pdf", "data": data}})
                else:
                    mt = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
                          "webp": "image/webp"}.get(ext, "image/jpeg")
                    blocks.append({"type": "image", "source": {
                        "type": "base64", "media_type": mt, "data": data}})
            last = messages[-1]
            messages = [*messages[:-1], {"role": last["role"],
                                         "content": [*blocks, {"type": "text",
                                                               "text": last["content"]}]}]
        sp = _spend()
        if sp:
            est = sum(len(m["content"]) if isinstance(m["content"], str) else 1500
                      for m in messages) // 3 + len(system) // 3
            sp.check(self.model, est_in=est, est_out=2000)
        with self.client.messages.stream(
            model=self.model, max_tokens=8000, system=system, messages=messages,
            cache_control={"type": "ephemeral"}, output_config={"effort": self.effort},
        ) as s:
            r = s.get_final_message()
        if r.stop_reason == "refusal":
            raise RuntimeError(f"model refusal: {getattr(r, 'stop_details', None)}")
        if sp:
            sp.usage_record(self.run_id, self.model, r.usage, label=self.label)
        u = r.usage
        cr, cw = u.cache_read_input_tokens or 0, u.cache_creation_input_tokens or 0
        text = "".join(b.text for b in r.content if b.type == "text")
        return Reply(text, u.input_tokens + cr + cw, u.output_tokens, cr, cw)


class ClaudeCLIBackend:
    """Dev-only: headless `claude -p`, tools disabled."""

    name = "claude-cli"

    def __init__(self, model: str | None = "sonnet", run_id: str = "dev", label: str = "agent"):
        self.model, self.run_id, self.label = model, run_id, label

    def complete(self, system: str, messages: list[dict], images: list[str] | None = None) -> Reply:
        convo = "\n\n".join(f"[{m['role'].upper()}]\n{m['content']}" for m in messages)
        tools = ["--tools", ""]
        if images:  # headless: let it Read exactly these image files, nothing else
            convo += ("\n\nImage file(s) of the message, open them with the Read tool: "
                      + ", ".join(images))
            tools = ["--tools", "Read", "--allowedTools", "Read"]
        cmd = ["claude", "-p", "--output-format", "json", "--no-session-persistence", *tools, "--system-prompt", system]
        if self.model:
            cmd += ["--model", self.model]
        p = subprocess.run(cmd, input=convo, capture_output=True, text=True, timeout=600,
                           check=False)
        if p.returncode != 0:
            raise RuntimeError(f"claude -p failed: {p.stderr[:300]}")
        d = json.loads(p.stdout)
        u = d.get("usage", {})
        cr, cw = u.get("cache_read_input_tokens", 0), u.get("cache_creation_input_tokens", 0)
        tin = u.get("input_tokens", 0) + cr + cw
        sp = _spend()
        if sp:
            sp.record(self.run_id, "claude-cli", u.get("input_tokens", 0),
                      u.get("output_tokens", 0), cr, cw, self.label)
        return Reply(d.get("result", ""), tin, u.get("output_tokens", 0), cr, cw)


class SieChatBackend:
    """Gemma-4-31B on SIE Serverless behind the same `complete` interface: drafts, extracts and
    parses requests with no frontier tokens. Tokens and credits land in the SIE usage log, tagged
    with the message being worked on (usage_context)."""

    name = "sie-chat"

    def __init__(self, model: str | None = None, run_id: str = "dev", label: str = "agent",
                 max_tokens: int = 700):
        from molbhav.sie.llm import GEMMA

        self.model, self.run_id, self.label, self.max_tokens = model or GEMMA, run_id, label, max_tokens

    def complete(self, system: str, messages: list[dict], images: list[str] | None = None) -> Reply:
        import time

        import httpx

        from molbhav.sie import serverless as sl
        from molbhav.sie.client import _load_dotenv_key
        from molbhav.sie.llm import ChatUnavailable, log_call

        key = _load_dotenv_key()  # the picture is not sent: its OCR text is already in the message
        if not key:
            raise ChatUnavailable("no SIE_API_KEY")
        if not sl.budget_ok():
            raise ChatUnavailable("Serverless stop reached")
        msgs = [{"role": "system", "content": system}, *[{"role": m["role"], "content": m["content"]}
                                                          for m in messages]]
        t0, err = time.time(), ""
        for i in range(4):
            r = httpx.post(f"{sl.SERVERLESS_URL}/v1/chat/completions",
                           headers={"Authorization": f"Bearer {key}"},
                           json={"model": self.model, "messages": msgs, "max_tokens": self.max_tokens,
                                 "temperature": 0}, timeout=60)
            if r.status_code in (429, 503) and i < 3:
                err = str(r.status_code)
                time.sleep(min(float(r.headers.get("Retry-After", 2 * (i + 1))), 8))
                continue
            if r.status_code >= 400:
                raise ChatUnavailable(f"HTTP {r.status_code}")
            out = r.json()
            u = out.get("usage") or {}
            cr = sl.chat_credits(out) or 0
            sl.record(os.environ.get("MOLBHAV_RUN_ID") or self.run_id, self.model, sl.usd(cr))
            tin, tout = int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0))
            log_call("chat", self.model, t0, f"{self.model.split('/')[-1].split(':')[0]} via SIE Serverless",
                     credits=cr, tokens_in=tin, tokens_out=tout, purpose=self.label)
            return Reply((out["choices"][0]["message"]["content"] or "").strip(), tin, tout)
        raise ChatUnavailable(f"HTTP {err}")


def get_backend(name: str | None = None, model: str | None = None, **kw):
    name = name or os.environ.get("MOLBHAV_LLM") or (
        "anthropic" if api_key_available() else "claude-cli")
    if name == "sie-chat":
        return SieChatBackend(model, **{k: v for k, v in kw.items() if k in ("run_id", "label")})
    if name == "anthropic" and api_key_available():
        return AnthropicBackend(model or API_MODEL, **kw)
    return ClaudeCLIBackend(model or "sonnet", **kw)
