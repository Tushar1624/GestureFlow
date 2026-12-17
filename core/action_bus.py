from collections import deque
from dataclasses import dataclass
import threading
import time
from typing import Callable, Literal, Optional, Union


@dataclass(frozen=True)
class MoveAction:
    x: int
    y: int


@dataclass(frozen=True)
class ClickAction:
    button: Literal["left", "right"] = "left"
    count: int = 1
    source: Literal["gesture", "voice"] = "gesture"


@dataclass(frozen=True)
class MouseHoldAction:
    button: Literal["left", "right"] = "left"
    pressed: bool = True


@dataclass(frozen=True)
class ScrollAction:
    dx: int = 0
    dy: int = 0


@dataclass(frozen=True)
class KeyPressAction:
    key: str


@dataclass(frozen=True)
class TypeAction:
    text: str


@dataclass(frozen=True)
class KeyAction:
    key: Literal["backspace", "enter", "tab", "delete_word"]
    count: int = 1


Action = Union[
    MoveAction,
    ClickAction,
    MouseHoldAction,
    ScrollAction,
    KeyPressAction,
    TypeAction,
    KeyAction,
]


@dataclass(frozen=True)
class ActionPublishResult:
    """Explicit outcome returned by ActionBus.publish_detailed."""

    accepted: bool
    coalesced: bool = False
    evicted_move: bool = False
    purged_stale_press: bool = False
    failsafe_triggered: bool = False
    rejected_reason: Optional[str] = None


@dataclass(frozen=True)
class ActionBusMetrics:
    published: int
    consumed: int
    coalesced_moves: int
    evicted_moves: int
    rejected: int
    dropped_moves: int
    release_failsafes: int
    purged_stale_presses: int
    discarded_on_close: int
    queue_depth: int


