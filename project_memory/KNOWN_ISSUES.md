# Known issues
See A01–A16 in docs/CODEBASE_AUDIT.md. Windows runtime and resource measurements not verified.

## Session 002
All A01–A16 remain open; no runtime fixes. Latest local tree not directly accessible. Documentation merge and Git checkpoint pending.

## Session 003
All A01–A16 remain open. Dependency versions, hardware results and current local tree unverified.


## Session 003 final
A01–A16 retained. B01 (medium): inconsistent gesture/combined working set, run 5 near idle CPU, private memory absent; cause unknown, open. B02 (high): poor distant/noisy command accuracy, 37/60 correct, 23 wrong; 0 false activations in 180 seconds; root cause unknown; Steps 8–13. Open issues: 18.

## Session 004 (Step 4)
- A01 (`os_controller.py` `self.keyboard` AttributeError on `KeyPressAction`): **CLOSED (Resolved & Live-Validated)** — fixed in code (`self._keyboard`), verified via mocked keyboard suite (`tests/step4/test_os_controller.py`), and confirmed live in Batch 3 (`T16`, `T17`, `W03` `PASS`).
- A02 (`action_bus.py` duplicate `Action` union and unsafe drop-oldest): **CLOSED (Resolved & Live-Validated)** — fixed in code (`Action` union unified, strict capacity, tail `MoveAction` coalescing, release fail-safe, epoch protection), verified via `tests/step4/test_action_bus.py` & `test_os_controller.py`, and confirmed live across Batch 2 & Batch 5 (`T08`, `S4-03`, `S4-04` `PASS`).
- A13 (`HUD` and `TTS` unbounded queues, uncoordinated shutdown joins, missing held-input release): **CLOSED (Resolved & Live-Validated)** — verified by approved Round 3 code review, `63/63` automated tests, live `W02`/`T23`/`T24`/`S4-04`–`S4-10`/`W06`, all `19/19` targeted confirmations, and user-confirmed live `W05e` test.
- Remaining limitations documented: `core/tools/screen_tools.py` direct `pyautogui` calls remain outside `ActionBus` (Steps 17/18/29); `AgentEngine.run_command()` (`request_timeout_sec` per-request `HttpOptions(timeout)`, `L03`) and `analyze_screen_form()` synchronous `google-genai` HTTP calls, blocking `pynput` OS calls, and stalled PortAudio `stream.start()`/`close()` hardware calls (`L01` conservative `50ms` slice) cannot be forcibly preempted mid-kernel/socket call; `EmergencyStopEvent` delivery over bounded `EventBus` can reject under critical saturation while synchronous shutdown cancellations still execute.
- `docs/CODEBASE_AUDIT.md` absent from working tree and HEAD (`963e847` deleted the file introduced in `7396c21`); historical reference remains retrievable via `git show 7396c21:docs/CODEBASE_AUDIT.md` (not restored without user approval).
- B01 (deferred with user approval) and B02 retained open; A03–A12, A14–A16 retained open. **`A01`, `A02`, and `A13` are all CLOSED (Resolved & Live-Validated)**.


- Round 3 & Live Manual Acceptance notes:
  - `L01` retained & deferred to Steps 8–12: `AudioEngine._close_stream_bounded` conservative `min(0.05, ...)` lock wait may emit `stream_busy_timeout` if `stream.start()` runs `0.05s–0.18s`; safe and fail-conservative.
  - `L03` documented: `AgentEngine.request_timeout_sec` configures per-HTTP-request `HttpOptions(timeout=ms)` rather than cumulative AFC wall-clock time across `max_steps=5`; end-to-end deadline orchestration deferred to Steps 17–18.
  - `docs/CODEBASE_AUDIT.md` remains deleted (`963e847`) pending explicit user authorization to restore from `7396c21`.
  - Final Windows manual validation promoted from `AWAITING CONFIRMATION` to **`APPROVED`** (`40/40` tests + `3/3` prerequisites + `19/19` targeted confirmations + live `W05e` `PASS`, `A13` closed); `B01`, `B02`, `L01`, `L03` and runtime limits retained; performance benchmarking & PyInstaller smoke validation pending (Prompt K).

  - PyInstaller smoke findings (2026-12-16): `GestureFlow.exe --help` timed out after `10 s` (headless harness limit + `10.36 s` cold `import main` + `NULL_STDOUT_EXIT=1` for `argparse` under `console=False`); onedir bundle `dist/step4-smoke` is not a standalone installer or clean-machine verified package (`Steps 42–45`). Live `P01–P06` benchmarks & `PK01–PK10` remain `AWAITING VALIDATION`.

  - Batch K1 PyInstaller tracking & scope update (2026-12-17): `PK01–PK10` live workstation smoke tests `10/10` `PASS` (**`APPROVED` on tested workstation**); retained `--help` null-stdout `console=False` issue, onedir != standalone installer, clean-machine compatibility untested, code signing pending, first-run Whisper model availability consideration, Steps `42–45` scope, filename-pattern scan limitation, AND recorded **`GestureFlow.spec` untracked/ignored** (`.gitignore:16:*.spec`) reproducibility concern for checkpoint review. Performance benchmarking `P01–P06` (Batch K2) remains `AWAITING VALIDATION`.

  - Batch K2 benchmark anomalies & caveats (2026-12-17): `K08` (`voice` median RSS `269.92 MiB` sits `129.10 MiB` below `idle` `399.02 MiB` despite models remaining resident — working-set trim / state comparability caveat under `B01`), `K09` (bimodal `voice` CPU medians `11.53%–19.46%` driven by `21/60` `<1%` standby samples vs `28–33/60` `>=15%` Whisper bursts), `K10` (`gesture-41` 20s `~499 MiB` plateau before `-90.98 MiB` working-set drop, mirroring Step 3 `gesture-2`). Workload equivalence, private physical memory, and leak absence remain unverified by `60 s` RSS/CPU snapshots alone. `P04` (provisional), `P05`, `P06` pending (Batch K3).

  - Batch K3 combined & `K08–K10` consolidation (2026-12-17): `combined-41..43` provisional under `B01` (`148.74 MiB` below idle, max 1-step drops `~88–89 MiB`; `<2%` CPU counts `25/60`, `18/60`, `24/60`; `combined-41` first-10-sample CPU median `0.58%`). `K10` `gesture-41` dropped `-90.984375 MiB` over `1.016 s` (`499.800781 -> 408.816406 MiB`, `processes=2`). Full suite preserved; targeted follow-up deferred to Step 5+ resource work. `P05` startup latency and `P06` lifecycle telemetry remain `AWAITING VALIDATION` (`Batch K4`).

<!-- step4-checkpoint-2026-12-17-k4 -->
## 2026-12-17 — Step 4 checkpoint update

K11/K12: elevated and variable startup measurements with comparability uncertainty. K13: three 20 s normal shutdown observation timeouts; original root and child alive at deadline, eventual exit unverified. K14: missing emergency-mode quantitative run (run 4 was normal). K15: thread variation across independent launches; no leak established. Retain B01/B02/K08–K10/L01/L03 and packaging limitations. A13 historical closure retained; lifecycle aspect under renewed review.
