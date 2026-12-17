# GestureFlow — Phase 1, Step 4 Independent Corrective Implementation Re-Review Report (Round 2)

**Date:** 2026-12-16  
**Scope:** Independent Round 2 review of Phase 1, Step 4 (`Event-driven application architecture`) corrective changes (`N01–N05`, completing `F08` and `F10`, rechecking `F01–F07`/`F09`/`F11`, `R01–R09`, `V01–V10`, `RR01–RR10`, and focused checks `FR01–FR07`), automated validation, thread cleanup, and repository hygiene.  
**Base Commit:** `a1752e7` (Phase 0 / Step 3 closed; Step 4 uncommitted; 3/45 major steps closed).  
**Verdict:** **CHANGES REQUIRED** (`N01, N02, N04, N05` `VERIFIED FIXED`; `N03` `PARTIALLY FIXED`; `11/11` original `F01–F11` `VERIFIED FIXED`; **2 Medium** (`M01`, `M02`) and **4 Low** (`L01–L04`) findings).

---

## 1. Executive Summary

Round 2 corrective changes resolved **4 of 5** findings from the previous independent re-review (`N01`, `N02`, `N04`, `N05`) and completed resolution of **`F08`** and **`F10`**, bringing original findings `F01–F11` to **11/11 `VERIFIED FIXED`**. Major verified improvements include:

- **AudioEngine Bounded Shutdown (`N01`, `F08`):** `core/audio_engine.py` no longer blocks indefinitely on `_stream_op_lock` when PortAudio/WASAPI calls stall. `_close_stream_bounded()` acquires `_stream_op_lock` with bounded slices (`min(0.05, remaining)`), tracks a single daemon `AudioStreamClose` thread (`_close_thread`), rejects late `_audio_callback` invocations, enforces a shared monotonic deadline in `stop()`, restores blocked `model_factory` cleanup behavior, and performs eventual cleanup in `_listen_loop()` `finally:` (`timeout=2.0`). Controlled probes confirm `AudioEngine.stop(timeout=0.20)` returns in `0.2030s–0.2190s` across all blocked scenarios.
- **Permanent Monotonic Cancellation (`N02`):** `ServiceManager` enforces single-lifecycle startup (`_started_once`) and removes `reset_tools_cancellation()` from `start_all()`, `core/tools/_guard.py` forbids overwriting or clearing an active cancellation checker and rejects `reset_tools_cancellation()` once cancelled, `AgentEngine.reset_cancellation()` checks permanent/global cancellation under `_cancel_lock`, `ActionBus.close(permanent=True)` prevents `reopen()`, and checker exceptions fail closed.
- **Single Authoritative Emergency Stop (`N04`, `F10`):** `OSController.trigger_emergency_stop()` synchronizes via `_emergency_lock`, `main.py` constructs `OSController(..., emit_emergency_event=False)` and routes `on_emergency_stop` through `ServiceManager.request_emergency_stop_from_hotkey()`, and `ServiceManager._activate_emergency_stop()` atomically activates cancellation, publishes at most one `EmergencyStopEvent`, and spawns at most one daemon shutdown worker without hotkey self-join.
- **Regression Coverage (`N05`):** The isolated `tests/step4` suite expanded from 53 to **61 tests** and passes **3 consecutive runs** (`19.548s`, `20.527s`, `21.477s`, exit `0`) with **zero leaked non-main threads** after test execution (`LEFTOVER_THREADS []`).

However, two concrete **Medium** defects prevent an `APPROVED` verdict under the Round 2 decision criteria:

1. **M01 (`FR06` — `ServiceManager` Shutdown Report Accuracy & Late-Startup Cleanup):** When `ServiceManager.shutdown()` / `emergency_stop()` is invoked while a service's `start()` is still blocked past the bounded wait window (`wait_deadline`), `shutdown()` returns `ShutdownReport(clean=True, timed_out_services=[], ...)` even though startup is still in progress (`self._starting` remains active), and if `svc.start()` completes after `shutdown()` sets `_shutdown_done = True`, `start_all()`'s `_rollback_started()` returns early without stopping newly initialized service resources (`core/service_manager.py:160-179, 292-324, 367-373`; masked in `tests/step4/test_service_lifecycle.py:399-403`).
2. **M02 (`N03` — `screen_tools.analyze_screen_form()` Semaphore/Counter Leak on Thread Creation Failure):** `N03` added `HttpOptions(timeout=timeout_ms)` and single-flight admission (`_vision_worker_sem = BoundedSemaphore(1)`) with a `daemon=True` `ScreenVisionHTTPWorker` thread, **but** `worker_thread.start()` (`core/tools/screen_tools.py:379-409`) is not guarded by `try/except`; if `Thread.start()` raises `RuntimeError`, `_worker()` never runs to release `_vision_worker_sem` or decrement `_outstanding_vision_workers`, permanently wedging future `analyze_screen_form()` calls.

Four non-blocking **Low** observations (`L01–L04`) are also documented for cleanup/deferral. Step 4 remains **not ready to commit, validate manually as final, or advance to Step 5** until **M01** and **M02** are resolved.

---

## 2. N01–N05 Verification Table