class ActionBus:
    """Thread-safe, strictly bounded bus for OS automation actions with press-epoch tracking."""

    def __init__(
        self,
        maxsize: int = 200,
        *,
        on_overload: Optional[Callable[[Action, str], None]] = None,
        on_release_failsafe: Optional[Callable[[MouseHoldAction], None]] = None,
    ):
        if maxsize < 1:
            raise ValueError("ActionBus maxsize must be >= 1")

        self._maxsize = maxsize
        self._cond = threading.Condition()
        self._queue: deque[tuple[Action, int]] = deque()
        self._closed = False
        self._permanently_closed = False
        self._button_epochs: dict[str, int] = {"left": 0, "right": 0}

        self._on_overload = on_overload
        self._on_release_failsafe = on_release_failsafe

        # Metrics
        self._published = 0
        self._consumed = 0
        self._coalesced_moves = 0
        self._evicted_moves = 0
        self._rejected = 0
        self._dropped_moves = 0
        self._release_failsafes = 0
        self._purged_stale_presses = 0
        self._discarded_on_close = 0

    @property
    def maxsize(self) -> int:
        return self._maxsize

    @property
    def is_closed(self) -> bool:
        with self._cond:
            return self._closed

    def current_button_epoch(self, button: str) -> int:
        with self._cond:
            return self._button_epochs.get(button, 0)

    def is_epoch_stale(self, action: Action, epoch: int) -> bool:
        """Returns True if action is a mouse-press whose generation predates a newer release fail-safe."""
        if isinstance(action, MouseHoldAction) and action.pressed:
            with self._cond:
                return epoch < self._button_epochs.get(action.button, 0)
        return False

    def set_release_failsafe_handler(
        self,
        handler: Optional[Callable[[MouseHoldAction], None]],
    ) -> None:
        with self._cond:
            self._on_release_failsafe = handler

    def set_overload_handler(
        self,
        handler: Optional[Callable[[Action, str], None]],
    ) -> None:
        with self._cond:
            self._on_overload = handler

    def metrics(self) -> ActionBusMetrics:
        with self._cond:
            return ActionBusMetrics(
                published=self._published,
                consumed=self._consumed,
                coalesced_moves=self._coalesced_moves,
                evicted_moves=self._evicted_moves,
                rejected=self._rejected,
                dropped_moves=self._dropped_moves,
                release_failsafes=self._release_failsafes,
                purged_stale_presses=self._purged_stale_presses,
                discarded_on_close=self._discarded_on_close,
                queue_depth=len(self._queue),
            )

    def publish(self, action: Action) -> bool:
        """Publishes an action without blocking; returns True if accepted/coalesced."""
        return self.publish_detailed(action).accepted

    def publish_detailed(self, action: Action) -> ActionPublishResult:
        """Publishes an action under strict capacity bounds with explicit overload handling."""
        overload_cb: Optional[Callable[[Action, str], None]] = None
        failsafe_cb: Optional[Callable[[MouseHoldAction], None]] = None
        overload_reason: Optional[str] = None
        trigger_failsafe = False
        result: Optional[ActionPublishResult] = None

        with self._cond:
            epoch = (
                self._button_epochs.get(action.button, 0)
                if isinstance(action, MouseHoldAction)
                else 0
            )
            if self._closed:
                self._rejected += 1
                overload_reason = "bus_closed"
                overload_cb = self._on_overload
                result = ActionPublishResult(accepted=False, rejected_reason=overload_reason)
            elif isinstance(action, MoveAction):
                # Coalesce consecutive MoveActions at the tail to preserve ordering.
                if self._queue and isinstance(self._queue[-1][0], MoveAction):
                    self._queue[-1] = (action, 0)
                    self._coalesced_moves += 1
                    self._published += 1
                    self._cond.notify()
                    result = ActionPublishResult(accepted=True, coalesced=True)
                elif len(self._queue) < self._maxsize:
                    self._queue.append((action, 0))
                    self._published += 1
                    self._cond.notify()
                    result = ActionPublishResult(accepted=True)
                else:
                    self._rejected += 1
                    self._dropped_moves += 1
                    overload_reason = "queue_full_move_dropped"
                    overload_cb = self._on_overload
                    result = ActionPublishResult(accepted=False, rejected_reason=overload_reason)
            else:
                is_release = isinstance(action, MouseHoldAction) and not action.pressed
                if len(self._queue) < self._maxsize:
                    self._queue.append((action, epoch))
                    self._published += 1
                    self._cond.notify()
                    result = ActionPublishResult(accepted=True)
                else:
                    # Queue is full. Prefer evicting a trailing MoveAction (nothing follows it).
                    evicted_move = False
                    if self._queue and isinstance(self._queue[-1][0], MoveAction):
                        self._queue.pop()
                        self._evicted_moves += 1
                        evicted_move = True

                    if len(self._queue) < self._maxsize:
                        self._queue.append((action, epoch))
                        self._published += 1
                        self._cond.notify()
                        result = ActionPublishResult(accepted=True, evicted_move=evicted_move)
                    elif is_release:
                        # Advance button generation epoch BEFORE releasing lock so any already-popped
                        # stale press for this button is rejected at execution time (F09).
                        self._button_epochs[action.button] = self._button_epochs.get(action.button, 0) + 1
                        new_epoch = self._button_epochs[action.button]
                        purged = self._purge_pending_presses_locked(action.button)
                        trigger_failsafe = True
                        self._release_failsafes += 1
                        failsafe_cb = self._on_release_failsafe
                        overload_cb = self._on_overload

                        if len(self._queue) < self._maxsize:
                            self._queue.append((action, new_epoch))
                            self._published += 1
                            self._cond.notify()
                            result = ActionPublishResult(
                                accepted=True,
                                purged_stale_press=purged > 0,
                                failsafe_triggered=True,
                            )
                        else:
                            self._rejected += 1
                            overload_reason = "queue_full_release_failsafe"
                            result = ActionPublishResult(
                                accepted=False,
                                purged_stale_press=purged > 0,
                                failsafe_triggered=True,
                                rejected_reason=overload_reason,
                            )
                    else:
                        # Never silently discard queued critical actions.
                        self._rejected += 1
                        overload_reason = "queue_full_critical_rejected"
                        overload_cb = self._on_overload
                        result = ActionPublishResult(accepted=False, rejected_reason=overload_reason)

        if trigger_failsafe and failsafe_cb is not None and isinstance(action, MouseHoldAction):
            try:
                failsafe_cb(action)
            except Exception:
                pass

        if overload_reason is not None and overload_cb is not None:
            try:
                overload_cb(action, overload_reason)
            except Exception:
                pass

        assert result is not None
        return result

    def _purge_pending_presses_locked(self, button: str) -> int:
        kept: deque[tuple[Action, int]] = deque()
        purged = 0
        for item, ep in self._queue:
            if isinstance(item, MouseHoldAction) and item.pressed and item.button == button:
                purged += 1
            else:
                kept.append((item, ep))
        if purged:
            self._queue = kept
            self._purged_stale_presses += purged
        return purged

    def consume(self, timeout: float = 0.1) -> Optional[Action]:
        """Consumes the next queued action, blocking up to timeout unless closed."""
        action, _ = self.consume_with_epoch(timeout=timeout)
        return action

    def consume_with_epoch(self, timeout: float = 0.1) -> tuple[Optional[Action], int]:
        """Consumes the next queued action along with its publish-time generation epoch."""
        with self._cond:
            if not self._queue and not self._closed:
                end_time = time.monotonic() + max(0.0, timeout)
                while not self._queue and not self._closed:
                    remaining = end_time - time.monotonic()
                    if remaining <= 0:
                        return None, 0
                    self._cond.wait(timeout=remaining)

            if not self._queue:
                return None, 0

            action, epoch = self._queue.popleft()
            self._consumed += 1
            return action, epoch

    def clear_pending(self, *, preserve_releases: bool = False) -> int:
        """Clears queued actions; optionally keeps pending MouseHoldAction(pressed=False)."""
        with self._cond:
            if preserve_releases:
                releases = deque(
                    (item, ep)
                    for item, ep in self._queue
                    if isinstance(item, MouseHoldAction) and not item.pressed
                )
                removed = len(self._queue) - len(releases)
                self._queue = releases
                return removed
            removed = len(self._queue)
            self._queue.clear()
            return removed

    def close(self, *, clear_pending: bool = True, permanent: bool = False) -> int:
        """Closes the bus immediately, rejecting new publishes and waking consumers."""
        with self._cond:
            self._closed = True
            if permanent:
                self._permanently_closed = True
            for btn in self._button_epochs:
                self._button_epochs[btn] += 1
            discarded = 0
            if clear_pending:
                discarded = len(self._queue)
                self._discarded_on_close += discarded
                self._queue.clear()
            self._cond.notify_all()
            return discarded

    def reopen(self) -> bool:
        """Reopens a non-permanently closed bus; returns False if permanently shut down."""
        with self._cond:
            if self._permanently_closed:
                return False
            self._closed = False
            self._cond.notify_all()
            return True
