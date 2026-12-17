# GestureFlow — Phase 1, Step 4 Independent Corrective Implementation Re-Review Report

**Date:** 2026-12-16  
**Scope:** Independent corrective implementation re-review of Phase 1, Step 4 (`Event-driven application architecture`), findings `F01–F11`, original requirements `R01–R09` and `V01–V10`, additional requirements `RR01–RR10`, test quality, and repository hygiene.  
**Latest Committed Checkpoint:** `a1752e7` (Phase 0 / Step 3 closed; Step 4 uncommitted).  
**Verdict:** **CHANGES REQUIRED** (9/11 original findings `VERIFIED FIXED`; 2/11 `PARTIALLY FIXED`; 1 High, 2 Medium, 2 Low new/residual findings).

---

## 1. Executive Summary

The corrective implementation resolved **9 of 11** findings from the prior independent review cleanly (`F01`, `F02`, `F03`, `F04`, `F05`, `F06`, `F07`, `F09`, `F11`). Key improvements verified directly in code and tests include:

- **Gemini AFC & Tool Guards (`F01`):** `AgentEngine` wraps all 11 tools in `ALL_TOOLS` via `core/tools/_guard.py` (`guard_tool` with `functools.wraps`), verified directly against `google-genai==3.6.1` (`t_tools` / `FunctionDeclaration.from_callable` / `invoke_function_from_dict_args`) to produce identical schemas and block delayed AFC tool execution when cancelled. Direct callers of `system_tools`, `web_tools`, and `screen_tools` also enforce entry, post-confirmation, and loop-boundary cancellation checks.
- **Confirmation Gate (`F02`):** `ConfirmationGate` now uses per-request `_ConfirmationRequest` instances synchronized under `_state_lock`, separates `cancel_current()` from persistent `cancel(permanent=True)` / `shutdown()`, and eliminates the `cancel()` vs `resolve_from_transcript()` race.
- **OSController & ActionBus Epochs (`F03`, `F09`):** `ActionBus` tracks per-button press-generation epochs (`consume_with_epoch`, `is_epoch_stale`), and `OSController` tracks `_cleanup_needed_after_in_flight` and rechecks cancellation/epoch after `_mouse.press()`, ensuring delayed or fail-safe-raced presses are released.
- **EventBus & StateManager (`F04`, `F05`):** `EventBus.flush()` no longer drains inline out of order from inside callbacks (returning `False` on reentrant callback calls while keeping FIFO order), and `StateManager` rejects transitions before committing when notification capacity or reentrant drain limits are reached.
- **TTS, HUD, and Phase 3 Compatibility (`F06`, `F07`, `F11`):** `AudioEngine._running` compatibility is restored, `TTSEngine` wraps speaker init inside `try/except/finally` and releases COM refs before `CoUninitialize()`, `screen_tools.capture_screen_clean()` aborts when `hide_for_capture()` fails, HUD avoids duplicate subscriptions, and `GestureMapper` receives `hud.get_screen_size()`.

However, re-review uncovered **1 High** regression introduced by the `F08` lock change (**N01**: `AudioEngine._listen_loop()` holds `_stream_op_lock` across the blocking hardware call `stream.start()`, causing `AudioEngine.stop()` to block indefinitely on `_close_stream()` if `stream.start()` stalls, violating RR04), **2 Medium** findings (**N02**: `ServiceManager.start_all()` resetting `reset_tools_cancellation()` outside `_lock` plus global mutable checker replacement risks in `core/tools/_guard.py` and `AgentEngine.reset_cancellation()`; **N03**: non-daemon `ThreadPoolExecutor` accumulation and unset `HttpOptions.timeout` in `analyze_screen_form()`), and **2 Low** findings (**N04**, **N05**).

All 53 tests in `tests/step4` passed across 3 consecutive runs, `benchmarks/safe_checks.py` passed 4/4, `pip check`, `compileall`, and `git diff --check` exited `0`. Step 4 remains **not ready to commit or advance to Step 5** until **N01** (and recommended **N02–N05**) are resolved and live Windows manual validation is executed.

---

## 2. Source Files Inspected

### Modified Production & Entry Files
- `main.py`
- `core/action_bus.py`
- `core/agent_engine.py`
- `core/audio_engine.py`
- `core/confirmation_gate.py`
- `core/gesture_mapper.py`
- `core/os_controller.py`
- `core/state_manager.py`
- `core/tts_engine.py`
- `core/vision_engine.py`
- `core/voice_router.py`
- `core/tools/__init__.py`
- `core/tools/screen_tools.py`
- `core/tools/system_tools.py`
- `core/tools/web_tools.py`
- `ui/hud_app.py`

