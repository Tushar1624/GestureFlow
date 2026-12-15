# Step 3 — Baseline report
Date: 2026-12-15. Measurements and manual test outcomes supplied by user; not independently reproduced on Windows. Source reference: original GestureFlow archive and Step 3 benchmark package. No production changes.

## Environment
Windows 10.0.26300 AMD64; Python 3.12.10; pip 25.0.1; venv active; Intel i5-13420H, 8 physical / 12 logical CPUs; 16,791,052,288 bytes RAM (15.64 GiB). 19 direct distributions installed. Original pip check passed. Clean separate venv installation, pip check and imports reported passed by user. Preserve exact local requirements-baseline-win-py312.txt; version snapshot is not a hash lock. Both opencv-python and opencv-contrib-python installed: shared cv2 namespace risk; defer changes until controlled regression testing.

## Startup
| Run | HUD seconds | Audio ready seconds |
|---|---:|---:|
| 1 | 16.35 | 20.63 |
| 2 | 5.71 | 9.16 |
| 3 | 5.96 | 21.08 |
| Median | 5.96 | 20.63 |

## Resource measurements
60 samples per completed run. RSS process-tree working set may double count shared pages; CPU normalized to 12 logical CPUs. Values below rounded from user JSON. Aggregate = median of run medians and maximum of run peaks, original runs 1–3 only.

| Scenario/run | Median MiB | Peak MiB | Median CPU % | Peak CPU % |
|---|---:|---:|---:|---:|
| idle 1 | 399.766 | 399.797 | 0.379 | 0.898 |
| idle 2 | 399.656 | 399.781 | 0.253 | 0.769 |
| idle 3 | 399.656 | 400.031 | 0.128 | 0.757 |
| gesture 1 | 509.342 | 509.375 | 8.330 | 12.187 |
| gesture 2 | 509.340 | 509.344 | 8.467 | 13.726 |
| gesture 3 | 399.051 | 399.117 | 8.460 | 12.444 |
| voice 1 | 511.461 | 599.457 | 28.624 | 43.030 |
| voice 2 | 513.277 | 600.648 | 29.449 | 43.702 |
| voice 3 | 518.912 | 603.973 | 31.534 | 44.086 |
| combined 1 | 324.742 | 515.438 | 28.209 | 43.445 |
| combined 2 | 314.330 | 402.453 | 32.429 | 43.950 |
| combined 3 | 316.074 | 403.180 | 29.466 | 43.024 |
| combined 5 | 399.883 | 399.926 | 0.370 | 1.642 |

| Scenario | Median MiB | Peak MiB | Median CPU % | Peak CPU % |
|---|---:|---:|---:|---:|
| Idle | 399.66 | 400.03 | 0.253 | 0.898 |
| Gesture | 509.34 | 509.38 | 8.46 | 13.73 |
| Voice | 513.28 | 603.97 | 29.45 | 44.09 |
| Combined (provisional) | 316.07 | 515.44 | 29.47 | 43.95 |

780 supplied samples across 13 runs; run 4 output not supplied. Run 5 complete but near idle CPU; sustained combined workload not verified. Private memory not supplied. Gesture run 3 and combined RSS anomalous; B01 open. Do not infer memory savings. Power profile, exact workload and model cache state not fully recorded. Repeat with controlled workloads and private memory at Step 40 or earlier with approval.

## Microphone
Device 27 Realtek HD Audio Mic input, Windows WDM-KS, volume 100% (user reported). Original source defaults to Base INT8; actual runtime model not independently verified.

| Condition | Correct | Wrong | Missed | Accuracy |
|---|---:|---:|---:|---:|
| Quiet 30 cm | 10 | 0 | 0 | 100% |
| Quiet 1 m | 7 | 3 | 0 | 70% |
| Quiet 2 m | 5 | 5 | 0 | 50% |
| Noisy 30 cm | 7 | 3 | 0 | 70% |
| Noisy 1 m | 4 | 6 | 0 | 40% |
| Noisy 2 m | 4 | 6 | 0 | 40% |
| Total | 37 | 23 | 0 | 61.67% |

Quiet 73.33%; noisy 50%; incorrect 38.33%. Zero false activations in three 60-second observations (quiet, noisy, weak-input environment). Small sample, no measured noise level, no per-trial latency or transcript, no general dictation accuracy. Distance protocol substituted for original corpus; B02 open.

## Manual regression
All user-reported pass: application (startup, HUD, standby, wake on/off); gesture (pointer, left/right click, drag/release, scroll); voice (left/right/double click, scroll, dictation start/stop, English dictation, backspace, enter); Gemini (open app, search, battery, dummy form without submission); reliability (offline controls, emergency stop, normal shutdown). 24/24, zero skipped. A01 remains open because source path not isolated. No automated Windows regression or installer validation.

## Closure
Step 3 deliverables prepared; local review and checkpoint pending. Active combined workload validation remains unresolved, not a verified pass. User approval to carry B01 forward required for formal closure under project rules. No production changes. Next Step 4 only after checkpoint and acceptance of remaining limitation.
