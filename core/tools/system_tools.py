import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import psutil
from pycaw.pycaw import AudioUtilities

from core.tools._guard import is_tools_cancelled

# Common Windows app aliases -> launch command
APP_ALIASES = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "chrome": "chrome",
    "edge": "msedge",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "cmd": "cmd.exe",
    "terminal": "wt.exe",
    "vscode": "code",
    "vs code": "code",
    "paint": "mspaint.exe",
    "settings": "ms-settings:",
}

# Friendly names -> Windows process names for close_app
PROCESS_ALIASES = {
    "notepad": ("notepad.exe",),
    "calculator": ("calculatorapp.exe", "calc.exe"),
    "calc": ("calculatorapp.exe", "calc.exe"),
    "chrome": ("chrome.exe",),
    "edge": ("msedge.exe",),
    "vscode": ("code.exe",),
    "vs code": ("code.exe",),
    "paint": ("mspaint.exe",),
    "terminal": ("windowsterminal.exe",),
    "cmd": ("cmd.exe",),
    "spotify": ("spotify.exe",),
    "discord": ("discord.exe",),
}

# Never allow Jarvis to kill Gesture Flow or critical Windows processes
PROTECTED_PROCESSES = {
    "python.exe", "pythonw.exe", "gestureflow.exe",
    "explorer.exe", "csrss.exe", "dwm.exe", "lsass.exe",
    "services.exe", "svchost.exe", "system", "wininit.exe", "winlogon.exe",
}

_confirmation_gate = None


def set_confirmation_gate(gate) -> None:
    """Registers the ConfirmationGate instance used by destructive tools."""
    global _confirmation_gate
    _confirmation_gate = gate


def _cancelled_result() -> dict:
    return {"status": "cancelled", "message": "Operation cancelled due to application shutdown."}


def _require_confirmation(question: str) -> Optional[dict]:
    """Returns None if approved, or a cancellation dict if declined/unconfigured/cancelled."""
    if is_tools_cancelled():
        return _cancelled_result()
    if _confirmation_gate is None:
        return {"status": "blocked", "message": "Safety confirmation gate is not configured."}
    if not _confirmation_gate.ask(question):
        return {"status": "cancelled", "message": "User did not confirm the action."}
    if is_tools_cancelled():
        return _cancelled_result()
    return None


# ------------------------------------------------------------------
# Safe Tools (Execute Immediately)
# ------------------------------------------------------------------
def open_app(app_name: str) -> dict:
    """Opens a Windows application by name (e.g., notepad, chrome, calculator, vscode, settings)."""
    if is_tools_cancelled():
        return _cancelled_result()
    key = app_name.strip().lower()
    target = APP_ALIASES.get(key, app_name.strip())
    try:
        if is_tools_cancelled():
            return _cancelled_result()
        if target.endswith(":"):
            os.startfile(target)
        else:
            subprocess.Popen(f'start "" "{target}"', shell=True)
        return {"status": "opened", "app": app_name}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def set_volume(percent: int) -> dict:
    """Sets Windows master speaker volume to a percentage between 0 and 100."""
    if is_tools_cancelled():
        return _cancelled_result()
    level = max(0, min(100, int(percent)))
    try:
        device = AudioUtilities.GetSpeakers()
        if is_tools_cancelled():
            return _cancelled_result()
        if hasattr(device, "volume_percent"):
            device.volume_percent = level
        else:
            device.EndpointVolume.SetMasterVolumeLevelScalar(level / 100.0, None)
        return {"status": "ok", "volume_percent": level}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def create_folder(folder_name: str, location: str = "desktop") -> dict:
    """Creates a new folder on the user's Desktop or Documents directory."""
    if is_tools_cancelled():
        return _cancelled_result()
    base = Path.home() / ("Documents" if location.lower() == "documents" else "Desktop")
    safe_name = "".join(c for c in folder_name if c not in r'<>:"/\|?*').strip()
    if not safe_name:
        return {"status": "error", "message": "Invalid folder name."}
    if is_tools_cancelled():
        return _cancelled_result()
    target = base / safe_name
    target.mkdir(parents=True, exist_ok=True)
    return {"status": "created", "path": str(target)}