### New Production Files
- `core/events.py`
- `core/event_bus.py`
- `core/service_manager.py`
- `core/tools/_guard.py`

### Unchanged Callers & Packaging/Config Inspected
- `core/settings_manager.py`, `ui/tutorial_wizard.py`
- `tests/test_phase1.py`, `tests/test_phase2_pointer.py`, `tests/test_phase3_voice.py`, `test_phase7a.py`, `test_phase7b.py`
- `GestureFlow.spec`, `requirements.txt`, `requirements-baseline-win-py312.txt`, `.gitIgnore`

### Tests, Benchmarks, Docs & Memory Inspected
- `tests/step4/__init__.py`, `tests/step4/test_action_bus.py`, `tests/step4/test_event_bus.py`, `tests/step4/test_f01_tools_and_gate.py`, `tests/step4/test_os_controller.py`, `tests/step4/test_queues_and_polling.py`, `tests/step4/test_service_lifecycle.py`, `tests/step4/test_state_manager.py`
- `benchmarks/safe_checks.py`, `benchmarks/baseline.py`, `benchmarks/feature_template.csv`
- `docs/ROADMAP.md`, `docs/PROJECT_INSTRUCTIONS.md`, `docs/ARCHITECTURE.md`, `docs/DATA_FLOW.md`, `docs/BASELINE_REPORT.md`
- `git show 7396c21:docs/CODEBASE_AUDIT.md`
- All 8 files under `project_memory/` (`CURRENT_STATUS.md`, `DECISIONS.md`, `DEVELOPMENT_LOG.md`, `GIT_HISTORY.md`, `KNOWN_ISSUES.md`, `NEXT_STEPS.md`, `PROJECT_CONTEXT.md`, `TEST_RESULTS.md`)

---

## 3. F01–F11 Resolution Table

