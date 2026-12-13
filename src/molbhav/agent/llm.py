"""Frontier LLM backends with spend metering. Default: `claude-sonnet-5-5`, medium effort, prompt
caching on. `claude -p` is the dev fallback (recorded as model "claude-cli").
Every call is checked against the budget before and recorded after."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass

API_MODEL = "claude-sonnet-5-5"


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


def get_backend(name: str | None = None, model: str | None = None, **kw):
    name = name or os.environ.get("MOLBHAV_LLM") or (
        "anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "claude-cli")
    if name == "anthropic":
        return AnthropicBackend(model or API_MODEL, **kw)
    return ClaudeCLIBackend(model or "sonnet", **kw)
