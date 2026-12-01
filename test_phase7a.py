from core.tools.system_tools import get_battery_status, open_app, set_volume
from core.tools.web_tools import open_youtube, search_google

print("1. Battery:", get_battery_status())
print("2. Setting volume to 40%:", set_volume(40))
print("3. Opening Not Your Type YouTube channel:", open_youtube("Not Your Type", content_type="channel"))
print("4. Opening Notepad:", open_app("notepad"))
print("5. Google search:", search_google("Python FastAPI tutorial"))