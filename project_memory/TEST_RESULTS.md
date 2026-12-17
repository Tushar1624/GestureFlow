# Test results
2026-12-14: AST parse 25/25; isolated unittest 4/4 (bus roundtrip, overflow, state listener, confirmation timeout). Five existing manual scripts not run. No hardware, Gemini or installer validation.

## Session 002
Documentation checks: 45 sequential steps, 11 phases, 18 approved feature entries, 45 commit messages, eight memory files, archive integrity and documentation-only paths checked by generation script. No runtime tests or benchmarks rerun; Step 1 results retained.

## Session 003
Benchmark scripts syntax checked; Linux sampler and synthetic recognition smoke tests performed. Windows measurements not performed.


## Session 003 final
See docs/BASELINE_REPORT.md for all supplied run summaries, startup and recognition results. Clean install, pip check and imports user-reported pass; 24/24 manual regression pass; 60 recognition trials; 3 silence observations. 780 resource samples supplied; combined workload unresolved. No new runtime tests executed during consolidation.

## Session 004 (Step 4)
- `.\venv\Scripts\python.exe -m unittest discover -s tests/step4 -v`: 40/40 passed in 1.495s (all hardware, OS input, Tkinter display, TTS speaker, Whisper/PortAudio, and Gemini client calls mocked).
- `.\venv\Scripts\python.exe benchmarks/safe_checks.py`: 4/4 passed in 0.109s (syntax parse across `main.py`, `core/`, `ui/`, plus bus/overflow/state smoke checks).
- Unexecuted (requires manual Windows hardware/GUI/API session): `tests/test_phase1.py`, `tests/test_phase2_pointer.py`, `tests/test_phase3_voice.py`, `test_phase7a.py`, `test_phase7b.py`, live `python main.py` startup/tutorial/emergency-stop/shutdown checks, and PyInstaller bundle verification.
- No new resource/RAM/CPU measurements collected in Step 4.

## Session 004 corrective (F01–F11)
- Expanded `tests/step4/` with F01–F11 regression suite (`test_f01_tools_and_gate.py` plus expanded tests in `test_os_controller.py`, `test_event_bus.py`, `test_state_manager.py`, `test_service_lifecycle.py`, `test_queues_and_polling.py`): 53 isolated tests total.
- Verified `pip check` (no broken requirements), `compileall` (`core`, `ui`, `main.py`, `tests/step4`), `benchmarks/safe_checks.py` (4/4 passed), `git diff --check` (0 whitespace/conflict errors), and 3 consecutive passes of `.\venv\Scripts\python.exe -m unittest discover -s tests/step4 -v` (53/53 each run) after final code/doc edits.
- Unexecuted: live Windows hardware/GUI/API tests and PyInstaller build validation remain pending.

## Session 004 corrective Round 2 (N01–N05)
- Expanded `tests/step4/` to 61 isolated tests covering N01–N05 (audio `stream.start()`/`stop()`/`close()` timeout & eventual cleanup, blocked `model_factory`, permanent cancellation & multi-`AgentEngine` isolation, bounded single-flight HTTP worker + `HttpOptions.timeout` + subprocess `atexit` exit, `transition_if()`/`wait_idle()`, `ActionBus` `clear_pending(preserve_releases=True)`/`reopen()`, failsafe between epoch & `press()`, `ConfirmationGate` speak-cancel & barrier race, TTS queued-waiter init fail & real `stop()` during synth, 64-item HUD critical saturation, and atomic single `EmergencyStopEvent`).
- `.\venv\Scripts\python.exe -m pip check`: exit `0` (`No broken requirements found.`).
- `.\venv\Scripts\python.exe -m compileall -q core ui main.py tests/step4`: exit `0`.
- `.\venv\Scripts\python.exe benchmarks/safe_checks.py`: exit `0` (`Ran 4 tests in 0.226s`, `OK`).
- `git diff --check`: exit `0`.
- `google-genai` AFC schema check (`t_tools` for all 11 tools): `t_tools_equal True decl_count 11`, cancelled invocation returns `{'status': 'cancelled', ...}`.
- Three consecutive runs of `.\venv\Scripts\python.exe -m unittest discover -s tests/step4 -v`:
  - Run 1: exit `0`, `Ran 61 tests in 24.946s` — `OK`
  - Run 2: exit `0`, `Ran 61 tests in 20.737s` — `OK`
  - Run 3: exit `0`, `Ran 61 tests in 11.687s` — `OK`
