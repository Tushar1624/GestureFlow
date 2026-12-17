"""User-assisted startup latency and lifecycle telemetry helper for Step 4 (Batch K4).

Development benchmark utility only; does not modify or belong to runtime production code.
Uses only the Python standard library and the existing psutil dependency.
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import psutil

AUDIO_READY_MARKER = "[AUDIO] Ready."
DEFAULT_RESULTS_DIR = Path("benchmarks/results")


def _default_python_executable(repo_root: Path) -> str:
    venv_py = repo_root / "venv" / "Scripts" / "python.exe"
    if venv_py.exists():
        return str(venv_py)
    return sys.executable


def _snapshot_tree(root_pid: int, root_create_time: float) -> Optional[dict[tuple[int, float], dict[str, Any]]]:
    """Captures CPU times, RSS bytes, thread counts, and safe process identities."""
    try:
        root = psutil.Process(root_pid)
        if not root.is_running() or root.create_time() != root_create_time:
            return None
        procs = [root, *root.children(recursive=True)]
    except psutil.NoSuchProcess:
        return None

    snap: dict[tuple[int, float], dict[str, Any]] = {}
    for proc in procs:
        try:
            with proc.oneshot():
                ct = proc.create_time()
                cpu_t = proc.cpu_times()
                mem = proc.memory_info()
                threads = proc.num_threads()
                name = proc.name()
                snap[(proc.pid, ct)] = {
                    "pid": proc.pid,
                    "create_time": ct,
                    "name": name,
                    "role": "root" if proc.pid == root_pid else "child",
                    "cpu_total_s": float(cpu_t.user + cpu_t.system),
                    "rss_bytes": int(mem.rss),
                    "threads": int(threads),
                }
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return snap if (root_pid, root_create_time) in snap else None


def _collect_steady_samples(
    root_pid: int,
    root_create_time: float,
    sample_seconds: int,
    logical_cpus: int,
) -> tuple[list[dict[str, Any]], dict[tuple[int, float], dict[str, Any]]]:
    """Samples process-tree RSS, normalized CPU, process count, and thread count."""
    observed: dict[tuple[int, float], dict[str, Any]] = {}
    samples: list[dict[str, Any]] = []

    prev = _snapshot_tree(root_pid, root_create_time)
    if prev is None:
        return samples, observed

    for key, info in prev.items():
        observed[key] = {"pid": info["pid"], "create_time": info["create_time"], "name": info["name"], "role": info["role"]}

    last_t = time.monotonic()
    for _ in range(max(1, sample_seconds)):
        time.sleep(1.0)
        now_t = time.monotonic()
        cur = _snapshot_tree(root_pid, root_create_time)
        if cur is None:
            break
        for key, info in cur.items():
            observed[key] = {"pid": info["pid"], "create_time": info["create_time"], "name": info["name"], "role": info["role"]}

        dt = max(1e-6, now_t - last_t)
        delta_cpu = sum(
            max(0.0, info["cpu_total_s"] - prev[key]["cpu_total_s"])
            for key, info in cur.items()
            if key in prev
        )
        rss_mib = sum(info["rss_bytes"] for info in cur.values()) / 1048576.0
        cpu_pct = 100.0 * delta_cpu / dt / max(1, logical_cpus)
        total_threads = sum(info["threads"] for info in cur.values())
        samples.append(
            {
                "rss_mib": round(rss_mib, 6),
                "cpu_machine_pct": round(cpu_pct, 6),
                "processes": len(cur),
                "threads": total_threads,
            }
        )
        prev = cur
        last_t = now_t

    return samples, observed


def _find_surviving_tracked(observed: dict[tuple[int, float], dict[str, Any]]) -> list[dict[str, Any]]:
    surviving: list[dict[str, Any]] = []
    for (pid, ct), meta in observed.items():
        try:
            proc = psutil.Process(pid)
            if proc.is_running() and proc.create_time() == ct:
                surviving.append(dict(meta))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return surviving


def _find_matching_gestureflow_processes(target_script_name: str) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    for proc in psutil.process_iter(["pid", "create_time", "name", "cmdline"]):
        try:
            name = (proc.info.get("name") or "").lower()
            if name not in ("python.exe", "pythonw.exe", "gestureflow.exe"):
                continue
            cmdline = " ".join(proc.info.get("cmdline") or [])
            if "step4_lifecycle_probe" in cmdline:
                continue
            if "gestureflow" in cmdline.lower() or target_script_name.lower() in cmdline.lower():
                matches.append(
                    {
                        "pid": proc.info["pid"],
                        "create_time": proc.info["create_time"],
                        "name": proc.info["name"],
                    }
                )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return matches


def _ask_yes_no(prompt_text: str) -> str:
    ans = input(prompt_text).strip().lower()
    if ans in ("y", "yes"):
        return "yes"
    if ans in ("n", "no"):
        return "no"
    return "unknown"


def _summarize_series(values: list[float]) -> Optional[dict[str, float]]:
    if not values:
        return None
    return {
        "min": round(min(values), 6),
        "median": round(float(statistics.median(values)), 6),
        "peak": round(max(values), 6),
    }


def run_probe(args: argparse.Namespace) -> dict[str, Any]:
    repo_root = Path(__file__).resolve().parents[1]
    results_dir = Path(args.results_dir)
    if not results_dir.is_absolute():
        results_dir = repo_root / results_dir
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path = results_dir / f"step4-lifecycle-{args.run}.json"
    if out_path.exists():
        raise SystemExit(f"Output file already exists and will not be overwritten: {out_path}")

    python_exe = args.python or _default_python_executable(repo_root)
    target_path = Path(args.target)
    if not target_path.is_absolute():
        target_path = repo_root / target_path
    if not target_path.exists():
        raise SystemExit(f"Target application entry point not found: {target_path}")

    logical_cpus = psutil.cpu_count() or 1
    errors_and_timeouts: list[str] = []
    missing_measurements: list[str] = []

    audio_ready_event = threading.Event()
    stdout_eof_event = threading.Event()
    audio_ready_elapsed_s: Optional[float] = None
    hud_confirmed_elapsed_s: Optional[float] = None
    hud_user_status = "unknown"

    launch_utc = datetime.now(timezone.utc).isoformat()
    t_launch = time.monotonic()

    proc = subprocess.Popen(
        [python_exe, "-u", str(target_path)],
        cwd=str(repo_root),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    root_pid = proc.pid
    try:
        root_create_time = psutil.Process(root_pid).create_time()
    except psutil.NoSuchProcess:
        root_create_time = 0.0

    def _drain_stdout() -> None:
        nonlocal audio_ready_elapsed_s
        try:
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.strip()
                # Inspect only for non-sensitive readiness marker; discard raw output text.
                if AUDIO_READY_MARKER in line and not audio_ready_event.is_set():
                    audio_ready_elapsed_s = round(time.monotonic() - t_launch, 3)
                    audio_ready_event.set()
        except Exception as exc:
            errors_and_timeouts.append(f"stdout_reader_error:{type(exc).__name__}")
        finally:
            stdout_eof_event.set()

    reader_thread = threading.Thread(target=_drain_stdout, name="LifecycleStdoutReader", daemon=True)
    reader_thread.start()

    observed_identities: dict[tuple[int, float], dict[str, Any]] = {}
    if root_create_time > 0.0:
        observed_identities[(root_pid, root_create_time)] = {
            "pid": root_pid,
            "create_time": root_create_time,
            "name": "root",
            "role": "root",
        }

    samples: list[dict[str, Any]] = []
    approx_shutdown_duration_s: Optional[float] = None
    root_exit_code: Optional[int] = None
    cam_released = "unknown"
    mic_released = "unknown"

    try:
        print(f"[PROBE] Launched PID={root_pid} with {python_exe} -u {target_path.name}")
        print("[PROBE] Monitoring stdout concurrently for audio readiness without recording sensitive output.")

        if args.auto_confirm_hud:
            hud_user_status = "auto_test_mode"
            hud_confirmed_elapsed_s = round(time.monotonic() - t_launch, 3)
        else:
            hud_reply = input(
                "[USER ACTION 1/3] Confirm when the GestureFlow HUD is visible AND responsive "
                "(press Enter when responsive, or type 'fail' if unresponsive): "
            ).strip().lower()
            hud_confirmed_elapsed_s = round(time.monotonic() - t_launch, 3)
            hud_user_status = "failed_or_unresponsive" if hud_reply == "fail" else "confirmed_visible_and_responsive"
            if hud_reply == "fail":
                errors_and_timeouts.append("hud_reported_unresponsive")

        # Wait up to remaining audio readiness timeout while honoring early process exit.
        deadline = t_launch + max(1.0, float(args.audio_timeout_sec))
        while not audio_ready_event.is_set():
            if proc.poll() is not None and stdout_eof_event.is_set():
                errors_and_timeouts.append(f"early_exit_before_audio_ready:exit_code={proc.returncode}")
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                errors_and_timeouts.append(f"audio_readiness_timeout:{args.audio_timeout_sec}s")
                break
            audio_ready_event.wait(timeout=min(0.25, remaining))

        if audio_ready_elapsed_s is None:
            missing_measurements.append("audio_ready_elapsed_s")

        if proc.poll() is None and root_create_time > 0.0:
            print(f"[PROBE] Sampling process tree for {args.sample_seconds}s...")
            samples, extra_obs = _collect_steady_samples(
                root_pid=root_pid,
                root_create_time=root_create_time,
                sample_seconds=args.sample_seconds,
                logical_cpus=logical_cpus,
            )
            observed_identities.update(extra_obs)
        if not samples:
            missing_measurements.append("process_tree_telemetry")

        # User-assisted shutdown phase (never forcibly kills the process).
        if proc.poll() is not None:
            root_exit_code = proc.returncode
            errors_and_timeouts.append("process_exited_before_shutdown_prompt")
            missing_measurements.append("approximate_shutdown_duration_s")
        else:
            if args.auto_shutdown_wait:
                t_shutdown_start = time.monotonic()
            else:
                action_hint = (
                    "close the GestureFlow HUD window normally"
                    if args.shutdown == "normal"
                    else "press Ctrl + Shift + Q to trigger emergency stop"
                )
                input(
                    f"[USER ACTION 2/3] Press Enter in this terminal, then IMMEDIATELY {action_hint}: "
                )
                t_shutdown_start = time.monotonic()

            try:
                root_exit_code = proc.wait(timeout=max(1.0, float(args.shutdown_timeout_sec)))
                approx_shutdown_duration_s = round(time.monotonic() - t_shutdown_start, 3)
            except subprocess.TimeoutExpired:
                errors_and_timeouts.append(f"shutdown_wait_timeout:{args.shutdown_timeout_sec}s")
                missing_measurements.append("approximate_shutdown_duration_s")
                missing_measurements.append("root_exit_code")

        time.sleep(0.5)
        surviving_tracked = _find_surviving_tracked(observed_identities)
        surviving_matching = _find_matching_gestureflow_processes(target_path.name)

        if args.auto_confirm_hud:
            cam_released = "not_applicable_automated_test"
            mic_released = "not_applicable_automated_test"
        else:
            cam_released = _ask_yes_no(
                "[USER ACTION 3a/3] Did the webcam privacy light turn off / camera release cleanly? (y/n/unknown): "
            )
            mic_released = _ask_yes_no(
                "[USER ACTION 3b/3] Did the microphone indicator turn off / mic release cleanly? (y/n/unknown): "
            )
    finally:
        # Clean up our pipe handle and reader thread cleanly without killing target process.
        if proc.stdout is not None:
            try:
                proc.stdout.close()
            except Exception:
                pass
        reader_thread.join(timeout=2.0)

    rss_vals = [float(s["rss_mib"]) for s in samples]
    cpu_vals = [float(s["cpu_machine_pct"]) for s in samples]
    proc_vals = [int(s["processes"]) for s in samples]
    thread_vals = [int(s["threads"]) for s in samples]

    payload: dict[str, Any] = {
        "run_id": args.run,
        "requested_shutdown_mode": args.shutdown,
        "launch_utc": launch_utc,
        "startup_condition": args.cache_state,
        "startup_cache_note": (
            "Fresh application subprocess launched; OS page cache and Whisper model cache state "
            "are not isolated and cannot verify cold-cache startup unless explicitly cleared beforehand."
        ),
        "hud_confirmed_elapsed_s": hud_confirmed_elapsed_s,
        "hud_confirmation_status": hud_user_status,
        "hud_confirmation_method": (
            "Explicit user confirmation of visible and responsive HUD via terminal prompt "
            "(includes human reaction time; does not substitute MainWindowHandle)."
        ),
        "audio_ready_detected": audio_ready_event.is_set(),
        "audio_ready_elapsed_s": audio_ready_elapsed_s,
        "audio_readiness_detection_method": (
            f"Unbuffered subprocess stdout detection of '{AUDIO_READY_MARKER}' emitted in "
            "core/audio_engine.py immediately before _ready_event.set()."
        ),
        "logical_cpus": logical_cpus,
        "observed_process_identities": list(observed_identities.values()),
        "sample_count": len(samples),
        "process_tree_rss_mib": _summarize_series(rss_vals),
        "cpu_machine_pct": _summarize_series(cpu_vals),
        "process_count": {
            "min": min(proc_vals),
            "max": max(proc_vals),
        } if proc_vals else None,
        "thread_count": {
            "min": min(thread_vals),
            "median": round(float(statistics.median(thread_vals)), 3),
            "peak": max(thread_vals),
        } if thread_vals else None,
        "approximate_shutdown_duration_s": approx_shutdown_duration_s,
        "shutdown_timing_definition": (
            "Approximate elapsed time from user Enter acknowledgment immediately before triggering "
            f"'{args.shutdown}' shutdown until root process exit (includes user action delay; not "
            "an exact internal ServiceManager.shutdown() timer)."
        ),
        "root_exit_code": root_exit_code,
        "leftover_tracked_processes": surviving_tracked,
        "leftover_matching_processes": surviving_matching,
        "user_confirmed_hardware_release": {
            "camera_released": cam_released,
            "microphone_released": mic_released,
        },
        "errors_and_timeouts": errors_and_timeouts,
        "missing_measurements": missing_measurements,
        "evidence_limitations": [
            "User-assisted probe; HUD and shutdown latencies include human reaction time.",
            "Process-tree RSS reflects working-set memory rather than unique private physical memory (B01).",
            "No raw application stdout/transcripts/API keys/settings are stored.",
        ],
    }

    with out_path.open("x", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    print(f"[PROBE] Wrote sanitized telemetry to {out_path}")
    return payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="User-assisted Step 4 startup & lifecycle probe (Batch K4)."
    )
    parser.add_argument("--run", type=int, required=True, help="Unique positive run ID (e.g. 1..4).")
    parser.add_argument(
        "--shutdown",
        choices=["normal", "emergency"],
        required=True,
        help="Shutdown mode user will perform.",
    )
    parser.add_argument(
        "--results-dir",
        default=str(DEFAULT_RESULTS_DIR),
        help="Output directory for step4-lifecycle-<run>.json.",
    )
    parser.add_argument(
        "--target",
        default="main.py",
        help="Entry-point script to launch (defaults to main.py).",
    )
    parser.add_argument(
        "--python",
        default=None,
        help="Python executable path (defaults to venv\\Scripts\\python.exe).",
    )
    parser.add_argument(
        "--audio-timeout-sec",
        type=float,
        default=90.0,
        help="Maximum seconds to wait for [AUDIO] Ready. marker.",
    )
    parser.add_argument(
        "--shutdown-timeout-sec",
        type=float,
        default=20.0,
        help="Maximum seconds to wait for root process exit after shutdown trigger.",
    )
    parser.add_argument(
        "--sample-seconds",
        type=int,
        default=5,
        help="Seconds of steady-state process-tree sampling after readiness.",
    )
    parser.add_argument(
        "--cache-state",
        choices=["unknown_fresh_process", "fresh_process_warm_cache", "cold_cache_verified"],
        default="unknown_fresh_process",
        help="Startup cache state annotation.",
    )
    # Non-interactive flags strictly for automated isolated helper validation.
    parser.add_argument("--auto-confirm-hud", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--auto-shutdown-wait", action="store_true", help=argparse.SUPPRESS)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.run < 1:
        parser.error("--run must be >= 1")
    run_probe(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
