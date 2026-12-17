import threading
import time
import unittest
from unittest.mock import MagicMock

import numpy as np

from core.action_bus import ActionBus, MoveAction
from core.agent_engine import AgentEngine
from core.audio_engine import AudioEngine
from core.confirmation_gate import ConfirmationGate
from core.event_bus import EventBus
from core.events import AppShutdownEvent, AppStartupEvent, EmergencyStopEvent, ServiceErrorEvent
from core.os_controller import OSController
from core.service_manager import ServiceManager
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager
from core.tools import screen_tools
from core.tools._guard import reset_tools_cancellation, reset_tools_state_for_tests
from core.voice_router import VoiceRouter


class DummyService:
    def __init__(self, name: str, log: list, *, fail_on_start: bool = False, hang_on_stop: threading.Event | None = None):
        self.name = name
        self.log = log
        self.fail_on_start = fail_on_start
        self.hang_on_stop = hang_on_stop
        self.partial_resource_cleaned = False
        self.stop_calls = 0

    def start(self):
        self.log.append(("start", self.name))
        if self.fail_on_start:
            self.log.append(("partial_init", self.name))
            raise RuntimeError(f"{self.name} startup failed")

    def stop(self, timeout: float = 1.0):
        self.stop_calls += 1
        self.log.append(("stop", self.name))
        if self.fail_on_start:
            self.partial_resource_cleaned = True
        if self.hang_on_stop is not None:
            return self.hang_on_stop.wait(timeout=timeout)
        return True