| ID | Area | Verdict | Exact Sources | Summary of Verification |
|---|---|---|---|---|
| **N01** | `AudioEngine` bounded shutdown | **VERIFIED FIXED** | `core/audio_engine.py:415, 449-452, 526-528` (`_stream_op_lock`, `_stream_starting`, `_close_thread`, `_audio_callback`, `_listen_loop`, `_close_stream_bounded`, `stop`) | Bounded `_stream_op_lock` wait + single tracked daemon `AudioStreamClose` worker + monotonic `stop()` deadline verified (`0.2030s–0.2190s` measured for `timeout=0.20`). Late callbacks rejected; eventual cleanup executes in `_listen_loop()` `finally:`; minor conservative false-timeout `L01` noted. |
| **N02** | Permanent cancellation | **VERIFIED FIXED** | `core/tools/_guard.py`, `core/agent_engine.py`, `core/service_manager.py`, `core/action_bus.py`, `main.py:57` | Single-lifecycle `ServiceManager` (`_started_once`), no reset in `start_all()`, monotonic `_guard.py` cancellation/checker registration, fail-closed checker exception handling, per-instance `AgentEngine` isolation, and irreversible `ActionBus.close(permanent=True)` verified. |
| **N03** | Bounded HTTP workers | **PARTIALLY FIXED** | `core/tools/screen_tools.py:379-409`, `core/agent_engine.py:110-128` | `HttpOptions(timeout=timeout_ms)` (ms confirmed against `google-genai==3.6.1`), `BoundedSemaphore(1)`, cancellation abort of retries, and `daemon=True` worker verified; **however**, unguarded `worker_thread.start()` leaks `_vision_worker_sem` and `_outstanding_vision_workers` on thread creation failure (**M02**). |
| **N04** | Emergency-stop coordination | **VERIFIED FIXED** | `core/os_controller.py`, `core/service_manager.py`, `main.py:136, 139` | `_emergency_lock` serializes `OSController.trigger_emergency_stop()`; `main.py` disables controller event emission (`emit_emergency_event=False`); `ServiceManager._activate_emergency_stop()` publishes at most one `EmergencyStopEvent` (`_estop_event_published`), spawns one daemon worker, sets `reason="emergency_stop"`, and avoids hotkey self-join. |
| **N05** | Regression coverage | **VERIFIED FIXED** | `tests/step4/*.py` (61 tests) | All 53 prior tests preserved/strengthened and 8 new tests added (61 total), covering every N05 checklist item with stateful fakes and deterministic synchronization (`LEFTOVER_THREADS []`). Two minor test assertions noted (`L04`). |

---

## 3. Complete F01–F11 Status Table

| ID | Original Finding | Current Status | Verification Basis (Current Round 2 Codebase) |
|---|---|---|---|
| **F01** | Delayed Gemini AFC responses / unguarded `screen_tools` steps | **VERIFIED FIXED** | Unchanged guards in `core/agent_engine.py:35-37, 103`, `core/tools/_guard.py`, `system_tools.py`, `web_tools.py`, `screen_tools.py`; re-verified on `google-genai==3.6.1` (`t_tools_equal True decl_count 11`, cancelled invocation blocked) and `test_f01_tools_and_gate.py`. |
| **F02** | `ConfirmationGate` non-persistent `cancel()` & resolve race | **VERIFIED FIXED** | Per-request `_ConfirmationRequest` and `_state_lock` preserved intact; passes `test_f01_tools_and_gate.py` (including new concurrent speak/cancel & barrier tests). |
| **F03** | Delayed `OSController` completion leaves mouse button pressed | **VERIFIED FIXED** | `_cleanup_needed_after_in_flight` and `_run_loop()` `finally:` cleanup preserved intact; passes `test_os_controller.py`. |
| **F04** | `EventBus.flush()` reentrant inline drain / sync wait | **VERIFIED FIXED** | `_dispatcher_ident` guard preserved intact; passes `test_event_bus.py`. |
| **F05** | `StateManager` drain truncation drops committed state notification | **VERIFIED FIXED** | Reject-before-commit logic preserved intact; passes `test_state_manager.py` (including `transition_if()` & `wait_idle()` timeout tests). |
| **F06** | Removed `AudioEngine._running` breaks Phase 3 compatibility | **VERIFIED FIXED** | `self._running` preserved synchronized with `_stop_event`; passes `test_service_lifecycle.py`. |
| **F07** | `TTSEngine` COM/waiter leak on init error; missing MCI pre-check | **VERIFIED FIXED** | Speaker init inside `try/except/finally`, waiter drain, COM ref release, and pre-MCI checks intact; passes `test_queues_and_polling.py` (including new queued-waiter & real `stop()` tests). |
| **F08** | `AudioEngine` stream-start TOCTOU, unsynchronized `_off_emitted`/`_model`, untracked partials | **VERIFIED FIXED** | Round 1 resolved `_off_emitted`, `_model`, `_partial_thread`; Round 2 resolved the introduced `_stream_op_lock` unbounded hang via bounded lock waits and single tracked `AudioStreamClose` worker (**N01**). |
| **F09** | `ActionBus` fail-safe vs popped `MouseHoldAction(pressed=True)` race | **VERIFIED FIXED** | Per-button epochs (`consume_with_epoch`, `is_epoch_stale`) and post-`press()` recheck intact; passes `test_action_bus.py` & `test_os_controller.py` (including hook-synchronized fail-safe between check and `press()`). |
| **F10** | `_emergency_triggered` non-atomic race & hotkey bypassing `ServiceManager` | **VERIFIED FIXED** | Round 1 routed hotkey stops through `ServiceManager`; Round 2 added `OSController._emergency_lock`, `emit_emergency_event=False`, and atomic `_activate_emergency_stop()` (**N04**). |
| **F11** | `screen_tools` ignores `hide_for_capture() is False`; duplicate HUD subs; transient Tk | **VERIFIED FIXED** | `hide_for_capture() is False` abort, EventBus-only HUD mic subscription, and `hud.get_screen_size()` reuse preserved intact; passes `test_queues_and_polling.py`. |