| ID | Original Finding | Classification | Exact Evidence & Notes |
|---|---|---|---|
| **F01** | Delayed Gemini AFC responses execute tools after `AgentEngine.cancel()` / unguarded `screen_tools` steps | **VERIFIED FIXED** | `core/agent_engine.py:35-37, 103` wraps `ALL_TOOLS` via `core/tools/_guard.py:57-69`; SDK `t_tools()` produces identical `FunctionDeclaration` schemas for all 11 tools and blocks delayed AFC calls. `core/tools/system_tools.py:81-258`, `core/tools/web_tools.py:13-76`, and `core/tools/screen_tools.py:315-685` enforce entry, post-confirm, and loop-boundary cancellation checks. Tested in `tests/step4/test_f01_tools_and_gate.py:33-195`. |
| **F02** | `ConfirmationGate` non-persistent `cancel()` and `cancel()` vs `resolve_from_transcript()` race | **VERIFIED FIXED** | `core/confirmation_gate.py:24-180` introduces per-request `_ConfirmationRequest` and `_state_lock`. `cancel(permanent=True)` / `shutdown()` sets `_permanently_cancelled = True`; `ask()` checks cancellation before speaking, after `tts_engine.speak()`, after `req.done.wait(0.25)`, and after wait; `resolve_from_transcript()` checks `_permanently_cancelled`, `req.waiting`, `req.cancelled`, and `req.done.is_set()` under `_state_lock`. Tested in `tests/step4/test_f01_tools_and_gate.py:196-231`. |
| **F03** | Delayed `OSController` worker completion leaves held mouse button pressed after timeout | **VERIFIED FIXED** | `core/os_controller.py:59, 147-148, 197-198, 291-302, 338-348` adds `_cleanup_needed_after_in_flight`, re-adds/releases held button immediately after `_mouse.press()` if cancelled/stale, and runs `release_held_inputs()` in `_run_loop()` `finally:`. Tested in `tests/step4/test_os_controller.py:185-221`. |
| **F04** | `EventBus.flush()` reentrant inline drain violates subscriber order; `async_dispatch=False` returns early | **VERIFIED FIXED** | `core/event_bus.py:270-316` tracks `_dispatcher_ident`; reentrant `flush()` from inside a subscriber returns `False` on both async and sync modes without draining later events mid-dispatch, while external `flush()` in `async_dispatch=False` waits for `_dispatching` and drains remaining items. Tested in `tests/step4/test_event_bus.py:65-159`. |
| **F05** | `StateManager` drain truncation drops final committed state notification | **VERIFIED FIXED** | `core/state_manager.py:138-176` switches to reject-before-commit when `_pending` is full or reentrant `_current_drain_count >= _max_drain_iterations`, invoking optional `on_transition_rejected` outside lock and keeping `mgr.state` consistent with observer notifications. Tested in `tests/step4/test_state_manager.py:132-189`. |
| **F06** | Removed `AudioEngine._running` breaks `tests/test_phase3_voice.py` | **VERIFIED FIXED** | `core/audio_engine.py:66-67, 389, 421, 441` restores `self._running` synchronized with `_stop_event`. Verified by inspection against `tests/test_phase3_voice.py:43` and mocked test in `tests/step4/test_service_lifecycle.py:187-200`. |
| **F07** | `TTSEngine._worker_loop()` COM/waiter leak on init error; MCI pre-play check missing | **VERIFIED FIXED** | `core/tts_engine.py:215-232, 323-327, 387-456, 475-479` moves `_init_offline_speaker()` inside `try/except/finally`, marks `_failed = True`, drains waiters with `"error"`, clears COM refs (`speaker = sapi_en = sapi_hi = None`) before `CoUninitialize()`, and checks stop/interrupt before MCI `open`/`play`. Tested in `tests/step4/test_queues_and_polling.py:116-172`. |
| **F08** | `AudioEngine` stream-start TOCTOU, unsynchronized `_off_emitted`/`_model`, untracked partial threads | **PARTIALLY FIXED** | `_off_emitted` (`core/audio_engine.py:107-111`), `_model` capture (`core/audio_engine.py:138-140, 391-392`), and `_partial_thread` tracking/joining (`core/audio_engine.py:208-215, 463-468`) are fixed. **However**, holding `_stream_op_lock` across `stream.start()` (`core/audio_engine.py:253-263`) causes `_close_stream()` in `stop()` (`core/audio_engine.py:409, 448`) to block unboundedly if `stream.start()` stalls (**N01**). |
| **F09** | `ActionBus` `handle_release_failsafe` vs already-popped `MouseHoldAction(pressed=True)` race | **VERIFIED FIXED** | `core/action_bus.py:103, 128-137, 233-235, 299-315, 337-338` and `core/os_controller.py:229-242, 279-281, 308-311, 331-348` implement per-button epochs and post-`press()` stale recheck. Tested in `tests/step4/test_os_controller.py:223-261`. |
| **F10** | `_emergency_triggered` non-atomic race and `main.py` hotkey path bypassing `ServiceManager` | **PARTIALLY FIXED** | `main.py:136` and `core/service_manager.py:224-247` cleanly route hotkey emergency stops through `ServiceManager.request_emergency_stop_from_hotkey()`. **However**, `OSController.trigger_emergency_stop()` (`core/os_controller.py:190-191`) still checks/sets `_emergency_triggered` without a lock, and hotkey press emits two `EmergencyStopEvent`s (**N04**). |
| **F11** | `screen_tools` ignores `hide_for_capture()` `False`; duplicate HUD subscriptions; transient `tk.Tk()` | **VERIFIED FIXED** | `core/tools/screen_tools.py:165-172` aborts on `hide_for_capture() is False`; `ui/hud_app.py:312-316` subscribes only via `EventBus` when present (`main.py:128` passes `on_mic_state=None`); `ui/hud_app.py:321-323` and `main.py:101` reuse HUD Tk screen dimensions. |

---

## 4. Original R01–R09 Verification Table

