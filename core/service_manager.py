from dataclasses import dataclass, field
import threading
import time
from typing import Any, Callable, Optional

from core.action_bus import ActionBus
from core.event_bus import EventBus
from core.events import (
    AppShutdownEvent,
    AppStartupEvent,
    EmergencyStopEvent,
    ServiceErrorEvent,
    ServiceStartedEvent,
    ServiceStoppedEvent,
)
from core.tools import trigger_tools_cancellation


@dataclass
class ManagedService:
    name: str
    instance: Any
    start_fn: Optional[Callable[[], Any]] = None
    stop_fn: Optional[Callable[[float], Any]] = None
    async_init: bool = False
    stop_timeout_sec: float = 2.0


@dataclass(frozen=True)
class ShutdownReport:
    clean: bool
    reason: str
    stopped_services: list[str] = field(default_factory=list)
    timed_out_services: list[str] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)


class ServiceManager:
    """Coordinates single-lifecycle service startup, rollback, idempotent shutdown, and emergency stop."""

    def __init__(
        self,
        *,
        event_bus: Optional[EventBus] = None,
        action_bus: Optional[ActionBus] = None,
        on_emergency_shutdown: Optional[Callable[[], None]] = None,
        total_shutdown_budget_sec: float = 6.0,
    ):
        self._event_bus = event_bus
        self._action_bus = action_bus
        self._on_emergency_shutdown = on_emergency_shutdown
        self._total_shutdown_budget_sec = max(0.5, float(total_shutdown_budget_sec))

        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)

        self._services: list[ManagedService] = []
        self._started_services: list[ManagedService] = []
        self._starting_service: Optional[ManagedService] = None

        self._started_once = False
        self._starting = False
        self._shutting_down = False
        self._shutdown_done = False
        self._shutdown_snapshot_taken = False
        self._pending_late_startup = False
        self._pending_late_service_name: Optional[str] = None
        self._late_cleanup_in_progress = False
        self._late_stopped_services: list[str] = []
        self._late_timed_out_services: list[str] = []
        self._late_errors: list[tuple[str, str]] = []
        self._estop_dispatched = False
        self._estop_event_published = False
        self._estop_hud_notified = False
        self._cancel_requested = threading.Event()
        self._emergency_stopped = threading.Event()
        self._last_report: Optional[ShutdownReport] = None
        self._estop_thread: Optional[threading.Thread] = None

    @property
    def is_shutting_down(self) -> bool:
        return self._cancel_requested.is_set()

    @property
    def is_emergency_stopped(self) -> bool:
        return self._emergency_stopped.is_set()

    @property
    def has_pending_cleanup(self) -> bool:
        with self._lock:
            return self._starting or self._pending_late_startup or self._late_cleanup_in_progress

    @property
    def last_shutdown_report(self) -> Optional[ShutdownReport]:
        """Returns the latest ShutdownReport snapshot (updated once any late startup cleanup finishes)."""
        with self._lock:
            return self._last_report

    def wait_for_late_cleanup(self, timeout: float = 2.0) -> Optional[ShutdownReport]:
        """Waits up to timeout for late-finishing startup cleanup to settle and returns latest report."""
        deadline = time.monotonic() + max(0.0, float(timeout))
        with self._lock:
            while self._starting or self._pending_late_startup or self._late_cleanup_in_progress:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._cond.wait(timeout=remaining)
            return self._last_report

    def register(
        self,
        name: str,
        instance: Any,
        *,
        start_fn: Optional[Callable[[], Any]] = None,
        stop_fn: Optional[Callable[[float], Any]] = None,
        async_init: bool = False,
        stop_timeout_sec: float = 2.0,
    ) -> None:
        with self._lock:
            if any(s.name == name for s in self._services):
                raise ValueError(f"Service '{name}' is already registered")
            self._services.append(
                ManagedService(
                    name=name,
                    instance=instance,
                    start_fn=start_fn,
                    stop_fn=stop_fn,
                    async_init=async_init,
                    stop_timeout_sec=stop_timeout_sec,
                )
            )

    def start_all(self, mode: str = "normal") -> bool:
        """Starts registered services once per lifecycle, rolling back on error or cancellation."""
        with self._lock:
            if (
                self._started_once
                or self._cancel_requested.is_set()
                or self._emergency_stopped.is_set()
                or self._shutting_down
                or self._shutdown_done
            ):
                return False
            self._started_once = True
            self._starting = True
            services_snapshot = list(self._services)

        if self._event_bus is not None:
            self._event_bus.start()
            self._publish_event(AppStartupEvent(mode=mode))

        rollback_reason: Optional[str] = None
        pending_late_svc: Optional[ManagedService] = None
        try:
            for svc in services_snapshot:
                with self._lock:
                    if (
                        self._cancel_requested.is_set()
                        or self._shutting_down
                        or self._shutdown_done
                        or self._shutdown_snapshot_taken
                    ):
                        rollback_reason = "startup_cancelled"
                        return False
                    self._starting_service = svc

                try:
                    self._invoke_start(svc)
                except Exception as exc:
                    self._publish_event(
                        ServiceErrorEvent(
                            service_name=svc.name,
                            error_type=type(exc).__name__,
                            message="startup_failed",
                        )
                    )
                    with self._lock:
                        self._starting_service = None
                        self._starting = False
                        take_late_ownership = self._shutdown_snapshot_taken or self._shutting_down
                        if take_late_ownership:
                            self._pending_late_startup = False
                            self._pending_late_service_name = svc.name
                            self._late_cleanup_in_progress = True
                        self._cond.notify_all()

                    if take_late_ownership:
                        self._perform_late_service_cleanup(svc)
                    else:
                        self._cleanup_failed_service(svc)
                        self._rollback_started(reason="startup_failure")
                    raise

                with self._lock:
                    self._starting_service = None
                    cancelled_during = (
                        self._cancel_requested.is_set()
                        or self._shutting_down
                        or self._shutdown_done
                        or self._shutdown_snapshot_taken
                    )
                    if self._shutdown_snapshot_taken:
                        # Shutdown already captured to_stop without svc; this thread owns cleaning svc once.
                        pending_late_svc = svc
                        self._pending_late_startup = False
                        self._pending_late_service_name = svc.name
                        self._late_cleanup_in_progress = True
                        rollback_reason = None
                    elif cancelled_during:
                        self._started_services.append(svc)
                        rollback_reason = "startup_cancelled"
                    else:
                        self._started_services.append(svc)

                if pending_late_svc is not None:
                    return False

                if cancelled_during:
                    return False

                if not svc.async_init:
                    self._publish_event(ServiceStartedEvent(service_name=svc.name))

            return True
        finally:
            if pending_late_svc is not None:
                with self._lock:
                    self._starting = False
                    self._starting_service = None
                    self._cond.notify_all()
                self._perform_late_service_cleanup(pending_late_svc)
            else:
                with self._lock:
                    self._starting = False
                    self._starting_service = None
                    if self._shutdown_snapshot_taken and self._pending_late_startup:
                        # Startup exited between services with no newly started service left to stop.
                        self._pending_late_startup = False
                        self._pending_late_service_name = None
                        self._refresh_report_after_late_cleanup_locked()
                    self._cond.notify_all()
                if rollback_reason is not None:
                    self._rollback_started(reason=rollback_reason)

    def _invoke_start(self, svc: ManagedService) -> None:
        if svc.start_fn is not None:
            svc.start_fn()
        elif hasattr(svc.instance, "start"):
            svc.instance.start()

    def _cleanup_failed_service(self, svc: ManagedService) -> None:
        try:
            self._invoke_stop(svc, min(svc.stop_timeout_sec, 1.5))
        except Exception:
            pass

    def _rollback_started(self, reason: str) -> ShutdownReport:
        return self.shutdown(reason=reason)

    def _perform_late_service_cleanup(self, svc: ManagedService) -> None:
        """Stops a late-finishing service outside _lock and updates post-shutdown cleanup status."""
        timeout = min(svc.stop_timeout_sec, 1.5)
        clean_stop = True
        timed_out = False
        errs: list[tuple[str, str]] = []
        try:
            res = self._invoke_stop(svc, timeout)
            if res is False or getattr(svc.instance, "worker_timed_out", False):
                clean_stop = False
                timed_out = True
            cleanup_errs = getattr(svc.instance, "last_cleanup_errors", None)
            if cleanup_errs:
                for err_msg in cleanup_errs:
                    if err_msg != "worker_join_timeout":
                        errs.append((svc.name, str(err_msg)))
                        clean_stop = False
        except Exception as exc:
            clean_stop = False
            errs.append((svc.name, f"{type(exc).__name__}: {exc}"))

        with self._lock:
            self._late_cleanup_in_progress = False
            self._pending_late_startup = False
            self._pending_late_service_name = None
            if clean_stop:
                if svc.name not in self._late_stopped_services:
                    self._late_stopped_services.append(svc.name)
            else:
                if timed_out and svc.name not in self._late_timed_out_services:
                    self._late_timed_out_services.append(svc.name)
                self._late_errors.extend(errs)
            self._refresh_report_after_late_cleanup_locked()
            self._cond.notify_all()

    def _refresh_report_after_late_cleanup_locked(self) -> None:
        """Creates an updated ShutdownReport snapshot in _last_report; earlier returned instances stay immutable."""
        if self._last_report is None:
            return
        stopped = list(self._last_report.stopped_services)
        for name in self._late_stopped_services:
            if name not in stopped:
                stopped.append(name)

        cleared = set(self._late_stopped_services)
        if not self._starting and not self._pending_late_startup and not self._late_cleanup_in_progress:
            cleared.add("startup_worker")
        timed_out = [name for name in self._last_report.timed_out_services if name not in cleared]
        for name in self._late_timed_out_services:
            if name not in timed_out:
                timed_out.append(name)

        errs = list(self._last_report.errors)
        for item in self._late_errors:
            if item not in errs:
                errs.append(item)

        still_pending = self._starting or self._pending_late_startup or self._late_cleanup_in_progress
        if still_pending:
            pending_name = self._pending_late_service_name or (
                self._starting_service.name if self._starting_service is not None else "startup_worker"
            )
            if pending_name not in timed_out:
                timed_out.append(pending_name)

        reason = "emergency_stop" if self._emergency_stopped.is_set() else self._last_report.reason
        self._last_report = ShutdownReport(
            clean=(not timed_out and not errs and not still_pending),
            reason=reason,
            stopped_services=stopped,
            timed_out_services=timed_out,
            errors=errs,
        )

    def _apply_authoritative_cancellation(self, source: Optional[str] = None) -> None:
        """Applies fast, synchronous cancellation independent of EventBus/HUD."""
        self._cancel_requested.set()
        trigger_tools_cancellation()

        if self._action_bus is not None:
            self._action_bus.close(clear_pending=True, permanent=True)

        confirm_gate = self._find_service("confirm_gate")
        if confirm_gate is not None and hasattr(confirm_gate.instance, "cancel"):
            try:
                confirm_gate.instance.cancel()
            except Exception:
                pass

        agent_svc = self._find_service("agent")
        if agent_svc is not None and hasattr(agent_svc.instance, "cancel"):
            try:
                agent_svc.instance.cancel()
            except Exception:
                pass

        voice_router = self._find_service("voice_router")
        if voice_router is not None and hasattr(voice_router.instance, "stop"):
            try:
                voice_router.instance.stop(timeout=0.0)
            except Exception:
                pass

        if source is not None:
            controller = self._find_service("controller")
            if controller is not None and hasattr(controller.instance, "trigger_emergency_stop"):
                try:
                    controller.instance.trigger_emergency_stop(source=source, notify_callback=False)
                except Exception:
                    pass

    def _activate_emergency_stop(self, source: str) -> tuple[bool, bool]:
        """Atomically marks emergency stop and returns (should_publish_event, should_notify_hud)."""
        with self._lock:
            self._emergency_stopped.set()
            self._cancel_requested.set()
            should_publish = not self._estop_event_published
            self._estop_event_published = True
            should_notify_hud = not self._estop_hud_notified
            self._estop_hud_notified = True
        return should_publish, should_notify_hud

    def request_emergency_stop_from_hotkey(self, source: str = "hotkey") -> None:
        """Initiates authoritative emergency stop safely from the hotkey thread without self-joining."""
        should_publish, should_notify_hud = self._activate_emergency_stop(source)
        self._apply_authoritative_cancellation(source=source)

        if should_publish:
            self._publish_event(EmergencyStopEvent(source=source))

        if should_notify_hud and self._on_emergency_shutdown is not None:
            try:
                self._on_emergency_shutdown()
            except Exception:
                pass

        with self._lock:
            if self._estop_dispatched or self._shutdown_done:
                return
            self._estop_dispatched = True
            t = threading.Thread(
                target=self.shutdown,
                kwargs={"reason": "emergency_stop"},
                name="ServiceManagerEmergencyShutdown",
                daemon=True,
            )
            self._estop_thread = t
        t.start()

    def emergency_stop(self, source: str = "hotkey") -> ShutdownReport:
        """Immediately halts automation and performs bounded idempotent shutdown."""
        should_publish, should_notify_hud = self._activate_emergency_stop(source)
        self._apply_authoritative_cancellation(source=source)

        if should_publish:
            self._publish_event(EmergencyStopEvent(source=source))

        if should_notify_hud and self._on_emergency_shutdown is not None:
            try:
                self._on_emergency_shutdown()
            except Exception:
                pass

        return self.shutdown(reason="emergency_stop")

    def shutdown(self, reason: str = "normal") -> ShutdownReport:
        """Idempotently shuts down started services in reverse order with bounded waits.

        Returned ShutdownReport instances are immutable historical snapshots captured at
        the moment that call returns. If startup has not quiesced by the bounded wait
        deadline, shutdown() returns clean=False identifying the outstanding service,
        does not invoke stop() concurrently with in-flight start(), and delegates final
        single-owner cleanup to the late-finishing startup thread; subsequent cleanup
        completion updates last_shutdown_report, has_pending_cleanup, wait_for_late_cleanup(),
        and later shutdown() calls.
        """
        effective_reason = "emergency_stop" if self._emergency_stopped.is_set() else reason
        self._apply_authoritative_cancellation(source=None)

        with self._lock:
            if self._shutdown_done and self._last_report is not None:
                self._refresh_report_after_late_cleanup_locked()
                if self._last_report.reason != effective_reason and effective_reason == "emergency_stop":
                    self._last_report = ShutdownReport(
                        clean=self._last_report.clean,
                        reason=effective_reason,
                        stopped_services=list(self._last_report.stopped_services),
                        timed_out_services=list(self._last_report.timed_out_services),
                        errors=list(self._last_report.errors),
                    )
                return self._last_report

            if self._shutting_down:
                end_time = time.monotonic() + self._total_shutdown_budget_sec
                while self._shutting_down and not self._shutdown_done:
                    remaining = end_time - time.monotonic()
                    if remaining <= 0:
                        return ShutdownReport(
                            clean=False,
                            reason=effective_reason,
                            errors=[("lifecycle", "concurrent_shutdown_wait_timeout")],
                        )
                    self._cond.wait(timeout=remaining)
                if self._last_report is not None:
                    self._refresh_report_after_late_cleanup_locked()
                    if self._last_report.reason != effective_reason and effective_reason == "emergency_stop":
                        self._last_report = ShutdownReport(
                            clean=self._last_report.clean,
                            reason=effective_reason,
                            stopped_services=list(self._last_report.stopped_services),
                            timed_out_services=list(self._last_report.timed_out_services),
                            errors=list(self._last_report.errors),
                        )
                    return self._last_report

            self._shutting_down = True

            wait_deadline = time.monotonic() + min(1.0, self._total_shutdown_budget_sec * 0.25)
            while self._starting or self._late_cleanup_in_progress:
                remaining = wait_deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._cond.wait(timeout=remaining)

            to_stop: list[ManagedService] = list(reversed(self._started_services))
            self._started_services.clear()
            self._shutdown_snapshot_taken = True
            if self._starting:
                self._pending_late_startup = True
                if self._starting_service is not None:
                    self._pending_late_service_name = self._starting_service.name
                elif self._pending_late_service_name is None:
                    self._pending_late_service_name = "startup_worker"

        deadline = time.monotonic() + self._total_shutdown_budget_sec
        stopped_services: list[str] = []
        timed_out_services: list[str] = []
        errors: list[tuple[str, str]] = []

        self._publish_event(AppShutdownEvent(reason=effective_reason))

        for idx, svc in enumerate(to_stop):
            remaining_budget = max(0.05, deadline - time.monotonic())
            remaining_count = max(1, len(to_stop) - idx)
            per_service_timeout = min(svc.stop_timeout_sec, remaining_budget / remaining_count + 0.25)
            per_service_timeout = min(per_service_timeout, remaining_budget)

            clean_stop = True
            try:
                res = self._invoke_stop(svc, per_service_timeout)
                if res is False or getattr(svc.instance, "worker_timed_out", False):
                    clean_stop = False
                    timed_out_services.append(svc.name)
                cleanup_errs = getattr(svc.instance, "last_cleanup_errors", None)
                if cleanup_errs:
                    for err_msg in cleanup_errs:
                        if err_msg != "worker_join_timeout":
                            errors.append((svc.name, str(err_msg)))
                            clean_stop = False
            except Exception as exc:
                clean_stop = False
                errors.append((svc.name, f"{type(exc).__name__}: {exc}"))

            if clean_stop:
                stopped_services.append(svc.name)
            self._publish_event(ServiceStoppedEvent(service_name=svc.name, clean=clean_stop))

        if self._event_bus is not None:
            remaining_bus_timeout = max(0.2, min(1.0, deadline - time.monotonic()))
            try:
                bus_ok = self._event_bus.stop(timeout=remaining_bus_timeout, drain=True)
                if not bus_ok:
                    timed_out_services.append("event_bus")
            except Exception as exc:
                errors.append(("event_bus", f"{type(exc).__name__}: {exc}"))

        with self._lock:
            for name in self._late_stopped_services:
                if name not in stopped_services:
                    stopped_services.append(name)
            for name in self._late_timed_out_services:
                if name not in timed_out_services:
                    timed_out_services.append(name)
            for err_item in self._late_errors:
                if err_item not in errors:
                    errors.append(err_item)

            still_pending = self._starting or self._pending_late_startup or self._late_cleanup_in_progress
            if still_pending:
                pending_name = self._pending_late_service_name or (
                    self._starting_service.name if self._starting_service is not None else "startup_worker"
                )
                if pending_name not in timed_out_services:
                    timed_out_services.append(pending_name)

            final_reason = "emergency_stop" if self._emergency_stopped.is_set() else effective_reason
            report = ShutdownReport(
                clean=(not timed_out_services and not errors and not still_pending),
                reason=final_reason,
                stopped_services=stopped_services,
                timed_out_services=timed_out_services,
                errors=errors,
            )
            self._last_report = report
            self._shutting_down = False
            self._shutdown_done = True
            self._cond.notify_all()

        if errors or timed_out_services:
            print(
                f"[LIFECYCLE] Shutdown completed with issues: timed_out={timed_out_services}, errors={errors}",
                flush=True,
            )
        return report

    def _invoke_stop(self, svc: ManagedService, timeout: float) -> Any:
        if svc.stop_fn is not None:
            return svc.stop_fn(timeout)
        inst = svc.instance
        if hasattr(inst, "stop"):
            try:
                return inst.stop(timeout=timeout)
            except TypeError:
                return inst.stop()
        if hasattr(inst, "cancel"):
            return inst.cancel()
        return True

    def _find_service(self, name: str) -> Optional[ManagedService]:
        with self._lock:
            for svc in self._services:
                if svc.name == name:
                    return svc
            return None

    def _publish_event(self, event) -> None:
        if self._event_bus is not None:
            try:
                self._event_bus.publish(event)
            except Exception:
                pass