- Worker thread-leak verification run: `Ran 61 tests in 21.090s`, `OK`, `LEFTOVER_THREADS []`.
- Unexecuted: live Windows hardware/GUI/API validation and PyInstaller build remain pending.


## Session 004 corrective Round 3 (M01–M02, L01–L04)
- Expanded `tests/step4/` to `63` isolated tests covering `M01` (`ServiceManager` blocked-startup non-clean shutdown report, immutable historical snapshots vs `wait_for_late_cleanup()`, late-created resource cleanup, late partial-init exception cleanup, concurrent normal shutdown + emergency stop, zero duplicate stops/extra starts), `M02` (`screen_tools.analyze_screen_form()` `threading.Thread` constructor failure and repeated `Thread.start()` failures rolling back `_outstanding_vision_workers` and `_vision_worker_sem` cleanly, concurrent barrier admission), and `L04` (unconditional `CoInitialize`/`CoUninitialize` assertions and full ordered `fake_kb.events` sequence).
- Targeted M01/M02 run: `Ran 3 tests in 1.490s`, exit `0` (`OK`).
- M01 blocked-startup probe (`total_shutdown_budget_sec=0.5`): `dt=0.1410s`, `r1_clean=False`, `r1_timeout=['slow_svc']`, `pending_before=True`, after unblock `res_after=False`, `stops=1`, `pending_after=False`, `r2_clean=True`, `r2_stopped=['slow_svc']`, `r2_timeout=[]`.
- `.\venv\Scripts\python.exe -m pip check`: exit `0` (`No broken requirements found.`).
- `.\venv\Scripts\python.exe -m compileall -q core ui main.py tests/step4`: exit `0`.
- `.\venv\Scripts\python.exe benchmarks/safe_checks.py`: exit `0` (`Ran 4 tests in 0.182s`, `OK`).
- `git diff --check`: exit `0`.
- `google-genai` AFC schema check (`t_tools` for 11 tools + `L02`): `t_tools_equal True decl_count 11 has_reset_export False`; cancelled `open_app` returns `{'status': 'cancelled', ...}`.
- Thread-leak verification run: exit `0`, `Ran 63 tests in 26.202s`, `OK`, `LEFTOVER_THREADS [] WAS_SUCCESS True`.
- Three consecutive runs of `.\venv\Scripts\python.exe -m unittest discover -s tests/step4 -v`:
  - Run 1: exit `0`, `Ran 63 tests in 17.978s` — `OK`
  - Run 2: exit `0`, `Ran 63 tests in 17.513s` — `OK`
  - Run 3: exit `0`, `Ran 63 tests in 17.677s` — `OK`

## Session 004 Windows Manual Validation — Preflight
- `git log -1 --oneline`: `a1752e7 chore: establish development environment and performance baseline` (uncommitted Step 4 changes present in working tree).
- `.\venv\Scripts\python.exe --version`: `Python 3.12.10`.
- `.\venv\Scripts\python.exe -m pip check`: exit `0` (`No broken requirements found.`).
- `.\venv\Scripts\python.exe -m compileall -q core ui main.py tests/step4`: exit `0`.
- `.\venv\Scripts\python.exe benchmarks/safe_checks.py`: exit `0` (`Ran 4 tests in 0.113s`, `OK`).
- `.\venv\Scripts\python.exe -m unittest discover -s tests/step4 -v`: exit `0` (`Ran 63 tests in 27.174s`, `OK`).
- `git diff --check`: exit `0`.
- Hardware/sandbox probe: `sounddevice` 5 input / 5 output visible (`default_io: [1, 3]`); `cv2.VideoCapture(0).isOpened()` returned `False` inside sandbox (cleared by desktop `H01` check).


