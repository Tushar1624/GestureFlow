import threading
from enum import Enum
from typing import Callable, List


class AppState(Enum):
    TUTORIAL = "TUTORIAL"
    STANDBY = "STANDBY"
    ACTIVE_CONTROL = "ACTIVE_CONTROL"
    ACTIVE_DICTATION = "ACTIVE_DICTATION"


class StateManager:
    def __init__(self, initial_state: AppState = AppState.STANDBY):
        self._state = initial_state
        self._lock = threading.Lock()
        self._listeners: List[Callable[[AppState, AppState], None]] = []

    @property
    def state(self) -> AppState:
        with self._lock:
            return self._state

    def set_state(self, new_state: AppState) -> None:
        with self._lock:
            if new_state == self._state:
                return
            old_state = self._state
            self._state = new_state
            listeners_snapshot = list(self._listeners)

        for callback in listeners_snapshot:
            callback(old_state, new_state)

    def subscribe(self, callback: Callable[[AppState, AppState], None]) -> None:
        with self._lock:
            self._listeners.append(callback)