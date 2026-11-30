import json
import os
import sys
from pathlib import Path
from typing import Any, Dict


DEFAULT_SETTINGS: Dict[str, Any] = {
    "tutorial_completed": False,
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
    },
    "gestures": {
        "pinch_press_ratio": 0.25,
        "pinch_release_ratio": 0.35,
        "pre_pinch_ratio": 0.45,
        "pinch_freeze_ms": 150,
        "smoothing_alpha": 0.25,
        "deadzone_px": 8,
        "active_margin": 0.10,
    },
    "audio": {
        "model_size": "base",
        "language": "english",
    },
}


def _get_settings_path() -> Path:
    if getattr(sys, "frozen", False):
        app_dir = Path(os.environ.get("APPDATA", Path.home())) / "GestureFlow"
        app_dir.mkdir(parents=True, exist_ok=True)
        return app_dir / "user_settings.json"
    return Path("user_settings.json")


class SettingsManager:
    def __init__(self) -> None:
        self.filepath = _get_settings_path()
        self._data: Dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        if self.filepath.exists():
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
            except (json.JSONDecodeError, OSError):
                loaded = {}
        else:
            loaded = {}

        # Merge defaults so new keys are always present
        self._data = json.loads(json.dumps(DEFAULT_SETTINGS))
        for key, value in loaded.items():
            if isinstance(value, dict) and isinstance(self._data.get(key), dict):
                self._data[key].update(value)
            else:
                self._data[key] = value

        self._save()

    def _save(self) -> None:
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=4)

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value
        self._save()

    def get_command(self, cmd_key: str) -> str:
        return self._data.get("commands", {}).get(cmd_key, "")

    def set_command(self, cmd_key: str, value: str) -> None:
        self._data.setdefault("commands", {})[cmd_key] = value
        self._save()