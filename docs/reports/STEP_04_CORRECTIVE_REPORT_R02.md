# GestureFlow — Phase 1, Step 4 Corrective Implementation Report (Round 2)

**Date:** 2026-12-16  
**Branch / Base Commit:** `main` at `a1752e7` (Phase 0 / Step 3 closed; Step 4 uncommitted)  
**Scope:** Resolution of independent re-review findings `N01–N05` (completing `F08` and `F10`) while preserving the 9 previously verified fixes (`F01–F07`, `F09`, `F11`).  
**Corrective Verdict:** Ready for independent re-review (Windows manual validation still pending before formal Step 4 closure).

---

## 1. Executive Summary

Following the independent re-review report (`docs/reports/STEP_04_INDEPENDENT_REREVIEW_REPORT.md`), all **5 new/residual findings (`N01–N05`)** have been resolved without rewriting the Step 4 architecture, adding dependencies, or introducing Step 5+ features:

- **`N01` (High, `F08` completion):** `AudioEngine` no longer blocks `stop(timeout=...)` on `_stream_op_lock` across stalled hardware calls (`stream.start()`, `stream.stop()`, or `stream.close()`). `_close_stream_bounded()` acquires `_stream_op_lock` with a bounded timeout and runs driver close on a single tracked daemon `AudioStreamClose` thread, while `_listen_loop()` performs eventual cleanup if a delayed `stream.start()` unblocks later.
- **`N02` (Medium):** Application-lifetime cancellation is monotonic once shutdown begins. `ServiceManager` enforces a single lifecycle and no longer calls `reset_tools_cancellation()` in `start_all()`; `core/tools/_guard.py` prevents silent overwrite or `None` removal of active cancellation checkers; `AgentEngine.reset_cancellation()` refuses reset after permanent or global shutdown; `ActionBus.close(permanent=True)` prevents `reopen()` after permanent shutdown.
- **`N03` (Medium):** Verified against `google-genai==3.6.1` (`_api_client.py:389-391`) that `types.HttpOptions.timeout` is in **milliseconds**. Configured `http_options=types.HttpOptions(timeout=...)` in both `AgentEngine.run_command()` and `screen_tools.analyze_screen_form()`. Replaced non-daemon `ThreadPoolExecutor` instances in `analyze_screen_form()` with a `BoundedSemaphore(1)`-gated `daemon=True` worker (`VisionWorkerBusyError` when occupied; capacity released only on actual socket completion).
- **`N04` (Low, `F10` completion):** Protected `OSController.trigger_emergency_stop()` with `_emergency_lock`, wired `emit_emergency_event=False` on `OSController` in `main.py`, and consolidated emergency-stop activation in `ServiceManager._activate_emergency_stop()` so exactly **one** logical `EmergencyStopEvent` and **one** shutdown worker are produced per lifecycle.
- **`N05` (Low):** Added deterministic regression tests covering every missing scenario identified by the reviewer (`tests/step4/` expanded from 53 to **61 tests**), verified `LEFTOVER_THREADS []`, verified AFC `t_tools` schemas for all 11 tools, and passed 3 consecutive runs of the full Step 4 unit suite.

---

## 2. N01–N05 Resolution Table

