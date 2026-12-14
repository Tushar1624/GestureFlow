# Performance specification

Resource lifecycle and targets

Always active — Small core, HUD, scheduler and resource manager; wake detector only when listening enabled.

Enabled only — Shared camera, microphone, clipboard and notification listeners.

On demand — Whisper, OCR, visual analysis, coding, email, plugins; unload idle workers after configurable timeout.

Eco / Balanced / Performance — Suggested Tiny/Base/Small INT8; 15/24/30 FPS; idle timeout 30/120/300 seconds; tune after measurement.

## Step 3 measurement protocol (proposed)
Record Windows/Python versions, CPU, installed RAM, microphone, camera, power mode and model versions. Measure process-tree working set and CPU (state normalization convention), startup to usable HUD and readiness, idle and active gesture/voice/combined scenarios. Repeat under comparable conditions; report median and peak, duration and sample interval. Use a fixed consented command corpus in quiet and noisy conditions; count correct commands, misses, false activations and latency. No destructive commands in benchmarks. No measurements yet.
