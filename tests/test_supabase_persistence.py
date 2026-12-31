import asyncio
import unittest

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

    def test_write_failure_is_not_silently_ignored(self):
        async def scenario():
            store = MemoryPersistence()
            async def fail_request(method, path, payload=None):
                raise OSError("simulated CRM outage")
            store._request_async = fail_request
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


if __name__ == "__main__":
    unittest.main()