| ID | Priority | Finding | Resolution | Status |
|---|---|---|---|---|
| **N01** | High | `AudioEngine` held `_stream_op_lock` across `stream.start()`, blocking `stop()` indefinitely if hardware stalled | Bounded `_close_stream_bounded(timeout=...)` with timed `_stream_op_lock` acquire + single tracked daemon `AudioStreamClose` thread; post-`start()` cleanup in `_listen_loop()` `finally:`; late callback shutdown guard | **FIXED** |
| **N02** | Medium | `ServiceManager.start_all()` reset global cancellation outside lock; `set_tools_cancellation_checker` allowed overwrite/clear; `AgentEngine.reset_cancellation()` unconditional | Removed `reset_tools_cancellation()` from `ServiceManager.start_all()`; monotonic permanent cancellation in `_guard.py`, `AgentEngine`, `ActionBus(permanent=True)`, and single-lifecycle `ServiceManager`; dedicated `reset_tools_state_for_tests()` for tests only | **FIXED** |
| **N03** | Medium | `analyze_screen_form()` used non-daemon `ThreadPoolExecutor` workers without `HttpOptions.timeout` | Configured `types.HttpOptions(timeout=ms)` (verified ms unit in `google-genai==3.6.1`) in `screen_tools` and `AgentEngine`; replaced `ThreadPoolExecutor` in `analyze_screen_form()` with `BoundedSemaphore(1)` + `daemon=True` worker + `VisionWorkerBusyError` | **FIXED** |
| **N04** | Low | Non-atomic `_emergency_triggered` check-set in `OSController` and duplicate `EmergencyStopEvent` on hotkey stop | Added `_emergency_lock` in `OSController`, `emit_emergency_event=False` in `main.py`, and atomic `_activate_emergency_stop()` in `ServiceManager` ensuring 1 event and 1 shutdown worker | **FIXED** |
| **N05** | Low | Missing regression tests (`AudioEngine` blocked start/close + restored `model_factory`, `transition_if()`, `wait_idle()`, `clear_pending(preserve_releases=True)`, `reopen()`, failsafe between epoch & `press()`, `ConfirmationGate` speak-cancel & barrier race, TTS queued init failure & real `stop()`, 64-item HUD critical saturation, HTTP worker capacity/subprocess) | Added all requested deterministic tests in `tests/step4/` (53 → 61 tests, all passing across 3 consecutive runs, 0 leftover threads) | **FIXED** |

---

## 3. F08 and F10 Updated Status

- **F08 (`AudioEngine` stream lifecycle races):** Now **FIXED**. Previously `PARTIALLY FIXED` due to `N01`; now `stream.start()`, `stream.stop()`, and `stream.close()` are bounded under `stop(timeout=...)`, never execute `start()` and `close()` concurrently on the same stream, prevent double close and duplicate `"off"` notifications, track `_partial_thread`, reject late callbacks, and perform eventual cleanup when a stalled `stream.start()` unblocks.
- **F10 (Emergency-stop coordination):** Now **FIXED**. Previously `PARTIALLY FIXED` due to `N04`; now `_emergency_triggered` is protected under `_emergency_lock` and `ServiceManager` is the single authoritative owner publishing exactly one `EmergencyStopEvent` and spawning at most one shutdown worker while preserving `reason="emergency_stop"`.

---

## 4. Preservation of Nine Previously Verified Fixes

All 9 fixes verified in the prior re-review (`F01–F07`, `F09`, `F11`) and `R01–R09`, `V01–V10`, `RR01–RR10` remain preserved and verified by the 61-test suite:
- `F01` (Gemini AFC tool guards & `screen_tools` boundaries), `F02` (`ConfirmationGate`), `F03` (delayed `OSController` cleanup), `F04` (`EventBus.flush` FIFO order), `F05` (`StateManager` reject-before-commit), `F06` (`AudioEngine._running` compat), `F07` (`TTSEngine` init/COM cleanup & fallback cancellation), `F09` (`ActionBus` press-generation epochs), `F11` (`screen_tools` capture abort, HUD subscription deduplication, `hud.get_screen_size()`).

---

## 5. Exact Source Paths and Line Numbers

