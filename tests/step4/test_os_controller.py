import threading
import unittest
from pynput.keyboard import Key
from pynput.mouse import Button

from core.action_bus import (
    ActionBus,
    ClickAction,
    KeyAction,
    KeyPressAction,
    MouseHoldAction,
    MoveAction,
    TypeAction,
)
from core.event_bus import EventBus
from core.events import EmergencyStopEvent
from core.os_controller import OSController


class FakePressedCtx:
    def __init__(self, kb, key):
        self.kb = kb
        self.key = key

    def __enter__(self):
        self.kb.pressed_keys.add(self.key)
        self.kb.events.append(("press", self.key))
        return self

    def __exit__(self, exc_type, exc, tb):
        # Simulate exception during held-key operation leaving key pressed if caller fails,
        # OR pynput context releasing on exit. Let fail_after_press keep it pressed until explicit release!
        if not self.kb.keep_pressed_on_exc or exc_type is None:
            self.kb.pressed_keys.discard(self.key)
            self.kb.events.append(("release", self.key))


class StatefulFakeMouse:
    def __init__(self, on_press=None, on_release=None):
        self.events = []
        self.position_history = []
        self.pressed_buttons: set[Button] = set()
        self._on_press = on_press
        self._on_release = on_release

    @property
    def position(self):
        return self.position_history[-1] if self.position_history else (0, 0)

    @position.setter
    def position(self, pos):
        self.position_history.append(pos)
        self.events.append(("move", pos))

    def click(self, btn, count=1):
        self.events.append(("click", btn, count))

    def press(self, btn):
        if self._on_press is not None:
            self._on_press(btn)
        self.pressed_buttons.add(btn)
        self.events.append(("press", btn))

    def release(self, btn):
        self.pressed_buttons.discard(btn)
        self.events.append(("release", btn))
        if self._on_release is not None:
            self._on_release(btn)

    def scroll(self, dx, dy):
        self.events.append(("scroll", dx, dy))


class StatefulFakeKeyboard:
    def __init__(self, fail_on_tap=False, keep_pressed_on_exc=False):
        self.events = []
        self.pressed_keys: set[Key] = set()
        self.fail_on_tap = fail_on_tap
        self.keep_pressed_on_exc = keep_pressed_on_exc

    def type(self, text):
        self.events.append(("type", text))

    def tap(self, key):
        if self.fail_on_tap:
            raise RuntimeError("simulated tap failure")
        self.events.append(("tap", key))

    def release(self, key):
        self.pressed_keys.discard(key)
        self.events.append(("release", key))

    def pressed(self, key):
        return FakePressedCtx(self, key)


class FakeHotkeyListener:
    def __init__(self, mapping):
        self.mapping = mapping
        self.started = False
        self.stopped = False
        self.ident = None

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


