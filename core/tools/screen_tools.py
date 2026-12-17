import ctypes
import io
import json
import threading
import time
from typing import Any, Callable, Literal, Optional

# Import mss BEFORE pyautogui to avoid Windows DPI scaling mismatches
import mss
import numpy as np
import pyautogui
import pyperclip
from PIL import Image, ImageDraw
from pydantic import BaseModel
from google.genai import types

from core.tools._guard import is_tools_cancelled, wait_or_cancel

try:
    ctypes.windll.user32.SetProcessDPIAware()
except Exception:
    pass

pyautogui.FAILSAFE = True  # Move mouse to top-left corner to abort immediately
pyautogui.PAUSE = 0.20

# Set to False once click accuracy is verified
DEBUG_SAVE_OVERLAY = False


# ------------------------------------------------------------------
# Custom Exceptions & Structured Vision Schema
# ------------------------------------------------------------------
class VisionAPIUnavailableError(RuntimeError):
    """Raised when the Gemini Vision API fails or times out after all retries."""


class VisionWorkerBusyError(VisionAPIUnavailableError):
    """Raised when the single permitted Vision HTTP worker slot is still occupied."""


class OperationCancelledError(RuntimeError):
    """Raised when screen automation is aborted due to application cancellation."""


class ScreenCaptureError(RuntimeError):
    """Raised when screen capture cannot safely proceed (e.g. HUD failed to hide)."""


class FormAction(BaseModel):
    field_label: str
    already_answered: bool
    field_kind: Literal[
        "profile_text",
        "open_ended_personal",
        "open_ended_knowledge",
        "click_option",
    ]
    value: str
    # Exact [y, x] point to click on a 0-1000 integer scale
    click_point: list[int]


class FormPlan(BaseModel):
    actions: list[FormAction]
    next_button_box: Optional[list[int]] = None
    submit_button_box: Optional[list[int]] = None
    has_more_below: bool


# ------------------------------------------------------------------
# Runtime Dependency Injection (Wired in main.py)
# ------------------------------------------------------------------
_settings = None
_agent_engine = None
_confirm_gate = None
_tts_engine = None
_hide_hud: Optional[Callable[[], Any]] = None
_restore_hud: Optional[Callable[[], None]] = None
_on_status_change: Optional[Callable[[Optional[str], Optional[str]], None]] = None
_on_reply: Optional[Callable[[str], None]] = None
_is_cancelled: Optional[Callable[[], bool]] = None


def configure_screen_tools(
    settings=None,
    agent_engine=None,
    confirm_gate=None,
    tts_engine=None,
    hide_hud: Optional[Callable[[], Any]] = None,
    restore_hud: Optional[Callable[[], None]] = None,
    on_status_change: Optional[Callable[[Optional[str], Optional[str]], None]] = None,
    on_reply: Optional[Callable[[str], None]] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
) -> None:
    """Injects live app services into screen_tools."""
    global _settings, _agent_engine, _confirm_gate, _tts_engine
    global _hide_hud, _restore_hud, _on_status_change, _on_reply, _is_cancelled
    _settings = settings
    _agent_engine = agent_engine
    _confirm_gate = confirm_gate
    _tts_engine = tts_engine
    _hide_hud = hide_hud
    _restore_hud = restore_hud
    _on_status_change = on_status_change
    _on_reply = on_reply
    _is_cancelled = is_cancelled


def _check_cancelled() -> bool:
    if is_tools_cancelled():
        return True
    if _is_cancelled is not None:
        try:
            return bool(_is_cancelled())
        except Exception:
            return True
    return False


def _sleep_cancel_aware(seconds: float) -> bool:
    """Waits up to seconds; returns True if cancelled."""
    return wait_or_cancel(seconds, extra_checker=_check_cancelled)


