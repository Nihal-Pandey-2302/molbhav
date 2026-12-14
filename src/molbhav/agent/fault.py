"""FA23: fail gracefully on the day. A fault switch for rehearsal, and the wrappers that turn an outage into a
fallback, one plain line for the owner and a session that keeps moving.

    MOLBHAV_FAULT=serverless_down | api_down | local_down | serverless_slow | unreadable_upload   (comma list ok)

Injection points (each raises `FaultInjected`, a stand-in for the real outage):
  api_down          every frontier API call            -> the backend chain: `claude -p`, then Gemma on SIE
  serverless_down   heavy reads, intent, the guard     -> asked to type (reads), intent "other", message blocked and held (guard)
  local_down        the local item matcher             -> the item is asked about, never guessed
  serverless_slow   adds MOLBHAV_FAULT_DELAY_S (6 s)   -> slow, but nothing stuck
  unreadable_upload every photo/voice/PDF read         -> the supplier is asked to type it
Nothing here changes money or limits; a degraded step only asks or holds, it never decides.
"""

from __future__ import annotations

import os
import time

NOTICES = {  # code -> {lang: the one plain line the owner sees}
    "api_fallback": {"en": "The main AI service is not answering; using the backup.",
                     "hinglish": "Main AI service jawab nahi de rahi; backup use ho raha hai.",
                     "hi": "मुख्य AI सेवा जवाब नहीं दे रही; बैकअप इस्तेमाल हो रहा है।",
                     "mr": "मुख्य AI सेवा उत्तर देत नाही; बॅकअप वापरत आहे."},
    "read_down": {"en": "Reading photos and voice notes is slow or down right now; asking the supplier to type instead.",
                  "hinglish": "Photo aur voice note padhna abhi slow ya band hai; supplier se type karne ko keh rahe hain.",
                  "hi": "फ़ोटो और वॉइस नोट पढ़ना अभी धीमा या बंद है; सप्लायर से टाइप करने को कह रहे हैं।",
                  "mr": "फोटो आणि व्हॉइस नोट वाचणे सध्या संथ किंवा बंद आहे; पुरवठादाराला टाइप करायला सांगत आहोत."},
    "intent_down": {"en": "Message understanding is slow right now; using the backup.",
                    "hinglish": "Message samajhna abhi slow hai; backup use ho raha hai.",
                    "hi": "संदेश समझना अभी धीमा है; बैकअप इस्तेमाल हो रहा है।",
                    "mr": "संदेश समजणे सध्या संथ आहे; बॅकअप वापरत आहे."},
    "guard_down": {"en": "The safety check model is not answering; using the built-in rules for now.",
                   "hinglish": "Safety check model jawab nahi de raha; abhi built-in rules se check ho raha hai.",
                   "hi": "सुरक्षा जाँच मॉडल जवाब नहीं दे रहा; अभी बने-बनाए नियमों से जाँच हो रही है।",
                   "mr": "सुरक्षा तपासणी मॉडेल उत्तर देत नाही; सध्या अंगभूत नियमांनी तपासणी होत आहे."},
    "match_down": {"en": "Item matching is not available; asking the supplier which item they mean.",
                   "hinglish": "Item matching abhi nahi chal rahi; supplier se poochh rahe hain kaun sa item.",
                   "hi": "आइटम मैचिंग अभी उपलब्ध नहीं; सप्लायर से पूछ रहे हैं कौन सा आइटम।",
                   "mr": "आयटम जुळवणे सध्या उपलब्ध नाही; पुरवठादाराला कोणता आयटम ते विचारत आहोत."},
    "turn_failed": {"en": "A reply could not be processed; that supplier is handed to you.",
                    "hinglish": "Ek reply process nahi ho paya; wo supplier aapko saunp diya gaya.",
                    "hi": "एक जवाब प्रोसेस नहीं हो पाया; वह सप्लायर आपको सौंप दिया गया।",
                    "mr": "एक उत्तर प्रक्रिया करता आले नाही; तो पुरवठादार तुमच्याकडे सोपवला."},
}


def _ok(cb, step: str) -> None:
    """FA57: a call of this step succeeded; the callback (the session's) may close an upstream episode."""
    f = getattr(cb, "ok", None)
    if f is not None:
        try:
            f(step)
        except Exception:  # noqa: BLE001, S110
            pass


class FaultInjected(RuntimeError):
    """A rehearsal fault: behaves like the real outage it stands in for."""


def active() -> set[str]:
    return {x.strip() for x in os.environ.get("MOLBHAV_FAULT", "").split(",") if x.strip()}


def check(*names: str) -> None:
    """Raise FaultInjected when one of the named faults is switched on; sleep for the slow one."""
    on = active()
    if "serverless_slow" in on and "serverless_down" in names:
        time.sleep(float(os.environ.get("MOLBHAV_FAULT_DELAY_S", "6")))
    hit = [n for n in names if n in on]
    if hit:
        raise FaultInjected(f"MOLBHAV_FAULT={hit[0]}")


