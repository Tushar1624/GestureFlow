# GestureFlow — Phase 1, Step 4 Corrective Implementation Report (Round 3)

**Date:** 2026-12-16  
**Branch / Base Commit:** `main` at `a1752e7` (Phase 0 / Step 3 closed; 3/45 major steps closed; Step 4 uncommitted)  
**Scope:** Targeted Round 3 resolution of Medium blocking findings **`M01`** and **`M02`** (completing **`N03`**) and Low findings **`L01–L04`** from `docs/reports/STEP_04_INDEPENDENT_REREVIEW_REPORT_R02.md`, preserving all verified fixes (`F01–F11`, `N01–N02`, `N04–N05`).  
**Corrective Verdict:** Ready for targeted independent re-review (Windows manual validation still pending before formal Step 4 closure or Step 5 start).

---

## 1. Executive Summary

Following the second independent re-review (`docs/reports/STEP_04_INDEPENDENT_REREVIEW_REPORT_R02.md`), which verified **`11/11` original `F01–F11`** and **`N01, N02, N04, N05`** (`N03` partial), both blocking Medium findings (**`M01`**, **`M02`**) and the localized Low items (**`L02–L04`**, with **`L01`** deferred with justification) have been addressed cleanly without adding dependencies, rewriting the Step 4 architecture, or introducing Step 5+ work:

- **`M01` (`ServiceManager` shutdown accuracy & late-startup cleanup):** `ServiceManager.shutdown()` now tracks outstanding startup state (`_starting`, `_pending_late_startup`, `_late_cleanup_in_progress`, `_pending_late_service_name`), returns **`clean=False`** identifying the stalling service (or `"startup_worker"`) whenever startup fails to quiesce by `wait_deadline`, never calls `stop()` concurrently with an in-flight `start()`, delegates single-owner cleanup to `start_all()` once `to_stop` snapshot ownership passes, cleans up both late-created resources and post-shutdown partial-init exceptions, and refreshes `last_shutdown_report` / `has_pending_cleanup` / `wait_for_late_cleanup()` once settled while preserving earlier returned `ShutdownReport` objects as immutable historical snapshots.
- **`M02` (`screen_tools.analyze_screen_form()` HTTP admission rollback):** Wrapped `threading.Thread(...)` construction and `worker_thread.start()` in `try/except` with an idempotent per-attempt `_release_worker_slot()` guard (`release_lock` + `capacity_released` + `worker_counted`) so launch failures roll back `_outstanding_vision_workers` and release `_vision_worker_sem` exactly once without leaking semaphore capacity or creating negative counts.
- **`L01–L04`:** Retained conservative `AudioEngine` `50ms` `_stream_op_lock` slice (`L01`, deferred with justification to Steps 8–12); removed unnecessary `reset_tools_state_for_tests` re-export from `core/tools/__init__.py` (`L02`); documented per-request `HttpOptions(timeout=ms)` scope vs cumulative AFC loop wall-clock time in `AgentEngine` (`L03`); and strengthened COM init/uninit assertions (`test_queues_and_polling.py`) and full ordered keyboard event assertions (`test_os_controller.py`) (`L04`).

---

## 2. M01 and M02 Resolution Table

| ID | Priority | Finding | Resolution | Status |
|---|---|---|---|---|
| **M01** | Medium | `ServiceManager.shutdown()` could return `clean=True` while `start()` remained blocked past `wait_deadline`, and `_rollback_started()` could short-circuit on `_shutdown_done` leaving late-created startup resources active | Added `_shutdown_snapshot_taken`, `_pending_late_startup`, `_late_cleanup_in_progress`, and `_pending_late_service_name`; blocked startup returns `clean=False` naming the stalled service; single-owner `_perform_late_service_cleanup()` cleans late normal/partial-exception completions outside `_lock`; added `has_pending_cleanup` and `wait_for_late_cleanup()`; corrected `test_service_lifecycle.py` | **FIXED** |
| **M02** | Medium | `screen_tools.analyze_screen_form()` acquired `_vision_worker_sem` and incremented `_outstanding_vision_workers` before unguarded `worker_thread.start()`, leaking capacity permanently if thread launch raised *(completes `N03`)* | Added per-attempt `release_lock`, `capacity_released`, and `worker_counted` inside `_release_worker_slot()`, wrapped `threading.Thread(...)` + `worker_thread.start()` in `try/except` rollback, and kept exact-once cleanup on normal worker completion | **FIXED** |

