import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import main


class FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return json.dumps({"ok": True, "order_number": 42}).encode("utf-8")


class TelegramCrmPayloadTests(unittest.TestCase):
    def test_send_to_crm_includes_telegram_update_id(self):
        captured = {}

        def fake_urlopen(request, timeout):
            captured["payload"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            captured["headers"] = dict(request.header_items())
            return FakeResponse()

        user = SimpleNamespace(id=123456, username="test_customer")
        user_data = {
            "name": "Тестовий клієнт",
            "phone": "+380501234567",
            "category": "Побутова техніка",
            "details": "Тестове замовлення",
            "campaign_code": "winter_myko_2027",
        }

        with patch.object(main, "CRM_WEBHOOK_SECRET", "test-crm-secret"), patch.object(
            main, "CRM_API_URL", "https://crm.example.invalid"
        ), patch.object(main.urllib.request, "urlopen", side_effect=fake_urlopen):
            result = asyncio.run(main.send_to_crm(user_data, user, 987654321))

        self.assertTrue(result)
        self.assertEqual(captured["payload"]["telegram_update_id"], 987654321)
        self.assertEqual(captured["payload"]["telegram_user_id"], "123456")
        self.assertEqual(captured["payload"]["campaign_code"], "winter_myko_2027")
        self.assertEqual(captured["timeout"], 60)
        self.assertIn("X-crm-webhook-secret", captured["headers"])


    def test_campaign_code_survives_menu_transition(self):
        context = SimpleNamespace(user_data={"campaign_code": "winter_myko_2027", "old_request": "discard"})
        main.clear_request_state(context)
        self.assertEqual(context.user_data, {"campaign_code": "winter_myko_2027"})

    def test_campaign_code_is_cleared_after_cancel(self):
        context = SimpleNamespace(user_data={"campaign_code": "winter_myko_2027", "old_request": "discard"})
        main.clear_request_state(context, keep_campaign=False)
        self.assertEqual(context.user_data, {})

    def test_confirm_handler_passes_the_current_update_id(self):
        import inspect

        source = inspect.getsource(main.confirm_request)
        self.assertIn("send_to_crm(context.user_data, user, update.update_id)", source)


if __name__ == "__main__":
    unittest.main()