| ID | Original Design Correction | Status | Verification Summary |
|---|---|---|---|
| **R01** | Strictly bounded `ActionBus`, tail `MoveAction` coalescing, release fail-safe & stale-press purge | **PASS** | `core/action_bus.py` enforces strict capacity (`1`, `2`, `200`), tail-only `MoveAction` coalescing, critical preservation, and press-epoch tracking (`F09` resolved). |
| **R02** | `OSController` cancellation gate, quiesce, tracked-input release, no hotkey self-join | **PASS (minor N04)** | Delayed worker completion cleanup (`F03`) and hotkey routing (`F10`) work; minor non-atomic `_emergency_triggered` remains (`N04`). |
| **R03** | `EventBus` critical saturation rejection without recursive overload event and deadlock-safe `flush()` | **PASS** | Non-recursive saturation and FIFO-preserving `flush()` (`F04`) verified. |
| **R04** | `StateManager` single draining owner with bounded pending depth | **PASS** | Reject-before-commit (`F05`) preserves ordering and observer convergence. |
| **R05** | `ServiceManager` partial-init cleanup, startup rollback, bounded idempotent shutdown, timeout/error reporting | **PASS** | Verified in `core/service_manager.py` and `tests/step4/test_service_lifecycle.py` (note `N02` race on `reset_tools_cancellation()`). |
| **R06** | HUD `CaptureHideRequest` timeout cancellation and waiter release | **PASS** | Verified in `ui/hud_app.py:55-86, 213-224, 352-370, 425-434`. |
| **R07** | TTS bounded queue with waiter release | **PASS** | Verified in `core/tts_engine.py`, including init failure waiter release (`F07`). |
| **R08** | `VoiceRouter` / `AgentEngine` / `screen_tools` shutdown guards with documented boundaries | **PASS (minor N02/N03)** | `F01` and `F02` resolved; `N02` reset race and `N03` non-daemon executor workers noted. |
| **R09** | Zero new dependencies; untracked benchmark files preserved untouched | **PASS** | Zero new packages; `benchmarks/` untracked files and Step 3 results untouched. |

---

## 5. V01–V10 Verification Table

| ID | Area | Status | Notes |
|---|---|---|---|
| **V01** | EventBus reentrant flush | **PASS** | Reentrant `flush()` returns `False` on dispatcher/sync callback threads; strict FIFO subscriber order preserved. |
| **V02** | StateManager drain limits | **PASS** | Reject-before-commit prevents silent transition drops or observer divergence. |
| **V03** | Emergency-stop execution races | **PASS** | Pre-start dequeue cancel, in-flight press, exception cleanup, repeated stop, and delayed-completion cleanup (`F03`) all release held inputs. |
| **V04** | Gemini tool execution cancellation | **PASS** | Guarded wrappers + internal tool checks block delayed AFC calls and direct calls; non-interruptible HTTP/PyAutoGUI mid-call limits documented. |
| **V05** | Audio initialization shutdown race | **FAIL (N01)** | Stream creation during stop is serialized, **but** `_stream_op_lock` held across `stream.start()` allows unbounded hang in `stop()` (`N01`). |
| **V06** | HUD rendering and capture behavior | **PASS** | Idle rendering removal preserves caption expiry/badges; `"close"` persists under critical saturation; expired `CaptureHideRequest` cannot hide HUD later; Tk stays on main thread. |
| **V07** | EventBus service lifecycle | **PASS** | Started in `start_all()`, stopped with bounded timeout in `shutdown()` and startup rollback (`test_partial_startup_failure_...`). |
| **V08** | TTS cancellation | **PASS** | Bounded rejection, waiter release, init-failure COM/waiter cleanup (`F07`), and pre-MCI stop checks verified. |
| **V09** | Confirmation cancellation | **PASS** | Persistent shutdown cancel (`F02`), `cancel_current()`, and lock-protected `resolve_from_transcript()` verified. |
| **V10** | ActionBus release fail-safe | **PASS** | Capacities `1`/`2`/`200`, tail coalescing, safe eviction, stale press purge, and press-epoch rejection (`F09`) verified. |

---

## 6. RR01–RR10 Verification Table

