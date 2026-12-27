"""Dependency-free regression checks for the bilingual dashboard."""
import json
import re
import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(encoding="utf-8")


class TranslationTest(unittest.TestCase):
    def test_catalogue_parity_and_keys(self):
        text = HTML.split("const TEXT={", 1)[1].split("\n};", 1)[0]
        locales = {}
        for lang, body in re.findall(r"  (fr|en):\{\n(.*?)\n  \}", text, re.S):
            pairs = re.findall(r'^    "?([\w-]+)"?:(.+?),?$', body, re.M)
            self.assertEqual(len(pairs), len(dict(pairs)), f"Duplicate {lang} keys")
            locales[lang] = {k: json.loads(v.rstrip(",")) for k, v in pairs}
        self.assertEqual(set(locales), {"fr", "en"})
        self.assertTrue(locales["fr"])
        self.assertEqual(locales["fr"].keys(), locales["en"].keys())
        referenced = set(re.findall(r'(?:data-i18n(?:-aria)?=|tr\()"([^"]+)"', HTML))
        self.assertFalse(referenced - locales["fr"].keys())
        for key in locales["fr"]:
            self.assertEqual(set(re.findall(r"\{\w+\}", locales["fr"][key])),
                             set(re.findall(r"\{\w+\}", locales["en"][key])), key)

    def test_static_french_fallback(self):
        self.assertIn('<html lang="fr">', HTML)
        self.assertIn('aria-label="Thème" data-i18n-aria="theme"', HTML)
        self.assertIn('data-i18n="duration">Durée</div>', HTML)
        self.assertIn('data-i18n="close">Fermer</button>', HTML)


if __name__ == "__main__":
    unittest.main()
