"""Dependency-free regression checks for the bilingual dashboard."""
import json
import re
import shutil
import subprocess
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

    def test_header_buttons_show_keyboard_focus(self):
        # .theme hides overflow: the outline must stay inside the button, and contrast with the active one
        self.assertRegex(HTML, r"\.theme button:focus-visible\{outline-offset:-\d+px\}")
        self.assertIn('.theme button[aria-pressed="true"]:focus-visible{outline-color:var(--primary-fg)}', HTML)

    def test_version_placeholder_is_preserved(self):
        self.assertIn('<span id="version-value">@@AGENTS_HUB_VERSION@@</span>', HTML)
        self.assertEqual(HTML.count("@@AGENTS_HUB_VERSION@@"), 1)
        self.assertIn('unknownVersion:"inconnu"', HTML)
        self.assertIn('unknownVersion:"unknown"', HTML)

    @unittest.skipUnless(shutil.which("node"), "Node.js is optional for UI behavior checks")
    def test_language_switch_survives_reload(self):
        for code in ("en", "fr"):
            self.assertIn(f'<button type="button" data-lang="{code}"', HTML)
        script = HTML.rsplit("<script>", 1)[1].split("</script>", 1)[0]
        initialization = script.split("/* ---------- sessions ---------- */", 1)[0]
        harness = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const saved = new Map([["hub-lang", "invalid"]]);
let reloads = 0;
function load(language) {
  const buttons = ["fr", "en"].map(lang => ({
    dataset: {lang}, setAttribute(key, value) { this[key] = value; }
  }));
  const document = {
    documentElement: {style: {setProperty() {}}},
    getElementById() { return {textContent: "abc1234"}; },
    querySelectorAll(selector) { return selector === "[data-lang]" ? buttons : []; }
  };
  vm.runInNewContext(process.argv[1], {
    document, navigator: {language}, location: {reload() { reloads++; }},
    localStorage: {getItem: key => saved.get(key), setItem: (key, value) => saved.set(key, value)}
  });
  const active = buttons.filter(button => button["aria-pressed"] === "true");
  assert.deepEqual(active.map(button => button.dataset.lang), [document.documentElement.lang]);
  return buttons;
}
const [fr, en] = load("en-US");
assert.equal(en["aria-pressed"], "true");
en.onclick();
assert.equal(reloads, 0);
fr.onclick();
assert.equal(reloads, 1);
assert.equal(load("en-US")[0]["aria-pressed"], "true");
load("en-US")[1].onclick();
assert.equal(load("fr-FR")[1]["aria-pressed"], "true");
"""
        subprocess.run(["node", "-e", harness, initialization], check=True, timeout=10)

    @unittest.skipUnless(shutil.which("node"), "Node.js is optional for UI behavior checks")
    def test_delegate_and_version_localization(self):
        # Execute the dashboard's actual initialization and verb() without
        # adding a browser/DOM library dependency to the project.
        script = HTML.rsplit("<script>", 1)[1].split("</script>", 1)[0]
        initialization = script.split("/* ---------- sessions ---------- */", 1)[0]
        verb = "function verb(" + script.split("function verb(", 1)[1].split("function lastPara(", 1)[0]
        harness = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
const script = process.argv[1];
for (const language of ["en-US", "fr-FR", "de-DE"]) {
  for (const originalVersion of ["inconnu", "abc1234"]) {
    const version = {textContent: originalVersion};
    const context = vm.createContext({
      navigator: {language},
      document: {
        documentElement: {style: {setProperty() {}}},
        getElementById(id) { assert.equal(id, "version-value"); return version; },
        querySelectorAll() { return []; },
      },
    });
    vm.runInContext(script, context);
    const result = vm.runInContext(`
      roles.developpeur = {description: TEXT.fr.description_developpeur};
      roles["custom-review"] = {description: "Custom agent"};
      JSON.stringify([
        verb({tool: "Agent", detail: "developpeur : Fix: tests"}),
        verb({tool: "Task", detail: "custom-review: Run checks"}),
        verb({tool: "Agent", detail: "NoDetails"}),
      ])
    `, context);
    const english = language === "en-US";
    assert.deepEqual(JSON.parse(result), english
      ? ["Delegates to Developer: Fix: tests", "Delegates to custom-review: Run checks", "Delegates to NoDetails"]
      : ["Délègue à developpeur : Fix: tests", "Délègue à custom-review : Run checks", "Délègue à NoDetails"]);
    assert.equal(version.textContent, originalVersion === "inconnu" && english ? "unknown" : originalVersion);
  }
}
"""
        subprocess.run(["node", "-e", harness, initialization + verb], check=True, timeout=10)

    @unittest.skipUnless(shutil.which("node"), "Node.js is optional for UI behavior checks")
    def test_action_count_singular(self):
        script = HTML.rsplit("<script>", 1)[1].split("</script>", 1)[0]
        initialization = script.split("/* ---------- sessions ---------- */", 1)[0]
        harness = r"""
const assert = require("node:assert/strict");
const vm = require("node:vm");
for (const [language, expected] of [
  ["en-US", ["0 actions", "1 action", "2 actions"]],
  ["fr-FR", ["0 action", "1 action", "2 actions"]],
]) {
  const context = vm.createContext({
    navigator: {language},
    document: {
      documentElement: {style: {setProperty() {}}},
      getElementById() { return {textContent: "abc1234"}; },
      querySelectorAll() { return []; },
    },
  });
  vm.runInContext(process.argv[1], context);
  const result = vm.runInContext("JSON.stringify([0, 1, 2].map(actionCount))", context);
  assert.deepEqual(JSON.parse(result), expected);
}
"""
        subprocess.run(["node", "-e", harness, initialization], check=True, timeout=10)
        # The agent cards and the bar tooltips both use it.
        self.assertEqual(HTML.count("${actionCount(a.tools)}"), 2)


if __name__ == "__main__":
    unittest.main()