| ID | Targeted Requirement | Status | Verification Evidence |
|---|---|---|---|
| **RR01** | Gemini AFC tool wrapper correctness | **PASS** | Inspected `google.genai._automatic_function_calling_util.parse_function_declaration_json_schema`, `_transformers.t_tools`, and `_extra_utils.get_function_map`/`get_function_response_parts`/`invoke_function_from_dict_args` (`google-genai==3.6.1`). Executed `t_tools(c, ALL_TOOLS) == t_tools(c, agent._guarded_tools)` (`True`, 11 declarations) and verified cancelled `invoke_function_from_dict_args` returns `{'status': 'cancelled', ...}`. |
| **RR02** | Cancellation reset safety | **PARTIAL PASS (N02)** | `ConfirmationGate` has no reset and `cancel(permanent=True)` is irreversible (`F02`). **However**, `ServiceManager.start_all()` (`core/service_manager.py:114`) calls `reset_tools_cancellation()` *outside* `self._lock`, creating a race if `shutdown()`/`emergency_stop()` runs right after lock release; `AgentEngine.reset_cancellation()` (`core/agent_engine.py:54-55`) also clears `_cancelled` unconditionally without checking shutdown state. |
| **RR03** | Global tool cancellation checker | **PARTIAL PASS (N02)** | Thread-safe under `_lock` and `_cancel_event`; multiple `AgentEngine` instances isolate per-instance `_cancelled` via `extra_checker`. **However**, `set_tools_cancellation_checker()` (`core/tools/_guard.py:10-16`) silently overwrites an active non-None checker and clears `_cancel_event` when passed `None`, and module globals (`_confirmation_gate`, `screen_tools` globals) remain shared state. |
| **RR04** | Audio lifecycle locking | **FAIL (N01)** | `_running` compatibility, single `"off"` emission, `_state_lock` model capture, and `_partial_thread` tracking work; **however**, `_listen_loop()` (`core/audio_engine.py:253-263`) holds `_stream_op_lock` across `stream.start()`, causing `stop()` -> `_close_stream()` (`core/audio_engine.py:409, 448`) to wait unboundedly if `stream.start()` blocks. |
| **RR05** | Mouse press generation safety | **PASS** | Verified full epoch lifecycle across `ActionBus` and `OSController`: even if release fail-safe fires between epoch check (`os_controller.py:331`) and `_mouse.press()` (`os_controller.py:336`), post-press recheck (`os_controller.py:338-348`) re-tracks and releases the button; subsequent legitimate presses carry incremented epochs and succeed (`StatefulFakeMouse` verified). |
| **RR06** | Timed-out HTTP worker accumulation | **PARTIAL PASS (N03)** | `analyze_screen_form()` (`core/tools/screen_tools.py:362-392`) uses `pool.shutdown(wait=False, cancel_futures=True)` so callers unblock and cancel checks prevent further retries. **However**, `ThreadPoolExecutor` threads are **non-daemon** (can accumulate up to `max_retries=3` per call and block interpreter `atexit` exit if socket hangs) and `types.HttpOptions.timeout` is unset. |
| **RR07** | StateManager transition rejection | **PASS** | `set_state()` / `transition_if()` callers (`core/voice_router.py:161, 170, 174, 186`) do not cache state independently and re-read authoritative `state_manager.state`; emergency-stop safety bypasses `StateManager`. |
| **RR08** | Emergency-stop callback responsiveness | **PASS (minor N04)** | Hotkey calls `ServiceManager.request_emergency_stop_from_hotkey()` (`main.py:136`), triggering immediate synchronous cancellations, single `ServiceManagerEmergencyShutdown` daemon thread, no hotkey self-join, `reason="emergency_stop"`, and Tk close via `hud.request_close()` queue. Minor: duplicate `EmergencyStopEvent` and unlocked `_emergency_triggered` (`N04`). |
| **RR09** | Test preservation and quality | **PARTIAL PASS (N05)** | All 40 original scenarios are preserved or strengthened (53 total; 1 timeout/error pair combined in `test_service_lifecycle.py`), except `test_audio_init_completes_after_shutdown_requested` (`model_factory` block) was replaced by the `stream_factory` race test. Minor white-box/coverage gaps remain (`N05`). |
| **RR10** | Missing audit documentation | **VERIFIED** | `git show 7396c21:docs/CODEBASE_AUDIT.md` confirms the 35-line Step 1 audit document (A01–A16 baseline) was created in `7396c21` and deleted in `963e847`. Restoring it preserves the `A01–A16` reference target cited in `project_memory/KNOWN_ISSUES.md` and `PROJECT_CONTEXT.md`. |

---

## 7. Newly Discovered Defects Classified by Severity

- **N01 (High):** `AudioEngine` holds `_stream_op_lock` across blocking hardware call `stream.start()`, risking unbounded `stop()` hang (`RR04`, `V05`, `F08`).
- **N02 (Medium):** `ServiceManager.start_all()` calls `reset_tools_cancellation()` outside `self._lock`, plus unconditional `AgentEngine.reset_cancellation()` and silent replacement/clear in `set_tools_cancellation_checker()` (`RR02`, `RR03`).
- **N03 (Medium):** `screen_tools.analyze_screen_form()` spawns non-daemon `ThreadPoolExecutor` workers on timeout without an `HttpOptions.timeout` bound (`RR06`).
- **N04 (Low):** `OSController.trigger_emergency_stop()` non-atomic `_emergency_triggered` check-then-set and duplicate `EmergencyStopEvent` publication on hotkey stop (`F10`, `RR08`).
- **N05 (Low):** Remaining regression test gaps in `tests/step4/` (`transition_if()`, `clear_pending(preserve_releases=True)`, `blocked model_factory` race, concurrent `ConfirmationGate` speak/cancel, queued-waiter TTS init failure, and `close` under 64-item critical UI saturation) (`RR09`).