# ------------------------------------------------------------------
# Voice & Plain-Error Helpers
# ------------------------------------------------------------------
def _speak(text: str) -> None:
    """Shows a caption on the HUD and speaks it aloud via TTS."""
    if _check_cancelled():
        return
    if _on_reply is not None:
        try:
            _on_reply(text)
        except Exception:
            pass
    if _tts_engine is not None and not _check_cancelled():
        try:
            _tts_engine.speak(text)
        except Exception:
            pass


def _simplify_error(err: Exception) -> str:
    """Converts technical exceptions into short, spoken plain-English reasons."""
    msg = str(err).lower()
    if "api_key" in msg or "api key" in msg or "401" in msg or "403" in msg:
        return "API key error"
    if "429" in msg or "quota" in msg or "rate limit" in msg:
        return "API limit reached"
    if "timeout" in msg or "timed out" in msg or "connection" in msg or "network" in msg:
        return "network or API error"
    if isinstance(err, VisionAPIUnavailableError):
        return "API error"
    return "screen automation error"


# ------------------------------------------------------------------
# Screen Capture, Coordinate & Debug Overlay Helpers
# ------------------------------------------------------------------
def capture_screen_clean() -> tuple[bytes, np.ndarray, int, int]:
    """Hides the HUD briefly, captures the primary monitor as PNG, and returns pyautogui's coordinate space."""
    if _check_cancelled():
        raise OperationCancelledError("Cancelled before screen capture.")

    hud_hidden = False
    if _hide_hud is not None:
        res = _hide_hud()
        if res is False:
            if _check_cancelled():
                raise OperationCancelledError("Cancelled while hiding HUD.")
            res = _hide_hud()
            if res is False:
                raise ScreenCaptureError("HUD failed to hide before screen capture.")
        hud_hidden = True

    try:
        if _check_cancelled():
            raise OperationCancelledError("Cancelled before grabbing screen.")

        with mss.mss() as sct:
            monitor = sct.monitors[1]  # Primary display
            raw = sct.grab(monitor)
            img = Image.frombytes("RGB", raw.size, raw.rgb)

            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True)
            frame_arr = np.asarray(img, dtype=np.uint8)

            # Use pyautogui's actual click coordinate space to prevent 125%/150% DPI drift
            click_w, click_h = pyautogui.size()
            return buf.getvalue(), frame_arr, click_w, click_h
    finally:
        if hud_hidden and _restore_hud is not None:
            try:
                _restore_hud()
            except Exception:
                pass


def _point_to_pixel(point_yx: list[int], width: int, height: int) -> tuple[int, int]:
    """Converts normalized [y, x] (0-1000) to pixel (x, y) clamped inside the screen."""
    y, x = point_yx
    px = max(2, min(width - 2, int((x / 1000.0) * width)))
    py = max(2, min(height - 2, int((y / 1000.0) * height)))
    return px, py


def box_to_center(box_2d: list[int], width: int, height: int) -> tuple[int, int]:
    """Converts normalized [y_min, x_min, y_max, x_max] (0-1000) to pixel (x, y)."""
    y_min, x_min, y_max, x_max = box_2d
    cx = int(((x_min + x_max) / 2.0 / 1000.0) * width)
    cy = int(((y_min + y_max) / 2.0 / 1000.0) * height)
    cx = max(2, min(width - 2, cx))
    cy = max(2, min(height - 2, cy))
    return cx, cy


def _mean_pixel_diff(frame_a: np.ndarray, frame_b: np.ndarray) -> float:
    """Returns average absolute pixel difference (0-255) to detect scroll bottom."""
    if frame_a.shape != frame_b.shape:
        return 255.0
    diff = np.abs(frame_a.astype(np.int16) - frame_b.astype(np.int16))
    return float(diff.mean())


def _is_valid_box(box: Optional[list[int]]) -> bool:
    return isinstance(box, list) and len(box) == 4


def _is_valid_point(pt: Optional[list[int]]) -> bool:
    return isinstance(pt, list) and len(pt) == 2


