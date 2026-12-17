# GestureFlow — Phase 1, Step 4 Performance Validation Report

**Date:** 2026-12-16
**Phase / Step:** Phase 1, Step 4 — Event-driven Application Architecture (`3/45` major steps completed)
**Base Git Checkpoint:** `a1752e7` (`chore: establish development environment and performance baseline`, uncommitted Step 4 architectural changes in working tree)
**Performance Validation Verdict:** **`AWAITING VALIDATION`** *(Batch K2+K3 resource suite **`12/12` runs complete** (`P01–P03` complete, `P04` combined provisional under `B01`); **`P05` startup latency and `P06` lifecycle telemetry remain pending via Batch K4** [step4_lifecycle_probe.py](file:///C:/Users/tpara/Desktop/GestureFlow/benchmarks/step4_lifecycle_probe.py))*

---

## 1. Executive Summary

Automated Step 4 preflight checks, queue/concurrency sanity checks, and environment/baseline verification passed (`63/63` mocked unit tests, `4/4` `benchmarks/safe_checks.py`, `0` leaked threads, `0` dependency drift vs Step 3). All **`12/12`** Step 4 resource runs (`720` samples, `processes=2`, `0.00e+00` JSON/CSV mismatch) are now complete: median Idle RAM `399.02 MiB` (`-0.16%`) / `0.256%` CPU (`+0.0033 pp`), Gesture RAM `412.43 MiB` (`-19.03%`) / `8.14%` CPU (`-3.81%`), Voice RAM `269.92 MiB` (`-47.41%`) / `16.74%` CPU (`-43.15%`), and provisional Combined RAM `250.28 MiB` (`-20.81%`) / `17.12%` CPU (`-41.92%`).

All six primary medians fall within proposed investigation thresholds, while anomalies `K08–K10` and `B01` working-set/workload caveats prevent causal claims (see [STEP_04_PRIMARY_BENCHMARK_REVIEW.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/reports/STEP_04_PRIMARY_BENCHMARK_REVIEW.md) and [STEP_04_COMBINED_BENCHMARK_REVIEW.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/reports/STEP_04_COMBINED_BENCHMARK_REVIEW.md)). Because the earlier inline PowerShell `P05`/`P06` snippet had measurement limitations (`MainWindowHandle` vs responsiveness, stdout buffering), **`P05` and `P06`** now use [step4_lifecycle_probe.py](file:///C:/Users/tpara/Desktop/GestureFlow/benchmarks/step4_lifecycle_probe.py) (**Batch K4**, **`AWAITING VALIDATION`**).

---

## 2. Environment Comparison (Step 3 vs. Step 4)

| Attribute | Step 3 (`benchmarks/results/environment.json`) | Step 4 Observed (2026-12-16) | Comparability Impact |
|---|---|---|---|
| **OS / Build** | `Windows` `10.0.26300` (`AMD64`) | `Windows` `11` (`10.0.26300`, `AMD64`) | Equivalent |
| **Python / Venv** | `3.12.10` (`virtualenv: true`) | `3.12.10` (`C:\Users\tpara\Desktop\GestureFlow\venv`) | Equivalent |
| **CPU Model** | `13th Gen Intel(R) Core(TM) i5-13420H` | `13th Gen Intel(R) Core(TM) i5-13420H` (via Windows registry `ProcessorNameString`) | Equivalent (`Get-CimInstance Win32_Processor` blocked in sandbox) |
| **CPU Cores** | `8` physical / `12` logical | `8` physical / `12` logical | Equivalent |
| **Total RAM** | `16,791,052,288` bytes (`15.64 GiB`) | `16,791,052,288` bytes (`15.64 GiB`) | Equivalent |
| **Available RAM (pre-test)** | Not recorded in `environment.json` | `5,284,638,720` bytes (`4.92 GiB`, `68.5%` used) | Monitor background apps before live runs |
| **Power Scheme / AC** | Not recorded in `environment.json` | `Balanced` (`381b4222-f694-41f0-9685-ff5bb260df2e`), `88%` battery, AC plugged in (`power_plugged: true`) | Keep AC plugged in + `Balanced` during runs |
| **Dependencies** | `benchmarks/results/requirements.snapshot.txt` | Exact `0`-diff match vs `requirements.snapshot.txt`; `PyInstaller 6.22.3` (`2026.10` hooks), `faster-whisper 1.2.1`, `ctranslate2 4.9.1` | Equivalent |
| **Whisper / Audio Config** | Default (`base`, `int8`, `english`) | Default (`model_size="base"`, `device="cpu"`, `compute_type="int8"`, `language="english"`, `16000 Hz`) | User `%APPDATA%\GestureFlow\user_settings.json` not read to protect credentials |
| **Camera / Audio Hardware** | Live user desktop webcam/mic | Desktop `H01–H02` confirmed by user; sandbox sees `8` inputs / `8` outputs (`default_io=[1, 4]`), `cam0=False` | User-assisted live execution required for `P01–P06` |
| **Source State** | Clean Step 3 commit `a1752e7` | Uncommitted Step 4 changes atop `a1752e7` | Expected delta under test |

> [!NOTE]
> `Compare-Object` between `benchmarks/results/requirements.snapshot.txt` and `.\venv\Scripts\python.exe` installed distributions returned **zero differences**, confirming zero packages were added, upgraded, or removed during Step 4.

---

## 3. Baseline Methodology (Step 3 Reference)

Verified directly from [BASELINE_PROTOCOL.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/BASELINE_PROTOCOL.md), [BASELINE_REPORT.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/BASELINE_REPORT.md), and [sample.py](file:///C:/Users/tpara/Desktop/GestureFlow/benchmarks/sample.py):

- **Sampling Window:** `60` seconds per run at `1` second intervals (`samples = 60`), after service initialization and `~30` seconds of stabilization.
- **Process-Tree Accounting:** Root GestureFlow process plus all recursive child processes (`[root, *root.children(recursive=True)]`).
- **Memory Metric:** Sum of `memory_info().rss` across the process tree converted to MiB (`/ 1048576`). *(Represents working-set RSS, not unique private physical bytes.)*
- **CPU Normalization:** `100 * sum(delta_user + delta_system) / elapsed_s / logical_cpus` where `logical_cpus = 12`.
- **Lifecycle Independence:** Each run (`41`, `42`, `43`) uses a fresh GestureFlow application launch and clean shutdown afterward.

---

## 4. Exact Benchmark Commands (User-Assisted Desktop Execution)

Run these commands from `C:\Users\tpara\Desktop\GestureFlow` using **two Windows PowerShell terminals**:

- **Terminal A** launches GestureFlow and hosts the application lifecycle.
- **Terminal B** identifies the verified GestureFlow PID (`$gfPid`) and executes [sample.py](file:///C:/Users/tpara/Desktop/GestureFlow/benchmarks/sample.py) with non-conflicting run IDs **`41`, `42`, `43`**.

> [!IMPORTANT]
> Never use `$PID` as a custom variable name in PowerShell because `$PID` is a reserved automatic variable. Always verify `$gfPid` visually before sampling and never terminate unrelated Python processes.

### Step A — Discover Verified PID (Terminal B, after starting GestureFlow in Terminal A)

```powershell
Get-CimInstance Win32_Process |
    Where-Object {
        $_.Name -match '^(pythonw?|GestureFlow)\.exe$' -and
        $_.CommandLine -match 'GestureFlow|main\.py'
    } |
    Select-Object ProcessId, ParentProcessId, Name, CommandLine

$gfPid = [int](Read-Host "Enter the verified GestureFlow process ID")
```

### Step B — Resource Benchmark Commands (`P01–P04`, Terminal A + Terminal B)

For **each run (`41`, `42`, `43`)** of each scenario:
1. **Terminal A:** Start a fresh instance: `.\venv\Scripts\python.exe main.py`.
2. Wait until `[AUDIO] Ready.` prints and let it settle for **~30 seconds**.
3. **Terminal B:** Look up `$gfPid` and run the exact sampler command below:

| Workload | Terminal A User State / Action During 60s | Exact Terminal B Commands (`--run 41, 42, 43`) |
|---|---|---|
| **P01 — Idle / Standby** | Keep in default `STANDBY` (`SLEEPING`). No gestures, no dictation, no Gemini requests. | `.\venv\Scripts\python.exe benchmarks\sample.py --pid $gfPid --scenario idle --seconds 60 --run 41` *(repeat fresh lifecycle for `42`, `43`)* |
| **P02 — Gesture-Only** | Say `"wake on"` (`ACTIVE`). Continuously perform normal pointer sweeps and harmless clicks for 60s. Silence voice/dictation. | `.\venv\Scripts\python.exe benchmarks\sample.py --pid $gfPid --scenario gesture --seconds 60 --run 41` *(repeat fresh lifecycle for `42`, `43`)* |
| **P03 — Voice-Only** | Keep hands out of camera view; open disposable Notepad; issue `"wake on"`, local voice commands (`scroll down`, `left click`), `"start writing"`, brief dictation, `"stop writing"`. | `.\venv\Scripts\python.exe benchmarks\sample.py --pid $gfPid --scenario voice --seconds 60 --run 41` *(repeat fresh lifecycle for `42`, `43`)* |
| **P04 — Combined** *(Provisional)* | In `ACTIVE`, simultaneously sweep pointer while speaking local voice commands / dictation into disposable Notepad for 60s. No Gemini requests. | `.\venv\Scripts\python.exe benchmarks\sample.py --pid $gfPid --scenario combined --seconds 60 --run 41` *(repeat fresh lifecycle for `42`, `43`)* |

4. Close GestureFlow cleanly (`window_close` or `Ctrl+Shift+Q` outside measurement) before starting the next run.

### Step C & D — Batch K4 Startup Latency (`P05`) & Lifecycle Telemetry (`P06`) via [step4_lifecycle_probe.py](file:///C:/Users/tpara/Desktop/GestureFlow/benchmarks/step4_lifecycle_probe.py)

*(Supersedes the earlier inline PowerShell `MainWindowHandle` snippet, avoiding buffered stdout and substituting responsiveness; run 3 normal + 1 emergency stop cycles sequentially from `C:\Users\tpara\Desktop\GestureFlow`):*

```powershell
.\venv\Scripts\python.exe benchmarks\step4_lifecycle_probe.py --run 1 --shutdown normal
.\venv\Scripts\python.exe benchmarks\step4_lifecycle_probe.py --run 2 --shutdown normal
.\venv\Scripts\python.exe benchmarks\step4_lifecycle_probe.py --run 3 --shutdown normal
.\venv\Scripts\python.exe benchmarks\step4_lifecycle_probe.py --run 4 --shutdown emergency
```

---

## 5. Individual Run Measurements

### Verified Step 3 Baseline Runs (`benchmarks/results/*.json`)

| Scenario | Run | Samples | Median RSS (MiB) | Peak RSS (MiB) | Median CPU (%) | Peak CPU (%) | Notes |
|---|---:|---:|---:|---:|---:|---:|---|
| `idle` | 1 | 60 | 399.77 | 399.80 | 0.379% | 0.898% | Verified Step 3 JSON |
| `idle` | 2 | 60 | 399.66 | 399.78 | 0.253% | 0.769% | Verified Step 3 JSON |
| `idle` | 3 | 60 | 399.66 | 400.03 | 0.128% | 0.757% | Verified Step 3 JSON |
| `gesture` | 1 | 60 | 509.34 | 509.38 | 8.33% | 12.19% | Verified Step 3 JSON |
| `gesture` | 2 | 60 | 509.34 | 509.34 | 8.47% | 13.73% | Verified Step 3 JSON |
| `gesture` | 3 | 60 | 399.05 | 399.12 | 8.46% | 12.44% | Verified Step 3 JSON (`B01` low-RSS outlier) |
| `voice` | 1 | 60 | 511.46 | 599.46 | 28.62% | 43.03% | Verified Step 3 JSON |
| `voice` | 2 | 60 | 513.28 | 600.65 | 29.45% | 43.70% | Verified Step 3 JSON |
| `voice` | 3 | 60 | 518.91 | 603.97 | 31.53% | 44.09% | Verified Step 3 JSON |
| `combined` | 1 | 60 | 324.74 | 515.44 | 28.21% | 43.44% | `B01` inconsistent baseline |
| `combined` | 2 | 60 | 314.33 | 402.45 | 32.43% | 43.95% | `B01` inconsistent baseline |
| `combined` | 3 | 60 | 316.07 | 403.18 | 29.47% | 43.02% | `B01` inconsistent baseline |
| `combined` | 4 | 60 | 297.71 | 385.80 | 0.63% | 33.48% | `B01` anomalous near-idle CPU |
| `combined` | 5 | 60 | 399.88 | 399.93 | 0.37% | 1.64% | `B01` excluded from Step 3 active aggregate |

### Step 4 Individual Runs (`41`, `42`, `43`)

| Scenario | Run | Samples | Median RSS (MiB) | Peak RSS (MiB) | Median CPU (%) | Peak CPU (%) | Process Count | Thread Count | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `P01` (`idle`) | `41` | 60 | 396.472656 | 399.070313 | 0.252342 | 0.769704 | 2 | Not recorded | `COMPLETE` |
| `P01` (`idle`) | `42` | 60 | 399.019531 | 399.046875 | 0.256442 | 0.768947 | 2 | Not recorded | `COMPLETE` |
| `P01` (`idle`) | `43` | 60 | 399.046875 | 399.054688 | 0.256316 | 0.769704 | 2 | Not recorded | `COMPLETE` |
| `P02` (`gesture`) | `41` | 60 | 412.111328 | 499.808594 | 8.202612 | 13.260790 | 2 | Not recorded | `COMPLETE` (`K10`) |
| `P02` (`gesture`) | `42` | 60 | 412.425781 | 412.593750 | 7.817626 | 11.790518 | 2 | Not recorded | `COMPLETE` |
| `P02` (`gesture`) | `43` | 60 | 412.796875 | 412.933594 | 8.137508 | 11.790518 | 2 | Not recorded | `COMPLETE` |
| `P03` (`voice`) | `41` | 60 | 263.455078 | 350.679688 | 16.742742 | 34.764984 | 2 | Not recorded | `COMPLETE` (`K08`/`K09`) |
| `P03` (`voice`) | `42` | 60 | 269.921875 | 358.746094 | 11.534203 | 39.277199 | 2 | Not recorded | `COMPLETE` (`K08`/`K09`) |
| `P03` (`voice`) | `43` | 60 | 269.998047 | 358.675781 | 19.458131 | 34.251847 | 2 | Not recorded | `COMPLETE` (`K08`/`K09`) |
| `P04` (`combined`) | `41` | 60 | 247.000000 | 335.148438 | 12.174992 | 34.225469 | 2 | Not recorded | `COMPLETE` *(Provisional `B01`)* |
| `P04` (`combined`) | `42` | 60 | 250.283203 | 337.039063 | 20.697486 | 34.636700 | 2 | Not recorded | `COMPLETE` *(Provisional `B01`)* |
| `P04` (`combined`) | `43` | 60 | 250.453125 | 339.363281 | 17.115845 | 34.218135 | 2 | Not recorded | `COMPLETE` *(Provisional `B01`)* |

---

## 6. Aggregated Measurements

- **Step 3 Verified Medians (of run medians):**
  - **Idle:** `399.66 MiB` RAM (`399.656250`), `0.253%` CPU (`0.252586%`)
  - **Gesture:** `509.34 MiB` RAM (`509.339844`), `8.46%` CPU (`8.460031%`)
  - **Voice:** `513.28 MiB` RAM (`513.277344`), `29.45%` CPU (`29.449446%`)
  - **Combined (Provisional):** `316.07 MiB` RAM (`316.074219`), `29.47%` CPU (`29.465831%`)
- **Step 4 Verified Batch K2+K3 Medians (of run medians, runs `41–43`):**
  - **Idle (`P01`):** **`399.019531 MiB`** RAM (max peak `399.070313 MiB`), **`0.256316%`** CPU (max peak `0.769704%`)
  - **Gesture (`P02`):** **`412.425781 MiB`** RAM (max peak `499.808594 MiB`), **`8.137508%`** CPU (max peak `13.260790%`)
  - **Voice (`P03`):** **`269.921875 MiB`** RAM (max peak `358.746094 MiB`), **`16.742742%`** CPU (max peak `39.277199%`)
  - **Combined (`P04`, Provisional under `B01`):** **`250.283203 MiB`** RAM (max peak `339.363281 MiB`), **`17.115845%`** CPU (max peak `34.636700%`)

---

## 7. Step 3 Versus Step 4 Comparison

| Metric | Step 3 Baseline | Step 4 Measured | Relative Change | Status |
|---|---:|---:|---:|---|
| **Idle median RAM** | `399.66 MiB` | `399.019531 MiB` | `-0.16%` | `COMPLETE` (`3/3`) |
| **Gesture median RAM** | `509.34 MiB` | `412.425781 MiB` | `-19.03%` | `COMPLETE` (`3/3`, `K10`) |
| **Voice median RAM** | `513.28 MiB` | `269.921875 MiB` | `-47.41%` | `COMPLETE` (`3/3`, `K08` caveat) |
| **Combined median RAM** *(Provisional)* | `316.07 MiB` | `250.283203 MiB` | `-20.81%` *(provisional)* | `COMPLETE` (`3/3`, `B01` provisional) |
| **Idle median CPU** | `0.253%` | `0.256316%` | `+1.31%` *(+1.48% exact)* | `COMPLETE` (`3/3`) |
| **Gesture median CPU** | `8.46%` | `8.137508%` | `-3.81%` | `COMPLETE` (`3/3`) |
| **Voice median CPU** | `29.45%` | `16.742742%` | `-43.15%` | `COMPLETE` (`3/3`, `K09` caveat) |
| **Combined median CPU** *(Provisional)* | `29.47%` | `17.115845%` | `-41.92%` *(provisional)* | `COMPLETE` (`3/3`, `B01`/`K09` provisional) |
| **HUD startup median** | `5.96 s` | — | — | `AWAITING VALIDATION` (`P05`, Batch K4) |
| **Audio readiness median** | `20.63 s` | — | — | `AWAITING VALIDATION` (`P05`, Batch K4) |

---

## 8. Absolute and Relative Changes

- **Idle RAM:** `-0.640469 MiB` (`-0.16%`)
- **Gesture RAM:** `-96.914219 MiB` (`-19.03%`)
- **Voice RAM:** `-243.358125 MiB` (`-47.41%`)
- **Combined RAM (Provisional):** `-65.786797 MiB` (`-20.81%` vs `316.07`; `-20.82%` exact)
- **Idle CPU:** `+0.003316 pp` (`+1.31%` vs published `0.253%`; `+0.003729 pp` / `+1.48%` exact)
- **Gesture CPU:** `-0.322492 pp` (`-3.81%`)
- **Voice CPU:** `-12.707258 pp` (`-43.15%`)
- **Combined CPU (Provisional):** `-12.354155 pp` (`-41.92%` vs `29.47%`; `-41.91%` exact)
- **`P05`, `P06`:** **`AWAITING VALIDATION`** *(Batch K4)*.

---

## 9. Startup Latency Results

- **Step 3 Reference:** HUD startup median `5.96 seconds`; Audio readiness median `20.63 seconds`.
- **Step 4 Live (`P05`):** **`AWAITING VALIDATION`** (pending 3 user desktop runs covering cold vs. warm startup).
- **Source-Only Diagnostic Observation (`.venv`):** Importing `main` in isolation (`python -c "import main"`) took **`10.36 s`** due to eager module imports (`google.genai`, `mediapipe`, `faster_whisper`, `customtkinter`) — *not* directly comparable to Step 3 `5.96 s` HUD startup because exact desktop cache state and Step 3 stopwatch origin differ; do not treat as a live `P05` measurement.

---

## 10. Lifecycle and Resource Cleanup Measurements

- **Live `P06` Cycles (3 normal + 1 emergency stop with PID/thread capture):** **`AWAITING VALIDATION`** (user-confirmed qualitative `S4-09`/`S4-10` passed in manual acceptance, but quantitative `P06` PID/thread/RAM/shutdown-time telemetry has not yet been captured).
- **Automated Worker-Thread Cleanup Verification:** Running all `63` mocked tests in `tests/step4/` recorded **`LEFTOVER_THREADS= []`** (`WAS_SUCCESS= True`, `17.410 s`).

---

## 11. Queue and Concurrency Sanity Checks

Verified directly from current source modules and `63/63` automated tests in `tests/step4/` (no extra runtime overhead injected into production paths):

| Component | Configured Bound / Mechanism | Overload / Cancellation Policy | Verified Status |
|---|---|---|---|
| `ActionBus` ([action_bus.py](file:///C:/Users/tpara/Desktop/GestureFlow/core/action_bus.py)) | Strict bounded `maxsize=200` (`main.py:38`) | Coalesces trailing `MoveAction`; evicts trailing move for non-coalescible action; release fail-safe + stale press purge; press-generation epochs; observable `ActionPublishResult` / `ActionBusMetrics` | Code & test verified (`10` tests) |
| `EventBus` ([event_bus.py](file:///C:/Users/tpara/Desktop/GestureFlow/core/event_bus.py)) | Bounded `maxsize=256` (`main.py:36`), single `EventBusDispatcher` thread | Coalesces replaceable `MicStateChangedEvent`; rejects critical events cleanly when saturated without overload recursion; FIFO `flush()` | Code & test verified (`8` tests) |
| `BoundedUIQueue` ([hud_app.py](file:///C:/Users/tpara/Desktop/GestureFlow/ui/hud_app.py)) | `maxsize=64` | Coalesces replaceable HUD status/transcript updates; releases `CaptureHideRequest` waiters on timeout/close; Tk mutations strictly main-thread | Code & test verified (`test_queues_and_polling.py`) |
| `TTSEngine` ([tts_engine.py](file:///C:/Users/tpara/Desktop/GestureFlow/core/tts_engine.py)) | `maxsize=16` | Releases blocked speech waiters on rejection/cancellation/init failure/stop; cleans COM references before `CoUninitialize()` | Code & test verified (`test_queues_and_polling.py`) |
| `VisionEngine` ([vision_engine.py](file:///C:/Users/tpara/Desktop/GestureFlow/core/vision_engine.py)) | `threading.Condition` wait in `STANDBY` | Eliminates busy standby spin; wakes deterministically on state transition or `stop()` | Code & test verified |
| `screen_tools` HTTP ([screen_tools.py](file:///C:/Users/tpara/Desktop/GestureFlow/core/tools/screen_tools.py)) | `_vision_worker_sem = BoundedSemaphore(1)` (`_MAX_OUTSTANDING_VISION_WORKERS = 1`) | Single-flight daemon HTTP worker with exact-once rollback on thread launch error (`M02`) and `types.HttpOptions(timeout=...)` (`N03`) | Code & test verified (`7` tests) |
| `ServiceManager` ([service_manager.py](file:///C:/Users/tpara/Desktop/GestureFlow/core/service_manager.py)) | Explicit 7-service order, `total_shutdown_budget_sec=6.0` | Reverse-order stop, permanent monotonic cancellation, `ShutdownReport` flags `clean=False` on blocked startup/timeout (`M01`), late cleanup handoff | Code & test verified (`13` tests) |
| `AudioEngine._audio_queue` ([audio_engine.py](file:///C:/Users/tpara/Desktop/GestureFlow/core/audio_engine.py)) | Standard `queue.Queue()` (unbounded) | **Intentionally retained outside Step 4 scope**; bounded shared capture ring buffer belongs to **Step 8** | Scope documented accurately |

---

## 12. B01 Comparability Limitations

- **Preserved Issue `B01`:** In Step 3, `gesture-3` (`399.05 MiB`), `combined-4` (`0.63%` CPU), and `combined-5` (`0.37%` CPU, `399.88 MiB`) displayed inconsistent working-set and near-idle CPU behavior whose root cause was never resolved before Step 3 closure.
- Therefore, **`P04` (Combined Voice + Gesture)** measurements in Step 4 **must remain provisional and separate** from `P01–P03` primary acceptance comparisons; no claim of combined-workload speedup or RAM reduction can be made against Step 3.
- Process-tree RSS sums working-set pages across processes and can share DLL pages across child processes, so it must not be conflated with unique private physical memory.

---

## 13. Proposed Threshold Assessment

| Proposed Investigation Threshold | Assessment Status | Notes |
|---|---|---|
| Median RAM increase `<= +5%` | **Within threshold** (`P01–P03`) | `-0.16%` / `-19.03%` / `-47.41%` (`K08`/`B01` caveats) |
| Gesture & voice median CPU increase `<= +10%` relative | **Within threshold** (`P02–P03`) | `-3.81%` / `-43.15%` (`K09` bimodal caveat) |
| Idle CPU increase `<= +0.5 percentage points` | **Within threshold** (`P01`) | `+0.003316 pp` |
| Median startup latency increase `<= +10%` | `AWAITING VALIDATION` | Requires `P05` (Batch K3) |
| No unexplained persistent process/thread accumulation | Partial (`processes=2` in `41–43`; `P06` pending) | `LEFTOVER_THREADS=[]` in `tests/step4`; live `P06` pending |
| No unbounded queue growth in tested Step 4 queues | `PASS` (code/test verified) | `ActionBus(200)`, `EventBus(256)`, `BoundedUIQueue(64)`, `TTSEngine(16)` |
| No new safety-related regression | `PASS` (`63/63` automated, `40/40` manual, `10/10` EXE smoke) | Re-verified pre- & post-reporting |

---

## 14. Anomalies and Investigation Findings

1. **`K08` — Voice RSS Below Idle RSS (`269.92` vs `399.02 MiB`):** All 3 voice runs started at `257.5–269.9 MiB` and spiked `+61–92 MiB` during Whisper bursts (matching Step 3 `combined-1..4` working-set trimming behavior) with `processes=2` constant; neither `AudioEngine` nor `VisionEngine` unloads models in Step 4, so `-47.41%` is **not** claimed as an architectural RAM saving. See [STEP_04_PRIMARY_BENCHMARK_REVIEW.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/reports/STEP_04_PRIMARY_BENCHMARK_REVIEW.md).
2. **`K09` — Voice CPU Variability (`11.53%–19.46%`):** Step 4 `voice-41..43` all show `21/60` near-zero CPU samples (`< 1%`) and `28–33/60` high-CPU Whisper samples (`>= 15%`), placing the median directly on the bimodal gap; Step 3 `voice-1..3` had `0/60` samples `< 1%` CPU (consistent with active `VisionEngine` overhead throughout Step 3 voice runs).
3. **`K10` — `gesture-41` Peak (`499.81 MiB`):** Sustained `20 s` initial plateau followed by an abrupt `-90.98 MiB` working-set drop at `s21` (mirroring Step 3 `gesture-2`'s `-110.57 MiB` drop at `s45`), not a transient 1-sample spike.
4. **Sandbox Webcam Limitation & Cold Import Note:** `cv2.VideoCapture(0).isOpened()` returned `False` inside the sandbox; `.venv` `import main` took `10.36 s` (not a `P05` substitute).

---

## 15. Raw Measurement File Paths

- **Preserved Step 3 Baseline Data (untouched):**
  - `benchmarks/results/idle-1.{csv,json}` .. `idle-3.{csv,json}`
  - `benchmarks/results/gesture-1.{csv,json}` .. `gesture-3.{csv,json}`
  - `benchmarks/results/voice-1.{csv,json}` .. `voice-3.{csv,json}`
  - `benchmarks/results/combined-1.{csv,json}` .. `combined-5.{csv,json}`
  - `benchmarks/results/environment.json`, `benchmarks/results/requirements.snapshot.txt`
- **Verified Step 4 Batch K2+K3 Files (`12/12` runs complete, `24/24` files):**
  - `benchmarks/results/idle-41.{csv,json}` .. `idle-43.{csv,json}`
  - `benchmarks/results/gesture-41.{csv,json}` .. `gesture-43.{csv,json}`
  - `benchmarks/results/voice-41.{csv,json}` .. `voice-43.{csv,json}`
  - `benchmarks/results/combined-41.{csv,json}` .. `combined-43.{csv,json}`
- **Pending Batch K4 Target Files (via `benchmarks/step4_lifecycle_probe.py`):**
  - `benchmarks/results/step4-lifecycle-{1,2,3,4}.json` (`P05` & `P06`)

---

## 16. Tests That Could Not Be Executed Yet (Remaining Batch K4)

- **`P01–P04`:** **Executed & Verified (`12/12` runs complete; `P04` provisional under `B01`).**
- **`P05` Startup Latency** (runs `1–3` via `step4_lifecycle_probe.py`): Pending Batch K4.
- **`P06` Repeated Lifecycle & Process/Thread Telemetry** (runs `1–3` normal + run `4` emergency stop via `step4_lifecycle_probe.py`): Pending Batch K4.

---

## 17. Final Performance Verdict

**`AWAITING VALIDATION`** — Batch K2+K3 (`P01–P04`, `12/12` runs, `720` samples) is complete (`K08–K10` & `B01` caveats documented in [STEP_04_COMBINED_BENCHMARK_REVIEW.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/reports/STEP_04_COMBINED_BENCHMARK_REVIEW.md)), while **`P05` startup latency and `P06` quantitative lifecycle telemetry** remain pending via Batch K4.

---

## 18. Recommended Next Action

Execute the 4 **`benchmarks\step4_lifecycle_probe.py`** runs (`--run 1..3 --shutdown normal`, `--run 4 --shutdown emergency`) for **Batch K4** and return `benchmarks/results/step4-lifecycle-{1..4}.json` for final Step 4 performance acceptance consolidation.
