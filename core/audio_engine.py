import queue
import threading
from typing import Optional

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

from core.voice_router import VoiceRouter

# Known Whisper silence hallucinations to drop immediately
HALLUCINATION_PHRASES = {
    "thank you", "thanks for watching", "you", "bye", "subtitles by",
    "subscribe", "mbc", "amara.org", "thank you for watching",
}


class AudioEngine:
    def __init__(
        self,
        voice_router: VoiceRouter,
        model_size: str = "base",
        language_mode: str = "english",  # "english", "hindi", or "hinglish"
        target_rate: int = 16000,
        energy_threshold: float = 0.025,
        silence_duration_sec: float = 0.7,
        max_phrase_sec: float = 8.0,
        device: Optional[int] = None,
    ):
        self.router = voice_router
        self.model_size = model_size
        self.language_mode = language_mode.lower()
        self.target_rate = target_rate
        self.energy_threshold = energy_threshold
        self.silence_duration_sec = silence_duration_sec
        self.max_phrase_sec = max_phrase_sec
        self.device = device

        dev_info = sd.query_devices(self.device, "input")
        self._capture_rate = int(dev_info["default_samplerate"])

        self._audio_queue: queue.Queue[np.ndarray] = queue.Queue()
        self._running = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._stream: Optional[sd.InputStream] = None
        self._model: Optional[WhisperModel] = None

    def set_language_mode(self, mode: str) -> None:
        self.language_mode = mode.lower()
        print(f"[AUDIO] Language mode set to: {self.language_mode.upper()}", flush=True)

    def ask_language_by_voice(self, tts) -> str:
        """Speaks a prompt and listens for English, Hindi, or Hinglish."""
        if self._model is None:
            print(f"[AUDIO] Loading Faster-Whisper ({self.model_size}, int8)...")
            self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")

        for attempt in range(3):
            if attempt == 0:
                tts.speak("Which language would you like to write in? Say English, Hindi, or Hinglish.")
            else:
                tts.speak("Sorry, I didn't catch that. Please say English, Hindi, or Hinglish.")

            print("[AUDIO] Listening for language choice (3s)...", flush=True)
            rec = sd.rec(
                int(self._capture_rate * 3.0),
                samplerate=self._capture_rate,
                channels=1,
                device=self.device,
                dtype="float32",
            )
            sd.wait()

            audio_16k = self._resample_to_16k(rec.flatten())
            segments, _ = self._model.transcribe(
                audio_16k,
                beam_size=2,
                language="en",
                initial_prompt="English, Hindi, Hinglish.",
                vad_filter=True,
                condition_on_previous_text=False,
            )
            heard = " ".join(seg.text.strip() for seg in segments).lower()
            print(f"[AUDIO] Heard language reply: \"{heard}\"", flush=True)

            if "hinglish" in heard or "english hindi" in heard:
                self.set_language_mode("hinglish")
                tts.speak("Hinglish selected.")
                return "hinglish"
            if "hindi" in heard or "indie" in heard:
                self.set_language_mode("hindi")
                tts.speak("Hindi selected.")
                return "hindi"
            if "english" in heard:
                self.set_language_mode("english")
                tts.speak("English selected.")
                return "english"

        self.set_language_mode("english")
        tts.speak("Defaulting to English.")
        return "english"

    def start(self) -> None:
        if self._model is None:
            print(f"[AUDIO] Loading Faster-Whisper ({self.model_size}, int8)...")
            self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")

        print(
            f"[AUDIO] Ready! Mode={self.language_mode.upper()} | "
            f"Rate={self._capture_rate} Hz | Threshold={self.energy_threshold}"
        )

        self._running.set()
        self._stream = sd.InputStream(
            device=self.device,
            samplerate=self._capture_rate,
            channels=1,
            dtype="float32",
            blocksize=int(self._capture_rate * 0.1),
            callback=self._audio_callback,
        )
        self._stream.start()

        self._thread = threading.Thread(target=self._process_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running.clear()
        if self._stream:
            self._stream.stop()
            self._stream.close()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _audio_callback(self, indata, frames, time_info, status) -> None:
        if self._running.is_set():
            self._audio_queue.put(indata.copy().flatten())

    def _process_loop(self) -> None:
        chunk_sec = 0.1
        max_silence_chunks = int(self.silence_duration_sec / chunk_sec)
        max_phrase_chunks = int(self.max_phrase_sec / chunk_sec)

        buffer = []
        speaking = False
        silence_chunks = 0

        while self._running.is_set():
            try:
                chunk = self._audio_queue.get(timeout=0.2)
            except queue.Empty:
                continue

            rms = float(np.sqrt(np.mean(chunk ** 2)))

            if rms >= self.energy_threshold:
                if not speaking:
                    print(f"[AUDIO] Listening... (mic level: {rms:.4f})", flush=True)
                    speaking = True
                silence_chunks = 0
                buffer.append(chunk)
            elif speaking:
                buffer.append(chunk)
                silence_chunks += 1

            if speaking and (silence_chunks >= max_silence_chunks or len(buffer) >= max_phrase_chunks):
                audio_data = np.concatenate(buffer)
                buffer.clear()
                speaking = False
                silence_chunks = 0
                print("[AUDIO] Processing speech...", flush=True)
                self._transcribe(audio_data)

    def _resample_to_16k(self, audio_data: np.ndarray) -> np.ndarray:
        if self._capture_rate == self.target_rate:
            return audio_data
        duration = len(audio_data) / self._capture_rate
        target_len = int(duration * self.target_rate)
        x_old = np.linspace(0, duration, len(audio_data), endpoint=False)
        x_new = np.linspace(0, duration, target_len, endpoint=False)
        return np.interp(x_new, x_old, audio_data).astype(np.float32)

    def _get_whisper_params(self):
        cmd_prompt = (
            "Wake on, wake off, start writing, stop writing, "
            "left click, right click, double click, scroll up, scroll down, backspace."
        )
        if self.language_mode == "hindi":
            return "hi", cmd_prompt
        if self.language_mode == "hinglish":
            return "en", f"{cmd_prompt} Namaste, kya haal hai, theek hai, bhai, aaj ka kaam."
        return "en", cmd_prompt

    def _transcribe(self, audio_data: np.ndarray) -> None:
        if self._model is None or len(audio_data) < int(self._capture_rate * 0.30):
            print("[AUDIO] (Too short, ignored)\n", flush=True)
            return

        audio_16k = self._resample_to_16k(audio_data)
        lang_code, prompt = self._get_whisper_params()

        segments, _ = self._model.transcribe(
            audio_16k,
            beam_size=2,
            language=lang_code,
            initial_prompt=prompt,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400},
            condition_on_previous_text=False,
            no_speech_threshold=0.6,
            log_prob_threshold=-1.0,
        )

        clean_parts = [
            seg.text.strip()
            for seg in segments
            if seg.no_speech_prob < 0.6
        ]
        transcript = " ".join(clean_parts).strip()

        if not transcript or transcript.lower().strip(".,!? ") in HALLUCINATION_PHRASES:
            print("[AUDIO] (Noise/hallucination filtered)\n", flush=True)
            return

        self.router.handle_transcript(transcript)