import queue
from typing import Optional
import customtkinter as ctk
import threading
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager
from ui.tutorial_wizard import TutorialWizard
import time

STATE_META = {
    AppState.STANDBY: ("#4A5568", "SLEEPING", "wake_word"),
    AppState.ACTIVE_CONTROL: ("#2B6CB0", "ACTIVE", "start_writing"),
    AppState.ACTIVE_DICTATION: ("#2F855A", "WRITING", "stop_writing"),
    AppState.TUTORIAL: ("#B7791F", "TUTORIAL", None),
}

MIC_STATE_META = {
    "loading": ("#718096", "MIC LOADING"),
    "listening": ("#2C7A7B", "● LISTENING"),
    "speaking": ("#C53030", "● SPEAKING"),
    "processing": ("#B7791F", "TRANSCRIBING"),
    "off": ("#2D3748", "MIC OFF"),
}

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


class GestureFlowHUD:
    def __init__(
        self,
        state_manager: StateManager,
        settings_manager: SettingsManager,
        agent_engine=None,
        audio_engine=None,
        tts_engine=None,
        on_quit=None,
    ):
        self.state_manager = state_manager
        self.settings = settings_manager
        self.agent_engine = agent_engine
        self.audio_engine = audio_engine
        self.tts_engine = tts_engine
        self.on_quit = on_quit

        self._ui_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._override: Optional[tuple[str, str]] = None
        self._last_badge_sig: Optional[tuple[str, str]] = None
        self._last_mic_sig: Optional[tuple[str, str]] = None
        self._caption_hide_job: Optional[str] = None
        self._closing = False

        ctk.set_appearance_mode("dark")
        self.root = ctk.CTk()
        self.root.title("Gesture Flow")
        self.root.geometry("430x56+20+20")
        self.root.attributes("-topmost", True)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self._handle_close)

        # Top Pill Row
        self.top_row = ctk.CTkFrame(self.root, fg_color="transparent")
        self.top_row.pack(fill="x", padx=10, pady=(10, 6))

        self.status_badge = ctk.CTkLabel(
            self.top_row,
            text="",
            width=195,
            height=34,
            corner_radius=17,
            fg_color="#4A5568",
            font=("Segoe UI", 12, "bold"),
        )
        self.status_badge.pack(side="left", padx=(0, 6))

        self.mic_badge = ctk.CTkLabel(
            self.top_row,
            text="MIC LOADING",
            width=110,
            height=34,
            corner_radius=17,
            fg_color="#718096",
            font=("Segoe UI", 11, "bold"),
        )
        self.mic_badge.pack(side="left", padx=(0, 6))

        self.settings_btn = ctk.CTkButton(
            self.top_row,
            text="Commands",
            width=90,
            height=34,
            command=self._open_settings_window,
        )
        self.settings_btn.pack(side="left")

        # Live Parallel Speech / Assistant Subtitle Tray
        self.caption_label = ctk.CTkLabel(
            self.root,
            text="",
            wraplength=400,
            justify="left",
            anchor="w",
            text_color="#90CDF4",
            font=("Segoe UI", 11),
        )

        self._settings_win = None
        self._tutorial_wizard = None
        self.state_manager.subscribe(self._on_state_change)
        self._render_current_status(force=True)
        self.root.after(40, self._poll_ui_queue)

    # ------------------------------------------------------------------
    # Thread-Safe Entry Points (Safe from ANY worker thread)
    # ------------------------------------------------------------------
    def _on_state_change(self, *args) -> None:
        self._ui_queue.put(("refresh", None))

    def set_override_status(self, text: Optional[str], color: Optional[str] = None) -> None:
        self._ui_queue.put(("override", (text, color)))

    def set_mic_state(self, state: str) -> None:
        self._ui_queue.put(("mic_state", state))

    def show_user_speech(self, text: str, is_final: bool = False) -> None:
        self._ui_queue.put(("user_speech", (text, is_final)))

    def show_assistant_reply(self, text: str, duration_ms: int = 6500) -> None:
        self._ui_queue.put(("assistant_reply", (text, duration_ms)))

    def request_close(self) -> None:
        self._ui_queue.put(("close", None))

    def hide_for_capture(self, timeout: float = 0.5) -> None:
        """Hides the HUD pill from a background thread and waits until hidden."""
        done = threading.Event()
        self._ui_queue.put(("hide_capture", done))
        done.wait(timeout=timeout)
        # Brief settle time for Windows DWM compositor to clear the window frame
        time.sleep(0.05)

    def restore_after_capture(self) -> None:
        """Restores the HUD pill after screen capture completes."""
        self._ui_queue.put(("restore_capture", None))

    # ------------------------------------------------------------------
    # Main-Thread Polling Loop
    # ------------------------------------------------------------------
    def _poll_ui_queue(self) -> None:
        if self._closing:
            return

        while True:
            try:
                action, payload = self._ui_queue.get_nowait()
            except queue.Empty:
                break

            if action == "override":
                text, color = payload
                self._override = (text, color or "#6B46C1") if text else None
            elif action == "mic_state":
                self._apply_mic_state(str(payload))
            elif action == "user_speech":
                text, is_final = payload
                self._apply_user_speech(text, is_final)
            elif action == "assistant_reply":
                text, duration_ms = payload
                name = self.settings.get_assistant_name()
                self._apply_caption(f"{name}: {text}", "#E9D8FD", duration_ms)
            elif action == "hide_capture":
                try:
                    self.root.withdraw()
                    self.root.update_idletasks()
                finally:
                    payload.set()
            elif action == "restore_capture":
                try:
                    self.root.deiconify()
                    self.root.attributes("-topmost", True)
                except Exception:
                    pass
            elif action == "close":
                self._handle_close()
                return

        self._render_current_status()
        self.root.after(40, self._poll_ui_queue)

    def _apply_mic_state(self, state: str) -> None:
        key = state.lower()
        if key == "assistant":
            color = "#6B46C1"
            label = self.settings.get_assistant_name().upper()[:11]
        else:
            color, label = MIC_STATE_META.get(key, ("#4A5568", state.upper()))

        sig = (color, label)
        if sig == self._last_mic_sig:
            return
        self._last_mic_sig = sig
        self.mic_badge.configure(fg_color=color, text=label)

    def _apply_user_speech(self, text: str, is_final: bool) -> None:
        if not is_final:
            display = "You: ..." if text == "..." else f"You: {text}"
            self._apply_caption(display, "#90CDF4", duration_ms=0)
        else:
            self._apply_caption(f'Heard: "{text}"', "#EDF2F7", duration_ms=4200)

    def _apply_caption(self, text: str, color: str, duration_ms: int) -> None:
        if self._caption_hide_job is not None:
            self.root.after_cancel(self._caption_hide_job)
            self._caption_hide_job = None

        self.caption_label.configure(text=text, text_color=color)
        if not self.caption_label.winfo_ismapped():
            self.caption_label.pack(fill="x", padx=14, pady=(0, 8))

        x, y = self.root.winfo_x(), self.root.winfo_y()
        self.root.geometry(f"430x106+{x}+{y}")

        if duration_ms > 0:
            self._caption_hide_job = self.root.after(duration_ms, self._hide_caption)

    def _hide_caption(self) -> None:
        self._caption_hide_job = None
        if self.caption_label.winfo_ismapped():
            self.caption_label.pack_forget()
        x, y = self.root.winfo_x(), self.root.winfo_y()
        self.root.geometry(f"430x56+{x}+{y}")

    def _render_current_status(self, force: bool = False) -> None:
        if self._override is not None:
            label, color = self._override
        else:
            state = self.state_manager.state
            color, base_label, hint_key = STATE_META.get(
                state, ("#4A5568", str(getattr(state, "value", state)), None)
            )
            if hint_key:
                custom_word = (self.settings.get_command(hint_key) or "").strip()
                label = f'{base_label} · "{custom_word}"' if custom_word else base_label
            else:
                label = base_label

        sig = (color, label)
        if force or sig != self._last_badge_sig:
            self._last_badge_sig = sig
            self.status_badge.configure(fg_color=color, text=label)

    # ------------------------------------------------------------------
    # Engine Sync & Guide Launcher
    # ------------------------------------------------------------------
    def _sync_live_engines_from_settings(self) -> None:
        audio_cfg = self.settings.get("audio", {}) or {}
        agent_cfg = self.settings.get("agent", {}) or {}
        assistant_name = self.settings.get_assistant_name()

        if self.audio_engine is not None:
            new_lang = str(audio_cfg.get("language", "english")).lower()
            if hasattr(self.audio_engine, "set_language_mode"):
                self.audio_engine.set_language_mode(new_lang)
            else:
                self.audio_engine.language_mode = new_lang

        if self.agent_engine is not None:
            self.agent_engine.update_config(
                str(agent_cfg.get("api_key", "")),
                str(agent_cfg.get("model", "gemini-3.5-flash-lite")),
                str(agent_cfg.get("language", "auto")),
                assistant_name=assistant_name,
            )

        if self.tts_engine is not None and hasattr(self.tts_engine, "set_voice_mode"):
            self.tts_engine.set_voice_mode(str(agent_cfg.get("voice_mode", "neural_male")))

        self._render_current_status(force=True)

    def _open_tutorial_guide(self) -> None:
        if self._settings_win is not None and self._settings_win.winfo_exists():
            self._settings_win.destroy()
            self._settings_win = None

        if self._tutorial_wizard is not None and self._tutorial_wizard.win.winfo_exists():
            self._tutorial_wizard.win.focus()
            return

        self._tutorial_wizard = TutorialWizard(
            self.settings,
            master=self.root,
            on_settings_saved=self._sync_live_engines_from_settings,
            on_close=lambda: setattr(self, "_tutorial_wizard", None),
        )

    # ------------------------------------------------------------------
    # Settings Window
    # ------------------------------------------------------------------
    def _open_settings_window(self) -> None:
        if self._settings_win is not None and self._settings_win.winfo_exists():
            self._settings_win.focus()
            return

        win = ctk.CTkToplevel(self.root)
        win.title("Gesture Flow Settings")
        win.geometry("460x660")
        win.attributes("-topmost", True)
        self._settings_win = win

        cur_name = self.settings.get_assistant_name()

        header_lbl = ctk.CTkLabel(
            win,
            text=f"Commands, Languages & {cur_name} Settings",
            font=("Segoe UI", 16, "bold"),
        )
        header_lbl.pack(pady=(14, 4))

        ctk.CTkLabel(
            win,
            text="Changes apply immediately and are saved privately on your PC.",
            font=("Segoe UI", 11),
            text_color="#A0AEC0",
        ).pack(pady=(0, 10))

        scroll = ctk.CTkScrollableFrame(win, width=410, height=480)
        scroll.pack(padx=16, pady=6, fill="both", expand=True)

        # --- Languages & Voice ---
        ctk.CTkLabel(scroll, text="Languages & Voice", font=("Segoe UI", 14, "bold")).pack(
            pady=(4, 6), anchor="w", padx=4
        )

        audio_cfg = self.settings.get("audio", {}) or {}
        agent_cfg = self.settings.get("agent", {}) or {}

        typing_row = ctk.CTkFrame(scroll, fg_color="transparent")
        typing_row.pack(fill="x", pady=5)
        ctk.CTkLabel(typing_row, text="Typing Language", width=155, anchor="w").pack(side="left", padx=4)
        typing_var = ctk.StringVar(
            master=win,
            value=TYPING_LANG_REV.get(str(audio_cfg.get("language", "english")).lower(), "English"),
        )
        ctk.CTkOptionMenu(
            typing_row,
            values=list(TYPING_LANG_MAP.keys()),
            variable=typing_var,
            width=215,
        ).pack(side="right", padx=4)

        lang_row = ctk.CTkFrame(scroll, fg_color="transparent")
        lang_row.pack(fill="x", pady=5)
        assistant_lang_lbl = ctk.CTkLabel(lang_row, text=f"{cur_name} Language", width=155, anchor="w")
        assistant_lang_lbl.pack(side="left", padx=4)
        assistant_lang_var = ctk.StringVar(
            master=win,
            value=ASSISTANT_LANG_REV.get(str(agent_cfg.get("language", "auto")).lower(), "Auto (Match Me)"),
        )
        ctk.CTkOptionMenu(
            lang_row,
            values=list(ASSISTANT_LANG_MAP.keys()),
            variable=assistant_lang_var,
            width=215,
        ).pack(side="right", padx=4)

        voice_row = ctk.CTkFrame(scroll, fg_color="transparent")
        voice_row.pack(fill="x", pady=5)
        assistant_voice_lbl = ctk.CTkLabel(voice_row, text=f"{cur_name} Voice", width=155, anchor="w")
        assistant_voice_lbl.pack(side="left", padx=4)
        voice_var = ctk.StringVar(
            master=win,
            value=VOICE_MODE_REV.get(
                str(agent_cfg.get("voice_mode", "neural_male")).lower(),
                "Neural Male (Prabhat/Madhur)",
            ),
        )
        ctk.CTkOptionMenu(
            voice_row,
            values=list(VOICE_MODE_MAP.keys()),
            variable=voice_var,
            width=215,
        ).pack(side="right", padx=4)

        # --- Voice Trigger Words ---
        ctk.CTkLabel(scroll, text="Voice Trigger Words", font=("Segoe UI", 14, "bold")).pack(
            pady=(16, 6), anchor="w", padx=4
        )

        fields = [
            ("MAKDI_wake", "Assistant Name / Trigger"),
            ("wake_word", "Wake Up / Start"),
            ("sleep_word", "Sleep / Pause"),
            ("start_writing", "Start Writing Mode"),
            ("stop_writing", "Stop Writing Mode"),
            ("left_click", "Left Click"),
            ("right_click", "Right Click"),
            ("double_click", "Double Click"),
            ("scroll_up", "Scroll Up"),
            ("scroll_down", "Scroll Down"),
            ("backspace", "Backspace"),
        ]

        entries = {}
        for key, label in fields:
            row = ctk.CTkFrame(scroll, fg_color="transparent")
            row.pack(fill="x", pady=5)
            ctk.CTkLabel(row, text=label, width=155, anchor="w").pack(side="left", padx=4)
            entry = ctk.CTkEntry(row, width=215)
            entry.insert(0, self.settings.get_command(key))
            entry.pack(side="right", padx=4)
            entries[key] = entry

        # --- AI Settings (Gemini) ---
        ai_section_lbl = ctk.CTkLabel(scroll, text=f"{cur_name} AI (Gemini)", font=("Segoe UI", 14, "bold"))
        ai_section_lbl.pack(pady=(16, 6), anchor="w", padx=4)

        key_row = ctk.CTkFrame(scroll, fg_color="transparent")
        key_row.pack(fill="x", pady=5)
        ctk.CTkLabel(key_row, text="Gemini API Key", width=155, anchor="w").pack(side="left", padx=4)
        api_key_entry = ctk.CTkEntry(key_row, width=215, show="*", placeholder_text="Paste your own API key")
        api_key_entry.insert(0, str(agent_cfg.get("api_key", "")))
        api_key_entry.pack(side="right", padx=4)

        model_row = ctk.CTkFrame(scroll, fg_color="transparent")
        model_row.pack(fill="x", pady=5)
        ctk.CTkLabel(model_row, text="Gemini Model", width=155, anchor="w").pack(side="left", padx=4)
        model_var = ctk.StringVar(
            master=win,
            value=str(agent_cfg.get("model", "gemini-3.5-flash-lite")),
        )
        ctk.CTkOptionMenu(
            model_row,
            values=["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
            variable=model_var,
            width=215,
        ).pack(side="right", padx=4)

        # --- Autofill Profile & Bio (Form Filler) ---
        ctk.CTkLabel(
            scroll,
            text="Autofill Profile & Bio (Private)",
            font=("Segoe UI", 14, "bold"),
        ).pack(pady=(16, 6), anchor="w", padx=4)

        autofill_cfg = self.settings.get_autofill_profile()
        autofill_fields = [
            ("full_name", "Full Name", "e.g., Tushar Parashar"),
            ("email", "Email Address", "e.g., you@example.com"),
            ("phone", "Phone Number", "Optional"),
            ("roll_no", "Roll / ID Number", "Optional"),
            ("college", "College / Organization", "Optional"),
            ("department", "Department / Branch", "Optional"),
        ]

        autofill_entries = {}
        for key, label, placeholder in autofill_fields:
            row = ctk.CTkFrame(scroll, fg_color="transparent")
            row.pack(fill="x", pady=4)
            ctk.CTkLabel(row, text=label, width=155, anchor="w").pack(side="left", padx=4)
            entry = ctk.CTkEntry(row, width=215, placeholder_text=placeholder)
            val = str(autofill_cfg.get(key, ""))
            if val:
                entry.insert(0, val)
            entry.pack(side="right", padx=4)
            autofill_entries[key] = entry

        ctk.CTkLabel(
            scroll,
            text="Personal Bio / Context (used for written answers)",
            anchor="w",
            font=("Segoe UI", 12),
        ).pack(fill="x", padx=4, pady=(8, 2))

        bio_box = ctk.CTkTextbox(scroll, width=380, height=85, wrap="word")
        bio_text = str(autofill_cfg.get("bio_context", ""))
        if bio_text:
            bio_box.insert("0.0", bio_text)
        bio_box.pack(fill="x", padx=4, pady=(0, 8))

        manual_submit_var = ctk.BooleanVar(
            master=win,
            value=bool(autofill_cfg.get("manual_submit_only", False)),
        )
        ctk.CTkSwitch(
            scroll,
            text="Manual Submit Only (never ask to click Submit)",
            variable=manual_submit_var,
        ).pack(anchor="w", padx=4, pady=(2, 10))

        status_lbl = ctk.CTkLabel(win, text="", text_color="#48BB78")
        status_lbl.pack(pady=4)

        def save_all() -> None:
            for key, entry in entries.items():
                val = entry.get().strip()
                if val:
                    self.settings.set_command(key, val)

            new_typing_lang = TYPING_LANG_MAP[typing_var.get()]
            cur_audio = self.settings.get("audio", {}) or {}
            self.settings.set(
                "audio",
                {
                    "model_size": cur_audio.get("model_size", "base"),
                    "language": new_typing_lang,
                },
            )

            self.settings.set(
                "agent",
                {
                    "api_key": api_key_entry.get().strip(),
                    "model": model_var.get(),
                    "language": ASSISTANT_LANG_MAP[assistant_lang_var.get()],
                    "voice_mode": VOICE_MODE_MAP[voice_var.get()],
                },
            )

            self.settings.set(
                "autofill",
                {
                    "full_name": autofill_entries["full_name"].get().strip(),
                    "email": autofill_entries["email"].get().strip(),
                    "phone": autofill_entries["phone"].get().strip(),
                    "roll_no": autofill_entries["roll_no"].get().strip(),
                    "college": autofill_entries["college"].get().strip(),
                    "department": autofill_entries["department"].get().strip(),
                    "bio_context": bio_box.get("0.0", "end").strip(),
                    "manual_submit_only": bool(manual_submit_var.get()),
                },
            )

            self._sync_live_engines_from_settings()

            new_name = self.settings.get_assistant_name()
            header_lbl.configure(text=f"Commands, Languages & {new_name} Settings")
            assistant_lang_lbl.configure(text=f"{new_name} Language")
            assistant_voice_lbl.configure(text=f"{new_name} Voice")
            ai_section_lbl.configure(text=f"{new_name} AI (Gemini)")
            status_lbl.configure(text=f"Saved! Languages, profile & {new_name} settings updated.")

        btn_row = ctk.CTkFrame(win, fg_color="transparent")
        btn_row.pack(pady=(4, 14))

        ctk.CTkButton(btn_row, text="Save Settings", command=save_all, height=36, width=160).pack(
            side="left", padx=6
        )
        ctk.CTkButton(
            btn_row,
            text="Open Quick Guide",
            height=36,
            width=150,
            fg_color="#4A5568",
            hover_color="#2D3748",
            command=self._open_tutorial_guide,
        ).pack(side="left", padx=6)

    def _handle_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        if self.on_quit:
            self.on_quit()
        self.root.destroy()

    def run_with_startup_tutorial(self, on_ready) -> None:
        """Hides the HUD pill, runs the onboarding wizard on the single Tk root, then launches."""
        self.root.withdraw()

        def _after_tutorial() -> None:
            self._tutorial_wizard = None
            on_ready()
            self._render_current_status(force=True)
            self.root.deiconify()

        def _launch_tutorial() -> None:
            self._tutorial_wizard = TutorialWizard(
                self.settings,
                master=self.root,
                on_close=_after_tutorial,
            )

        self.root.after(20, _launch_tutorial)
        self.root.mainloop()

    def run(self) -> None:
        self.root.mainloop()