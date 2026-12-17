# Performance specification

Resource lifecycle and targets

Always active — Small core, HUD, scheduler and resource manager; wake detector only when listening enabled.

Enabled only — Shared camera, microphone, clipboard and notification listeners.

On demand — Whisper, OCR, visual analysis, coding, email, plugins; unload idle workers after configurable timeout.

Eco / Balanced / Performance — Suggested Tiny/Base/Small INT8; 15/24/30 FPS; idle timeout 30/120/300 seconds; tune after measurement.

## Step 3 measurement protocol (proposed)
Record Windows/Python versions, CPU, installed RAM, microphone, camera, power mode and model versions. Measure process-tree working set and CPU (state normalization convention), startup to usable HUD and readiness, idle and active gesture/voice/combined scenarios. Repeat under comparable conditions; report median and peak, duration and sample interval. Use a fixed consented command corpus in quiet and noisy conditions; count correct commands, misses, false activations and latency. No destructive commands in benchmarks. Initial measurements: see BASELINE_REPORT.md.


## Provisional engineering budgets (not measured)
Standby 100–200 MB, CPU below 2%; basic voice up to 350 MB; gesture up to 500 MB; active Whisper up to 750 MB; combined up to 1.1 GB. Decimal units; target minimum 4 GB RAM, recommended 8 GB, not validated. Baseline idle 399.66 MiB; voice CPU 29.45%; prioritize resource lifecycle and audio. Combined baseline provisional.

## Step 4 performance & packaging status (2026-12-17)
Queue bounds and concurrency sanity checks verified (`ActionBus=200`, `EventBus=256`, `BoundedUIQueue=64`, `TTSEngine=16`, single-flight `screen_tools` HTTP worker, `63/63` automated tests, `0` leaked worker threads); Batch K1 PyInstaller workstation smoke validation **APPROVED** (`dist/step4-smoke/GestureFlow/GestureFlow.exe`, `exit=0`, `265.26s`, `10/10` live `PK01–PK10` `PASS`). Batch K2+K3 resource suite **`P01–P04` (`12/12` runs, `720` samples)** verified: Idle `399.02 MiB` (`-0.16%`) / `0.256%` CPU (`+0.0033 pp`), Gesture `412.43 MiB` (`-19.03%`) / `8.14%` CPU (`-3.81%`), Voice `269.92 MiB` (`-47.41%`) / `16.74%` CPU (`-43.15%`), provisional Combined `250.28 MiB` (`-20.81%`) / `17.12%` CPU (`-41.92%`) — subject to `K08–K10` & `B01` caveats (`STEP_04_COMBINED_BENCHMARK_REVIEW.md`). `P05` (startup latency) and `P06` (lifecycle telemetry) remain `AWAITING VALIDATION` via Batch K4 (`benchmarks/step4_lifecycle_probe.py`).


<!-- step4-checkpoint-2026-12-17-k4 -->
## 2026-12-17 — Step 4 checkpoint update

Step 4 resource runs 12/12 collected (720 samples); all six primary measured medians within proposed review thresholds, B01/K08–K10 comparability limits retained. K4 startup and lifecycle results not yet accepted: three shutdown timeouts and no emergency-mode measurement. See docs/reports/STEP_04_CHECKPOINT_HANDOVER.md.