---

## 3. Exact Root Causes

1. **Root Cause of `M01`:**
   - In `core/service_manager.py`, when `while self._starting:` exited at `wait_deadline`, `shutdown()` unconditionally moved `self._starting_service` into `to_stop` and cleared `self._starting_service = None` without recording that `self._starting` was still `True`. If `svc.stop()` returned `True` while `svc.start()` remained blocked, `ShutdownReport.clean` evaluated to `True` with empty `timed_out_services`.
   - Furthermore, once `shutdown()` set `self._shutdown_done = True` and `self._last_report`, late completion of `start_all()` set `cancelled_during = True` and called `_rollback_started()`, which immediately hit `if self._shutdown_done and self._last_report is not None: return self._last_report` and bypassed stopping resources created after `shutdown()`'s snapshot.
2. **Root Cause of `M02`:**
   - In `core/tools/screen_tools.py`, `_vision_worker_sem.acquire(blocking=False)` and `_outstanding_vision_workers += 1` ran before `threading.Thread(...)` creation and `worker_thread.start()`, while `_vision_worker_sem.release()` and the counter decrement lived solely inside `_worker()`'s `finally:` block. Any exception from `threading.Thread()` or `worker_thread.start()` prevented `_worker()` from executing, leaving `_vision_worker_sem` permanently exhausted (`VisionWorkerBusyError` forever) and `_outstanding_vision_workers` stuck at `1`.

---

## 4. Exact Source Paths and Line Numbers

- **`core/service_manager.py` (`M01`):**
  - `L65-L71`: `_shutdown_snapshot_taken`, `_pending_late_startup`, `_pending_late_service_name`, `_late_cleanup_in_progress`, `_late_stopped_services`, `_late_timed_out_services`, `_late_errors`.
  - `L88-L108`: `has_pending_cleanup` property, updated `last_shutdown_report` docstring, and `wait_for_late_cleanup(timeout=...)`.
  - `L153-L245`: `start_all()` cancellation/snapshot checks, late failure ownership handoff (`take_late_ownership` at `L181-L190`), late normal-completion ownership handoff (`L203-L210`), skipping post-cancel `ServiceStartedEvent` (`L216-L223`), and `finally:` late cleanup invocation outside `_lock` (`L227-L245`).
  - `L261-L333`: `_perform_late_service_cleanup()` and `_refresh_report_after_late_cleanup_locked()`.
  - `L426-L574`: `shutdown()` snapshot semantics docstring, escalation preservation (`L441-L474`), `_shutdown_snapshot_taken` + `_pending_late_startup` tracking (`L485-L493`), and locked final report construction merging late state (`L537-L567`).
- **`core/tools/screen_tools.py` (`M02`):**
  - `L384-L424`: `release_lock`, `capacity_released`, `worker_counted`, `_release_worker_slot()`, `_worker()` calling `_release_worker_slot()`, and `try/except` rollback around `threading.Thread(...)` + `worker_thread.start()`.
- **`core/tools/__init__.py` (`L02`):**
  - `L1-L7`: Removed `reset_tools_state_for_tests` re-export.
- **`core/agent_engine.py` (`L03`):**
  - `L29-L30`: Documented per-HTTP-request `types.HttpOptions(timeout=ms)` scope vs cumulative multi-step AFC duration.
- **`tests/step4/` (`M01`, `M02`, `L02`, `L04`):**
  - `tests/step4/test_service_lifecycle.py`: `L19`, `L385-L580` (`test_service_manager_startup_vs_emergency_stop_race_and_single_lifecycle`, `test_blocked_startup_bounded_shutdown_late_resource_cleanup_and_late_failure`).
  - `tests/step4/test_f01_tools_and_gate.py`: `L19`, `L246-L315` (`test_http_worker_admission_rollback_on_thread_constructor_and_start_failures`).
  - `tests/step4/test_queues_and_polling.py`: `L12`, `L156-L157`.
  - `tests/step4/test_os_controller.py`: `L130-L157`.

---

## 5. Implementation Decisions

