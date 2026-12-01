import os
from core.agent_engine import AgentEngine

api_key = os.environ.get("GEMINI_API_KEY", "").strip()
if not api_key:
    api_key = input("Paste your Gemini API key: ").strip()

agent = AgentEngine(api_key=api_key, model="gemini-3.5-flash-lite")

print("\n=== Jarvis Terminal Test (type 'exit' to quit) ===")
print("Try: 'open not your type channel on youtube and set volume to 35 percent'")
print("Try: 'bhai battery check karo aur notepad kholo'\n")

while True:
    prompt = input("You > ").strip()
    if not prompt or prompt.lower() in ("exit", "quit"):
        break
    reply = agent.run_command(prompt)
    print(f"Jarvis > {reply}\n")