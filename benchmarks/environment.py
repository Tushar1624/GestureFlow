"""Collect non-secret environment metadata and installed distribution versions."""
import importlib.metadata as md
import json, platform, sys, re
from pathlib import Path

DIRECT = ['pynput','opencv-python','mediapipe','sounddevice','numpy','faster-whisper','pyttsx3','pillow','google-genai','customtkinter','psutil','pycaw','mss','pyautogui','pyperclip','pydantic','edge-tts','av','pywin32']

def main():
    import psutil
    out = Path('benchmarks/results'); out.mkdir(parents=True, exist_ok=True)
    installed = {re.sub(r'[-_.]+','-',d.metadata['Name']).lower(): d.version for d in md.distributions() if d.metadata.get('Name')}
    report = dict(python=platform.python_version(), windows=platform.version(), system=platform.system(), architecture=platform.machine(), virtualenv=sys.prefix != sys.base_prefix, logical_cpus=psutil.cpu_count(), physical_cpus=psutil.cpu_count(logical=False), ram_bytes=psutil.virtual_memory().total, direct={n:installed.get(n) for n in DIRECT})
    (out/'environment.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    # Version-only candidate: no direct URLs, local paths or credentials.
    (out/'requirements.snapshot.txt').write_text(''.join(f'{n}=={v}\n' for n,v in sorted(installed.items()) if re.fullmatch(r'[a-z0-9-]+',n) and re.fullmatch(r'[A-Za-z0-9.!+_-]+',v)),encoding='utf-8')
    print(json.dumps(report,indent=2))
    return int(any(v is None for v in report['direct'].values()))
if __name__=='__main__': raise SystemExit(main())
