# Gesture Flow v3.0 — Touchless Pointer, MAKDI Voice AI & Smart Form Filler

**Gesture Flow** is a Windows desktop assistant that combines touchless webcam hand-tracking, offline speech recognition, a customizable bilingual AI voice assistant (**MAKDI**), and a vision-powered **Smart Google Form Filler**—all managed through a lightweight, floating dark-mode HUD.

---

## Core Features

### 1. Touchless Hand Pointer
* **Webcam Cursor Control:** Uses MediaPipe hand-tracking to steer the Windows cursor with your index finger and left-click via thumb-index pinch.
* **Standby & Active Modes:** Launches in `SLEEPING` mode to prevent accidental cursor movement. Say `"wake on"` to activate and `"wake off"` to pause.
* **Emergency Kill Switches:** Press `Ctrl + Shift + Q` at any time to shut down immediately, or move the mouse to the top-left corner (`pyautogui.FAILSAFE`) to abort active automation.

### 2. Offline Voice Commands & Live Dictation
* **Faster-Whisper Speech Engine:** Local `base` (`int8`) speech recognition with adaptive noise-floor thresholding.
* **Hands-Free Shortcuts:** Spoken commands for `left click`, `right click`, `double click`, `scroll up`, `scroll down`, and `backspace`—all customizable in the **Commands** window.
* **Multi-Language Dictation:** Say `"start writing"` to enter `WRITING` mode and dictate directly into any active text field in **English**, **Hindi**, or **Hinglish**. Say `"stop writing"` to exit.

### 3. MAKDI — Customizable Voice AI Assistant
* **Powered by Gemini:** Uses `google-genai` (`gemini-3.5-flash-lite`) for fast, token-efficient tool calling and conversational replies.
* **Rename Anytime:** Defaults to **MAKDI**, with full support for custom assistant wake words in **Commands** or the Quick Guide.
* **Neural Bilingual Voices:** Supports **Fast Offline**, **Neural Male**, and **Neural Female** voices (`edge-tts`) with **Auto (Match Me)**, **English**, **Hindi**, and **Hinglish** reply modes.
* **Dynamic HUD Pill:** Displays live state badges, microphone activity, user speech transcripts, and assistant subtitles.

### 4. Smart Google Form Filler (New in v3.0)
* **Voice-Triggered Screen Vision:** Open any Google Form (or web form) in your browser and say `"MAKDI, fill this form"`.
* **Clean PNG Capture & DPI Alignment:** Temporarily hides the floating HUD pill for ~50 ms, captures a lossless PNG via `mss` + `Pillow`, and aligns coordinates to `pyautogui.size()` to avoid Windows display-scaling drift.
* **Private Autofill Profile & Written Answers:** Fills factual fields (Name, Email, Phone, Roll No, College, Department) from your private profile and drafts concise written/open-ended answers using your **Personal Bio / Context** via a structured Pydantic `FormPlan`.
* **Skip-If-Answered & Accuracy Guards:** Automatically skips pre-filled text inputs and pre-selected radio/checkbox options, targets exact `click_point` coordinates, re-scans after multi-line answers to handle layout shifts, and retries missed clicks up to twice.
* **Scroll-to-End & Multi-Page Navigation:** Uses `numpy` mean pixel-diff detection to scroll smoothly to the bottom of each page and clicks `Next` automatically across multi-section forms.
* **3-Attempt API Retry & Spoken Status:** Retries timed-out or failed API calls up to 3 times with backoff, and announces every milestone aloud (*"Filling the form"*, *"Moving to the next page"*, *"Filled the form"*, *"Form submitted"*, or plain-English error alerts like *"API error"*).
* **Submit Safety Gate:** Never submits a form without permission. When `Submit` is reached, the HUD turns red (`CONFIRM? · "yes / no"`) and asks aloud for spoken approval (12-second timeout, auto-cancels on silence). Also includes a **Manual Submit Only** toggle in Settings.

---

## Architecture Overview

| Module | Responsibility |
| :--- | :--- |
| `main.py` | Application bootstrap, engine lifecycle, thread orchestration, and tool dependency injection. |
| `core/vision_engine.py` | MediaPipe hand-tracking and gesture detection. |
| `core/audio_engine.py` | Faster-Whisper local microphone capture and speech-to-text. |
| `core/voice_router.py` | Routes voice commands, dictation, and MAKDI AI queries. |
| `core/agent_engine.py` | `google-genai` client wrapper, model configuration, and tool execution. |
| `core/tts_engine.py` | Offline and `edge-tts` neural voice synthesis. |
| `core/confirmation_gate.py` | Spoken Yes/No confirmation gate with HUD status override and timeout. |
| `core/tools/screen_tools.py` | Clean screen capture, Gemini Vision `FormPlan` analysis, `pyautogui`/`pyperclip` execution, scroll-to-end, `Next` navigation, and 3-attempt API retry. |
| `core/settings_manager.py` | Private per-user configuration stored exclusively in `%APPDATA%\GestureFlow\user_settings.json`. |
| `ui/hud_app.py` | Floating CustomTkinter HUD pill, live subtitle tray, thread-safe capture hooks, and **Commands** settings window. |
| `ui/tutorial_wizard.py` | 6-step interactive onboarding and Quick Guide. |

---

## Installation

### Option 1: Windows Installer (Recommended)
1. Download **`GestureFlow_v3.0_Setup.exe`** from the GitHub Releases page.
2. Run the installer and launch **Gesture Flow**.
3. Follow the 6-step **Complete Quick Guide** to set your Assistant Name and Gemini API Key.
4. Click **Commands** on the HUD pill to fill in your private **Autofill Profile & Bio**.

### Option 2: Run from Source (Python 3.12 on Windows)
```powershell
git clone [https://github.com/](https://github.com/)<your-username>/GestureFlow.git
cd GestureFlow
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install mss pyautogui pyperclip pillow
python main.py