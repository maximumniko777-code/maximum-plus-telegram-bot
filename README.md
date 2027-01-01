# MAXIMUM+ Telegram bot

Telegram bot for the MAXIMUM+ shop in Mykolaiv.

## Render setup

Create a **Background Worker** from this repository. The bot uses Telegram long polling and does not need an inbound HTTP server, public URL, webhook route, or Render web-service port.

- Runtime: Python
- Build command: `pip install -r requirements.txt`
- Start command: `python main.py`

### Environment variables

Set secrets privately in Render. Never commit tokens, passwords, or shared secrets to GitHub.

Required:

- `BOT_TOKEN` — Telegram bot token.
- `TELEGRAM_STATE_API_SECRET` — shared secret used by the CRM internal Telegram-state API. Required to persist customer conversations securely.

Required for CRM order registration:

- `CRM_WEBHOOK_SECRET` — shared secret accepted by the CRM endpoint `/api/public/telegram-order`. Without it, the bot can receive messages but confirmed orders cannot be registered in CRM.

Optional:

- `ADMIN_ID` — numeric Telegram user or group chat ID that receives new orders. Without it, admin Telegram notifications are disabled.
- `MASTERS_CHAT_ID` — numeric Telegram group chat ID for work requests assigned to masters.
- `CRM_API_URL` — CRM base URL; defaults to `https://maximum-plus-crm.onrender.com`.

## Safe service transition

Do not run the old webhook-based Web Service and this polling worker at the same time with the same `BOT_TOKEN`. Stop the old bot service before starting the Background Worker. Keep the existing Render secrets private and copy the required values into the worker's environment settings.

The polling process keeps queued Telegram updates during restarts (`drop_pending_updates=False`) and uses the existing CRM-backed conversation persistence.
