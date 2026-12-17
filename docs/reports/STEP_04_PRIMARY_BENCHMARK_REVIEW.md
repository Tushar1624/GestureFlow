# GestureFlow — Phase 1, Step 4 Primary Benchmark Review (Batch K2)

**Date:** 2026-12-17
**Phase / Step:** Phase 1, Step 4 — Event-driven Application Architecture (`3/45` major steps completed)
**Base Git Checkpoint:** `a1752e7` (`chore: establish development environment and performance baseline`; uncommitted Step 4 architectural changes in working tree)
**Batch K2 Scope:** Primary workloads `P01` (`idle-41..43`), `P02` (`gesture-41..43`), and `P03` (`voice-41..43`)
**Overall Performance Validation Status:** **`AWAITING VALIDATION`** *(Batch K2 `P01–P03` runs `9/9` verified complete; `P04` combined provisional, `P05` startup latency, and `P06` quantitative lifecycle telemetry remain pending)*

---

## 1. Executive Summary

All **`9/9`** Batch K2 primary performance runs (`idle-41..43`, `gesture-41..43`, `voice-41..43`) stored under `benchmarks/results/` passed raw CSV/JSON integrity verification (`60` samples per run, `540` total samples, `12` logical CPUs, zero missing or non-finite values, exact `0.00e+00` JSON-to-CSV recalculation delta).

Comparing medians of individual run medians against Step 3 baselines:
- **Idle (`P01`):** `399.019531 MiB` RAM (`-0.16%`), `0.256316%` CPU (`+1.31%` vs published `0.253%` / `+0.003316 pp`; `+1.48%` vs unrounded `0.252586%` / `+0.003729 pp`).
- **Gesture (`P02`):** `412.425781 MiB` RAM (`-19.03%`), `8.137508%` CPU (`-3.81%`, `-0.322492 pp`).
- **Voice (`P03`):** `269.921875 MiB` RAM (`-47.41%`), `16.742742%` CPU (`-43.15%`, `-12.707258 pp`).

Although all six primary median metrics fall within the proposed investigation thresholds, **three material anomalies (`K08`, `K09`, `K10`)** and key **workload/working-set comparability limitations (`B01`)** prevent treating the `-47.41%` Voice RSS or `-43.15%` Voice CPU reductions as causally established architectural improvements. `P04` (provisional under `B01`), `P05` (startup latency), and `P06` (quantitative lifecycle telemetry) remain pending (`Batch K3`).

---

## 2. Raw File Integrity Checks

