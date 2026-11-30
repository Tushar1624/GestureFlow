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