class TestOSController(unittest.TestCase):
    def test_keypress_and_key_actions_execute_without_attribute_error(self):
        bus = ActionBus(maxsize=20)
        fake_mouse = StatefulFakeMouse()
        fake_kb = StatefulFakeKeyboard()
        ctrl = OSController(
            bus,
            mouse_controller=fake_mouse,
            keyboard_controller=fake_kb,
            hotkey_factory=FakeHotkeyListener,
        )
        ctrl.start()
        try:
            bus.publish(KeyPressAction("backspace"))
            bus.publish(KeyPressAction("enter"))
            bus.publish(KeyPressAction("ctrl+backspace"))
            bus.publish(KeyAction("tab", count=2))
            bus.publish(KeyAction("delete_word"))
            bus.publish(TypeAction("hi"))
            for _ in range(100):
                if bus.metrics().consumed >= 6 and ("type", "hi") in fake_kb.events:
                    break
                threading.Event().wait(0.01)
        finally:
            self.assertTrue(ctrl.stop(timeout=1.0))

        self.assertEqual(
            fake_kb.events,
            [
                ("tap", Key.backspace),
                ("tap", Key.enter),
                ("press", Key.ctrl),
                ("tap", Key.backspace),
                ("release", Key.ctrl),
                ("tap", Key.tab),
                ("tap", Key.tab),
                ("press", Key.ctrl),
                ("tap", Key.backspace),
                ("release", Key.ctrl),
                ("type", "hi"),
            ],
        )
        self.assertEqual(ctrl.held_keys, set())
        self.assertEqual(fake_kb.pressed_keys, set())

    def test_click_deduplication_preserved(self):
        bus = ActionBus(maxsize=10)
        fake_mouse = StatefulFakeMouse()
        fake_kb = StatefulFakeKeyboard()
        ctrl = OSController(
            bus,
            click_cooldown_sec=0.5,
            mouse_controller=fake_mouse,
            keyboard_controller=fake_kb,
            hotkey_factory=FakeHotkeyListener,
        )
        ctrl._execute(ClickAction(button="left", count=1, source="gesture"))
        ctrl._execute(ClickAction(button="left", count=1, source="voice"))
        ctrl._execute(ClickAction(button="left", count=1, source="gesture"))
        click_events = [e for e in fake_mouse.events if e[0] == "click"]
        self.assertEqual(len(click_events), 2)

    def test_held_input_cleanup_after_execution_exception(self):
        bus = ActionBus(maxsize=10)
        fake_mouse = StatefulFakeMouse()
        fake_kb = StatefulFakeKeyboard(fail_on_tap=True, keep_pressed_on_exc=True)
        ctrl = OSController(
            bus,
            mouse_controller=fake_mouse,
            keyboard_controller=fake_kb,
            hotkey_factory=FakeHotkeyListener,
        )
        ctrl.start()
        try:
            bus.publish(MouseHoldAction(button="left", pressed=True))
            bus.publish(KeyPressAction("ctrl+backspace"))
            for _ in range(100):
                if bus.metrics().consumed >= 2 and not fake_mouse.pressed_buttons and not fake_kb.pressed_keys:
                    break
                threading.Event().wait(0.01)
        finally:
            ctrl.stop(timeout=1.0)

        self.assertEqual(ctrl.held_mouse_buttons, set())
        self.assertEqual(ctrl.held_keys, set())
        self.assertEqual(fake_mouse.pressed_buttons, set())
        self.assertEqual(fake_kb.pressed_keys, set())

    def test_delayed_mouse_press_completing_after_both_shutdown_timeouts_cleans_up(self):
        press_entered = threading.Event()
        allow_press_finish = threading.Event()

        def slow_press(_btn):
            press_entered.set()
            allow_press_finish.wait(timeout=2.0)

        fake_mouse = StatefulFakeMouse(on_press=slow_press)
        fake_kb = StatefulFakeKeyboard()
        bus = ActionBus(maxsize=10)

        ctrl = OSController(
            bus,
            mouse_controller=fake_mouse,
            keyboard_controller=fake_kb,
            hotkey_factory=FakeHotkeyListener,
            quiesce_timeout_sec=0.05,
        )
        ctrl.start()
        bus.publish(MouseHoldAction(button="left", pressed=True))
        self.assertTrue(press_entered.wait(timeout=1.0))

        # Both emergency_stop quiesce and stop(timeout=0.05) time out while press is in flight.
        ctrl.trigger_emergency_stop(source="hotkey")
        stop_ok = ctrl.stop(timeout=0.05)
        self.assertFalse(stop_ok)
        self.assertTrue(ctrl.worker_timed_out)

        # Now the delayed press finishes AFTER both timeouts returned.
        allow_press_finish.set()
        if ctrl._worker_thread is not None:
            ctrl._worker_thread.join(timeout=1.5)

        # Final physical input state must be released (not stuck pressed)!
        self.assertEqual(fake_mouse.pressed_buttons, set())
        self.assertEqual(ctrl.held_mouse_buttons, set())

    def test_dequeued_stale_mouse_press_after_release_failsafe_is_skipped(self):
        # F09 regression test: press already popped from ActionBus before fail-safe fires
        fake_mouse = StatefulFakeMouse()
        fake_kb = StatefulFakeKeyboard()
        bus = ActionBus(maxsize=2)
        ctrl = OSController(
            bus,
            mouse_controller=fake_mouse,
            keyboard_controller=fake_kb,
            hotkey_factory=FakeHotkeyListener,
        )
        ctrl._accepting_execution = True
        bus.set_release_failsafe_handler(ctrl.handle_release_failsafe)

        # 1. Enqueue and pop a mouse press (simulates worker having just dequeued it)
        self.assertTrue(bus.publish(MouseHoldAction(button="left", pressed=True)))
        popped_press, popped_epoch = bus.consume_with_epoch(timeout=0.1)
        self.assertEqual(popped_press, MouseHoldAction(button="left", pressed=True))

        # 2. Saturate ActionBus with critical items and trigger mouse-release fail-safe
        self.assertTrue(bus.publish(ClickAction(button="left")))
        self.assertTrue(bus.publish(TypeAction(text="keep")))
        res = bus.publish_detailed(MouseHoldAction(button="left", pressed=False))
        self.assertTrue(res.failsafe_triggered)

        # 3. Executing the already-popped stale press MUST be skipped; physical button stays unpressed!
        ctrl._execute(popped_press, popped_epoch)
        self.assertEqual(fake_mouse.pressed_buttons, set())
        self.assertEqual(ctrl.held_mouse_buttons, set())

        # 4. Subsequent legitimate press published AFTER fail-safe still executes normally
        bus.consume(timeout=0.05)
        bus.consume(timeout=0.05)
        self.assertTrue(bus.publish(MouseHoldAction(button="left", pressed=True)))
        legit_press, legit_epoch = bus.consume_with_epoch(timeout=0.1)
        ctrl._execute(legit_press, legit_epoch)
        self.assertEqual(fake_mouse.pressed_buttons, {Button.left})
        ctrl.release_held_inputs()
        self.assertEqual(fake_mouse.pressed_buttons, set())

    def test_release_failsafe_between_epoch_validation_and_mouse_press(self):
        # Synchronize fail-safe specifically between epoch check and physical mouse.press()
        bus = ActionBus(maxsize=2)
        hook_called = threading.Event()

        def on_press_trigger_failsafe(_btn):
            if not hook_called.is_set():
                hook_called.set()
                # Saturate bus and fire release fail-safe right as press() begins!
                bus.publish(ClickAction(button="left"))
                bus.publish(TypeAction(text="keep"))
                res = bus.publish_detailed(MouseHoldAction(button="left", pressed=False))
                self.assertTrue(res.failsafe_triggered)

        fake_mouse = StatefulFakeMouse(on_press=on_press_trigger_failsafe)
        fake_kb = StatefulFakeKeyboard()
        ctrl = OSController(
            bus,
            mouse_controller=fake_mouse,
            keyboard_controller=fake_kb,
            hotkey_factory=FakeHotkeyListener,
        )
        ctrl.start()
        try:
            self.assertTrue(bus.publish(MouseHoldAction(button="left", pressed=True)))
            self.assertTrue(hook_called.wait(timeout=1.0))
            for _ in range(100):
                if not fake_mouse.pressed_buttons and not ctrl.held_mouse_buttons:
                    break
                threading.Event().wait(0.01)
        finally:
            self.assertTrue(ctrl.stop(timeout=1.0))

        self.assertEqual(fake_mouse.pressed_buttons, set())
        self.assertEqual(ctrl.held_mouse_buttons, set())
        self.assertEqual(fake_kb.pressed_keys, set())

    def test_emergency_stop_racing_with_in_flight_mouse_press(self):
        press_entered = threading.Event()
        allow_press_finish = threading.Event()

        def slow_press(_btn):
            press_entered.set()
            allow_press_finish.wait(timeout=2.0)

        fake_mouse = StatefulFakeMouse(on_press=slow_press)
        fake_kb = StatefulFakeKeyboard()
        bus = ActionBus(maxsize=10)
        eb = EventBus(async_dispatch=False)
        emergency_events = []
        eb.subscribe(EmergencyStopEvent, emergency_events.append)

        stop_cb_called = threading.Event()
        ctrl = OSController(
            bus,
            on_emergency_stop=stop_cb_called.set,
            event_bus=eb,
            mouse_controller=fake_mouse,
            keyboard_controller=fake_kb,
            hotkey_factory=FakeHotkeyListener,
            quiesce_timeout_sec=1.5,
        )
        ctrl.start()
        bus.publish(MouseHoldAction(button="left", pressed=True))
        bus.publish(TypeAction("SHOULD_NOT_RUN"))

        self.assertTrue(press_entered.wait(timeout=1.0))

        estop_thread = threading.Thread(target=ctrl.trigger_emergency_stop, args=("hotkey",))
        estop_thread.start()

        allow_press_finish.set()
        estop_thread.join(timeout=2.0)
        self.assertFalse(estop_thread.is_alive())
        self.assertTrue(stop_cb_called.is_set())
        self.assertTrue(ctrl.stop(timeout=1.0))

        self.assertEqual(fake_mouse.pressed_buttons, set())
        self.assertEqual(ctrl.held_mouse_buttons, set())
        self.assertEqual(fake_kb.events, [])
        self.assertEqual(len(emergency_events), 1)
        self.assertFalse(bus.publish(MoveAction(1, 1)))

    def test_emergency_stop_racing_with_queued_mouse_release(self):
        fake_mouse = StatefulFakeMouse()
        fake_kb = StatefulFakeKeyboard()
        bus = ActionBus(maxsize=10)
        ctrl = OSController(
            bus,
            mouse_controller=fake_mouse,
            keyboard_controller=fake_kb,
            hotkey_factory=FakeHotkeyListener,
        )
        ctrl._accepting_execution = True
        ctrl._execute(MouseHoldAction(button="left", pressed=True))
        self.assertEqual(fake_mouse.pressed_buttons, {Button.left})

        bus.publish(MouseHoldAction(button="left", pressed=False))
        ctrl.trigger_emergency_stop(source="hotkey")

        self.assertEqual(fake_mouse.pressed_buttons, set())
        self.assertEqual(ctrl.held_mouse_buttons, set())
        self.assertTrue(bus.is_closed)

    def test_hotkey_kill_switch_on_listener_thread_does_not_self_join(self):
        bus = ActionBus(maxsize=10)
        fake_mouse = StatefulFakeMouse()
        fake_kb = StatefulFakeKeyboard()
        created_listeners = []

        def make_hotkey(mapping):
            hl = FakeHotkeyListener(mapping)
            created_listeners.append(hl)
            return hl

        ctrl = OSController(
            bus,
            mouse_controller=fake_mouse,
            keyboard_controller=fake_kb,
            hotkey_factory=make_hotkey,
        )
        ctrl.start()
        try:
            def run_on_hotkey_thread():
                created_listeners[0].ident = threading.get_ident()
                created_listeners[0].mapping["<ctrl>+<shift>+q"]()

            t = threading.Thread(target=run_on_hotkey_thread)
            t.start()
            t.join(timeout=1.5)
            self.assertFalse(t.is_alive())
            self.assertFalse(created_listeners[0].stopped)
        finally:
            ctrl.stop(timeout=1.0)
            self.assertTrue(created_listeners[0].stopped)


if __name__ == "__main__":
    unittest.main(verbosity=2)
