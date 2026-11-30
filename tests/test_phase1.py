import sys
import time
from pathlib import Path

# Allow running directly from the project root
sys.path.append(str(Path(__file__).resolve().parent.parent))

from core.action_bus import ActionBus, ClickAction, MoveAction, TypeAction
from core.os_controller import OSController
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager


def main():
    print("=== AirControl Phase 1 Hands-On Test ===")

    # 1. Verify Settings Manager
    settings = SettingsManager()
    print(f"[OK] Settings loaded. Wake word: '{settings.get_command('wake_word')}'")
    print(f"[OK] Start writing command: '{settings.get_command('start_writing')}'")

    # 2. Verify State Manager
    state_mgr = StateManager(AppState.STANDBY)
    state_mgr.subscribe(lambda old, new: print(f"[STATE] {old.value} -> {new.value}"))
    state_mgr.set_state(AppState.ACTIVE_CONTROL)
    state_mgr.set_state(AppState.ACTIVE_DICTATION)

    # 3. Verify Action Bus & OS Controller
    bus = ActionBus()
    stopped_early = False

    def on_stop():
        nonlocal stopped_early
        stopped_early = True

    controller = OSController(bus, on_emergency_stop=on_stop)
    controller.start()

    print("\nOpen a blank Notepad window and click inside it now.")
    print("Starting automated cursor + typing test in 4 seconds...")
    print("(Press Ctrl + Shift + Q at any time to test the Kill Switch)")
    for i in range(4, 0, -1):
        print(f"  {i}...")
        time.sleep(1)

    # Trace a small square around (500, 400)
    square_points = [(500, 400), (650, 400), (650, 550), (500, 550), (500, 400)]
    for x, y in square_points:
        if stopped_early:
            break
        bus.publish(MoveAction(x=x, y=y))
        time.sleep(0.35)

    if not stopped_early:
        bus.publish(ClickAction(button="left", count=1))
        time.sleep(0.2)
        bus.publish(TypeAction(text="AirControl Phase 1 OK! "))
        time.sleep(0.5)

    controller.stop()
    if stopped_early:
        print("\n[PASS] Kill switch halted execution cleanly.")
    else:
        print("\n[PASS] Test complete! Check Notepad and verify 'user_settings.json' was created.")


if __name__ == "__main__":
    main()