1. **Single-owner handoff in `ServiceManager` rather than concurrent `stop()` with in-flight `start()`**: Stopping a service that has not finished `start()` is delegated exclusively to `start_all()` once `shutdown()` captures `to_stop` (`_shutdown_snapshot_taken = True`), avoiding unsafe parallel `start()`/`stop()` calls on the same service and eliminating duplicate `stop()` invocations.
2. **Per-attempt idempotent `_release_worker_slot()` in `screen_tools.py`**: Using a local `release_lock` + `capacity_released` boolean + `worker_counted` flag ensures `BoundedSemaphore(1)` cannot suffer double-release `ValueError` and `_outstanding_vision_workers` cannot go negative regardless of whether constructor failure, `Thread.start()` failure, or normal `_worker()` completion occurs.
3. **Retain `AudioEngine` `50ms` lock-wait slice (`L01`)**: Preserves proven strict shutdown latency (`0.2030s–0.2190s` under `timeout=0.20`) without introducing new locking complexity right before Phases 2 audio refactoring (`Steps 8–12`).

---

## 6. Startup and Cleanup Ownership Semantics

- **Within `wait_deadline` (normal or fast-aborting startup):** `start_all()` finishes the active service (`self._starting_service` appended to `self._started_services` or cleaned up on exception via `_cleanup_failed_service`), sets `_starting = False`, and wakes `shutdown()` before `_shutdown_snapshot_taken` becomes `True`. `shutdown()` owns reverse-order cleanup of all started services once.
- **After `wait_deadline` expires with `self._starting == True`:**
  1. `shutdown()` snapshots only already-completed `_started_services` into `to_stop` (stopping them in reverse order + stopping `_event_bus`), sets `_shutdown_snapshot_taken = True`, marks `_pending_late_startup = True` and `_pending_late_service_name`, and returns `clean=False` within its bounded deadline without calling `stop()` on the still-starting service.
  2. When the stalled `svc.start()` later returns normally (even after creating late resources) OR raises after partial resource allocation, `start_all()` detects `_shutdown_snapshot_taken` / `_shutting_down` under `_lock`, takes sole cleanup ownership (`_late_cleanup_in_progress = True`), exits the service loop so no subsequent service starts, and executes `_perform_late_service_cleanup(svc)` **outside `_lock`** exactly once.
  3. Permanent cancellation (`_cancel_requested`, `trigger_tools_cancellation()`, permanent `ActionBus.close(permanent=True)`, permanent `ConfirmationGate`/`AgentEngine` cancellation) remains irreversible throughout and prevents any future `start_all()`.

---

## 7. `ShutdownReport` Semantics

- Every `ShutdownReport` returned by `shutdown()` / `emergency_stop()` is an **immutable historical snapshot** (`@dataclass(frozen=True)`) reflecting the lifecycle state observed when that call returned.
  - Thus `r1` returned while startup is still blocked retains `r1.clean == False` and `r1.timed_out_services` containing the stalling startup service name (or `"startup_worker"`).
  - Subsequent `shutdown()` calls while startup or late cleanup remain pending continue returning `clean=False` rather than a premature `clean=True`.
- **Subsequent cleanup completion exposure:** When `_perform_late_service_cleanup(svc)` finishes outside `_lock`, it updates state under `_lock` and builds a fresh `ShutdownReport` stored in `self._last_report` (preserving `emergency_stop` reason if escalated), waking any waiters on `_cond`. Callers observe settled completion via:
  - `mgr.has_pending_cleanup` (`False` once settled),
  - `mgr.wait_for_late_cleanup(timeout=...)` (returns settled `ShutdownReport`),
  - `mgr.last_shutdown_report`, and
  - subsequent `mgr.shutdown()` calls.

---

## 8. HTTP Admission Rollback Semantics

In `core/tools/screen_tools.py:379-424`:
1. Acquire `_vision_worker_sem.acquire(blocking=False)`; reject immediately with `VisionWorkerBusyError` if already held.
2. Allocate per-attempt `release_lock`, `capacity_released = False`, `worker_counted = False`.
3. Construct `threading.Thread(...)`; if construction raises, `except Exception:` calls `_release_worker_slot()`, which sees `worker_counted == False` and calls `_vision_worker_sem.release()` once (`_outstanding_vision_workers` untouched at `0`).
4. Increment `_outstanding_vision_workers` under `_vision_worker_lock` and set `worker_counted = True`, then invoke `worker_thread.start()`.
5. If `worker_thread.start()` raises before launching `_worker()`, `except Exception:` calls `_release_worker_slot()`, decrementing `_outstanding_vision_workers` back to `0` and releasing `_vision_worker_sem` once, then propagates the exception so subsequent requests can acquire capacity normally.
6. On successful launch, `_worker()` runs `_release_worker_slot()` in `finally:`, ensuring capacity is released once only after actual HTTP completion.

