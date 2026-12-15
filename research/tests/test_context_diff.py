"""B2 sees structural kinds and anonymous verbatim quotes only."""
import unittest

from context_diff import extract


class DifferenceTests(unittest.TestCase):
    def compare(self, a, b, kind="note"):
        return extract(kind, {"a": a, "b": b})

    def test_b01_two_new_words_and_unicode_offsets(self):
        result = self.compare("🌀〈霧〉のスズを照合", "🌀〈凪〉のトキを照合")
        self.assertEqual(result["template"], "🌀〈〈X1〉〉の〈X2〉を照合")
        self.assertEqual(result["differences"], [
            dict(id="X1", spans={"a": [2, 3, "霧"], "b": [2, 3, "凪"]}),
            dict(id="X2", spans={"a": [5, 7, "スズ"], "b": [5, 7, "トキ"]})])

    def test_b01_row_and_parent_without_common_text(self):
        for kind in ("row_label", "group", "header", "parent_header"):
            result = self.compare("ぬの", "かわ", kind)
            self.assertEqual(result["differences"][0]["spans"]["a"], [0, 2, "ぬの"])

    def test_b02_no_measurement_coordinates_or_filenames(self):
        for a, b in [("17", "22"), ("記録 1.2 nm", "記録 3.2 nm"),
                     ("記録 +22", "記録 -22"),
                     ("元はF3", "元はG3"), ("記録a.xlsx", "記録b.xlsx")]:
            with self.subTest(a=a):
                self.assertFalse(self.compare(a, b)["differences"])

    def test_b03_no_unanchored_prose_empty_or_one_sided_slots(self):
        for a, b in [("霧", "凪"), ("", "記録"), ("同じ", "同じ"), ("濃い霧です", "霧です")]:
            self.assertFalse(self.compare(a, b)["differences"])

    def test_b03_decision_mixed_into_quote(self):
        for a, b in [("印は甲。採用", "印は乙。不採用"), ("印は甲。使用可", "印は乙。使用禁止"),
                     ("印は甲 allowed", "印は乙 forbidden")]:
            self.assertFalse(self.compare(a, b)["differences"])
