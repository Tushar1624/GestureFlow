import webbrowser
from typing import Callable, Optional
import customtkinter as ctk

from core.settings_manager import SettingsManager

AI_STUDIO_KEYS_URL = "https://aistudio.google.com/api-keys"
TUTORIAL_VERSION = 3

TYPING_LANG_MAP = {
    "English": "english",
    "Hindi": "hindi",
    "Hinglish": "hinglish",
}
TYPING_LANG_REV = {v: k for k, v in TYPING_LANG_MAP.items()}

ASSISTANT_LANG_MAP = {
    "Auto (Match Me)": "auto",
    "English": "english",
    "Hindi": "hindi",
    "Hinglish": "hinglish",
}
ASSISTANT_LANG_REV = {v: k for k, v in ASSISTANT_LANG_MAP.items()}

VOICE_MODE_MAP = {
    "Fast Offline (Instant)": "offline_fast",
    "Neural Male (Prabhat/Madhur)": "neural_male",
    "Neural Female (Neerja/Swara)": "neural_female",
}
VOICE_MODE_REV = {v: k for k, v in VOICE_MODE_MAP.items()}


class TutorialWizard:
    """Interactive 6-step onboarding wizard with dynamic AI assistant naming (default: MAKDI)."""

    TOTAL_STEPS = 6

    def __init__(
        self,
        settings: SettingsManager,
        master=None,
        on_settings_saved: Optional[Callable[[], None]] = None,
        on_close: Optional[Callable[[], None]] = None,
    ):
        self.settings = settings
        self._standalone = master is None
        self._on_settings_saved = on_settings_saved
        self._on_close = on_close
        self._step = 0
        self._closing = False

        ctk.set_appearance_mode("dark")
        if self._standalone:
            self.win = ctk.CTk()
        else:
            self.win = ctk.CTkToplevel(master)

        self.win.title("Gesture Flow v2.0 — Quick Guide & Setup")
        self.win.geometry("620x580")
        self.win.attributes("-topmost", True)
        self.win.resizable(False, False)
        self.win.protocol("WM_DELETE_WINDOW", self._skip_or_close)

        audio_cfg = self.settings.get("audio", {}) or {}
        agent_cfg = self.settings.get("agent", {}) or {}

        self._typing_lang_var = ctk.StringVar(
            master=self.win,
            value=TYPING_LANG_REV.get(str(audio_cfg.get("language", "english")).lower(), "English"),
        )
        self._assistant_lang_var = ctk.StringVar(
            master=self.win,
            value=ASSISTANT_LANG_REV.get(str(agent_cfg.get("language", "auto")).lower(), "Auto (Match Me)"),
        )
        self._voice_mode_var = ctk.StringVar(
            master=self.win,
            value=VOICE_MODE_REV.get(
                str(agent_cfg.get("voice_mode", "neural_male")).lower(),
                "Neural Male (Prabhat/Madhur)",
            ),
        )
        self._model_var = ctk.StringVar(
            master=self.win,
            value=str(agent_cfg.get("model", "gemini-3.5-flash-lite")),
        )
        self._api_key_var = ctk.StringVar(
            master=self.win,
            value=str(agent_cfg.get("api_key", "")),
        )
        self._assistant_name_var = ctk.StringVar(
            master=self.win,
            value=self.settings.get_assistant_name(),
        )

        self.header_frame = ctk.CTkFrame(self.win, fg_color="transparent")
        self.header_frame.pack(fill="x", padx=24, pady=(18, 8))

        self.step_badge = ctk.CTkLabel(
            self.header_frame,
            text="",
            corner_radius=12,
            fg_color="#2B6CB0",
            padx=10,
            pady=4,
            font=("Segoe UI", 11, "bold"),
        )
        self.step_badge.pack(side="left")

        self.progress = ctk.CTkProgressBar(self.header_frame, width=380, height=10)
        self.progress.pack(side="right", pady=8)

        self.body_frame = ctk.CTkFrame(self.win, corner_radius=12, fg_color="#1A202C")
        self.body_frame.pack(fill="both", expand=True, padx=24, pady=8)

        self.footer = ctk.CTkFrame(self.win, fg_color="transparent")
        self.footer.pack(fill="x", padx=24, pady=(8, 18))

        self.back_btn = ctk.CTkButton(
            self.footer,
            text="Back",
            width=95,
            fg_color="#4A5568",
            hover_color="#2D3748",
            command=self._prev_step,
        )
        self.back_btn.pack(side="left")

        self.skip_btn = ctk.CTkButton(
            self.footer,
            text="Skip Guide",
            width=100,
            fg_color="transparent",
            border_width=1,
            border_color="#4A5568",
            command=self._skip_or_close,
        )
        self.skip_btn.pack(side="left", padx=(10, 0))

        self.next_btn = ctk.CTkButton(
            self.footer,
            text="Next",
            width=140,
            command=self._next_step,
        )
        self.next_btn.pack(side="right")

        self._render_step()
        self.win.focus_force()

    def _name(self) -> str:
        raw = self._assistant_name_var.get().strip() if self._assistant_name_var else "MAKDI"
        if not raw:
            return "MAKDI"
        if raw.lower() == "MAKDI":
            return "MAKDI"
        return raw.title() if raw.islower() else raw

    def _clear_body(self) -> None:
        for child in self.body_frame.winfo_children():
            child.destroy()

    def _add_title(self, title: str, subtitle: str) -> None:
        ctk.CTkLabel(
            self.body_frame,
            text=title,
            font=("Segoe UI", 20, "bold"),
            anchor="w",
        ).pack(fill="x", padx=20, pady=(16, 4))

        ctk.CTkLabel(
            self.body_frame,
            text=subtitle,
            font=("Segoe UI", 12),
            text_color="#A0AEC0",
            wraplength=520,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 10))

    def _add_card(self, heading: str, body: str, accent: str = "#2D3748") -> None:
        card = ctk.CTkFrame(self.body_frame, corner_radius=10, fg_color=accent)
        card.pack(fill="x", padx=20, pady=5)

        ctk.CTkLabel(
            card,
            text=heading,
            font=("Segoe UI", 13, "bold"),
            anchor="w",
        ).pack(fill="x", padx=14, pady=(9, 2))

        ctk.CTkLabel(
            card,
            text=body,
            font=("Segoe UI", 12),
            text_color="#E2E8F0",
            wraplength=500,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=14, pady=(0, 9))

    def _render_step(self) -> None:
        self._clear_body()
        self.step_badge.configure(text=f"STEP {self._step + 1} OF {self.TOTAL_STEPS}")
        self.progress.set((self._step + 1) / self.TOTAL_STEPS)

        self.back_btn.configure(state="normal" if self._step > 0 else "disabled")
        is_last = self._step == self.TOTAL_STEPS - 1
        self.next_btn.configure(text="Finish & Launch" if is_last else "Next")

        renderers = [
            self._step_1_core_controls,
            self._step_2_ai_assistant,
            self._step_3_dynamic_hud_and_parallel_speech,
            self._step_4_safety_confirmations,
            self._step_5_languages_voices_and_key,
            self._step_6_try_first_commands,
        ]
        renderers[self._step]()

    def _step_1_core_controls(self) -> None:
        name = self._name()
        wake = self.settings.get_command("wake_word") or "wake on"
        sleep = self.settings.get_command("sleep_word") or "wake off"
        start_w = self.settings.get_command("start_writing") or "start writing"
        stop_w = self.settings.get_command("stop_writing") or "stop writing"

        self._add_title(
            "Welcome to Gesture Flow v2.0",
            f"Control your Windows PC touchlessly with hand gestures, offline voice dictation, and {name} — your customizable AI voice assistant.",
        )
        self._add_card(
            "Touchless Pointer & Pinch Clicks",
            "Point with your index finger to move the cursor smoothly. Pinch index + thumb to click, or use voice fallbacks like 'left click', 'right click', 'scroll up', and 'scroll down'.",
        )
        self._add_card(
            "3 Offline Voice Modes",
            f'• SLEEPING — Say "{wake}" to activate pointer tracking.\n'
            f'• ACTIVE — Say "{sleep}" to pause, or "{start_w}" to dictate text.\n'
            f'• WRITING — Speak naturally to type; say "{stop_w}" to return.',
        )
        self._add_card(
            "Emergency Kill Switch",
            "Press Ctrl + Shift + Q at any moment to immediately close Gesture Flow and release pointer control.",
            accent="#3B2327",
        )

    def _step_2_ai_assistant(self) -> None:
        name = self._name()
        self._add_title(
            f"{name} — Smart Voice Assistant",
            f'Say "{name}" followed by any task or question. Works in SLEEPING and ACTIVE modes (paused during WRITING mode so it never interrupts typing).',
        )

        rename_row = ctk.CTkFrame(self.body_frame, corner_radius=10, fg_color="#1E3A5F")
        rename_row.pack(fill="x", padx=20, pady=(0, 6))
        ctk.CTkLabel(
            rename_row,
            text="Name your assistant (default: MAKDI):",
            font=("Segoe UI", 12, "bold"),
        ).pack(side="left", padx=12, pady=10)
        ctk.CTkEntry(
            rename_row,
            textvariable=self._assistant_name_var,
            width=180,
            placeholder_text="MAKDI",
        ).pack(side="right", padx=12, pady=10)

        self._add_card(
            "Direct Web & YouTube Control",
            f'• "{name}, open Not Your Type channel on YouTube" — opens the creator\'s channel directly.\n'
            f'• "{name}, search Python tutorials on Google" or open any website URL.',
        )
        self._add_card(
            "Windows System Control & Multi-Step Tasks",
            "Chain multiple actions in one sentence: open apps (Notepad, Chrome, VS Code, Calculator, Settings), set speaker volume (0–100%), create folders on Desktop/Documents, or check laptop battery.",
        )
        self._add_card(
            "Natural Q&A in English, Hindi & Hinglish",
            f'Ask anything anytime — e.g., "{name}, what is recursion?" or "{name}, bhai battery check karo aur notepad kholo".',
        )

    def _step_3_dynamic_hud_and_parallel_speech(self) -> None:
        name = self._name()
        self._add_title(
            "Live HUD, Parallel Captions & Barge-In",
            "The floating status bar updates in real time so you always see what Gesture Flow is doing and hearing.",
        )

        pill_row = ctk.CTkFrame(self.body_frame, fg_color="#111827", corner_radius=10)
        pill_row.pack(fill="x", padx=20, pady=(4, 8))

        pills = [
            ('SLEEPING · "wake on"', "#4A5568"),
            ("● LISTENING", "#2C7A7B"),
            ("● SPEAKING", "#C53030"),
            (f"{name.upper()[:10]} THINKING...", "#6B46C1"),
        ]
        for text, color in pills:
            ctk.CTkLabel(
                pill_row,
                text=text,
                fg_color=color,
                corner_radius=14,
                padx=10,
                pady=5,
                font=("Segoe UI", 11, "bold"),
            ).pack(side="left", padx=6, pady=10)

        self._add_card(
            "Live Mic Indicator + Parallel Speech Captions",
            "When ready, the mic badge glows teal (● LISTENING). The instant you start talking, LISTENING turns off and flips to red (● SPEAKING) while your words stream live below the pill ('You: ...') in parallel with your speech.",
        )
        self._add_card(
            f"Voice Barge-In (Interrupt {name} Anytime)",
            f"If {name} is speaking a long answer, simply start speaking clearly — {name} stops mid-sentence right away so you can give your next command without waiting.",
        )

    def _step_4_safety_confirmations(self) -> None:
        name = self._name()
        self._add_title(
            "Spoken Safety Confirmations",
            f"Sensitive actions are protected by a built-in safety gate so {name} never closes apps, deletes files, or powers off your PC by mistake.",
        )

        banner = ctk.CTkFrame(self.body_frame, fg_color="#742A2A", corner_radius=10)
        banner.pack(fill="x", padx=20, pady=(2, 8))
        ctk.CTkLabel(
            banner,
            text='CONFIRM? · "yes / no"   —   Waits 12 seconds, auto-cancels on silence',
            font=("Segoe UI", 12, "bold"),
            text_color="#FED7D7",
        ).pack(padx=12, pady=10)

        self._add_card(
            "Protected Actions",
            "• Closing running apps (Notepad, Chrome, VS Code, Spotify, etc.)\n"
            "• Deleting files or folders (strictly restricted to Desktop & Documents)\n"
            "• Power actions: Lock, Sleep, Restart, or Shutdown",
        )
        self._add_card(
            "Approve or Cancel by Voice (English & Hinglish)",
            f"When the pill turns red and {name} asks 'Are you sure?':\n"
            "• Approve: Say 'Yes', 'Confirm', 'Haan', or 'Kar do'.\n"
            "• Cancel: Say 'No', 'Cancel', 'Nahi', 'Mat karo' — or stay silent.\n"
            "• Critical Windows system processes and Gesture Flow are always protected.",
        )

    def _step_5_languages_voices_and_key(self) -> None:
        name = self._name()
        self._add_title(
            f"Languages, {name} Voice & Private API Key",
            f"Customize Typing Language, {name}'s language, voice style, wake name, and your own Gemini API key. Settings stay privately on your PC.",
        )

        form = ctk.CTkFrame(self.body_frame, fg_color="transparent")
        form.pack(fill="both", expand=True, padx=20, pady=2)

        def _row(label_text: str):
            r = ctk.CTkFrame(form, fg_color="transparent")
            r.pack(fill="x", pady=5)
            ctk.CTkLabel(r, text=label_text, width=175, anchor="w", font=("Segoe UI", 12)).pack(
                side="left", padx=(0, 8)
            )
            return r

        r0 = _row("Assistant Name / Wake Word")
        ctk.CTkEntry(r0, textvariable=self._assistant_name_var, width=250).pack(side="right")

        r1 = _row("Typing Language")
        ctk.CTkOptionMenu(
            r1, values=list(TYPING_LANG_MAP.keys()), variable=self._typing_lang_var, width=250
        ).pack(side="right")

        r2 = _row(f"{name} Reply Language")
        ctk.CTkOptionMenu(
            r2, values=list(ASSISTANT_LANG_MAP.keys()), variable=self._assistant_lang_var, width=250
        ).pack(side="right")

        r3 = _row(f"{name} Voice Mode")
        ctk.CTkOptionMenu(
            r3, values=list(VOICE_MODE_MAP.keys()), variable=self._voice_mode_var, width=250
        ).pack(side="right")

        r4 = _row("Gemini Model")
        ctk.CTkOptionMenu(
            r4,
            values=["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
            variable=self._model_var,
            width=250,
        ).pack(side="right")

        r5 = _row("Your Gemini API Key")
        ctk.CTkEntry(
            r5,
            textvariable=self._api_key_var,
            show="*",
            placeholder_text="Paste your own key (optional now)",
            width=250,
        ).pack(side="right")

        hint_row = ctk.CTkFrame(form, fg_color="transparent")
        hint_row.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(
            hint_row,
            text="Neural voices auto-switch English/Hindi & fall back offline.",
            font=("Segoe UI", 11),
            text_color="#A0AEC0",
        ).pack(side="left")

        ctk.CTkButton(
            hint_row,
            text="Get Free Key",
            width=110,
            height=28,
            fg_color="#2B6CB0",
            command=lambda: webbrowser.open(AI_STUDIO_KEYS_URL),
        ).pack(side="right")

    def _step_6_try_first_commands(self) -> None:
        name = self._name()
        self._add_title(
            "You're Ready! Try These Commands",
            f"Click 'Finish & Launch' to save your preferences and start using {name}:",
        )
        self._add_card(
            "1. Multi-Step Web & System Command",
            f'Say: "{name}, open Not Your Type channel on YouTube and set volume to 40 percent."',
        )
        self._add_card(
            "2. Hinglish & General Q&A",
            f'Say: "{name}, bhai battery check karo aur notepad kholo" — or ask "{name}, what is your name?".',
        )
        self._add_card(
            "3. Safety Confirmation Test",
            f'Say: "{name}, close Notepad" — watch the pill turn red, then say "No" (or "Nahi") to cancel safely, or "Yes" (or "Haan") to close it.',
        )
        self._add_card(
            "Rename Anytime",
            "Click the Commands button on the floating HUD pill to rename your assistant, change trigger words, switch languages/voices, or re-open this guide.",
            accent="#1E3A5F",
        )

    def _save_wizard_settings(self) -> None:
        chosen_name = self._assistant_name_var.get().strip() or "MAKDI"
        self.settings.set_command("MAKDI_wake", chosen_name)

        cur_audio = self.settings.get("audio", {}) or {}
        self.settings.set(
            "audio",
            {
                "model_size": cur_audio.get("model_size", "base"),
                "language": TYPING_LANG_MAP.get(self._typing_lang_var.get(), "english"),
            },
        )

        self.settings.set(
            "agent",
            {
                "api_key": self._api_key_var.get().strip(),
                "model": self._model_var.get(),
                "language": ASSISTANT_LANG_MAP.get(self._assistant_lang_var.get(), "auto"),
                "voice_mode": VOICE_MODE_MAP.get(self._voice_mode_var.get(), "neural_male"),
            },
        )

        self.settings.set("tutorial_completed", True)
        self.settings.set("tutorial_version", TUTORIAL_VERSION)

        if self._on_settings_saved is not None:
            self._on_settings_saved()

    def _close_cleanly(self) -> None:
        if self._closing:
            return
        self._closing = True

        for btn in (self.back_btn, self.skip_btn, self.next_btn):
            try:
                btn.configure(state="disabled")
            except Exception:
                pass

        # Hide immediately so the transition feels instant
        try:
            self.win.withdraw()
        except Exception:
            pass

        if self._on_close is not None:
            self._on_close()

        def _finalize_destroy() -> None:
            # Release StringVars on the main thread inside mainloop so worker GC never touches Tcl
            self._typing_lang_var = None
            self._assistant_lang_var = None
            self._voice_mode_var = None
            self._model_var = None
            self._api_key_var = None
            self._assistant_name_var = None
            try:
                if self.win.winfo_exists():
                    self.win.destroy()
            except Exception:
                pass

        if self._standalone:
            _finalize_destroy()
        else:
            # Allow CustomTkinter's 100ms button click animation to finish before destroying
            self.win.after(150, _finalize_destroy)

    def _prev_step(self) -> None:
        if self._step > 0:
            self._step -= 1
            self._render_step()

    def _next_step(self) -> None:
        if self._step < self.TOTAL_STEPS - 1:
            self._step += 1
            self._render_step()
        else:
            self._save_wizard_settings()
            self._close_cleanly()

    def _skip_or_close(self) -> None:
        self.settings.set("tutorial_completed", True)
        self.settings.set("tutorial_version", TUTORIAL_VERSION)
        self._close_cleanly()

    def run(self) -> None:
        if self._standalone:
            self.win.mainloop()