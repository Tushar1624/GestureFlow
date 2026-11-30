import pyttsx3


class TTSEngine:
    def __init__(self, rate: int = 175):
        self._engine = pyttsx3.init()
        self._engine.setProperty("rate", rate)

    def speak(self, text: str) -> None:
        print(f"[SPEAKER] {text}", flush=True)
        self._engine.say(text)
        self._engine.runAndWait()  # Blocks until speaking finishes so mic won't hear itself