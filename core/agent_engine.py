import os
import time
from typing import Optional

from google import genai
from google.genai import types

from core.tools import ALL_TOOLS

LANGUAGE_RULES = {
    "auto": "Understand English, Hindi, and Hinglish naturally, and reply in the same language the user spoke.",
    "english": "Always reply in clear, natural English.",
    "hindi": "Always reply in natural Hindi written in Devanagari script (हिन्दी).",
    "hinglish": "Always reply in casual, natural Hinglish written in Latin/English letters (for example: 'Volume 40 percent kar diya hai').",
}


class AgentEngine:
    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "gemini-3.5-flash-lite",
        language: str = "auto",
        assistant_name: str = "MAKDI",
        max_steps: int = 5,
    ):
        self.model = model
        self.language = (language or "auto").lower()
        self.assistant_name = (assistant_name or "MAKDI").strip() or "MAKDI"
        self.max_steps = max_steps
        self._api_key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
        self._client: Optional[genai.Client] = None

        if self._api_key:
            self._client = genai.Client(api_key=self._api_key)

    @property
    def is_ready(self) -> bool:
        return self._client is not None

    def update_config(
        self,
        api_key: str,
        model: Optional[str] = None,
        language: Optional[str] = None,
        assistant_name: Optional[str] = None,
    ) -> None:
        self._api_key = api_key.strip()
        if model:
            self.model = model
        if language:
            self.language = language.lower()
        if assistant_name is not None and assistant_name.strip():
            self.assistant_name = assistant_name.strip()
        self._client = genai.Client(api_key=self._api_key) if self._api_key else None

    def _build_instruction(self) -> str:
        lang_rule = LANGUAGE_RULES.get(self.language, LANGUAGE_RULES["auto"])
        return (
            f"You are {self.assistant_name}, the fast personal voice assistant inside Gesture Flow on Windows. "
            "If the user asks for a computer or web action, call the needed tools and briefly confirm. "
            "If the user asks a general question or chats, answer directly without tools. "
            "Keep every reply to 1 short spoken sentence suitable for text-to-speech. "
            "Never use markdown, bullet points, asterisks, or emojis. "
            f"{lang_rule}"
        )

    def run_command(self, user_prompt: str) -> str:
        if not self.is_ready:
            return "Gemini API key is not set. Please add your own key in Gesture Flow Commands settings."

        t0 = time.perf_counter()
        thinking_level = (
            types.ThinkingLevel.MINIMAL
            if hasattr(types, "ThinkingLevel")
            else "MINIMAL"
        )

        try:
            response = self._client.models.generate_content(
                model=self.model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=self._build_instruction(),
                    tools=ALL_TOOLS,
                    temperature=0.2,
                    max_output_tokens=100,
                    thinking_config=types.ThinkingConfig(
                        thinking_level=thinking_level
                    ),
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(
                        maximum_remote_calls=self.max_steps
                    ),
                ),
            )
            elapsed = time.perf_counter() - t0
            print(f"[{self.assistant_name.upper()} TIMING] Gemini responded in {elapsed:.2f}s", flush=True)
            reply = (response.text or "").strip()
            return reply if reply else "Done."
        except Exception as e:
            print(f"[{self.assistant_name.upper()} ERROR] {e}", flush=True)
            return "Sorry, I ran into an error while processing that request."