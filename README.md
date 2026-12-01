# Gesture Flow

**Control your Windows laptop completely hands-free using webcam finger gestures and offline voice commands (English, Hindi, & Hinglish).**

[![Download Gesture Flow](https://img.shields.io/badge/Download-GestureFlow__Setup.exe-2B6CB0?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/tushar1624/GestureFlow/releases/latest/download/GestureFlow_Setup.exe)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=for-the-badge)](https://github.com/tushar1624/GestureFlow/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)

---

## Key Features

* **Precision Touchless Pointer:** Uses MediaPipe HandLandmarker with **index knuckle tracking** and a **One Euro Filter** for smooth, jitter-free cursor control.
* **Approach-Freeze Pinching:** Automatically locks the cursor right before your fingers meet so clicking small buttons never slips.
* **Offline Multilingual Voice Engine:** Powered by Faster-Whisper (`int8` on CPU) with support for **English**, **Hindi (हिन्दी)**, and **Hinglish**—no internet required after setup.
* **Hands-Free Language Prompt:** Speaks aloud on startup to let you choose your dictation language by voice.
* **Floating Status Pill & Custom Commands:** Always-on-top HUD shows live state (`SLEEPING`, `POINTER ACTIVE`, `WRITING MODE`) and lets you rename any trigger word (e.g., change `"wake on"` to `"utho"` or `"right click"` to `"dabao"`).
* **Interactive First-Run Tutorial:** Built-in walkthrough with live webcam framing and interactive pinch targets.
* **Global Kill Switch:** Press **`Ctrl + Shift + Q`** at any time to immediately shut down all controls.

---

## Installation (Windows)

1. Click the **Download GestureFlow_Setup.exe** button above (or visit the [Releases](https://github.com/tushar1624>/GestureFlow/releases/latest) page).
2. Run **`GestureFlow_Setup.exe`** and follow the installation wizard.
   * *Note: If Windows SmartScreen appears, click **More info** → **Run anyway**.*
3. Launch **Gesture Flow** from your Desktop or Start Menu. The interactive tutorial will guide you through your first setup.

---

## Controls & Commands

### Hand Gestures
| Action | Gesture |
| :--- | :--- |
| **Move Cursor** | Raise your hand inside the active camera zone |
| **Left Click** | Quick pinch (**Thumb + Index**) |
| **Double Click** | Two quick pinches (**Thumb + Index**) |
| **Click & Drag** | Pinch and hold (**Thumb + Index**) for ~0.35s, then move |
| **Right Click** | Pinch (**Thumb + Middle**) |
| **Scroll Up / Down** | Raise **Index + Middle** fingers together and move up or down |

### Default Voice Commands *(Customizable in HUD)*
| Command | Action |
| :--- | :--- |
| `"wake on"` | Wakes up the finger pointer and voice mouse controls |
| `"wake off"` | Returns to `SLEEPING` mode (pauses camera tracking) |
| `"start writing"` | Switches to live voice dictation mode |
| `"stop writing"` | Exits dictation and returns to pointer control |
| `"left click"` / `"right click"` / `"double click"` | Voice fallbacks for mouse clicks |
| `"scroll up"` / `"scroll down"` | Voice fallbacks for scrolling |
| `"backspace"` / `"delete word"` / `"enter"` | Editing keys during dictation mode |

---

## Running From Source (Developers)

### Prerequisites
* Windows 10/11 with a webcam and microphone
* Python 3.11 or higher

### Setup
```powershell
git clone https://github.com/tushar1624/GestureFlow.git
cd Gesture-Flow
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt



# Standard launch (runs tutorial on first start)
python main.py

# Launch with webcam landmark debug overlay
python main.py --preview

# Force-run the interactive tutorial wizard
python main.py --tutorial

# Gesture Flow v2.0.0

**Touchless finger-pointer, offline multilingual voice control, and MAKDI — your customizable AI voice assistant for Windows.**

Gesture Flow lets you control your PC hands-free using your webcam and microphone. Point with your index finger, pinch to click, dictate text offline in English, Hindi, or Hinglish, and delegate multi-step web or Windows tasks to **MAKDI** (powered by Gemini).

---

## Key Features

### 1. Touchless Pointer & Pinch Clicks
* **Smooth Tracking:** Index-finger cursor control powered by MediaPipe and a **One Euro Filter** to eliminate jitter while keeping fast movements responsive.
* **Pinch & Voice Fallbacks:** Pinch index + thumb to click, or use offline voice commands (`left click`, `right click`, `double click`, `scroll up`, `scroll down`).
* **Emergency Kill Switch:** Press **`Ctrl + Shift + Q`** at any time to immediately exit and release pointer control.

### 2. MAKDI — Customizable AI Voice Assistant
* **Rename Anytime:** Defaults to **MAKDI**, but you can rename your assistant to anything (e.g., *Nova*, *Friday*, *Bhai*) in the onboarding wizard or HUD Settings. The wake trigger, HUD badges, captions, and AI persona update automatically.
* **Fast Tool Calling:** Uses `gemini-3.5-flash-lite` with minimal thinking latency for sub-second responses and multi-step task chaining.
* **Web & YouTube Control:** Directly resolves and opens YouTube channels, runs Google searches, or opens URLs.
* **Windows System Control:** Launch apps (Notepad, Chrome, VS Code, Calculator, Settings), adjust master volume (`0–100%`), create folders on Desktop/Documents, and check laptop battery status.
* **Multilingual Q&A:** Understands and replies naturally in **English**, **Hindi (Devanagari)**, and **Hinglish**.

### 3. Live Dynamic HUD, Parallel Captions & Voice Barge-In
* **Always-On-Top Floating Pill:** Displays your active mode alongside your saved custom trigger word (e.g., `SLEEPING · "wake on"`, `ACTIVE · "start writing"`, `WRITING · "stop writing"`).
* **Live Mic Status:** Glows teal (`● LISTENING`) when ready, switches immediately to red (`● SPEAKING`) the instant you talk, and updates to purple while MAKDI is thinking or speaking.
* **Parallel Speech Captions:** Streams your spoken words live below the pill (`You: ...`) as you speak, locks to `Heard: "..."`, and displays auto-hiding assistant replies (`MAKDI: ...`).
* **Instant Barge-In:** Start speaking while MAKDI is talking to cut off playback mid-sentence and issue a new command immediately.

### 4. Multilingual Neural Voices & Offline Fallback
* **Natural Indian Neural Voices (`edge-tts`):** Switch live between **Neural Male** (*Prabhat / Madhur*) and **Neural Female** (*Neerja / Swara*), with automatic Devanagari script detection.
* **Fast Offline Mode:** Switch to **Fast Offline (Instant)** for zero-latency local Windows SAPI5 speech—also used automatically if your internet drops.

### 5. Spoken Safety Confirmation Gate
* Destructive actions (**closing apps**, **deleting files/folders**, and **Lock / Sleep / Restart / Shutdown**) are hard-gated in Python code.
* Before executing, the HUD pill turns red (`CONFIRM? · "yes / no"`), MAKDI asks *"Are you sure?"* aloud, and waits **12 seconds**.
* Say **`Yes` / `Haan`** to approve, **`No` / `Nahi`** to cancel, or stay silent to auto-cancel safely. Core Windows processes and Gesture Flow itself are always protected, and file deletion is strictly restricted to Desktop and Documents.

### 6. Privacy-First Local Storage
* All settings, custom wake words, and your personal Gemini API key are stored exclusively on your PC at `%APPDATA%\GestureFlow\user_settings.json`.
* No API keys or personal configs are ever bundled into releases.

---

## Installation

### Option A: Windows Installer (Recommended)
1. Download **`GestureFlow_Setup.exe`** from the [Releases](../../releases) page.
2. Run the installer (no administrator privileges required).
3. Launch **Gesture Flow** — the interactive 6-step setup wizard will guide you through naming your assistant, choosing languages/voices, and pasting your own Gemini API key (free keys available at [Google AI Studio](https://aistudio.google.com/api-keys)).

### Option B: Run from Source (Windows 10/11, Python 3.12)
```powershell
git clone [https://github.com/](https://github.com/)<your-username>/GestureFlow.git
cd GestureFlow
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py