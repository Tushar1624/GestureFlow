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

        self._lock = threading.Lock()
        self._waiting = threading.Event()
        self._resolved = threading.Event()
        self._approved = False

    @property
    def is_waiting(self) -> bool:
        return self._waiting.is_set()

    def ask(self, question: str) -> bool:
        with self._lock:
            self._approved = False
            self._resolved.clear()

            if self.on_status_change:
                self.on_status_change('CONFIRM? · "yes / no"', "#C53030")
            if self.on_reply:
                self.on_reply(question, int((self.timeout_sec + 2) * 1000))

            print(f"[SAFETY GATE] Asking: {question}", flush=True)
            if self.tts_engine is not None:
                self.tts_engine.speak(question, block=True)
                time.sleep(0.25)

            self._waiting.set()
            try:
                answered = self._resolved.wait(timeout=self.timeout_sec)
                approved = self._approved if answered else False
                outcome = "APPROVED" if approved else ("CANCELLED" if answered else "TIMED OUT (CANCELLED)")
                print(f"[SAFETY GATE] Result: {outcome}", flush=True)
                return approved
            finally:
                self._waiting.clear()
                if self.on_status_change:
                    name = (self.get_assistant_name() if self.get_assistant_name else "MAKDI").upper()
                    self.on_status_change(f"{name[:12]} THINKING...", "#6B46C1")

    def resolve_from_transcript(self, text: str) -> bool:
        if not self._waiting.is_set():
            return False

        norm = _normalize(text)
        if not norm:
            return False

        words = set(norm.split())
        if norm in NO_PHRASES or words.intersection(NO_PHRASES):
            self._approved = False
            self._resolved.set()
            return True

        if norm in YES_PHRASES or words.intersection(YES_PHRASES):
            self._approved = True
            self._resolved.set()
            return True

        return False

    def cancel(self) -> None:
        self._approved = False
        self._resolved.set()
        self._waiting.clear()