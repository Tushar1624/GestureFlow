from collections import deque
from dataclasses import dataclass
from enum import Enum
import threading
import time
from typing import TYPE_CHECKING, Callable, List, Optional

if TYPE_CHECKING:
    from core.event_bus import EventBus


class AppState(Enum):
    TUTORIAL = "TUTORIAL"
    STANDBY = "STANDBY"
    ACTIVE_CONTROL = "ACTIVE_CONTROL"
    ACTIVE_DICTATION = "ACTIVE_DICTATION"


@dataclass(frozen=True)
class StateMetrics:
    transitions: int
    rejected_transitions: int
    listener_errors: int
    pending_notifications: int


class StateManager:
    """Authoritative, thread-safe application state with ordered, lossless, lock-free notifications."""

    def __init__(
        self,
        initial_state: AppState = AppState.STANDBY,
        *,
        event_bus: Optional["EventBus"] = None,
        max_pending_transitions: int = 128,
        max_drain_iterations: int = 1000,
        on_listener_error: Optional[Callable[[Exception], None]] = None,
        on_transition_rejected: Optional[Callable[[AppState, AppState, str], None]] = None,
    ):
        if max_pending_transitions < 1:
            raise ValueError("max_pending_transitions must be >= 1")
        if max_drain_iterations < 1:
            raise ValueError("max_drain_iterations must be >= 1")

        self._state = initial_state
        self._state_lock = threading.Lock()
        self._listeners: List[Callable[[AppState, AppState], None]] = []
        self._pending: deque[tuple[AppState, AppState]] = deque()
        self._draining = False
        self._drain_thread_ident: Optional[int] = None
        self._current_drain_count = 0
        self._idle_cond = threading.Condition(self._state_lock)

        self._event_bus = event_bus
        self._max_pending_transitions = max_pending_transitions
        self._max_drain_iterations = max_drain_iterations
        self._on_listener_error = on_listener_error
        self._on_transition_rejected = on_transition_rejected

        self._transitions = 0
        self._rejected_transitions = 0
        self._listener_errors = 0

    @property
    def state(self) -> AppState:
        with self._state_lock:
            return self._state

    def set_event_bus(self, event_bus: Optional["EventBus"]) -> None:
        with self._state_lock:
            self._event_bus = event_bus

    def metrics(self) -> StateMetrics:
        with self._state_lock:
            return StateMetrics(
                transitions=self._transitions,
                rejected_transitions=self._rejected_transitions,
                listener_errors=self._listener_errors,
                pending_notifications=len(self._pending),
            )

    def subscribe(self, callback: Callable[[AppState, AppState], None]) -> Callable[[], bool]:
        with self._state_lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

        def _unsubscribe() -> bool:
            return self.unsubscribe(callback)

        return _unsubscribe

    def unsubscribe(self, callback: Callable[[AppState, AppState], None]) -> bool:
        with self._state_lock:
            try:
                self._listeners.remove(callback)
                return True
            except ValueError:
                return False

    def transition_if(self, expected_state: AppState, new_state: AppState) -> bool:
        """Atomically transitions to new_state only if current state == expected_state."""
        return self._commit_and_notify(new_state, expected_state=expected_state)

    def set_state(self, new_state: AppState) -> bool:
        """Transitions state if changed and admission capacity allows; returns True if committed."""
        return self._commit_and_notify(new_state, expected_state=None)

    def wait_idle(self, timeout: float = 2.0) -> bool:
        """Waits until all committed transition notifications have finished draining."""
        end_time = time.monotonic() + max(0.0, timeout)
        with self._state_lock:
            while self._draining or self._pending:
                remaining = end_time - time.monotonic()
                if remaining <= 0:
                    return False
                self._idle_cond.wait(timeout=remaining)
            return True

    def _commit_and_notify(
        self,
        new_state: AppState,
        *,
        expected_state: Optional[AppState],
    ) -> bool:
        is_owner = False
        rejected_reason: Optional[str] = None
        current_for_reject = self._state
        reject_cb: Optional[Callable[[AppState, AppState, str], None]] = None

        with self._state_lock:
            if expected_state is not None and self._state != expected_state:
                return False
            if new_state == self._state:
                return False

            # Reject before committing if notification capacity or reentrant drain cap is exhausted
            # so committed state and delivered observer notifications never diverge.
            if len(self._pending) >= self._max_pending_transitions:
                self._rejected_transitions += 1
                rejected_reason = "pending_notification_capacity_exhausted"
                current_for_reject = self._state
                reject_cb = self._on_transition_rejected
            elif (
                self._draining
                and self._drain_thread_ident == threading.get_ident()
                and self._current_drain_count >= self._max_drain_iterations
            ):
                self._rejected_transitions += 1
                rejected_reason = "reentrant_drain_limit_reached"
                current_for_reject = self._state
                reject_cb = self._on_transition_rejected
            else:
                old_state = self._state
                self._state = new_state
                self._transitions += 1
                self._pending.append((old_state, new_state))

                if not self._draining:
                    self._draining = True
                    self._drain_thread_ident = threading.get_ident()
                    self._current_drain_count = 0
                    is_owner = True

        if rejected_reason is not None:
            if reject_cb is not None:
                try:
                    reject_cb(current_for_reject, new_state, rejected_reason)
                except Exception:
                    pass
            return False

        if not is_owner:
            return True

        self._drain_notifications()
        return True

    def _drain_notifications(self) -> None:
        from core.events import StateChangedEvent

        try:
            while True:
                with self._state_lock:
                    if not self._pending:
                        self._draining = False
                        self._drain_thread_ident = None
                        self._current_drain_count = 0
                        self._idle_cond.notify_all()
                        return
                    old_state, new_state = self._pending.popleft()
                    self._current_drain_count += 1
                    listeners_snapshot = list(self._listeners)
                    bus = self._event_bus

                if bus is not None:
                    try:
                        bus.publish(StateChangedEvent(old_state=old_state, new_state=new_state))
                    except Exception as exc:
                        self._record_listener_error(exc)

                for callback in listeners_snapshot:
                    try:
                        callback(old_state, new_state)
                    except Exception as exc:
                        self._record_listener_error(exc)
        finally:
            with self._state_lock:
                if self._draining:
                    self._draining = False
                    self._drain_thread_ident = None
                    self._current_drain_count = 0
                    self._idle_cond.notify_all()

    def _record_listener_error(self, exc: Exception) -> None:
        with self._state_lock:
            self._listener_errors += 1
            err_cb = self._on_listener_error
        if err_cb is not None:
            try:
                err_cb(exc)
            except Exception:
                pass
