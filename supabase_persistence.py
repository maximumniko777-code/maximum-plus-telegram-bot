"""Supabase-backed PTB persistence through the authenticated CRM API.

Only JSON-compatible Telegram user data and ConversationHandler states are stored.
The bot never receives a Supabase service-role key.
"""
import asyncio
import base64
import json
import logging
from urllib.parse import quote, quote_plus
from urllib.request import Request, urlopen

from telegram.ext import BasePersistence

logger = logging.getLogger(__name__)


class SupabaseHttpPersistence(BasePersistence):
    def __init__(self, crm_api_url: str, webhook_secret: str, update_interval: float = 2):
        super().__init__(update_interval=update_interval)
        self.base_url = crm_api_url.rstrip("/")
        self.secret = webhook_secret

    def _request(self, method: str, path: str, payload=None):
        if not self.secret:
            raise RuntimeError("CRM webhook secret is not configured")
        data = None if payload is None else json.dumps(
            payload, ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
        request = Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={
                "Content-Type": "application/json",
                "X-CRM-Webhook-Secret": self.secret,
            },
        )
        # The CRM is on Render Free and may need time to wake after inactivity.
        with urlopen(request, timeout=60) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else {}

    async def _request_async(self, method: str, path: str, payload=None):
        # Persistence is a durability boundary: never silently acknowledge a
        # Telegram update if its state could not be stored.
        return await asyncio.to_thread(self._request, method, path, payload)

    async def _load_prefix(self, prefix: str):
        rows = []
        offset = 0
        while True:
            query = (
                "prefix=" + quote_plus(prefix)
                + "&offset=" + str(offset)
                + "&limit=500"
            )
            result = await self._request_async(
                "GET", "/api/internal/telegram-state?" + query
            )
            if (
                not isinstance(result, dict)
                or not isinstance(result.get("items"), list)
                or not isinstance(result.get("has_more"), bool)
            ):
                raise RuntimeError("CRM returned an invalid Telegram state response")

            page = result["items"]
            rows.extend(page)
            if not result["has_more"]:
                return rows
            if not page:
                raise RuntimeError("CRM returned an empty Telegram state page with more records")
            next_offset = result.get("next_offset")
            if not isinstance(next_offset, int) or next_offset != offset + len(page):
                raise RuntimeError("CRM returned an invalid Telegram state pagination cursor")
            offset = next_offset

    async def _save(self, key: str, payload: dict):
        await self._request_async(
            "PUT", "/api/internal/telegram-state/" + quote(key, safe=":_-"),
            {"payload": payload},
        )

    async def _delete(self, key: str):
        await self._request_async(
            "DELETE", "/api/internal/telegram-state/" + quote(key, safe=":_-")
        )

    async def get_user_data(self):
        rows = await self._load_prefix("user:")
        result = {}
        for row in rows:
            try:
                user_id = int(row["state_key"].split(":", 1)[1])
                payload = row.get("payload") or {}
                if isinstance(payload, dict):
                    result[user_id] = payload
            except (KeyError, TypeError, ValueError):
                logger.warning("Skipped malformed persisted Telegram user state")
        return result

    async def update_user_data(self, user_id, data):
        await self._save(f"user:{int(user_id)}", dict(data))

    async def refresh_user_data(self, user_id, user_data):
        return None

    async def drop_user_data(self, user_id):
        await self._delete(f"user:{int(user_id)}")

    async def get_conversations(self, name):
        prefix = f"conversation:{name}:"
        rows = await self._load_prefix(prefix)
        result = {}
        for row in rows:
            try:
                encoded = row["state_key"][len(prefix):]
                encoded += "=" * (-len(encoded) % 4)
                key = tuple(json.loads(base64.urlsafe_b64decode(encoded.encode()).decode()))
                value = (row.get("payload") or {}).get("value")
                if value is not None:
                    result[key] = value
            except (KeyError, TypeError, ValueError, UnicodeDecodeError):
                logger.warning("Skipped malformed persisted Telegram conversation state")
        return result

    async def update_conversation(self, name, key, new_state):
        encoded = base64.urlsafe_b64encode(
            json.dumps(list(key), separators=(",", ":")).encode("utf-8")
        ).decode("ascii").rstrip("=")
        state_key = f"conversation:{name}:{encoded}"
        if new_state is None:
            await self._delete(state_key)
        else:
            await self._save(state_key, {"value": new_state})

    # The MAXIMUM+ flow does not use chat_data, bot_data or callback-data cache.
    async def get_bot_data(self): return {}
    async def update_bot_data(self, data): return None
    async def refresh_bot_data(self, bot_data): return None
    async def get_chat_data(self): return {}
    async def update_chat_data(self, chat_id, data): return None
    async def refresh_chat_data(self, chat_id, chat_data): return None
    async def drop_chat_data(self, chat_id): return None
    async def get_callback_data(self): return None
    async def update_callback_data(self, data): return None
    async def flush(self): return None