---

## 8. Exact File Paths and Line Numbers

- **N01:** `core/audio_engine.py:253-263` (`with self._stream_op_lock:` wrapping `stream.start()`), `core/audio_engine.py:408-413` (`_close_stream` acquiring `_stream_op_lock`), `core/audio_engine.py:448` (`stop()` calling `_close_stream()` before `worker.join()`).
- **N02:** `core/service_manager.py:109-114` (`reset_tools_cancellation()` outside `with self._lock:`), `core/agent_engine.py:54-55` (`reset_cancellation()`), `core/tools/_guard.py:10-26` (`set_tools_cancellation_checker()`).
- **N03:** `core/tools/screen_tools.py:341-392` (`_call_api()` without `http_options` timeout and `ThreadPoolExecutor(max_workers=1)` non-daemon worker).
- **N04:** `core/os_controller.py:190-191, 217-221` and `core/service_manager.py:228`.
- **N05:** `tests/step4/test_state_manager.py`, `tests/step4/test_action_bus.py`, `tests/step4/test_os_controller.py:130`, `tests/step4/test_queues_and_polling.py:54-68, 116-172`, `tests/step4/test_service_lifecycle.py:186-253`, `tests/step4/test_f01_tools_and_gate.py:206-220`.

---

## 9. Reproduction Scenarios

### N01 — Unbounded `AudioEngine.stop()` Hang During Stalled `stream.start()`
1. Inject a `stream_factory` returning a stream whose `start()` blocks on an event (simulating a hung PortAudio/WASAPI device open).
2. Call `audio.start()` and wait until `stream.start()` is entered inside `with self._stream_op_lock:` (`core/audio_engine.py:253-263`).
3. Call `audio.stop(timeout=0.5)`.
4. `stop()` enters `_close_stream()` at line 448 and blocks forever at line 409 (`with self._stream_op_lock:`), never reaching `worker.join(timeout=remaining)` at line 458.

### N02 — `reset_tools_cancellation()` Race in `ServiceManager.start_all()` & Checker Overwrite
1. Thread A enters `ServiceManager.start_all()`, passes line 110, sets `self._starting = True`, and releases `self._lock` at line 113.
2. Thread B calls `ServiceManager.emergency_stop()`, which sets `_cancel_requested` and calls `trigger_tools_cancellation()` (`_cancel_event.set()`).
3. Thread A resumes at line 114 and calls `reset_tools_cancellation()`, clearing `_cancel_event`. (In `main.py`, the registered `lambda: service_mgr.is_shutting_down` checker still fails closed, unless replaced or unregistered via `set_tools_cancellation_checker()`.)

### N03 — Non-Daemon `ThreadPoolExecutor` Workers in `analyze_screen_form()`
1. Call `analyze_screen_form(..., max_retries=3, timeout_sec=0.3)` while the network socket hangs indefinitely.
2. Three separate `ThreadPoolExecutor(max_workers=1)` instances are created and left running as non-daemon threads (`pool.shutdown(wait=False)`).
3. While the caller returns `VisionAPIUnavailableError` promptly, 3 non-daemon threads remain alive and can block Python `atexit` shutdown (`concurrent.futures.thread._python_exit`) until the OS/SDK socket closes.

---

## 10. Recommended Fixes

1. **Fix N01 (`core/audio_engine.py`):** Remove `_stream_op_lock` from enclosing the blocking `stream.start()` call (or acquire `_stream_op_lock` in `_close_stream(timeout=...)` with a bounded timeout during `stop()`). Specifically: assign `self._stream = stream` under `_state_lock` only if `not _stop_event.is_set() and self._accepting_stream`, release `_state_lock`, call `stream.start()` without holding locks, and immediately re-check `self._stop_event.is_set()` afterward (closing via `_close_stream()` if cancelled during `stream.start()`). Keep `_safe_close_stream_obj` idempotent and ensure `stop()` never blocks indefinitely on a hung driver call.
2. **Fix N02 (`core/service_manager.py`, `core/tools/_guard.py`, `core/agent_engine.py`):**
   - Call `reset_tools_cancellation()` inside `with self._lock:` in `ServiceManager.start_all()` before releasing the lock.
   - In `set_tools_cancellation_checker()`, disallow silently overwriting an already-registered non-None checker (or log/raise unless explicitly cleared via a dedicated test helper), and avoid clearing `_cancel_event` inside `set_tools_cancellation_checker(None)`.
   - In `AgentEngine.reset_cancellation()`, refuse reset when `is_tools_cancelled()` is already `True`.
