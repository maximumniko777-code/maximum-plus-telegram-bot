"""Supabase-backed PTB persistence through the authenticated CRM API.

Only JSON-compatible Telegram user data and ConversationHandler states are stored.
The bot never receives a Supabase service-role key.
"""
import asyncio
import base64
import json
import logging
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, quote_plus
from urllib.request import Request, urlopen

from telegram.ext import BasePersistence

logger = logging.getLogger(__name__)


class SupabaseHttpPersistence(BasePersistence):
    def __init__(self, crm_api_url: str, webhook_secret: str, update_interval: float = 2):
        super().__init__(update_interval=update_interval)
        self.base_url = crm_api_url.rstrip("/")
        self.secret = webhook_secret
        self._retry_after = 0.0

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
        with urlopen(request, timeout=8) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else {}

    async def _safe_request(self, method: str, path: str, payload=None):
        if time.monotonic() < self._retry_after:
            return None
        try:
            return await asyncio.to_thread(self._request, method, path, payload)
        except (HTTPError, URLError, TimeoutError, ValueError, RuntimeError) as exc:
            self._retry_after = time.monotonic() + 30
            logger.warning("CRM conversation persistence temporarily unavailable: %s", type(exc).__name__)
            return None

    async def _load_prefix(self, prefix: str):
        result = await self._safe_request(
            "GET", "/api/internal/telegram-state?prefix=" + quote_plus(prefix)
        )
        return result.get("items", []) if isinstance(result, dict) else []

    async def _save(self, key: str, payload: dict):
        await self._safe_request(
            "PUT", "/api/internal/telegram-state/" + quote(key, safe=":_-"),
            {"payload": payload},
        )

    async def _delete(self, key: str):
        await self._safe_request(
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
