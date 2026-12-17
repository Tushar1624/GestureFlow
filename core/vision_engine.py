import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

from core.events import ServiceErrorEvent
from core.gesture_mapper import GestureMapper
from core.state_manager import AppState, StateManager

if TYPE_CHECKING:
    from core.event_bus import EventBus


def _resolve_resource(rel_path: str) -> str:
    """Resolves asset paths for both normal Python runs and PyInstaller builds."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return str(base / rel_path)


class VisionEngine:
    def __init__(
        self,
        gesture_mapper: GestureMapper,
        state_manager: StateManager,
        model_path: str = "models/hand_landmarker.task",
        camera_index: int = 0,
        show_preview: bool = False,
        *,
        event_bus: Optional["EventBus"] = None,
    ):
        self.mapper = gesture_mapper
        self.state_manager = state_manager
        self.model_path = _resolve_resource(model_path)
        self.camera_index = camera_index
        self.show_preview = show_preview
        self._event_bus = event_bus

        self._lifecycle_lock = threading.Lock()
        self._state_cond = threading.Condition()
        self._running = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._unsubscribe_state = None

        self._latest_landmarks = None
        self._landmark_lock = threading.Lock()
        self._latest_frame = None
        self._frame_lock = threading.Lock()
        self._last_timestamp_ms = 0

        self._worker_timed_out = False
        self._last_cleanup_errors: list[str] = []

    @property
    def worker_timed_out(self) -> bool:
        return self._worker_timed_out

    @property
    def last_cleanup_errors(self) -> list[str]:
        return list(self._last_cleanup_errors)

    def _on_state_changed(self, _old: AppState, _new: AppState) -> None:
        with self._state_cond:
            self._state_cond.notify_all()

    def start(self) -> None:
        with self._lifecycle_lock:
            if self._running.is_set() and self._thread is not None and self._thread.is_alive():
                return
            self._worker_timed_out = False
            self._last_cleanup_errors = []
            self._running.set()
            if self._unsubscribe_state is None:
                self._unsubscribe_state = self.state_manager.subscribe(self._on_state_changed)
            self._thread = threading.Thread(
                target=self._run_loop,
                name="VisionEngineWorker",
                daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> bool:
        with self._lifecycle_lock:
            self._running.clear()
            with self._state_cond:
                self._state_cond.notify_all()

            if self._unsubscribe_state is not None:
                try:
                    self._unsubscribe_state()
                except Exception:
                    pass
                self._unsubscribe_state = None

            worker = self._thread
            timed_out = False
            if worker is not None and worker.is_alive() and threading.current_thread() is not worker:
                worker.join(timeout=max(0.0, timeout))
                timed_out = worker.is_alive()

            self._worker_timed_out = timed_out
            if not timed_out:
                self._thread = None
                self._last_cleanup_errors = []
            else:
                self._last_cleanup_errors = ["worker_join_timeout"]
            return not timed_out

    def get_latest_frame(self):
        with self._frame_lock:
            return None if self._latest_frame is None else self._latest_frame.copy()

    def _on_result(
        self,
        result: vision.HandLandmarkerResult,
        output_image: mp.Image,
        timestamp_ms: int,
    ) -> None:
        if not self._running.is_set():
            return
        if result.hand_landmarks:
            hand = result.hand_landmarks[0]
            with self._landmark_lock:
                self._latest_landmarks = hand
            self.mapper.process_landmarks(hand)
        else:
            with self._landmark_lock:
                self._latest_landmarks = None
            self.mapper.debug_state["gesture"] = "NO HAND"

    def _wait_while_standby(self) -> bool:
        """Blocks without polling while in STANDBY. Returns True if engine should keep running."""
        with self._state_cond:
            while self._running.is_set() and self.state_manager.state == AppState.STANDBY:
                self._state_cond.wait()
            return self._running.is_set()

    def _run_loop(self) -> None:
        options = vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=self.model_path),
            running_mode=vision.RunningMode.LIVE_STREAM,
            num_hands=1,
            min_hand_detection_confidence=0.6,
            min_hand_presence_confidence=0.6,
            min_tracking_confidence=0.6,
            result_callback=self._on_result,
        )

        cap = None
        try:
            cap = cv2.VideoCapture(self.camera_index)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

            with vision.HandLandmarker.create_from_options(options) as landmarker:
                while self._running.is_set():
                    # Pause inference in STANDBY using event-driven wait (zero sleep polling)
                    if self.state_manager.state == AppState.STANDBY:
                        if not self._wait_while_standby():
                            break
                        continue

                    ok, frame = cap.read()
                    if not ok:
                        if not self._running.is_set():
                            break
                        time.sleep(0.02)
                        continue

                    # Mirror horizontally so cursor movement feels natural
                    frame = cv2.flip(frame, 1)
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

                    ts_ms = int(time.perf_counter() * 1000)
                    if ts_ms <= self._last_timestamp_ms:
                        ts_ms = self._last_timestamp_ms + 1
                    self._last_timestamp_ms = ts_ms

                    landmarker.detect_async(mp_image, ts_ms)

                    annotated = frame.copy()
                    self._draw_debug_overlay(annotated)
                    with self._frame_lock:
                        self._latest_frame = annotated

                    if self.show_preview:
                        cv2.imshow("Gesture Flow - Vision Preview", annotated)
                        if cv2.waitKey(1) & 0xFF == 27:  # ESC closes preview
                            self._running.clear()
        except Exception as exc:
            if self._event_bus is not None:
                try:
                    self._event_bus.publish(
                        ServiceErrorEvent(
                            service_name="vision",
                            error_type=type(exc).__name__,
                            message="vision_loop_error",
                        )
                    )
                except Exception:
                    pass
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
            if self.show_preview:
                try:
                    cv2.destroyAllWindows()
                except Exception:
                    pass

    def _draw_debug_overlay(self, frame) -> None:
        h, w, _ = frame.shape
        margin = self.mapper.margin

        # Draw active interaction rectangle
        x1, y1 = int(w * margin), int(h * margin)
        x2, y2 = int(w * (1.0 - margin)), int(h * (1.0 - margin))
        cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 180, 0), 2)

        with self._landmark_lock:
            landmarks = self._latest_landmarks

        if landmarks:
            for idx, lm in enumerate(landmarks):
                cx, cy = int(lm.x * w), int(lm.y * h)
                color = (0, 255, 0) if idx in (4, 5, 8, 12) else (200, 200, 200)
                radius = 6 if idx in (4, 5, 8, 12) else 3
                cv2.circle(frame, (cx, cy), radius, color, -1)

        dbg = self.mapper.debug_state
        cv2.putText(
            frame,
            f"Gesture: {dbg['gesture']} | L-Ratio: {dbg['left_ratio']} | R-Ratio: {dbg['right_ratio']}",
            (10, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 255, 120),
            2,
        )
