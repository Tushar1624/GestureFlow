# Decisions
2026-12-14: preserve modular Python architecture; incremental refactoring; no runtime fixes in audit. Priorities in audit are proposed, not approved roadmap changes.

## Session 002
Markdown is the repository source of truth; Word files remain planning references. Retain main workflow, optional branches only with approval. Performance budgets and measurement protocol are provisional. No roadmap changes or new runtime dependencies.

## Session 003
Use existing environment before upgrades; separate observer, process-tree RSS and machine-normalized CPU; candidate version snapshot requires clean environment validation.


## Session 003 final
Accept distance-specific trials as initial recognition corpus (protocol deviation); retain all supplied resource runs; exclude run 5 from active aggregate due to uncertain workload. Preserve local dependency snapshot, no upgrades. Proposed deferral of B01 to Step 40 or earlier approved diagnostic; requires user acceptance. Restore provisional performance budgets omitted in Step 2 performance document.

## Session 004 (pre-implementation)
User confirmed Step 3 commit `a1752e7`, Phase 0 completion (3/45), 24/24 regression baseline, and approved deferring B01 (combined workload measurement unresolved). Proceed with Step 4 implementation planning before any production code edits.

## Session 004 (Step 4 implementation)
Incorporated mandatory corrections R01–R09 (matching the original approved design corrections: R01 ActionBus capacity/mouse-release safety, R02 emergency-stop sync, R03 EventBus saturation semantics, R04 StateManager notification ordering, R05 service lifecycle/partial init, R06 HUD/TTS completion semantics, R07 agent/direct automation guards, R08 preserve untracked benchmark files, R09 accurate performance/packaging claims).

## Session 004 (Step 4 corrective F01–F11)
Resolved all 11 independent review findings:
- F01: Guarded every tool in `ALL_TOOLS` via `core/tools/_guard.py` (`functools.wraps` preserving `google-genai` AFC schemas) plus tool-internal entry/post-confirm/boundary checks and non-blocking `ThreadPoolExecutor` timeout (`wait=False`).
- F02: Separated `ConfirmationGate._state_lock` from wait periods using per-request `_ConfirmationRequest` and persistent `cancel(permanent=True)` vs `cancel_current()`.
- F03 & F09: Added per-button press-generation epochs in `ActionBus`, stale-epoch rejection in `OSController`, and post-timeout delayed-worker final `release_held_inputs()` verified with stateful fake controllers.
- F04: Removed out-of-order reentrant inline draining in `EventBus.flush()`; reentrant callback `flush()` returns `False` to preserve FIFO subscriber ordering.
- F05: Switched `StateManager` capacity/drain-limit handling to reject-before-commit so committed transitions are never silently discarded and observers stay consistent.
- F06 & F08: Restored `AudioEngine._running` compatibility, serialized stream construction/start/close against `stop()`, tracked partial workers, and deduplicated `"off"` emission.
- F07: Wrapped `TTSEngine` speaker init in exception-safe cleanup, cleared COM refs before `CoUninitialize()`, and added cancellation checks before fallback playback.
- F10: Routed `Ctrl + Shift + Q` through `ServiceManager.request_emergency_stop_from_hotkey()` (immediate synchronous cancellations + single guarded shutdown thread recording `reason="emergency_stop"`).
- F11: Aborted `screen_tools.capture_screen_clean()` if `hide_for_capture()` fails, avoided duplicate HUD state/mic subscriptions when `EventBus` is wired, and passed `hud.get_screen_size()` to `GestureMapper`.
- Missing `docs/CODEBASE_AUDIT.md` investigated: created in `7396c21` and explicitly deleted in `963e847` when Step 2 documentation was established; not restored.

