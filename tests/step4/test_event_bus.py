import threading
import unittest

from core.event_bus import EventBus
from core.events import (
    AppEvent,
    AppShutdownEvent,
    AppStartupEvent,
    EmergencyStopEvent,
    MicStateChangedEvent,
    QueueOverloadEvent,
    ServiceErrorEvent,
    ServiceStartedEvent,
    StateChangedEvent,
)
from core.state_manager import AppState


class TestEventBus(unittest.TestCase):
    def test_typed_subscribe_unsubscribe_and_base_event(self):
        bus = EventBus(maxsize=32, async_dispatch=True)
        bus.start()
        try:
            startup_events = []
            all_events = []
            unsub = bus.subscribe(AppStartupEvent, startup_events.append)
            bus.subscribe(AppEvent, all_events.append)

            self.assertTrue(bus.publish(AppStartupEvent(mode="normal")))
            self.assertTrue(bus.publish(ServiceStartedEvent(service_name="vision")))
            self.assertTrue(bus.flush(timeout=1.0))

            self.assertEqual(len(startup_events), 1)
            self.assertEqual(len(all_events), 2)

            self.assertTrue(unsub())
            self.assertFalse(unsub())
            self.assertTrue(bus.publish(AppStartupEvent(mode="tutorial")))
            self.assertTrue(bus.flush(timeout=1.0))
            self.assertEqual(len(startup_events), 1)
            self.assertEqual(len(all_events), 3)
        finally:
            self.assertTrue(bus.stop(timeout=1.0))

    def test_listener_exception_isolation(self):
        bus = EventBus(maxsize=32, async_dispatch=True)
        bus.start()
        try:
            delivered = []

            def bad_handler(_ev):
                raise RuntimeError("listener boom")

            bus.subscribe(ServiceStartedEvent, bad_handler)
            bus.subscribe(ServiceStartedEvent, delivered.append)

            self.assertTrue(bus.publish(ServiceStartedEvent(service_name="tts")))
            self.assertTrue(bus.flush(timeout=1.0))

            self.assertEqual(len(delivered), 1)
            self.assertEqual(bus.metrics().listener_errors, 1)
        finally:
            self.assertTrue(bus.stop(timeout=1.0))

    def test_reentrant_flush_with_multiple_subscribers_preserves_fifo_order(self):
        # F04 regression test: sub1 calls flush() after publishing ServiceStartedEvent;
        # sub2 MUST receive AppStartupEvent BEFORE either receives ServiceStartedEvent.
        bus = EventBus(maxsize=32, async_dispatch=True)
        bus.start()
        try:
            order = []
            flush_result = []

            def sub1(ev: AppEvent):
                order.append(("sub1", type(ev).__name__))
                if isinstance(ev, AppStartupEvent):
                    bus.publish(ServiceStartedEvent(service_name="controller"))
                    flush_result.append(bus.flush(timeout=0.5))

            def sub2(ev: AppEvent):
                order.append(("sub2", type(ev).__name__))

            bus.subscribe(AppEvent, sub1)
            bus.subscribe(AppEvent, sub2)

            bus.publish(AppStartupEvent(mode="normal"))
            self.assertTrue(bus.flush(timeout=1.0))

            self.assertEqual(flush_result, [False])
            self.assertEqual(
                order,
                [
                    ("sub1", "AppStartupEvent"),
                    ("sub2", "AppStartupEvent"),
                    ("sub1", "ServiceStartedEvent"),
                    ("sub2", "ServiceStartedEvent"),
                ],
            )
        finally:
            self.assertTrue(bus.stop(timeout=1.0))

    def test_synchronous_event_bus_flush_accuracy(self):
        bus = EventBus(maxsize=32, async_dispatch=False)
        order = []
        reentrant_flush = []

        def sub1(ev: AppEvent):
            order.append(("sub1", type(ev).__name__))
            if isinstance(ev, AppStartupEvent):
                bus.publish(ServiceStartedEvent(service_name="vision"))
                reentrant_flush.append(bus.flush(timeout=0.2))

        def sub2(ev: AppEvent):
            order.append(("sub2", type(ev).__name__))

        bus.subscribe(AppEvent, sub1)
        bus.subscribe(AppEvent, sub2)
        bus.publish(AppStartupEvent(mode="normal"))

        self.assertEqual(reentrant_flush, [False])
        self.assertTrue(bus.flush(timeout=0.5))
        self.assertEqual(
            order,
            [
                ("sub1", "AppStartupEvent"),
                ("sub2", "AppStartupEvent"),
                ("sub1", "ServiceStartedEvent"),
                ("sub2", "ServiceStartedEvent"),
            ],
        )

    def test_flush_timeout_and_non_draining_shutdown(self):
        bus = EventBus(maxsize=16, async_dispatch=True)
        in_handler = threading.Event()
        release_handler = threading.Event()
        seen = []

        def slow_handler(ev):
            seen.append(ev)
            in_handler.set()
            release_handler.wait(timeout=2.0)

        bus.subscribe(AppStartupEvent, slow_handler)
        bus.subscribe(ServiceStartedEvent, seen.append)
        bus.start()

        bus.publish(AppStartupEvent(mode="normal"))
        self.assertTrue(in_handler.wait(timeout=1.0))
        bus.publish(ServiceStartedEvent(service_name="queued_item"))

        # Flush must time out while handler is blocked
        self.assertFalse(bus.flush(timeout=0.05))

        # Non-draining shutdown discards remaining queued ServiceStartedEvent
        release_handler.set()
        self.assertTrue(bus.stop(timeout=1.0, drain=False))
        self.assertEqual(len(seen), 1)
        self.assertIsInstance(seen[0], AppStartupEvent)

    def test_replaceable_event_coalescing_and_critical_saturation(self):
        overloads = []
        bus = EventBus(
            maxsize=2,
            async_dispatch=True,
            on_overload=lambda ev, reason: overloads.append((ev, reason)),
        )

        r1 = bus.publish_detailed(StateChangedEvent(old_state=AppState.STANDBY, new_state=AppState.ACTIVE_CONTROL))
        r2 = bus.publish_detailed(ServiceStartedEvent(service_name="vision"))
        self.assertTrue(r1.accepted)
        self.assertTrue(r2.accepted)

        r3 = bus.publish_detailed(EmergencyStopEvent(source="hotkey"))
        self.assertFalse(r3.accepted)
        self.assertEqual(r3.rejected_reason, "queue_full_critical_saturated")
        self.assertEqual(bus.metrics().queue_depth, 2)
        self.assertEqual(len(overloads), 1)
        self.assertEqual(bus.metrics().published, 2)

        received = []
        bus.subscribe(AppEvent, received.append)
        bus.start()
        try:
            self.assertTrue(bus.flush(timeout=1.0))
            self.assertEqual(len(received), 2)
            self.assertIsInstance(received[0], StateChangedEvent)
            self.assertIsInstance(received[1], ServiceStartedEvent)
        finally:
            self.assertTrue(bus.stop(timeout=1.0))

    def test_reentrant_overload_event_prevention(self):
        overload_calls = []

        def recursive_overload_hook(ev, reason):
            overload_calls.append(reason)
            if len(overload_calls) == 1:
                bus.publish(QueueOverloadEvent(queue_name="event_bus", policy="reject", dropped_count=1))

        bus = EventBus(maxsize=1, async_dispatch=True, on_overload=recursive_overload_hook)
        self.assertTrue(bus.publish(AppShutdownEvent(reason="normal")))
        res = bus.publish_detailed(ServiceErrorEvent(service_name="x", error_type="E", message="m"))
        self.assertFalse(res.accepted)
        self.assertEqual(len(overload_calls), 2)

    def test_mic_state_coalescing_and_critical_eviction_of_replaceable(self):
        bus = EventBus(maxsize=2, async_dispatch=True)
        self.assertTrue(bus.publish(MicStateChangedEvent(state="loading")))
        self.assertTrue(bus.publish(MicStateChangedEvent(state="listening")))
        self.assertTrue(bus.publish(MicStateChangedEvent(state="speaking")))
        self.assertEqual(bus.metrics().queue_depth, 1)

        self.assertTrue(bus.publish(ServiceStartedEvent(service_name="audio")))
        self.assertEqual(bus.metrics().queue_depth, 2)

        res = bus.publish_detailed(AppShutdownEvent(reason="normal"))
        self.assertTrue(res.accepted)
        self.assertTrue(res.evicted_coalescible)

        seen = []
        bus.subscribe(AppEvent, seen.append)
        bus.start()
        try:
            self.assertTrue(bus.flush(timeout=1.0))
            self.assertEqual([type(e) for e in seen], [ServiceStartedEvent, AppShutdownEvent])
        finally:
            self.assertTrue(bus.stop(timeout=1.0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
