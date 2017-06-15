from __future__ import annotations

import unittest

from pem.theme import PALETTES, contrast_ratio


class ThemeTests(unittest.TestCase):
    def test_light_and_dark_text_pairs_meet_contrast_requirement(self) -> None:
        for name, palette in PALETTES.items():
            with self.subTest(theme=name):
                self.assertGreaterEqual(contrast_ratio(palette["foreground"], palette["background"]), 4.5)
                self.assertGreaterEqual(contrast_ratio(palette["foreground"], palette["field"]), 4.5)
                self.assertGreaterEqual(contrast_ratio(palette["select_foreground"], palette["select_background"]), 4.5)


if __name__ == "__main__":
    unittest.main()
