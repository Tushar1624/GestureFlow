import threading
import unittest
from unittest.mock import MagicMock, patch

from core.action_bus import ActionBus
from core.event_bus import EventBus
from core.events import MicStateChangedEvent, StateChangedEvent
from core.gesture_mapper import GestureMapper
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager
from core.tools import screen_tools
from core.tools._guard import reset_tools_state_for_tests
from core.tts_engine import TTSEngine
from core.vision_engine import VisionEngine
import ui.hud_app as hud_app_mod
from ui.hud_app import BoundedUIQueue, CaptureHideRequest, GestureFlowHUD


class TestQueuesAndPolling(unittest.TestCase):
    def setUp(self):
        reset_tools_state_for_tests()
        screen_tools.configure_screen_tools()

    def tearDown(self):
        reset_tools_state_for_tests()
        screen_tools.configure_screen_tools()

    def test_ui_queue_coalescing_and_critical_preservation(self):
        q = BoundedUIQueue(maxsize=3)
        self.assertTrue(q.put("mic_state", "loading"))
        self.assertTrue(q.put("mic_state", "listening"))
        self.assertTrue(q.put("user_speech", ("hel", False)))
        self.assertTrue(q.put("user_speech", ("hello", False)))
        self.assertTrue(q.put("assistant_reply", ("Done", 3000)))

        self.assertTrue(q.put("user_speech", ("final text", True)))
        self.assertEqual(q.metrics().queue_depth, 3)

        drained = []
        while True:
            item = q.get_nowait()
            if item is None:
                break
            drained.append(item)

        self.assertEqual(
            drained,
            [
                ("user_speech", ("hello", False)),
                ("assistant_reply", ("Done", 3000)),
                ("user_speech", ("final text", True)),
            ],
        )

    def test_hud_critical_queue_saturation(self):
        q = BoundedUIQueue(maxsize=64)
        reqs = [CaptureHideRequest() for _ in range(64)]
        for r in reqs:
            self.assertTrue(q.put("hide_capture", r))

        extra = CaptureHideRequest()
        self.assertFalse(q.put("hide_capture", extra))
        self.assertTrue(extra.done.is_set())
        self.assertFalse(extra.succeeded)
        self.assertEqual(q.metrics().rejected, 1)

        # Even at 64/64 critical saturation, put("close") sets close_requested and close() releases all 64 waiters
        q.put("close", None)
        self.assertTrue(q.consume_close_requested())
        q.close()
        for r in reqs:
            self.assertTrue(r.done.is_set())
            self.assertFalse(r.succeeded)

    def test_hud_capture_failure_prevents_screenshot_acquisition(self):
        # F11 regression test: hide_for_capture failure must abort before mss.mss() / Gemini
        restore_calls = []
        fake_settings = MagicMock()
        fake_settings.get_autofill_profile.return_value = {"manual_submit_only": True}
        screen_tools.configure_screen_tools(
            settings=fake_settings,
            hide_hud=lambda: False,
            restore_hud=lambda: restore_calls.append(True),
        )
        with patch("core.tools.screen_tools.mss.mss") as mss_mock, \
             patch("core.tools.screen_tools.analyze_screen_form") as analyze_mock:
            res = screen_tools.fill_screen_form()
            self.assertEqual(res["status"], "capture_failed")
            mss_mock.assert_not_called()
            analyze_mock.assert_not_called()
            self.assertEqual(restore_calls, [])

    def test_hud_capture_timeout_prevents_stale_hide_and_shutdown_releases_waiters(self):
        q = BoundedUIQueue(maxsize=10)
        req = CaptureHideRequest()
        self.assertTrue(q.put("hide_capture", req))

        self.assertTrue(req.cancel_if_pending())
        action, payload = q.get_nowait()
        self.assertEqual(action, "hide_capture")
        self.assertFalse(payload.try_begin_execute())
        self.assertFalse(payload.succeeded)

        q2 = BoundedUIQueue(maxsize=10)
        waiter_req = CaptureHideRequest()
        self.assertTrue(q2.put("hide_capture", waiter_req))

        waiter_done = []
        t = threading.Thread(
            target=lambda: waiter_done.append((waiter_req.done.wait(timeout=1.5), waiter_req.succeeded))
        )
        t.start()
        q2.close()
        t.join(timeout=1.5)

        self.assertEqual(waiter_done, [(True, False)])
        late_req = CaptureHideRequest()
        self.assertFalse(q2.put("hide_capture", late_req))
        self.assertTrue(late_req.done.is_set())
        self.assertFalse(late_req.succeeded)

    def test_tts_init_failure_releases_waiters_and_cleans_up_com(self):
        init_entered = threading.Event()
        allow_init_fail = threading.Event()

        def failing_speaker_factory():
            init_entered.set()
            allow_init_fail.wait(timeout=2.0)
            raise RuntimeError("sapi init failed")

        with patch("core.tts_engine.ctypes.windll.ole32.CoInitialize") as co_init, \
             patch("core.tts_engine.ctypes.windll.ole32.CoUninitialize") as co_uninit:
            tts = TTSEngine(
                voice_mode="offline_fast",
                maxsize=4,
                start_on_init=False,
                speaker_factory=failing_speaker_factory,
            )
            tts.start()
            self.assertTrue(init_entered.wait(timeout=1.0))

            # Enqueue a blocking caller WHILE speaker initialization is paused
            queued_status = []
            t_q = threading.Thread(
                target=lambda: queued_status.append(tts.speak_detailed("queued during init", block=True, timeout=2.0))
            )
            t_q.start()
            while tts.metrics().queue_depth == 0:
                threading.Event().wait(0.005)

            allow_init_fail.set()
            t_q.join(timeout=1.5)
            self.assertEqual(queued_status, ["error"])
            self.assertIsNotNone(tts.init_error)
            self.assertEqual(tts.speak_detailed("hello", block=True, timeout=1.0), "error")
            self.assertTrue(tts.stop(timeout=1.0))
            co_init.assert_called_once_with(None)
            co_uninit.assert_called_once()

    def test_tts_cancellation_before_fallback_playback(self):
        spoken = []

        class RecordingSpeaker:
            def __init__(self):
                self.Voice = None

            def GetVoices(self):
                v = MagicMock()
                v.Count = 0
                return v

            def Speak(self, text, _flags=0):
                spoken.append(text)

            def WaitUntilDone(self, _ms):
                return True

        tts = TTSEngine(
            voice_mode="neural_male",
            maxsize=4,
            start_on_init=False,
            speaker_factory=lambda: (RecordingSpeaker(), True, None, None),
        )
        tts.start()

        synth_entered = threading.Event()
        release_synth = threading.Event()

        # Call real tts.stop() from another thread during blocked synthesis (no private flag mutation)
        async def blocking_synth(_text, _voice):
            synth_entered.set()
            while not release_synth.is_set():
                await __import__("asyncio").sleep(0.01)
            raise RuntimeError("aborted during synth")

        tts._synthesize_edge_mp3 = blocking_synth  # type: ignore[method-assign]
        res_holder = []
        t_speak = threading.Thread(
            target=lambda: res_holder.append(tts.speak_detailed("fallback test", block=True, timeout=2.0))
        )
        t_speak.start()
        self.assertTrue(synth_entered.wait(timeout=1.0))

        t_stop = threading.Thread(target=lambda: stop_results.append(tts.stop(timeout=1.5)))
        stop_results: list[bool] = []
        t_stop.start()
        # Give stop() a moment to enter stopping state while synth is blocked, then unblock synth
        threading.Event().wait(0.05)
        release_synth.set()
        t_stop.join(timeout=2.0)
        t_speak.join(timeout=1.5)
        self.assertEqual(stop_results, [True])
        self.assertEqual(res_holder, ["cancelled"])
        self.assertEqual(spoken, [])

    def test_tts_queue_rejection_and_shutdown_release_blocked_callers(self):
        speech_started = threading.Event()
        allow_speech_finish = threading.Event()

        class BlockingSpeaker:
            def __init__(self):
                self.Voice = None

            def GetVoices(self):
                v = MagicMock()
                v.Count = 0
                return v

            def Speak(self, _text, _flags=0):
                speech_started.set()

            def WaitUntilDone(self, _ms):
                return allow_speech_finish.wait(timeout=2.0)

        tts = TTSEngine(
            voice_mode="offline_fast",
            maxsize=1,
            start_on_init=False,
            speaker_factory=lambda: (BlockingSpeaker(), True, None, None),
        )
        tts.start()

        first_status = []
        t1 = threading.Thread(target=lambda: first_status.append(tts.speak_detailed("first", block=True, timeout=2.0)))
        t1.start()
        self.assertTrue(speech_started.wait(timeout=1.0))

        second_status = []
        t2 = threading.Thread(target=lambda: second_status.append(tts.speak_detailed("second", block=True, timeout=2.0)))
        t2.start()

        while tts.metrics().queue_depth < 1:
            threading.Event().wait(0.005)

        third_status = tts.speak_detailed("third", block=True, timeout=2.0)
        self.assertEqual(third_status, "rejected")

        allow_speech_finish.set()
        self.assertTrue(tts.stop(timeout=2.0))
        t1.join(timeout=1.5)
        t2.join(timeout=1.5)

        self.assertEqual(second_status, ["cancelled"])
        self.assertEqual(len(first_status), 1)
        self.assertIn(first_status[0], ("cancelled", "interrupted", "completed"))

    def test_vision_standby_condition_wait_wakes_on_state_change_and_stop(self):
        bus = ActionBus(maxsize=10)
        state_mgr = StateManager(AppState.STANDBY)
        mapper = GestureMapper(bus, {}, screen_size=(1920, 1080))
        vision = VisionEngine(mapper, state_mgr)

        vision._running.set()
        vision._unsubscribe_state = state_mgr.subscribe(vision._on_state_changed)

        wait_returned = []
        wait_started = threading.Event()

        def run_wait():
            wait_started.set()
            wait_returned.append(vision._wait_while_standby())

        t = threading.Thread(target=run_wait)
        t.start()
        self.assertTrue(wait_started.wait(timeout=1.0))

        self.assertTrue(t.is_alive())
        state_mgr.set_state(AppState.ACTIVE_CONTROL)
        t.join(timeout=1.0)
        self.assertFalse(t.is_alive())
        self.assertEqual(wait_returned, [True])

        state_mgr.set_state(AppState.STANDBY)
        wait_returned_2 = []
        t2 = threading.Thread(target=lambda: wait_returned_2.append(vision._wait_while_standby()))
        t2.start()
        vision.stop(timeout=1.0)
        t2.join(timeout=1.0)
        self.assertFalse(t2.is_alive())
        self.assertEqual(wait_returned_2, [False])

    def test_hud_hide_restore_ordering_no_duplicate_subs_and_close_releases_waiters(self):
        fake_root = MagicMock()
        fake_root.winfo_x.return_value = 20
        fake_root.winfo_y.return_value = 20
        fake_root.winfo_screenwidth.return_value = 1920
        fake_root.winfo_screenheight.return_value = 1080

        orig_ctk = hud_app_mod.ctk
        fake_ctk = MagicMock()
        fake_ctk.CTk.return_value = fake_root
        hud_app_mod.ctk = fake_ctk
        try:
            eb = EventBus(async_dispatch=False)
            state_mgr = StateManager(AppState.STANDBY, event_bus=eb)
            settings = MagicMock(spec=SettingsManager)
            settings.get_command.return_value = "wake on"
            settings.get_assistant_name.return_value = "MAKDI"

            hud = GestureFlowHUD(state_mgr, settings, event_bus=eb)
            self.assertEqual(hud.get_screen_size(), (1920, 1080))

            # No duplicate StateChangedEvent + StateManager subscription when event_bus is provided
            before_enq = hud._ui_queue.metrics().enqueued
            state_mgr.set_state(AppState.ACTIVE_CONTROL)
            self.assertEqual(hud._ui_queue.metrics().enqueued - before_enq, 1)

            # Drain refresh first
            hud._poll_ui_queue()

            res = []
            t = threading.Thread(target=lambda: res.append(hud.hide_for_capture(timeout=1.0)))
            t.start()
            while hud._ui_queue.metrics().queue_depth == 0:
                threading.Event().wait(0.005)
            hud._poll_ui_queue()
            t.join(timeout=1.0)
            self.assertEqual(res, [True])
            fake_root.withdraw.assert_called_once()

            hud.restore_after_capture()
            hud._poll_ui_queue()
            fake_root.deiconify.assert_called_once()

            res2 = []
            t2 = threading.Thread(target=lambda: res2.append(hud.hide_for_capture(timeout=1.5)))
            t2.start()
            while hud._ui_queue.metrics().queue_depth == 0:
                threading.Event().wait(0.005)
            hud._handle_close()
            t2.join(timeout=1.0)
            self.assertEqual(res2, [False])
        finally:
            hud_app_mod.ctk = orig_ctk


if __name__ == "__main__":
    unittest.main(verbosity=2)