- **`core/audio_engine.py`:** `L60-L82` (`_stream_op_lock`, `_stream_starting`, `_close_thread`), `L222-L226` (late `_audio_callback` guard), `L255-L286` (stream admission, `_stream_op_lock` around `stream.start()`, post-start stop check), `L411-L418` (`finally:` eventual cleanup), `L433-L486` (`_close_stream_bounded` + single daemon `AudioStreamClose` thread), `L510-L558` (monotonic deadline `stop()`).
- **`core/tools/_guard.py`:** `L10-L24` (guarded `set_tools_cancellation_checker()`), `L27-L43` (monotonic `trigger_tools_cancellation()` & non-clearing `reset_tools_cancellation()`), `L46-L51` (`reset_tools_state_for_tests()`), `L54-L65` (`is_tools_cancelled()` fail-closed).
- **`core/tools/__init__.py`:** `L1-L10` (exports `reset_tools_state_for_tests`).
- **`core/service_manager.py`:** `L53-L61` (`_started_once`, `_estop_event_published`, `_estop_hud_notified`), `L107-L120` (single-lifecycle `start_all()` without global reset), `L187-L202` (`_apply_authoritative_cancellation` with `permanent=True` on `ActionBus`), `L225-L270` (atomic `_activate_emergency_stop`, `request_emergency_stop_from_hotkey`, `emergency_stop`).
- **`core/agent_engine.py`:** `L27-L66` (`request_timeout_sec`, `_cancel_lock`, `_permanent_shutdown`, guarded `reset_cancellation()`), `L88-L120` (`types.HttpOptions(timeout=timeout_ms)` and `is_tools_cancelled()` checks).
- **`core/tools/screen_tools.py`:** `L37-L38` (`VisionWorkerBusyError`), `L277-L286` (`_VISION_WORKER_SEMAPHORE = BoundedSemaphore(1)`, `get_outstanding_vision_workers()`), `L331-L450` (`analyze_screen_form()` with `HttpOptions(timeout=timeout_ms)`, single-flight `daemon=True` worker, cancellation-aware wait, capacity released only in `_worker` `finally:`).
- **`core/action_bus.py`:** `L101-L104` (`_permanently_closed`), `L334-L357` (`close(..., permanent=...)` and `reopen()` refusal after permanent shutdown).
- **`core/os_controller.py`:** `L33-L49` (`_emit_emergency_event`, `_emergency_lock`), `L191-L234` (atomic `_emergency_lock` around `_emergency_triggered`, `permanent=True` bus close, gated `_emit_emergency_event`).
- **`main.py`:** `L134-L141` (`emit_emergency_event=False` on `OSController`).

---

## 6. Architectural Decisions and Reasons

1. **Timed lock acquisition + single tracked daemon close thread (`AudioEngine`)**: Keeping `_stream_op_lock` prevents unsafe concurrent `stream.start()` / `stream.close()` on the same PortAudio object, while acquiring it with a bounded timeout in `_close_stream_bounded()` and offloading `stream.stop()`/`close()` to a single tracked daemon `AudioStreamClose` thread guarantees `stop(timeout=...)` respects its monotonic deadline even when hardware driver calls stall.
2. **Single-lifecycle monotonic cancellation (`ServiceManager`, `_guard.py`, `AgentEngine`, `ActionBus`)**: Removing `reset_tools_cancellation()` from `ServiceManager.start_all()` eliminates the startup-vs-emergency-stop reset race; isolating test cleanup into `reset_tools_state_for_tests()` keeps runtime shutdown strictly monotonic while keeping tests independent.
3. **`BoundedSemaphore(1)` + `daemon=True` HTTP worker + `HttpOptions.timeout` (`screen_tools`, `AgentEngine`)**: Using `google-genai==3.6.1`'s millisecond `HttpOptions(timeout=...)` configures transport timeouts at the SDK layer, while a `BoundedSemaphore(1)`-gated daemon thread ensures stalled sockets neither pile up across retries/calls nor hang interpreter `atexit`.

---

## 7. Regression Tests Added for Each Finding