def _normalize_label(label: str) -> str:
    """Normalizes question text so minor OCR/scroll differences still match."""
    return "".join(ch for ch in (label or "").lower() if ch.isalnum())[:40]


def _save_debug_overlay(frame_arr: np.ndarray, plan: FormPlan) -> None:
    """Saves debug_last_scan.png with red circles on planned click points and blue boxes on Next/Submit."""
    if not DEBUG_SAVE_OVERLAY:
        return
    try:
        img = Image.fromarray(frame_arr)
        draw = ImageDraw.Draw(img)
        w, h = img.size

        for act in plan.actions:
            if _is_valid_point(act.click_point):
                y, x = act.click_point
                px, py = int((x / 1000.0) * w), int((y / 1000.0) * h)
                color = "gray" if act.already_answered else "red"
                draw.ellipse((px - 8, py - 8, px + 8, py + 8), outline=color, width=3)
                draw.text((px + 12, py - 8), act.field_label[:25], fill=color)

        for label, box in (("NEXT", plan.next_button_box), ("SUBMIT", plan.submit_button_box)):
            if _is_valid_box(box):
                y_min, x_min, y_max, x_max = box
                rect = (
                    int((x_min / 1000.0) * w),
                    int((y_min / 1000.0) * h),
                    int((x_max / 1000.0) * w),
                    int((y_max / 1000.0) * h),
                )
                draw.rectangle(rect, outline="blue", width=3)
                draw.text((rect[0], max(0, rect[1] - 14)), label, fill="blue")

        img.save("debug_last_scan.png")
    except Exception as e:
        print(f"[SCREEN TOOLS] Debug overlay save failed: {e}", flush=True)


# ------------------------------------------------------------------
# Gemini Vision Form Analyzer (Bounded Single-Flight Daemon Worker)
# ------------------------------------------------------------------
_MAX_OUTSTANDING_VISION_WORKERS = 1
_vision_worker_lock = threading.Lock()
_vision_worker_sem = threading.BoundedSemaphore(_MAX_OUTSTANDING_VISION_WORKERS)
_outstanding_vision_workers = 0


def get_outstanding_vision_workers() -> int:
    """Returns current number of active/abandoned Vision HTTP worker threads."""
    with _vision_worker_lock:
        return _outstanding_vision_workers


def _build_vision_prompt(autofill_profile: dict, extra_instructions: str = "") -> str:
    profile_clean = {
        k: v
        for k, v in autofill_profile.items()
        if k not in ("bio_context", "manual_submit_only") and str(v).strip()
    }
    bio_context = str(autofill_profile.get("bio_context", "")).strip()
    extra_block = (
        f"\nUser Extra Instructions:\n{extra_instructions.strip()}\n"
        if extra_instructions.strip()
        else ""
    )

    return (
        "You are looking at a Windows screen with a Google Form (or web form) open.\n"
        "Analyze ONLY the currently visible UNANSWERED fields and navigation buttons.\n\n"
        f"User Profile:\n{json.dumps(profile_clean, indent=2)}\n\n"
        f"Personal Bio / Context:\n{bio_context or '(None provided)'}\n"
        f"{extra_block}\n"
        "STRICT RULES:\n"
        "1. SKIP ALREADY-ANSWERED FIELDS:\n"
        "   - For radio buttons / checkboxes: If ANY option in that question has a filled colored dot, checkmark, "
        "highlighted box, or a 'Clear selection' link underneath it, set already_answered=true (or omit it completely).\n"
        "   - For text inputs: If the line already has dark user-typed text (not the grey placeholder 'Your answer'), "
        "set already_answered=true (or omit it completely).\n"
        "2. EXACT CLICK POINTS (CRITICAL):\n"
        "   - Return click_point as [y, x] on a 0-1000 integer scale.\n"
        "   - For text inputs ('profile_text', 'open_ended_*'), place click_point directly on the text 'Your answer' "
        "(or the horizontal underline right below it)—NEVER on the question title.\n"
        "   - For 'click_option', place click_point directly on the center of the radio circle or checkbox square.\n"
        "3. FIELD CLASSIFICATION:\n"
        "   - 'profile_text': Factual fields matching User Profile.\n"
        "   - 'open_ended_personal': Personal prompts drafted concisely from Personal Bio / Context.\n"
        "   - 'open_ended_knowledge': Academic/technical/general questions answered concisely (1-2 sentences for short answer, 3-4 for paragraph).\n"
        "   - 'click_option': Radio buttons, checkboxes, or linear scales.\n"
        "4. NAVIGATION BUTTONS: Never put 'Next' or 'Submit' inside actions. Put their [y_min, x_min, y_max, x_max] "
        "bounding boxes (0-1000 scale) in next_button_box / submit_button_box.\n"
        "5. SCROLL CHECK: Set has_more_below=true if the form appears to continue below the visible viewport."
    )