class FallbackBackend:
    """The frontier backend with a chain behind it: the API, then `claude -p`, then Gemma on SIE. A call that fails
    on one moves to the next; `on_fallback(code, detail)` tells the session once so the owner sees one line."""

    name = "fallback"

    def __init__(self, chain: list, on_fallback=None):
        self.chain, self.on_fallback = chain, on_fallback
        self.used = 0

    def complete(self, system, messages, images=None):
        last = None
        for i, b in enumerate(self.chain):
            try:
                if i == 0:
                    check("api_down")
                r = b.complete(system, messages, images) if images else b.complete(system, messages)
                if i:
                    self.used = i
                else:
                    _ok(self.on_fallback, "model")
                return r
            except Exception as exc:  # noqa: BLE001  (any outage on this route: try the next one)
                last = exc
                if self.on_fallback:
                    self.on_fallback("api_fallback", f"{type(exc).__name__}: {exc}"[:160])
        raise last  # type: ignore[misc]


def _rules_only(text, lang, owner):
    """The model screen is down: the deterministic rules still run (injection, OTP/PIN/Aadhaar, language);
    a message they flag is blocked, otherwise it goes (the claim check is separate and unchanged)."""
    from molbhav.sie.guard import injection_rule, sensitive_rule

    if injection_rule(text) or sensitive_rule(text):
        return ("rules-only", "block", 1.0)
    if not owner:
        try:
            from molbhav.sie.lang_check import language_check

            ok, _got, _how = language_check(text, lang, ())
            if not ok:
                return ("rules-only", "block", 1.0)
        except Exception:  # noqa: BLE001
            return ("rules-only", "block", 1.0)
    return ("rules-only", "pass", 1.0)


def hardened_guard(guard, on_down, skip_model: bool = False):
    """A guard that never raises: if the model screen cannot answer, the deterministic rules decide (a flagged
    message is held for the owner), and the owner sees a notice."""
    if guard is None:
        return None

    def g(text, lang, **kw):
        if skip_model and not kw.get("owner"):
            # FS23: our own messages are composed by code (templates, claim-checked); when the deterministic rules
            # (injection, credentials, language) find nothing, the model screen is not asked
            r = _rules_only(text, lang, False)
            if r[1] == "pass":
                return ("rules", "pass", 1.0)
        try:
            check("serverless_down")
            r = guard(text, lang, **kw)
            no_answer = r[1] == "block" and float(r[2] or 0) == 0.0 and not str(r[0]).startswith("rule")  # an empty answer from the classifier
            if str(r[0]).startswith("none (") or no_answer:  # the guard caught its own outage / got no answer and failed closed: that is down
                on_down("guard_down", (str(r[0]) if not no_answer else "classifier no answer")[:160])
                return _rules_only(text, lang, kw.get("owner", False))
            _ok(on_down, "guard")
            return r
        except Exception as exc:  # noqa: BLE001
            on_down("guard_down", f"{type(exc).__name__}: {exc}"[:160])
            return _rules_only(text, lang, kw.get("owner", False))

    return g


class HardenedMatcher:
    def __init__(self, inner, on_down):
        self.inner, self.on_down = inner, on_down

    def match(self, raw_item, catalogue):
        from molbhav.contracts import MatchResult

        try:
            check("local_down")
            r = self.inner.match(raw_item, catalogue)
            _ok(self.on_down, "match")
            return r
        except Exception as exc:  # noqa: BLE001
            self.on_down("match_down", f"{type(exc).__name__}: {exc}"[:160])
            return MatchResult(raw_item, None, 0.0, 0.0, [], "matcher unavailable")


class HardenedIntake:
    """Wraps the live intake: reads and intent fail soft. A read that raises is asked about by the session (it
    already does that); an intent that raises becomes "other", which never accepts or counters anything."""

    def __init__(self, inner, on_down):
        object.__setattr__(self, "_inner", inner)
        object.__setattr__(self, "_on_down", on_down)

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __setattr__(self, name, value):
        setattr(self._inner, name, value)

    def read_text(self, m):
        if m.kind != "text":
            if "unreadable_upload" in active():
                raise FaultInjected("MOLBHAV_FAULT=unreadable_upload")
            try:
                check("serverless_down")
            except FaultInjected:
                self._on_down("read_down", "MOLBHAV_FAULT=serverless_down")
                raise
        r = self._inner.read_text(m)
        if m.kind != "text":
            _ok(self._on_down, "read")
        return r

    def read(self, m):
        if m.kind != "text":
            if "unreadable_upload" in active():
                raise FaultInjected("MOLBHAV_FAULT=unreadable_upload")
            try:
                check("serverless_down")
            except FaultInjected:
                self._on_down("read_down", "MOLBHAV_FAULT=serverless_down")
                raise
        r = self._inner.read(m)
        if m.kind != "text":
            _ok(self._on_down, "read")
        return r

    def tag_intent(self, m, negotiating):
        try:
            check("serverless_down")
            r = self._inner.tag_intent(m, negotiating)
            if getattr(r, "intent", None) == "other" and getattr(r, "intent_score", None) == 0.0:
                # classify_intent swallowed an outage (classifier not loaded, or a failure) and answered "other" with no score
                self._on_down("intent_down", "classifier not loaded")
                return r
            _ok(self._on_down, "intent")
            return r
        except Exception as exc:  # noqa: BLE001
            self._on_down("intent_down", f"{type(exc).__name__}: {exc}"[:160])
            m.intent = "other"
            return m
