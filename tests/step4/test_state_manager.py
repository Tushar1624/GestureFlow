import threading
import unittest

from core.event_bus import EventBus
from core.events import StateChangedEvent
from core.state_manager import AppState, StateManager


class TestStateManager(unittest.TestCase):
    def test_preserved_states_and_no_duplicate_notification(self):
        self.assertEqual(
            {s.value for s in AppState},
            {"TUTORIAL", "STANDBY", "ACTIVE_CONTROL", "ACTIVE_DICTATION"},
        )
        mgr = StateManager(AppState.STANDBY)
        seen = []
        mgr.subscribe(lambda o, n: seen.append((o, n)))

        self.assertFalse(mgr.set_state(AppState.STANDBY))
        self.assertTrue(mgr.set_state(AppState.ACTIVE_CONTROL))
        self.assertFalse(mgr.set_state(AppState.ACTIVE_CONTROL))
        self.assertEqual(seen, [(AppState.STANDBY, AppState.ACTIVE_CONTROL)])

    def test_unsubscribe_and_exception_isolation(self):
        mgr = StateManager(AppState.STANDBY)
        seen = []

        def bad_listener(_old, _new):
            raise RuntimeError("boom")

        unsub_bad = mgr.subscribe(bad_listener)
        mgr.subscribe(lambda o, n: seen.append((o, n)))

        self.assertTrue(mgr.set_state(AppState.ACTIVE_CONTROL))
        self.assertEqual(seen, [(AppState.STANDBY, AppState.ACTIVE_CONTROL)])
        self.assertEqual(mgr.metrics().listener_errors, 1)

        self.assertTrue(unsub_bad())
        self.assertFalse(mgr.unsubscribe(bad_listener))
        self.assertTrue(mgr.set_state(AppState.ACTIVE_DICTATION))
        self.assertEqual(
            seen,
            [
                (AppState.STANDBY, AppState.ACTIVE_CONTROL),
                (AppState.ACTIVE_CONTROL, AppState.ACTIVE_DICTATION),
            ],
        )

    def test_reentrant_transition_does_not_interrupt_pending_listener_and_preserves_order(self):
        eb = EventBus(maxsize=32, async_dispatch=False)
        mgr = StateManager(AppState.STANDBY, event_bus=eb)

        events_from_eb = []
        eb.subscribe(StateChangedEvent, lambda ev: events_from_eb.append((ev.old_state, ev.new_state)))

        log_a = []
        log_b = []

        def listener_a(old, new):
            log_a.append((old, new))
            if new == AppState.ACTIVE_CONTROL:
                self.assertEqual(mgr.state, AppState.ACTIVE_CONTROL)
                mgr.set_state(AppState.ACTIVE_DICTATION)

        def listener_b(old, new):
            log_b.append((old, new))

        mgr.subscribe(listener_a)
        mgr.subscribe(listener_b)
        mgr.set_state(AppState.ACTIVE_CONTROL)

        expected = [
            (AppState.STANDBY, AppState.ACTIVE_CONTROL),
            (AppState.ACTIVE_CONTROL, AppState.ACTIVE_DICTATION),
        ]
        self.assertEqual(log_a, expected)
        self.assertEqual(log_b, expected)
        self.assertEqual(events_from_eb, expected)
        self.assertEqual(log_a[-1][1], mgr.state)

    def test_concurrent_state_transitions_preserve_committed_notification_order(self):
        mgr = StateManager(AppState.STANDBY)
        listener_1_log = []
        listener_2_log = []

        gate_started = threading.Event()
        allow_continue = threading.Event()

        def listener_1(old, new):
            listener_1_log.append((old, new))
            if new == AppState.ACTIVE_CONTROL:
                gate_started.set()
                allow_continue.wait(timeout=2.0)

        def listener_2(old, new):
            listener_2_log.append((old, new))

        mgr.subscribe(listener_1)
        mgr.subscribe(listener_2)

        t1 = threading.Thread(target=mgr.set_state, args=(AppState.ACTIVE_CONTROL,))
        t1.start()
        self.assertTrue(gate_started.wait(timeout=1.0))

        barrier = threading.Barrier(2)

        def run_t2():
            barrier.wait()
            mgr.set_state(AppState.ACTIVE_DICTATION)

        def run_t3():
            barrier.wait()
            mgr.set_state(AppState.TUTORIAL)

        t2 = threading.Thread(target=run_t2)
        t3 = threading.Thread(target=run_t3)
        t2.start()
        t3.start()
        t2.join(timeout=1.0)
        t3.join(timeout=1.0)

        allow_continue.set()
        t1.join(timeout=1.0)
        self.assertTrue(mgr.wait_idle(timeout=1.0))

        self.assertEqual(listener_1_log, listener_2_log)
        self.assertEqual(listener_1_log[0], (AppState.STANDBY, AppState.ACTIVE_CONTROL))
        for prev, nxt in zip(listener_1_log, listener_1_log[1:]):
            self.assertEqual(prev[1], nxt[0])
        self.assertEqual(listener_1_log[-1][1], mgr.state)

    def test_capacity_exhaustion_rejects_before_commit_and_keeps_observers_consistent(self):
        # F05 regression test: when pending capacity is full, reject new transition rather than
        # committing state and silently dropping notifications!
        rejected = []
        mgr = StateManager(
            AppState.STANDBY,
            max_pending_transitions=2,
            on_transition_rejected=lambda cur, target, r: rejected.append((cur, target, r)),
        )
        observed = []
        in_cb = threading.Event()
        release_cb = threading.Event()

        def slow_cb(old, new):
            observed.append((old, new))
            if new == AppState.ACTIVE_CONTROL:
                in_cb.set()
                release_cb.wait(timeout=2.0)

        mgr.subscribe(slow_cb)
        t1 = threading.Thread(target=mgr.set_state, args=(AppState.ACTIVE_CONTROL,))
        t1.start()
        self.assertTrue(in_cb.wait(timeout=1.0))

        # Pending capacity is 2: these two transitions queue cleanly
        self.assertTrue(mgr.set_state(AppState.ACTIVE_DICTATION))
        self.assertTrue(mgr.set_state(AppState.TUTORIAL))
        # 3rd queued transition exceeds capacity -> MUST be rejected before commit!
        self.assertFalse(mgr.set_state(AppState.STANDBY))
        self.assertEqual(mgr.state, AppState.TUTORIAL)
        self.assertEqual(len(rejected), 1)

        release_cb.set()
        t1.join(timeout=1.5)
        self.assertTrue(mgr.wait_idle(timeout=1.0))

        self.assertEqual(len(observed), 3)
        self.assertEqual(observed[-1][1], mgr.state)
        self.assertEqual(mgr.metrics().rejected_transitions, 1)

    def test_pathological_reentrant_transitions_stop_at_drain_limit_consistently(self):
        mgr = StateManager(AppState.STANDBY, max_pending_transitions=16, max_drain_iterations=10)
        observed = []

        def ping_pong(old, new):
            observed.append((old, new))
            if new == AppState.ACTIVE_CONTROL:
                mgr.set_state(AppState.ACTIVE_DICTATION)
            elif new == AppState.ACTIVE_DICTATION:
                mgr.set_state(AppState.ACTIVE_CONTROL)

        mgr.subscribe(ping_pong)
        mgr.set_state(AppState.ACTIVE_CONTROL)

        self.assertEqual(len(observed), 10)
        self.assertEqual(observed[-1][1], mgr.state)
        self.assertGreater(mgr.metrics().rejected_transitions, 0)

    def test_transition_if_cas_and_wait_idle_timeout(self):
        mgr = StateManager(AppState.STANDBY)
        self.assertFalse(mgr.transition_if(AppState.ACTIVE_CONTROL, AppState.ACTIVE_DICTATION))
        self.assertEqual(mgr.state, AppState.STANDBY)
        self.assertTrue(mgr.transition_if(AppState.STANDBY, AppState.ACTIVE_CONTROL))
        self.assertEqual(mgr.state, AppState.ACTIVE_CONTROL)

        entered = threading.Event()
        release = threading.Event()

        def blocking_listener(_old, _new):
            entered.set()
            release.wait(timeout=2.0)

        mgr.subscribe(blocking_listener)
        t = threading.Thread(target=mgr.set_state, args=(AppState.ACTIVE_DICTATION,))
        t.start()
        self.assertTrue(entered.wait(timeout=1.0))

        self.assertFalse(mgr.wait_idle(timeout=0.05))
        release.set()
        t.join(timeout=1.5)
        self.assertTrue(mgr.wait_idle(timeout=1.0))


if __name__ == "__main__":
    unittest.main(verbosity=2)
