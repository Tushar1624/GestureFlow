import threading
import unittest
from typing import get_args

from core.action_bus import (
    Action,
    ActionBus,
    ClickAction,
    KeyAction,
    KeyPressAction,
    MouseHoldAction,
    MoveAction,
    ScrollAction,
    TypeAction,
)


class TestActionBus(unittest.TestCase):
    def test_action_union_contains_all_action_types(self):
        union_types = set(get_args(Action))
        expected = {
            MoveAction,
            ClickAction,
            MouseHoldAction,
            ScrollAction,
            KeyPressAction,
            TypeAction,
            KeyAction,
        }
        self.assertEqual(union_types, expected)

    def test_compatibility_roundtrip_all_action_classes(self):
        bus = ActionBus(maxsize=200)
        actions = [
            MoveAction(10, 20),
            ClickAction(button="left", count=1, source="gesture"),
            MouseHoldAction(button="left", pressed=True),
            MouseHoldAction(button="left", pressed=False),
            ScrollAction(dx=0, dy=-5),
            KeyPressAction(key="backspace"),
            TypeAction(text="hello "),
            KeyAction(key="delete_word", count=1),
        ]
        for act in actions:
            self.assertTrue(bus.publish(act))
        for expected in actions:
            self.assertEqual(bus.consume(timeout=0.05), expected)

    def test_pointer_movement_tail_coalescing_and_ordering(self):
        bus = ActionBus(maxsize=10)
        self.assertTrue(bus.publish(MoveAction(1, 1)))
        self.assertTrue(bus.publish(MoveAction(2, 2)))
        self.assertTrue(bus.publish(ClickAction(button="left", count=1, source="gesture")))
        self.assertTrue(bus.publish(MoveAction(3, 3)))
        self.assertTrue(bus.publish(MoveAction(4, 4)))

        self.assertEqual(bus.consume(timeout=0.05), MoveAction(2, 2))
        self.assertEqual(bus.consume(timeout=0.05), ClickAction(button="left", count=1, source="gesture"))
        self.assertEqual(bus.consume(timeout=0.05), MoveAction(4, 4))
        self.assertIsNone(bus.consume(timeout=0.01))
        self.assertEqual(bus.metrics().coalesced_moves, 2)

    def test_capacity_1_coalesce_and_critical_rejection(self):
        bus = ActionBus(maxsize=1)
        self.assertTrue(bus.publish(MoveAction(1, 2)))
        self.assertTrue(bus.publish(MoveAction(3, 4)))
        self.assertEqual(bus.metrics().queue_depth, 1)
        self.assertEqual(bus.consume(timeout=0.05), MoveAction(3, 4))

        # When capacity 1 holds a critical action, MoveAction must not discard it.
        overloads = []
        bus = ActionBus(maxsize=1, on_overload=lambda act, reason: overloads.append((act, reason)))
        self.assertTrue(bus.publish(ClickAction(button="left")))
        res = bus.publish_detailed(MoveAction(9, 9))
        self.assertFalse(res.accepted)
        self.assertEqual(res.rejected_reason, "queue_full_move_dropped")
        self.assertEqual(bus.consume(timeout=0.05), ClickAction(button="left"))
        self.assertEqual(len(overloads), 1)

    def test_saturation_with_only_critical_actions_maxsize_1_2_and_200(self):
        for cap in (1, 2, 200):
            overloads = []
            bus = ActionBus(maxsize=cap, on_overload=lambda act, r: overloads.append((act, r)))
            for i in range(cap):
                self.assertTrue(bus.publish(TypeAction(text=f"item-{i}")))

            res = bus.publish_detailed(KeyAction(key="enter"))
            self.assertFalse(res.accepted)
            self.assertEqual(res.rejected_reason, "queue_full_critical_rejected")
            self.assertEqual(bus.metrics().queue_depth, cap)
            self.assertEqual(len(overloads), 1)

            # Original critical actions preserved in exact FIFO order
            for i in range(cap):
                self.assertEqual(bus.consume(timeout=0.05), TypeAction(text=f"item-{i}"))
            self.assertIsNone(bus.consume(timeout=0.01))

    def test_strict_capacity_under_concurrent_publishers(self):
        bus = ActionBus(maxsize=2)
        num_threads = 8
        barrier = threading.Barrier(num_threads)
        max_observed = 0
        obs_lock = threading.Lock()
        accepted = []

        def worker(tid: int):
            nonlocal max_observed
            barrier.wait()
            for j in range(25):
                act = ClickAction(button="left", count=1, source="gesture") if j % 2 == 0 else MoveAction(tid, j)
                ok = bus.publish(act)
                depth = bus.metrics().queue_depth
                with obs_lock:
                    if depth > max_observed:
                        max_observed = depth
                    if ok:
                        accepted.append(act)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(num_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertLessEqual(max_observed, 2)
        self.assertLessEqual(bus.metrics().queue_depth, 2)

    def test_mouse_release_evicts_trailing_move_when_full(self):
        bus = ActionBus(maxsize=2)
        self.assertTrue(bus.publish(ClickAction(button="left")))
        self.assertTrue(bus.publish(MoveAction(50, 60)))

        res = bus.publish_detailed(MouseHoldAction(button="left", pressed=False))
        self.assertTrue(res.accepted)
        self.assertTrue(res.evicted_move)
        self.assertEqual(bus.metrics().queue_depth, 2)
        self.assertEqual(bus.consume(timeout=0.05), ClickAction(button="left"))
        self.assertEqual(bus.consume(timeout=0.05), MouseHoldAction(button="left", pressed=False))

    def test_mouse_release_failsafe_and_stale_press_purge_under_critical_saturation(self):
        # Case A: Queue saturated with [MouseHoldAction(True), ClickAction] -> release purges stale press
        failsafes = []
        bus = ActionBus(maxsize=2, on_release_failsafe=lambda act: failsafes.append(act))
        self.assertTrue(bus.publish(MouseHoldAction(button="left", pressed=True)))
        self.assertTrue(bus.publish(ClickAction(button="right")))

        res = bus.publish_detailed(MouseHoldAction(button="left", pressed=False))
        self.assertTrue(res.accepted)
        self.assertTrue(res.purged_stale_press)
        self.assertTrue(res.failsafe_triggered)
        self.assertEqual(len(failsafes), 1)
        self.assertEqual(bus.metrics().queue_depth, 2)

        consumed = [bus.consume(timeout=0.05), bus.consume(timeout=0.05)]
        self.assertNotIn(MouseHoldAction(button="left", pressed=True), consumed)
        self.assertEqual(consumed, [ClickAction(button="right"), MouseHoldAction(button="left", pressed=False)])

        # Case B: Queue saturated with unrelated critical items [ClickAction, TypeAction] -> failsafe fires, capacity preserved
        failsafes_b = []
        bus_b = ActionBus(maxsize=2, on_release_failsafe=lambda act: failsafes_b.append(act))
        self.assertTrue(bus_b.publish(ClickAction(button="left")))
        self.assertTrue(bus_b.publish(TypeAction(text="keep")))

        res_b = bus_b.publish_detailed(MouseHoldAction(button="left", pressed=False))
        self.assertFalse(res_b.accepted)
        self.assertTrue(res_b.failsafe_triggered)
        self.assertEqual(res_b.rejected_reason, "queue_full_release_failsafe")
        self.assertEqual(len(failsafes_b), 1)
        self.assertEqual(bus_b.metrics().queue_depth, 2)
        self.assertEqual(bus_b.consume(timeout=0.05), ClickAction(button="left"))
        self.assertEqual(bus_b.consume(timeout=0.05), TypeAction(text="keep"))

    def test_close_rejects_publishes_and_wakes_consumer(self):
        bus = ActionBus(maxsize=5)
        result_holder = []
        started = threading.Event()

        def consumer():
            started.set()
            result_holder.append(bus.consume(timeout=5.0))

        t = threading.Thread(target=consumer)
        t.start()
        self.assertTrue(started.wait(timeout=1.0))
        bus.close(clear_pending=True)
        t.join(timeout=1.0)
        self.assertFalse(t.is_alive())
        self.assertEqual(result_holder, [None])
        self.assertFalse(bus.publish(MoveAction(1, 1)))

        # Non-permanent close supports reopen()
        self.assertTrue(bus.reopen())
        self.assertTrue(bus.publish(MoveAction(2, 3)))
        self.assertEqual(bus.consume(timeout=0.05), MoveAction(2, 3))

        # Permanent close CANNOT be reopened to reactivate automation
        bus.close(clear_pending=True, permanent=True)
        self.assertFalse(bus.reopen())
        self.assertFalse(bus.publish(MoveAction(4, 5)))

    def test_clear_pending_preserve_releases(self):
        bus = ActionBus(maxsize=10)
        self.assertTrue(bus.publish(MoveAction(1, 1)))
        self.assertTrue(bus.publish(ClickAction(button="left")))
        self.assertTrue(bus.publish(MouseHoldAction(button="left", pressed=False)))
        self.assertTrue(bus.publish(TypeAction(text="drop me")))

        removed = bus.clear_pending(preserve_releases=True)
        self.assertEqual(removed, 3)
        self.assertEqual(bus.consume(timeout=0.05), MouseHoldAction(button="left", pressed=False))
        self.assertIsNone(bus.consume(timeout=0.01))


if __name__ == "__main__":
    unittest.main(verbosity=2)
