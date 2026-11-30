import cv2
import customtkinter as ctk
from PIL import Image

from core.action_bus import ActionBus
from core.gesture_mapper import GestureMapper
from core.os_controller import OSController
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager
from core.vision_engine import VisionEngine


class TutorialWizard:
    def __init__(self, settings: SettingsManager):
        self.settings = settings
        self.step = 0

        # Live practice subsystems (active only during Step 2)
        self._vision: VisionEngine | None = None
        self._controller: OSController | None = None
        self._cam_running = False
        self._cam_label = None
        self._cmd_entries = {}

        ctk.set_appearance_mode("dark")
        self.root = ctk.CTk()
        self.root.title("Welcome to Gesture Flow - Setup Tutorial")
        self.root.geometry("680x580")
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self._finish_tutorial)

        # Header
        self.title_lbl = ctk.CTkLabel(self.root, text="", font=("Segoe UI", 20, "bold"))
        self.title_lbl.pack(pady=(18, 4))

        self.step_lbl = ctk.CTkLabel(self.root, text="", font=("Segoe UI", 12), text_color="#A0AEC0")
        self.step_lbl.pack(pady=(0, 10))

        # Main content area
        self.content = ctk.CTkFrame(self.root, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=28, pady=4)

        # Footer navigation
        footer = ctk.CTkFrame(self.root, fg_color="transparent")
        footer.pack(fill="x", padx=28, pady=16)

        self.back_btn = ctk.CTkButton(footer, text="Back", width=110, height=38, command=self._prev_step)
        self.back_btn.pack(side="left")

        self.next_btn = ctk.CTkButton(footer, text="Next", width=160, height=38, command=self._next_step)
        self.next_btn.pack(side="right")

        self._render_step()

    def _clear_content(self) -> None:
        self._stop_live_practice()
        for widget in self.content.winfo_children():
            widget.destroy()

    def _render_step(self) -> None:
        self._clear_content()
        self.step_lbl.configure(text=f"Step {self.step + 1} of 4")
        self.back_btn.configure(state="normal" if self.step > 0 else "disabled")

        if self.step == 0:
            self._build_step_welcome()
            self.next_btn.configure(text="Start Practice")
        elif self.step == 1:
            self._build_step_live_practice()
            self.next_btn.configure(text="Next")
        elif self.step == 2:
            self._build_step_commands()
            self.next_btn.configure(text="Save & Next")
        elif self.step == 3:
            self._build_step_ready()
            self.next_btn.configure(text="Launch Gesture Flow")

    # --- Step 1: Hand Gestures Overview ---
    def _build_step_welcome(self) -> None:
        self.title_lbl.configure(text="Control Your Laptop Hands-Free")

        cards = [
            ("Move Pointer", "Raise your hand in front of the webcam. Your index knuckle smoothly guides the cursor."),
            ("Left Click & Drag", "Pinch Thumb + Index once to click, twice for double-click, or hold to drag."),
            ("Right Click", "Pinch Thumb + Middle finger together."),
            ("Scroll Up / Down", "Raise Index + Middle fingers together and move your hand up or down."),
            ("Emergency Stop", "Press Ctrl + Shift + Q at any time to immediately shut down Gesture Flow."),
        ]

        for heading, desc in cards:
            box = ctk.CTkFrame(self.content)
            box.pack(fill="x", pady=5)
            ctk.CTkLabel(box, text=heading, font=("Segoe UI", 13, "bold"), anchor="w").pack(
                fill="x", padx=12, pady=(6, 0)
            )
            ctk.CTkLabel(
                box, text=desc, font=("Segoe UI", 11), text_color="#CBD5E0", anchor="w", justify="left"
            ).pack(fill="x", padx=12, pady=(0, 6))

    # --- Step 2: Interactive Live Pointer Practice ---
    def _build_step_live_practice(self) -> None:
        self.title_lbl.configure(text="Try It Live: Move & Pinch!")
        ctk.CTkLabel(
            self.content,
            text="Your finger pointer is ACTIVE now! Move your cursor to hit both targets below.",
            font=("Segoe UI", 12),
            text_color="#63B3ED",
        ).pack(pady=(0, 8))

        # Live annotated webcam feed
        self._cam_label = ctk.CTkLabel(self.content, text="Starting hand tracking...", width=420, height=250)
        self._cam_label.pack(pady=4)

        # Interactive Practice Targets
        targets_row = ctk.CTkFrame(self.content, fg_color="transparent")
        targets_row.pack(fill="x", pady=(12, 4))

        left_btn = ctk.CTkButton(
            targets_row,
            text="1. Left Pinch Here\n(Thumb + Index)",
            width=260,
            height=64,
            font=("Segoe UI", 13, "bold"),
            fg_color="#2B6CB0",
            command=lambda: left_btn.configure(text="Left Click Passed!", fg_color="#2F855A"),
        )
        left_btn.pack(side="left", padx=10, expand=True)

        right_btn = ctk.CTkButton(
            targets_row,
            text="2. Right Pinch Here\n(Thumb + Middle)",
            width=260,
            height=64,
            font=("Segoe UI", 13, "bold"),
            fg_color="#805AD5",
            command=lambda: None,  # Ignore left clicks on the right-click target
        )
        right_btn.bind(
            "<Button-3>",
            lambda _e: right_btn.configure(text="Right Click Passed!", fg_color="#2F855A"),
        )
        right_btn.pack(side="right", padx=10, expand=True)

        # Boot temporary live Vision + OSController for hands-on practice
        bus = ActionBus()
        state_mgr = StateManager(AppState.ACTIVE_CONTROL)
        mapper = GestureMapper(bus, self.settings.get("gestures", {}))

        self._controller = OSController(bus, on_emergency_stop=lambda: self.root.after(0, self._finish_tutorial))
        self._vision = VisionEngine(mapper, state_mgr, show_preview=False)
        self._controller.start()
        self._vision.start()

        self._cam_running = True
        self._update_practice_frame()

    def _update_practice_frame(self) -> None:
        if not self._cam_running or self._vision is None:
            return

        frame = self._vision.get_latest_frame()
        if frame is not None:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(rgb)
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(420, 250))
            if self._cam_label and self._cam_label.winfo_exists():
                self._cam_label.configure(image=ctk_img, text="")
                self._cam_label._img_ref = ctk_img

        self.root.after(30, self._update_practice_frame)

    def _stop_live_practice(self) -> None:
        self._cam_running = False
        if self._vision is not None:
            self._vision.stop()
            self._vision = None
        if self._controller is not None:
            self._controller.stop()
            self._controller = None

    # --- Step 3: Customize Voice Triggers ---
    def _build_step_commands(self) -> None:
        self.title_lbl.configure(text="Customize Your Voice Triggers")
        ctk.CTkLabel(
            self.content,
            text="Keep the defaults or set your own words (e.g., 'utho' for wake, 'dabao' for click).",
            font=("Segoe UI", 12),
            text_color="#CBD5E0",
        ).pack(pady=(0, 12))

        fields = [
            ("wake_word", "Wake Up / Start Control"),
            ("sleep_word", "Sleep / Pause Control"),
            ("start_writing", "Start Writing Mode"),
            ("stop_writing", "Stop Writing Mode"),
            ("right_click", "Voice Right Click"),
            ("double_click", "Voice Double Click"),
        ]

        self._cmd_entries = {}
        for key, label in fields:
            row = ctk.CTkFrame(self.content, fg_color="transparent")
            row.pack(fill="x", pady=6)
            ctk.CTkLabel(row, text=label, width=200, anchor="w", font=("Segoe UI", 12)).pack(side="left")
            entry = ctk.CTkEntry(row, width=260)
            entry.insert(0, self.settings.get_command(key))
            entry.pack(side="right")
            self._cmd_entries[key] = entry

    # --- Step 4: Ready to Launch ---
    def _build_step_ready(self) -> None:
        self.title_lbl.configure(text="You're All Set!")

        wake = self.settings.get_command("wake_word")
        write = self.settings.get_command("start_writing")
        sleep = self.settings.get_command("sleep_word")

        summary = (
            f"1. When Gesture Flow starts, it will ask you aloud to pick English, Hindi, or Hinglish.\n\n"
            f"2. It starts in SLEEPING mode so your mouse won't move accidentally.\n\n"
            f"3. Say \"{wake}\" to activate your finger pointer & voice mouse commands.\n\n"
            f"4. Say \"{write}\" whenever you want to dictate text.\n\n"
            f"5. Say \"{sleep}\" to pause, or click 'Commands' on the floating pill anytime."
        )
        ctk.CTkLabel(
            self.content,
            text=summary,
            font=("Segoe UI", 13),
            justify="left",
            wraplength=560,
        ).pack(pady=24)

    def _prev_step(self) -> None:
        if self.step > 0:
            self.step -= 1
            self._render_step()

    def _next_step(self) -> None:
        if self.step == 2:
            for key, entry in self._cmd_entries.items():
                val = entry.get().strip()
                if val:
                    self.settings.set_command(key, val)

        if self.step < 3:
            self.step += 1
            self._render_step()
        else:
            self._finish_tutorial()

    def _finish_tutorial(self) -> None:
        self._stop_live_practice()
        self.settings.set("tutorial_completed", True)
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()