- **N01 / F08 (`tests/step4/test_service_lifecycle.py`):** `test_audio_blocked_stream_start_and_close_bounded_shutdown_with_eventual_cleanup` (blocked `stream.start()` `stop(0.2)` timeout, late `_audio_callback` rejection, delayed `stream.start()` single close, blocked `stream.stop()` `stop(0.2)` timeout), plus restored `test_audio_init_completes_after_shutdown_requested_blocked_model_factory`.
- **N02 (`tests/step4/test_f01_tools_and_gate.py`, `tests/step4/test_service_lifecycle.py`, `tests/step4/test_action_bus.py`):** `test_permanent_cancellation_checker_isolation_and_multiple_agent_instances`, `test_service_manager_startup_vs_emergency_stop_race_and_single_lifecycle`, permanent `ActionBus.close(permanent=True)` + `reopen()` refusal.
- **N03 (`tests/step4/test_f01_tools_and_gate.py`):** `test_http_worker_bounded_capacity_sdk_timeout_cancel_and_subprocess_exit` (verifies `HttpOptions.timeout == 250` ms, `VisionWorkerBusyError` on 2nd call while 1st hung worker occupies slot 1, capacity recovery only after worker finishes, cancel stops retries & suppresses late response, subprocess exits `<3.0s` despite 60s stalled socket).
- **N04 / F10 (`tests/step4/test_service_lifecycle.py`):** `test_repeated_concurrent_emergency_stop_calls_and_hotkey_routing` asserts `len(estop_events) == 1` across hotkey, repeated hotkey calls, 4 barrier-synchronized `emergency_stop`/`window_close` calls, and `dummy_vision.stop_calls == 1`.
- **N05 (`tests/step4/`):**
  - `test_state_manager.py`: `test_transition_if_cas_and_wait_idle_timeout`.
  - `test_action_bus.py`: `test_clear_pending_preserve_releases`, `reopen()` valid & permanent-shutdown checks.
  - `test_os_controller.py`: `test_release_failsafe_between_epoch_validation_and_mouse_press` using `StatefulFakeMouse.pressed_buttons` and `StatefulFakeKeyboard.pressed_keys`.
  - `test_f01_tools_and_gate.py`: `test_confirmation_gate_cancel_during_tts_speak_and_barrier_race` (blocked TTS speak cancellation + 5x `Barrier(2)` `cancel()` vs `resolve_from_transcript("yes")`).
  - `test_queues_and_polling.py`: `test_tts_init_failure_releases_waiters_and_cleans_up_com` (queued blocking caller during paused init receives `"error"`), `test_tts_cancellation_before_fallback_playback` (real `tts.stop()` from thread during blocked synth), `test_hud_critical_queue_saturation` (all 64 slots filled, `close` still sets `consume_close_requested()` and releases all 64 waiters).

---

## 8. Before-Fix and After-Fix Results

- **Observed by execution during Round 2:**
  - `test_f01_tools_and_gate.py` initially failed with `subprocess.TimeoutExpired` at 5s only because cold `venv` import of `google.genai`/`pyautogui`/`numpy` exceeded 5s; raising subprocess launch budget to 30s while asserting post-import `EXIT_ELAPSED < 3.0s` (with mocked 60s socket block) confirmed non-blocking daemon exit (`0.25s` timeout + immediate exit).
- **Observed from prior Round 1 review & code inspection (pre-fix vs post-fix):**
  - `N01` (pre-fix: `_stream_op_lock` held across `stream.start()` blocked `stop()` indefinitely; post-fix: `stop(timeout=0.2)` returns `False` in `<0.8s` and delayed `stream.start()` cleans up once on exit).
  - `N02` (pre-fix: `ServiceManager.start_all()` called `reset_tools_cancellation()` outside `_lock`; post-fix: removed, monotonic shutdown enforced).
  - `N03` (pre-fix: non-daemon `ThreadPoolExecutor` workers accumulated without `HttpOptions.timeout`; post-fix: `HttpOptions.timeout` set in ms and bounded single-flight `daemon=True` worker enforced).
  - `N04` (pre-fix: hotkey stop emitted 2 `EmergencyStopEvent`s and checked `_emergency_triggered` without a lock; post-fix: locked & 1 event verified).

---

## 9. Audio Shutdown Timeout Evidence