---

## 9. L01–L04 Resolution / Deferral Table

| ID | Description | Disposition | Action / Justification |
|---|---|---|---|
| **L01** | `AudioEngine._close_stream_bounded` uses `lock_wait = min(0.05, ...)` (`core/audio_engine.py:449-452, 526-528`), potentially returning `stream_busy_timeout` when `stream.start()` runs `0.05s–0.18s`; `_listen_loop()` uses `timeout=2.0` | **DEFERRED** | Fail-conservative timeout (`0.2030s–0.2190s` measured for `stop(0.20)`) protects bounded shutdown without risking unbounded hangs or `AudioEngine` redesign; reassess during Steps 8–12 audio refactor. |
| **L02** | `core/tools/__init__.py` re-exported `reset_tools_state_for_tests` | **RESOLVED** | Removed re-export from `core/tools/__init__.py`; updated `tests/step4/` imports to `core.tools._guard`; verified `hasattr(core.tools, 'reset_tools_state_for_tests') == False`, `11/11` AFC schemas unchanged, and 0 production callers. |
| **L03** | `AgentEngine.request_timeout_sec` bounds per-HTTP request (`types.HttpOptions(timeout=ms)`) rather than total cumulative duration of `max_steps=5` AFC loop | **DOCUMENTED** | Documented limitation in `core/agent_engine.py:29-30`, `docs/ARCHITECTURE.md`, and `project_memory/KNOWN_ISSUES.md`; inter-step AFC cancellation remains enforced via guarded tools; cumulative task deadline orchestration belongs to Steps 17–18. |
| **L04** | Strengthen COM assertion in `test_queues_and_polling.py:156` and completion sequence check in `test_os_controller.py:130` | **RESOLVED** | `test_queues_and_polling.py:156-157` now asserts `co_init.assert_called_once_with(None)` and `co_uninit.assert_called_once()` unconditionally; `test_os_controller.py:130-154` waits for `bus.metrics().consumed >= 6` and asserts the full ordered 11-event `fake_kb.events` sequence. |

---

## 10. Regression Tests Added and Strengthened

- **`tests/step4/test_service_lifecycle.py` (`M01`):**
  - Updated `test_service_manager_startup_vs_emergency_stop_race_and_single_lifecycle` to verify `estop_report.clean is False` and `"slow" in estop_report.timed_out_services` while blocked, plus single late cleanup (`stop_calls == 1`, `resource_active is False`, `wait_for_late_cleanup().clean is True`, immutable `estop_report.clean is False`).
  - Added `test_blocked_startup_bounded_shutdown_late_resource_cleanup_and_late_failure` (Case 1: blocked startup exceeds deadline, bounded `r1`, repeated `r2.clean is False`, late-created resource released once, `svc_c` never started, historical snapshot immutability + settled `wait_for_late_cleanup()`; Case 2: late startup raises after partial resource allocation and releases partial resource once; Case 3: concurrent normal `shutdown()` + `emergency_stop()` during blocked startup preserves `reason="emergency_stop"` and single cleanup).
- **`tests/step4/test_f01_tools_and_gate.py` (`M02`, `L02`):**
  - Added `test_http_worker_admission_rollback_on_thread_constructor_and_start_failures` (thread ctor failure rollback, 3x repeated `Thread.start()` failures leaving `_outstanding_vision_workers == 0`, semaphore acquirable & subsequent request succeeding, normal exact-once release, and 2-thread `Barrier` concurrent admission allowing only 1 worker).
  - Updated `reset_tools_state_for_tests` import to `core.tools._guard`.
- **`tests/step4/test_queues_and_polling.py` (`L02`, `L04`):**
  - Unconditional `co_init.assert_called_once_with(None)` & `co_uninit.assert_called_once()`; updated `reset_tools_state_for_tests` import to `core.tools._guard`.
- **`tests/step4/test_os_controller.py` (`L04`):**
  - Waits for `bus.metrics().consumed >= 6` + verifies full 11-element ordered `fake_kb.events` sequence including `ctrl` press/tap/release pairs and `"type"`.

---

## 11. Before-Fix and After-Fix Evidence

