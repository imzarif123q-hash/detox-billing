from django.test import SimpleTestCase

from core.utils import (
    accent_palette,
    format_bdt,
    format_lakh,
    taka_to_words,
)
from core.validators import normalize_bd_phone


class LakhFormattingTests(SimpleTestCase):
    def test_lakh_grouping(self):
        self.assertEqual(format_lakh("125000"), "1,25,000.00")
        self.assertEqual(format_lakh("999"), "999.00")
        self.assertEqual(format_lakh("1000"), "1,000.00")
        self.assertEqual(format_lakh("10000000"), "1,00,00,000.00")

    def test_bdt_prefix_and_negative(self):
        self.assertEqual(format_bdt("125000"), "\u09f31,25,000.00")
        self.assertEqual(format_bdt("-1250.5"), "-\u09f31,250.50")

    def test_rounding(self):
        self.assertEqual(format_lakh("1234.565"), "1,234.57")


class TakaWordsTests(SimpleTestCase):
    def test_english_words(self):
        self.assertEqual(
            taka_to_words("125000"), "One Lakh Twenty-Five Thousand Taka Only"
        )
        self.assertEqual(taka_to_words("10000000"), "One Crore Taka Only")
        self.assertEqual(taka_to_words("999"), "Nine Hundred Ninety-Nine Taka Only")
        self.assertEqual(taka_to_words("0"), "Zero Taka Only")

    def test_english_paisa(self):
        self.assertEqual(
            taka_to_words("1250.50"),
            "One Thousand Two Hundred Fifty Taka and Fifty Paisa Only",
        )
        self.assertEqual(taka_to_words("0.50"), "Fifty Paisa Only")

    def test_bangla_words(self):
        self.assertEqual(
            taka_to_words("125000", "bn"), "এক লাখ পঁচিশ হাজার টাকা মাত্র"
        )


class MiscUtilityTests(SimpleTestCase):
    def test_phone_normalisation(self):
        self.assertEqual(normalize_bd_phone("01712-345678"), "+8801712345678")
        self.assertEqual(normalize_bd_phone("8801712345678"), "+8801712345678")

    def test_accent_palette_fallback(self):
        self.assertEqual(accent_palette("not-a-colour")["accent"], "#059669")
        self.assertEqual(accent_palette("#0284C7")["accent_rgb"], "2 132 199")