---

## 4. R01–R09 Verification

| ID | Design Correction | Status | Round 2 Verification Notes |
|---|---|---|---|
| **R01** | Bounded `ActionBus`, tail `MoveAction` coalescing, fail-safe & stale-press purge | **PASS** | `close(permanent=True)`, `reopen()`, `clear_pending(preserve_releases=True)`, and epoch rejection verified in code and `test_action_bus.py` / `test_os_controller.py`. |
| **R02** | `OSController` cancellation gate, quiesce, tracked release, no hotkey self-join | **PASS** | `_emergency_lock` and `emit_emergency_event=False` close `F10`/`N04`; hotkey callback never joins its own thread. |
| **R03** | `EventBus` bounded saturation without overload loop & deadlock-safe `flush()` | **PASS** | Reentrant `flush()` and saturation behavior intact (`test_event_bus.py`). *(See FR05 for critical saturation note on emergency event delivery.)* |
| **R04** | `StateManager` single draining owner with bounded pending depth | **PASS** | Reject-before-commit, `transition_if()`, and `wait_idle(timeout)` verified (`test_state_manager.py`). |
| **R05** | `ServiceManager` partial-init cleanup, rollback, bounded idempotent shutdown | **PARTIAL PASS (M01)** | Rollback and idempotent shutdown work normally, **but** blocked startup still in progress past `shutdown()`'s wait deadline incorrectly reports `clean=True` and leaves late-finishing service resources unstopped (**M01**). |
| **R06** | HUD `CaptureHideRequest` timeout cancellation & waiter release | **PASS** | Verified in `ui/hud_app.py` and `test_queues_and_polling.py` (including `"close"` under 64-item critical saturation). |
| **R07** | TTS bounded queue with waiter release | **PASS** | Verified in `core/tts_engine.py` and `test_queues_and_polling.py` (queued waiter on init failure and `stop()` during blocked synth). |
| **R08** | `VoiceRouter` / `AgentEngine` / `screen_tools` shutdown guards with documented boundaries | **PARTIAL PASS (M02)** | `N02` fixed permanent cancellation; `N03` bounded HTTP timeouts and worker accumulation, except `worker_thread.start()` exception leaks `_vision_worker_sem` (**M02**). |
| **R09** | Zero new dependencies; untracked benchmark files preserved | **PASS** | `requirements.txt` and `requirements-baseline-win-py312.txt` untouched; `pip check` exits `0`; `benchmarks/` untracked files untouched. |

---

## 5. V01–V10 Verification

| ID | Verification Target | Status | Round 2 Evidence |
|---|---|---|---|
| **V01** | `EventBus` reentrant `flush()` | **PASS** | Returns `False` inside callback on dispatcher/sync paths without out-of-order drain (`test_event_bus.py`). |
| **V02** | `StateManager` notification drain limits | **PASS** | Rejects before commit when `_pending` is full or drain cap hits; order preserved (`test_state_manager.py`). |
| **V03** | Emergency-stop execution races | **PASS** | Dequeued pre-start cancel, in-flight press, exception cleanup, repeated stops, delayed worker release, and normal-shutdown race all verified (`test_os_controller.py`, `test_service_lifecycle.py`). |
| **V04** | Gemini tool execution cancellation | **PASS** | Guarded 11-tool wrapper + post-confirm/loop checks block post-cancel tool execution; mid-HTTP / mid-PyAutoGUI limits remain documented. |
| **V05** | Audio initialization shutdown race | **PASS** | Previously `FAIL (N01)`; now resolves blocked `model_factory`, stream creation, `stream.start()`, `stream.stop()`, and `stream.close()` within monotonic timeout (`test_service_lifecycle.py`, FR01 probes). |
| **V06** | HUD rendering and capture behavior | **PASS** | Idle rendering removal preserves timers/badges/speech/tutorial/close; expired `CaptureHideRequest` cannot hide HUD later (`test_queues_and_polling.py`). |
| **V07** | `EventBus` service lifecycle | **PASS** | Started, stopped, and rolled back by `ServiceManager` (`test_service_lifecycle.py`). |
| **V08** | TTS cancellation | **PASS** | Queue rejection, caller release, init error waiter drain, worker termination, COM release, pre-MCI stop check verified (`test_queues_and_polling.py`). |
| **V09** | Confirmation cancellation | **PASS** | Persistent shutdown cancellation, `cancel_current()`, and lock-safe `resolve_from_transcript()` verified (`test_f01_tools_and_gate.py`). |
| **V10** | `ActionBus` release fail-safe | **PASS** | Strict capacity (`1`/`2`/`200`), tail coalescing, safe eviction, release preservation, epoch stale rejection (`test_action_bus.py`, `test_os_controller.py`). |

---

## 6. RR01–RR10 Verification