3. **Fix N03 (`core/tools/screen_tools.py`):** Configure `http_options=types.HttpOptions(timeout=...)` on `GenerateContentConfig` (if appropriate for `google-genai==3.6.1`) and/or use a daemon `threading.Thread` wrapper in `analyze_screen_form()` so stalled HTTP sockets cannot block interpreter shutdown at `atexit`, while documenting the socket-thread limitation.
4. **Fix N04 (`core/os_controller.py`, `core/service_manager.py`):** Protect `already_triggered` check-and-set in `OSController.trigger_emergency_stop()` with a lock, and avoid double-publishing `EmergencyStopEvent` when `ServiceManager` triggers or handles the controller stop.

---

## 11. Missing Regression Tests

1. **`AudioEngine` blocking `stream.start()` timeout (`N01`):** Test that `audio.stop(timeout=0.2)` returns `False` (`worker_timed_out=True`) within ~0.2s rather than hanging when `stream.start()` blocks on a `threading.Event`.
2. **`StateManager.transition_if()` & `wait_idle()` timeout:** Add explicit positive/negative `transition_if()` CAS tests and `wait_idle(timeout=0.05)` returning `False` while a listener is blocked.
3. **`ActionBus` `clear_pending(preserve_releases=True)` & `reopen()`:** Verify non-release items are removed while `MouseHoldAction(pressed=False)` is preserved, and `reopen()` restores publishing.
4. **`OSController` failsafe between epoch check and `press()`:** Synchronize `handle_release_failsafe()` specifically between `is_epoch_stale` and `self._mouse.press()` (via a test hook) and verify `StatefulFakeMouse.pressed_buttons == set()`.
5. **`ConfirmationGate` concurrent `tts_engine.speak()` + `cancel()` & thread race:** Cancel while `tts_engine.speak()` is blocked, and run barrier-synchronized concurrent `cancel()` + `resolve_from_transcript("yes")`.
6. **`TTSEngine` queued caller during failing init & real `stop()` during synth:** Enqueue a `speak(block=True)` caller while `_init_offline_speaker()` is paused, then fail init and verify caller receives `"error"`; call `tts.stop()` from a thread rather than setting `tts._stopping = True` directly.
7. **`AudioEngine` blocked `model_factory` test restoration:** Restore the separate test for `stop()` while `WhisperModel` loading is blocked alongside the `stream_factory` race test.
8. **`BoundedUIQueue` `"close"` under 64-item critical saturation:** Fill `BoundedUIQueue` with critical items and verify `put("close")` sets `consume_close_requested() == True`.

---

## 12. Actual Automated Test Outputs

All commands were executed after all reported edits, with zero modifications made during review:

- **`.\venv\Scripts\python.exe -m pip check`**
  - Exit code: `0`
  - Output: `No broken requirements found.`
- **`.\venv\Scripts\python.exe -m compileall -q core ui main.py tests/step4`**
  - Exit code: `0` (`compileall_exit=0`)
- **`git diff --check`**
  - Exit code: `0` (`git_diff_check_exit=0`; CRLF/LF working-copy warnings only, zero whitespace/conflict errors)
- **`.\venv\Scripts\python.exe benchmarks/safe_checks.py`**
  - Exit code: `0` (`safe_checks_exit=0`)
  - Output: `Ran 4 tests in 0.173s — OK` (`test_bus`, `test_overflow_current_behavior`, `test_state`, `test_syntax`)
- **`google-genai==3.6.1` AFC Schema Verification**
  - Exit code: `0`
  - Output: `t_tools_equal True decl_count 11` and `cancelled_invoke {'status': 'cancelled', 'message': 'Request cancelled due to application shutdown.'}`

---

## 13. Three Consecutive Test-Run Results

Command: `.\venv\Scripts\python.exe -m unittest discover -s tests/step4 -v`

| Run | Exit Code | Tests Run | Failures | Errors | Skips | Elapsed Time | Result |
|---|---:|---:|---:|---:|---:|---:|---|
| **Run 1** | `0` | 53 | 0 | 0 | 0 | `7.536s` | `OK` |
| **Run 2** | `0` | 53 | 0 | 0 | 0 | `7.556s` | `OK` |
| **Run 3** | `0` | 53 | 0 | 0 | 0 | `8.612s` | `OK` |

