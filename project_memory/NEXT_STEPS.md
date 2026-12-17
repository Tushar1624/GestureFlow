# Next steps
Merge Step 2 package into local repository after reviewing existing memory; do not overwrite newer entries. Review staged docs, commit `docs: establish project roadmap and development tracking`, push and report `git log -1 --oneline`. Then Step 3: inventory Windows environment, verify dependencies, run safe baseline tests and measure RAM/CPU/startup/recognition. Do not begin Step 4 until Step 3 is closed or explicitly authorized.

Step 3: run baseline protocol on Windows, return sanitized results, validate dependency lock in clean venv, update memory and checkpoint only after validation.


## Current handover
Review/merge final package without overwriting newer local notes. Retain benchmark scripts and local requirements-baseline-win-py312.txt. Accept or resolve B01 before formal closure; review staged files, commit and push Step 3, report hash. Then Step 4 event-driven core: inspect current ActionBus, StateManager, main and lifecycle; typed events, bounded queues, safe release events, shutdown and regression tests. No Step 4 changes yet.

## Session 004 active step
Step 3 closed at `a1752e7` (Phase 0 complete). Produce and get approval for the Step 4 implementation plan covering substeps 4.1–4.7 before editing production source code.

## Session 004 handover (post-corrective Round 2 — N01–N05)
Submit `docs/reports/STEP_04_CORRECTIVE_REPORT_R02.md` for independent re-review and run manual Windows validation (normal/`--tutorial` startup, HUD rendering, gesture drag+release, voice dictation `backspace`/`enter`/`delete word`, `Ctrl + Shift + Q` emergency stop, shutdown during Whisper/stream init, normal close, `screen_tools` capture/cancel, and PyInstaller bundle launch). Optionally authorize `git checkout 7396c21 -- docs/CODEBASE_AUDIT.md` if historical audit restoration is desired. Close A01, A02, A13 only after Windows live validation, then commit `refactor(core): introduce event-driven application architecture` before starting Step 5. Preserve untracked `benchmarks/` files untouched.


## Session 004 handover (Batch K3 Consolidated — Batch K4 Probe Next)
Code review (`APPROVED`, `63/63`), Windows manual validation (`APPROVED`, `40/40` + `19/19` + `W05e`), Batch K1 PyInstaller workstation smoke (`APPROVED`, `10/10`), and Batch K2+K3 `12/12` resource runs (`P01–P04`, `720` samples; `STEP_04_COMBINED_BENCHMARK_REVIEW.md`) are complete. **Next: Batch K4** — run the 4 `benchmarks/step4_lifecycle_probe.py` commands (`--run 1..3 --shutdown normal`, `--run 4 --shutdown emergency`) to generate `benchmarks/results/step4-lifecycle-{1..4}.json` for **`P05` startup latency** and **`P06` quantitative lifecycle telemetry**, then run final Step 4 performance consolidation and resolve untracked/ignored `GestureFlow.spec` before checkpoint review. Preserve `a1752e7` (`3/45`), `A01`/`A02`/`A13` closed, `B01`/`B02`/`L01`/`L03`/`K08–K10` caveats, and existing `benchmarks/results/*`; do not modify production code, restore `docs/CODEBASE_AUDIT.md`, commit, or begin Step 5.

<!-- step4-checkpoint-2026-12-17-k4 -->
## 2026-12-17 — Step 4 checkpoint update

Next: review and publish a Step 4 checkpoint without implying final acceptance; verify K13 original process identities and targeted lifecycle evidence, K14 emergency telemetry and startup comparability. Review latest source before Step 5 resource manager integration. Preserve separate commits and confirm actual Git hash/push.