Verified directly against all 18 files (`benchmarks/results/{idle,gesture,voice}-{41,42,43}.{csv,json}`) and [sample.py](file:///C:/Users/tpara/Desktop/GestureFlow/benchmarks/sample.py):

| Run File Pair | `complete` | `samples` / CSV rows | `logical_cpus` | `scenario` / `run` | `elapsed_s` span (`dt` step) | `processes` count | JSON vs CSV max diff | Integrity |
|---|---|---:|---:|---|---|---:|---:|---|
| `idle-41.{csv,json}` | `True` | `60` / `60` | `12` | `idle` / `41` | `1.031..61.688` (`1.000..1.171 s`) | `2` (all rows) | `0.00e+00` | `PASS` |
| `idle-42.{csv,json}` | `True` | `60` / `60` | `12` | `idle` / `42` | `1.015..61.437` (`1.015..1.047 s`) | `2` (all rows) | `0.00e+00` | `PASS` |
| `idle-43.{csv,json}` | `True` | `60` / `60` | `12` | `idle` / `43` | `1.015..61.375` (`1.000..1.125 s`) | `2` (all rows) | `0.00e+00` | `PASS` |
| `gesture-41.{csv,json}` | `True` | `60` / `60` | `12` | `gesture` / `41` | `1.000..60.969` (`1.000..1.047 s`) | `2` (all rows) | `0.00e+00` | `PASS` |
| `gesture-42.{csv,json}` | `True` | `60` / `60` | `12` | `gesture` / `42` | `1.000..60.844` (`1.000..1.031 s`) | `2` (all rows) | `0.00e+00` | `PASS` |
| `gesture-43.{csv,json}` | `True` | `60` / `60` | `12` | `gesture` / `43` | `1.016..61.063` (`1.000..1.078 s`) | `2` (all rows) | `0.00e+00` | `PASS` |
| `voice-41.{csv,json}` | `True` | `60` / `60` | `12` | `voice` / `41` | `1.015..61.062` (`1.000..1.032 s`) | `2` (all rows) | `0.00e+00` | `PASS` |
| `voice-42.{csv,json}` | `True` | `60` / `60` | `12` | `voice` / `42` | `1.016..61.234` (`1.000..1.062 s`) | `2` (all rows) | `0.00e+00` | `PASS` |
| `voice-43.{csv,json}` | `True` | `60` / `60` | `12` | `voice` / `43` | `1.016..61.375` (`1.015..1.062 s`) | `2` (all rows) | `0.00e+00` | `PASS` |

- **Totals:** `9/9` completed runs, `540/540` finite numeric samples, `0` missing values, `0` JSON/CSV discrepancies, identical machine CPU normalization (`12` logical CPUs via `sample.py`). PIDs and `Win32_Process` command lines were not stored in the CSV/JSON outputs.

---

## 3. Individual Measurements

Recalculated directly from raw CSV files (100% consistent with JSON summaries and ChatGPT verification):

| Run | Samples | Median RAM (MiB) | Peak RAM (MiB) | Median CPU (%) | Peak CPU (%) |
|---|---:|---:|---:|---:|---:|
| `idle-41` | 60 | 396.472656 | 399.070313 | 0.252342 | 0.769704 |
| `idle-42` | 60 | 399.019531 | 399.046875 | 0.256442 | 0.768947 |
| `idle-43` | 60 | 399.046875 | 399.054688 | 0.256316 | 0.769704 |
| `gesture-41` | 60 | 412.111328 | 499.808594 | 8.202612 | 13.260790 |
| `gesture-42` | 60 | 412.425781 | 412.593750 | 7.817626 | 11.790518 |
| `gesture-43` | 60 | 412.796875 | 412.933594 | 8.137508 | 11.790518 |
| `voice-41` | 60 | 263.455078 | 350.679688 | 16.742742 | 34.764984 |
| `voice-42` | 60 | 269.921875 | 358.746094 | 11.534203 | 39.277199 |
| `voice-43` | 60 | 269.998047 | 358.675781 | 19.458131 | 34.251847 |

*(Minor display precision note: `idle-41` JSON raw peak is `399.0703125`, formatting to `.312` or `.313` depending on IEEE-754 half-to-even vs round-half-up rounding; underlying value is identical.)*

---

## 4. Step 3 Versus Step 4 Aggregate Comparison

Aggregation uses the **median of the three individual run medians** for both Step 3 (`runs 1–3`) and Step 4 (`runs 41–43`):

| Metric | Step 3 Published (`BASELINE_REPORT.md`) | Step 3 Unrounded (raw CSV median) | Step 4 Measured (raw CSV median) |
|---|---:|---:|---:|
| **Idle RAM** | `399.66 MiB` | `399.656250 MiB` | **`399.019531 MiB`** |
| **Gesture RAM** | `509.34 MiB` | `509.339844 MiB` | **`412.425781 MiB`** |
| **Voice RAM** | `513.28 MiB` | `513.277344 MiB` | **`269.921875 MiB`** |
| **Idle CPU** | `0.253%` | `0.252586%` | **`0.256316%`** |
| **Gesture CPU** | `8.46%` | `8.460031%` | **`8.137508%`** |
| **Voice CPU** | `29.45%` | `29.449446%` | **`16.742742%`** |

---

## 5. Absolute and Relative Differences

| Metric | Absolute Change (vs published Step 3) | Relative Change (vs published Step 3) | Relative Change (vs unrounded Step 3) |
|---|---:|---:|---:|
| **Idle RAM** | `-0.640469 MiB` | **`-0.16%`** | `-0.16%` (`-0.636719 MiB`) |
| **Gesture RAM** | `-96.914219 MiB` | **`-19.03%`** | `-19.03%` (`-96.914062 MiB`) |
| **Voice RAM** | `-243.358125 MiB` | **`-47.41%`** | `-47.41%` (`-243.355469 MiB`) |
| **Idle CPU** | **`+0.003316 pp`** | **`+1.31%`** | `+1.48%` (`+0.003729 pp`) |
| **Gesture CPU** | **`-0.322492 pp`** | **`-3.81%`** | `-3.81%` (`-0.322523 pp`) |
| **Voice CPU** | **`-12.707258 pp`** | **`-43.15%`** | `-43.15%` (`-12.706704 pp`) |

---

## 6. Peak Resource Comparison

Highest single-sample peak observed across the 3 runs of each scenario:

| Scenario | Step 3 Highest Peak RAM | Step 4 Highest Peak RAM | Step 3 Highest Peak CPU | Step 4 Highest Peak CPU |
|---|---:|---:|---:|---:|
| **Idle (`P01`)** | `400.03 MiB` (`idle-3`) | **`399.070313 MiB`** (`idle-41`) | `0.898%` (`idle-1`) | **`0.769704%`** (`idle-41` / `idle-43`) |
| **Gesture (`P02`)** | `509.38 MiB` (`gesture-1`) | **`499.808594 MiB`** (`gesture-41`) | `13.73%` (`gesture-2`) | **`13.260790%`** (`gesture-41`) |
| **Voice (`P03`)** | `603.97 MiB` (`voice-3`) | **`358.746094 MiB`** (`voice-42`) | `44.09%` (`voice-3`) | **`39.277199%`** (`voice-42`) |

---

## 7. Proposed Investigation Threshold Assessment

*(Note: Proposed review thresholds are non-binding investigation guides, not previously approved hard acceptance gates.)*

| Proposed Threshold | Target Metric | Step 4 Observed Delta | Within Threshold? | Qualification |
|---|---|---:|---|---|
| Median RAM increase `<= +5%` | Idle / Gesture / Voice RAM | `-0.16%` / `-19.03%` / `-47.41%` | **Yes** *(all decreased)* | Voice `-47.41%` flagged by `K08` |
| Gesture/Voice median CPU `<= +10%` rel. | Gesture / Voice CPU | `-3.81%` / `-43.15%` | **Yes** *(both decreased)* | Voice `-43.15%` flagged by `K09` |
| Idle CPU increase `<= +0.5 pp` | Idle CPU | `+0.003316 pp` | **Yes** | Effectively flat vs Step 3 |
| Startup latency `<= +10%` | `P05` HUD / Audio startup | Pending | `AWAITING VALIDATION` | Batch K3 pending |
| Process/thread accumulation | `P06` lifecycle cycles | `processes=2` constant in `41–43` | Partial (`P06` pending) | Quantitative `P06` pending |

---

## 8. Anomaly Investigations (`K08`, `K09`, `K10`)

### `K08` — Step 4 Voice Median RSS (`269.92 MiB`) Is `129.10 MiB` Below Idle Median RSS (`399.02 MiB`)

- **Observed CSV Evidence:**
  - `idle-41..43` stayed flat at `396.41–399.07 MiB` across all 180 samples.
  - All three voice runs (`voice-41..43`) **already entered sample `s01` at `257.49–269.94 MiB`** (never starting near `399 MiB` and trimming mid-run), spiked upward **`+60.89 to +92.19 MiB`** (`-> 344–358.75 MiB`) during active Whisper inference bursts, and immediately returned to `~252–270 MiB` between utterances.
  - `processes` remained **`2`** on every row across all `idle`, `gesture`, and `voice` runs (ruling out a missing child process in `voice-41..43`).
- **Source Inspection Facts:**
  - In Step 4, [VisionEngine](file:///C:/Users/tpara/Desktop/GestureFlow/core/vision_engine.py#L156-L167) still opens `cv2.VideoCapture(0)` and initializes `vision.HandLandmarker` on startup, and [AudioEngine](file:///C:/Users/tpara/Desktop/GestureFlow/core/audio_engine.py#L226-L254) still keeps `WhisperModel("base", device="cpu", compute_type="int8")` loaded. **No Step 4 change unloads models.**
  - Notice `Step 3 combined-1..4` (`324.74, 314.33, 316.07, 297.71 MiB`) already displayed the same low `~298–325 MiB` working-set RSS band with `+73–88 MiB` Whisper burst spikes!
- **Assessment:** Because `sample.py` measures **working-set RSS** rather than unique private physical memory (`B01`), and host memory pressure (`4.92 GiB` available RAM pre-session) plus stabilization speech/OS working-set trimming can page out inactive GUI/MediaPipe pages while keeping Whisper's active `~90 MiB` buffer resident only during bursts, this **`-47.41%` / `-129.10 MiB` difference cannot be attributed to a Step 4 architectural RAM improvement**.

### `K09` — Voice CPU Variability (`11.53%` to `19.46%` Median Across `voice-41..43`) & Lower Step 4 Voice Median CPU (`-43.15%`)

- **Observed CSV Evidence:**
  - All three Step 4 voice runs show a **bimodal distribution**: **`21/60` (`35%`) near-idle samples (`< 1.0%` CPU)** (`0.00%–0.74%`), **`6–11/60` transition samples (`1–15%`)**, and **`28–33/60` high-CPU Whisper inference samples (`>= 15%`, peaking `34.25–39.28%`)**:
    - `voice-41`: bins `(<1%, 1-15%, >=15%) = (21, 9, 30)` -> median **`16.74%`** (`30` active samples right on the median boundary).
    - `voice-42`: bins `(21, 11, 28)` -> median **`11.53%`** (`28` active samples -> median sits in the transition band).
    - `voice-43`: bins `(21, 6, 33)` -> median **`19.46%`** (`33` active samples -> median sits inside the active Whisper cluster).
  - By contrast, **Step 3 `voice-1..3` had `0/60` samples `< 1.0%` CPU** (minimum CPU was `6.41%`, `6.79%`, `7.70%`; bins `(0, 21, 39)`, `(0, 18, 42)`, `(0, 19, 41)`), and Step 3 peaks were `43.03–44.09%`.
- **Assessment:** Two evidence-supported factors explain `K09` without fabricating timings:
  1. **Median sensitivity to utterance cadence:** With ~21 silent/standby samples and ~28–33 active samples, the median falls right on the sharp gap between `~0.5%` standby CPU and `~25–35%` inference CPU, so slight pacing differences (`28` vs `33` active seconds) swing the median from `11.53%` to `19.46%` even though peak inference CPU is consistent (`34.25–39.28%`).
  2. **Step 3 vs Step 4 `VisionEngine` state difference (`~8%` baseline CPU):** Step 3 `voice-1..3` never dropped below `6.41%` CPU (consistent with `VisionEngine` running active camera/MediaPipe capture in non-`STANDBY` state alongside `~29%` voice work), whereas Step 4 `voice-41..43` spent `21/60` samples at `~0.0–0.74%` CPU (consistent with `STANDBY` pauses or fewer active non-`STANDBY` seconds), plus `-8%` active Vision overhead matches the `~5–9 pp` lower peak CPU (`34–39%` vs `43–44%`).

### `K10` — `gesture-41` Peak RAM Variation (`499.81 MiB` vs `~412.6–412.9 MiB`)

- **Observed CSV Evidence:**
  - `gesture-41` stayed in a **sustained `20`-second initial plateau (`s01..s20`: `498.39–499.81 MiB`)** before an **abrupt single-interval drop of `-90.98 MiB` at `s21` (`elapsed_s = 21.344`)** down to `408.82 MiB`, finishing `s21..s60` around `408.8–412.9 MiB`.
  - `gesture-42` (`412.25–412.59 MiB`) and `gesture-43` (`412.60–412.93 MiB`) showed zero jumps `>= 10 MiB` and remained flat near `~412.6 MiB` from `s01` onward.
- **Comparison with Step 3:** `Step 3 gesture-2` exhibited the **same phenomenon** — holding `509.34 MiB` for 44 samples before dropping abruptly **`-110.57 MiB` to `398.77 MiB` at `s45`**, while `gesture-3` stayed at `399.05 MiB` from `s01` (`B01`). Thus `K10` is a **sustained plateau followed by an OS working-set trim/decommit**, not a transient spike or a Step 4 regression.

---

## 9. Raw CSV Observations Summary

- **Idle (`idle-41..43`):** Zero RSS jumps `>= 10 MiB`; steady `396.4–399.1 MiB` and `0.00–0.77%` CPU (`2` processes).
- **Gesture (`gesture-41..43`):** `gesture-41` plateaued at `~499 MiB` (`s01–s20`) then dropped `-90.98 MiB` (`s21`); `gesture-42/-43` flat near `~412.5 MiB`; CPU steady `5.51–13.26%`.
- **Voice (`voice-41..43`):** `10+` RSS swings `>= 10 MiB` (`+28` to `+92 MiB`) tracking `>= 15%` Whisper CPU bursts atop a `~252–270 MiB` baseline, interleaved with `21/60` near-zero CPU samples (`< 1%`) per run.

---

## 10. Workload Comparability Limitations

The verified JSON/CSV files do **not** independently establish:
1. **Identical Step 3 vs Step 4 workload intensity or state residency** (especially in `P03` where Step 3 `voice-1..3` had `0` samples `< 1%` CPU vs `21/60` in Step 4 `voice-41..43`).
2. **Exact pre-measurement stabilization duration.**
3. **Actual verified PIDs or process command lines** (`processes=2` only).
4. **Identical OS page/model residency in physical RAM.**
5. **Unique private physical memory consumption** (`RSS` includes shareable/trimmed working-set pages — `B01`).
6. **Absence of memory leaks** over long sessions from 60-second snapshots alone.

Accordingly, **do not claim a confirmed `47.41%` architectural Voice RAM reduction**.

---

## 11. Recommended Targeted Repeat Tests

No full Batch K2 rerun is required for Step 4 gate progress; only if deeper diagnosis of `K08`/`K09` is desired later (or during Step 5 `ResourceManager` baseline validation):
1. Capture 1–2 diagnostic `voice` runs logging **both** `StateManager.state` transitions (`STANDBY` vs `ACTIVE_CONTROL` vs `ACTIVE_DICTATION`) and `memory_full_info().uss` / `private_bytes` alongside `rss` so working-set trimming vs true private memory can be separated.
2. Keep active microphone dictation cadence timestamped if repeating `P03`.

---

## 12. Updated Project Acceptance Status

- **`P01` (Idle):** **`3/3` runs complete** (`idle-41..43`).
- **`P02` (Gesture):** **`3/3` runs complete** (`gesture-41..43`).
- **`P03` (Voice):** **`3/3` runs complete** (`voice-41..43`).
- **`P04` (Combined):** **`Pending`** *(provisional under `B01`)*.
- **`P05` (Startup latency):** **`Pending`** *(Batch K3)*.
- **`P06` (Quantitative lifecycle/resource telemetry):** **`Pending`** *(Batch K3)*.
- **`PK01–PK10` (PyInstaller workstation smoke):** **`10/10` user-reported `PASS` (`APPROVED` on tested workstation)**.
- **Manual Windows validation (`40/40` + `3/3` + `19/19` + `W05e`):** **`APPROVED`**.
- **Independent Round 3 Code Review (`63/63` tests + `4/4` smoke checks):** **`APPROVED`**.
- **Closed Issues:** **`A01`, `A02`, `A13` CLOSED**.
- **Retained Open Issues / Limits:** `B01`, `B02`, `L01`, `L03`, `GestureFlow.spec` untracked/ignored reproducibility concern, `--help` windowed limitation, workstation-only packaging scope, direct `pyautogui` in `screen_tools.py`, unbounded `AudioEngine._audio_queue` (until Step 8), non-interruptible external operations, and bounded `EventBus` emergency-event saturation.
- **Step 4 Overall Status:** **`IN PROGRESS`** (`3/45` major steps formally closed at `a1752e7`).

---

## 13. Files Updated

- [STEP_04_PRIMARY_BENCHMARK_REVIEW.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/reports/STEP_04_PRIMARY_BENCHMARK_REVIEW.md) *(created)*
- [STEP_04_PERFORMANCE_REPORT.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/reports/STEP_04_PERFORMANCE_REPORT.md) *(updated with `P01–P03` raw/aggregate/comparison/anomaly data)*
- [PERFORMANCE.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/PERFORMANCE.md), [ROADMAP.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/ROADMAP.md)
- [PROJECT_CONTEXT.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/PROJECT_CONTEXT.md), [DEVELOPMENT_LOG.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/DEVELOPMENT_LOG.md), [CURRENT_STATUS.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/CURRENT_STATUS.md), [DECISIONS.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/DECISIONS.md), [KNOWN_ISSUES.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/KNOWN_ISSUES.md), [TEST_RESULTS.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/TEST_RESULTS.md), [NEXT_STEPS.md](file:///C:/Users/tpara/Desktop/GestureFlow/project_memory/NEXT_STEPS.md)

---

## 14. Next Action

Proceed to **Batch K3** — execute **`P04`** (combined provisional runs `41–43`), **`P05`** (3 startup latency runs: HUD & `[AUDIO] Ready.`), and **`P06`** (3 normal + 1 emergency stop quantitative PID/thread/RAM/shutdown checks) per [STEP_04_PERFORMANCE_REPORT.md](file:///C:/Users/tpara/Desktop/GestureFlow/docs/reports/STEP_04_PERFORMANCE_REPORT.md), then consolidate final Step 4 performance acceptance before checkpoint review.