- **Observed by inspection & Round 2 re-review (`docs/reports/STEP_04_INDEPENDENT_REREVIEW_REPORT_R02.md`):**
  - **`M01` before-fix:** `test_service_manager_startup_vs_emergency_stop_race_and_single_lifecycle` (`L399-L403`) previously asserted `estop_report.clean == True` while `SlowStartService.start()` remained blocked (`timed_out_services == []`), and late `_rollback_started()` hit `_shutdown_done` early return without cleaning post-shutdown resources.
  - **`M02` before-fix:** `core/tools/screen_tools.py:379-408` had no `try/except` rollback around `threading.Thread(...)` or `worker_thread.start()` after `_vision_worker_sem.acquire(blocking=False)` and `_outstanding_vision_workers += 1`.
- **Observed by execution after fix (Round 3):**
  - Targeted `M01` + `M02` test run (`3 tests`): exit `0` in `1.490s` (`OK`).
  - Full Step 4 suite expanded from `61` to **`63` tests**: passed 3 consecutive runs (`0` failures, `0` errors, `0` skips).

---

## 12. Actual Shutdown Timeout Measurements (`M01`)

Controlled probe executed on `ServiceManager(total_shutdown_budget_sec=0.5)` (`wait_deadline = min(1.0, 0.5 * 0.25) = 0.125s`) with `slow_svc.start()` blocked on `threading.Event`:
- **Elapsed time (`shutdown(reason='probe')`):** `dt = 0.1410s` (`+16.0ms` Windows timer tick above `0.125s`).
- **Returned snapshot `r1`:** `clean = False`, `timed_out_services = ['slow_svc']`, `mgr.has_pending_cleanup = True`.
- Within `test_blocked_startup_bounded_shutdown_late_resource_cleanup_and_late_failure`: `elapsed < 0.7s` verified alongside `r1.clean is False` and repeated `r2.clean is False`.

*(Prior `L01` `AudioEngine.stop(timeout=0.20)` measurements from Round 2 independent verification: `0.2030s–0.2190s` across all 6 blocked scenarios, unchanged because `core/audio_engine.py` was not modified in Round 3.)*

---

## 13. Late-Startup Resource Cleanup Evidence (`M01`)

From the executed `M01` probe after unblocking `slow_svc` (`rel.set(); th.join(2.0); r2 = mgr.wait_for_late_cleanup(2.0)`):
- `S.resource` created during late `start()` completion and released by single cleanup: `res_after = False`, `stops = 1`, `pending_after = False`.
- `r2` (`wait_for_late_cleanup()`): `r2.clean = True`, `r2.stopped_services = ['slow_svc']`, `r2.timed_out_services = []` (while historical snapshot `r1` remained `r1.clean = False`).
- Confirmed across all three cases in `test_blocked_startup_bounded_shutdown_late_resource_cleanup_and_late_failure` (normal late resource creation, partial-resource exception raise, and concurrent normal shutdown + emergency stop).

---

## 14. Semaphore Recovery Evidence (`M02`)

From `test_http_worker_admission_rollback_on_thread_constructor_and_start_failures`:
- After `threading.Thread` constructor failure: `get_outstanding_vision_workers() == 0`, next `analyze_screen_form()` succeeds cleanly.
- After **3 consecutive** `Thread.start()` `RuntimeError` failures: `get_outstanding_vision_workers() == 0` after every failure, `analyze_screen_form()` succeeds afterward, `_vision_worker_sem.acquire(blocking=False)` confirms single-flight token restored (released cleanly), and a 2-thread `Barrier(2)` admits `["busy", "ok"]` cleanly returning to `0` outstanding workers.

---

## 15. Three Consecutive Full-Suite Test Results

Command: `.\venv\Scripts\python.exe -m unittest discover -s tests/step4 -v`

| Run | Exit Code | Tests Run | Failures | Errors | Skips | Elapsed Time | Result |
|---|---:|---:|---:|---:|---:|---:|---|
| **Run 1** | `0` | 63 | 0 | 0 | 0 | `17.978s` | `OK` |
| **Run 2** | `0` | 63 | 0 | 0 | 0 | `17.513s` | `OK` |
| **Run 3** | `0` | 63 | 0 | 0 | 0 | `17.677s` | `OK` |

Additional validation commands executed after all production/test edits:
- `.\venv\Scripts\python.exe -m pip check` -> Exit `0` (`No broken requirements found.`)
- `.\venv\Scripts\python.exe -m compileall -q core ui main.py tests/step4` -> Exit `0`
- `.\venv\Scripts\python.exe benchmarks/safe_checks.py` -> Exit `0` (`Ran 4 tests in 0.182s` — `OK`)
- `git diff --check` -> Exit `0` (`DIFF_CHECK_EXIT=0`, LF→CRLF warnings only)