*(Note: All 53 tests mock hardware, OS input, Tkinter display, SAPI5/TTS playback, Whisper/PortAudio, and Gemini HTTP calls. Before-fix failures of the original 40-test implementation were verified by direct code inspection during the initial review, not by executing the unpatched codebase here.)*

---

## 14. Repository Hygiene Assessment

- **Dependencies:** `requirements.txt` and `requirements-baseline-win-py312.txt` are unmodified; zero new packages installed; `pip check` exits `0`.
- **Staged/Untracked Artifacts:** `git diff --staged --stat` is empty. No `.env`, API keys, `user_settings.json`, model downloads, or `venv`/`build`/`dist` artifacts are staged.
- **Step 3 Baseline & Untracked Benchmark Files:** `benchmarks/baseline.py` (2166 bytes), `benchmarks/feature_template.csv` (21 bytes), `benchmarks/safe_checks.py` (1062 bytes), `benchmarks/results/`, and `docs/BASELINE_REPORT.md` remain untouched and unstaged.
- **Roadmap & Project Memory:** No Step 5+ implementation exists; `docs/ROADMAP.md` marks Step 4 `In progress`; `project_memory/` accurately records `3/45` closed, `A01`/`A02`/`A13` pending live Windows validation, `B01`/`B02` open, and no fabricated hashes/results.

---

## 15. Audit Documentation Restoration Recommendation

`git show 7396c21:docs/CODEBASE_AUDIT.md` confirms the Step 1 audit document (35 lines, recording `A01–A16`) was created in `7396c21` and deleted in `963e847` when `docs/` was reorganized. Because `project_memory/KNOWN_ISSUES.md` and `project_memory/PROJECT_CONTEXT.md` explicitly reference `A01–A16 in docs/CODEBASE_AUDIT.md`, restoring it (with explicit user approval) preserves historical traceability.

**Recommended restoration procedure (when authorized, without altering commit history):**
```powershell
git checkout 7396c21 -- docs/CODEBASE_AUDIT.md
```
Review `git status` and commit alongside the Step 4 documentation/memory update (or as a dedicated `docs: restore Step 1 codebase audit reference` commit).

---

## 16. Remaining Windows Validation Requirements

Before formally closing Step 4 and closing `A01`, `A02`, and `A13`, live Windows validation is still required for:
1. `python main.py` startup (normal mode and `--tutorial` wizard transition into engine startup).
2. Live HUD pill rendering, caption auto-hide timers, mic state badges (`loading` → `listening` → `speaking` → `processing` → `assistant`), and Settings live sync.
3. Live webcam gesture drag-and-release (`MouseHoldAction`) and voice dictation (`backspace`, `enter`, `delete word`) into Notepad (`A01`, `A02`).
4. `Ctrl + Shift + Q` emergency stop during active mouse drag, TTS playback, and active Gemini tool execution (`A13`).
5. Window close (`WM_DELETE_WINDOW`) during Faster-Whisper loading and during active `screen_tools` capture/confirmation.
6. PyInstaller bundle build & launch check (`GestureFlow.spec`) and post-Step-4 resource sanity check.

---

## 17. Known Limitations

- `core/tools/screen_tools.py` (`fill_screen_form`, `_execute_action`) still executes `pyautogui` calls directly outside `ActionBus` (deferred to Steps 17/18/29); cancellation aborts between actions/pages/retries, not mid-`pyautogui` call.
- `AgentEngine.run_command()` and `screen_tools.analyze_screen_form()` perform synchronous `google-genai` HTTP calls that cannot be forcibly aborted mid-socket; AFC tool wrappers, post-call checks, and `pool.shutdown(wait=False)` unblock callers while leaving in-flight HTTP threads until socket completion.
- `OSController._execute()` cannot preempt a blocking third-party `pynput` OS call mid-call; delayed completion triggers final `release_held_inputs()`.

---

## 18. Final Verdict

**CHANGES REQUIRED** — Fix **N01** (`AudioEngine._stream_op_lock` across blocking `stream.start()`), address **N02** (`ServiceManager.start_all()` reset race and `_guard.py` checker protection) and **N03** (non-daemon executor / HTTP timeout documentation or bound), add the missing regression tests (**N05**), re-run the isolated suite, and complete live Windows manual validation before committing Step 4 or starting Step 5.
