"""Names shared by the integration."""

DOMAIN = "mac_sleep_control"
VERSION = "0.1.0"

CONF_URL = "url"
CONF_KEY = "key"

MODES = ["normal", "claude", "always"]
POWER_COMMANDS = ("restart", "shutdown")
COMMANDS = ("lock", "sound", "sleep", "cancel_sleep", *POWER_COMMANDS)

OFFLINE_AFTER = 45  # seconds without a message (the Mac sends one every 10)
COMMAND_LIFE = 60  # seconds; an older command is dropped, never run late
MAX_BODY = 20_000

DEFAULT_SETTINGS = {
    "mode": "normal",
    "awake_limit": 0,
    "screen_on": False,
    "screen_limit": 2,
    "sleep_after_claude": False,
}
