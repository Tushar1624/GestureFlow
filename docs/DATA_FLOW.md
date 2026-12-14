# Data flow

## Existing
- Gesture: camera → MediaPipe → GestureMapper → ActionBus → OSController.
- Voice: sounddevice → unbounded queue → RMS segmentation → Whisper → VoiceRouter → ActionBus or Gemini.
- Agent: prompt → Gemini tools → system/web/screen operations → HUD/TTS.

## Proposed
Inputs (voice, gestures, text, events) → shared EventBus/StateManager → local intent router or Gemini planner with relevant memory → validated tool registry and permission gateway → ActionBus/execution → verification, history, undo and HUD/TTS. ResourceManager supervises model workers, bounded queues and cancellation. SQLite provides persistent storage with migrations and retention.

## Audio
Capture → bounded ring buffer → echo cancellation (synchronized playback reference) → noise suppression → smoothed gain and limiter → VAD → wake word/command recognition → Whisper fallback → intent routing. Preserve pre-roll; invalidate incomplete utterances after overflow. Use half-duplex if AEC is unavailable. Calibrate on silence, provide device selection, input meter and playback test. Avoid fuzzy matching ambiguous or destructive commands. RNNoise may require 48 kHz conversion; Whisper uses 16 kHz.

## Execution logic
Validate intent and parameters, check permissions, obtain scoped confirmation when required, execute with cancellation and timeout, verify result, record redacted history and supported rollback, then report outcome. Never infer success from an empty response.
