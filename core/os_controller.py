import threading
import time
from typing import Callable, Optional
from pynput import keyboard, mouse
from core.action_bus import (
    ActionBus,
    ClickAction,
    MouseHoldAction,
    MoveAction,
    ScrollAction,
    KeyAction,
    TypeAction,
)
from pynput.keyboard import Key
from core.action_bus import ActionBus, ClickAction, KeyPressAction, ScrollAction, TypeAction

class OSController:
    def __init__(
        self,
        action_bus: ActionBus,
        on_emergency_stop: Optional[Callable[[], None]] = None,
        click_cooldown_sec: float = 0.4,
    ):
        self.bus = action_bus
        self.on_emergency_stop = on_emergency_stop
        self.click_cooldown_sec = click_cooldown_sec

        self._mouse = mouse.Controller()
        self._keyboard = keyboard.Controller()
        self._running = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None
        self._hotkey_listener: Optional[keyboard.GlobalHotKeys] = None

        # Cross-source click deduplication
        self._last_click_time: float = 0.0
        self._last_click_source: Optional[str] = None

    def start(self) -> None:
        self._running.set()
        self._worker_thread = threading.Thread(target=self._run_loop, daemon=True)
        self._worker_thread.start()

        # Global emergency kill switch: Ctrl + Shift + Q
        self._hotkey_listener = keyboard.GlobalHotKeys(
            {"<ctrl>+<shift>+q": self._handle_kill_switch}
        )
        self._hotkey_listener.start()

    def stop(self) -> None:
        self._running.clear()
        if self._hotkey_listener:
            self._hotkey_listener.stop()
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=1.0)

    def _handle_kill_switch(self) -> None:
        print("\n[KILL SWITCH] Ctrl+Shift+Q pressed. Shutting down Gesture Flow!")
        self._running.clear()
        if self.on_emergency_stop:
            self.on_emergency_stop()

    def _run_loop(self) -> None:
        while self._running.is_set():
            action = self.bus.consume(timeout=0.1)
            if action is None:
                continue
            self._execute(action)

    def _execute(self, action) -> None:
        if isinstance(action, MoveAction):
            self._mouse.position = (action.x, action.y)
        elif isinstance(action, ClickAction):
            now = time.perf_counter()
            if (
                self._last_click_source is not None
                and action.source != self._last_click_source
                and (now - self._last_click_time) < self.click_cooldown_sec
            ):
                return  # Ignore cross-source duplicate click
            self._last_click_time = now
            self._last_click_source = action.source

            btn = mouse.Button.left if action.button == "left" else mouse.Button.right
            self._mouse.click(btn, action.count)
        elif isinstance(action, MouseHoldAction):
            btn = mouse.Button.left if action.button == "left" else mouse.Button.right
            if action.pressed:
                self._mouse.press(btn)
            else:
                self._mouse.release(btn)
        elif isinstance(action, ScrollAction):
            self._mouse.scroll(action.dx, action.dy)
        elif isinstance(action, TypeAction):
            self._keyboard.type(action.text)
        elif isinstance(action, KeyAction):
            if action.key == "backspace":
                for _ in range(action.count):
                    self._keyboard.tap(keyboard.Key.backspace)
            elif action.key == "enter":
                for _ in range(action.count):
                    self._keyboard.tap(keyboard.Key.enter)
            elif action.key == "tab":
                for _ in range(action.count):
                    self._keyboard.tap(keyboard.Key.tab)
            elif action.key == "delete_word":
                # Ctrl + Backspace deletes the entire last word on Windows
                with self._keyboard.pressed(keyboard.Key.ctrl):
                    self._keyboard.tap(keyboard.Key.backspace)
        elif isinstance(action, KeyPressAction):
            if action.key == "backspace":
                self.keyboard.tap(Key.backspace)
            elif action.key == "enter":
                self.keyboard.tap(Key.enter)
            elif action.key == "ctrl+backspace":
                with self.keyboard.pressed(Key.ctrl):
                    self.keyboard.tap(Key.backspace)