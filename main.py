import os
os.environ["GLOG_minloglevel"] = "3"
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"

import argparse
import threading

from core.action_bus import ActionBus
from core.agent_engine import AgentEngine
from core.audio_engine import AudioEngine
from core.confirmation_gate import ConfirmationGate
from core.gesture_mapper import GestureMapper
from core.os_controller import OSController
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager
from core.tools import configure_screen_tools, set_confirmation_gate
from core.tts_engine import TTSEngine
from core.vision_engine import VisionEngine
from core.voice_router import VoiceRouter
from ui.hud_app import GestureFlowHUD
from ui.tutorial_wizard import TUTORIAL_VERSION


def main() -> None:
    parser = argparse.ArgumentParser(description="Gesture Flow - Touchless Pointer & MAKDI AI Voice Assistant")
    parser.add_argument("--preview", action="store_true", help="Show webcam debug overlay")
    parser.add_argument("--tutorial", action="store_true", help="Force-run the onboarding tutorial")
    args = parser.parse_args()

    settings = SettingsManager()
    state_mgr = StateManager(AppState.STANDBY)
    bus = ActionBus()

    services = {
        "tts": None,
        "vision": None,
        "audio": None,
        "controller": None,
        "confirm_gate": None,
    }

    def shutdown_all() -> None:
        if services["confirm_gate"] is not None:
            services["confirm_gate"].cancel()
        if services["vision"] is not None:
            services["vision"].stop()
        if services["audio"] is not None:
            services["audio"].stop()
        if services["controller"] is not None:
            services["controller"].stop()
        if services["tts"] is not None:
            services["tts"].stop()

    hud = GestureFlowHUD(
        state_mgr,
        settings,
        on_quit=shutdown_all,
    )

    def start_engines() -> None:
        def on_tts_speaking_change(is_speaking: bool) -> None:
            hud.set_mic_state("assistant" if is_speaking else "listening")

        agent_cfg = settings.get("agent", {}) or {}
        tts = TTSEngine(
            voice_mode=agent_cfg.get("voice_mode", "neural_male"),
            on_speaking_change=on_tts_speaking_change,
        )
        agent_engine = AgentEngine(
            api_key=agent_cfg.get("api_key", ""),
            model=agent_cfg.get("model", "gemini-3.5-flash-lite"),
            language=agent_cfg.get("language", "auto"),
            assistant_name=settings.get_assistant_name(),
        )

        confirm_gate = ConfirmationGate(
            tts_engine=tts,
            get_assistant_name=settings.get_assistant_name,
            on_status_change=hud.set_override_status,
            on_reply=hud.show_assistant_reply,
            timeout_sec=12.0,
        )
        set_confirmation_gate(confirm_gate)

        # Phase 8D: Wire screen-watching & Google Form filler
        configure_screen_tools(
            settings=settings,
            agent_engine=agent_engine,
            confirm_gate=confirm_gate,
            tts_engine=tts,
            hide_hud=hud.hide_for_capture,
            restore_hud=hud.restore_after_capture,
            on_status_change=hud.set_override_status,
            on_reply=hud.show_assistant_reply,
        )
        
        mapper = GestureMapper(bus, settings.get("gestures", {}))
        vision_engine = VisionEngine(mapper, state_mgr, show_preview=args.preview)
        voice_router = VoiceRouter(
            bus,
            state_mgr,
            settings,
            agent_engine=agent_engine,
            tts_engine=tts,
            confirm_gate=confirm_gate,
            on_status_change=hud.set_override_status,
            on_reply=hud.show_assistant_reply,
        )

        audio_cfg = settings.get("audio", {}) or {}
        model_size = audio_cfg.get("model_size", "base")
        audio_engine = AudioEngine(
            voice_router,
            model_size=model_size,
            language_mode=audio_cfg.get("language", "english"),
            settings=settings,
            tts_engine=tts,
            on_mic_state=hud.set_mic_state,
            on_partial_transcript=lambda txt: hud.show_user_speech(txt, is_final=False),
            on_final_transcript=lambda txt: hud.show_user_speech(txt, is_final=True),
        )

        controller = OSController(
            bus,
            on_emergency_stop=hud.request_close,
            click_cooldown_sec=0.4,
        )

        services["tts"] = tts
        services["vision"] = vision_engine
        services["audio"] = audio_engine
        services["controller"] = controller
        services["confirm_gate"] = confirm_gate

        hud.agent_engine = agent_engine
        hud.audio_engine = audio_engine
        hud.tts_engine = tts

        controller.start()
        vision_engine.start()
        threading.Thread(target=audio_engine.start, daemon=True).start()

    needs_tutorial = (
        args.tutorial
        or not settings.get("tutorial_completed", False)
        or (settings.get("tutorial_version", 0) or 0) < TUTORIAL_VERSION
    )

    if needs_tutorial:
        hud.run_with_startup_tutorial(on_ready=start_engines)
    else:
        start_engines()
        hud.run()


if __name__ == "__main__":
    main()