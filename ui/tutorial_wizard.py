from typing import Callable, Optional
import customtkinter as ctk

from core.settings_manager import SettingsManager

# Incrementing this triggers the updated guide once for existing users
TUTORIAL_VERSION = 3


class TutorialWizard:
    """Complete 6-step onboarding & quick-guide wizard for Gesture Flow v2.1 (Classic + New Features)."""

    def __init__(
        self,
        settings_manager: SettingsManager,
        master: Optional[ctk.CTk] = None,
        on_settings_saved: Optional[Callable[[], None]] = None,
        on_close: Optional[Callable[[], None]] = None,
    ):
        self.settings = settings_manager
        self.on_settings_saved = on_settings_saved
        self.on_close = on_close
        self._step_index = 0
        self._total_steps = 6
        self._closed = False

        # Live setup inputs (Step 6)
        self._name_entry: Optional[ctk.CTkEntry] = None
        self._key_entry: Optional[ctk.CTkEntry] = None
        self._save_hint: Optional[ctk.CTkLabel] = None

        self.win = ctk.CTkToplevel(master) if master is not None else ctk.CTk()
        self.win.title("Gesture Flow v2.1 — Complete Quick Guide")
        self.win.geometry("630x530")
        self.win.resizable(False, False)
        self.win.attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self._finish)

        # Header
        self.header_frame = ctk.CTkFrame(self.win, fg_color="transparent")
        self.header_frame.pack(fill="x", padx=24, pady=(18, 8))

        self.step_badge = ctk.CTkLabel(
            self.header_frame,
            text="",
            font=("Segoe UI", 11, "bold"),
            text_color="#90CDF4",
        )
        self.step_badge.pack(anchor="w")

        self.title_label = ctk.CTkLabel(
            self.header_frame,
            text="",
            font=("Segoe UI", 20, "bold"),
        )
        self.title_label.pack(anchor="w", pady=(2, 0))

        # Scrollable Content Card
        self.body_frame = ctk.CTkScrollableFrame(self.win, width=570, height=350)
        self.body_frame.pack(fill="both", expand=True, padx=24, pady=8)

        # Footer Navigation
        self.footer = ctk.CTkFrame(self.win, fg_color="transparent")
        self.footer.pack(fill="x", padx=24, pady=(8, 18))

        self.back_btn = ctk.CTkButton(
            self.footer,
            text="Back",
            width=100,
            fg_color="#4A5568",
            hover_color="#2D3748",
            command=self._prev_step,
        )
        self.back_btn.pack(side="left")

        self.next_btn = ctk.CTkButton(
            self.footer,
            text="Next",
            width=150,
            command=self._next_step,
        )
        self.next_btn.pack(side="right")

        self._render_step()

    def _assistant_name(self) -> str:
        return self.settings.get_assistant_name()

    def _clear_body(self) -> None:
        for child in self.body_frame.winfo_children():
            child.destroy()
        self._name_entry = None
        self._key_entry = None
        self._save_hint = None

    def _add_card(self, heading: str, body: str, accent: str = "#90CDF4") -> None:
        card = ctk.CTkFrame(self.body_frame, corner_radius=10)
        card.pack(fill="x", pady=6, padx=4)

        ctk.CTkLabel(
            card,
            text=heading,
            font=("Segoe UI", 13, "bold"),
            text_color=accent,
            anchor="w",
        ).pack(fill="x", padx=14, pady=(10, 2))

        ctk.CTkLabel(
            card,
            text=body,
            font=("Segoe UI", 12),
            justify="left",
            anchor="w",
            wraplength=520,
        ).pack(fill="x", padx=14, pady=(0, 10))

    def _render_step(self) -> None:
        self._clear_body()
        name = self._assistant_name()
        wake_word = self.settings.get_command("wake_word") or "wake on"
        sleep_word = self.settings.get_command("sleep_word") or "wake off"
        start_write = self.settings.get_command("start_writing") or "start writing"
        stop_write = self.settings.get_command("stop_writing") or "stop writing"

        self.step_badge.configure(text=f"STEP {self._step_index + 1} OF {self._total_steps}")

        # --- OLD TUTORIAL CONTENT (Steps 1–3) ---
        if self._step_index == 0:
            self.title_label.configure(text="1. Touchless Hand Pointer")
            self._add_card(
                "Cursor & Clicking",
                "Raise your hand in front of the webcam and move your index finger to steer the cursor. "
                "Pinch your thumb and index finger together to perform a left click.",
            )
            self._add_card(
                "Standby vs. Active Mode",
                f'Gesture Flow starts in SLEEPING mode so accidental hand movements do not move your mouse. '
                f'Say "{wake_word}" to activate control, and "{sleep_word}" to pause it anytime.',
            )
            self._add_card(
                "Emergency Stop",
                "Press Ctrl + Shift + Q at any time to shut down Gesture Flow immediately, or slam your "
                "mouse into the top-left corner of the screen to abort active automation.",
                accent="#FEB2B2",
            )

        elif self._step_index == 1:
            self.title_label.configure(text="2. Voice Commands & Dictation")
            self._add_card(
                "Hands-Free Mouse & Scroll Commands",
                'Use spoken shortcuts like "left click", "right click", "double click", "scroll up", '
                '"scroll down", and "backspace". Every trigger word can be customized inside Commands.',
            )
            self._add_card(
                "Live Dictation (Writing Mode)",
                f'Say "{start_write}" to switch the HUD pill to green (WRITING) and type whatever you speak '
                f'into any active text box. Say "{stop_write}" when finished.',
                accent="#68D391",
            )
            self._add_card(
                "Multi-Language Typing",
                "Switch Typing Language between English, Hindi, and Hinglish inside Commands -> Languages & Voice.",
            )

        elif self._step_index == 2:
            self.title_label.configure(text=f"3. Meet {name} — Voice AI Assistant")
            self._add_card(
                f'Wake Word: "{name}"',
                f'Say "{name}" followed by your request—for example, "{name}, open YouTube", '
                f'"{name}, search for Python tutorials", or "{name}, set volume to 50%".',
                accent="#D6BCFA",
            )
            self._add_card(
                "Bilingual Neural Voices",
                f"Choose between Fast Offline, Neural Male, or Neural Female voices, and set {name}'s "
                "reply language to Auto (Match Me), English, Hindi, or Hinglish.",
            )
            self._add_card(
                "Live Subtitles on the HUD",
                "The floating HUD pill displays what it heard from you alongside spoken assistant replies, "
                "and you can rename your assistant anytime in Commands.",
            )

        # --- NEW v2.1 TUTORIAL CONTENT (Steps 4–5) ---
        elif self._step_index == 3:
            self.title_label.configure(text="4. Smart Google Form Filler (New)")
            self._add_card(
                f'Voice Command: "{name}, fill this form"',
                "Open any Google Form or web form in your browser and tell your assistant to fill it. "
                "The HUD pill hides briefly for a clean PNG screenshot, locates exact input points, and fills answers automatically.",
                accent="#68D391",
            )
            self._add_card(
                "Written Answers + Skip-If-Answered",
                "Uses your private Autofill Profile (Name, Email, Phone, Roll No, College, Department) for factual fields "
                "and your Personal Bio to draft concise written answers. Already-answered questions are skipped.",
            )
            self._add_card(
                "Multi-Page Navigation & Voice Status",
                'Scrolls to the end of each page, clicks "Next" across sections, and speaks every step aloud '
                '("Filling the form", "Moving to the next page", "Filled the form", or simple API error alerts with 3x retry).',
            )

        elif self._step_index == 4:
            self.title_label.configure(text="5. Submit Safety Gate & Private Profile")
            self._add_card(
                "Asks Before Submitting",
                'When the Submit button is reached, the HUD turns red (CONFIRM? · "yes / no") and asks aloud '
                'before clicking Submit. Say "Yes" to submit, or "No" (or stay silent) to review and submit it yourself.',
                accent="#FEB2B2",
            )
            self._add_card(
                "Manual Submit Only Toggle",
                'Prefer to always click Submit yourself? Turn on "Manual Submit Only" under Commands -> '
                "Autofill Profile & Bio.",
            )
            self._add_card(
                "Private Local Storage",
                "Your Gemini API key, Autofill Profile, and Personal Bio are saved locally on your PC in "
                "%APPDATA%\\GestureFlow\\user_settings.json and are never included in packaged builds.",
                accent="#90CDF4",
            )

        # --- QUICK SETUP (Step 6) ---
        elif self._step_index == 5:
            self.title_label.configure(text="6. Quick Setup (Optional)")
            self._add_card(
                "Customize Assistant Name & API Key",
                "Set your assistant trigger word and Gemini API key right here, or update them later "
                "along with your Autofill Profile & Bio inside the Commands window.",
            )

            form = ctk.CTkFrame(self.body_frame, corner_radius=10)
            form.pack(fill="x", pady=8, padx=4)

            row1 = ctk.CTkFrame(form, fg_color="transparent")
            row1.pack(fill="x", padx=14, pady=(12, 6))
            ctk.CTkLabel(row1, text="Assistant Name", width=150, anchor="w").pack(side="left")
            self._name_entry = ctk.CTkEntry(row1, width=320, placeholder_text="MAKDI")
            self._name_entry.insert(0, name)
            self._name_entry.pack(side="right")

            row2 = ctk.CTkFrame(form, fg_color="transparent")
            row2.pack(fill="x", padx=14, pady=(6, 12))
            ctk.CTkLabel(row2, text="Gemini API Key", width=150, anchor="w").pack(side="left")
            self._key_entry = ctk.CTkEntry(row2, width=320, show="*", placeholder_text="Paste your API key (optional)")
            agent_cfg = self.settings.get("agent", {}) or {}
            if agent_cfg.get("api_key"):
                self._key_entry.insert(0, str(agent_cfg["api_key"]))
            self._key_entry.pack(side="right")

            self._save_hint = ctk.CTkLabel(
                self.body_frame,
                text="Tip: Click 'Commands' on the HUD pill next to add your Autofill Profile & Bio.",
                font=("Segoe UI", 11),
                text_color="#A0AEC0",
            )
            self._save_hint.pack(pady=(6, 0))

        self.back_btn.configure(state="normal" if self._step_index > 0 else "disabled")
        self.next_btn.configure(
            text="Finish & Launch" if self._step_index == self._total_steps - 1 else "Next"
        )

    def _save_quick_setup(self) -> None:
        if self._name_entry is not None:
            raw_name = self._name_entry.get().strip() or "MAKDI"
            if raw_name.lower() == "makdi":
                raw_name = "MAKDI"
            self.settings.set_command("makdi_wake", raw_name)

        if self._key_entry is not None:
            agent_cfg = dict(self.settings.get("agent", {}) or {})
            agent_cfg["api_key"] = self._key_entry.get().strip()
            self.settings.set("agent", agent_cfg)

        if self.on_settings_saved is not None:
            self.on_settings_saved()

    def _prev_step(self) -> None:
        if self._step_index > 0:
            self._step_index -= 1
            self._render_step()

    def _next_step(self) -> None:
        if self._step_index < self._total_steps - 1:
            self._step_index += 1
            self._render_step()
        else:
            self._save_quick_setup()
            self._finish()

    def _finish(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.settings.set("tutorial_completed", True)
        self.settings.set("tutorial_version", TUTORIAL_VERSION)
        try:
            self.win.destroy()
        except Exception:
            pass
        if self.on_close is not None:
            self.on_close()