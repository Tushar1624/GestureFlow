import customtkinter as ctk
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager

STATE_COLORS = {
    AppState.STANDBY: ("#4A5568", "SLEEPING"),
    AppState.ACTIVE_CONTROL: ("#2B6CB0", "POINTER ACTIVE"),
    AppState.ACTIVE_DICTATION: ("#2F855A", "WRITING MODE"),
    AppState.TUTORIAL: ("#B7791F", "TUTORIAL"),
}


class GestureFlowHUD:
    def __init__(
        self,
        state_manager: StateManager,
        settings_manager: SettingsManager,
        on_quit=None,
    ):
        self.state_manager = state_manager
        self.settings = settings_manager
        self.on_quit = on_quit

        ctk.set_appearance_mode("dark")
        self.root = ctk.CTk()
        self.root.title("Gesture Flow")
        self.root.geometry("290x56+20+20")
        self.root.attributes("-topmost", True)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self._handle_close)

        # Floating Status Pill Layout
        self.status_badge = ctk.CTkLabel(
            self.root,
            text="SLEEPING",
            width=130,
            height=32,
            corner_radius=16,
            fg_color="#4A5568",
            font=("Segoe UI", 12, "bold"),
        )
        self.status_badge.pack(side="left", padx=(10, 6), pady=10)

        self.settings_btn = ctk.CTkButton(
            self.root,
            text="Commands",
            width=90,
            height=32,
            command=self._open_settings_window,
        )
        self.settings_btn.pack(side="left", padx=4, pady=10)

        self._settings_win = None
        self.state_manager.subscribe(self._on_state_change)

    def _on_state_change(self, old: AppState, new: AppState) -> None:
        # Thread-safe UI update
        self.root.after(0, self._update_badge, new)

    def _update_badge(self, state: AppState) -> None:
        color, label = STATE_COLORS.get(state, ("#4A5568", state.value))
        self.status_badge.configure(fg_color=color, text=label)

    def _open_settings_window(self) -> None:
        if self._settings_win is not None and self._settings_win.winfo_exists():
            self._settings_win.focus()
            return

        win = ctk.CTkToplevel(self.root)
        win.title("Customize Voice Commands")
        win.geometry("420x520")
        win.attributes("-topmost", True)
        self._settings_win = win

        ctk.CTkLabel(
            win,
            text="Set Your Custom Trigger Words",
            font=("Segoe UI", 16, "bold"),
        ).pack(pady=(14, 4))

        ctk.CTkLabel(
            win,
            text="Example: Change 'wake on' to 'utho' or 'right click' to 'dabao'",
            font=("Segoe UI", 11),
            text_color="#A0AEC0",
        ).pack(pady=(0, 10))

        scroll = ctk.CTkScrollableFrame(win, width=370, height=360)
        scroll.pack(padx=16, pady=6, fill="both", expand=True)

        fields = [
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
            ctk.CTkLabel(row, text=label, width=140, anchor="w").pack(side="left", padx=4)
            entry = ctk.CTkEntry(row, width=200)
            entry.insert(0, self.settings.get_command(key))
            entry.pack(side="right", padx=4)
            entries[key] = entry

        status_lbl = ctk.CTkLabel(win, text="", text_color="#48BB78")
        status_lbl.pack(pady=4)

        def save_all():
            for key, entry in entries.items():
                val = entry.get().strip()
                if val:
                    self.settings.set_command(key, val)
            status_lbl.configure(text="Saved! New commands are active immediately.")

        ctk.CTkButton(win, text="Save Commands", command=save_all, height=36).pack(pady=(4, 14))

    def _handle_close(self) -> None:
        if self.on_quit:
            self.on_quit()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()