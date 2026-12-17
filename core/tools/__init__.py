from core.tools._guard import (
    guard_tool,
    is_tools_cancelled,
    reset_tools_cancellation,
    set_tools_cancellation_checker,
    trigger_tools_cancellation,
)
from core.tools.system_tools import (
    close_app,
    create_folder,
    delete_item,
    get_battery_status,
    open_app,
    power_action,
    set_confirmation_gate,
    set_volume,
)
from core.tools.web_tools import (
    open_url,
    open_youtube,
    search_google,
)
from core.tools.screen_tools import configure_screen_tools, fill_screen_form

ALL_TOOLS = [
    open_url,
    search_google,
    open_youtube,
    open_app,
    set_volume,
    create_folder,
    get_battery_status,
    close_app,
    delete_item,
    fill_screen_form,
    power_action,
]
