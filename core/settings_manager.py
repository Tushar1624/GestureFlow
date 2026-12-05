import copy
import json
import os
from pathlib import Path
from typing import Any

DEFAULT_SETTINGS = {
    "tutorial_completed": False,
    "tutorial_version": 0,
    "commands": {
        "wake_word": "wake on",
        "sleep_word": "wake off",
        "start_writing": "start writing",
        "stop_writing": "stop writing",
        "left_click": "left click",
        "right_click": "right click",
        "double_click": "double click",
        "scroll_up": "scroll up",
        "scroll_down": "scroll down",
        "backspace": "backspace",
        "MAKDI_wake": "MAKDI",
    },
    "audio": {
        "model_size": "base",
        "language": "english",
    },
    "agent": {
        "api_key": "",
        "model": "gemini-3.5-flash-lite",
        "language": "auto",
        "voice_mode": "neural_male",
    },
    "autofill": {
        "full_name": "",
        "email": "",
        "phone": "",
        "roll_no": "",
        "college": "",
        "department": "",
        "bio_context": "",
        "manual_submit_only": False,
    },
    "gestures": {},
}


def _deep_merge(base: dict, override: dict) -> dict:
    merged = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = v
    return merged


class SettingsManager:
    """Stores per-user settings exclusively in %APPDATA%\\GestureFlow (never bundled)."""

    def __init__(self):
        appdata = os.environ.get("APPDATA")
        base_dir = Path(appdata) / "GestureFlow" if appdata else Path.home() / ".gestureflow"
        base_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = base_dir / "user_settings.json"
        self._data = self._load()

    def _load(self) -> dict:
        if not self.config_path.exists():
            data = copy.deepcopy(DEFAULT_SETTINGS)
            self._write(data)
            return data

        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if not isinstance(saved, dict):
                saved = {}
        except Exception:
            saved = {}

        merged = _deep_merge(DEFAULT_SETTINGS, saved)

        cmds = merged.get("commands", {})
        if "jarvis_wake" in cmds:
            legacy = str(cmds.pop("jarvis_wake", "")).strip()
            if legacy and legacy.lower() != "jarvis" and str(cmds.get("MAKDI_wake", "")).lower() == "MAKDI":
                cmds["MAKDI_wake"] = legacy
            self._write(merged)

        return merged

    def _write(self, data: dict) -> None:
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value
        self._write(self._data)

    def get_command(self, key: str) -> str:
        cmds = self._data.get("commands", {})
        return str(cmds.get(key, DEFAULT_SETTINGS["commands"].get(key, "")))

    def set_command(self, key: str, value: str) -> None:
        self._data.setdefault("commands", {})[key] = value.strip()
        self._write(self._data)

    def get_assistant_name(self) -> str:
        """Returns the user's custom assistant name (defaults to 'MAKDI')."""
        raw = (self.get_command("MAKDI_wake") or "MAKDI").strip()
        if not raw:
            return "MAKDI"
        if raw.lower() == "MAKDI":
            return "MAKDI"
        return raw.title() if raw.islower() else raw

    def get_autofill_profile(self) -> dict:
        """Returns the private autofill profile merged with defaults."""
        saved = self._data.get("autofill", {})
        if not isinstance(saved, dict):
            saved = {}
        return _deep_merge(DEFAULT_SETTINGS["autofill"], saved)