def get_battery_status() -> dict:
    """Returns the laptop's current battery percentage and charging status."""
    if is_tools_cancelled():
        return _cancelled_result()
    bat = psutil.sensors_battery()
    if bat is None:
        return {"status": "unavailable", "message": "No battery detected."}
    return {
        "percent": int(bat.percent),
        "plugged_in": bool(bat.power_plugged),
    }


# ------------------------------------------------------------------
# Destructive Tools (Spoken Confirmation Required)
# ------------------------------------------------------------------
def close_app(app_name: str) -> dict:
    """Closes a running Windows application after spoken user confirmation."""
    if is_tools_cancelled():
        return _cancelled_result()
    key = app_name.strip().lower()
    targets = PROCESS_ALIASES.get(key, (key if key.endswith(".exe") else f"{key}.exe",))

    if any(t in PROTECTED_PROCESSES for t in targets):
        return {"status": "blocked", "message": f"{app_name} is a protected system process."}

    matching = []
    for proc in psutil.process_iter(["pid", "name"]):
        if is_tools_cancelled():
            return _cancelled_result()
        try:
            pname = (proc.info["name"] or "").lower()
            if pname in targets:
                matching.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if not matching:
        return {"status": "not_running", "app": app_name}

    denied = _require_confirmation(f"Are you sure you want to close {app_name}? Say yes or no.")
    if denied:
        return denied

    if is_tools_cancelled():
        return _cancelled_result()

    closed_count = 0
    for proc in matching:
        if is_tools_cancelled():
            return _cancelled_result()
        try:
            proc.terminate()
            closed_count += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    return {"status": "closed", "app": app_name, "processes_closed": closed_count}


def delete_item(name: str, location: str = "desktop") -> dict:
    """Deletes a file or folder inside the user's Desktop or Documents after spoken confirmation."""
    if is_tools_cancelled():
        return _cancelled_result()
    base = (Path.home() / ("Documents" if location.lower() == "documents" else "Desktop")).resolve()
    safe_name = name.strip().strip("\\/")
    if not safe_name or ".." in Path(safe_name).parts:
        return {"status": "error", "message": "Invalid file or folder name."}

    target = (base / safe_name).resolve()
    try:
        if not target.is_relative_to(base) or target == base:
            return {"status": "blocked", "message": "Deletion is restricted to Desktop and Documents."}
    except AttributeError:
        if str(base) not in str(target) or target == base:
            return {"status": "blocked", "message": "Deletion is restricted to Desktop and Documents."}

    if not target.exists():
        return {"status": "not_found", "path": str(target)}

    kind = "folder" if target.is_dir() else "file"
    denied = _require_confirmation(
        f"Are you sure you want to permanently delete the {kind} {target.name}? Say yes or no."
    )
    if denied:
        return denied

    if is_tools_cancelled():
        return _cancelled_result()

    try:
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        return {"status": "deleted", "path": str(target)}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def power_action(action: str) -> dict:
    """Performs a Windows power action ('lock', 'sleep', 'restart', or 'shutdown') after confirmation."""
    if is_tools_cancelled():
        return _cancelled_result()
    act = action.strip().lower()
    if act not in ("lock", "sleep", "restart", "shutdown"):
        return {"status": "error", "message": "Supported actions: lock, sleep, restart, shutdown."}

    denied = _require_confirmation(f"Are you sure you want to {act} your computer? Say yes or no.")
    if denied:
        return denied

    if is_tools_cancelled():
        return _cancelled_result()

    try:
        if act == "lock":
            subprocess.Popen("rundll32.exe user32.dll,LockWorkStation", shell=True)
        elif act == "sleep":
            subprocess.Popen("rundll32.exe powrprof.dll,SetSuspendState 0,1,0", shell=True)
        elif act == "restart":
            subprocess.Popen("shutdown /r /t 5", shell=True)
        elif act == "shutdown":
            subprocess.Popen("shutdown /s /t 5", shell=True)
        return {"status": "scheduled", "action": act}
    except Exception as e:
        return {"status": "error", "message": str(e)}
