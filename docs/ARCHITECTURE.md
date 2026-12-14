# Architecture

## Existing snapshot
`main.py` initializes settings, state, ActionBus, HUD and tutorial, then TTS, Gemini, confirmation, screen tools, gesture mapper, vision, voice router, audio and controller. See `CODEBASE_AUDIT.md` for evidence.

## Target (not implemented)
Inputs (voice, gestures, text, events) → shared EventBus/StateManager → local intent router or Gemini planner with relevant memory → validated tool registry and permission gateway → ActionBus/execution → verification, history, undo and HUD/TTS. ResourceManager supervises model workers, bounded queues and cancellation. SQLite provides persistent storage with migrations and retention.

## Lifecycle
Capture → bounded ring buffer → echo cancellation (synchronized playback reference) → noise suppression → smoothed gain and limiter → VAD → wake word/command recognition → Whisper fallback → intent routing. Preserve pre-roll; invalidate incomplete utterances after overflow. Use half-duplex if AEC is unavailable. Calibrate on silence, provide device selection, input meter and playback test. Avoid fuzzy matching ambiguous or destructive commands. RNNoise may require 48 kHz conversion; Whisper uses 16 kHz.

Resource lifecycle and targets

Always active — Small core, HUD, scheduler and resource manager; wake detector only when listening enabled.

Enabled only — Shared camera, microphone, clipboard and notification listeners.

Keep current modules until their assigned refactoring steps. Shared services own hardware and model lifecycles; UI updates stay on the UI thread. Cancellation must propagate to workers and release held inputs.