def analyze_screen_form(
    img_bytes: bytes,
    autofill_profile: dict,
    extra_instructions: str = "",
    client=None,
    model: Optional[str] = None,
    max_retries: int = 3,
    timeout_sec: float = 20.0,
) -> FormPlan:
    """Sends a PNG screenshot + private profile to Gemini Vision with bounded worker & timeout control."""
    if _check_cancelled():
        raise OperationCancelledError("Cancelled before Gemini Vision analysis.")

    active_client = client or (getattr(_agent_engine, "_client", None) if _agent_engine else None)
    if active_client is None:
        raise VisionAPIUnavailableError(
            "Gemini API key is not set. Please add your key in Commands settings."
        )

    active_model = model or (
        getattr(_agent_engine, "model", "gemini-3.5-flash-lite")
        if _agent_engine
        else "gemini-3.5-flash-lite"
    )
    prompt = _build_vision_prompt(autofill_profile, extra_instructions=extra_instructions)
    timeout_ms = max(1, int(float(timeout_sec) * 1000))

    def _call_api():
        return active_client.models.generate_content(
            model=active_model,
            contents=[
                prompt,
                types.Part.from_bytes(data=img_bytes, mime_type="image/png"),
            ],
            config=types.GenerateContentConfig(
                temperature=0.1,
                response_mime_type="application/json",
                response_schema=FormPlan,
                http_options=types.HttpOptions(timeout=timeout_ms),
            ),
        )

    last_error: Optional[Exception] = None

    for attempt in range(1, max_retries + 1):
        if _check_cancelled():
            raise OperationCancelledError("Cancelled before Gemini Vision attempt.")

        if not _vision_worker_sem.acquire(blocking=False):
            raise VisionWorkerBusyError(
                "Vision AI worker is still busy waiting on an earlier timed-out request."
            )

        done_event = threading.Event()
        holder: dict[str, Any] = {"response": None, "error": None}
        release_lock = threading.Lock()
        capacity_released = False
        worker_counted = False

        def _release_worker_slot() -> None:
            nonlocal capacity_released
            with release_lock:
                if capacity_released:
                    return
                capacity_released = True
                if worker_counted:
                    with _vision_worker_lock:
                        global _outstanding_vision_workers
                        _outstanding_vision_workers = max(0, _outstanding_vision_workers - 1)
                _vision_worker_sem.release()

        def _worker() -> None:
            try:
                holder["response"] = _call_api()
            except Exception as exc:
                holder["error"] = exc
            finally:
                _release_worker_slot()
                done_event.set()

        try:
            worker_thread = threading.Thread(
                target=_worker,
                name="ScreenVisionHTTPWorker",
                daemon=True,
            )
            with _vision_worker_lock:
                global _outstanding_vision_workers
                _outstanding_vision_workers += 1
                worker_counted = True
            worker_thread.start()
        except Exception:
            _release_worker_slot()
            raise

        deadline = time.monotonic() + max(0.0, float(timeout_sec))
        timed_out = False
        while not done_event.is_set():
            if _check_cancelled():
                raise OperationCancelledError("Cancelled while waiting for Gemini Vision response.")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            done_event.wait(timeout=min(0.05, remaining))

        if _check_cancelled():
            raise OperationCancelledError("Cancelled after Gemini Vision wait.")

        if timed_out:
            last_error = TimeoutError(f"Vision API timed out after {timeout_sec}s")
            print(
                f"[SCREEN TOOLS] API timed out after {timeout_sec}s (attempt {attempt}/{max_retries}); "
                "caller unblocked (daemon HTTP worker remains accounted for until socket finishes).",
                flush=True,
            )
        elif holder["error"] is not None:
            last_error = holder["error"]
            print(
                f"[SCREEN TOOLS] API error on attempt {attempt}/{max_retries}: {last_error}",
                flush=True,
            )
        else:
            response = holder["response"]
            try:
                if getattr(response, "parsed", None) is not None:
                    return response.parsed
                if response.text:
                    return FormPlan.model_validate_json(response.text)
                last_error = ValueError("Empty response returned by Gemini API.")
            except Exception as e:
                last_error = e
                print(
                    f"[SCREEN TOOLS] Response parse error on attempt {attempt}/{max_retries}: {e}",
                    flush=True,
                )

        if attempt < max_retries:
            if _check_cancelled():
                raise OperationCancelledError("Cancelled before retry wait.")
            if _on_status_change:
                _on_status_change(f"API RETRY {attempt}/{max_retries}...", "#B7791F")
            if attempt == 1:
                _speak("API is slow, retrying.")
            if _sleep_cancel_aware(1.5 * attempt):
                raise OperationCancelledError("Cancelled during retry backoff.")

    if isinstance(last_error, VisionWorkerBusyError):
        raise last_error
    raise VisionAPIUnavailableError(
        f"The AI service did not respond after {max_retries} attempts. "
        "Please check your internet connection or API key and try again."
    ) from last_error


