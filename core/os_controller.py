import threading
import time
from typing import TYPE_CHECKING, Any, Callable, Optional

from pynput import keyboard, mouse
from pynput.keyboard import Key

from core.action_bus import (
    ActionBus,
    ClickAction,
    KeyAction,
    KeyPressAction,
    MouseHoldAction,
    MoveAction,
    ScrollAction,
    TypeAction,
)
from core.events import EmergencyStopEvent, ServiceErrorEvent

if TYPE_CHECKING:
    from core.event_bus import EventBus


class OSController:
    """Executes OS automation actions from ActionBus with tracked-input cleanup and kill switch."""

    def __init__(
        self,
        action_bus: ActionBus,
        on_emergency_stop: Optional[Callable[[], None]] = None,
        click_cooldown_sec: float = 0.4,
        *,
        event_bus: Optional["EventBus"] = None,
        emit_emergency_event: bool = True,
        mouse_controller: Any = None,
        keyboard_controller: Any = None,
        hotkey_factory: Optional[Callable[[dict[str, Callable[[], None]]], Any]] = None,
        quiesce_timeout_sec: float = 0.5,
    ):
        self.bus = action_bus
        self.on_emergency_stop = on_emergency_stop
        self.click_cooldown_sec = click_cooldown_sec
        self._event_bus = event_bus
        self._emit_emergency_event = emit_emergency_event
        self._quiesce_timeout_sec = max(0.05, float(quiesce_timeout_sec))

        self._mouse = mouse_controller if mouse_controller is not None else mouse.Controller()
        self._keyboard = keyboard_controller if keyboard_controller is not None else keyboard.Controller()
        self._hotkey_factory = hotkey_factory

        self._lifecycle_lock = threading.Lock()
        self._emergency_lock = threading.Lock()
        self._gate_lock = threading.Lock()
        self._in_flight_done = threading.Condition(self._gate_lock)
        self._input_lock = threading.Lock()

        self._running = threading.Event()
        self._cancelled = threading.Event()
        self._emergency_triggered = threading.Event()
        self._accepting_execution = False
        self._in_flight_action = False
        self._cleanup_needed_after_in_flight = False

        self._worker_thread: Optional[threading.Thread] = None
        self._hotkey_listener: Any = None
        self._hotkey_thread_ident: Optional[int] = None

        self._held_mouse_buttons: set[str] = set()
        self._held_keys: set[Any] = set()

        # Cross-source click deduplication
        self._last_click_time: float = 0.0
        self._last_click_source: Optional[str] = None

        # Diagnostics
        self._execution_errors = 0
        self._failsafe_releases = 0
        self._skipped_stale_presses = 0
        self._last_cleanup_errors: list[str] = []
        self._worker_timed_out = False

    @property
    def worker_timed_out(self) -> bool:
        return self._worker_timed_out

    @property
    def last_cleanup_errors(self) -> list[str]:
        return list(self._last_cleanup_errors)

    @property
    def held_mouse_buttons(self) -> set[str]:
        with self._input_lock:
            return set(self._held_mouse_buttons)

    @property
    def held_keys(self) -> set[Any]:
        with self._input_lock:
            return set(self._held_keys)

    def start(self) -> None:
        with self._lifecycle_lock:
            if self._running.is_set() and self._worker_thread is not None and self._worker_thread.is_alive():
                return

            self._cancelled.clear()
            self._emergency_triggered.clear()
            self._worker_timed_out = False
            self._last_cleanup_errors = []
            self._running.set()

            with self._gate_lock:
                self._accepting_execution = True
                self._in_flight_action = False
                self._cleanup_needed_after_in_flight = False

            self.bus.set_release_failsafe_handler(self.handle_release_failsafe)

            self._worker_thread = threading.Thread(
                target=self._run_loop,
                name="OSControllerWorker",
                daemon=True,
            )
            self._worker_thread.start()

            try:
                hotkeys = {"<ctrl>+<shift>+q": self._handle_kill_switch}
                if self._hotkey_factory is not None:
                    self._hotkey_listener = self._hotkey_factory(hotkeys)
                else:
                    self._hotkey_listener = keyboard.GlobalHotKeys(hotkeys)
                self._hotkey_listener.start()
                self._hotkey_thread_ident = getattr(self._hotkey_listener, "ident", None)
            except Exception:
                self._stop_internal(timeout=1.0)
                raise

    def stop(self, timeout: float = 1.0) -> bool:
        with self._lifecycle_lock:
            return self._stop_internal(timeout=timeout)

    def _stop_internal(self, timeout: float) -> bool:
        deadline = time.monotonic() + max(0.0, timeout)
        errors: list[str] = []

        self._cancelled.set()
        self._running.clear()

        with self._gate_lock:
            self._accepting_execution = False
            if self._in_flight_action:
                self._cleanup_needed_after_in_flight = True
            self._in_flight_done.notify_all()

        self.bus.set_release_failsafe_handler(None)
        self.bus.close(clear_pending=True)

        listener = self._hotkey_listener
        self._hotkey_listener = None
        if listener is not None:
            listener_ident = getattr(listener, "ident", self._hotkey_thread_ident)
            if listener_ident != threading.get_ident():
                try:
                    listener.stop()
                except Exception as exc:
                    errors.append(f"hotkey_stop_failed: {type(exc).__name__}")

        worker = self._worker_thread
        timed_out = False
        if worker is not None and worker.is_alive() and threading.current_thread() is not worker:
            remaining = max(0.0, deadline - time.monotonic())
            worker.join(timeout=remaining)
            if worker.is_alive():
                timed_out = True
                errors.append("worker_join_timeout")

        if not timed_out:
            self._worker_thread = None

        release_errors = self.release_held_inputs()
        errors.extend(release_errors)

        self._worker_timed_out = timed_out
        self._last_cleanup_errors = errors
        return not timed_out and not errors

    def _handle_kill_switch(self) -> None:
        self._hotkey_thread_ident = threading.get_ident()
        print("\n[KILL SWITCH] Ctrl+Shift+Q pressed. Shutting down Gesture Flow!", flush=True)
        self.trigger_emergency_stop(source="hotkey")

    def trigger_emergency_stop(self, source: str = "hotkey", *, notify_callback: bool = True) -> None:
        """Authoritative, atomic emergency-stop sequence; safe from hotkey or any thread."""
        with self._emergency_lock:
            already_triggered = self._emergency_triggered.is_set()
            self._emergency_triggered.set()

        self._cancelled.set()
        self._running.clear()

        with self._gate_lock:
            self._accepting_execution = False
            if self._in_flight_action:
                self._cleanup_needed_after_in_flight = True
            self._in_flight_done.notify_all()

        # Close bus immediately so new actions are rejected and pending actions discarded.
        self.bus.close(clear_pending=True, permanent=True)

        # Wait briefly for any in-flight OS action to quiesce before final input release.
        if self._worker_thread is not None and threading.current_thread() is not self._worker_thread:
            with self._gate_lock:
                if self._in_flight_action:
                    self._in_flight_done.wait(timeout=self._quiesce_timeout_sec)

        release_errors = self.release_held_inputs()
        if release_errors:
            self._last_cleanup_errors = list(release_errors)

        if already_triggered:
            return

        if self._emit_emergency_event and self._event_bus is not None:
            try:
                self._event_bus.publish(EmergencyStopEvent(source=source))
            except Exception:
                pass

        if notify_callback and self.on_emergency_stop is not None:
            try:
                self.on_emergency_stop()
            except Exception:
                pass

    def handle_release_failsafe(self, action: MouseHoldAction) -> None:
        """Invoked by ActionBus when a mouse-release cannot be queued due to saturation."""
        self._failsafe_releases += 1
        with self._gate_lock:
            if self._in_flight_action:
                self._cleanup_needed_after_in_flight = True

        btn = mouse.Button.left if action.button == "left" else mouse.Button.right
        try:
            self._mouse.release(btn)
            with self._input_lock:
                self._held_mouse_buttons.discard(action.button)
        except Exception as exc:
            self._emit_error("mouse_failsafe_release", exc)

    def release_held_inputs(self) -> list[str]:
        """Releases all tracked held mouse buttons and tracked modifier keys safely."""
        errors: list[str] = []
        with self._input_lock:
            buttons = list(self._held_mouse_buttons)
            keys = list(self._held_keys)

        for button_name in buttons:
            btn = mouse.Button.left if button_name == "left" else mouse.Button.right
            try:
                self._mouse.release(btn)
                with self._input_lock:
                    self._held_mouse_buttons.discard(button_name)
            except Exception as exc:
                errors.append(f"mouse_release({button_name}): {type(exc).__name__}")

        for key in keys:
            try:
                self._keyboard.release(key)
                with self._input_lock:
                    self._held_keys.discard(key)
            except Exception as exc:
                errors.append(f"key_release({key}): {type(exc).__name__}")

        return errors

    def _run_loop(self) -> None:
        while not self._cancelled.is_set() and self._running.is_set():
            action, action_epoch = self.bus.consume_with_epoch(timeout=0.5)
            if action is None:
                continue

            with self._gate_lock:
                if self._cancelled.is_set() or not self._accepting_execution:
                    break
                if self.bus.is_epoch_stale(action, action_epoch):
                    self._skipped_stale_presses += 1
                    continue
                self._in_flight_action = True

            try:
                self._execute(action, action_epoch)
            except Exception as exc:
                self._execution_errors += 1
                self._emit_error("execute_action", exc)
                self.release_held_inputs()
            finally:
                with self._gate_lock:
                    need_cleanup = (
                        self._cancelled.is_set()
                        or not self._accepting_execution
                        or self._cleanup_needed_after_in_flight
                    )
                    self._cleanup_needed_after_in_flight = False
                if need_cleanup:
                    # Perform final cleanup AFTER delayed in-flight work finishes (F03/F09)
                    cleanup_errs = self.release_held_inputs()
                    if cleanup_errs:
                        self._last_cleanup_errors.extend(cleanup_errs)
                with self._gate_lock:
                    self._in_flight_action = False
                    self._in_flight_done.notify_all()

    def _execute(self, action, action_epoch: int = 0) -> None:
        if self._cancelled.is_set() or self.bus.is_epoch_stale(action, action_epoch):
            if self.bus.is_epoch_stale(action, action_epoch):
                self._skipped_stale_presses += 1
            return

        if isinstance(action, MoveAction):
            self._mouse.position = (action.x, action.y)
        elif isinstance(action, ClickAction):
            now = time.perf_counter()
            if (
                self._last_click_source is not None
                and action.source != self._last_click_source
                and (now - self._last_click_time) < self.click_cooldown_sec
            ):
                return
            self._last_click_time = now
            self._last_click_source = action.source

            btn = mouse.Button.left if action.button == "left" else mouse.Button.right
            self._mouse.click(btn, action.count)
        elif isinstance(action, MouseHoldAction):
            btn = mouse.Button.left if action.button == "left" else mouse.Button.right
            if action.pressed:
                if self._cancelled.is_set() or self.bus.is_epoch_stale(action, action_epoch):
                    self._skipped_stale_presses += 1
                    return
                with self._input_lock:
                    self._held_mouse_buttons.add(action.button)
                self._mouse.press(btn)
                # Re-ensure button stays tracked for cleanup if stop()/failsafe raced while press was in flight.
                with self._gate_lock:
                    cancelled_or_stale = (
                        self._cancelled.is_set()
                        or not self._accepting_execution
                        or self._cleanup_needed_after_in_flight
                        or self.bus.is_epoch_stale(action, action_epoch)
                    )
                if cancelled_or_stale:
                    with self._input_lock:
                        self._held_mouse_buttons.add(action.button)
                    self.release_held_inputs()
            else:
                try:
                    self._mouse.release(btn)
                    with self._input_lock:
                        self._held_mouse_buttons.discard(action.button)
                except Exception:
                    raise
        elif isinstance(action, ScrollAction):
            self._mouse.scroll(action.dx, action.dy)
        elif isinstance(action, TypeAction):
            self._keyboard.type(action.text)
        elif isinstance(action, KeyAction):
            if action.key == "backspace":
                for _ in range(action.count):
                    if self._cancelled.is_set():
                        return
                    self._keyboard.tap(Key.backspace)
            elif action.key == "enter":
                for _ in range(action.count):
                    if self._cancelled.is_set():
                        return
                    self._keyboard.tap(Key.enter)
            elif action.key == "tab":
                for _ in range(action.count):
                    if self._cancelled.is_set():
                        return
                    self._keyboard.tap(Key.tab)
            elif action.key == "delete_word":
                self._press_ctrl_backspace()
        elif isinstance(action, KeyPressAction):
            if action.key == "backspace":
                self._keyboard.tap(Key.backspace)
            elif action.key == "enter":
                self._keyboard.tap(Key.enter)
            elif action.key == "tab":
                self._keyboard.tap(Key.tab)
            elif action.key == "ctrl+backspace":
                self._press_ctrl_backspace()

    def _press_ctrl_backspace(self) -> None:
        if self._cancelled.is_set():
            return
        with self._input_lock:
            self._held_keys.add(Key.ctrl)
        try:
            with self._keyboard.pressed(Key.ctrl):
                self._keyboard.tap(Key.backspace)
            with self._input_lock:
                self._held_keys.discard(Key.ctrl)
        except Exception:
            # Keep Key.ctrl tracked so release_held_inputs() cleans up physical key state
            raise

    def _emit_error(self, context: str, exc: Exception) -> None:
        if self._event_bus is not None:
            try:
                self._event_bus.publish(
                    ServiceErrorEvent(
                        service_name="controller",
                        error_type=type(exc).__name__,
                        message=f"{context} failed",
                    )
                )
            except Exception:
                pass
