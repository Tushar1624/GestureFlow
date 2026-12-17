import math
import time
import tkinter as tk
from typing import Any, Dict, Optional, Tuple

from core.action_bus import (
    ActionBus,
    ClickAction,
    MouseHoldAction,
    MoveAction,
    ScrollAction,
)


def _get_screen_size() -> Tuple[int, int]:
    root = tk.Tk()
    root.withdraw()
    w, h = root.winfo_screenwidth(), root.winfo_screenheight()
    root.destroy()
    return w, h


def _dist(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


class OneEuroFilter:
    def __init__(self, min_cutoff: float = 0.8, beta: float = 0.004, d_cutoff: float = 1.0):
        self.min_cutoff = min_cutoff  # Lower = less jitter when still (try 0.5 - 1.0)
        self.beta = beta              # Higher = less lag when moving fast
        self.d_cutoff = d_cutoff
        self._x_prev: float | None = None
        self._dx_prev: float = 0.0
        self._t_prev: float | None = None

    def _alpha(self, cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / max(dt, 1e-6))

    def filter(self, x: float, t: float) -> float:
        if self._t_prev is None or self._x_prev is None:
            self._x_prev = x
            self._t_prev = t
            return x

        dt = max(t - self._t_prev, 1e-4)
        self._t_prev = t

        dx = (x - self._x_prev) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        dx_hat = a_d * dx + (1.0 - a_d) * self._dx_prev
        self._dx_prev = dx_hat

        cutoff = self.min_cutoff + self.beta * abs(dx_hat)
        a = self._alpha(cutoff, dt)
        x_hat = a * x + (1.0 - a) * self._x_prev
        self._x_prev = x_hat
        return x_hat


class GestureMapper:
    def __init__(
        self,
        action_bus: ActionBus,
        gesture_cfg: Dict[str, Any],
        *,
        screen_size: Optional[Tuple[int, int]] = None,
    ):
        self.bus = action_bus
        self.screen_w, self.screen_h = screen_size if screen_size is not None else _get_screen_size()

        # Configurable thresholds from user_settings.json
        self.press_ratio = float(gesture_cfg.get("pinch_press_ratio", 0.25))
        self.release_ratio = float(gesture_cfg.get("pinch_release_ratio", 0.35))
        self.pre_pinch_ratio = float(gesture_cfg.get("pre_pinch_ratio", 0.45))
        self.freeze_sec = float(gesture_cfg.get("pinch_freeze_ms", 150)) / 1000.0
        self.deadzone_px = int(gesture_cfg.get("deadzone_px", 8))
        self.margin = float(gesture_cfg.get("active_margin", 0.10))

        # One Euro Filters for jitter-free cursor movement
        self._filter_x = OneEuroFilter(min_cutoff=0.8, beta=0.004)
        self._filter_y = OneEuroFilter(min_cutoff=0.8, beta=0.004)
        self._last_sent_pos: Tuple[int, int] | None = None
        self._freeze_until: float = 0.0

        # Left pinch (Click / Double Click / Drag) state
        self._left_pinched: bool = False
        self._left_pinch_start: float = 0.0
        self._dragging: bool = False
        self._drag_hold_sec: float = 0.35

        # Right pinch state
        self._right_pinched: bool = False

        # Two-finger scroll state
        self._prev_scroll_y: float | None = None

        # Live telemetry for the debug overlay
        self.debug_state: Dict[str, Any] = {
            "gesture": "IDLE",
            "left_ratio": 0.0,
            "right_ratio": 0.0,
        }

    def process_landmarks(self, landmarks) -> None:
        now = time.perf_counter()

        wrist = landmarks[0]
        thumb_tip = landmarks[4]
        index_mcp = landmarks[5]   # Index knuckle (steadier anchor than fingertip)
        index_pip = landmarks[6]
        index_tip = landmarks[8]
        middle_mcp = landmarks[9]
        middle_pip = landmarks[10]
        middle_tip = landmarks[12]
        ring_pip = landmarks[14]
        ring_tip = landmarks[16]

        # 1. Scale-Invariant Distance (normalized by palm size 0 -> 9)
        palm_size = max(_dist(wrist, middle_mcp), 1e-6)
        left_ratio = _dist(thumb_tip, index_tip) / palm_size
        right_ratio = _dist(thumb_tip, middle_tip) / palm_size

        self.debug_state["left_ratio"] = round(left_ratio, 2)
        self.debug_state["right_ratio"] = round(right_ratio, 2)

        # 2. Two-Finger Scroll (Index + Middle up, Ring curled, not pinching)
        index_up = index_tip.y < index_pip.y
        middle_up = middle_tip.y < middle_pip.y
        ring_down = ring_tip.y > ring_pip.y
        scroll_mode = (
            index_up
            and middle_up
            and ring_down
            and not self._left_pinched
            and not self._right_pinched
            and left_ratio > self.release_ratio
            and right_ratio > self.release_ratio
        )

        if scroll_mode:
            avg_y = (index_tip.y + middle_tip.y) / 2.0
            if self._prev_scroll_y is not None:
                dy = self._prev_scroll_y - avg_y
                if abs(dy) > 0.008:
                    scroll_steps = int(dy * 45)
                    if scroll_steps != 0:
                        self.bus.publish(ScrollAction(dx=0, dy=scroll_steps))
            self._prev_scroll_y = avg_y
            self.debug_state["gesture"] = "SCROLL"
            return
        else:
            self._prev_scroll_y = None

        # 3. Left Pinch with Hysteresis + Drag
        if not self._left_pinched and left_ratio < self.press_ratio:
            self._left_pinched = True
            self._left_pinch_start = now
            self._dragging = False
            self._freeze_until = now + self.freeze_sec
            self.debug_state["gesture"] = "LEFT PINCH"

        elif self._left_pinched:
            if left_ratio > self.release_ratio:
                if self._dragging:
                    self.bus.publish(MouseHoldAction(button="left", pressed=False))
                    self._dragging = False
                else:
                    self.bus.publish(ClickAction(button="left", count=1, source="gesture"))
                self._left_pinched = False
                self._freeze_until = now + self.freeze_sec
                self.debug_state["gesture"] = "MOVE"
            elif not self._dragging and (now - self._left_pinch_start) >= self._drag_hold_sec:
                self._dragging = True
                self.bus.publish(MouseHoldAction(button="left", pressed=True))
                self.debug_state["gesture"] = "DRAG"

        # 4. Right Pinch (Thumb + Middle) with Hysteresis
        if not self._right_pinched and not self._left_pinched and right_ratio < self.press_ratio:
            self._right_pinched = True
            self._freeze_until = now + self.freeze_sec
            self.bus.publish(ClickAction(button="right", count=1, source="gesture"))
            self.debug_state["gesture"] = "RIGHT CLICK"
        elif self._right_pinched and right_ratio > self.release_ratio:
            self._right_pinched = False
            self._freeze_until = now + self.freeze_sec

        # 5. Approach-Freeze: Lock cursor while fingers are closing for a click (unless dragging)
        approaching_pinch = (
            not self._dragging
            and (left_ratio < self.pre_pinch_ratio or right_ratio < self.pre_pinch_ratio)
        )
        if approaching_pinch or now < self._freeze_until:
            if not self._left_pinched and not self._right_pinched:
                self.debug_state["gesture"] = "LOCKED (PINCHING)"
            return

        # 6. Cursor Movement (Knuckle Anchor + One Euro Filter + Deadzone)
        raw_x = self._map_axis(index_mcp.x, self.screen_w)
        raw_y = self._map_axis(index_mcp.y, self.screen_h)

        smooth_x = self._filter_x.filter(raw_x, now)
        smooth_y = self._filter_y.filter(raw_y, now)
        target_x, target_y = int(smooth_x), int(smooth_y)

        if self._last_sent_pos is None or math.hypot(
            target_x - self._last_sent_pos[0],
            target_y - self._last_sent_pos[1],
        ) >= self.deadzone_px:
            self._last_sent_pos = (target_x, target_y)
            self.bus.publish(MoveAction(x=target_x, y=target_y))

        self.debug_state["gesture"] = "MOVE"

    def _map_axis(self, norm_val: float, max_px: int) -> float:
        clamped = min(max(norm_val, self.margin), 1.0 - self.margin)
        scaled = (clamped - self.margin) / (1.0 - 2.0 * self.margin)
        return scaled * max_px