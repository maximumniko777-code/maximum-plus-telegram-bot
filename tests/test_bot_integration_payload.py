import unittest

from main import category_from_button, detect_category


class BotCategoryTests(unittest.TestCase):
    def test_detects_small_appliances(self):
        self.assertEqual(detect_category("Потрібен фен"), "Дрібна побутова техніка")

    def test_detects_major_appliances(self):
        self.assertEqual(detect_category("Потрібна пральна машина"), "Побутова техніка")

    def test_detects_plumbing(self):
        self.assertEqual(detect_category("Протікає змішувач"), "Сантехніка")

    def test_detects_heating_equipment(self):
        self.assertEqual(detect_category("Потрібен електричний бойлер"), "Котли, бойлери та опалення")

    def test_maps_service_menu_button(self):
        self.assertEqual(category_from_button("🔧 Сантехніка"), "Сантехніка")

    def test_maps_order_menu_button(self):
        self.assertEqual(category_from_button("🛒 Замовити товар або послугу"), "Замовлення товару або послуги")


if __name__ == "__main__":
    unittest.main()
