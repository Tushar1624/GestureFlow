# GestureFlow — Phase 1, Step 4 Combined Benchmark Review (Batch K3) & Batch K4 Preparation

**Date:** 2026-12-17
**Phase / Step:** Phase 1, Step 4 — Event-driven Application Architecture (`3/45` major steps completed)
**Base Git Checkpoint:** `a1752e7` (`chore: establish development environment and performance baseline`; uncommitted Step 4 architectural changes in working tree)
**Batch K3 Scope:** Complete 12-run resource suite (`idle`, `gesture`, `voice`, `combined`, runs `41–43`) + `K08–K10` consolidation + Batch K4 diagnostic probe ([step4_lifecycle_probe.py](file:///C:/Users/tpara/Desktop/GestureFlow/benchmarks/step4_lifecycle_probe.py))
**Performance Validation Verdict:** **`AWAITING VALIDATION`** *(all `12/12` resource runs complete, with `P04` combined provisional under `B01`; **`P05` startup latency and `P06` quantitative lifecycle telemetry remain pending via Batch K4**)*

---

## 1. Raw File Integrity and Sample Counts

Recalculated directly from all `24/24` files under `benchmarks/results/` (`{idle,gesture,voice,combined}-{41,42,43}.{csv,json}`):

- **Completed Runs:** **`12/12`** (`complete: true` on all JSON summaries)
- **Samples / Rows:** **`60`** samples per run, **`720`** total finite numeric samples (`0` missing/NaN values)
- **CPU Normalization:** `logical_cpus = 12` (identical formula in [sample.py](file:///C:/Users/tpara/Desktop/GestureFlow/benchmarks/sample.py))
- **Process Count:** Consistently **`2`** in every single row across all `720` samples
- **Elapsed Duration:** Final sample `elapsed_s` ranged **`60.844–61.688 s`**
- **CSV / JSON Consistency:** **`12/12`** exact agreement (`max_json_diff = 0.00e+00` across every run median and peak)

---

## 2. Individual Combined Workload Results (`P04`, Provisional under `B01`)

| Run | Samples | Median RAM (MiB) | Peak RAM (MiB) | Median CPU (%) | Peak CPU (%) | Processes |
|---|---:|---:|---:|---:|---:|---:|
| `combined-41` | 60 | 247.000000 | 335.148438 | 12.174992 | 34.225469 | 2 |
| `combined-42` | 60 | 250.283203 | 337.039063 | 20.697486 | 34.636700 | 2 |
| `combined-43` | 60 | 250.453125 | 339.363281 | 17.115845 | 34.218135 | 2 |

- **Step 4 Combined Aggregate (Median of Medians):**
  - **Median RAM:** **`250.283203 MiB`** *(highest peak: **`339.363281 MiB`**)*
  - **Median CPU:** **`17.115845%`** *(highest peak: **`34.636700%`**)*
- **Provisional Comparison vs. Step 3 Combined Reference (`316.07 MiB`, `29.47%`; raw CSV `316.074219 MiB`, `29.465831%`):**
  - **Numerical Differences:** **`-20.81%`** RAM (`-65.786797 MiB`; `-20.82%` exact) and **`-41.92%`** CPU (`-12.354155 pp`; `-41.91%` exact).
  - **Disposition:** Strictly **provisional under `B01`** — not a causally verified architectural improvement.

---

## 3. Complete Step 3 Versus Step 4 Resource Comparison

| Metric | Step 3 Baseline | Step 4 Measured (`runs 41–43`) | Absolute Change | Relative Change |
|---|---:|---:|---:|---:|
| **Idle median RAM (MiB)** | `399.66` | **`399.019531`** | `-0.640469 MiB` | `-0.16%` |
| **Gesture median RAM (MiB)** | `509.34` | **`412.425781`** | `-96.914219 MiB` | `-19.03%` |
| **Voice median RAM (MiB)** | `513.28` | **`269.921875`** | `-243.358125 MiB` | `-47.41%` |
| **Combined median RAM (MiB), provisional** | `316.07` | **`250.283203`** | `-65.786797 MiB` | `-20.81%` *(provisional)* |
| **Idle median CPU (%)** | `0.253` | **`0.256316`** | `+0.003316 pp` | `+1.31%` *(+1.48% exact)* |
| **Gesture median CPU (%)** | `8.46` | **`8.137508`** | `-0.322492 pp` | `-3.81%` |
| **Voice median CPU (%)** | `29.45` | **`16.742742`** | `-12.707258 pp` | `-43.15%` |
| **Combined median CPU (%), provisional** | `29.47` | **`17.115845`** | `-12.354155 pp` | `-41.92%` *(provisional)* |

- All six primary (`P01–P03`) median metrics sit within the proposed non-binding investigation thresholds (`+5%` RAM, `+10%` rel. Gesture/Voice CPU, `+0.5 pp` Idle CPU), which remain review guides rather than approved hard acceptance criteria.

---

## 4. `K08–K10` Anomaly Investigations

- **`K08` — Voice and Combined RSS Below Idle:**
  - Voice median RSS (`269.921875 MiB`) is **`129.097656 MiB`** (`~129.10 MiB`) below Idle (`399.019531 MiB`), and Combined median RSS (`250.283203 MiB`) is **`148.736328 MiB`** (`~148.74 MiB`) below Idle.
  - Process count stayed **`2`** in every row (`720/720`). Largest single-interval RSS drops observed were **`55.992–89.172 MiB`** (`~56–89 MiB`) across `voice-41..43` and **`87.621–89.184 MiB`** (`~88–89 MiB`) across `combined-41..43`.
  - Working-set trimming, model residency, workload intensity, and temporary Whisper inference allocations remain hypotheses rather than confirmed root causes; neither [AudioEngine](file:///C:/Users/tpara/Desktop/GestureFlow/core/audio_engine.py#L226-L254) nor [VisionEngine](file:///C:/Users/tpara/Desktop/GestureFlow/core/vision_engine.py#L156-L167) unloads models in Step 4.
- **`K09` — CPU Variability (`< 2%` CPU Cutoff):**
  - Low-CPU (`< 2%`) sample counts verified directly from CSVs:
    - `voice-41`: **`24/60`**; `voice-42`: **`24/60`**; `voice-43`: **`21/60`**
    - `combined-41`: **`25/60`** (with first-10-sample CPU median **`0.576963%`**, `~0.58%`); `combined-42`: **`18/60`**; `combined-43`: **`24/60`**
  - These low-CPU windows indicate intermittent activity / quiet gaps and reinforce workload comparability limitations; they do not establish a gesture processing failure.
- **`K10` — `gesture-41` Working-Set Reduction:**
  - Sample `20` (`elapsed_s = 20.328 s`): RSS **`499.800781 MiB`**, CPU `13.260790%`, `processes = 2`.
  - Sample `21` (`elapsed_s = 21.344 s`): RSS **`408.816406 MiB`**, CPU `9.611836%`, `processes = 2`.
  - Single-step change: **`-90.984375 MiB`** over **`1.016 s`**, with process count unchanged at `2` and active gesture CPU continuing (`~8–10%`). Characterized cleanly without attributing an unverified root cause or treating it as a Step 4 regression.
- **Anomaly Disposition:** All 12 measurements are preserved unmodified; `B01` and `K08–K10` remain retained for targeted investigation during Step 5 (`ResourceManager`) / optimization phases without requiring a redundant rerun of the entire Batch K2/K3 suite now.

---

## 5. `B01` Limitations

- `sample.py` tracks working-set `memory_info().rss`, not unique private physical memory (`uss`/private commit).
- Step 3 combined baseline runs (`1–5`) already exhibited large working-set divergence (`297.71–399.88 MiB`) and anomalous near-idle runs (`combined-4`, `combined-5`), keeping `B01` unresolved and all combined comparisons strictly provisional.
- 60-second RSS/CPU snapshots alone do not establish identical workload cadence, stabilization intervals, OS page residency, or absence of slow memory leaks.

---

## 6. Remaining Performance Acceptance Status

- **`P01` Idle:** **`3/3` runs complete** (`idle-41..43`)
- **`P02` Gesture:** **`3/3` runs complete** (`gesture-41..43`)
- **`P03` Voice:** **`3/3` runs complete** (`voice-41..43`)
- **`P04` Combined:** **`3/3` runs complete, provisional under `B01`** (`combined-41..43`)
- **`P05` Startup latency:** **`Pending`** (`Batch K4`)
- **`P06` Quantitative lifecycle telemetry:** **`Pending`** (`Batch K4`)
- **`PK01–PK10` PyInstaller workstation smoke:** **`10/10` user-reported `PASS`** (`APPROVED` on tested workstation)
- **`40/40` Manual Windows validation + `3/3` + `19/19` + `W05e` + Round 3 Code Review (`63/63`):** **`APPROVED`**
- **Closed Issues:** **`A01`, `A02`, `A13` CLOSED**
- **Retained Open Limitations:** `B01`, `B02`, `L01`, `L03`, `K08–K10`, `GestureFlow.spec` untracked/ignored reproducibility concern, `--help` windowed limitation, workstation-only packaging scope, direct `pyautogui` in `screen_tools.py`, unbounded `AudioEngine._audio_queue` (Step 8), non-interruptible external calls, and bounded `EventBus` emergency-event saturation.
- **Step 4 Status:** **`IN PROGRESS`** (`3/45` major steps closed at `a1752e7`; performance validation **`AWAITING VALIDATION`** until `P05` and `P06` complete).

---

## 7. Batch K4 Diagnostic Helper Design ([step4_lifecycle_probe.py](file:///C:/Users/tpara/Desktop/GestureFlow/benchmarks/step4_lifecycle_probe.py))

Created as a standalone development benchmark helper (Python stdlib + existing `psutil` only; zero production code or dependency modifications):

1. **Startup Measurement (`P05`):**
   - Launches `.\venv\Scripts\python.exe -u main.py` (unbuffered stdout/stderr merged into one `PIPE`) and captures monotonic `t_launch` and `launch_utc` before `subprocess.Popen`.
   - Background `LifecycleStdoutReader` daemon thread drains all output continuously (never blocking the app) and **discards raw lines** in memory—recording only the monotonic timestamp of `"[AUDIO] Ready."` (verified in `core/audio_engine.py:306`, immediately preceding `_ready_event.set()`).
   - Prompts the user concurrently to confirm when the GestureFlow HUD is **actually visible and responsive** (explicitly avoiding `MainWindowHandle` substitution and documenting human reaction delay separately).
   - Handles early process exit, missing readiness markers, and bounded timeouts (`--audio-timeout-sec 90`) honestly, recording `fresh_process_cache_unknown` (`unknown_fresh_process`) without falsely asserting cold cache.
2. **Quantitative Lifecycle Telemetry (`P06`):**
   - Samples the verified root process and recursive descendants (`--sample-seconds 5` after readiness) using the exact `sample.py` CPU normalization formula (`100 * delta_cpu / elapsed / logical_cpus`), collecting RSS MiB, normalized CPU %, process count, total thread count, and `(pid, create_time, name, role)` identities.
   - Prompts the user to press Enter and immediately perform either normal HUD close (`--shutdown normal`) or `Ctrl + Shift + Q` (`--shutdown emergency`), timing `prompt_ack_to_process_exit_s` (explicitly labeled as approximate user-assisted duration including reaction time, not internal `ServiceManager.shutdown()` timing) with a bounded `--shutdown-timeout-sec 20` wait (never forcibly killing processes).
   - Verifies tracked `(pid, create_time)` descendants plus matching `python`/`pythonw`/`GestureFlow` processes afterward without touching unrelated processes, asks user explicitly for camera & microphone release confirmation, writes exclusively (`mode="x"`) to `benchmarks/results/step4-lifecycle-{1..4}.json` (refusing to overwrite existing files), and closes pipes/joins reader thread cleanly.

---

## 8. Exact Helper Path & Batch K4 PowerShell Execution Instructions

- **Absolute Helper Path:** `C:\Users\tpara\Desktop\GestureFlow\benchmarks\step4_lifecycle_probe.py`
- **Run from `C:\Users\tpara\Desktop\GestureFlow`** (4 sequential runs — wait for each previous run and confirm clean process exit before launching the next):

```powershell
# Run 1 — Normal close (fresh process)
.\venv\Scripts\python.exe benchmarks\step4_lifecycle_probe.py --run 1 --shutdown normal

# Run 2 — Normal close
.\venv\Scripts\python.exe benchmarks\step4_lifecycle_probe.py --run 2 --shutdown normal

# Run 3 — Normal close
.\venv\Scripts\python.exe benchmarks\step4_lifecycle_probe.py --run 3 --shutdown normal

# Run 4 — Emergency stop (Ctrl + Shift + Q)
.\venv\Scripts\python.exe benchmarks\step4_lifecycle_probe.py --run 4 --shutdown emergency
```

- Output JSONs generated automatically (overwrite-protected):
  - `benchmarks\results\step4-lifecycle-1.json` .. `step4-lifecycle-4.json`

---

## 9. Actual Helper Verification Results

Executed inside isolated validation environment (does **not** replace live desktop `P05`/`P06` execution):

- `.\venv\Scripts\python.exe -m py_compile benchmarks\step4_lifecycle_probe.py`: exit **`0`**
- `.\venv\Scripts\python.exe benchmarks\step4_lifecycle_probe.py --help`: exit **`0`**
- Isolated unittest harness (`test_lifecycle_probe.py` against mocked child-spawning target & early-exit target in temporary directory): **`Ran 2 tests in 8.648s — OK`** (`PROBE_TEST_EXIT=0`):
  - Verified recursive child-process tracking (`process_count.max >= 2`), unbuffered `[AUDIO] Ready.` timestamp capture, thread-count/CPU/RSS calculation, zero leftover tracked processes, exclusion/non-persistence of sensitive output strings (`SECRET_USER_TRANSCRIPT_DO_NOT_SAVE`), refusal to overwrite an existing output file, and honest missing-marker reporting on unexpected exit code `7`.

---

## 10. Files Created and Updated

- **Created:**
  - [step4_lifecycle_probe.py](file:///C:/Users/tpara/Desktop/GestureFlow/benchmarks/step4_lifecycle_probe.py)
  - [STEP_04_COMBINED_BENCHMARK_REVIEW.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/reports/STEP_04_COMBINED_BENCHMARK_REVIEW.md)
- **Updated:**
  - [STEP_04_PERFORMANCE_REPORT.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/reports/STEP_04_PERFORMANCE_REPORT.md)
  - [PERFORMANCE.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/PERFORMANCE.md)
  - [ROADMAP.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/ROADMAP.md)
  - [PROJECT_CONTEXT.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/PROJECT_CONTEXT.md), [CURRENT_STATUS.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/CURRENT_STATUS.md), [DEVELOPMENT_LOG.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/DEVELOPMENT_LOG.md), [DECISIONS.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/DECISIONS.md), [KNOWN_ISSUES.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/KNOWN_ISSUES.md), [TEST_RESULTS.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/TEST_RESULTS.md), [NEXT_STEPS.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/NEXT_STEPS.md)

---

## 11. Remaining Blockers and Next Action

- **Remaining Blockers before Performance Acceptance & Step 4 Checkpoint:** Live desktop **`P05` (Startup Latency)** and **`P06` (Quantitative Lifecycle & Hardware-Release Telemetry)** via **Batch K4**, plus resolving how untracked/ignored `GestureFlow.spec` should be handled at final checkpoint review.
- **Next Action:** Run the 4 `benchmarks\step4_lifecycle_probe.py` commands in Section 8 on your Windows desktop (`step4-lifecycle-1.json` through `step4-lifecycle-4.json`) and return the outputs for final Batch K4 / Step 4 performance consolidation.