| ID | Targeted Requirement | Status | Round 2 Status & Evidence |
|---|---|---|---|
| **RR01** | Gemini AFC tool wrapper correctness | **PASS** | `t_tools(c, ALL_TOOLS) == t_tools(c, ag._guarded_tools)` returns `True` (`decl_count 11`) on installed `google-genai==3.6.1`; cancelled AFC invocation returns `{'status': 'cancelled', 'message': 'Request cancelled due to application shutdown.'}`. |
| **RR02** | Cancellation reset safety | **PASS** | `ServiceManager.start_all()` is single-lifecycle (`_started_once`) and never resets tools cancellation; `AgentEngine.reset_cancellation()` refuses reset when `_permanent_shutdown` or global cancellation is active; `ActionBus.reopen()` rejects when `_permanently_closed` is set. |
| **RR03** | Global tool cancellation checker | **PASS** | `set_tools_cancellation_checker()` refuses overwriting an active non-None checker or passing `None`; checker exceptions fail closed; `AgentEngine` isolates per-instance `_cancelled`. Minor packaging note `L02` (`reset_tools_state_for_tests` re-export). |
| **RR04** | Audio lifecycle locking | **PASS** | `_stream_op_lock` no longer blocks `stop()` unboundedly; single `AudioStreamClose` daemon thread owns bounded closes; late callbacks rejected; blocked `model_factory` covered (`N01`). |
| **RR05** | Mouse press generation safety | **PASS** | Epoch increment + post-`press()` stale recheck verified under deterministic hook firing between `is_epoch_stale` and `_mouse.press()`; `StatefulFakeMouse` ends with zero held buttons while new valid presses succeed. |
| **RR06** | Timed-out HTTP worker accumulation | **PARTIAL PASS (M02)** | `HttpOptions(timeout=timeout_ms)` + `BoundedSemaphore(1)` + `daemon=True` worker prevents worker accumulation and `atexit` block; **however**, `worker_thread.start()` failure leaks semaphore capacity (**M02**). |
| **RR07** | `StateManager` transition rejection | **PASS** | Callers re-read authoritative `state_manager.state`; `transition_if()` CAS and rejection callback tested; emergency stop bypasses `StateManager`. |
| **RR08** | Emergency-stop callback responsiveness | **PASS** | Immediate synchronous cancellation, single `EmergencyStopEvent` attempt, single shutdown worker, no hotkey self-join, Tk close queued to main thread (**N04**). |
| **RR09** | Test preservation and quality | **PASS** | 61 tests preserve prior coverage and add all requested N05 regression scenarios (**N05**; minor `L04`). |
| **RR10** | Missing audit documentation | **PASS (Unchanged)** | `docs/CODEBASE_AUDIT.md` remains deleted in working tree (not modified/restored during this review pending explicit user authorization). |

---

## 7. FR01–FR07 Verification

| ID | Focused Verification Requirement | Status | Findings & Evidence |
|---|---|---|---|
| **FR01** | Strict audio timeout accounting | **PASS (minor L01)** | Measured `AudioEngine.stop(timeout=0.20)` across 6 blocked scenarios: elapsed times `0.2030s–0.2190s` (`<= +19ms` Windows timer jitter). Timeout budgets share a single monotonic deadline rather than resetting per step. Minor `L01`: `lock_wait = min(0.05, ...)` (`core/audio_engine.py:449-452, 526-528`) causes conservative `stream_busy_timeout` when `stream.start()` runs `0.05s–0.18s`. |
| **FR02** | Audio cleanup ownership | **PASS** | Single `_close_thread` (`AudioStreamClose`) prevents duplicate close workers; `_stream_starting` + `_state_lock` prevents closing concurrently with startup; `_listen_loop()` `finally:` (`core/audio_engine.py:415`) cleans up delayed streams after `stop()` exits; unfinished close workers keep `timed_out=True` and name worker reasons accurately. |
| **FR03** | Test-only reset isolation | **PASS (minor L02)** | `Select-String` across `main.py`, `core/`, `ui/`, `tests/` confirms zero production files, Gemini tool declarations (`ALL_TOOLS`), startup paths, or shutdown paths invoke `reset_tools_state_for_tests()`. Minor `L02`: re-export in `core/tools/__init__.py:5` is unnecessary since tests can import directly from `core.tools._guard`. |
| **FR04** | HTTP worker capacity | **PARTIAL PASS (M02)** | Single-flight `_vision_worker_sem = BoundedSemaphore(1)` enforces at most 1 live `ScreenVisionHTTPWorker` (`get_outstanding_vision_workers()` reaches `1`, concurrent callers immediately fail with `VisionWorkerBusyError`, daemon worker releases capacity upon completion, cancellation stops retries, subprocess exits cleanly). **However**, if `worker_thread.start()` raises before `_worker()` runs (`core/tools/screen_tools.py:403-408`), capacity leaks permanently (**M02**). |
| **FR05** | Emergency-stop saturation behavior | **PASS** | Authoritative cancellations (tools, confirmation gate, audio, vision, OSController/ActionBus) execute directly and synchronously before/regardless of `EventBus.publish(EmergencyStopEvent)`. Under critical `EventBus` saturation, `_activate_emergency_stop()` makes 1 logical activation and 1 attempted publication; `EventBus` may reject delivery while direct cancellation remains 100% effective. |
| **FR06** | Shutdown report accuracy | **FAIL (M01)** | `tests/step4/test_service_lifecycle.py:399-403` directly demonstrates `estop_report.clean == True` returned while `SlowStartService.start()` is still blocked (`self._starting == True`). Because `ServiceManager.shutdown()` stops waiting at `wait_deadline` (`core/service_manager.py:312-317`) without recording the stalled startup service in `timed_out_services` or `errors` (`L367-373`), blocked initialization yields a false `clean=True` report. Post-shutdown completion of `svc.start()` also bypasses cleanup (**M01**). |
| **FR07** | Original test preservation | **PASS** | Growth from 40 -> 53 -> 61 tests retains all behavioral checks from the original 40 tests and Round 1 53 tests, restoring the blocked `model_factory` test and adding all N05 concurrency scenarios (61/61 pass 3x). |

