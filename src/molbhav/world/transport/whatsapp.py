"""WhatsApp Cloud API transport, built and tested against a mock only. OFF unless configured.

Nothing here talks to a real number in this repository's tests or by default. To turn it on the user
sets, in `.env` or the environment (secrets never printed or logged):

    MOLBHAV_WA_ENABLED=1                 the switch; absent or not "1" means off
    MOLBHAV_WA_PHONE_NUMBER_ID=...       the sending number's id (Meta developer console)
    MOLBHAV_WA_ACCESS_TOKEN=...          a token for that number
    MOLBHAV_WA_APP_SECRET=...            verifies the X-Hub-Signature-256 of inbound webhooks
    MOLBHAV_WA_VERIFY_TOKEN=...          answers Meta's GET hub.challenge handshake
    MOLBHAV_WA_DIRECTORY=path.json       {"S01": "9198xxxxxxxx", ...}: supplier id -> E.164 digits.
                                         Only these numbers can be messaged or heard from.
    MOLBHAV_WA_API_VERSION=v21.0         optional
    MOLBHAV_WA_MEDIA_DIR=dir             optional, where inbound media is saved

Receiving: the web server (ship's UI server) routes GET to `verify(params)` and POST to
`handle_webhook(raw_body, signature_header)`, and passes the returned InboundMessages to the engine
via `poll()`. A webhook with a bad signature, or from a number not in the directory, produces
nothing. Voice notes, photos and PDFs are downloaded through the media endpoint, size- and
type-checked, and saved under the media dir; their InboundMessage carries `raw_path`.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sqlite3
import tempfile
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx

from molbhav.contracts import InboundMessage, OutboundMessage
from molbhav.world.transport import SendResult

ROOT = Path(__file__).resolve().parents[4]
GRAPH = "https://graph.facebook.com"
MAX_MEDIA = 16 * 1024 * 1024
KIND_BY_TYPE = {"audio": "voice", "image": "photo", "document": "pdf"}
MIME_OK = {"voice": ("audio/",), "photo": ("image/jpeg", "image/png", "image/webp"),
           "pdf": ("application/pdf",)}
EXT = {"voice": ".ogg", "photo": ".jpg", "pdf": ".pdf"}
ENV_KEYS = ("MOLBHAV_WA_PHONE_NUMBER_ID", "MOLBHAV_WA_ACCESS_TOKEN", "MOLBHAV_WA_APP_SECRET",
            "MOLBHAV_WA_VERIFY_TOKEN", "MOLBHAV_WA_DIRECTORY")


def _dotenv() -> dict:
    p = ROOT / ".env"
    out = {}
    if p.exists():
        for line in p.read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip().startswith("MOLBHAV_WA_"):
                out[k.strip()] = v.strip().strip("'\"")
    return out


def digits(number: str) -> str:
    return re.sub(r"\D", "", number or "")


@dataclass
class WaSettings:
    phone_number_id: str
    access_token: str = ""
    app_secret: str = ""
    verify_token: str = ""
    directory: dict = None  # supplier id -> digits
    api_version: str = "v21.0"
    media_dir: Path | None = None
    seen_path: Path | None = None  # sqlite file of message ids already delivered; survives a restart
    directory_path: Path | None = None  # when set, the directory is re-read whenever the file changes

    def __repr__(self) -> str:  # secrets never appear in logs
        return f"WaSettings(phone_number_id={self.phone_number_id!r}, suppliers={sorted(self.directory or {})})"


class WhatsAppCloud:
    name = "whatsapp"

    def __init__(self, settings: WaSettings, client: httpx.Client | None = None):
        self.s = settings
        self.directory: dict[str, str] = {}
        self._by_number: dict[str, str] = {}
        self._dir_stamp: tuple | None = None
        self._set_directory({sid: digits(n) for sid, n in (settings.directory or {}).items()})
        self.client = client or httpx.Client(timeout=15.0)
        self._threads: dict[str, str] = {}
        self._inbound: list[InboundMessage] = []
        self._seen: set[str] = set()
        self._seen_db: sqlite3.Connection | None = None
        self._lock = threading.Lock()
        self.media_dir = Path(settings.media_dir or tempfile.mkdtemp(prefix="molbhav-wa-"))
        self.log: list[dict] = []  # audit-friendly: what was refused and why (no secrets)

    # ------------------------------------------------------------------ configuration
    @classmethod
    def from_env(cls, client: httpx.Client | None = None, env: dict | None = None) -> WhatsAppCloud | None:
        """The configured transport, or None when WhatsApp is off or incomplete."""
        e = {**_dotenv(), **(env if env is not None else os.environ)}
        if e.get("MOLBHAV_WA_ENABLED") != "1" or any(not e.get(k) for k in ENV_KEYS):
            return None
        from molbhav.world.transport.directory import numbers

        dpath = Path(e["MOLBHAV_WA_DIRECTORY"]).expanduser()
        directory = numbers(dpath)
        return cls(WaSettings(
            e["MOLBHAV_WA_PHONE_NUMBER_ID"], e["MOLBHAV_WA_ACCESS_TOKEN"], e["MOLBHAV_WA_APP_SECRET"],
            e["MOLBHAV_WA_VERIFY_TOKEN"], directory, e.get("MOLBHAV_WA_API_VERSION", "v21.0"),
            Path(e["MOLBHAV_WA_MEDIA_DIR"]) if e.get("MOLBHAV_WA_MEDIA_DIR") else None,
            directory_path=dpath), client)

    def _set_directory(self, d: dict[str, str]) -> None:
        self.directory = dict(d)
        self._by_number = {n: sid for sid, n in self.directory.items()}

    def refresh(self) -> bool:
        """Re-read the directory file if it changed (atomic writes by the owner's panel). A broken file keeps the
        last good directory. True when the mapping changed."""
        p = self.s.directory_path
        if p is None:
            return False
        try:
            st = Path(p).stat()
        except OSError:
            return False
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)  # a rename-over write gets a new inode
        if stamp == self._dir_stamp:
            return False
        try:
            raw = json.loads(Path(p).read_text())
            assert isinstance(raw, dict)
        except (OSError, ValueError, AssertionError):
            return False
        from molbhav.world.transport.directory import numbers

        self._dir_stamp = stamp
        new = numbers(Path(p))
        changed = new != self.directory
        self._set_directory(new)
        return changed

    def _url(self, path: str) -> str:
        return f"{GRAPH}/{self.s.api_version}/{path.lstrip('/')}"

    def _auth(self) -> dict:
        return {"Authorization": f"Bearer {self.s.access_token}"}

    # ------------------------------------------------------------------ out
    def thread_for(self, supplier_id: str) -> str | None:
        return self._threads.get(supplier_id)

    def send(self, out: OutboundMessage) -> SendResult:
        sid = out.supplier_id
        self._threads[sid] = out.thread_id
        return self._post(sid, {"type": "text", "text": {"preview_url": False, "body": out.text}})

    def send_template(self, supplier_id: str, thread_id: str, name: str = "hello_world",
                      language: str = "en_US") -> SendResult:
        """A pre-approved template: the only thing WhatsApp accepts to a phone that has not written in the last 24 h.
        The template carries no negotiation content (no parameters); the text goes once the phone replies."""
        self._threads[supplier_id] = thread_id
        return self._post(supplier_id, {"type": "template",
                                        "template": {"name": name, "language": {"code": language}}})

    def _post(self, sid: str, part: dict) -> SendResult:
        self.refresh()
        number = self.directory.get(sid)
        if not number:
            self.log.append({"event": "refused", "supplier": sid, "why": "not in the directory"})
            return SendResult(False, self.name, reason=f"supplier {sid} is not in the WhatsApp directory")
        body = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": number, **part}
        try:
            r = self.client.post(self._url(f"{self.s.phone_number_id}/messages"), json=body,
                                 headers=self._auth())
        except httpx.HTTPError as exc:
            return SendResult(False, self.name, reason=f"network error: {type(exc).__name__}")
        if r.status_code >= 400:
            err = ""
            try:
                err = (r.json().get("error") or {}).get("message", "")
            except ValueError:
                pass
            self.log.append({"event": "send_failed", "supplier": sid, "status": r.status_code})
            return SendResult(False, self.name, reason=f"HTTP {r.status_code} {err}".strip())
        wid = (r.json().get("messages") or [{}])[0].get("id")
        return SendResult(True, self.name, external_id=wid)

    # ------------------------------------------------------------------ in
    def verify(self, params: dict) -> tuple[int, str]:
        """Meta's GET handshake: (status, body)."""
        if params.get("hub.mode") == "subscribe" and hmac.compare_digest(
                str(params.get("hub.verify_token", "")), self.s.verify_token):
            return 200, str(params.get("hub.challenge", ""))
        return 403, "forbidden"

    def _signature_ok(self, raw: bytes, header: str) -> bool:
        if not header.startswith("sha256="):
            return False
        want = hmac.new(self.s.app_secret.encode(), raw, hashlib.sha256).hexdigest()
        return hmac.compare_digest(want, header.removeprefix("sha256="))

    def handle_webhook(self, raw: bytes, signature: str) -> list[InboundMessage]:
        """Verify, parse and queue the messages in one webhook POST; returns the new messages."""
        if not self._signature_ok(raw, signature or ""):
            self.log.append({"event": "bad_signature"})
            return []
        try:
            payload = json.loads(raw)
        except ValueError:
            return []
        got: list[InboundMessage] = []
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for m in value.get("messages", []):
                    msg = self._message(m)
                    if msg is not None:
                        got.append(msg)
        with self._lock:
            self._inbound += got
        return got

    def _message(self, m: dict) -> InboundMessage | None:
        self.refresh()
        sid = self._by_number.get(digits(m.get("from", "")))
        if sid is None:
            self.log.append({"event": "ignored", "why": "number not in the directory"})
            return None
        wid = m.get("id") or ""
        if wid and self._already_seen(wid):  # Meta redelivers webhooks, also after our restart
            return None
        ts = datetime.fromtimestamp(int(m.get("timestamp") or 0), UTC).isoformat(timespec="seconds")
        thread = self._threads.get(sid) or f"wa-{sid}"
        typ = m.get("type")
        base = {"msg_id": wid or f"wa-{sid}-{ts}", "thread_id": thread, "supplier_id": sid, "ts": ts}
        if typ == "text":
            return InboundMessage(kind="text", raw_text=(m.get("text") or {}).get("body", ""), **base)
        kind = KIND_BY_TYPE.get(typ or "")
        if kind is None:
            return InboundMessage(kind="text", raw_text=f"[unsupported WhatsApp message type: {typ}]", **base)
        media = m.get(typ) or {}
        path, why = self._download(media.get("id"), kind, wid)
        if path is None:
            return InboundMessage(kind="text", raw_text=f"[{kind} could not be fetched: {why}]", **base)
        caption = media.get("caption")
        return InboundMessage(kind=kind, raw_path=str(path), raw_text=caption or None, **base)

    def _already_seen(self, wid: str) -> bool:
        """True if this message id was delivered before (this process or an earlier one); records it otherwise."""
        with self._lock:
            if wid in self._seen:
                return True
            self._seen.add(wid)
            path = self.s.seen_path
            if path is None and self.s.directory_path is not None:
                path = Path(self.s.directory_path).with_name("wa-seen.db")
            if path is None:
                return False
            try:
                if self._seen_db is None:
                    Path(path).parent.mkdir(parents=True, exist_ok=True)
                    self._seen_db = sqlite3.connect(str(path), timeout=10, check_same_thread=False)
                    self._seen_db.execute("create table if not exists seen(wid text primary key, ts real)")
                    self._seen_db.execute("delete from seen where ts < strftime('%s','now') - 14*86400")
                    os.chmod(path, 0o600)
                cur = self._seen_db.execute("insert or ignore into seen values(?, strftime('%s','now'))", (wid,))
                self._seen_db.commit()
                return cur.rowcount == 0
            except (sqlite3.Error, OSError):
                return False  # the store failing must not drop real messages: fall back to this process's memory

    def _download(self, media_id: str | None, kind: str, wid: str) -> tuple[Path | None, str]:
        if not media_id:
            return None, "no media id"
        try:
            meta = self.client.get(self._url(media_id), headers=self._auth())
            meta.raise_for_status()
            info = meta.json()
            mime = (info.get("mime_type") or "").split(";")[0].strip().lower()
            if not any(mime.startswith(ok) for ok in MIME_OK[kind]):
                return None, f"type {mime or 'unknown'} not allowed"
            if int(info.get("file_size") or 0) > MAX_MEDIA:
                return None, "file too large"
            data = self.client.get(info["url"], headers=self._auth())
            data.raise_for_status()
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            return None, type(exc).__name__
        if len(data.content) > MAX_MEDIA:
            return None, "file too large"
        self.media_dir.mkdir(parents=True, exist_ok=True)
        path = self.media_dir / (re.sub(r"[^A-Za-z0-9_.-]", "_", wid or media_id) + EXT[kind])
        path.write_bytes(data.content)
        return path, ""

    def poll(self) -> list[InboundMessage]:
        with self._lock:
            out, self._inbound = self._inbound, []
        return out


# ---------------------------------------------------------------------- the mock
class MockWhatsApp:
    """A stand-in for graph.facebook.com: records sent messages, serves media, builds signed
    webhooks. `client()` is an httpx.Client that talks only to this object."""

    def __init__(self, phone_number_id: str = "100000000000001", token: str = "mock-token",
                 app_secret: str = "mock-secret", fail_send: int | None = None):
        self.phone_number_id, self.token, self.app_secret = phone_number_id, token, app_secret
        self.sent: list[dict] = []
        self.media: dict[str, tuple[bytes, str]] = {}
        self.fail_send = fail_send  # HTTP status to return for every send
        self.calls: list[str] = []

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self._handle))

    def _handle(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(f"{req.method} {req.url.path}")
        if req.headers.get("authorization") != f"Bearer {self.token}":
            return httpx.Response(401, json={"error": {"message": "Invalid OAuth access token."}})
        path = req.url.path
        if req.method == "POST" and path.endswith(f"/{self.phone_number_id}/messages"):
            if self.fail_send:
                return httpx.Response(self.fail_send, json={"error": {"message": "mock failure"}})
            body = json.loads(req.content)
            self.sent.append(body)
            return httpx.Response(200, json={"messaging_product": "whatsapp",
                                             "contacts": [{"wa_id": body["to"]}],
                                             "messages": [{"id": f"wamid.MOCK{len(self.sent):04d}"}]})
        if req.method == "GET" and path.startswith("/media/"):
            mid = path.rsplit("/", 1)[1]
            data, mime = self.media[mid]
            return httpx.Response(200, content=data, headers={"content-type": mime})
        if req.method == "GET":
            mid = path.rsplit("/", 1)[1]
            if mid not in self.media:
                return httpx.Response(404, json={"error": {"message": "Unsupported get request."}})
            data, mime = self.media[mid]
            return httpx.Response(200, json={"id": mid, "mime_type": mime, "file_size": len(data),
                                             "sha256": hashlib.sha256(data).hexdigest(),
                                             "url": f"https://lookaside.fbsbx.com/media/{mid}"})
        return httpx.Response(404)

    # ---- inbound webhook builders
    def add_media(self, media_id: str, data: bytes, mime: str) -> None:
        self.media[media_id] = (data, mime)

    def webhook(self, messages: list[dict]) -> tuple[bytes, str]:
        """A POST body and its X-Hub-Signature-256 header for these WhatsApp message objects."""
        payload = {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{
            "field": "messages", "value": {"messaging_product": "whatsapp",
                                           "metadata": {"phone_number_id": self.phone_number_id},
                                           "messages": messages}}]}]}
        raw = json.dumps(payload).encode()
        return raw, "sha256=" + hmac.new(self.app_secret.encode(), raw, hashlib.sha256).hexdigest()

    @staticmethod
    def text(frm: str, body: str, wid: str, ts: int = 1_800_000_000) -> dict:
        return {"from": frm, "id": wid, "timestamp": str(ts), "type": "text", "text": {"body": body}}

    @staticmethod
    def media_msg(frm: str, typ: str, media_id: str, wid: str, mime: str, ts: int = 1_800_000_000,
                  caption: str | None = None) -> dict:
        d = {"id": media_id, "mime_type": mime}
        if caption:
            d["caption"] = caption
        return {"from": frm, "id": wid, "timestamp": str(ts), "type": typ, typ: d}
