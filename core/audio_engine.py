import queue
import threading
import time
from collections import deque
from typing import Callable, Optional

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

HALLUCINATION_PHRASES = {
    "thank you", "thanks for watching", "thank you for watching",
    "you", "bye", "subtitles by", "amara.org", "subscribe",
}


class AudioEngine:
    def __init__(
        self,
        voice_router,
        model_size: str = "base",
        language_mode: str = "english",
        settings=None,
        tts_engine=None,
        on_mic_state: Optional[Callable[[str], None]] = None,
        on_partial_transcript: Optional[Callable[[str], None]] = None,
        on_final_transcript: Optional[Callable[[str], None]] = None,
        sample_rate: int = 16000,
        silence_sec: float = 0.75,
        partial_interval_sec: float = 0.65,
        max_utterance_sec: float = 12.0,
    ):
        self.voice_router = voice_router
        self.model_size = model_size
        self.language_mode = (language_mode or "english").strip().lower()
        self.settings = settings
        self.tts_engine = tts_engine
        self.on_mic_state = on_mic_state
        self.on_partial_transcript = on_partial_transcript
        self.on_final_transcript = on_final_transcript

        self.sample_rate = sample_rate
        self.block_size = int(sample_rate * 0.05)  # 50 ms frames
        self.silence_sec = silence_sec
        self.partial_interval_sec = partial_interval_sec
        self.max_utterance_sec = max_utterance_sec

        self._audio_queue: queue.Queue[np.ndarray] = queue.Queue()
        self._stop_event = threading.Event()
        self._speech_active = threading.Event()
        self._model_lock = threading.Lock()
        self._partial_busy = threading.Event()

        self._model: Optional[WhisperModel] = None
        self._stream: Optional[sd.InputStream] = None
        self._worker_thread: Optional[threading.Thread] = None

    def set_language_mode(self, language_mode: str) -> None:
        self.language_mode = (language_mode or "english").strip().lower()
        print(f"[AUDIO] Typing/dictation language updated to: {self.language_mode}", flush=True)

    def _emit_mic_state(self, state: str) -> None:
        if self.on_mic_state:
            self.on_mic_state(state)

    def _build_initial_prompt(self) -> str:
        words = ["MAKDI", "MAKDI", "wake on", "wake off", "start writing", "stop writing", "yes", "no", "haan", "nahi"]
        if self.settings is not None:
            cmds = self.settings.get("commands", {})
            if isinstance(cmds, dict):
                words.extend(str(v).strip() for v in cmds.values() if str(v).strip())
        unique = list(dict.fromkeys(words))
        return ", ".join(unique) + "."

    def _transcribe(self, audio: np.ndarray, is_partial: bool = False) -> str:
        if self._model is None or len(audio) < int(self.sample_rate * 0.25):
            return ""

        lang_arg = None
        if self.language_mode == "english":
            lang_arg = "en"
        elif self.language_mode == "hindi":
            lang_arg = "hi"

        segments, _ = self._model.transcribe(
            audio,
            language=lang_arg,
            beam_size=1 if is_partial else 2,
            best_of=1,
            temperature=0.0,
            condition_on_previous_text=False,
            initial_prompt=self._build_initial_prompt(),
            vad_filter=not is_partial,
        )

        parts = []
        for seg in segments:
            if getattr(seg, "no_speech_prob", 0.0) > 0.65:
                continue
            txt = (seg.text or "").strip()
            if txt:
                parts.append(txt)

        text = " ".join(parts).strip()
        cleaned = text.lower().strip(" .,!?;:")
        if not text or cleaned in HALLUCINATION_PHRASES:
            return ""
        return text

    def _run_partial_async(self, audio_snapshot: np.ndarray, utterance_id: int) -> None:
        if self._partial_busy.is_set():
            return
        if not self._model_lock.acquire(blocking=False):
            return

        self._partial_busy.set()

        def _job() -> None:
            try:
                if not self._speech_active.is_set() or utterance_id != self._current_utterance_id:
                    return
                text = self._transcribe(audio_snapshot, is_partial=True)
                if text and self._speech_active.is_set() and utterance_id == self._current_utterance_id:
                    if self.on_partial_transcript:
                        self.on_partial_transcript(text)
            except Exception:
                pass
            finally:
                self._partial_busy.clear()
                self._model_lock.release()

        threading.Thread(target=_job, daemon=True).start()

    def _audio_callback(self, indata, frames, time_info, status) -> None:
        if not self._stop_event.is_set():
            self._audio_queue.put(indata[:, 0].copy())

    def _listen_loop(self) -> None:
        self._emit_mic_state("loading")
        print(f"[AUDIO] Loading Faster-Whisper ({self.model_size}, int8)...", flush=True)
        self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")

        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=self.block_size,
            callback=self._audio_callback,
        )
        self._stream.start()

        # Quick 0.4s ambient noise calibration
        cal_rms = []
        t_cal = time.monotonic()
        while time.monotonic() - t_cal < 0.4 and not self._stop_event.is_set():
            try:
                frame = self._audio_queue.get(timeout=0.1)
                cal_rms.append(float(np.sqrt(np.mean(frame ** 2))))
            except queue.Empty:
                continue

        noise_floor = float(np.median(cal_rms)) if cal_rms else 0.008
        speech_threshold = max(0.015, min(0.06, noise_floor * 2.8))
        barge_in_threshold = max(0.045, speech_threshold * 2.2)
        print(
            f"[AUDIO] Ready. Noise floor={noise_floor:.4f}, threshold={speech_threshold:.4f}",
            flush=True,
        )

        self._emit_mic_state("listening")

        pre_roll: deque[np.ndarray] = deque(maxlen=6)  # ~300 ms lead-in audio
        speech_frames: list[np.ndarray] = []
        speech_start_time = 0.0
        last_voice_time = 0.0
        last_partial_time = 0.0
        self._current_utterance_id = 0

        while not self._stop_event.is_set():
            try:
                frame = self._audio_queue.get(timeout=0.1)
            except queue.Empty:
                continue

            rms = float(np.sqrt(np.mean(frame ** 2)))
            now = time.monotonic()

            # Barge-in: if Jarvis is talking and user speaks clearly, cut off TTS immediately
            if self.tts_engine is not None and getattr(self.tts_engine, "is_speaking", False):
                if rms >= barge_in_threshold:
                    self.tts_engine.interrupt()
                else:
                    pre_roll.clear()
                    continue

            if not self._speech_active.is_set():
                pre_roll.append(frame)
                if rms >= speech_threshold:
                    self._current_utterance_id += 1
                    self._speech_active.set()
                    speech_frames = list(pre_roll)
                    speech_start_time = now
                    last_voice_time = now
                    last_partial_time = now
                    # Stop showing LISTENING as soon as user begins speaking
                    self._emit_mic_state("speaking")
                    if self.on_partial_transcript:
                        self.on_partial_transcript("...")
            else:
                speech_frames.append(frame)
                if rms >= speech_threshold * 0.75:
                    last_voice_time = now

                # Stream partial text parallel to user's speech
                if (now - last_partial_time) >= self.partial_interval_sec and (now - speech_start_time) >= 0.45:
                    last_partial_time = now
                    snapshot = np.concatenate(speech_frames)
                    self._run_partial_async(snapshot, self._current_utterance_id)

                silence_elapsed = now - last_voice_time
                utterance_elapsed = now - speech_start_time

                if silence_elapsed >= self.silence_sec or utterance_elapsed >= self.max_utterance_sec:
                    self._speech_active.clear()
                    audio_full = np.concatenate(speech_frames)
                    speech_frames = []
                    pre_roll.clear()

                    self._emit_mic_state("processing")
                    with self._model_lock:
                        final_text = self._transcribe(audio_full, is_partial=False)

                    if final_text:
                        if self.on_final_transcript:
                            self.on_final_transcript(final_text)
                        self.voice_router.handle_transcript(final_text)

                    if not (self.tts_engine is not None and getattr(self.tts_engine, "is_speaking", False)):
                        self._emit_mic_state("listening")

    def start(self) -> None:
        if self._worker_thread is not None and self._worker_thread.is_alive():
            return
        self._stop_event.clear()
        self._worker_thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._worker_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._speech_active.clear()
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        self._emit_mic_state("off")