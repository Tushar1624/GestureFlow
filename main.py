import os
os.environ["GLOG_minloglevel"] = "3"
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"

import argparse
import threading

from core.action_bus import ActionBus
from core.audio_engine import AudioEngine
from core.gesture_mapper import GestureMapper
from core.os_controller import OSController
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager
from core.tts_engine import TTSEngine
from core.vision_engine import VisionEngine
from core.voice_router import VoiceRouter
from ui.hud_app import GestureFlowHUD
from ui.tutorial_wizard import TutorialWizard


def main() -> None:
    parser = argparse.ArgumentParser(description="Gesture Flow - Touchless Pointer & Voice Keyboard")
    parser.add_argument("--preview", action="store_true", help="Show webcam debug overlay")
    parser.add_argument("--tutorial", action="store_true", help="Force-run the onboarding tutorial")
    args = parser.parse_args()

    settings = SettingsManager()

    # Post-install / First-run interactive tutorial
    if args.tutorial or not settings.get("tutorial_completed", False):
        TutorialWizard(settings).run()

    state_mgr = StateManager(AppState.STANDBY)
    bus = ActionBus()
    tts = TTSEngine()

    mapper = GestureMapper(bus, settings.get("gestures", {}))
    vision_engine = VisionEngine(mapper, state_mgr, show_preview=args.preview)
    voice_router = VoiceRouter(bus, state_mgr, settings)

    audio_cfg = settings.get("audio", {})
    model_size = audio_cfg.get("model_size", "base")
    audio_engine = AudioEngine(
        voice_router,
        model_size=model_size,
        language_mode=audio_cfg.get("language", "english"),
    )

    def shutdown_all() -> None:
        vision_engine.stop()
        audio_engine.stop()
        controller.stop()

    hud = GestureFlowHUD(state_mgr, settings, on_quit=shutdown_all)

    def handle_kill_switch() -> None:
        hud.root.after(0, hud._handle_close)

    controller = OSController(bus, on_emergency_stop=handle_kill_switch, click_cooldown_sec=0.4)

    def boot_audio() -> None:
        selected_lang = audio_engine.ask_language_by_voice(tts)
        settings.set("audio", {"model_size": model_size, "language": selected_lang})
        audio_engine.start()

    controller.start()
    vision_engine.start()
    threading.Thread(target=boot_audio, daemon=True).start()

    hud.run()


if __name__ == "__main__":
    main()