# ------------------------------------------------------------------
# UI Action Executor & Submit Gate
# ------------------------------------------------------------------
def _execute_action(act: FormAction, width: int, height: int) -> None:
    """Clicks the exact click_point and pastes text (via clipboard) or selects an option."""
    if _check_cancelled():
        raise OperationCancelledError("Cancelled before executing form action.")
    if act.already_answered or not _is_valid_point(act.click_point):
        return

    cx, cy = _point_to_pixel(act.click_point, width, height)

    if act.field_kind in ("profile_text", "open_ended_personal", "open_ended_knowledge"):
        text_value = (act.value or "").strip()
        if not text_value:
            return

        pyautogui.click(cx, cy)
        if _sleep_cancel_aware(0.18):
            raise OperationCancelledError("Cancelled before clipboard paste.")
        pyperclip.copy(text_value)
        if _sleep_cancel_aware(0.08):
            raise OperationCancelledError("Cancelled before paste hotkey.")
        pyautogui.hotkey("ctrl", "v")
        if _sleep_cancel_aware(0.15):
            raise OperationCancelledError("Cancelled after form paste.")
    else:
        pyautogui.click(cx, cy)
        if _sleep_cancel_aware(0.15):
            raise OperationCancelledError("Cancelled after form option click.")


def _handle_submit_gate(
    submit_box: list[int],
    width: int,
    height: int,
    total_filled: int,
    pages_completed: int,
    manual_submit_only: bool,
) -> dict:
    """Gates clicking Submit behind manual_submit_only or spoken ConfirmationGate."""
    if _check_cancelled():
        return {
            "status": "cancelled",
            "fields_filled": total_filled,
            "pages_completed": pages_completed,
            "message": "Form submission cancelled due to shutdown.",
        }

    if manual_submit_only or _confirm_gate is None:
        _speak("Filled the form. Please review and submit it yourself.")
        return {
            "status": "ready_for_manual_submit",
            "fields_filled": total_filled,
            "pages_completed": pages_completed,
            "message": f"Filled {total_filled} fields across {pages_completed} page(s). Ready for manual submit.",
        }

    approved = _confirm_gate.ask(
        f"Filled the form with {total_filled} answers. Do you want to submit this form? Say yes or no."
    )
    if _check_cancelled() or not approved:
        _speak("Okay, I did not submit the form.")
        return {
            "status": "submit_cancelled",
            "fields_filled": total_filled,
            "pages_completed": pages_completed,
            "message": f"Filled {total_filled} fields and left the form open.",
        }

    sx, sy = box_to_center(submit_box, width, height)
    pyautogui.click(sx, sy)
    _speak("Form submitted.")
    return {
        "status": "submitted",
        "fields_filled": total_filled,
        "pages_completed": pages_completed,
        "message": f"Filled {total_filled} fields and submitted the form.",
    }


