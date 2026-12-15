"""The WhatsApp directory file: which supplier slot is which phone. Hot-reloaded by the bridge and the webhook, edited
by the owner's local panel (ship). Numbers are private: nothing here returns, prints or logs a full number.

File (MOLBHAV_WA_DIRECTORY, outside the repo, mode 600): {"S02": "9198xxxxxxxx", "S03": {"number": "...", "name": "Asha"}}.
Both forms load; the panel writes the second. At most CAP entries (Meta's free test number allows 5 recipients, each
verified in Meta's console with a code the recipient reads out: docs/whatsapp-setup.md). Writes are atomic (tmp + rename).
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

CAP = 5
DEFAULT_SLOTS = ("S02", "S03", "S05", "S06", "S07")  # S04 and S10 carry the storyboard's photo and PDF simulators


class DirectoryError(ValueError):
    """A refused change (cap, duplicate, bad number, unknown slot); the message is safe to show."""


def path_from_env() -> Path:
    p = os.environ.get("MOLBHAV_WA_DIRECTORY")
    if not p:
        raise DirectoryError("MOLBHAV_WA_DIRECTORY is not set")
    return Path(p).expanduser()


def slots_from_env() -> tuple[str, ...]:
    raw = os.environ.get("MOLBHAV_WA_SLOTS", "")
    got = tuple(x.strip() for x in raw.split(",") if re.fullmatch(r"S\d+", x.strip()))
    return got or DEFAULT_SLOTS


def digits(number: str) -> str:
    return re.sub(r"\D", "", number or "")


def load(path: Path) -> dict[str, dict]:
    """{slot: {"number": digits, "name": str}}; a missing or broken file is empty."""
    try:
        raw = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}
    out = {}
    for sid, v in (raw.items() if isinstance(raw, dict) else []):
        num, name = (v.get("number"), v.get("name") or "") if isinstance(v, dict) else (v, "")
        if isinstance(num, str) and digits(num):
            out[str(sid)] = {"number": digits(num), "name": str(name)[:40]}
    return out


def numbers(path: Path) -> dict[str, str]:
    return {sid: e["number"] for sid, e in load(path).items()}


def _write(path: Path, data: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".wa-dir-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=1)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def mask(number: str) -> str:
    d = digits(number)
    return "•••• " + d[-4:] if len(d) >= 8 else "••••"


def status(path: Path | None = None, slots: tuple[str, ...] | None = None) -> dict:
    """What the panel shows: the cap, the used count, each mapped slot with a masked number, and the free slots."""
    path = path or path_from_env()
    slots = slots or slots_from_env()
    cur = load(path)
    return {"cap": CAP, "used": len(cur),
            "mapped": [{"slot": s, "name": e["name"], "number": mask(e["number"])} for s, e in sorted(cur.items())],
            "free": [s for s in slots if s not in cur]}


def add(name: str, number: str, slot: str | None = None, path: Path | None = None,
        slots: tuple[str, ...] | None = None) -> dict:
    """Map a phone to a free slot (the first free one unless `slot` is given). Returns status() plus the slot used."""
    path = path or path_from_env()
    slots = slots or slots_from_env()
    d = digits(number)
    if not 8 <= len(d) <= 15:
        raise DirectoryError("that does not look like a phone number with country code (for India 91 and ten digits)")
    name = (name or "").strip()[:40]
    if not name:
        raise DirectoryError("give the person a name")
    cur = load(path)
    if any(e["number"] == d for e in cur.values()):
        raise DirectoryError("that number is already on the list")
    if len(cur) >= CAP:
        raise DirectoryError(f"{CAP} phones is the most Meta's test number allows; remove one first")
    free = [s for s in slots if s not in cur]
    use = slot or (free[0] if free else None)
    if use is None or use not in slots or use in cur:
        raise DirectoryError("no free supplier slot" if use is None else f"slot {use} is not free")
    cur[use] = {"number": d, "name": name}
    _write(path, cur)
    return {**status(path, slots), "slot": use}


def remove(slot: str, path: Path | None = None, slots: tuple[str, ...] | None = None) -> dict:
    path = path or path_from_env()
    cur = load(path)
    if slot not in cur:
        raise DirectoryError(f"slot {slot} is not mapped")
    del cur[slot]
    _write(path, cur)
    return status(path, slots)