---

## 8. Actual Audio Timeout Measurements (`FR01`)

Controlled fake-dependency measurements executed on the unmodified Round 2 `AudioEngine.stop(timeout=0.20)` using `time.monotonic()` directly in Python:

| Scenario (`requested_timeout = 0.20s`) | Measured Elapsed (`dt`) | Returned `(clean, timed_out, reasons)` | Assessment |
|---|---:|---|---|
| Blocked stream construction (`stream_factory` blocks) | `0.2030s` | `(False, True, ['worker_join_timeout'])` | Strict monotonic compliance (`+3.0ms` OS tick). |
| Blocked `stream.start()` | `0.2190s` | `(False, True, ['stream_busy_timeout', 'worker_join_timeout'])` | Strict monotonic compliance (`+19.0ms`); accurately flags busy stream + worker. |
| Blocked `stream.stop()` | `0.2180s` | `(False, True, ['stream_close_timeout', 'worker_join_timeout'])` | Strict monotonic compliance (`+18.0ms`); accurately flags close timeout + worker. |
| Blocked `stream.close()` | `0.2030s` | `(False, True, ['stream_close_timeout', 'worker_join_timeout'])` | Strict monotonic compliance (`+3.0ms`); accurately flags close timeout + worker. |
| Blocked partial transcription worker | `0.2190s` | `(False, True, ['partial_worker_join_timeout'])` | Strict monotonic compliance (`+19.0ms`); accurately flags `partial_worker_join_timeout`. |
| Concurrent `stop(0.20)` calls (`blocked stream.start()`) | `0.203s` / `0.203s` | `(False, True, ['stream_busy_timeout', 'worker_join_timeout'])` (both) | Both concurrent callers return in ~`0.203s` with consistent timeout reporting. |

*(Windows default ~15.6ms clock resolution explains the `+3ms` to `+19ms` scheduling delta above `0.200s`.)*

---

## 9. HTTP Worker Capacity Evidence (`N03`, `FR04`)

1. **SDK Timeout Unit Compatibility (`google-genai==3.6.1`):** Direct inspection of `google.genai._api_client.BaseApiClient._build_request` and `get_timeout_in_seconds()` confirms `HttpOptions.timeout` is interpreted in **milliseconds** (`timeout / 1000.0`) to configure both the `httpx` request timeout and server timeout header.
2. **`analyze_screen_form()` (`core/tools/screen_tools.py:379-409`):** Converts `timeout_sec` to `timeout_ms` for `types.HttpOptions(timeout=timeout_ms)`, acquires `_vision_worker_sem = BoundedSemaphore(1)` (`_MAX_OUTSTANDING_VISION_WORKERS = 1`) non-blockingly, rejects concurrent/subsequent callers with `VisionWorkerBusyError` while a stalled `ScreenVisionHTTPWorker` (`daemon=True`) remains in flight, releases capacity only in `_worker()` cleanup, cancels pending retries on `is_tools_cancelled()`, and permits clean Python subprocess exit despite a blocked worker thread (verified via `test_http_worker_bounded_capacity_sdk_timeout_cancel_and_subprocess_exit`).
3. **`AgentEngine` (`core/agent_engine.py:110-128`):** Passes `types.HttpOptions(timeout=timeout_ms)` (`request_timeout_sec=20.0` -> `20000` ms) per HTTP request within Gemini's AFC loop (`max_steps=5`), bounding individual transport calls (note `L03`: cumulative AFC wall-clock time across 5 steps can still exceed `20.0s`).
4. **Remaining Defect (`M02`):** `worker_thread.start()` at `core/tools/screen_tools.py:408` lacks `try/except` rollback, leaking `_vision_worker_sem` and `_outstanding_vision_workers` if thread creation raises.

---

## 10. Emergency-Stop Event and Worker Evidence (`N04`, `FR05`)

- **Atomic Coordination:** `ServiceManager._activate_emergency_stop()` executes synchronously under synchronization so concurrent callers (`request_emergency_stop_from_hotkey()`, `emergency_stop()`, duplicate presses) produce **one** logical emergency activation (`_estop_event_published`, `_estop_hud_notified`), **one** attempted `EmergencyStopEvent` publication, and **one** `ServiceManagerEmergencyShutdown` daemon thread with `reason="emergency_stop"`.
- **Single Publisher:** `main.py:139` passes `emit_emergency_event=False` to `OSController`, eliminating the duplicate controller `EmergencyStopEvent` seen in Round 1. Direct `OSController.trigger_emergency_stop()` synchronizes under `_emergency_lock` and closes `ActionBus` with `permanent=True`.
- **No Hotkey Self-Join:** `request_emergency_stop_from_hotkey()` triggers direct cancellations immediately and offloads service joins to a separate daemon thread so the hotkey hook callback returns promptly without self-joining.
- **EventBus Saturation Boundary (`FR05`):** Emergency cancellation of tools, confirmation gate, audio, vision, and OS input happens **directly and synchronously** inside `_activate_emergency_stop()`, independent of `EventBus`. If `EventBus` is saturated with critical events, the single `EmergencyStopEvent` publish attempt may be rejected without impairing safety shutdown.

