import queue
import threading
import time
from collections import deque
from typing import TYPE_CHECKING, Any, Callable, Optional

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

from core.events import MicStateChangedEvent, ServiceErrorEvent, ServiceStartedEvent

if TYPE_CHECKING:
    from core.event_bus import EventBus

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
        *,
        event_bus: Optional["EventBus"] = None,
        model_factory: Optional[Callable[..., Any]] = None,
        stream_factory: Optional[Callable[..., Any]] = None,
    ):
        self.voice_router = voice_router
        self.model_size = model_size
        self.language_mode = (language_mode or "english").strip().lower()
        self.settings = settings
        self.tts_engine = tts_engine
        self.on_mic_state = on_mic_state
        self.on_partial_transcript = on_partial_transcript
        self.on_final_transcript = on_final_transcript
        self._event_bus = event_bus
        self._model_factory = model_factory
        self._stream_factory = stream_factory

        self.sample_rate = sample_rate
        self.block_size = int(sample_rate * 0.05)  # 50 ms frames
        self.silence_sec = silence_sec
        self.partial_interval_sec = partial_interval_sec
        self.max_utterance_sec = max_utterance_sec

        self._audio_queue: queue.Queue[Optional[np.ndarray]] = queue.Queue()
        self._lifecycle_lock = threading.Lock()
        self._state_lock = threading.Lock()
        # _stream_op_lock serializes stream.start() vs _safe_close_stream_obj(), acquired ONLY with timeout during stop().
        self._stream_op_lock = threading.Lock()

        # _running and _stop_event stay synchronized for backward compatibility (F06)
        self._running = threading.Event()
        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._speech_active = threading.Event()
        self._model_lock = threading.Lock()
        self._partial_busy = threading.Event()

        self._accepting_stream = False
        self._stream_starting = False
        self._stream: Optional[sd.InputStream] = None
        self._model: Optional[WhisperModel] = None
        self._worker_thread: Optional[threading.Thread] = None
        self._partial_thread: Optional[threading.Thread] = None
        self._close_thread: Optional[threading.Thread] = None
        self._current_utterance_id = 0

        self._init_error: Optional[Exception] = None
        self._worker_timed_out = False
        self._last_cleanup_errors: list[str] = []
        self._off_emitted = False

    @property
    def is_ready(self) -> bool:
        return self._ready_event.is_set()

    @property
    def init_error(self) -> Optional[Exception]:
        with self._state_lock:
            return self._init_error

    @property
    def worker_timed_out(self) -> bool:
        return self._worker_timed_out

    @property
    def last_cleanup_errors(self) -> list[str]:
        return list(self._last_cleanup_errors)

    def set_language_mode(self, language_mode: str) -> None:
        self.language_mode = (language_mode or "english").strip().lower()
        print(f"[AUDIO] Typing/dictation language updated to: {self.language_mode}", flush=True)

    def _emit_mic_state(self, state: str) -> None:
        if state == "off":
            with self._state_lock:
                if self._off_emitted:
                    return
                self._off_emitted = True
        else:
            with self._state_lock:
                if self._stop_event.is_set() or not self._accepting_stream:
                    return

        if self.on_mic_state:
            try:
                self.on_mic_state(state)
            except Exception:
                pass
        if self._event_bus is not None:
            try:
                self._event_bus.publish(MicStateChangedEvent(state=state))
            except Exception:
                pass

    def _build_initial_prompt(self) -> str:
        words = ["MAKDI", "MAKDI", "wake on", "wake off", "start writing", "stop writing", "yes", "no", "haan", "nahi"]
        if self.settings is not None:
            cmds = self.settings.get("commands", {})
            if isinstance(cmds, dict):
                words.extend(str(v).strip() for v in cmds.values() if str(v).strip())
        unique = list(dict.fromkeys(words))
        return ", ".join(unique) + "."

    def _transcribe(self, audio: np.ndarray, is_partial: bool = False) -> str:
        with self._state_lock:
            model = self._model
        if model is None or len(audio) < int(self.sample_rate * 0.25):
            return ""

        lang_arg = None
        if self.language_mode == "english":
            lang_arg = "en"
        elif self.language_mode == "hindi":
            lang_arg = "hi"

        segments, _ = model.transcribe(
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
        if self._stop_event.is_set() or self._partial_busy.is_set():
            return
        if not self._model_lock.acquire(blocking=False):
            return

        self._partial_busy.set()

        def _job() -> None:
            try:
                if (
                    self._stop_event.is_set()
                    or not self._speech_active.is_set()
                    or utterance_id != self._current_utterance_id
                ):
                    return
                text = self._transcribe(audio_snapshot, is_partial=True)
                if (
                    text
                    and not self._stop_event.is_set()
                    and self._speech_active.is_set()
                    and utterance_id == self._current_utterance_id
                ):
                    if self.on_partial_transcript:
                        self.on_partial_transcript(text)
            except Exception:
                pass
            finally:
                self._partial_busy.clear()
                self._model_lock.release()
                with self._state_lock:
                    if self._partial_thread is threading.current_thread():
                        self._partial_thread = None

        t = threading.Thread(target=_job, name="AudioPartialWorker", daemon=True)
        with self._state_lock:
            if self._stop_event.is_set() or not self._accepting_stream:
                self._partial_busy.clear()
                self._model_lock.release()
                return
            self._partial_thread = t
        t.start()

    def _audio_callback(self, indata, frames, time_info, status) -> None:
        with self._state_lock:
            if self._stop_event.is_set() or not self._accepting_stream:
                return
        self._audio_queue.put(indata[:, 0].copy())

    def _create_model(self):
        if self._model_factory is not None:
            return self._model_factory(self.model_size, device="cpu", compute_type="int8")
        return WhisperModel(self.model_size, device="cpu", compute_type="int8")

    def _create_stream(self):
        kwargs = dict(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=self.block_size,
            callback=self._audio_callback,
        )
        if self._stream_factory is not None:
            return self._stream_factory(**kwargs)
        return sd.InputStream(**kwargs)

    def _listen_loop(self) -> None:
        try:
            self._emit_mic_state("loading")
            print(f"[AUDIO] Loading Faster-Whisper ({self.model_size}, int8)...", flush=True)
            model = self._create_model()

            with self._state_lock:
                if self._stop_event.is_set() or not self._accepting_stream:
                    self._model = None
                    return
                self._model = model

            stream = self._create_stream()

            with self._state_lock:
                if self._stop_event.is_set() or not self._accepting_stream:
                    can_start = False
                else:
                    self._stream = stream
                    self._stream_starting = True
                    can_start = True

            if not can_start:
                self._safe_close_stream_obj(stream)
                return

            # Acquire _stream_op_lock to prevent concurrent stream.start() vs stream.close(),
            # while stop() uses a bounded timeout when acquiring _stream_op_lock (N01).
            with self._stream_op_lock:
                try:
                    with self._state_lock:
                        still_valid = (
                            self._stream is stream
                            and not self._stop_event.is_set()
                            and self._accepting_stream
                        )
                    if still_valid:
                        stream.start()
                finally:
                    with self._state_lock:
                        self._stream_starting = False

            if self._stop_event.is_set():
                return

            # Quick 0.4s ambient noise calibration
            cal_rms = []
            t_cal = time.monotonic()
            while time.monotonic() - t_cal < 0.4 and not self._stop_event.is_set():
                try:
                    frame = self._audio_queue.get(timeout=0.1)
                    if frame is None:
                        break
                    cal_rms.append(float(np.sqrt(np.mean(frame ** 2))))
                except queue.Empty:
                    continue

            if self._stop_event.is_set():
                return

            noise_floor = float(np.median(cal_rms)) if cal_rms else 0.008
            speech_threshold = max(0.015, min(0.06, noise_floor * 2.8))
            barge_in_threshold = max(0.045, speech_threshold * 2.2)
            print(
                f"[AUDIO] Ready. Noise floor={noise_floor:.4f}, threshold={speech_threshold:.4f}",
                flush=True,
            )

            with self._state_lock:
                if self._stop_event.is_set() or not self._accepting_stream:
                    return
                self._ready_event.set()

            if self._event_bus is not None:
                try:
                    self._event_bus.publish(ServiceStartedEvent(service_name="audio"))
                except Exception:
                    pass
            self._emit_mic_state("listening")

            pre_roll: deque[np.ndarray] = deque(maxlen=6)  # ~300 ms lead-in audio
            speech_frames: list[np.ndarray] = []
            speech_start_time = 0.0
            last_voice_time = 0.0
            last_partial_time = 0.0
            self._current_utterance_id = 0

            while not self._stop_event.is_set():
                try:
                    frame = self._audio_queue.get(timeout=0.2)
                except queue.Empty:
                    continue

                if frame is None or self._stop_event.is_set():
                    break

                rms = float(np.sqrt(np.mean(frame ** 2)))
                now = time.monotonic()

                # Barge-in: if assistant is talking and user speaks clearly, cut off TTS immediately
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
                        self._emit_mic_state("speaking")
                        if self.on_partial_transcript and not self._stop_event.is_set():
                            self.on_partial_transcript("...")
                else:
                    speech_frames.append(frame)
                    if rms >= speech_threshold * 0.75:
                        last_voice_time = now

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
                            if self._stop_event.is_set():
                                break
                            final_text = self._transcribe(audio_full, is_partial=False)

                        if final_text and not self._stop_event.is_set():
                            if self.on_final_transcript:
                                self.on_final_transcript(final_text)
                            self.voice_router.handle_transcript(final_text)

                        if not self._stop_event.is_set() and not (
                            self.tts_engine is not None and getattr(self.tts_engine, "is_speaking", False)
                        ):
                            self._emit_mic_state("listening")
        except Exception as exc:
            with self._state_lock:
                self._init_error = exc
            self._ready_event.clear()
            if self._event_bus is not None:
                try:
                    self._event_bus.publish(
                        ServiceErrorEvent(
                            service_name="audio",
                            error_type=type(exc).__name__,
                            message="audio_init_or_loop_failed",
                        )
                    )
                except Exception:
                    pass
        finally:
            self._running.clear()
            # Eventual cleanup: if stop() timed out while stream.start() was stalled,
            # _listen_loop closes the stream once stream.start() unblocks.
            self._close_stream_bounded(timeout=2.0)
            with self._state_lock:
                self._model = None
            self._emit_mic_state("off")

    @staticmethod
    def _safe_close_stream_obj(stream: Any) -> None:
        if stream is None:
            return
        try:
            stream.stop()
        except Exception:
            pass
        try:
            stream.close()
        except Exception:
            pass

    def _close_stream_bounded(self, timeout: float) -> tuple[bool, Optional[str]]:
        """Closes self._stream safely within a bounded monotonic deadline without concurrent start/close."""
        deadline = time.monotonic() + max(0.0, timeout)

        # Quick check before contending on _stream_op_lock
        with self._state_lock:
            has_stream = self._stream is not None
            in_flight_close = self._close_thread
        if not has_stream:
            if in_flight_close is not None and in_flight_close.is_alive():
                if threading.current_thread() is not in_flight_close:
                    in_flight_close.join(timeout=max(0.0, deadline - time.monotonic()))
                if in_flight_close.is_alive():
                    return False, "stream_close_timeout"
            return True, None

        lock_wait = max(0.0, min(0.05, deadline - time.monotonic()))
        acquired = self._stream_op_lock.acquire(timeout=lock_wait)
        if not acquired:
            return False, "stream_busy_timeout"

        stream_to_close = None
        try:
            with self._state_lock:
                stream_to_close = self._stream
                self._stream = None
        except Exception:
            self._stream_op_lock.release()
            raise

        if stream_to_close is None:
            self._stream_op_lock.release()
            return True, None

        # Run close on a single tracked daemon thread so blocked driver stop()/close() respects timeout.
        def _close_job() -> None:
            try:
                self._safe_close_stream_obj(stream_to_close)
            finally:
                self._stream_op_lock.release()
                with self._state_lock:
                    if self._close_thread is threading.current_thread():
                        self._close_thread = None

        close_t = threading.Thread(target=_close_job, name="AudioStreamClose", daemon=True)
        with self._state_lock:
            self._close_thread = close_t
        close_t.start()

        remaining = max(0.0, deadline - time.monotonic())
        close_t.join(timeout=remaining)
        if close_t.is_alive():
            return False, "stream_close_timeout"
        return True, None

    def start(self) -> None:
        with self._lifecycle_lock:
            with self._state_lock:
                if self._worker_thread is not None and self._worker_thread.is_alive():
                    return
                self._stop_event.clear()
                self._running.set()
                self._ready_event.clear()
                self._accepting_stream = True
                self._stream_starting = False
                self._init_error = None
                self._worker_timed_out = False
                self._last_cleanup_errors = []
                self._off_emitted = False
                self._worker_thread = threading.Thread(
                    target=self._listen_loop,
                    name="AudioEngineWorker",
                    daemon=True,
                )
                worker = self._worker_thread
            worker.start()

    def stop(self, timeout: float = 2.0) -> bool:
        deadline = time.monotonic() + max(0.0, timeout)
        with self._lifecycle_lock:
            with self._state_lock:
                self._stop_event.set()
                self._running.clear()
                self._accepting_stream = False
                self._speech_active.clear()
                self._ready_event.clear()
                worker = self._worker_thread
                partial_t = self._partial_thread

            errors: list[str] = []
            timed_out = False

            stream_budget = max(0.0, deadline - time.monotonic())
            close_ok, close_err = self._close_stream_bounded(timeout=stream_budget)
            if not close_ok:
                timed_out = True
                if close_err:
                    errors.append(close_err)

            try:
                self._audio_queue.put_nowait(None)
            except Exception:
                pass

            if worker is not None and worker.is_alive() and threading.current_thread() is not worker:
                remaining = max(0.0, deadline - time.monotonic())
                worker.join(timeout=remaining)
                if worker.is_alive():
                    timed_out = True
                    errors.append("worker_join_timeout")

            if partial_t is not None and partial_t.is_alive() and threading.current_thread() is not partial_t:
                remaining = max(0.0, deadline - time.monotonic())
                partial_t.join(timeout=remaining)
                if partial_t.is_alive():
                    timed_out = True
                    errors.append("partial_worker_join_timeout")

            with self._state_lock:
                self._worker_timed_out = timed_out
                if not timed_out:
                    self._worker_thread = None
                self._last_cleanup_errors = errors

            self._emit_mic_state("off")
            return not timed_out
