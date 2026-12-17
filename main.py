import os
os.environ["GLOG_minloglevel"] = "3"
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"

import argparse

from core.action_bus import ActionBus
from core.agent_engine import AgentEngine
from core.audio_engine import AudioEngine
from core.confirmation_gate import ConfirmationGate
from core.event_bus import EventBus
from core.gesture_mapper import GestureMapper
from core.os_controller import OSController
from core.service_manager import ServiceManager
from core.settings_manager import SettingsManager
from core.state_manager import AppState, StateManager
from core.tools import (
    configure_screen_tools,
    set_confirmation_gate,
    set_tools_cancellation_checker,
)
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
    event_bus = EventBus(maxsize=256)
    state_mgr = StateManager(AppState.STANDBY, event_bus=event_bus)
    bus = ActionBus(maxsize=200)

    service_mgr: ServiceManager

    def shutdown_all() -> None:
        service_mgr.shutdown(reason="window_close")

    hud = GestureFlowHUD(
        state_mgr,
        settings,
        on_quit=shutdown_all,
        event_bus=event_bus,
    )

    service_mgr = ServiceManager(
        event_bus=event_bus,
        action_bus=bus,
        on_emergency_shutdown=hud.request_close,
    )
    set_tools_cancellation_checker(lambda: service_mgr.is_shutting_down)

    def start_engines(mode: str = "normal") -> None:
        def on_tts_speaking_change(is_speaking: bool) -> None:
            hud.set_mic_state("assistant" if is_speaking else "listening")

        agent_cfg = settings.get("agent", {}) or {}
        tts = TTSEngine(
            voice_mode=agent_cfg.get("voice_mode", "neural_male"),
            on_speaking_change=on_tts_speaking_change,
            start_on_init=False,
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
            is_cancelled=lambda: service_mgr.is_shutting_down,
        )

        mapper = GestureMapper(
            bus,
            settings.get("gestures", {}),
            screen_size=hud.get_screen_size(),
        )
        vision_engine = VisionEngine(
            mapper,
            state_mgr,
            show_preview=args.preview,
            event_bus=event_bus,
        )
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
            on_mic_state=None,
            on_partial_transcript=lambda txt: hud.show_user_speech(txt, is_final=False),
            on_final_transcript=lambda txt: hud.show_user_speech(txt, is_final=True),
            event_bus=event_bus,
        )

        controller = OSController(
            bus,
            on_emergency_stop=lambda: service_mgr.request_emergency_stop_from_hotkey(source="hotkey"),
            click_cooldown_sec=0.4,
            event_bus=event_bus,
            emit_emergency_event=False,
        )

        hud.agent_engine = agent_engine
        hud.audio_engine = audio_engine
        hud.tts_engine = tts

        # Register in explicit startup order (shutdown runs in reverse).
        service_mgr.register("confirm_gate", confirm_gate, start_fn=lambda: None, stop_fn=lambda _t: confirm_gate.cancel(), stop_timeout_sec=0.5)
        service_mgr.register("agent", agent_engine, start_fn=lambda: None, stop_fn=lambda _t: agent_engine.cancel(), stop_timeout_sec=0.2)
        service_mgr.register("tts", tts, stop_timeout_sec=2.0)
        service_mgr.register("voice_router", voice_router, start_fn=lambda: None, stop_timeout_sec=0.5)
        service_mgr.register("controller", controller, stop_timeout_sec=1.5)
        service_mgr.register("vision", vision_engine, stop_timeout_sec=2.0)
        service_mgr.register("audio", audio_engine, async_init=True, stop_timeout_sec=2.0)

        service_mgr.start_all(mode=mode)

    needs_tutorial = (
        args.tutorial
        or not settings.get("tutorial_completed", False)
        or (settings.get("tutorial_version", 0) or 0) < TUTORIAL_VERSION
    )

    if needs_tutorial:
        hud.run_with_startup_tutorial(on_ready=lambda: start_engines(mode="tutorial"))
    else:
        start_engines(mode="normal")
        hud.run()


if __name__ == "__main__":
    main()
