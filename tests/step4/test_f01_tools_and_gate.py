import subprocess
import sys
import threading
import unittest
from unittest.mock import MagicMock, patch

from google.genai import types
from google.genai._automatic_function_calling_util import parse_function_declaration_json_schema

from core.agent_engine import AgentEngine
from core.confirmation_gate import ConfirmationGate
from core.tools import (
    ALL_TOOLS,
    reset_tools_cancellation,
    set_confirmation_gate,
    set_tools_cancellation_checker,
    trigger_tools_cancellation,
)
from core.tools._guard import reset_tools_state_for_tests
from core.tools import screen_tools, system_tools, web_tools


class TestToolsAndConfirmationGate(unittest.TestCase):
    def setUp(self):
        reset_tools_state_for_tests()
        set_confirmation_gate(None)
        screen_tools.configure_screen_tools()

    def tearDown(self):
        reset_tools_state_for_tests()
        set_confirmation_gate(None)
        screen_tools.configure_screen_tools()

    def test_guarded_tools_preserve_afc_schema_and_block_delayed_afc_calls(self):
        agent = AgentEngine(api_key="dummy-key")
        for orig, guarded in zip(ALL_TOOLS, agent._guarded_tools):
            decl_orig = parse_function_declaration_json_schema(orig, None)
            decl_guarded = parse_function_declaration_json_schema(guarded, None)
            self.assertEqual(decl_orig.name, decl_guarded.name)
            self.assertEqual(decl_orig.description, decl_guarded.description)
            self.assertEqual(decl_orig.parameters_json_schema, decl_guarded.parameters_json_schema)

        fake_client = MagicMock()
        entered = threading.Event()
        release_http = threading.Event()

        def fake_generate_content(**kwargs):
            config = kwargs["config"]
            self.assertIsNotNone(config.http_options)
            self.assertEqual(config.http_options.timeout, 20000)
            tools_map = {fn.__name__: fn for fn in config.tools}
            entered.set()
            release_http.wait(timeout=2.0)
            tool_res = tools_map["open_app"]("notepad")
            resp = MagicMock()
            resp.text = f"tool_status={tool_res['status']}"
            return resp

        fake_client.models.generate_content.side_effect = fake_generate_content
        agent._client = fake_client

        with patch("core.tools.system_tools.subprocess.Popen") as popen_mock:
            result_holder = []
            t = threading.Thread(target=lambda: result_holder.append(agent.run_command("open notepad")))
            t.start()
            self.assertTrue(entered.wait(timeout=1.0))

            agent.cancel()
            release_http.set()
            t.join(timeout=2.0)

            popen_mock.assert_not_called()
            self.assertEqual(result_holder, ["Request cancelled."])

    def test_permanent_cancellation_checker_isolation_and_multiple_agent_instances(self):
        # 1. Multiple AgentEngine instances are isolated on per-instance cancel
        agent_a = AgentEngine(api_key="key-a")
        agent_b = AgentEngine(api_key="key-b")
        agent_a.cancel(permanent=False)
        self.assertTrue(agent_a.is_cancelled)
        self.assertFalse(agent_b.is_cancelled)
        self.assertTrue(agent_a.reset_cancellation())
        self.assertFalse(agent_a.is_cancelled)

        # 2. Permanent cancel on agent_a cannot be reset
        agent_a.cancel(permanent=True)
        self.assertFalse(agent_a.reset_cancellation())
        self.assertTrue(agent_a.is_cancelled)
        self.assertFalse(agent_b.is_cancelled)

        # 3. Active cancellation checker cannot be overwritten or removed via None
        self.assertTrue(set_tools_cancellation_checker(lambda: False))
        self.assertFalse(set_tools_cancellation_checker(lambda: False))
        self.assertFalse(set_tools_cancellation_checker(None))

        # 4. Checker raising exception fails closed
        reset_tools_state_for_tests()
        self.assertTrue(set_tools_cancellation_checker(lambda: (_ for _ in ()).throw(RuntimeError("bad checker"))))
        self.assertEqual(system_tools.open_app("notepad")["status"], "cancelled")
        self.assertFalse(reset_tools_cancellation())

        # 5. Permanent trigger_tools_cancellation() blocks reset_tools_cancellation(), agent_b reset, and new checkers
        reset_tools_state_for_tests()
        agent_b.cancel(permanent=False)
        trigger_tools_cancellation()
        self.assertFalse(reset_tools_cancellation())
        self.assertFalse(agent_b.reset_cancellation())
        self.assertFalse(set_tools_cancellation_checker(lambda: False))

    def test_direct_system_and_web_tools_respect_cancellation_before_and_after_confirm(self):
        trigger_tools_cancellation()
        with patch("core.tools.system_tools.subprocess.Popen") as popen_mock, \
             patch("core.tools.web_tools.webbrowser.open") as web_mock:
            self.assertEqual(system_tools.open_app("notepad")["status"], "cancelled")
            self.assertEqual(system_tools.power_action("lock")["status"], "cancelled")
            self.assertEqual(web_tools.open_url("https://example.com")["status"], "cancelled")
            self.assertEqual(web_tools.search_google("test")["status"], "cancelled")
            self.assertEqual(web_tools.open_youtube("test")["status"], "cancelled")
            popen_mock.assert_not_called()
            web_mock.assert_not_called()

        reset_tools_state_for_tests()
        fake_gate = MagicMock()

        def approve_then_cancel(_q):
            trigger_tools_cancellation()
            return True

        fake_gate.ask.side_effect = approve_then_cancel
        set_confirmation_gate(fake_gate)

        with patch("core.tools.system_tools.subprocess.Popen") as popen_mock:
            res = system_tools.power_action("lock")
            self.assertEqual(res["status"], "cancelled")
            popen_mock.assert_not_called()

    def test_http_worker_bounded_capacity_sdk_timeout_cancel_and_subprocess_exit(self):
        # 1. Verify HttpOptions(timeout=...) ms config + strict single-worker capacity across repeated calls
        hung_call_started = threading.Event()
        release_hung_call = threading.Event()
        seen_timeouts = []
        call_count = 0

        def hung_generate(**kwargs):
            nonlocal call_count
            call_count += 1
            cfg = kwargs["config"]
            seen_timeouts.append(cfg.http_options.timeout if cfg.http_options else None)
            hung_call_started.set()
            release_hung_call.wait(timeout=5.0)
            resp = MagicMock()
            resp.parsed = screen_tools.FormPlan(actions=[], has_more_below=False)
            return resp

        fake_client = MagicMock()
        fake_client.models.generate_content.side_effect = hung_generate

        try:
            with self.assertRaises(screen_tools.VisionAPIUnavailableError):
                screen_tools.analyze_screen_form(
                    b"png", {}, client=fake_client, max_retries=1, timeout_sec=0.25
                )
            self.assertTrue(hung_call_started.is_set())
            self.assertEqual(seen_timeouts, [250])
            self.assertEqual(screen_tools.get_outstanding_vision_workers(), 1)

            # Second call while first hung worker is still blocked MUST reject immediately as busy
            with self.assertRaises(screen_tools.VisionWorkerBusyError):
                screen_tools.analyze_screen_form(
                    b"png", {}, client=fake_client, max_retries=2, timeout_sec=0.25
                )
            self.assertEqual(call_count, 1)
            self.assertEqual(screen_tools.get_outstanding_vision_workers(), 1)
        finally:
            release_hung_call.set()

        # Capacity becomes available ONLY after actual worker completion
        deadline = threading.Event()
        for _ in range(100):
            if screen_tools.get_outstanding_vision_workers() == 0:
                break
            deadline.wait(0.01)
        self.assertEqual(screen_tools.get_outstanding_vision_workers(), 0)

        plan = screen_tools.analyze_screen_form(
            b"png", {}, client=fake_client, max_retries=1, timeout_sec=0.5
        )
        self.assertFalse(plan.has_more_below)

        # 2. Cancellation during wait suppresses late response and prevents additional retries
        cancel_entered = threading.Event()
        release_cancel_call = threading.Event()
        retry_calls = 0

        def cancellable_generate(**_kwargs):
            nonlocal retry_calls
            retry_calls += 1
            cancel_entered.set()
            release_cancel_call.wait(timeout=3.0)
            resp = MagicMock()
            resp.parsed = screen_tools.FormPlan(actions=[], has_more_below=False)
            return resp

        fake_client2 = MagicMock()
        fake_client2.models.generate_content.side_effect = cancellable_generate
        t_cancel = threading.Thread(
            target=lambda: (cancel_entered.wait(timeout=1.0), trigger_tools_cancellation())
        )
        t_cancel.start()
        try:
            with self.assertRaises(screen_tools.OperationCancelledError):
                screen_tools.analyze_screen_form(
                    b"png", {}, client=fake_client2, max_retries=3, timeout_sec=1.5
                )
            self.assertEqual(retry_calls, 1)
        finally:
            release_cancel_call.set()
            t_cancel.join(timeout=1.0)
            for _ in range(100):
                if screen_tools.get_outstanding_vision_workers() == 0:
                    break
                deadline.wait(0.01)

        # 3. Subprocess shutdown with mocked stalled HTTP socket does not hang at atexit
        script = (
            "import threading, time\n"
            "from unittest.mock import MagicMock\n"
            "from core.tools import screen_tools\n"
            "ev = threading.Event()\n"
            "c = MagicMock()\n"
            "c.models.generate_content.side_effect = lambda **kw: ev.wait(60)\n"
            "t0 = time.monotonic()\n"
            "try:\n"
            "    screen_tools.analyze_screen_form(b'png', {}, client=c, max_retries=1, timeout_sec=0.05)\n"
            "except screen_tools.VisionAPIUnavailableError:\n"
            "    pass\n"
            "print(f'EXIT_ELAPSED={time.monotonic() - t0:.3f}')\n"
        )
        proc = subprocess.run([sys.executable, "-c", script], timeout=30.0, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("EXIT_ELAPSED=", proc.stdout)
        elapsed_val = float(proc.stdout.strip().split("EXIT_ELAPSED=")[-1].splitlines()[0])
        self.assertLess(elapsed_val, 3.0)

    def test_http_worker_admission_rollback_on_thread_constructor_and_start_failures(self):
        fake_client = MagicMock()
        ok_resp = MagicMock()
        ok_resp.parsed = screen_tools.FormPlan(actions=[], has_more_below=False)
        fake_client.models.generate_content.return_value = ok_resp

        # 1. Thread constructor raises before startup -> semaphore & counter rolled back cleanly
        with patch.object(
            screen_tools.threading,
            "Thread",
            side_effect=RuntimeError("thread ctor boom"),
        ):
            with self.assertRaisesRegex(RuntimeError, "thread ctor boom"):
                screen_tools.analyze_screen_form(b"png", {}, client=fake_client, max_retries=1)

        self.assertEqual(screen_tools.get_outstanding_vision_workers(), 0)
        plan1 = screen_tools.analyze_screen_form(b"png", {}, client=fake_client, max_retries=1)
        self.assertFalse(plan1.has_more_below)
        self.assertEqual(screen_tools.get_outstanding_vision_workers(), 0)

        # 2. Repeated Thread.start() failures do not leak capacity or make counters negative
        real_thread_cls = threading.Thread

        def broken_start_thread(*args, **kwargs):
            t = real_thread_cls(*args, **kwargs)
            t.start = MagicMock(side_effect=RuntimeError("thread start failed"))
            return t

        with patch.object(screen_tools.threading, "Thread", side_effect=broken_start_thread):
            for _ in range(3):
                with self.assertRaisesRegex(RuntimeError, "thread start failed"):
                    screen_tools.analyze_screen_form(b"png", {}, client=fake_client, max_retries=1)
                self.assertEqual(screen_tools.get_outstanding_vision_workers(), 0)

        # Semaphore capacity (1) must remain available and normal completion releases exactly once
        plan2 = screen_tools.analyze_screen_form(b"png", {}, client=fake_client, max_retries=1)
        self.assertFalse(plan2.has_more_below)
        self.assertEqual(screen_tools.get_outstanding_vision_workers(), 0)
        self.assertTrue(screen_tools._vision_worker_sem.acquire(blocking=False))
        screen_tools._vision_worker_sem.release()

        # 3. Concurrent admission under Barrier allows only 1 worker at a time
        entered = threading.Event()
        release = threading.Event()

        def slow_generate(**_kwargs):
            entered.set()
            release.wait(timeout=2.0)
            return ok_resp

        concurrent_client = MagicMock()
        concurrent_client.models.generate_content.side_effect = slow_generate
        barrier = threading.Barrier(2)
        outcomes = []
        out_lock = threading.Lock()

        def invoke_concurrent():
            barrier.wait()
            try:
                p = screen_tools.analyze_screen_form(b"png", {}, client=concurrent_client, max_retries=1, timeout_sec=1.5)
                with out_lock:
                    outcomes.append(("ok", p))
            except screen_tools.VisionWorkerBusyError:
                with out_lock:
                    outcomes.append(("busy", None))

        t1 = threading.Thread(target=invoke_concurrent)
        t2 = threading.Thread(target=invoke_concurrent)
        t1.start()
        t2.start()
        self.assertTrue(entered.wait(timeout=1.5))
        release.set()
        t1.join(timeout=2.0)
        t2.join(timeout=2.0)

        self.assertEqual(sorted(k for k, _ in outcomes), ["busy", "ok"])
        self.assertEqual(screen_tools.get_outstanding_vision_workers(), 0)

    def test_screen_tools_cancellation_boundaries_for_actions_submit_next_scroll(self):
        # Submit gate rechecks cancellation AFTER confirmation approval before clicking Submit
        fake_gate = MagicMock()

        def approve_and_cancel(_q):
            trigger_tools_cancellation()
            return True

        fake_gate.ask.side_effect = approve_and_cancel
        screen_tools.configure_screen_tools(confirm_gate=fake_gate)
        with patch("core.tools.screen_tools.pyautogui.click") as click_mock:
            res = screen_tools._handle_submit_gate([0, 0, 100, 100], 1000, 1000, 1, 1, False)
            self.assertEqual(res["status"], "submit_cancelled")
            click_mock.assert_not_called()

        # _execute_action cancellation guard
        reset_tools_state_for_tests()
        act = screen_tools.FormAction(
            field_label="Name",
            already_answered=False,
            field_kind="profile_text",
            value="Test",
            click_point=[500, 500],
        )
        trigger_tools_cancellation()
        with patch("core.tools.screen_tools.pyautogui.click") as click_mock:
            with self.assertRaises(screen_tools.OperationCancelledError):
                screen_tools._execute_action(act, 1000, 1000)
            click_mock.assert_not_called()

        # Next button boundary inside fill_screen_form
        reset_tools_state_for_tests()
        fake_settings = MagicMock()
        fake_settings.get_autofill_profile.return_value = {"manual_submit_only": True}
        screen_tools.configure_screen_tools(settings=fake_settings)
        plan_next = screen_tools.FormPlan(
            actions=[],
            next_button_box=[100, 100, 200, 200],
            submit_button_box=None,
            has_more_below=False,
        )
        with patch("core.tools.screen_tools.capture_screen_clean", return_value=(b"png", MagicMock(), 1000, 1000)), \
             patch("core.tools.screen_tools.analyze_screen_form", return_value=plan_next), \
             patch("core.tools.screen_tools.pyautogui.click") as click_mock, \
             patch("core.tools.screen_tools._speak", side_effect=lambda txt: trigger_tools_cancellation() if "next page" in txt.lower() else None):
            res_next = screen_tools.fill_screen_form()
            self.assertEqual(res_next["status"], "cancelled")
            click_mock.assert_not_called()

        # Scroll boundary inside fill_screen_form
        reset_tools_state_for_tests()
        plan_scroll = screen_tools.FormPlan(
            actions=[],
            next_button_box=None,
            submit_button_box=None,
            has_more_below=True,
        )

        def cancel_on_analyze(*_args, **_kwargs):
            trigger_tools_cancellation()
            return plan_scroll

        with patch("core.tools.screen_tools.capture_screen_clean", return_value=(b"png", MagicMock(), 1000, 1000)), \
             patch("core.tools.screen_tools.analyze_screen_form", side_effect=cancel_on_analyze), \
             patch("core.tools.screen_tools.pyautogui.scroll") as scroll_mock:
            res_scroll = screen_tools.fill_screen_form()
            self.assertEqual(res_scroll["status"], "cancelled")
            scroll_mock.assert_not_called()

    def test_confirmation_gate_cancel_during_tts_speak_and_barrier_race(self):
        # 1. Permanent cancel before ask() fails closed and stays closed on subsequent ask()
        tts = MagicMock()
        gate = ConfirmationGate(tts_engine=tts, timeout_sec=1.0)
        gate.cancel()
        self.assertTrue(gate.is_permanently_cancelled)
        self.assertFalse(gate.ask("Confirm delete?"))
        self.assertFalse(gate.ask("Confirm again?"))
        tts.speak.assert_not_called()

        # 2. Cancel while tts_engine.speak() is blocked -> listening window never opens, returns False
        speak_entered = threading.Event()
        release_speak = threading.Event()

        class BlockingTTS:
            def speak(self, _text, block=True):
                speak_entered.set()
                release_speak.wait(timeout=2.0)

            def interrupt(self):
                release_speak.set()

        gate_tts = ConfirmationGate(tts_engine=BlockingTTS(), timeout_sec=2.0)
        res_tts = []
        t_ask = threading.Thread(target=lambda: res_tts.append(gate_tts.ask("Proceed?")))
        t_ask.start()
        self.assertTrue(speak_entered.wait(timeout=1.0))

        gate_tts.cancel()
        t_ask.join(timeout=1.5)
        self.assertEqual(res_tts, [False])
        self.assertFalse(gate_tts.is_waiting)

        # 3. Barrier-synchronized cancel() vs resolve_from_transcript("yes")
        for _ in range(5):
            gate_b = ConfirmationGate(tts_engine=None, timeout_sec=2.0)
            ask_out = []
            t_b = threading.Thread(target=lambda: ask_out.append(gate_b.ask("Confirm?")))
            t_b.start()
            while not gate_b.is_waiting:
                threading.Event().wait(0.002)

            barrier = threading.Barrier(2)
            resolve_results = []

            def do_cancel():
                barrier.wait()
                gate_b.cancel()

            def do_yes():
                barrier.wait()
                resolve_results.append(gate_b.resolve_from_transcript("yes"))

            tc = threading.Thread(target=do_cancel)
            ty = threading.Thread(target=do_yes)
            tc.start()
            ty.start()
            tc.join(timeout=1.0)
            ty.join(timeout=1.0)
            t_b.join(timeout=1.0)

            # Once cancelled, gate remains permanently cancelled and late confirmation cannot authorize future ask()
            self.assertTrue(gate_b.is_permanently_cancelled)
            self.assertFalse(gate_b.resolve_from_transcript("yes"))
            self.assertFalse(gate_b.ask("After shutdown?"))

        # 4. Per-request cancel_current() cancels active request without permanent shutdown
        gate3 = ConfirmationGate(tts_engine=None, timeout_sec=2.0)
        res3 = []
        t3 = threading.Thread(target=lambda: res3.append(gate3.ask("Confirm 1?")))
        t3.start()
        while not gate3.is_waiting:
            threading.Event().wait(0.005)
        gate3.cancel_current()
        t3.join(timeout=1.5)
        self.assertEqual(res3, [False])
        self.assertFalse(gate3.is_permanently_cancelled)


if __name__ == "__main__":
    unittest.main(verbosity=2)