---

## 11. Shutdown Report Accuracy Assessment (`FR06`, `M01`)

`ServiceManager.shutdown()` (`core/service_manager.py:292-324, 367-373`) currently produces misleadingly optimistic results when startup is blocked:

1. If `svc.start()` blocks beyond `wait_deadline` (`min(1.0, total_shutdown_budget * 0.25)`), `self._starting` is still `True` when `while self._starting:` breaks (`L315-316`).
2. `to_stop` includes `self._starting_service`, `svc.stop()` is called, and if `svc.stop()` returns cleanly (`True`) while the `start()` thread is *still blocked inside `svc.start()`*, neither `timed_out_services` nor `errors` records that startup never quiesced.
3. Line `368` computes `clean=(not timed_out_services and not errors)` -> **`True`**, which `tests/step4/test_service_lifecycle.py:399-403` explicitly asserts (`self.assertTrue(estop_report.clean)` while `release_svc1` is not set until line `400`).
4. Additionally, because `_shutdown_done = True` and `_last_report` are saved before `start_all()` unblocks, when `SlowStartService.start()` subsequently returns and sets `cancelled_during = True` (`L162-169`), `_rollback_started()` (`L178-179`) calls `shutdown()` and hits the early return at `L293-294` without stopping any newly created state inside that finished `start()`.

---

## 12. Regression Test Coverage Assessment (`N05`, `FR07`)

- **Test Count & Execution:** `61` tests across 7 modules under `tests/step4/` (up from 40 initial and 53 Round 1), all using mocked hardware/OS/Tkinter/audio/cloud dependencies and stateful fakes (`StatefulFakeMouse`, `StatefulFakeKeyboard`, fake PortAudio streams, fake `google-genai` HTTP calls).
- **Verified N05 Additions:** Covered in `tests/step4/` and observed passing 3x with 0 leftover threads:
  - `AudioEngine`: blocked `stream.start()`, `stream.stop()`, `stream.close()`, blocked `model_factory`, delayed `stream.start()` eventual cleanup, blocked partial worker.
  - `ServiceManager` / Cancellation: startup vs emergency stop, permanent cancellation reset refusal, checker overwrite refusal, multiple `AgentEngine` isolation, `ActionBus.clear_pending(preserve_releases=True)`, `ActionBus.reopen()`, permanent `ActionBus` closure.
  - HTTP / State / Confirm / TTS / HUD: `screen_tools` capacity exhaustion/recovery + stalled-HTTP daemon subprocess exit, `StateManager.transition_if()` & `wait_idle()` timeout, mouse-release fail-safe between epoch check and `press()`, `ConfirmationGate` cancel during TTS playback + concurrent barrier race, `TTSEngine` queued waiter during failing init + real `stop()` during synth, `BoundedUIQueue` `"close"` under 64-item critical saturation.
- **Test-Duration Variation Explanation:** Consecutive run durations vary slightly (`19.548s`, `20.527s`, `21.477s` after the fresh suite start) primarily because `test_http_worker_bounded_capacity_sdk_timeout_cancel_and_subprocess_exit` spawns a cold Python subprocess importing `google.genai`, `pyautogui`, `numpy`, `mss`, and `PIL`, whose runtime fluctuates with Windows filesystem/import cache warmth.
- **Minor Test Quality Findings:** `L04` (conditional `if co_init.called:` check in `tests/step4/test_queues_and_polling.py:156` and `queue_depth > 0` pre-stop assertion rather than final `fake_kb.events` completion check in `tests/step4/test_os_controller.py:130`).

---

## 13. Newly Discovered Defects

### Medium

- **M01 — `ServiceManager.shutdown()` False `clean=True` During Blocked Startup & Late-Init Leak (`FR06`):** `shutdown()` exits its startup-wait loop upon `wait_deadline` expiry while `self._starting` is still `True` and returns `ShutdownReport(clean=True, ...)` if `to_stop` stops cleanly, ignoring the still-running startup worker; furthermore, once the stalled `svc.start()` later returns and triggers `_rollback_started()`, `shutdown()` short-circuits on `_shutdown_done` without cleaning up resources created after `shutdown()` ran.
- **M02 — `screen_tools.analyze_screen_form()` Leaks Single-Flight Semaphore & Counter on Thread-Start Failure (`N03`, `FR04`):** `_vision_worker_sem.acquire(blocking=False)` and `_outstanding_vision_workers += 1` occur prior to `worker_thread.start()`, which has no `try/except` rollback; a `RuntimeError` during thread start permanently exhausts capacity (`_MAX_OUTSTANDING_VISION_WORKERS = 1`), causing all subsequent calls to fail with `VisionWorkerBusyError`.

### Low (Non-blocking / Eligible for Deferral or Cleanup alongside M01–M02)

