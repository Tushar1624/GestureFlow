import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from core.action_bus import ActionBus
from core.gesture_mapper import GestureMapper
from core.os_controller import OSController
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager
from core.vision_engine import VisionEngine


def main():
    print("=== Gesture Flow - Phase 2 Pointer Test ===")
    print("Controls:")
    print("  - Index finger up         : Move cursor")
    print("  - Thumb + Index pinch     : Left Click (pinch twice for Double Click)")
    print("  - Thumb + Index hold      : Click & Drag")
    print("  - Thumb + Middle pinch    : Right Click")
    print("  - Index + Middle up       : Scroll Up / Down")
    print("  - Press ESC in preview or Ctrl + Shift + Q to stop.\n")

    settings = SettingsManager()
    state_mgr = StateManager(AppState.ACTIVE_CONTROL)
    bus = ActionBus()

    mapper = GestureMapper(bus, settings.get("gestures", {}))
    vision_engine = VisionEngine(mapper, state_mgr, show_preview=True)

    def on_kill():
        vision_engine.stop()

    controller = OSController(bus, on_emergency_stop=on_kill)
    controller.start()
    vision_engine.start()

    try:
        while vision_engine._running.is_set():
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        vision_engine.stop()
        controller.stop()
        print("Phase 2 test stopped cleanly.")


if __name__ == "__main__":
    main()