## Session 004 (Step 4 corrective Round 2 — N01–N05)
- N01 (`AudioEngine` bounded shutdown): Removed unbounded lock blocking in `stop()` by using timed `_stream_op_lock.acquire(timeout=...)`, a single tracked daemon close thread (`AudioStreamClose`) for stalled `stop()`/`close()`, explicit `_stream_starting` state, post-`start()` cancellation cleanup in `_listen_loop()` `finally:`, and callback shutdown gating.
- N02 (Monotonic permanent cancellation): Removed `reset_tools_cancellation()` from `ServiceManager.start_all()`, enforced single-lifecycle `ServiceManager`, made `trigger_tools_cancellation()` and `AgentEngine.cancel(permanent=True)` irreversible in normal runtime APIs, prevented silent overwrite/`None` clearing in `set_tools_cancellation_checker()`, added `ActionBus.close(permanent=True)`, and added `reset_tools_state_for_tests()` strictly for test isolation.
- N03 (Bounded HTTP workers): Verified `google-genai==3.6.1` `types.HttpOptions(timeout=...)` accepts milliseconds; replaced non-daemon `ThreadPoolExecutor` in `screen_tools.analyze_screen_form()` with a `BoundedSemaphore(1)`-gated daemon worker (`VisionWorkerBusyError` when slot occupied, capacity released only upon actual socket completion).
- N04 (Atomic emergency-stop coordination): Added `_emergency_lock` in `OSController.trigger_emergency_stop()`, `emit_emergency_event=False` wiring in `main.py`, and atomic `_activate_emergency_stop()` in `ServiceManager` so exactly one logical `EmergencyStopEvent` and one shutdown worker occur per lifecycle.
- Historical `docs/CODEBASE_AUDIT.md` (`7396c21`) remains unrestored pending explicit user approval.


## Session 004 (Step 4 corrective Round 3 — M01–M02, L01–L04)
- M01 (`core/service_manager.py`): Tracked `_shutdown_snapshot_taken`, `_pending_late_startup`, `_late_cleanup_in_progress`, and `_pending_late_service_name` under `_lock` so blocked startup past `wait_deadline` always reports `clean=False` identifying the stalling startup service/`"startup_worker"`. Handed off single-owner cleanup of the still-starting service to `start_all()` (`_perform_late_service_cleanup` outside `_lock`) rather than calling `stop()` concurrently with `start()` or letting `_shutdown_done` skip late-created/partial resources. Earlier returned `ShutdownReport` instances remain immutable historical snapshots; settled cleanup state is exposed via `has_pending_cleanup`, `wait_for_late_cleanup()`, `last_shutdown_report`, and subsequent `shutdown()` calls.
- M02 (`core/tools/screen_tools.py`): Added local `release_lock` + `capacity_released` exact-once `_release_worker_slot()` rollback around `threading.Thread(...)` construction and `worker_thread.start()` so thread launch failures restore `_outstanding_vision_workers` and `_vision_worker_sem` once without negative counts or double releases.
- L01 (Deferred): Retained `AudioEngine._close_stream_bounded` conservative `min(0.05, ...)` lock slice (`core/audio_engine.py:449-452, 526-528`) because bounded timeout guarantees (`0.2030s–0.2190s` for `stop(0.20)`) outweigh minor false-positive `stream_busy_timeout` warnings when `stream.start()` takes `0.05s–0.18s`; revisit in Steps 8–12.
- L02 (`core/tools/__init__.py`): Removed unnecessary `reset_tools_state_for_tests` re-export; tests import directly from `core.tools._guard`.
- L03 (`core/agent_engine.py`): Documented that `request_timeout_sec` configures per-HTTP-request `types.HttpOptions(timeout=ms)` rather than cumulative multi-step AFC wall-clock time; defer cumulative deadline orchestration to Steps 17–18.
- L04 (`tests/step4/`): Strengthened COM init/cleanup assertions (`test_queues_and_polling.py`) and full keyboard event-sequence assertions (`test_os_controller.py`).


## Session 004 (Step 4 manual validation consolidation — `AWAITING CONFIRMATION`)
- Accepted user-confirmed `A01` (`T16`, `T17`, `W03` + automated tests) and `A02` (`T08`, `S4-03`, `S4-04` + automated tests) closures as resolved and live-validated; routing direct `screen_tools.py` `pyautogui` calls through `ActionBus` remains deferred to Steps 17/18/29.
- Kept `A13` open and recorded manual validation verdict **`AWAITING CONFIRMATION`** rather than `APPROVED` because top-level `PASS` reports for `S4-09`, `S4-10`, `W04`, `W05`, and `W06` lacked explicit per-subcase confirmation (3 complete cycles, both normal + emergency process/privacy-LED cleanup, in-flight Gemini cancel timing, all 4 `W06` close phases, and `W05` capture-failure subcase vs mocked coverage).
- Retained `B01`, `B02`, `L01`, `L03`, non-interruptible driver/HTTP/OS limits, bounded `EventBus` emergency-event saturation limit, and uncommitted working-tree accuracy in preflight tables (`git status --short`). Formal benchmarking and PyInstaller smoke validation scheduled as next acceptance stage (Prompt K).