- **L01 (`FR01`):** `AudioEngine._close_stream_bounded()` caps `_stream_op_lock` wait at `lock_wait = min(0.05, ...)` (`core/audio_engine.py:449-452, 526-528`), causing `stop(timeout=0.20)` to report `timed_out=True` (`stream_busy_timeout`) even when `stream.start()` completes cleanly in `0.06s–0.15s` within the overall budget; `_listen_loop()` `finally:` (`L415`) uses a fixed `timeout=2.0`. *(Safe fail-conservative behavior; minor false-positive timeout warning.)*
- **L02 (`FR03`):** `core/tools/__init__.py:5` exports `reset_tools_state_for_tests` on the public tools package even though no production path calls it (`tests/step4` can import it directly from `core.tools._guard`). *(Safe hygiene cleanup.)*
- **L03 (`N03`):** `AgentEngine` configures `types.HttpOptions(timeout=timeout_ms)` (`20000` ms) per HTTP round-trip inside `core/agent_engine.py:110-128`, rather than tightening remaining timeout across multi-step AFC loops (`max_steps=5`), so worst-case cumulative AFC duration can exceed `request_timeout_sec`. *(Bounded per request; document or pass remaining budget.)*
- **L04 (`N05`):** Minor test assertion improvements in `tests/step4/test_queues_and_polling.py:156` (unconditional COM verification when mock applies) and `tests/step4/test_os_controller.py:130` (assert `fake_kb.events` completion cleanly instead of only `queue_depth > 0`). *(Existing coverage remains meaningful.)*

---

## 14. Exact Source Paths and Line Numbers

- **M01:**
  - `core/service_manager.py:160-179` (`start_all()` assigning `self._starting_service = None`, setting `cancelled_during`, and calling `_rollback_started()`).
  - `core/service_manager.py:292-324` (`shutdown()` early return on `_shutdown_done` and `while self._starting:` bounded `wait_deadline` exit).
  - `core/service_manager.py:367-373` (`ShutdownReport(clean=(not timed_out_services and not errors), ...)` omitting active startup state).
  - `tests/step4/test_service_lifecycle.py:399-403` (`estop_report = mgr.emergency_stop(source="hotkey")` asserted `clean == True` while `release_svc1.set()` happens afterward).
- **M02:**
  - `core/tools/screen_tools.py:379-409` (`_vision_worker_sem.acquire(blocking=False)`, `_outstanding_vision_workers += 1`, unguarded `worker_thread.start()`).
- **L01–L04:**
  - `L01`: `core/audio_engine.py:415, 449-452, 526-528`.
  - `L02`: `core/tools/__init__.py:5`.
  - `L03`: `core/agent_engine.py:110-128`.
  - `L04`: `tests/step4/test_queues_and_polling.py:156`; `tests/step4/test_os_controller.py:130`.

---

## 15. Reproduction Scenarios and Recommended Fixes

### Reproduction & Fix for M01 (`ServiceManager` Blocked Startup Reporting & Late Rollback)
- **Reproduction:**
  1. Start `ServiceManager.start_all()` in a background thread where `svc1.start()` blocks on an event (`release_svc1`).
  2. Call `estop_report = mgr.emergency_stop(source="hotkey")` while `svc1.start()` is still blocked past `wait_deadline`.
  3. Observe `estop_report.clean == True` and `estop_report.timed_out_services == []` (`tests/step4/test_service_lifecycle.py:399-403`) even though `start_all()` is still running.
  4. Furthermore, if `svc1.start()` finishes *after* `shutdown()` sets `_shutdown_done = True` and initializes late resources before returning `cancelled_during=True`, `_rollback_started()` calls `shutdown()`, hits `_shutdown_done and _last_report is not None` (`L293-294`), and returns without stopping those late resources.
- **Recommended Fix:**
  - Track whether `self._starting` is still active when `wait_deadline` expires in `shutdown()`; if still active, record `"startup_worker"` (or the starting service name) in `timed_out_services` so `report.clean` is `False` (and update `test_service_lifecycle.py:399-403` accordingly).
  - In `start_all()` / `_rollback_started()`, if cancellation occurs after `shutdown()` already captured `to_stop`, ensure any service that completed `start()` late is explicitly stopped via `svc.stop()` rather than skipped by `_shutdown_done`.

### Reproduction & Fix for M02 (`screen_tools.analyze_screen_form()` Semaphore Leak)
- **Reproduction:**
  1. Call `analyze_screen_form(...)` when OS/process thread exhaustion causes `threading.Thread.start()` (`core/tools/screen_tools.py:408`) to raise `RuntimeError`.
  2. `_vision_worker_sem` (`BoundedSemaphore(1)`) was already acquired at `L379` and `_outstanding_vision_workers` incremented at `L401`, while `_worker()` never runs.
  3. Every future call to `analyze_screen_form()` fails permanently with `VisionWorkerBusyError`.
- **Recommended Fix:**
  - Wrap `worker_thread.start()` in `try/except`: on exception, decrement `_outstanding_vision_workers` under `_vision_worker_lock`, call `_vision_worker_sem.release()`, and re-raise. Add a mocked `Thread.start()` failure regression test.

---

## 16. Three Consecutive Automated Test Results

Command: `.\venv\Scripts\python.exe -m unittest discover -s tests/step4 -v`