---

## 16. Thread Cleanup Results

Executed full `tests/step4` suite with post-teardown `threading.enumerate()` audit:
- Exit Code: `0` (`Ran 63 tests in 26.202s` — `OK`)
- Output: `LEFTOVER_THREADS [] WAS_SUCCESS True` (zero non-main threads left alive).

---

## 17. AFC Schema Verification & `L02` Hygiene

Executed against installed `google-genai==3.6.1`:
- `t_tools_equal True decl_count 11 has_reset_export False`
- `cancelled_open_app {'status': 'cancelled', 'message': 'Request cancelled due to application shutdown.'}`
- `Select-String` across `core/`, `ui/`, `main.py`, `tests/` confirmed `reset_tools_state_for_tests` is defined only in `core/tools/_guard.py:49` and imported only in `tests/step4/` (`0` production or tool-schema exposures).

---

## 18. Git Diff Summary

- **Tracked modified files (`27` files):** `2770 insertions(+), 528 deletions(-)` across `core/`, `ui/hud_app.py`, `main.py`, `docs/`, and `project_memory/`.
- **Untracked Step 4 files:** `core/events.py`, `core/event_bus.py`, `core/service_manager.py`, `core/tools/_guard.py`, `tests/step4/`, `docs/reports/STEP_04_CORRECTIVE_REPORT_R02.md`, `docs/reports/STEP_04_CORRECTIVE_REPORT_R03.md`.
- **Untracked pre-existing files preserved untouched:** `benchmarks/baseline.py`, `benchmarks/feature_template.csv`, `benchmarks/safe_checks.py`, and prior independent reports (`STEP_04_INDEPENDENT_REREVIEW_REPORT.md`, `STEP_04_INDEPENDENT_REREVIEW_REPORT_R02.md`).
- **Dependencies:** Zero changes; no commits or pushes performed; `docs/CODEBASE_AUDIT.md` remains unrestored pending explicit authorization.

---

## 19. Project Memory Updates

Updated chronologically while retaining Step 3 commit `a1752e7`, Phase 0 closure (`3/45`), `B01` deferral, `B02` open, and `A01`/`A02`/`A13` pending live validation:
- `project_memory/CURRENT_STATUS.md`, `project_memory/DECISIONS.md`, `project_memory/DEVELOPMENT_LOG.md`, `project_memory/KNOWN_ISSUES.md`, `project_memory/NEXT_STEPS.md`, `project_memory/PROJECT_CONTEXT.md`, `project_memory/TEST_RESULTS.md`, plus `docs/ARCHITECTURE.md` and `docs/ROADMAP.md`.

---

## 20. Remaining Limitations

- `core/tools/screen_tools.py` (`fill_screen_form`, `_execute_action`) still calls `pyautogui` directly outside `ActionBus` (deferred to Steps 17/18/29); cancellation aborts between actions/pages/retries, not mid-`pyautogui` call.
- `AgentEngine.request_timeout_sec` (`20.0s`) sets per-HTTP-request `types.HttpOptions(timeout=ms)` rather than cumulative multi-step AFC duration (`max_steps=5`, `L03`); running HTTP sockets, blocking `pynput` calls, and stalled PortAudio driver calls cannot be forcibly killed mid-kernel/socket call (bounded timeouts, delayed cleanup, and late suppression apply).
- `AudioEngine._close_stream_bounded` retains conservative `50ms` `_stream_op_lock` wait (`L01`, deferred to Steps 8–12).
- Live Windows runtime validation (HUD, webcam gestures, dictation, `Ctrl + Shift + Q` global hook, SAPI5 COM, PyInstaller EXE) remains pending (`A01`, `A02`, `A13` unclosed; `B01`/`B02` open).

---

## 21. Readiness Verdict

**READY FOR TARGETED INDEPENDENT RE-REVIEW.** Both Medium blocking defects (`M01`, `M02`, completing `N03`) and all Low cleanup/documentation items (`L01–L04`) are resolved/documented while preserving all verified `F01–F11` and `N01–N05` fixes (`63/63` isolated tests passing 3x consecutively with `LEFTOVER_THREADS []`). Step 4 remains **in progress** pending targeted re-review sign-off and live Windows manual validation before committing (`refactor(core): introduce event-driven application architecture`) or starting Step 5.
