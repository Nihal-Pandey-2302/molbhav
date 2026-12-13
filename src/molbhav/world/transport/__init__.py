"""One interface for "send to a supplier" and "a supplier's message arrived" (FW3).

    t = LocalTransport(sims, humans)            # simulators, and people on the supplier page
    t = WhatsAppCloud.from_env()                # WhatsApp Cloud API; None unless fully configured
    t.send(out)                                 # an OutboundMessage to out.supplier_id
    for msg in t.poll():                        # InboundMessages that arrived since the last poll
        ...

The engine does not care which one it has. Inbound messages are untrusted: a transport only
produces InboundMessage records (kind text, voice, photo or pdf, raw_path for media) and tags nothing;
reading, screening and matching are the pipeline's job.

Rules every transport follows:
- `send` is the only way out and returns a SendResult; a transport that cannot or may not send returns
  ok=False with a reason (it never raises for policy reasons) so the audit can log the refusal.
- Every InboundMessage carries the thread id of the latest outbound to that supplier (`thread_id`
  below), so the engine can key on it.
- No transport sends to a real number unless it was configured to (see whatsapp.py).
"""

from __future__ import annotations

import queue
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from molbhav.contracts import InboundMessage, OutboundMessage


@dataclass
class SendResult:
    ok: bool
    transport: str
    external_id: str | None = None  # e.g. the WhatsApp message id
    reason: str = ""  # why not, when ok is False


class Transport(Protocol):
    name: str

    def send(self, out: OutboundMessage) -> SendResult: ...

    def poll(self) -> list[InboundMessage]: ...


class LocalTransport:
    """Simulators answer at once (in a worker thread, so slow model calls do not block the caller);
    humans answer through `deliver()`, which the supplier page's upload/typing handler calls."""

    name = "local"

    def __init__(self, sims: dict, humans: set[str] | list[str] = (), clock=None):
        self.sims, self.humans = dict(sims), set(humans)
        self._q: queue.Queue[InboundMessage] = queue.Queue()
        self._threads: dict[str, str] = {}
        self._lock = threading.Lock()
        self._busy: list[threading.Thread] = []
        self._clock = clock or (lambda: datetime.now(UTC).astimezone().isoformat(timespec="seconds"))
        self.outbox: dict[str, list[OutboundMessage]] = {}  # what each supplier was sent (supplier page)

    def thread_for(self, supplier_id: str) -> str | None:
        return self._threads.get(supplier_id)

    def send(self, out: OutboundMessage) -> SendResult:
        sid = out.supplier_id
        with self._lock:
            self._threads[sid] = out.thread_id
            self.outbox.setdefault(sid, []).append(out)
        if sid in self.humans:
            return SendResult(True, self.name, reason="waiting for the person at the supplier page")
        sim = self.sims.get(sid)
        if sim is None:
            return SendResult(False, self.name, reason=f"no simulator or person for supplier {sid}")
        t = threading.Thread(target=self._answer, args=(sim, out), daemon=True)
        self._busy.append(t)
        t.start()
        return SendResult(True, self.name)

    def _answer(self, sim, out: OutboundMessage) -> None:
        try:
            msg = sim.reply(out, self._clock())
        except Exception as exc:  # noqa: BLE001  a failing simulator must not kill the session
            self._q.put(InboundMessage(
                msg_id=f"{out.supplier_id}-err-{out.out_id}", thread_id=out.thread_id,
                supplier_id=out.supplier_id, ts=self._clock(), kind="text",
                raw_text=f"[simulator error: {type(exc).__name__}]"))
            return
        if msg is not None:
            self._q.put(msg)

    def deliver(self, msg: InboundMessage) -> None:
        """A person's reply from the supplier page (text, or a file already saved at raw_path)."""
        msg.thread_id = self._threads.get(msg.supplier_id) or msg.thread_id
        self._q.put(msg)

    def poll(self) -> list[InboundMessage]:
        out = []
        while True:
            try:
                out.append(self._q.get_nowait())
            except queue.Empty:
                return out

    def wait(self, timeout: float = 30.0) -> None:
        """Block until every simulator answer started so far has been queued (tests, scripted runs)."""
        for t in list(self._busy):
            t.join(timeout)
