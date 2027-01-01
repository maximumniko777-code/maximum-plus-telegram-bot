import asyncio
import unittest
from unittest.mock import patch

from supabase_persistence import SupabaseHttpPersistence


class MemoryPersistence(SupabaseHttpPersistence):
    def __init__(self):
        super().__init__("https://crm.example.invalid", "test-secret")
        self.rows = {}

    async def _load_prefix(self, prefix):
        return [
            {"state_key": key, "payload": value}
            for key, value in self.rows.items()
            if key.startswith(prefix)
        ]

    async def _save(self, key, payload):
        self.rows[key] = payload

    async def _delete(self, key):
        self.rows.pop(key, None)


class FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return b'{"ok":true}'


class TelegramPersistenceTests(unittest.TestCase):
    def test_user_data_round_trip(self):
        async def scenario():
            store = MemoryPersistence()
            await store.update_user_data(12345, {"step": "phone", "name": "Тест"})
            restored = await store.get_user_data()
            self.assertEqual(restored[12345], {"step": "phone", "name": "Тест"})
            await store.drop_user_data(12345)
            self.assertEqual(await store.get_user_data(), {})
        asyncio.run(scenario())

    def test_load_prefix_fetches_all_pages(self):
        async def scenario():
            store = MemoryPersistence()
            calls = []

            async def paged_request(method, path, payload=None):
                calls.append(path)
                if "offset=0" in path:
                    return {
                        "items": [{"state_key": "user:1", "payload": {"step": "a"}}],
                        "next_offset": 1,
                        "has_more": True,
                    }
                return {
                    "items": [{"state_key": "user:2", "payload": {"step": "b"}}],
                    "next_offset": None,
                    "has_more": False,
                }

            store._request_async = paged_request
            rows = await SupabaseHttpPersistence._load_prefix(store, "user:")
            self.assertEqual(len(rows), 2)
            self.assertEqual(len(calls), 2)
            self.assertIn("offset=1", calls[1])
        asyncio.run(scenario())

    def test_load_prefix_rejects_broken_pagination_cursor(self):
        async def scenario():
            store = MemoryPersistence()

            async def broken_request(method, path, payload=None):
                return {
                    "items": [{"state_key": "user:1", "payload": {}}],
                    "next_offset": 9,
                    "has_more": True,
                }

            store._request_async = broken_request
            with self.assertRaises(RuntimeError):
                await SupabaseHttpPersistence._load_prefix(store, "user:")
        asyncio.run(scenario())

    def test_write_failure_is_not_silently_ignored(self):
        async def scenario():
            store = MemoryPersistence()

            async def fail_save(key, payload):
                raise OSError("simulated CRM outage")

            store._save = fail_save
            with self.assertRaises(OSError):
                await store.update_user_data(12345, {"step": "phone"})
        asyncio.run(scenario())

    def test_conversation_state_round_trip_and_delete(self):
        async def scenario():
            store = MemoryPersistence()
            key = (12345, 12345)
            await store.update_conversation("customer_flow", key, 4)
            restored = await store.get_conversations("customer_flow")
            self.assertEqual(restored, {key: 4})
            await store.update_conversation("customer_flow", key, None)
            self.assertEqual(await store.get_conversations("customer_flow"), {})
        asyncio.run(scenario())

    def test_http_request_allows_render_free_service_to_wake(self):
        store = SupabaseHttpPersistence("https://crm.example.invalid", "test-secret")
        with patch("supabase_persistence.urlopen", return_value=FakeResponse()) as mocked:
            self.assertEqual(store._request("GET", "/health"), {"ok": True})
        self.assertEqual(mocked.call_args.kwargs["timeout"], 60)


if __name__ == "__main__":
    unittest.main()