## Session 004 Windows Manual Validation — Batch 1 (User-Observed)
- **Hardware / Prerequisites (`H01–H03`):** `3/3` `PASS` (user-observed: `H01` webcam works, `H02` microphone works, `H03` Gemini API key configured; live Gemini execution tests remain pending).
- **Manual Tests Passed (`6/40`):** `T01` (`PASS`), `T02` (`PASS`), `T03` (`PASS`), `T04` (`PASS`) -> **`4/24` original**; `W01` (`PASS`), `W02` (`PASS`) -> **`2/6` supplementary**; **`0/10` additional Step 4** (`S4-01`–`S4-10` pending). `0` failed, `0` blocked, `34` `NOT RUN`. Next: Batch 2 (Gesture controls).


## Session 004 Windows Manual Validation — Batch 2 (User-Observed)
- **Batch 2 Passed (`7` tests):** `T05`, `T06`, `T07`, `T08`, `T09` (`PASS`), `S4-01` (`PASS`), `S4-03` (`PASS`).
- **Cumulative Manual Results:** Hardware `3/3`, Original **`9/24`**, Additional Step 4 **`2/10`**, Supplementary **`2/6`**, Overall **`13/40` (`32.5%`)**, `0` failed, `0` blocked, `27` `NOT RUN`. Next: Batch 3 (Voice controls).


## Session 004 Windows Manual Validation — Batch 3 (User-Observed)
- **Batch 3 Passed (`10` tests):** `T10`, `T11`, `T12`, `T13`, `T14`, `T15`, `T16`, `T17`, `W03`, `S4-02` (all `PASS`, zero issues). `A01` closed (`tests/step4/` + live `T16`, `T17`, `W03`).
- **Cumulative Manual Results:** Hardware `3/3`, Original **`17/24`**, Additional Step 4 **`3/10`**, Supplementary **`3/6`**, Overall **`23/40` (`57.5%`)**, `0` failed, `0` blocked, `17` `NOT RUN`. Next: Batch 4 (Gemini & offline functionality).


## Session 004 Windows Manual Validation — Batch 4 (User-Observed)
- **Batch 4 Passed (`6` tests):** `T18`, `T19`, `T20`, `T21`, `W05` *(capture-failure & close subcases slated for Batch 5)*, `T22` (all `PASS`, zero issues). `A01` preserved closed; `A02` (partial) and `A13` open.
- **Cumulative Manual Results:** Hardware `3/3`, Original **`22/24`**, Additional Step 4 **`3/10`**, Supplementary **`4/6`**, Overall **`29/40` (`72.5%`)**, `0` failed, `0` blocked, `11` `NOT RUN`. Next: Batch 5 (Emergency stop & shutdown validation).


## Session 004 Windows Manual Validation — Batch 5 (User-Observed)
- **Batch 5 Passed (`9` tests):** `T23`, `S4-04`, `S4-05`, `S4-06`, `S4-07`, `S4-08`, `W04`, `W06` *(subcases a–d)*, `T24` (all `PASS`, zero issues; raw terminal logs/timings not separately supplied). `A01` closure preserved; **`A02` closed** (`T08`, `S4-03`, `S4-04` + `tests/step4/`); `A13` remains pending `S4-09` & `S4-10`.
- **Cumulative Manual Results:** Hardware `3/3`, Original **`24/24`**, Additional Step 4 **`8/10`**, Supplementary **`6/6`**, Overall **`38/40` (`95%`)**, `0` failed, `0` blocked, `2` `NOT RUN`. Next: Batch 6 (`S4-09`, `S4-10`).


