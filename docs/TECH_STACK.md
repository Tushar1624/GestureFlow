# Technology stack

Proposed technologies; compatibility and versions remain to be validated in the relevant steps.

Core — Python, CustomTkinter, existing ActionBus, typed events, multiprocessing for selected native-heavy workers.

Audio — SoundDevice, WebRTC APM or RNNoise, Silero VAD ONNX, lightweight keyword spotting/Vosk, Faster-Whisper INT8, RapidFuzz, SAPI/pyttsx3.

Vision — MediaPipe, shared camera, adaptive FPS, MSS, on-demand RapidOCR ONNX.

Intelligence — Shared Gemini client, local command registry, SQLite FTS5; optional local models, not mandatory.

Automation — pywinauto, PyAutoGUI, optional Playwright, APScheduler, JSON workflows.

System and security — psutil, Windows APIs, Credential Manager, OAuth, validated parameters, emergency stop.

Distribution — PyInstaller onedir, Inno Setup, GitHub Actions Windows runner, SHA256 checksums.

Existing requirements are incomplete; see audit A14. Step 3 inventories installed versions and pins a verified environment. Optional dependencies must not become mandatory without justification.