# ------------------------------------------------------------------
# Main Tool Function (Registered in ALL_TOOLS)
# ------------------------------------------------------------------
def fill_screen_form(
    extra_instructions: str = "",
    ask_before_fill: bool = False,
    max_pages: int = 8,
    max_scrolls_per_page: int = 12,
) -> dict:
    """Watches the open Google Form on screen, skips already-answered fields, drafts written answers,
    scrolls to the end of each page, clicks Next on multi-page forms, and asks before submitting."""
    if _check_cancelled():
        return {"status": "cancelled", "fields_filled": 0, "message": "Form filling cancelled."}

    if _settings is None:
        _speak("Error happened. Screen tools are not ready.")
        return {"status": "error", "message": "Screen tools are not configured yet."}

    if ask_before_fill and _confirm_gate is not None:
        if not _confirm_gate.ask("Do you want me to fill this form? Say yes or no.") or _check_cancelled():
            _speak("Okay, cancelled.")
            return {"status": "cancelled", "fields_filled": 0, "message": "Form filling cancelled."}

    autofill_profile = _settings.get_autofill_profile()
    manual_submit_only = bool(autofill_profile.get("manual_submit_only", False))

    total_filled = 0
    pages_completed = 0
    filled_summary: list[str] = []

    _speak("Filling the form.")

    try:
        for page_idx in range(1, max_pages + 1):
            if _check_cancelled():
                raise OperationCancelledError("Cancelled before starting page.")
            pages_completed = page_idx
            attempt_counts: dict[str, int] = {}
            prev_frame: Optional[np.ndarray] = None
            advanced_to_next_page = False

            for _ in range(max_scrolls_per_page):
                if _check_cancelled():
                    raise OperationCancelledError("Cancelled before watching form.")
                if _on_status_change:
                    _on_status_change(f"WATCHING FORM (P{page_idx})...", "#2B6CB0")

                img_bytes, frame_arr, width, height = capture_screen_clean()
                if _check_cancelled():
                    raise OperationCancelledError("Cancelled before Gemini form analysis.")
                plan = analyze_screen_form(
                    img_bytes,
                    autofill_profile,
                    extra_instructions=extra_instructions,
                )
                _save_debug_overlay(frame_arr, plan)

                # Allow up to 2 attempts per field in case an earlier click missed
                pending_actions = [
                    act
                    for act in plan.actions
                    if not act.already_answered
                    and attempt_counts.get(_normalize_label(act.field_label), 0) < 2
                ]

                newly_filled = 0
                layout_shifted = False

                if pending_actions:
                    if _check_cancelled():
                        raise OperationCancelledError("Cancelled before filling actions.")
                    if _on_status_change:
                        _on_status_change(f"FILLING FORM (P{page_idx})...", "#2F855A")

                    for act in pending_actions:
                        if _check_cancelled():
                            raise OperationCancelledError("Cancelled mid-form fill.")
                        key = _normalize_label(act.field_label)
                        _execute_action(act, width, height)
                        if key:
                            attempt_counts[key] = attempt_counts.get(key, 0) + 1
                        newly_filled += 1
                        total_filled += 1
                        filled_summary.append(act.field_label)

                        # Re-scan immediately after multi-line/long answers so lower coordinates don't shift
                        is_long_write = (
                            act.field_kind in ("open_ended_personal", "open_ended_knowledge")
                            or len((act.value or "").strip()) > 60
                        )
                        if is_long_write and len(pending_actions) > 1:
                            layout_shifted = True
                            break

                # If layout shifted or we just filled fields with Next/Submit visible, re-scan before moving on
                if layout_shifted or (
                    newly_filled > 0
                    and (_is_valid_box(plan.submit_button_box) or _is_valid_box(plan.next_button_box))
                ):
                    if _sleep_cancel_aware(0.40):
                        raise OperationCancelledError("Cancelled during layout settle.")
                    continue

                at_bottom = (
                    prev_frame is not None
                    and _mean_pixel_diff(prev_frame, frame_arr) < 1.5
                )

                # Only trigger Submit/Next when no unanswered fields remain AND we've checked the bottom
                if newly_filled == 0 and (at_bottom or not plan.has_more_below):
                    if _is_valid_box(plan.submit_button_box):
                        return _handle_submit_gate(
                            plan.submit_button_box,
                            width,
                            height,
                            total_filled,
                            pages_completed,
                            manual_submit_only,
                        )
                    if _is_valid_box(plan.next_button_box):
                        if _check_cancelled():
                            raise OperationCancelledError("Cancelled before clicking Next.")
                        _speak("Moving to the next page.")
                        if _check_cancelled():
                            raise OperationCancelledError("Cancelled before clicking Next.")
                        nx, ny = box_to_center(plan.next_button_box, width, height)
                        pyautogui.click(nx, ny)
                        if _sleep_cancel_aware(1.2):
                            raise OperationCancelledError("Cancelled after clicking Next.")
                        advanced_to_next_page = True
                        break

                if at_bottom:
                    break

                if _check_cancelled():
                    raise OperationCancelledError("Cancelled before scrolling form.")
                prev_frame = frame_arr
                pyautogui.moveTo(width // 2, height // 2)
                pyautogui.scroll(-550)
                if _sleep_cancel_aware(0.55):
                    raise OperationCancelledError("Cancelled during form scroll.")

            if not advanced_to_next_page:
                break

        _speak("Filled the form.")
        return {
            "status": "completed",
            "fields_filled": total_filled,
            "pages_completed": pages_completed,
            "fields": filled_summary[:15],
            "message": f"Filled {total_filled} fields across {pages_completed} page(s).",
        }
    except OperationCancelledError:
        return {
            "status": "cancelled",
            "fields_filled": total_filled,
            "message": "Form filling cancelled due to shutdown.",
        }
    except ScreenCaptureError as e:
        print(f"[SCREEN TOOLS] {e}", flush=True)
        return {
            "status": "capture_failed",
            "fields_filled": total_filled,
            "message": str(e),
        }
    except pyautogui.FailSafeException:
        _speak("Form filling stopped.")
        return {
            "status": "aborted",
            "fields_filled": total_filled,
            "message": "Form filling aborted by mouse corner failsafe.",
        }
    except VisionAPIUnavailableError as e:
        simple = _simplify_error(e)
        print(f"[SCREEN TOOLS] {e}", flush=True)
        _speak(f"Error happened. {simple}. Please try again.")
        return {
            "status": "api_error",
            "fields_filled": total_filled,
            "message": f"Error happened: {simple}.",
        }
    except Exception as e:
        simple = _simplify_error(e)
        print(f"[SCREEN TOOLS ERROR] {e}", flush=True)
        _speak(f"Error happened. {simple}.")
        return {
            "status": "error",
            "fields_filled": total_filled,
            "message": f"Error happened: {simple}.",
        }
    finally:
        if _on_status_change and not _check_cancelled():
            _on_status_change(None, None)