| Run | Exit Code | Tests Run | Failures | Errors | Skips | Elapsed Time | Result |
|---|---:|---:|---:|---:|---:|---:|---|
| **Run 1** | `0` | 61 | 0 | 0 | 0 | `19.548s` | `OK` |
| **Run 2** | `0` | 61 | 0 | 0 | 0 | `20.527s` | `OK` |
| **Run 3** | `0` | 61 | 0 | 0 | 0 | `21.477s` | `OK` |

Additional automated commands executed on the unmodified Round 2 codebase:
- `.\venv\Scripts\python.exe -m pip check` -> Exit `0` (`No broken requirements found.`)
- `.\venv\Scripts\python.exe -m compileall -q core ui main.py tests/step4` -> Exit `0`
- `.\venv\Scripts\python.exe benchmarks/safe_checks.py` -> Exit `0` (`Ran 4 tests in 0.199s` — `OK`)
- `git diff --check` -> Exit `0` (LF/CRLF working-copy warnings only; zero whitespace/conflict errors)
- `google-genai==3.6.1` AFC schema verification -> Exit `0` (`t_tools_equal True decl_count 11`; cancelled invocation returned `{'status': 'cancelled', 'message': 'Request cancelled due to application shutdown.'}`)

---

## 17. Thread Cleanup Results

Executed the full `tests/step4` suite with post-suite `threading.enumerate()` inspection:
- Exit code: `0` (`Ran 61 tests in 23.818s` — `OK`)
- Output: `LEFTOVER_THREADS [] WAS_SUCCESS True` (zero non-main threads left alive after suite teardown).

---

## 18. Repository Hygiene Assessment

- **Dependencies:** `requirements.txt` and `requirements-baseline-win-py312.txt` remain unmodified; zero new packages installed; `pip check` passes (`0`).
- **Credentials & Build Artifacts:** No credentials, private user settings, virtual environments, caches, or build artifacts staged or added.
- **Step 3 Baseline & Untracked Benchmarks:** `benchmarks/baseline.py`, `benchmarks/feature_template.csv`, `benchmarks/safe_checks.py`, `benchmarks/results/`, and `docs/BASELINE_REPORT.md` remain untouched and unstaged.
- **Roadmap & Reports:** No Step 5+ implementation exists; `docs/ROADMAP.md` keeps Step 4 `In progress`; earlier reports (`STEP_04_INDEPENDENT_REREVIEW_REPORT.md`, `STEP_04_CORRECTIVE_REPORT_R02.md`) are preserved untouched.
- **Project Memory:** Accurately reflects `3/45` closed (`a1752e7`), `A01`/`A02`/`A13` pending live Windows validation, and `B01`/`B02` open. `docs/CODEBASE_AUDIT.md` remains deleted pending explicit user authorization to restore from `7396c21`.

---

## 19. Remaining Limitations

- `core/tools/screen_tools.py` (`fill_screen_form`, `_execute_action`) still calls `pyautogui` directly outside `ActionBus` (deferred to Steps 17/18/29); cancellation aborts between actions/pages/retries, not mid-`pyautogui` call.
- Synchronous `google-genai` HTTP calls in `AgentEngine.run_command()` and `screen_tools.analyze_screen_form()` use finite transport `HttpOptions(timeout=...)` bounds (`20000` ms per request in `AgentEngine`), but an already-blocked socket cannot be preemptively killed mid-packet; daemon HTTP workers exit with the interpreter at shutdown.
- PortAudio (`stream.start`/`stop`/`close`) and Faster-Whisper model loads are non-interruptible C/driver calls; `AudioEngine.stop()` bounds caller wait time via daemon cleanup threads and executes eventual close cleanup in `_listen_loop()` `finally:`, rather than forcibly terminating OS driver threads.
- `OSController._execute()` cannot preempt a blocking third-party `pynput` OS call mid-call; delayed completion executes final held-input release cleanup.

---

## 20. Windows Manual Validation Requirements

Live Windows validation remains pending before Step 4 can be committed or `A01`/`A02`/`A13` closed:
1. Normal startup (`python main.py`) and `--tutorial` completion transition into service startup.
2. Live HUD rendering, temporary status auto-hide timers, mic status badges (`loading` -> `listening` -> `speaking` -> `processing` -> `assistant`), and Settings live sync.
3. Live webcam gesture drag-and-release (`MouseHoldAction`) and voice dictation (`backspace`, `enter`, `delete word`) into Notepad (`A01`, `A02`).
4. `Ctrl + Shift + Q` emergency stop during active mouse drag, TTS playback, and active Gemini tool execution (`A13`).
5. Window close (`WM_DELETE_WINDOW`) during Faster-Whisper loading and during active `screen_tools` capture/confirmation.
6. PyInstaller build & launch verification (`GestureFlow.spec`) and post-Step-4 resource regression check.

---

## 21. Final Verdict

**CHANGES REQUIRED**

While **N01, N02, N04, N05** and all **11/11** original findings (`F01–F11`) are verified fixed and all 61 mocked tests pass cleanly with zero thread leaks, **M01** (`ServiceManager.shutdown()` reporting `clean=True` while `start_all()` is still blocked and skipping late-startup resource cleanup) and **M02** (`screen_tools.analyze_screen_form()` leaking single-flight semaphore capacity if `worker_thread.start()` fails) remain concrete Medium defects. Fix **M01** and **M02**, add/adjust the corresponding regression tests (with optional cleanup of deferred Low items **L01–L04**), re-run the isolated suite, and then proceed to live Windows manual validation before committing Step 4.