class TestServiceLifecycle(unittest.TestCase):
    def setUp(self):
        reset_tools_state_for_tests()
        screen_tools.configure_screen_tools()

    def tearDown(self):
        reset_tools_state_for_tests()
        screen_tools.configure_screen_tools()

    def test_startup_shutdown_order_and_idempotency(self):
        eb = EventBus(maxsize=32)
        ab = ActionBus(maxsize=10)
        mgr = ServiceManager(event_bus=eb, action_bus=ab)

        log = []
        s1 = DummyService("first", log)
        s2 = DummyService("second", log)
        s3 = DummyService("third", log)
        mgr.register("first", s1)
        mgr.register("second", s2)
        mgr.register("third", s3)

        self.assertTrue(mgr.start_all(mode="normal"))
        r1 = mgr.shutdown(reason="normal")
        r2 = mgr.shutdown(reason="duplicate")
        r3 = mgr.emergency_stop(source="hotkey")

        self.assertTrue(r1.clean)
        self.assertEqual(r1.stopped_services, ["third", "second", "first"])
        self.assertEqual(r1, r2)
        self.assertEqual(s1.stop_calls, 1)
        self.assertEqual(s2.stop_calls, 1)
        self.assertEqual(s3.stop_calls, 1)
        self.assertTrue(ab.is_closed)
        self.assertFalse(ab.publish(MoveAction(1, 1)))
        self.assertIsNotNone(r3)

    def test_partial_startup_failure_cleans_up_failing_service_rolls_back_and_stops_event_bus(self):
        eb = EventBus(maxsize=32)
        ab = ActionBus(maxsize=10)
        mgr = ServiceManager(event_bus=eb, action_bus=ab)

        log = []
        s1 = DummyService("svc_a", log)
        s2 = DummyService("svc_b", log, fail_on_start=True)
        s3 = DummyService("svc_c", log)

        mgr.register("svc_a", s1)
        mgr.register("svc_b", s2)
        mgr.register("svc_c", s3)

        with self.assertRaises(RuntimeError):
            mgr.start_all()

        self.assertTrue(s2.partial_resource_cleaned)
        self.assertEqual(s1.stop_calls, 1)
        self.assertEqual(s3.stop_calls, 0)
        self.assertNotIn(("start", "svc_c"), log)
        self.assertIn(("stop", "svc_b"), log)
        self.assertIn(("stop", "svc_a"), log)
        # EventBus dispatcher must also be stopped on startup rollback
        self.assertIsNone(eb._worker_thread)

    def test_concurrent_startup_and_shutdown(self):
        eb = EventBus(maxsize=32)
        ab = ActionBus(maxsize=10)
        mgr = ServiceManager(event_bus=eb, action_bus=ab)

        log = []
        in_start_b = threading.Event()
        release_start_b = threading.Event()

        class BlockingService(DummyService):
            def start(self):
                super().start()
                in_start_b.set()
                release_start_b.wait(timeout=2.0)

        s1 = DummyService("svc_a", log)
        s2 = BlockingService("svc_b", log)
        s3 = DummyService("svc_c", log)

        mgr.register("svc_a", s1)
        mgr.register("svc_b", s2)
        mgr.register("svc_c", s3)

        start_results = []
        t_start = threading.Thread(target=lambda: start_results.append(mgr.start_all()))
        t_start.start()

        self.assertTrue(in_start_b.wait(timeout=1.0))

        shutdown_reports = []
        t_stop = threading.Thread(target=lambda: shutdown_reports.append(mgr.shutdown(reason="concurrent")))
        t_stop.start()

        release_start_b.set()
        t_start.join(timeout=2.0)
        t_stop.join(timeout=2.0)

        self.assertEqual(start_results, [False])
        self.assertEqual(len(shutdown_reports), 1)
        self.assertTrue(shutdown_reports[0].clean)
        self.assertEqual(s1.stop_calls, 1)
        self.assertEqual(s2.stop_calls, 1)
        self.assertEqual(s3.stop_calls, 0)

    def test_shutdown_timeout_and_cleanup_error_reported(self):
        eb = EventBus(maxsize=16)
        ab = ActionBus(maxsize=10)
        mgr = ServiceManager(event_bus=eb, action_bus=ab, total_shutdown_budget_sec=0.5)

        never_set = threading.Event()
        hung = DummyService("hung_worker", [], hang_on_stop=never_set)
        mgr.register("hung_worker", hung, stop_timeout_sec=0.1)

        self.assertTrue(mgr.start_all())
        report = mgr.shutdown(reason="timeout_test")
        self.assertFalse(report.clean)
        self.assertIn("hung_worker", report.timed_out_services)
        self.assertNotIn("hung_worker", report.stopped_services)

        eb2 = EventBus(maxsize=16)
        ab2 = ActionBus(maxsize=10)
        mgr2 = ServiceManager(event_bus=eb2, action_bus=ab2)

        class FailingStopService:
            def start(self):
                pass

            def stop(self, timeout: float = 1.0):
                raise RuntimeError("cleanup boom")

        mgr2.register("broken_svc", FailingStopService())
        self.assertTrue(mgr2.start_all())
        report2 = mgr2.shutdown(reason="cleanup_err_test")
        self.assertFalse(report2.clean)
        self.assertEqual(len(report2.errors), 1)
        self.assertEqual(report2.errors[0][0], "broken_svc")

    def test_audio_backward_compatibility_init_failure_and_stream_cancel_races(self):
        # 1. Backward compatibility: AudioEngine._running works like test_phase3_voice.py
        stream_mock = MagicMock()
        audio_compat = AudioEngine(
            voice_router=MagicMock(),
            model_factory=lambda *_a, **_kw: MagicMock(),
            stream_factory=lambda **_kw: stream_mock,
        )
        audio_compat.start()
        while not audio_compat.is_ready:
            threading.Event().wait(0.005)
        self.assertTrue(audio_compat._running.is_set())
        self.assertTrue(audio_compat.stop(timeout=1.5))
        self.assertFalse(audio_compat._running.is_set())

        # 2. Audio init failure reporting & single mic-off notification
        eb = EventBus(async_dispatch=False)
        errors = []
        eb.subscribe(ServiceErrorEvent, errors.append)
        mic_states = []

        def failing_model(*_a, **_kw):
            raise RuntimeError("whisper load boom")

        audio_fail = AudioEngine(
            voice_router=MagicMock(),
            on_mic_state=mic_states.append,
            event_bus=eb,
            model_factory=failing_model,
        )
        audio_fail.start()
        while audio_fail._running.is_set():
            threading.Event().wait(0.005)
        self.assertTrue(audio_fail.stop(timeout=1.5))
        self.assertIsNotNone(audio_fail.init_error)
        self.assertFalse(audio_fail.is_ready)
        self.assertEqual(len(errors), 1)
        self.assertEqual(mic_states.count("off"), 1)

        # 3. Stream construction racing with stop(): stream.start() must NOT be called; stream IS closed
        stream_factory_entered = threading.Event()
        allow_stream_return = threading.Event()
        raced_stream = MagicMock()
        raced_mic_states = []

        def slow_stream_factory(**_kw):
            stream_factory_entered.set()
            allow_stream_return.wait(timeout=2.0)
            return raced_stream

        audio_race = AudioEngine(
            voice_router=MagicMock(),
            on_mic_state=raced_mic_states.append,
            model_factory=lambda *_a, **_kw: MagicMock(),
            stream_factory=slow_stream_factory,
        )
        audio_race.start()
        self.assertTrue(stream_factory_entered.wait(timeout=1.0))

        t_stop = threading.Thread(target=lambda: audio_race.stop(timeout=1.5))
        t_stop.start()
        allow_stream_return.set()
        t_stop.join(timeout=2.0)

        raced_stream.start.assert_not_called()
        raced_stream.close.assert_called_once()
        self.assertEqual(raced_mic_states.count("off"), 1)

    def test_audio_init_completes_after_shutdown_requested_blocked_model_factory(self):
        # Restored separate blocked Whisper model_factory test (N05)
        model_entered = threading.Event()
        allow_model_return = threading.Event()
        stream_created = threading.Event()

        def fake_model_factory(*_args, **_kwargs):
            model_entered.set()
            allow_model_return.wait(timeout=2.0)
            return MagicMock()

        def fake_stream_factory(**_kwargs):
            stream_created.set()
            return MagicMock()

        mic_states = []
        audio = AudioEngine(
            voice_router=MagicMock(),
            on_mic_state=mic_states.append,
            model_factory=fake_model_factory,
            stream_factory=fake_stream_factory,
        )

        audio.start()
        self.assertTrue(model_entered.wait(timeout=1.0))

        stop_result = []
        t_stop = threading.Thread(target=lambda: stop_result.append(audio.stop(timeout=1.5)))
        t_stop.start()
        threading.Event().wait(0.05)
        allow_model_return.set()
        t_stop.join(timeout=2.0)

        self.assertEqual(stop_result, [True])
        self.assertFalse(stream_created.is_set())
        self.assertFalse(audio.is_ready)
        self.assertEqual(mic_states.count("off"), 1)
        self.assertEqual(mic_states[-1], "off")

    def test_audio_blocked_stream_start_and_close_bounded_shutdown_with_eventual_cleanup(self):
        # 1. Blocked stream.start() with bounded stop(timeout=0.2) + delayed completion eventual cleanup (N01)
        start_entered = threading.Event()
        allow_start_return = threading.Event()
        close_calls = []

        class BlockingStartStream:
            def start(self):
                start_entered.set()
                allow_start_return.wait(timeout=3.0)

            def stop(self):
                pass

            def close(self):
                close_calls.append(True)

        mic_states = []
        audio = AudioEngine(
            voice_router=MagicMock(),
            on_mic_state=mic_states.append,
            model_factory=lambda *_a, **_kw: MagicMock(),
            stream_factory=lambda **_kw: BlockingStartStream(),
        )
        audio.start()
        self.assertTrue(start_entered.wait(timeout=1.0))

        t0 = time.monotonic()
        ok = audio.stop(timeout=0.2)
        elapsed = time.monotonic() - t0
        self.assertFalse(ok)
        self.assertTrue(audio.worker_timed_out)
        self.assertLess(elapsed, 0.8)
        self.assertEqual(mic_states.count("off"), 1)

        # Late audio callback after shutdown must NOT admit frames
        q_before = audio._audio_queue.qsize()
        audio._audio_callback(np.zeros((10, 1), dtype=np.float32), 10, None, None)
        self.assertEqual(audio._audio_queue.qsize(), q_before)

        # Unblock stream.start() -> _listen_loop performs eventual single cleanup without double close
        allow_start_return.set()
        if audio._worker_thread is not None:
            audio._worker_thread.join(timeout=1.5)
        self.assertEqual(len(close_calls), 1)
        self.assertEqual(mic_states.count("off"), 1)

        # 2. Blocked stream.stop() / close() respects stop(timeout=0.2)
        close_entered = threading.Event()
        allow_close_return = threading.Event()

        class BlockingCloseStream:
            def start(self):
                pass

            def stop(self):
                close_entered.set()
                allow_close_return.wait(timeout=3.0)

            def close(self):
                pass

        audio2 = AudioEngine(
            voice_router=MagicMock(),
            model_factory=lambda *_a, **_kw: MagicMock(),
            stream_factory=lambda **_kw: BlockingCloseStream(),
        )
        audio2.start()
        while not audio2.is_ready:
            threading.Event().wait(0.005)

        t1 = time.monotonic()
        ok2 = audio2.stop(timeout=0.2)
        elapsed2 = time.monotonic() - t1
        self.assertTrue(close_entered.is_set())
        self.assertFalse(ok2)
        self.assertTrue(audio2.worker_timed_out)
        self.assertIn("stream_close_timeout", audio2.last_cleanup_errors)
        self.assertLess(elapsed2, 0.8)
        allow_close_return.set()
        if audio2._worker_thread is not None:
            audio2._worker_thread.join(timeout=1.5)

    def test_service_manager_startup_vs_emergency_stop_race_and_single_lifecycle(self):
        eb = EventBus(maxsize=32)
        ab = ActionBus(maxsize=10)
        mgr = ServiceManager(event_bus=eb, action_bus=ab)

        in_svc1 = threading.Event()
        release_svc1 = threading.Event()

        class SlowStartService:
            def __init__(self):
                self.stop_calls = 0
                self.resource_active = False

            def start(self):
                in_svc1.set()
                release_svc1.wait(timeout=2.0)
                self.resource_active = True

            def stop(self, timeout: float = 1.0):
                self.stop_calls += 1
                self.resource_active = False
                return True

        slow_svc = SlowStartService()
        mgr.register("slow", slow_svc)
        start_res = []
        t_start = threading.Thread(target=lambda: start_res.append(mgr.start_all()))
        t_start.start()
        self.assertTrue(in_svc1.wait(timeout=1.0))

        estop_report = mgr.emergency_stop(source="hotkey")
        # Startup is still blocked past wait_deadline -> report MUST be non-clean and identify "slow"
        self.assertFalse(estop_report.clean)
        self.assertIn("slow", estop_report.timed_out_services)
        self.assertTrue(mgr.has_pending_cleanup)
        self.assertEqual(slow_svc.stop_calls, 0)

        release_svc1.set()
        t_start.join(timeout=2.0)
        final_report = mgr.wait_for_late_cleanup(timeout=2.0)

        self.assertEqual(start_res, [False])
        self.assertFalse(slow_svc.resource_active)
        self.assertEqual(slow_svc.stop_calls, 1)
        self.assertFalse(mgr.has_pending_cleanup)
        self.assertIsNotNone(final_report)
        self.assertTrue(final_report.clean)
        self.assertIn("slow", final_report.stopped_services)
        self.assertFalse(estop_report.clean)  # Earlier returned snapshot stays immutable
        self.assertFalse(reset_tools_cancellation())
        self.assertFalse(mgr.start_all())
        self.assertFalse(ab.reopen())

    def test_blocked_startup_bounded_shutdown_late_resource_cleanup_and_late_failure(self):
        # Case 1: Blocked startup exceeds deadline; resource created AFTER r1 is released once; no extra starts
        eb1 = EventBus(maxsize=32)
        ab1 = ActionBus(maxsize=10)
        mgr1 = ServiceManager(event_bus=eb1, action_bus=ab1, total_shutdown_budget_sec=0.5)

        class StatefulResourceService:
            def __init__(self, name: str):
                self.name = name
                self.start_calls = 0
                self.stop_calls = 0
                self.resource_active = False
                self.entered = threading.Event()
                self.release = threading.Event()

            def start(self):
                self.start_calls += 1
                self.entered.set()
                if not self.release.is_set():
                    self.release.wait(timeout=3.0)
                self.resource_active = True

            def stop(self, timeout: float = 1.0):
                self.stop_calls += 1
                self.resource_active = False
                return True

        svc_a = StatefulResourceService("svc_a")
        svc_a.release.set()
        svc_b = StatefulResourceService("svc_b")
        svc_c = StatefulResourceService("svc_c")
        mgr1.register("svc_a", svc_a)
        mgr1.register("svc_b", svc_b)
        mgr1.register("svc_c", svc_c)

        start_results = []
        t_start = threading.Thread(target=lambda: start_results.append(mgr1.start_all()))
        t_start.start()
        self.assertTrue(svc_b.entered.wait(timeout=1.0))

        t0 = time.monotonic()
        r1 = mgr1.shutdown(reason="window_close")
        elapsed = time.monotonic() - t0

        self.assertLess(elapsed, 0.7)
        self.assertFalse(r1.clean)
        self.assertIn("svc_b", r1.timed_out_services)
        self.assertEqual(r1.stopped_services, ["svc_a"])
        self.assertFalse(svc_a.resource_active)
        self.assertEqual(svc_a.stop_calls, 1)
        self.assertEqual(svc_b.stop_calls, 0)
        self.assertTrue(mgr1.has_pending_cleanup)

        # Repeated shutdown while late startup is still blocked MUST also return clean=False
        r2 = mgr1.shutdown(reason="repeat")
        self.assertFalse(r2.clean)
        self.assertIn("svc_b", r2.timed_out_services)

        # Now svc_b creates its resource after r1/r2 returned and finishes start()
        svc_b.release.set()
        t_start.join(timeout=2.0)
        final1 = mgr1.wait_for_late_cleanup(timeout=2.0)

        self.assertEqual(start_results, [False])
        self.assertFalse(svc_b.resource_active)
        self.assertEqual(svc_b.stop_calls, 1)
        self.assertEqual(svc_c.start_calls, 0)
        self.assertEqual(svc_c.stop_calls, 0)
        self.assertFalse(mgr1.has_pending_cleanup)
        self.assertTrue(final1.clean)
        self.assertEqual(final1.stopped_services, ["svc_a", "svc_b"])
        self.assertEqual(final1.timed_out_services, [])
        self.assertFalse(r1.clean)  # Historical snapshot preserved
        self.assertTrue(mgr1.shutdown(reason="after_late").clean)

        # Case 2: Blocked startup raises AFTER creating a partial resource post-shutdown
        eb2 = EventBus(maxsize=32)
        ab2 = ActionBus(maxsize=10)
        mgr2 = ServiceManager(event_bus=eb2, action_bus=ab2, total_shutdown_budget_sec=0.5)

        class PartialRaiseService:
            def __init__(self):
                self.entered = threading.Event()
                self.release = threading.Event()
                self.partial_resource_active = False
                self.stop_calls = 0

            def start(self):
                self.entered.set()
                self.release.wait(timeout=3.0)
                self.partial_resource_active = True
                raise RuntimeError("late partial init failure")

            def stop(self, timeout: float = 1.0):
                self.stop_calls += 1
                self.partial_resource_active = False
                return True

        svc_ok = StatefulResourceService("svc_ok")
        svc_ok.release.set()
        svc_fail = PartialRaiseService()
        svc_never = StatefulResourceService("svc_never")
        mgr2.register("svc_ok", svc_ok)
        mgr2.register("svc_fail", svc_fail)
        mgr2.register("svc_never", svc_never)

        caught_exc = []

        def run_start2():
            try:
                mgr2.start_all()
            except Exception as exc:
                caught_exc.append(exc)

        t_s2 = threading.Thread(target=run_start2)
        t_s2.start()
        self.assertTrue(svc_fail.entered.wait(timeout=1.0))

        r_fail_1 = mgr2.shutdown(reason="normal")
        self.assertFalse(r_fail_1.clean)
        self.assertIn("svc_fail", r_fail_1.timed_out_services)
        self.assertFalse(svc_ok.resource_active)

        # Unblock svc_fail -> allocates partial resource then raises -> cleaned up once
        svc_fail.release.set()
        t_s2.join(timeout=2.0)
        final2 = mgr2.wait_for_late_cleanup(timeout=2.0)

        self.assertEqual(len(caught_exc), 1)
        self.assertFalse(svc_fail.partial_resource_active)
        self.assertEqual(svc_fail.stop_calls, 1)
        self.assertEqual(svc_never.start_calls, 0)
        self.assertFalse(mgr2.has_pending_cleanup)
        self.assertTrue(final2.clean)

        # Case 3: Concurrent normal shutdown and emergency stop while startup is blocked
        eb3 = EventBus(maxsize=32)
        ab3 = ActionBus(maxsize=10)
        mgr3 = ServiceManager(event_bus=eb3, action_bus=ab3, total_shutdown_budget_sec=0.5)
        svc_slow = StatefulResourceService("svc_slow")
        mgr3.register("svc_slow", svc_slow)

        t_s3 = threading.Thread(target=mgr3.start_all)
        t_s3.start()
        self.assertTrue(svc_slow.entered.wait(timeout=1.0))

        barrier = threading.Barrier(2)
        concurrent_reports = []
        rep_lock = threading.Lock()

        def do_normal():
            barrier.wait()
            rep = mgr3.shutdown(reason="window_close")
            with rep_lock:
                concurrent_reports.append(rep)

        def do_estop():
            barrier.wait()
            rep = mgr3.emergency_stop(source="hotkey")
            with rep_lock:
                concurrent_reports.append(rep)

        tn = threading.Thread(target=do_normal)
        te = threading.Thread(target=do_estop)
        tn.start()
        te.start()
        tn.join(timeout=2.0)
        te.join(timeout=2.0)

        self.assertEqual(len(concurrent_reports), 2)
        for rep in concurrent_reports:
            self.assertFalse(rep.clean)
            self.assertEqual(rep.reason, "emergency_stop")

        svc_slow.release.set()
        t_s3.join(timeout=2.0)
        final3 = mgr3.wait_for_late_cleanup(timeout=2.0)
        self.assertFalse(svc_slow.resource_active)
        self.assertEqual(svc_slow.stop_calls, 1)
        self.assertTrue(final3.clean)
        self.assertEqual(final3.reason, "emergency_stop")

    def test_repeated_concurrent_emergency_stop_calls_and_hotkey_routing(self):
        from tests.step4.test_os_controller import FakeHotkeyListener, StatefulFakeKeyboard, StatefulFakeMouse

        eb = EventBus(maxsize=32)
        ab = ActionBus(maxsize=10)
        hud_close_calls = threading.Event()
        estop_events = []
        eb.subscribe(EmergencyStopEvent, estop_events.append)

        mgr = ServiceManager(
            event_bus=eb,
            action_bus=ab,
            on_emergency_shutdown=hud_close_calls.set,
        )

        gate = ConfirmationGate(timeout_sec=5.0)
        agent = AgentEngine(api_key="dummy")
        created_listeners = []

        def make_hotkey(mapping):
            hl = FakeHotkeyListener(mapping)
            created_listeners.append(hl)
            return hl

        ctrl = OSController(
            ab,
            on_emergency_stop=lambda: mgr.request_emergency_stop_from_hotkey(source="hotkey"),
            mouse_controller=StatefulFakeMouse(),
            keyboard_controller=StatefulFakeKeyboard(),
            hotkey_factory=make_hotkey,
            event_bus=eb,
            emit_emergency_event=False,
        )
        dummy_vision = DummyService("vision", [])
        mgr.register("confirm_gate", gate, start_fn=lambda: None, stop_fn=lambda _t: gate.cancel())
        mgr.register("agent", agent, start_fn=lambda: None, stop_fn=lambda _t: agent.cancel())
        mgr.register("controller", ctrl, stop_timeout_sec=1.5)
        mgr.register("vision", dummy_vision, stop_timeout_sec=1.0)

        self.assertTrue(mgr.start_all())

        # Invoke hotkey callback on simulated hotkey thread
        def fire_hotkey():
            created_listeners[0].ident = threading.get_ident()
            created_listeners[0].mapping["<ctrl>+<shift>+q"]()

        t_hk = threading.Thread(target=fire_hotkey)
        t_hk.start()
        t_hk.join(timeout=1.5)
        self.assertFalse(t_hk.is_alive())
        self.assertTrue(hud_close_calls.is_set())

        # Immediate synchronous cancellations must already be active even before HUD close polls!
        self.assertTrue(gate.is_permanently_cancelled)
        self.assertTrue(agent.is_cancelled)
        self.assertTrue(ab.is_closed)

        # Simultaneous repeated emergency_stop and window_close shutdown calls
        barrier = threading.Barrier(4)
        reports = []
        r_lock = threading.Lock()

        def call_estop():
            barrier.wait()
            rep = mgr.emergency_stop(source="hotkey")
            with r_lock:
                reports.append(rep)

        def call_window_close():
            barrier.wait()
            rep = mgr.shutdown(reason="window_close")
            with r_lock:
                reports.append(rep)

        threads = [
            threading.Thread(target=call_estop),
            threading.Thread(target=call_estop),
            threading.Thread(target=call_window_close),
            threading.Thread(target=call_window_close),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=2.0)

        self.assertEqual(len(reports), 4)
        for rep in reports:
            self.assertTrue(rep.clean)
            self.assertEqual(rep.reason, "emergency_stop")
        self.assertEqual(dummy_vision.stop_calls, 1)
        self.assertTrue(created_listeners[0].stopped)
        mgr.request_emergency_stop_from_hotkey(source="hotkey")
        # Exactly ONE logical EmergencyStopEvent published across hotkey + concurrent emergency_stop calls!
        self.assertEqual(len(estop_events), 1)

    def test_emergency_shutdown_succeeds_while_event_bus_saturated(self):
        eb = EventBus(maxsize=1, async_dispatch=True)
        self.assertTrue(eb.publish(AppStartupEvent(mode="normal")))

        ab = ActionBus(maxsize=5)
        ab.publish(MoveAction(10, 20))

        gate = ConfirmationGate(timeout_sec=5.0)
        gate_result = []
        gate_waiting = threading.Event()

        def run_gate():
            gate_waiting.set()
            gate_result.append(gate.ask("Confirm?"))

        t_gate = threading.Thread(target=run_gate)
        t_gate.start()
        self.assertTrue(gate_waiting.wait(timeout=1.0))

        mgr = ServiceManager(event_bus=eb, action_bus=ab)
        mgr.register("confirm_gate", gate, start_fn=lambda: None, stop_fn=lambda _t: gate.cancel())

        report = mgr.emergency_stop(source="hotkey")
        t_gate.join(timeout=1.5)

        self.assertTrue(ab.is_closed)
        self.assertEqual(gate_result, [False])
        self.assertTrue(mgr.is_emergency_stopped)
        self.assertEqual(report.reason, "emergency_stop")

    def test_late_gemini_response_after_cancellation_does_not_dispatch(self):
        bus = ActionBus(maxsize=10)
        state_mgr = StateManager(AppState.ACTIVE_CONTROL)
        settings = MagicMock(spec=SettingsManager)
        settings.get_command.return_value = "MAKDI"
        settings.get_assistant_name.return_value = "MAKDI"

        call_entered = threading.Event()
        allow_gemini_return = threading.Event()

        fake_client = MagicMock()

        def slow_generate_content(**_kwargs):
            call_entered.set()
            allow_gemini_return.wait(timeout=2.0)
            resp = MagicMock()
            resp.text = "Late reply that must not be spoken."
            return resp

        fake_client.models.generate_content.side_effect = slow_generate_content

        agent = AgentEngine(api_key="dummy-key")
        agent._client = fake_client

        replies = []
        tts = MagicMock()
        tts.is_speaking = False
        router = VoiceRouter(
            bus,
            state_mgr,
            settings,
            agent_engine=agent,
            tts_engine=tts,
            on_reply=replies.append,
        )

        router.handle_transcript("MAKDI open notepad")
        self.assertTrue(call_entered.wait(timeout=1.0))

        t_stop = threading.Thread(target=router.stop, kwargs={"timeout": 1.5})
        t_stop.start()
        allow_gemini_return.set()
        t_stop.join(timeout=2.0)

        self.assertEqual(replies, [])
        tts.speak.assert_not_called()

    def test_screen_tools_cancellation_guard_before_capture(self):
        cancelled_flag = threading.Event()
        cancelled_flag.set()

        fake_settings = MagicMock()
        fake_settings.get_autofill_profile.return_value = {"manual_submit_only": True}

        screen_tools.configure_screen_tools(
            settings=fake_settings,
            is_cancelled=cancelled_flag.is_set,
        )
        res = screen_tools.fill_screen_form()
        self.assertEqual(res["status"], "cancelled")


if __name__ == "__main__":
    unittest.main(verbosity=2)
