import sys
import threading
import time
from pathlib import Path
from typing import Optional

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

from core.gesture_mapper import GestureMapper
from core.state_manager import AppState, StateManager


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
    ):
        self.mapper = gesture_mapper
        self.state_manager = state_manager
        self.model_path = _resolve_resource(model_path)
        self.camera_index = camera_index
        self.show_preview = show_preview

        self._running = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._latest_landmarks = None
        self._landmark_lock = threading.Lock()
        self._latest_frame = None
        self._frame_lock = threading.Lock()
        self._last_timestamp_ms = 0

    def start(self) -> None:
        self._running.set()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running.clear()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def get_latest_frame(self):
        with self._frame_lock:
            return None if self._latest_frame is None else self._latest_frame.copy()

    def _on_result(
        self,
        result: vision.HandLandmarkerResult,
        output_image: mp.Image,
        timestamp_ms: int,
    ) -> None:
        if result.hand_landmarks:
            hand = result.hand_landmarks[0]
            with self._landmark_lock:
                self._latest_landmarks = hand
            self.mapper.process_landmarks(hand)
        else:
            with self._landmark_lock:
                self._latest_landmarks = None
            self.mapper.debug_state["gesture"] = "NO HAND"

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

        cap = cv2.VideoCapture(self.camera_index)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

        with vision.HandLandmarker.create_from_options(options) as landmarker:
            while self._running.is_set():
                # Pause inference in STANDBY to save CPU/battery
                if self.state_manager.state == AppState.STANDBY:
                    time.sleep(0.1)
                    continue

                ok, frame = cap.read()
                if not ok:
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

        cap.release()
        if self.show_preview:
            cv2.destroyAllWindows()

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