## Session 004 (Step 4 final manual acceptance — `APPROVED`)
- Received and recorded all `19/19` targeted subcase confirmations (`S4-09` 3 cycles/camera/mic/single HUD, `S4-10` normal+emergency cleanup/PowerShell+TaskMgr/camera+mic released, `W04` estop while Gemini active/no late automation, `W05` hide/restore/close no late automation, `W06` all 4 active close phases/no hang) plus separate user-confirmed live `W05e` capture-failure test (`PASS`, alongside existing mocked unit coverage; precise failure trigger/logs not supplied).
- Closed `A13` as resolved & live-validated alongside `A01` and `A02`; promoted manual validation from `AWAITING CONFIRMATION` to `APPROVED` (`STEP_04_MANUAL_ACCEPTANCE_REPORT.md`).
- Retained all remaining architectural limitations (`B01`, `B02`, `L01`, `L03`, direct `pyautogui` in `screen_tools.py`, non-interruptible driver/HTTP/OS calls, bounded `EventBus` emergency-event saturation limit). Next stage: Prompt K (performance benchmarking & PyInstaller smoke validation).


## Session 004 (Step 4 Performance & Packaging Pre-Desktop Stage)
- Preserved `GestureFlow.spec` unchanged (`console=False` `onedir` smoke build into isolated `build/step4-smoke` and `dist/step4-smoke`); deferred standalone installer / console `--help` / clean-machine checks to Steps `42–45`.
- Recorded live `P01–P06` (runs `41–43`) and `PK01–PK10` as `AWAITING VALIDATION` with exact user-assisted PowerShell commands rather than fabricating metrics or simulating desktop hardware inside sandbox.
- Retained `B01`, `B02`, `L01`, `L03`, direct `pyautogui` in `screen_tools.py`, unbounded `AudioEngine._audio_queue` (until Step 8), and all runtime cancellation limits unchanged.


## Session 004 (Step 4 Batch K1 Packaged Executable Acceptance)
- Approved PyInstaller packaging smoke validation for Step 4 on the tested Windows workstation based on existing `exit=0` isolated build + `10/10` user-confirmed live `PK01–PK10` results (`0` failed/blocked/unexecuted), without rebuilding or modifying production code.
- Left `.gitignore` (`*.spec`) untouched and did not force-stage `GestureFlow.spec`, recording its untracked/ignored status as a reproducibility concern for final checkpoint review.
- Kept performance validation `AWAITING VALIDATION` (next stage: Batch K2 primary performance benchmarking).


## Session 004 (Step 4 Batch K2 Primary Performance Consolidation)
- Retained all `9/9` Batch K2 runs (`idle-41..43`, `gesture-41..43`, `voice-41..43`) unmodified, including `gesture-41` (`499.81 MiB` peak) and bimodal `voice-41..43`.
- Rejected causal attribution of the `-47.41%` Voice RSS or `-43.15%` Voice CPU reductions to Step 4 architecture changes because Step 4 keeps Whisper and MediaPipe loaded eagerly, `sample.py` reports working-set RSS rather than private bytes (`B01`), and Step 3 `voice-1..3` lacked `<1%` CPU standby intervals (`0/60` vs `21/60` in `voice-41..43`).
- Deferred optional private-bytes/state-logged repeat runs (`K08`/`K09`) until needed; kept `P04` (combined provisional), `P05`, and `P06` as Batch K3 gate items before Step 4 checkpoint review.


## Session 004 (Step 4 Batch K3 Consolidation & Batch K4 Helper Design)
- Preserved all `12/12` Batch K2+K3 resource runs (`720` samples) unmodified, kept `B01` open and all `P04` combined comparisons provisional, and avoided redundant full-suite reruns while recommending targeted `K08–K10` follow-up during Step 5+ optimization phases.
- Introduced `benchmarks/step4_lifecycle_probe.py` (development utility only; stdlib + `psutil`; zero runtime/production imports or `main.py` edits) for `P05`/`P06` to eliminate `MainWindowHandle` false readiness, stdout buffering, and missing process-tree/shutdown-exit telemetry.

<!-- step4-checkpoint-2026-12-17-k4 -->
## 2026-12-17 — Step 4 checkpoint update

2026-12-17: User requested checkpoint publication and a return to direct code delivery, without Antigravity prompts. Preserve original K4 timeout observations; checkpoint publication does not establish acceptance. Keep Step 5 preparation separate from Step 4 checkpoint. No waiver of K13 safety evidence or fabricated completion.
