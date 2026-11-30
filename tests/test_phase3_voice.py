import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from core.action_bus import ActionBus
from core.audio_engine import AudioEngine
from core.os_controller import OSController
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager
from core.voice_router import VoiceRouter


def main():
    print("=== Gesture Flow - Phase 3 Voice Test ===")
    print("Test sequence:")
    print("  1. Speak normally -> Nothing should happen (STANDBY)")
    print("  2. Say 'Wake on' -> Switches to ACTIVE_CONTROL")
    print("  3. Say 'Right click' or 'Scroll down' -> Mouse fallback fires")
    print("  4. Click inside Notepad and say 'Start writing' -> Switches to ACTIVE_DICTATION")
    print("  5. Speak a sentence -> Types into Notepad")
    print("  6. Say 'Stop writing' -> Returns to ACTIVE_CONTROL")
    print("  7. Say 'Wake off' -> Returns to STANDBY")
    print("  Press Ctrl + Shift + Q or Ctrl + C to stop.\n")

    settings = SettingsManager()
    state_mgr = StateManager(AppState.STANDBY)
    state_mgr.subscribe(lambda old, new: print(f"\n>>> [STATE CHANGE] {old.value} -> {new.value}\n"))

    bus = ActionBus()
    router = VoiceRouter(bus, state_mgr, settings)
    audio_engine = AudioEngine(router)

    def on_kill():
        audio_engine.stop()

    controller = OSController(bus, on_emergency_stop=on_kill)
    controller.start()
    audio_engine.start()

    try:
        while audio_engine._running.is_set():
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        audio_engine.stop()
        controller.stop()
        print("Phase 3 test stopped cleanly.")


if __name__ == "__main__":
    main()