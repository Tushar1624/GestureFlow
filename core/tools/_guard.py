import functools
import threading
import time
from typing import Any, Callable, Optional

_lock = threading.Lock()
_cancellation_checker: Optional[Callable[[], bool]] = None
_cancel_event = threading.Event()


def set_tools_cancellation_checker(checker: Optional[Callable[[], bool]]) -> bool:
    """Registers an application-level cancellation checker once per lifecycle.

    Refuses to overwrite or clear an already-registered active checker, and never
    clears permanent cancellation. Returns True if registered, False otherwise.
    """
    global _cancellation_checker
    with _lock:
        if _cancel_event.is_set():
            return False
        if _cancellation_checker is not None:
            return False
        if checker is None:
            return False
        _cancellation_checker = checker
        return True


def trigger_tools_cancellation() -> None:
    """Monotonically marks tools cancelled at the module level."""
    _cancel_event.set()


def reset_tools_cancellation() -> bool:
    """Refuses to clear permanent shutdown cancellation; returns False if cancelled."""
    with _lock:
        if _cancel_event.is_set():
            return False
        checker = _cancellation_checker
    if checker is not None:
        try:
            if bool(checker()):
                return False
        except Exception:
            return False
    return True


def reset_tools_state_for_tests() -> None:
    """Test-only helper to isolate module-level cancellation state between test cases."""
    global _cancellation_checker
    with _lock:
        _cancel_event.clear()
        _cancellation_checker = None


def is_tools_cancelled() -> bool:
    """Returns True if application shutdown or cancellation has been signalled (fails closed)."""
    if _cancel_event.is_set():
        return True
    with _lock:
        checker = _cancellation_checker
    if checker is not None:
        try:
            return bool(checker())
        except Exception:
            return True
    return False


def wait_or_cancel(seconds: float, extra_checker: Optional[Callable[[], bool]] = None) -> bool:
    """Sleeps up to seconds, waking immediately if cancelled. Returns True if cancelled."""
    end = time.monotonic() + max(0.0, seconds)
    while True:
        if is_tools_cancelled() or (extra_checker is not None and extra_checker()):
            return True
        remaining = end - time.monotonic()
        if remaining <= 0:
            return False
        _cancel_event.wait(timeout=min(0.05, remaining))


def guard_tool(
    fn: Callable[..., Any],
    extra_checker: Optional[Callable[[], bool]] = None,
) -> Callable[..., Any]:
    """Wraps a tool callable for AFC while preserving signature, name, docstring, and annotations."""

    @functools.wraps(fn)
    def _guarded(*args: Any, **kwargs: Any) -> Any:
        if is_tools_cancelled() or (extra_checker is not None and extra_checker()):
            return {"status": "cancelled", "message": "Request cancelled due to application shutdown."}
        return fn(*args, **kwargs)

    return _guarded
