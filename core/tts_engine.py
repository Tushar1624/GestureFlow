import asyncio
from collections import deque
import ctypes
from dataclasses import dataclass, field
import io
import os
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


@dataclass
class _SpeechRequest:
    text: str
    done_event: threading.Event = field(default_factory=threading.Event)
    status: str = "queued"  # queued | completed | interrupted | cancelled | rejected | error


@dataclass(frozen=True)
class TTSQueueMetrics:
    enqueued: int
    completed: int
    rejected: int
    cancelled: int
    interrupted: int
    queue_depth: int


class TTSEngine:
    def __init__(
        self,
        rate: int = 190,
        voice_mode: str = "neural_male",
        edge_timeout_sec: float = 3.5,
        on_speaking_change: Optional[Callable[[bool], None]] = None,
        *,
        maxsize: int = 16,
        start_on_init: bool = True,
        speaker_factory: Optional[Callable[[], tuple]] = None,
        on_overload: Optional[Callable[[str], None]] = None,
    ):
        if maxsize < 1:
            raise ValueError("TTSEngine maxsize must be >= 1")

        self._rate = rate
        self._edge_timeout_sec = edge_timeout_sec
        self._on_speaking_change = on_speaking_change
        self._voice_mode = voice_mode.lower()
        self._use_edge_tts = self._voice_mode != "offline_fast"
        self._maxsize = maxsize
        self._speaker_factory = speaker_factory
        self._on_overload = on_overload

        preset = VOICE_PRESETS.get(self._voice_mode, VOICE_PRESETS["neural_male"])
        self._edge_en_voice = preset["english"]
        self._edge_hi_voice = preset["hindi"]

        pct = max(-50, min(50, int(((self._rate - 175) / 175.0) * 100)))
        self._edge_rate = f"{pct:+d}%"

        self._cond = threading.Condition()
        self._queue: deque[_SpeechRequest] = deque()
        self._current_request: Optional[_SpeechRequest] = None
        self._stopping = False
        self._closed = False
        self._failed = False
        self._init_error: Optional[Exception] = None
        self._worker_timed_out = False
        self._last_cleanup_errors: list[str] = []

        self._speaking = threading.Event()
        self._interrupt_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        # Metrics
        self._enqueued = 0
        self._completed = 0
        self._rejected = 0
        self._cancelled = 0
        self._interrupted = 0

        if start_on_init:
            self.start()

    @property
    def is_speaking(self) -> bool:
        return self._speaking.is_set()

    @property
    def init_error(self) -> Optional[Exception]:
        with self._cond:
            return self._init_error

    @property
    def worker_timed_out(self) -> bool:
        return self._worker_timed_out

    @property
    def last_cleanup_errors(self) -> list[str]:
        return list(self._last_cleanup_errors)

    def metrics(self) -> TTSQueueMetrics:
        with self._cond:
            return TTSQueueMetrics(
                enqueued=self._enqueued,
                completed=self._completed,
                rejected=self._rejected,
                cancelled=self._cancelled,
                interrupted=self._interrupted,
                queue_depth=len(self._queue),
            )

    def start(self) -> None:
        with self._cond:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stopping = False
            self._closed = False
            self._failed = False
            self._init_error = None
            self._worker_timed_out = False
            self._last_cleanup_errors = []
            self._thread = threading.Thread(
                target=self._worker_loop,
                name="TTSEngineWorker",
                daemon=True,
            )
            self._thread.start()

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
            if self._interrupt_event.is_set() or self._stopping:
                return b""
            if chunk.get("type") == "audio":
                audio_buffer.extend(chunk["data"])
        if not audio_buffer:
            raise RuntimeError("Empty audio stream returned by edge-tts.")
        return bytes(audio_buffer)

    def _play_mp3_bytes(self, mp3_bytes: bytes) -> None:
        if not mp3_bytes or self._interrupt_event.is_set() or self._stopping:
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

                if not chunks or self._interrupt_event.is_set() or self._stopping:
                    return
                audio = np.concatenate(chunks)
                sd.play(audio, samplerate=stream.rate, blocking=True)
                return
        except Exception:
            pass

        if self._interrupt_event.is_set() or self._stopping:
            return

        tmp_path = None
        alias = f"gf_tts_{threading.get_ident()}"
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                tmp.write(mp3_bytes)
                tmp_path = tmp.name

            if self._interrupt_event.is_set() or self._stopping:
                return

            winmm = ctypes.windll.winmm
            if winmm.mciSendStringW(f'open "{tmp_path}" type mpegvideo alias {alias}', None, 0, 0) != 0:
                raise RuntimeError("Windows MCI failed to open MP3.")
            if self._interrupt_event.is_set() or self._stopping:
                return
            winmm.mciSendStringW(f"play {alias}", None, 0, 0)
            status_buf = ctypes.create_unicode_buffer(64)
            while True:
                if self._interrupt_event.is_set() or self._stopping:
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
        if self._speaker_factory is not None:
            return self._speaker_factory()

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

    def _speak_request(self, req: _SpeechRequest, loop, speaker, use_sapi, sapi_en, sapi_hi) -> None:
        text = req.text
        self._interrupt_event.clear()
        self._speaking.set()
        if self._on_speaking_change:
            try:
                self._on_speaking_change(True)
            except Exception:
                pass

        try:
            if self._stopping:
                with self._cond:
                    req.status = "cancelled"
                    self._cancelled += 1
                return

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
                    if not self._interrupt_event.is_set() and not self._stopping:
                        self._play_mp3_bytes(mp3_bytes)
                    spoke_online = True
                except Exception as e:
                    if not self._interrupt_event.is_set() and not self._stopping:
                        print(f"[TTS] edge-tts unavailable ({e}); falling back to SAPI5.", flush=True)

            if not spoke_online and not self._interrupt_event.is_set() and not self._stopping:
                if use_sapi:
                    speaker.Voice = sapi_hi if (needs_hindi and sapi_hi is not None) else sapi_en
                    speaker.Speak(text, SVS_FLAGS_ASYNC)
                    while not speaker.WaitUntilDone(50):
                        if self._interrupt_event.is_set() or self._stopping:
                            speaker.Speak("", SVS_FLAGS_ASYNC | SVS_PURGE_BEFORE_SPEAK)
                            break
                else:
                    target_id = sapi_hi if (needs_hindi and sapi_hi is not None) else sapi_en
                    if target_id:
                        speaker.setProperty("voice", target_id)
                    speaker.say(text)
                    speaker.runAndWait()

            with self._cond:
                if self._stopping:
                    req.status = "cancelled"
                    self._cancelled += 1
                elif self._interrupt_event.is_set():
                    req.status = "interrupted"
                    self._interrupted += 1
                else:
                    req.status = "completed"
                    self._completed += 1
        except Exception as e:
            print(f"[TTS ERROR] {e}", flush=True)
            with self._cond:
                req.status = "error"
        finally:
            self._speaking.clear()
            if self._on_speaking_change:
                try:
                    self._on_speaking_change(False)
                except Exception:
                    pass
            req.done_event.set()

    def _worker_loop(self) -> None:
        com_initialized = False
        try:
            ctypes.windll.ole32.CoInitialize(None)
            com_initialized = True
        except Exception:
            pass

        loop = None
        speaker = None
        sapi_en = None
        sapi_hi = None

        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            speaker, use_sapi, sapi_en, sapi_hi = self._init_offline_speaker()

            while True:
                with self._cond:
                    while not self._queue and not self._stopping:
                        self._cond.wait()

                    if self._stopping:
                        while self._queue:
                            pending = self._queue.popleft()
                            pending.status = "cancelled"
                            self._cancelled += 1
                            pending.done_event.set()
                        self._current_request = None
                        self._cond.notify_all()
                        break

                    req = self._queue.popleft()
                    self._current_request = req

                self._speak_request(req, loop, speaker, use_sapi, sapi_en, sapi_hi)

                with self._cond:
                    self._current_request = None
                    self._cond.notify_all()
        except Exception as exc:
            print(f"[TTS INIT ERROR] {exc}", flush=True)
            with self._cond:
                self._failed = True
                self._init_error = exc
                while self._queue:
                    pending = self._queue.popleft()
                    pending.status = "error"
                    pending.done_event.set()
                if self._current_request is not None:
                    self._current_request.status = "error"
                    self._current_request.done_event.set()
                    self._current_request = None
                self._cond.notify_all()
        finally:
            # Release COM object references before CoUninitialize()
            speaker = None
            sapi_en = None
            sapi_hi = None
            if loop is not None:
                try:
                    loop.close()
                except Exception:
                    pass
            if com_initialized:
                try:
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass

    def speak(self, text: str, block: bool = True, timeout: float = 25.0) -> bool:
        """Queues text for speech. Returns True if completed (or queued when block=False)."""
        status = self.speak_detailed(text, block=block, timeout=timeout)
        if block:
            return status == "completed"
        return status in ("queued", "completed")

    def speak_detailed(self, text: str, block: bool = True, timeout: float = 25.0) -> str:
        """Queues text and returns status: 'completed'|'queued'|'rejected'|'cancelled'|'interrupted'|'error'|'timeout'."""
        if not text or not text.strip():
            return "rejected"

        req = _SpeechRequest(text=text.strip())
        overload_cb: Optional[Callable[[str], None]] = None
        rejected_reason: Optional[str] = None

        with self._cond:
            if self._failed:
                req.status = "error"
                self._rejected += 1
                req.done_event.set()
                return "error"
            if self._stopping or self._closed or self._thread is None:
                req.status = "cancelled" if (self._stopping or self._closed) else "rejected"
                self._rejected += 1
                req.done_event.set()
                return req.status

            if len(self._queue) >= self._maxsize:
                req.status = "rejected"
                self._rejected += 1
                overload_cb = self._on_overload
                rejected_reason = "tts_queue_full"
                req.done_event.set()
            else:
                self._queue.append(req)
                self._enqueued += 1
                self._cond.notify_all()

        if rejected_reason is not None:
            if overload_cb is not None:
                try:
                    overload_cb(rejected_reason)
                except Exception:
                    pass
            return "rejected"

        if not block:
            return "queued"

        finished = req.done_event.wait(timeout=max(0.0, timeout))
        if not finished:
            return "timeout"
        return req.status

    def stop(self, timeout: float = 2.0) -> bool:
        """Stops TTS worker cleanly, interrupts active speech, and releases all waiting callers."""
        self.interrupt()
        with self._cond:
            if self._closed:
                return not self._worker_timed_out
            self._stopping = True
            self._interrupt_event.set()
            while self._queue:
                pending = self._queue.popleft()
                pending.status = "cancelled"
                self._cancelled += 1
                pending.done_event.set()
            worker = self._thread
            self._cond.notify_all()

        if worker is None:
            with self._cond:
                self._closed = True
            return True

        if threading.current_thread() is worker:
            return True

        worker.join(timeout=max(0.0, timeout))
        alive = worker.is_alive()
        with self._cond:
            self._worker_timed_out = alive
            if not alive:
                self._closed = True
                self._thread = None
                self._last_cleanup_errors = []
                self._cond.notify_all()
            else:
                self._last_cleanup_errors = ["worker_join_timeout"]
                if self._current_request is not None:
                    self._current_request.status = "cancelled"
                    self._current_request.done_event.set()
        return not alive