## Session 004 Windows Manual Validation — Batch 6 & Final Consolidation (`AWAITING CONFIRMATION`)
- **Batch 6 User-Reported (`2` tests):** `S4-09` (`PASS`), `S4-10` (`PASS`) — subcase confirmations pending (`3` complete cycles; normal + emergency process cleanup & hardware indicator release).
- **Consolidated Live Manual Counts:** Hardware/config prerequisites `3/3` `PASS` (counted separately); Original regression **`24/24`**, Additional Step 4 **`10/10`**, Supplementary **`6/6`**, Total **`40/40`** user-reported **`PASS`** (`0` failed, `0` blocked, `0` unexecuted).
- **Verdict & Issue Gate:** **`AWAITING CONFIRMATION`** (`A01` & `A02` closed; `A13` open pending `S4-09`, `S4-10`, `W04`, `W05`, `W06` subcase confirmations). Automated baseline remains `63/63` mocked tests + `4/4` `safe_checks.py`. Next acceptance stage: subcase confirmation -> Prompt K (formal performance benchmarking + PyInstaller smoke validation).


## Session 004 Final Manual Acceptance (`APPROVED`)
- **Targeted Confirmations (`19/19` CONFIRMED) + `W05e` (`PASS`):** User supplied all `19/19` targeted subcase confirmations (`S4-09` `4/4`, `S4-10` `5/5`, `W04` `2/2`, `W05` `3/3`, `W06` `5/5`) plus separate live `W05e` capture-failure `PASS` (alongside prior mocked unit test coverage; raw logs/PIDs/timings & exact `W05e` trigger not supplied).
- **Final Counts:** Hardware/config prerequisites `3/3`; Original **`24/24`**, Additional Step 4 **`10/10`**, Supplementary **`6/6`**, Total official manual **`40/40` PASS** (`0` failed, `0` blocked, `0` unexecuted); `63/63` automated tests & `4/4` smoke checks previously verified; **`A01`, `A02`, `A13` CLOSED**; Verdict **`APPROVED`**. Next: Prompt K (performance benchmarking & PyInstaller smoke validation).


## Session 004 Performance & PyInstaller Build Validation (`AWAITING VALIDATION` on Live Desktop)
- **Step 4 Automated Preflight & Queue/Thread Cleanup Sanity:** `63/63` `tests/step4` (`19.030 s`, `OK`), thread-leak verification `63/63` (`17.410 s`, `LEFTOVER_THREADS=[]`), `4/4` `benchmarks/safe_checks.py` (`0.185 s`, `OK`), `pip check` (`No broken requirements found.`), `compileall` (exit `0`), `git diff --check` (exit `0`), `0` dependency diffs vs `benchmarks/results/requirements.snapshot.txt`.
- **Cold `import main` Diagnostic (`.venv`):** `10.36 s`; simulated null-stdout `main.py --help`: `NULL_STDOUT_EXIT=1`.
- **Isolated PyInstaller Smoke Build (`GestureFlow.spec` -> `build/step4-smoke`, `dist/step4-smoke`):** `PYINSTALLER_EXIT=0`, `DURATION_SEC=265.26`; `GestureFlow.exe` (`19,967,621` bytes / `19.04 MiB`, `SHA-256: 77BF0FA80490A16FA2283DCD5F2A1BFFC9AF09DF4A72AAD07DE29BFB08E6C96A`); total bundle `2,257` files (`565,176,526` bytes / `538.99 MiB`); `16/16` Step 4 modules & `15/15` checked dependencies in `PYZ-00.toc`; `0` secret/settings/test leaks; `GestureFlow.exe --help` (`10 s` cap) -> `TIMEOUT`.
- **Live Desktop Pending (`AWAITING VALIDATION`):** `P01–P06` benchmarks (runs `41–43`) and `PK01–PK10` packaged `.exe` smoke checks await user execution on Windows desktop.


