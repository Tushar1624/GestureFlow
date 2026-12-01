import asyncio
import ctypes
import io
import os
import queue
import re
import tempfile
import threading
import time
from typing import Callable, Optional

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_HINDI_HINTS = ("hindi", "kalpana", "hemant", "madhur", "swara")

VOICE_PRESETS = {
    "neural_male": {
        "english": "en-IN-PrabhatNeural",
        "hindi": "hi-IN-MadhurNeural",
    },
    "neural_female": {
        "english": "en-IN-NeerjaNeural",
        "hindi": "hi-IN-SwaraNeural",
    },
}

SVS_FLAGS_ASYNC = 1
SVS_PURGE_BEFORE_SPEAK = 2


def _contains_devanagari(text: str) -> bool:
    return bool(_DEVANAGARI_RE.search(text))


class TTSEngine:
    def __init__(
        self,
        rate: int = 190,
        voice_mode: str = "neural_male",
        edge_timeout_sec: float = 3.5,
        on_speaking_change: Optional[Callable[[bool], None]] = None,
    ):
        self._rate = rate
        self._edge_timeout_sec = edge_timeout_sec
        self._on_speaking_change = on_speaking_change
        self._voice_mode = voice_mode.lower()
        self._use_edge_tts = self._voice_mode != "offline_fast"

        preset = VOICE_PRESETS.get(self._voice_mode, VOICE_PRESETS["neural_male"])
        self._edge_en_voice = preset["english"]
        self._edge_hi_voice = preset["hindi"]

        pct = max(-50, min(50, int(((self._rate - 175) / 175.0) * 100)))
        self._edge_rate = f"{pct:+d}%"

        self._queue: queue.Queue[tuple[Optional[str], Optional[threading.Event]]] = queue.Queue()
        self._speaking = threading.Event()
        self._interrupt_event = threading.Event()
        self._thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._thread.start()

    @property
    def is_speaking(self) -> bool:
        return self._speaking.is_set()

    def set_voice_mode(self, voice_mode: str) -> None:
        mode = (voice_mode or "neural_male").lower()
        self._voice_mode = mode
        self._use_edge_tts = mode != "offline_fast"
        if mode in VOICE_PRESETS:
            self._edge_en_voice = VOICE_PRESETS[mode]["english"]
            self._edge_hi_voice = VOICE_PRESETS[mode]["hindi"]
        print(f"[TTS] Voice mode updated to: {mode}", flush=True)

    def interrupt(self) -> None:
        """Immediately stops any active speech playback (barge-in when user starts speaking)."""
        if not self._speaking.is_set():
            return
        self._interrupt_event.set()
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass

    async def _synthesize_edge_mp3(self, text: str, voice: str) -> bytes:
        import edge_tts

        communicate = edge_tts.Communicate(text=text, voice=voice, rate=self._edge_rate)
        audio_buffer = bytearray()
        async for chunk in communicate.stream():
            if self._interrupt_event.is_set():
                return b""
            if chunk.get("type") == "audio":
                audio_buffer.extend(chunk["data"])
        if not audio_buffer:
            raise RuntimeError("Empty audio stream returned by edge-tts.")
        return bytes(audio_buffer)

    def _play_mp3_bytes(self, mp3_bytes: bytes) -> None:
        if not mp3_bytes or self._interrupt_event.is_set():
            return

        try:
            import av
            import numpy as np
            import sounddevice as sd

            with av.open(io.BytesIO(mp3_bytes), format="mp3") as container:
                stream = container.streams.audio[0]
                resampler = av.AudioResampler(format="flt", layout="mono")
                chunks = []
                for frame in container.decode(stream):
                    for resampled in resampler.resample(frame):
                        chunks.append(resampled.to_ndarray().reshape(-1))
                for resampled in (resampler.resample(None) or []):
                    chunks.append(resampled.to_ndarray().reshape(-1))

                if not chunks or self._interrupt_event.is_set():
                    return
                audio = np.concatenate(chunks)
                sd.play(audio, samplerate=stream.rate, blocking=True)
                return
        except Exception:
            pass

        tmp_path = None
        alias = f"gf_tts_{threading.get_ident()}"
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                tmp.write(mp3_bytes)
                tmp_path = tmp.name

            winmm = ctypes.windll.winmm
            if winmm.mciSendStringW(f'open "{tmp_path}" type mpegvideo alias {alias}', None, 0, 0) != 0:
                raise RuntimeError("Windows MCI failed to open MP3.")
            winmm.mciSendStringW(f"play {alias}", None, 0, 0)
            status_buf = ctypes.create_unicode_buffer(64)
            while True:
                if self._interrupt_event.is_set():
                    winmm.mciSendStringW(f"stop {alias}", None, 0, 0)
                    break
                winmm.mciSendStringW(f"status {alias} mode", status_buf, 64, 0)
                if status_buf.value.lower() != "playing":
                    break
                time.sleep(0.05)
        finally:
            try:
                ctypes.windll.winmm.mciSendStringW(f"close {alias}", None, 0, 0)
            except Exception:
                pass
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    def _find_sapi_voices(self, speaker):
        default_voice = speaker.Voice
        english_voice = default_voice
        hindi_voice = None

        voices = speaker.GetVoices()
        for i in range(voices.Count):
            voice = voices.Item(i)
            desc = voice.GetDescription().lower()
            try:
                lang = str(voice.GetAttribute("Language") or "").lower()
            except Exception:
                lang = ""

            is_hindi = "439" in lang or any(h in desc for h in _HINDI_HINTS)
            if is_hindi and hindi_voice is None:
                hindi_voice = voice
            elif not is_hindi and "409" in lang and english_voice is default_voice:
                english_voice = voice

        return english_voice, hindi_voice

    def _find_pyttsx3_voices(self, speaker):
        default_id = speaker.getProperty("voice")
        english_id = default_id
        hindi_id = None

        for voice in speaker.getProperty("voices") or []:
            meta = f"{voice.id} {voice.name}".lower()
            if "439" in meta or any(h in meta for h in _HINDI_HINTS):
                if hindi_id is None:
                    hindi_id = voice.id
            elif "english" in meta and english_id == default_id:
                english_id = voice.id

        return english_id, hindi_id

    def _init_offline_speaker(self):
        try:
            import win32com.client

            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            sapi_rate = max(-10, min(10, int((self._rate - 175) / 15)))
            speaker.Rate = sapi_rate
            speaker.Volume = 100
            en_voice, hi_voice = self._find_sapi_voices(speaker)
            return speaker, True, en_voice, hi_voice
        except Exception:
            import pyttsx3

            speaker = pyttsx3.init()
            speaker.setProperty("rate", self._rate)
            en_voice, hi_voice = self._find_pyttsx3_voices(speaker)
            return speaker, False, en_voice, hi_voice

    def _worker_loop(self) -> None:
        try:
            ctypes.windll.ole32.CoInitialize(None)
        except Exception:
            pass

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        speaker, use_sapi, sapi_en, sapi_hi = self._init_offline_speaker()

        while True:
            text, done_event = self._queue.get()
            if text is None:
                if done_event:
                    done_event.set()
                break

            self._interrupt_event.clear()
            self._speaking.set()
            if self._on_speaking_change:
                self._on_speaking_change(True)

            try:
                needs_hindi = _contains_devanagari(text)
                print(f"[SPEAKER] {text}", flush=True)

                spoke_online = False
                if self._use_edge_tts:
                    target_edge = self._edge_hi_voice if needs_hindi else self._edge_en_voice
                    try:
                        mp3_bytes = loop.run_until_complete(
                            asyncio.wait_for(
                                self._synthesize_edge_mp3(text, target_edge),
                                timeout=self._edge_timeout_sec,
                            )
                        )
                        if not self._interrupt_event.is_set():
                            self._play_mp3_bytes(mp3_bytes)
                        spoke_online = True
                    except Exception as e:
                        if not self._interrupt_event.is_set():
                            print(f"[TTS] edge-tts unavailable ({e}); falling back to SAPI5.", flush=True)

                if not spoke_online and not self._interrupt_event.is_set():
                    if use_sapi:
                        speaker.Voice = sapi_hi if (needs_hindi and sapi_hi is not None) else sapi_en
                        speaker.Speak(text, SVS_FLAGS_ASYNC)
                        while not speaker.WaitUntilDone(50):
                            if self._interrupt_event.is_set():
                                speaker.Speak("", SVS_FLAGS_ASYNC | SVS_PURGE_BEFORE_SPEAK)
                                break
                    else:
                        target_id = sapi_hi if (needs_hindi and sapi_hi is not None) else sapi_en
                        if target_id:
                            speaker.setProperty("voice", target_id)
                        speaker.say(text)
                        speaker.runAndWait()
            except Exception as e:
                print(f"[TTS ERROR] {e}", flush=True)
            finally:
                self._speaking.clear()
                if self._on_speaking_change:
                    self._on_speaking_change(False)
                if done_event:
                    done_event.set()

        loop.close()
        try:
            ctypes.windll.ole32.CoUninitialize()
        except Exception:
            pass

    def speak(self, text: str, block: bool = True) -> None:
        if not text or not text.strip():
            return
        done = threading.Event()
        self._queue.put((text.strip(), done))
        if block:
            done.wait(timeout=25.0)

    def stop(self) -> None:
        self.interrupt()
        done = threading.Event()
        self._queue.put((None, done))
        done.wait(timeout=2.0)