From `test_audio_blocked_stream_start_and_close_bounded_shutdown_with_eventual_cleanup`:
- Blocked `stream.start()` with `audio.stop(timeout=0.2)` returned `False` (`worker_timed_out == True`) in `<0.8s`; `mic_states.count("off") == 1`; late `_audio_callback` did not enqueue frames; after unblocking `stream.start()`, `close_calls == [True]` (length `1`) and `mic_states.count("off") == 1`.
- Blocked `stream.stop()` with `audio2.stop(timeout=0.2)` returned `False` (`worker_timed_out == True`, `"stream_close_timeout" in audio2.last_cleanup_errors`) in `<0.8s`.

---

## 10. Permanent Cancellation Race Evidence

From `test_service_manager_startup_vs_emergency_stop_race_and_single_lifecycle` and `test_permanent_cancellation_checker_isolation_and_multiple_agent_instances`:
- `ServiceManager.emergency_stop()` during blocked `start_all()` yields `estop_report.clean == True`, `reset_tools_cancellation() == False`, subsequent `mgr.start_all() == False`, and `ab.reopen() == False`.
- `AgentEngine.cancel(permanent=True)` makes `agent.reset_cancellation() == False`; `set_tools_cancellation_checker` refuses overwrite and `None` clearing (`False`); exception-raising checker fails closed (`status == "cancelled"`).

---

## 11. HTTP Worker Capacity and Timeout Evidence

From `test_http_worker_bounded_capacity_sdk_timeout_cancel_and_subprocess_exit`:
- `seen_timeouts == [250]` (ms) for `timeout_sec=0.25`.
- While hung worker 1 remained blocked (`get_outstanding_vision_workers() == 1`), a second `analyze_screen_form()` call raised `VisionWorkerBusyError` with `call_count == 1` (no second worker spawned).
- Only after `release_hung_call.set()` allowed worker 1 to finish (`get_outstanding_vision_workers() == 0`) did a subsequent `analyze_screen_form()` succeed.
- Subprocess test with 60s stalled socket exited with `returncode == 0` and `EXIT_ELAPSED < 3.0s`.

---

## 12. Emergency-Stop Event and Worker Count Evidence

From `test_repeated_concurrent_emergency_stop_calls_and_hotkey_routing`:
- Hotkey thread callback + 4 barrier-synchronized `emergency_stop()`/`shutdown("window_close")` calls + repeated `request_emergency_stop_from_hotkey()` produced `len(estop_events) == 1`, `dummy_vision.stop_calls == 1`, `rep.reason == "emergency_stop"`, and `created_listeners[0].stopped == True` without hotkey self-join.

---

## 13. Complete Automated Validation Results

All commands executed after final code and test edits using `.\venv\Scripts\python.exe`:

| Check | Command | Exit Code | Observed Result |
|---|---|---:|---|
| Dependency consistency | `.\venv\Scripts\python.exe -m pip check` | `0` | `No broken requirements found.` |
| Bytecode compilation | `.\venv\Scripts\python.exe -m compileall -q core ui main.py tests/step4` | `0` | Clean compile |
| Safe baseline checks | `.\venv\Scripts\python.exe benchmarks/safe_checks.py` | `0` | `Ran 4 tests in 0.226s` — `OK` |
| Git hygiene | `git diff --check` | `0` | Zero whitespace/conflict errors (LF→CRLF warnings only) |
| AFC schema check | `.\venv\Scripts\python.exe -c "... _transformers.t_tools ..."` | `0` | `t_tools_equal True decl_count 11`, cancelled `open_app` returned `{'status': 'cancelled', ...}` |
| Thread-leak check | `unittest` runner + `threading.enumerate()` | `0` | `Ran 61 tests in 21.090s` — `OK`, `LEFTOVER_THREADS []` |

---

## 14. Three Consecutive Final Test-Run Results

Command: `.\venv\Scripts\python.exe -m unittest discover -s tests/step4 -v`

