# GestureFlow codebase audit — Step 1
Date: 2026-12-14. Source ZIP snapshot 372db478e9cdfa0d0bfd7341246550aa621d3356 (archive metadata, not a verified local Git HEAD). Version 3.0.0. Static review and isolated checks only; no runtime code modified.

## Architecture
main.py loads settings, state and ActionBus, creates HUD, runs tutorial if required, then creates TTS, Gemini agent, confirmation gate, screen tools, gesture mapper, vision, voice router, audio and OS controller. Controller and vision start immediately; audio starts asynchronously. Shutdown cancels confirmation and stops vision/audio/controller/TTS, but lacks a shared agent cancellation token.
- Gesture: camera → MediaPipe async landmarks → GestureMapper (OneEuroFilter, pinch/drag/scroll) → ActionBus → pynput controller.
- Voice: sounddevice 16 kHz mono 50 ms frames → unbounded queue → RMS segmentation → Faster-Whisper CPU INT8 → VoiceRouter → state/action bus or Gemini.
- Agent: current prompt → Gemini automatic function calls → system/web/screen tools → HUD/TTS. No persistent context. Screen tool captures screenshot and sends profile/context to Gemini; executes coordinate actions and gates submit.
- Settings: per-user JSON in APPDATA; HUD uses a queue to marshal updates to Tk; tutorial and existing controls should be preserved.

## Findings and disposition
| ID | Priority | Evidence / risk | Planned step |
|---|---|---|---|
| A01 | High | os_controller.py KeyPressAction uses self.keyboard, but constructor sets self._keyboard; voice editing can raise AttributeError and terminate worker. | 4 |
| A02 | High | action_bus.py duplicate Action union excludes KeyAction/KeyPressAction; drop-oldest policy can discard mouse release or commands. | 4 |
| A03 | High | audio_engine.py unbounded queue; final transcription blocks consumption; timestamps based on processing time can distort segmentation under backlog. | 8 |
| A04 | High | audio_engine.py RMS floor .015, 0.4s calibration; weak speech may never reach Whisper; no frontend denoise/AGC/AEC. | 9–13 |
| A05 | High | Whisper loads at startup and remains resident; partial inference repeats growing snapshots every .65s. | 5,12 |
| A06 | Medium | vision_engine.py camera/model retained in standby; overlay copy/draw even without preview; no explicit FPS cap. | 7 |
| A07 | High | system_tools.py open_app interpolates model-controlled target into shell=True command; restrict to validated executable/URI. | 17,38 |
| A08 | High | settings_manager.py plaintext API key and profile, non-atomic writes. | 14,38 |
| A09 | High | screen_tools.py direct PyAutoGUI execution bypasses ActionBus; submit coordinates may become stale, reported submission not independently verified; screenshots/profile leave device. | 17,18,29,38 |
| A10 | High | confirmation_gate.py accepts individual affirmative words; no request-scoped first-response lock; emergency cancellation not global. | 17,38 |
| A11 | Medium | agent_engine.py empty response becomes Done.; all tools exposed; no persistent context; configured model availability unverified. | 15–18 |
| A12 | Medium | voice_router.py busy check/set separated across threads; substring command matching may misfire. | 11,16 |
| A13 | Medium | HUD and TTS queues unbounded; shutdown lacks coordinated worker joins; OS controller does not explicitly release held mouse buttons. | 4,5 |
| A14 | High | requirements.txt omits direct imports google-genai, psutil, pycaw, mss, pyautogui, pyperclip, pydantic, customtkinter; optional paths edge-tts, av, pywin32. No locked environment. | 3 |
| A15 | Medium | installer.iss expects dist/GestureFlow; no spec, CI workflow or LICENSE in archive. .gitIgnore case differs from canonical .gitignore. | 3,42–45 |
| A16 | Medium | Five existing scripts are manual/interactive, some execute actions at import; not safe to run as blanket pytest collection. | 3,39 |

## Preserve / modify
Preserve existing gesture mapping, voice commands and multilingual dictation, HUD/tutorial, form filler, settings migration, TTS fallback and installer intent. Refactor ActionBus/state/OS controller, audio/vision lifecycle and routing in approved steps; add resource manager and shared gateway rather than wholesale rewrite. Security findings should be addressed before exposing new tools; any accelerated fix needs user approval.

## Verification
25 Python files parsed successfully with ast.parse. Four isolated unittest checks passed: bus roundtrip, overflow current behavior, state listener transition, confirmation timeout denies. These do not establish Windows runtime correctness. Existing five scripts not executed: Windows GUI/hardware/API and side effects. No RAM/CPU/recognition measurements or installer build. Step 1 static audit delivered; repository integration and Windows validation pending. No Git commit/push performed.
