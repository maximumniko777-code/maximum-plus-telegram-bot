# MAXIMUM+ Telegram bot

Telegram bot for the MAXIMUM+ shop in Mykolaiv.

## Render Free Web Service setup

Use the existing **Web Service** on the free plan. The bot receives Telegram updates through a secured HTTPS webhook; it does not use long polling or require a paid Background Worker.

- Runtime: Python
- Build command: `pip install -r requirements.txt`
- Start command: `python main.py`
- Health check path: `/health`
- Region: keep the existing service region unless there is an approved reason to change it.

Render provides `PORT` and `RENDER_EXTERNAL_URL` for the Web Service.

### Environment variables

Set secrets privately in Render. Never commit tokens, passwords, or shared secrets to GitHub.

Required:

- `BOT_TOKEN` — Telegram bot token.
- `WEBHOOK_SECRET` — Telegram webhook secret token; use 1–256 characters from letters, digits, underscore, or hyphen.
- `TELEGRAM_STATE_API_SECRET` — shared secret used by the CRM internal Telegram-state API to persist customer conversations.

Required for CRM order registration:

- `CRM_WEBHOOK_SECRET` — shared secret accepted by the CRM endpoint `/api/public/telegram-order`.

Optional:

- `ADMIN_ID` — numeric Telegram user or group chat ID that receives new orders.
- `MASTERS_CHAT_ID` — numeric Telegram group chat ID for work requests assigned to masters.
- `CRM_API_URL` — CRM base URL; defaults to `https://maximum-plus-crm.onrender.com`.

### Webhook behavior and safe operation

- The webhook endpoint is `/telegram-webhook`; requests must include Telegram's `X-Telegram-Bot-Api-Secret-Token` header.
- Updates are processed serially and persisted to the CRM state API before the webhook returns success.
- Telegram pending updates are retained during service restarts (`drop_pending_updates=False`).
- `/` and `/health` provide health checks.
- Keep exactly one active service configured with this `BOT_TOKEN`. Do not run a polling worker and webhook service simultaneously.
- Do not expose or commit any secret values.

### Free-plan limitation

Render Free Web Services may spin down after inactivity, causing delayed webhook delivery while the service wakes. This setup avoids the paid Background Worker, but does not guarantee always-on response times.