| Run | Exit Code | Tests Run | Failures | Errors | Skips | Elapsed Time | Result |
|---|---:|---:|---:|---:|---:|---:|---|
| **Run 1** | `0` | 61 | 0 | 0 | 0 | `24.946s` | `OK` |
| **Run 2** | `0` | 61 | 0 | 0 | 0 | `20.737s` | `OK` |
| **Run 3** | `0` | 61 | 0 | 0 | 0 | `11.687s` | `OK` |

---

## 15. Remaining Limitations and Risks

- `core/tools/screen_tools.py` (`fill_screen_form`, `_execute_action`) still calls `pyautogui` directly outside `ActionBus` (deferred to Steps 17/18/29); cancellation aborts between actions/pages/retries, not mid-`pyautogui` call.
- Synchronous `google-genai` HTTP calls (`AgentEngine.run_command()`, `screen_tools.analyze_screen_form()`), blocking `pynput` OS calls (`OSController`), and stalled PortAudio `stream.start()`/`stop()`/`close()` driver calls (`AudioEngine`) cannot be forcibly killed mid-kernel/socket call; callers unblock within bounded timeouts and suppress/clean up delayed completions.
- Live Windows runtime validation (Tkinter HUD, webcam, microphone/Whisper, SAPI5 COM, `Ctrl + Shift + Q` global hook, PyInstaller bundle) has not been executed yet (`A01`, `A02`, `A13` pending live validation; `B01` and `B02` retained open).

---

## 16. Git Diff Summary

- **Modified tracked files (`27` files):** `2697 insertions(+), 529 deletions(-)` across `core/`, `ui/hud_app.py`, `main.py`, `docs/`, and `project_memory/`.
- **Untracked Step 4 files:** `core/events.py`, `core/event_bus.py`, `core/service_manager.py`, `core/tools/_guard.py`, `tests/step4/`, `docs/reports/STEP_04_CORRECTIVE_REPORT_R02.md`.
- **Untracked pre-existing files preserved untouched:** `benchmarks/baseline.py`, `benchmarks/feature_template.csv`, `benchmarks/safe_checks.py`, and `docs/reports/STEP_04_INDEPENDENT_REREVIEW_REPORT.md`.
- **Dependencies:** Zero changes (`requirements.txt` and `requirements-baseline-win-py312.txt` untouched). No commit or push performed.

---

## 17. Project Memory Updates

Updated all relevant tracking files while preserving chronological history and Step 3 checkpoint `a1752e7`:
- `project_memory/CURRENT_STATUS.md`, `project_memory/DECISIONS.md`, `project_memory/DEVELOPMENT_LOG.md`, `project_memory/KNOWN_ISSUES.md`, `project_memory/NEXT_STEPS.md`, `project_memory/PROJECT_CONTEXT.md`, `project_memory/TEST_RESULTS.md`, plus `docs/ARCHITECTURE.md` and `docs/ROADMAP.md`.

---

## 18. Historical Audit Restoration Recommendation

Inspected `git show 7396c21:docs/CODEBASE_AUDIT.md`: the 35-line Step 1 audit document (`A01–A16`) was created in `7396c21` and deleted in `963e847`. Because `project_memory/KNOWN_ISSUES.md` and `project_memory/PROJECT_CONTEXT.md` reference `A01–A16 in docs/CODEBASE_AUDIT.md`, **restoring the exact historical file is appropriate** once explicitly authorized by the user via `git checkout 7396c21 -- docs/CODEBASE_AUDIT.md` (not restored yet per instructions).

---

## 19. Readiness Verdict

**READY FOR INDEPENDENT RE-REVIEW.** All `N01–N05` findings (and `F08`/`F10`) are resolved alongside the 9 previously verified fixes, with 61/61 isolated unit tests passing across 3 consecutive runs and zero leftover threads. Step 4 remains **in progress** pending independent re-review approval and live Windows manual validation before committing (`refactor(core): introduce event-driven application architecture`) or starting Step 5.
