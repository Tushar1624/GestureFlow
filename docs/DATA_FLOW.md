# Data flow

## Current (Phase 1, Step 4)
- **Gesture**: camera → MediaPipe `LIVE_STREAM` → `GestureMapper` → `ActionBus` (bounded `200`, tail `MoveAction` coalescing, release fail-safe) → `OSController` (tracked held inputs, cancellation gate, `Ctrl + Shift + Q` kill switch). (`VisionEngine` blocks on `Condition` while in `STANDBY`.)
- **Voice**: `sounddevice` → `_audio_queue` → RMS segmentation → Faster-Whisper → `VoiceRouter` (atomic `_agent_busy`, shutdown guard) → `StateManager` / `ActionBus` or `AgentEngine`.
- **Application Events & State**: `StateManager` (single notification-draining owner) + `ServiceManager` + `AudioEngine` + `OSController` → `EventBus` (bounded `256`, typed frozen events, single dispatcher thread) → `GestureFlowHUD` (`BoundedUIQueue`, `maxsize=64`, main-thread Tk updates) / `VisionEngine`.
- **TTS**: `VoiceRouter` / `ConfirmationGate` / `screen_tools` → `TTSEngine` (bounded `16`, waiter release on rejection/cancellation/stop) → `edge-tts` / SAPI5 / `pyttsx3`.
- **Agent & Direct Screen Automation**: prompt → `AgentEngine` (cancellation checked pre/post call and at every `google-genai` AFC tool wrapper via `guard_tool`) → `ALL_TOOLS` (`system_tools`, `web_tools`, `screen_tools`) → HUD/TTS. Every registered tool enforces entry and post-confirmation cancellation checks; `screen_tools` aborts screenshot capture if `hide_for_capture()` fails (`F11`) and checks cancellation before retries, form actions, Submit, Next, and scroll, while remaining outside `ActionBus` until Steps 17/18/29.

## Proposed (Subsequent Steps)
Inputs (voice, gestures, text, events) → shared `EventBus`/`StateManager` → local intent router or Gemini planner with relevant memory → validated tool registry and permission gateway → `ActionBus`/execution → verification, history, undo and HUD/TTS. `ResourceManager` (Step 5) supervises model workers and adaptive lifecycle. SQLite (Step 14) provides persistent storage with migrations and retention.

## Audio (Planned Steps 8–13)
Capture → bounded ring buffer → echo cancellation (synchronized playback reference) → noise suppression → smoothed gain and limiter → VAD → wake word/command recognition → Whisper fallback → intent routing. Preserve pre-roll; invalidate incomplete utterances after overflow. Use half-duplex if AEC is unavailable. Calibrate on silence, provide device selection, input meter and playback test. Avoid fuzzy matching ambiguous or destructive commands. RNNoise may require 48 kHz conversion; Whisper uses 16 kHz.

## Execution logic (Planned Step 17+)
Validate intent and parameters, check permissions, obtain scoped confirmation when required, execute with cancellation and timeout, verify result, record redacted history and supported rollback, then report outcome. Never infer success from an empty response.
