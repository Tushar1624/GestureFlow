from dataclasses import dataclass, field
import re
import threading
import time
from typing import Callable, Optional

YES_PHRASES = {
    "yes", "yeah", "yep", "yup", "confirm", "confirmed",
    "ok", "okay", "sure", "proceed", "do it", "go ahead",
    "haan", "han", "ha", "kar do", "kardo", "theek hai", "thik hai",
}

NO_PHRASES = {
    "no", "nope", "nah", "cancel", "stop", "abort", "dont", "don't",
    "nahi", "nahin", "na", "mat karo", "rehne do", "ruko",
}


def _normalize(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", "", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


@dataclass
class _ConfirmationRequest:
    done: threading.Event = field(default_factory=threading.Event)
    waiting: bool = False
    approved: bool = False
    cancelled: bool = False


class ConfirmationGate:
    """Thread-safe spoken confirmation gate for destructive assistant tools."""

    def __init__(
        self,
        tts_engine=None,
        get_assistant_name: Optional[Callable[[], str]] = None,
        on_status_change: Optional[Callable[[Optional[str], Optional[str]], None]] = None,
        on_reply: Optional[Callable[[str, int], None]] = None,
        timeout_sec: float = 12.0,
    ):
        self.tts_engine = tts_engine
        self.get_assistant_name = get_assistant_name
        self.on_status_change = on_status_change
        self.on_reply = on_reply
        self.timeout_sec = timeout_sec

        self._state_lock = threading.Lock()
        self._waiting = threading.Event()
        self._permanently_cancelled = False
        self._active_request: Optional[_ConfirmationRequest] = None

    @property
    def is_waiting(self) -> bool:
        return self._waiting.is_set()

    @property
    def is_permanently_cancelled(self) -> bool:
        with self._state_lock:
            return self._permanently_cancelled

    def ask(self, question: str) -> bool:
        with self._state_lock:
            if self._permanently_cancelled or self._active_request is not None:
                return False
            req = _ConfirmationRequest()
            self._active_request = req

        if self.on_status_change:
            try:
                self.on_status_change('CONFIRM? · "yes / no"', "#C53030")
            except Exception:
                pass
        if self.on_reply:
            try:
                self.on_reply(question, int((self.timeout_sec + 2) * 1000))
            except Exception:
                pass

        try:
            print(f"[SAFETY GATE] Asking: {question}", flush=True)
            if self.tts_engine is not None:
                self.tts_engine.speak(question, block=True)
                with self._state_lock:
                    if self._permanently_cancelled or req.cancelled:
                        return False
                # Cancellation-aware settle wait before opening listening window
                if req.done.wait(timeout=0.25):
                    return False

            with self._state_lock:
                if self._permanently_cancelled or req.cancelled:
                    return False
                req.waiting = True
                self._waiting.set()

            answered = req.done.wait(timeout=max(0.0, self.timeout_sec))

            with self._state_lock:
                req.waiting = False
                self._waiting.clear()
                approved = bool(answered and req.approved and not req.cancelled and not self._permanently_cancelled)
                if self._active_request is req:
                    self._active_request = None

            outcome = (
                "APPROVED"
                if approved
                else ("CANCELLED" if (answered or req.cancelled or self._permanently_cancelled) else "TIMED OUT (CANCELLED)")
            )
            print(f"[SAFETY GATE] Result: {outcome}", flush=True)
            return approved
        finally:
            with self._state_lock:
                req.waiting = False
                self._waiting.clear()
                if self._active_request is req:
                    self._active_request = None
            if self.on_status_change and not self.is_permanently_cancelled:
                try:
                    name = (self.get_assistant_name() if self.get_assistant_name else "MAKDI").upper()
                    self.on_status_change(f"{name[:12]} THINKING...", "#6B46C1")
                except Exception:
                    pass

    def resolve_from_transcript(self, text: str) -> bool:
        norm = _normalize(text)
        if not norm:
            return False

        words = set(norm.split())
        is_no = norm in NO_PHRASES or bool(words.intersection(NO_PHRASES))
        is_yes = (not is_no) and (norm in YES_PHRASES or bool(words.intersection(YES_PHRASES)))
        if not is_no and not is_yes:
            return False

        with self._state_lock:
            req = self._active_request
            if (
                self._permanently_cancelled
                or req is None
                or not req.waiting
                or req.cancelled
                or req.done.is_set()
            ):
                return False

            req.approved = bool(is_yes and not is_no)
            req.waiting = False
            self._waiting.clear()
            req.done.set()
            return True

    def cancel_current(self) -> None:
        """Cancels only the currently active confirmation request without shutting down the gate."""
        self.cancel(permanent=False)

    def shutdown(self) -> None:
        """Permanently cancels confirmation gate for application shutdown."""
        self.cancel(permanent=True)

    def cancel(self, permanent: bool = True) -> None:
        """Cancels pending confirmation; permanent=True prevents all future ask() calls."""
        with self._state_lock:
            if permanent:
                self._permanently_cancelled = True
            req = self._active_request
            if req is not None:
                req.cancelled = True
                req.approved = False
                req.waiting = False
                req.done.set()
            self._waiting.clear()

        if permanent and self.tts_engine is not None and hasattr(self.tts_engine, "interrupt"):
            try:
                self.tts_engine.interrupt()
            except Exception:
                pass
