# MAXIMUM+ Telegram bot

Telegram bot for the MAXIMUM+ shop in Mykolaiv.

## Render setup

Create a **Background Worker** from this repository.

- Runtime: Python
- Build command: `pip install -r requirements.txt`
- Start command: `python main.py`
- Required environment variable: `BOT_TOKEN` (set privately in Render)
- Optional environment variable: `ADMIN_ID` (numeric Telegram user or group chat ID that receives new orders)

Do not commit bot tokens or other secrets to GitHub.

The bot uses Telegram long polling, so it should run as a background worker, not as a static site or a second website service.
