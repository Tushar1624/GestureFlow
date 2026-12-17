from collections import deque
from dataclasses import dataclass
import threading
import time
from typing import Callable, Optional, Type, TypeVar

from core.events import AppEvent

E = TypeVar("E", bound=AppEvent)


@dataclass(frozen=True)
class EventPublishResult:
    """Explicit admission outcome for EventBus.publish_detailed."""

    accepted: bool
    coalesced: bool = False
    evicted_coalescible: bool = False
    rejected_reason: Optional[str] = None


@dataclass(frozen=True)
class EventBusMetrics:
    published: int
    delivered: int
    coalesced: int
    evicted_coalescible: int
    rejected: int
    listener_errors: int
    queue_depth: int


class EventBus:
    """Bounded, thread-safe publish-subscribe bus for typed application events."""

    def __init__(
        self,
        maxsize: int = 256,
        *,
        async_dispatch: bool = True,
        on_overload: Optional[Callable[[AppEvent, str], None]] = None,
        on_listener_error: Optional[Callable[[AppEvent, Exception], None]] = None,
    ):
        if maxsize < 1:
            raise ValueError("EventBus maxsize must be >= 1")

        self._maxsize = maxsize
        self._async_dispatch = async_dispatch
        self._on_overload = on_overload
        self._on_listener_error = on_listener_error

        self._cond = threading.Condition()
        self._queue: deque[AppEvent] = deque()
        self._subscribers: dict[type[AppEvent], list[Callable[[AppEvent], None]]] = {}

        self._started = False
        self._closing = False
        self._closed = False
        self._drain_on_stop = True
        self._dispatching = False
        self._dispatcher_ident: Optional[int] = None
        self._worker_thread: Optional[threading.Thread] = None

        # Metrics
        self._published = 0
        self._delivered = 0
        self._coalesced = 0
        self._evicted_coalescible = 0
        self._rejected = 0
        self._listener_errors = 0

    @property
    def maxsize(self) -> int:
        return self._maxsize

    def metrics(self) -> EventBusMetrics:
        with self._cond:
            return EventBusMetrics(
                published=self._published,
                delivered=self._delivered,
                coalesced=self._coalesced,
                evicted_coalescible=self._evicted_coalescible,
                rejected=self._rejected,
                listener_errors=self._listener_errors,
                queue_depth=len(self._queue),
            )

    def start(self) -> None:
        if not self._async_dispatch:
            with self._cond:
                self._started = True
                self._closing = False
                self._closed = False
                self._drain_on_stop = True
            return

        with self._cond:
            if self._worker_thread is not None and self._worker_thread.is_alive():
                return
            self._closing = False
            self._closed = False
            self._drain_on_stop = True
            self._started = True
            self._worker_thread = threading.Thread(
                target=self._dispatch_loop,
                name="EventBusDispatcher",
                daemon=True,
            )
            self._worker_thread.start()

    def stop(self, timeout: float = 2.0, drain: bool = True) -> bool:
        """Stops the EventBus dispatcher cleanly within bounded timeout."""
        worker: Optional[threading.Thread]
        with self._cond:
            if self._closed:
                return not self._queue and not self._dispatching
            self._closing = True
            self._drain_on_stop = drain
            if not drain:
                self._queue.clear()
            self._cond.notify_all()
            worker = self._worker_thread

        if not self._async_dispatch or worker is None:
            with self._cond:
                if not drain:
                    self._queue.clear()
                self._closed = True
                self._started = False
                self._cond.notify_all()
                return not self._queue and not self._dispatching

        if threading.current_thread() is worker:
            # Never self-join from the dispatcher thread; loop exits after current item.
            return False if (drain and bool(self._queue)) else True

        worker.join(timeout=max(0.0, timeout))
        alive = worker.is_alive()
        with self._cond:
            if not alive:
                self._closed = True
                self._started = False
                self._worker_thread = None
                self._cond.notify_all()
            drained_ok = (not drain) or (not self._queue and not self._dispatching)
        return (not alive) and drained_ok

    def subscribe(
        self,
        event_type: Type[E],
        handler: Callable[[E], None],
    ) -> Callable[[], bool]:
        """Subscribes handler to event_type (or AppEvent base) and returns an unsubscribe callable."""
        with self._cond:
            handlers = self._subscribers.setdefault(event_type, [])
            if handler not in handlers:
                handlers.append(handler)  # type: ignore[arg-type]

        def _unsubscribe() -> bool:
            return self.unsubscribe(event_type, handler)

        return _unsubscribe

    def unsubscribe(
        self,
        event_type: Type[E],
        handler: Callable[[E], None],
    ) -> bool:
        with self._cond:
            handlers = self._subscribers.get(event_type)
            if not handlers:
                return False
            try:
                handlers.remove(handler)  # type: ignore[arg-type]
            except ValueError:
                return False
            if not handlers:
                self._subscribers.pop(event_type, None)
            return True

    def publish(self, event: AppEvent) -> bool:
        return self.publish_detailed(event).accepted

    def publish_detailed(self, event: AppEvent) -> EventPublishResult:
        """Publishes event with bounded capacity and explicit saturation semantics."""
        overload_cb: Optional[Callable[[AppEvent, str], None]] = None
        overload_reason: Optional[str] = None
        should_drain_sync = False

        with self._cond:
            if self._closing or self._closed:
                self._rejected += 1
                return EventPublishResult(accepted=False, rejected_reason="bus_closed")

            key = event.coalesce_key
            if key is not None:
                for idx, existing in enumerate(self._queue):
                    if existing.coalesce_key == key:
                        self._queue[idx] = event
                        self._coalesced += 1
                        self._published += 1
                        self._cond.notify_all()
                        if not self._async_dispatch and not self._dispatching:
                            self._dispatching = True
                            self._dispatcher_ident = threading.get_ident()
                            should_drain_sync = True
                        if not should_drain_sync:
                            return EventPublishResult(accepted=True, coalesced=True)
                        break
                else:
                    key_replaced = False
                key_replaced = should_drain_sync or (
                    any(item is event for item in self._queue)
                )
                if key_replaced and not should_drain_sync:
                    return EventPublishResult(accepted=True, coalesced=True)
            else:
                key_replaced = False

            evicted = False
            if not key_replaced:
                if len(self._queue) >= self._maxsize:
                    if key is None:
                        evict_idx = next(
                            (i for i, item in enumerate(self._queue) if item.coalesce_key is not None),
                            None,
                        )
                        if evict_idx is not None:
                            del self._queue[evict_idx]
                            self._evicted_coalescible += 1
                            evicted = True
                        else:
                            self._rejected += 1
                            overload_reason = "queue_full_critical_saturated"
                            overload_cb = self._on_overload
                    else:
                        self._rejected += 1
                        overload_reason = "queue_full_coalescible_rejected"
                        overload_cb = self._on_overload

                if overload_reason is None:
                    self._queue.append(event)
                    self._published += 1
                    if not self._async_dispatch and not self._dispatching:
                        self._dispatching = True
                        self._dispatcher_ident = threading.get_ident()
                        should_drain_sync = True
                    self._cond.notify_all()
                    if not should_drain_sync:
                        return EventPublishResult(accepted=True, evicted_coalescible=evicted)

        if overload_reason is not None:
            if overload_cb is not None:
                try:
                    overload_cb(event, overload_reason)
                except Exception:
                    pass
            return EventPublishResult(accepted=False, rejected_reason=overload_reason)

        # Synchronous/inline FIFO drain (single owner per dispatch cycle; never nested).
        try:
            self._drain_sync()
        finally:
            with self._cond:
                self._dispatching = False
                self._dispatcher_ident = None
                self._cond.notify_all()
        return EventPublishResult(accepted=True, coalesced=key_replaced, evicted_coalescible=evicted)

    def flush(self, timeout: float = 2.0) -> bool:
        """Waits until queued events are dispatched.

        Returns False if called reentrantly from inside a subscriber callback
        (preserving strict FIFO subscriber delivery order without deadlock or nested dispatch),
        or if the bus cannot drain within timeout.
        """
        if not self._async_dispatch:
            with self._cond:
                if self._dispatching and self._dispatcher_ident == threading.get_ident():
                    return False

                end_time = time.monotonic() + max(0.0, timeout)
                while self._dispatching:
                    remaining = end_time - time.monotonic()
                    if remaining <= 0:
                        return False
                    self._cond.wait(timeout=remaining)

                if not self._queue:
                    return True
                self._dispatching = True
                self._dispatcher_ident = threading.get_ident()

            try:
                self._drain_sync()
            finally:
                with self._cond:
                    self._dispatching = False
                    self._dispatcher_ident = None
                    self._cond.notify_all()
            return True

        with self._cond:
            if threading.current_thread() is self._worker_thread:
                # Never drain later events inline before remaining subscribers finish current event.
                return False

            end_time = time.monotonic() + max(0.0, timeout)
            while self._queue or self._dispatching:
                if self._closed or self._worker_thread is None or not self._worker_thread.is_alive():
                    return not self._queue and not self._dispatching
                remaining = end_time - time.monotonic()
                if remaining <= 0:
                    return False
                self._cond.wait(timeout=remaining)
            return True

    def _drain_sync(self) -> None:
        while True:
            with self._cond:
                if not self._queue or (self._closing and not self._drain_on_stop):
                    break
                ev = self._queue.popleft()
                handlers = self._matching_handlers_locked(ev)
            self._invoke_handlers(ev, handlers)

    def _dispatch_loop(self) -> None:
        while True:
            with self._cond:
                while not self._queue and not self._closing and not self._closed:
                    self._cond.wait()

                if (self._closing or self._closed) and (not self._queue or not self._drain_on_stop):
                    self._dispatching = False
                    self._dispatcher_ident = None
                    self._cond.notify_all()
                    break

                ev = self._queue.popleft()
                self._dispatching = True
                self._dispatcher_ident = threading.get_ident()
                handlers = self._matching_handlers_locked(ev)

            try:
                self._invoke_handlers(ev, handlers)
            finally:
                with self._cond:
                    self._dispatching = False
                    self._dispatcher_ident = None
                    self._cond.notify_all()

    def _matching_handlers_locked(self, event: AppEvent) -> list[Callable[[AppEvent], None]]:
        matched: list[Callable[[AppEvent], None]] = []
        for cls in type(event).__mro__:
            if issubclass(cls, AppEvent):
                for handler in self._subscribers.get(cls, ()):
                    if handler not in matched:
                        matched.append(handler)
        return matched

    def _invoke_handlers(
        self,
        event: AppEvent,
        handlers: list[Callable[[AppEvent], None]],
    ) -> None:
        for handler in handlers:
            try:
                handler(event)
            except Exception as exc:
                with self._cond:
                    self._listener_errors += 1
                    err_cb = self._on_listener_error
                if err_cb is not None:
                    try:
                        err_cb(event, exc)
                    except Exception:
                        pass
        with self._cond:
            self._delivered += 1
