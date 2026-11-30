import re
from core.action_bus import ActionBus, ClickAction, ScrollAction, TypeAction, KeyAction
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager
from difflib import SequenceMatcher

def _normalize(text: str) -> str:
    # Lowercase and strip punctuation for reliable command matching
    cleaned = re.sub(r"[^\w\s]", "", text.lower())
    return " ".join(cleaned.split())

def _matches_phrase(norm_text: str, target: str, aliases: tuple[str, ...] = ()) -> bool:
    candidates = [target, *aliases]
    for phrase in candidates:
        if not phrase:
            continue
        if phrase in norm_text:
            return True
        # Fuzzy match for short 2-word commands (80% similarity)
        if SequenceMatcher(None, norm_text, phrase).ratio() >= 0.80:
            return True
    return False

class VoiceRouter:
    def __init__(
        self,
        action_bus: ActionBus,
        state_manager: StateManager,
        settings_manager: SettingsManager,
    ):
        self.bus = action_bus
        self.state_manager = state_manager
        self.settings = settings_manager

    def handle_transcript(self, raw_text: str) -> None:
        text = raw_text.strip()
        if not text:
            return

        norm = _normalize(text)
        state = self.state_manager.state

        wake_word = _normalize(self.settings.get_command("wake_word"))
        sleep_word = _normalize(self.settings.get_command("sleep_word"))
        start_writing = _normalize(self.settings.get_command("start_writing"))
        stop_writing = _normalize(self.settings.get_command("stop_writing"))

        print(f"[VOICE | {state.value}] Heard: \"{text}\"")

        # 1. STANDBY: Only listen for the master wake keyword
        if state == AppState.STANDBY:
            if wake_word and wake_word in norm:
                self.state_manager.set_state(AppState.ACTIVE_CONTROL)
            return

        # 2. ACTIVE_CONTROL: Listen for sleep, start writing, or mouse fallbacks
        if state == AppState.ACTIVE_CONTROL:
            if sleep_word and sleep_word in norm:
                self.state_manager.set_state(AppState.STANDBY)
                return

            if start_writing and start_writing in norm:
                self.state_manager.set_state(AppState.ACTIVE_DICTATION)
                return

            self._handle_mouse_fallbacks(norm)
            return

        # 3. ACTIVE_DICTATION: Check editing keys before typing raw text
        if state == AppState.ACTIVE_DICTATION:
            if sleep_word and sleep_word in norm:
                self.state_manager.set_state(AppState.STANDBY)
                return

            if stop_writing and stop_writing in norm:
                self.state_manager.set_state(AppState.ACTIVE_CONTROL)
                return

            if norm in ("backspace", "back space"):
                self.bus.publish(KeyAction(key="backspace", count=1))
                return
            if norm in ("delete word", "delete that", "undo word"):
                self.bus.publish(KeyAction(key="delete_word", count=1))
                return
            if norm in ("press enter", "new line", "enter"):
                self.bus.publish(KeyAction(key="enter", count=1))
                return

            self.bus.publish(TypeAction(text=text + " "))   

            self.bus.publish(TypeAction(text=text + " "))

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