from dataclasses import dataclass, field
import time
from typing import Optional

from core.state_manager import AppState


@dataclass(frozen=True, kw_only=True)
class AppEvent:
    """Base class for lightweight typed application lifecycle and state events."""

    timestamp: float = field(default_factory=time.monotonic)

    @property
    def coalesce_key(self) -> Optional[str]:
        """Optional key for replaceable events; None means critical/non-coalescible."""
        return None


@dataclass(frozen=True, kw_only=True)
class AppStartupEvent(AppEvent):
    mode: str = "normal"


@dataclass(frozen=True, kw_only=True)
class AppShutdownEvent(AppEvent):
    reason: str = "normal"


@dataclass(frozen=True, kw_only=True)
class StateChangedEvent(AppEvent):
    old_state: AppState
    new_state: AppState


@dataclass(frozen=True, kw_only=True)
class ServiceStartedEvent(AppEvent):
    service_name: str


@dataclass(frozen=True, kw_only=True)
class ServiceStoppedEvent(AppEvent):
    service_name: str
    clean: bool = True


@dataclass(frozen=True, kw_only=True)
class ServiceErrorEvent(AppEvent):
    service_name: str
    error_type: str
    message: str


@dataclass(frozen=True, kw_only=True)
class EmergencyStopEvent(AppEvent):
    source: str = "hotkey"


@dataclass(frozen=True, kw_only=True)
class MicStateChangedEvent(AppEvent):
    state: str

    @property
    def coalesce_key(self) -> Optional[str]:
        return "mic_state"


@dataclass(frozen=True, kw_only=True)
class QueueOverloadEvent(AppEvent):
    queue_name: str
    policy: str
    dropped_count: int

    @property
    def coalesce_key(self) -> Optional[str]:
        return f"queue_overload:{self.queue_name}"
