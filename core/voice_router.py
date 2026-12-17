import re
import threading
from difflib import SequenceMatcher
from typing import Callable, Optional

from core.action_bus import (
    ActionBus,
    ClickAction,
    KeyPressAction,
    ScrollAction,
    TypeAction,
)
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager


def _normalize(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", "", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _matches_phrase(norm_text: str, target: str, aliases: tuple[str, ...] = ()) -> bool:
    candidates = [target, *aliases]
    for phrase in candidates:
        if not phrase:
            continue
        if phrase in norm_text:
            return True
        if SequenceMatcher(None, norm_text, phrase).ratio() >= 0.80:
            return True
    return False


class VoiceRouter:
    def __init__(
        self,
        bus: ActionBus,
        state_manager: StateManager,
        settings: SettingsManager,
        agent_engine=None,
        tts_engine=None,
        confirm_gate=None,
        on_status_change: Optional[Callable[[Optional[str], Optional[str]], None]] = None,
        on_reply: Optional[Callable[[str], None]] = None,
    ):
        self.bus = bus
        self.state_manager = state_manager
        self.settings = settings
        self.agent_engine = agent_engine
        self.tts_engine = tts_engine
        self.confirm_gate = confirm_gate
        self.on_status_change = on_status_change
        self.on_reply = on_reply

        self._agent_lock = threading.Lock()
        self._agent_busy = threading.Event()
        self._stopped = threading.Event()
        self._active_worker: Optional[threading.Thread] = None

    def stop(self, timeout: float = 0.5) -> bool:
        """Prevents new routing/agent dispatches and discards late agent outputs."""
        self._stopped.set()
        if self.agent_engine is not None and hasattr(self.agent_engine, "cancel"):
            try:
                self.agent_engine.cancel()
            except Exception:
                pass
        with self._agent_lock:
            worker = self._active_worker
        if worker is not None and worker.is_alive() and threading.current_thread() is not worker:
            worker.join(timeout=max(0.0, timeout))
            return not worker.is_alive()
        return True

    def _speak_async(self, text: str) -> None:
        if self._stopped.is_set() or self.tts_engine is None:
            return
        try:
            self.tts_engine.speak(text, block=False)
        except TypeError:
            self.tts_engine.speak(text)

    def _dispatch_assistant(self, task: str) -> None:
        if self._stopped.is_set() or not self.agent_engine:
            return

        with self._agent_lock:
            if self._stopped.is_set():
                return
            if self._agent_busy.is_set():
                self._speak_async("Still working on your previous request.")
                return
            self._agent_busy.set()

        def _worker() -> None:
            name = self.settings.get_assistant_name()
            if not self._stopped.is_set() and self.on_status_change:
                self.on_status_change(f"{name.upper()[:12]} THINKING...", "#6B46C1")
            try:
                if self._stopped.is_set():
                    return
                print(f"[{name.upper()}] Running: \"{task}\"", flush=True)
                reply = self.agent_engine.run_command(task)
                if self._stopped.is_set():
                    return
                print(f"[{name.upper()}] Reply: \"{reply}\"", flush=True)
                if self.on_reply:
                    self.on_reply(reply)
                if self.tts_engine and not self._stopped.is_set():
                    self.tts_engine.speak(reply)
            finally:
                with self._agent_lock:
                    self._agent_busy.clear()
                    if self._active_worker is threading.current_thread():
                        self._active_worker = None
                if not self._stopped.is_set() and self.on_status_change:
                    self.on_status_change(None, None)

        t = threading.Thread(target=_worker, name="VoiceRouterAgentWorker", daemon=True)
        with self._agent_lock:
            self._active_worker = t
        t.start()

    def handle_transcript(self, text: str) -> None:
        if self._stopped.is_set():
            return
        if self.tts_engine is not None and getattr(self.tts_engine, "is_speaking", False):
            return

        # 0. Priority intercept: spoken Yes/No for a pending safety confirmation
        if self.confirm_gate is not None and self.confirm_gate.is_waiting:
            print(f"[SAFETY GATE] Heard: \"{text}\"", flush=True)
            self.confirm_gate.resolve_from_transcript(text)
            return

        state = self.state_manager.state
        print(f"[VOICE | {state.value}] Heard: \"{text}\"", flush=True)

        norm = _normalize(text)
        if not norm:
            return

        # 1. Dynamic AI assistant trigger (supports single or multi-word names)
        if state != AppState.ACTIVE_DICTATION and self.agent_engine is not None:
            wake_raw = _normalize(self.settings.get_command("MAKDI_wake") or "MAKDI")
            if wake_raw:
                pattern = r"\b" + r"\s+".join(re.escape(w) for w in wake_raw.split()) + r"\b"
                match = re.search(pattern, text, flags=re.IGNORECASE)
                if match:
                    task = text[match.end():].strip(" ,.!?:;")
                    if task:
                        self._dispatch_assistant(task)
                    else:
                        self._speak_async("Yes, how can I help?")
                    return

        # 2. STANDBY
        if state == AppState.STANDBY:
            wake_word = _normalize(self.settings.get_command("wake_word"))
            if _matches_phrase(norm, wake_word, aliases=("wake up", "wakeup", "turn on")):
                self.state_manager.set_state(AppState.ACTIVE_CONTROL)
            return

        # 3. ACTIVE_CONTROL
        if state == AppState.ACTIVE_CONTROL:
            sleep_word = _normalize(self.settings.get_command("sleep_word"))
            start_writing = _normalize(self.settings.get_command("start_writing"))

            if _matches_phrase(norm, sleep_word, aliases=("sleep", "turn off", "wake of")):
                self.state_manager.set_state(AppState.STANDBY)
                return

            if _matches_phrase(norm, start_writing, aliases=("start typing", "write mode")):
                self.state_manager.set_state(AppState.ACTIVE_DICTATION)
                return

            self._handle_mouse_fallbacks(norm)
            return

        # 4. ACTIVE_DICTATION
        if state == AppState.ACTIVE_DICTATION:
            stop_writing = _normalize(self.settings.get_command("stop_writing"))
            backspace_cmd = _normalize(self.settings.get_command("backspace"))

            if _matches_phrase(norm, stop_writing, aliases=("stop typing", "end writing")):
                self.state_manager.set_state(AppState.ACTIVE_CONTROL)
                return

            if _matches_phrase(norm, backspace_cmd, aliases=("back space",)):
                self.bus.publish(KeyPressAction(key="backspace"))
                return

            if _matches_phrase(norm, "delete word"):
                self.bus.publish(KeyPressAction(key="ctrl+backspace"))
                return

            if _matches_phrase(norm, "enter", aliases=("new line", "newline")):
                self.bus.publish(KeyPressAction(key="enter"))
                return

            self.bus.publish(TypeAction(text=text.strip() + " "))

    def _handle_mouse_fallbacks(self, norm: str) -> None:
        dbl = _normalize(self.settings.get_command("double_click"))
        rgt = _normalize(self.settings.get_command("right_click"))
        lft = _normalize(self.settings.get_command("left_click"))
        sup = _normalize(self.settings.get_command("scroll_up"))
        sdn = _normalize(self.settings.get_command("scroll_down"))

        if _matches_phrase(norm, dbl):
            self.bus.publish(ClickAction(button="left", count=2, source="voice"))
        elif _matches_phrase(norm, rgt):
            self.bus.publish(ClickAction(button="right", count=1, source="voice"))
        elif _matches_phrase(norm, lft):
            self.bus.publish(ClickAction(button="left", count=1, source="voice"))
        elif _matches_phrase(norm, sdn):
            self.bus.publish(ScrollAction(dx=0, dy=-5))
        elif _matches_phrase(norm, sup):
            self.bus.publish(ScrollAction(dx=0, dy=5))