## Session 004 Batch K1 Packaged Executable Smoke Tests (`APPROVED` on Tested Workstation)
- **Live Desktop EXE Smoke (`dist\step4-smoke\GestureFlow\GestureFlow.exe`, user-confirmed):** `PK01–PK10` all **`PASS`** (`10/10` passed, `0` failed, `0` blocked, `0` unexecuted; additional observations: None supplied; raw PIDs/timings/logs/screenshots not supplied).
- **Preserved Build Metrics:** `PyInstaller 6.22.3`, `exit=0`, `265.26 s`, `19.04 MiB` exe, `538.99 MiB` bundle, `2,257` files, `16` app modules & `15` runtime deps in `PYZ-00.toc`, `SHA-256: 77BF0FA80490A16FA2283DCD5F2A1BFFC9AF09DF4A72AAD07DE29BFB08E6C96A`.
- **Git Spec Tracking Check:** `git ls-files -- GestureFlow.spec` (empty / untracked); `git check-ignore -v -- GestureFlow.spec` -> `.gitignore:16:*.spec	GestureFlow.spec`.
- **Performance Validation:** `P01–P06` remains `AWAITING VALIDATION` (Batch K2 next).


## Session 004 Batch K2 Primary Performance Benchmarks (`P01–P03` Complete, `9/9` Runs)
- **Raw Integrity (`benchmarks/results/{idle,gesture,voice}-{41,42,43}.{csv,json}`):** `9/9` `complete=True`, `60` samples/run (`540` total), `12` logical CPUs, `processes=2` all rows, `0.00e+00` CSV-to-JSON recalculation delta.
- **Individual Medians / Peaks:** `idle-41..43` (`396.47/399.02/399.05 MiB`, peak `399.07`, CPU `0.252/0.256/0.256%`, peak `0.770%`); `gesture-41..43` (`412.11/412.43/412.80 MiB`, peak `499.81`, CPU `8.203/7.818/8.138%`, peak `13.261%`); `voice-41..43` (`263.46/269.92/270.00 MiB`, peak `358.75`, CPU `16.743/11.534/19.458%`, peak `39.277%`).
- **Step 4 Medians vs Step 3:** Idle `399.019531 MiB` (`-0.16%`) / `0.256316%` CPU (`+1.31%` vs `0.253%` [`+1.48%` exact], `+0.003316 pp`); Gesture `412.425781 MiB` (`-19.03%`) / `8.137508%` CPU (`-3.81%`, `-0.322492 pp`); Voice `269.921875 MiB` (`-47.41%`) / `16.742742%` CPU (`-43.15%`, `-12.707258 pp`).
- **Remaining Performance Batch K3:** `P04` (combined provisional under `B01`), `P05` (startup latency), `P06` (quantitative lifecycle telemetry) pending.


## Session 004 Batch K3 Combined Resource Consolidation & Batch K4 Helper Checks
- **All `12/12` Resource Runs (`24/24` files, `720` samples):** `0.00e+00` JSON/CSV delta, `12` logical CPUs, `processes=2` all rows, elapsed end `60.844–61.688 s`.
- **Combined (`P04`, Provisional under `B01`):** `combined-41` (`247.000000 MiB`, peak `335.148438`; `12.174992%`, peak `34.225469%`), `combined-42` (`250.283203 MiB`, peak `337.039063`; `20.697486%`, peak `34.636700%`), `combined-43` (`250.453125 MiB`, peak `339.363281`; `17.115845%`, peak `34.218135%`). Aggregate median `250.283203 MiB` (`-20.81%` vs `316.07`) / `17.115845%` CPU (`-41.92%` / `-12.354155 pp` vs `29.47%`).
- **`benchmarks/step4_lifecycle_probe.py` Validation:** `py_compile` exit `0`, `--help` exit `0`, isolated `unittest` `2/2` passed in `8.648 s` (tree capture, transcript redaction, overwrite refusal, early-exit reporting). Live desktop `P05`/`P06` (`Batch K4`) remain `AWAITING VALIDATION`.

<!-- step4-checkpoint-2026-12-17-k4 -->
## 2026-12-17 — Step 4 checkpoint update

Prior evidence: 63/63 automated, 4/4 safe, 40/40 manual, 10/10 packaged user-reported passes; 3/3 prerequisites, 19/19 subcases and W05e separate. Resource runs 12/12, 720 samples. K4: 1/4 clean measured normal exits, 3 timeouts, 0 emergency-mode measurements; 4/4 user-confirmed hardware release. Planned startup medians HUD 21.516 s/audio 27.734 s, comparison uncertain. Full values and evidence limits in checkpoint handover.
