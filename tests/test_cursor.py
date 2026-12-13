import json, os, sys, tempfile, threading, time, unittest
from unittest import mock

os.environ["AGENTS_HUB_DATA"] = tempfile.mkdtemp(prefix="hub-cursor-data-")  # common crée ce dossier à l'import : jamais ROOT/logs
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "bin"))
from adapters import ADAPTERS, cursor
from common import task_key


def write(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f: f.write(t)


def cid(first, tail="000000000001"):
    return f"{first}-0000-4000-8000-{tail}"


def user(text, wrap=True):
    if wrap:
        text = f"<timestamp>Wednesday, Jan 01, 2026, 9:00 AM (UTC+1)</timestamp>\n<user_query>{text}</user_query>"
    return json.dumps({"role": "user", "message": {"content": [{"type": "text", "text": text}]}}, ensure_ascii=False) + "\n"


def assistant(*parts):
    return json.dumps({"role": "assistant", "message": {"content": list(parts)}}, ensure_ascii=False) + "\n"


def tool(name, inp):
    return {"type": "tool_use", "name": name, "input": inp}


def turn(status="success", **kw):
    return json.dumps({"type": "turn_ended", "status": status, **kw}, ensure_ascii=False) + "\n"


class LayoutTest(unittest.TestCase):
    """SESS/CHATS pointés sur un faux ~/.cursor : projects/<slug>/agent-transcripts/… + chats/…/meta.json."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="hub-cursor-")
        self.projects = os.path.join(self.d, "projects")
        self.chats = os.path.join(self.d, "chats")
        self.patches = [mock.patch.object(cursor, "SESS", self.projects), mock.patch.object(cursor, "CHATS", self.chats)]
        for pt in self.patches: pt.start()
        self.addCleanup(lambda: [pt.stop() for pt in self.patches])
        self.addCleanup(__import__("shutil").rmtree, self.d, True)

    def main_path(self, chat, slug="-w"):
        return os.path.join(self.projects, slug, "agent-transcripts", chat, chat + ".jsonl")

    def sub_path(self, parent, sub, slug="-w"):
        return os.path.join(self.projects, slug, "agent-transcripts", parent, "subagents", sub + ".jsonl")

    def flat_path(self, chat, slug="-w"):
        return os.path.join(self.projects, slug, "agent-transcripts", chat + ".jsonl")

    def meta(self, chat, **kw):
        write(os.path.join(self.chats, "deadbeef", chat, "meta.json"), json.dumps(kw) + "\n")


class ConvertTest(LayoutTest):
    def test_full_turn_becomes_prompt_tool_stop(self):
        chat = cid("aaaa1111")
        self.meta(chat, cwd="/w", title="Ma tâche")
        p = self.main_path(chat)
        write(p, user("Analyse le module café") + assistant({"type": "text", "text": "Je regarde."},
              tool("Shell", {"command": "ls -la", "description": "liste"})) + turn())
        evs = cursor.File(p).read()
        self.assertEqual([e["event"] for e in evs], ["UserPromptSubmit", "PreToolUse", "Stop"])
        self.assertEqual(evs[0]["detail"], "Analyse le module café")  # enveloppe timestamp/user_query retirée
        self.assertEqual((evs[1]["tool"], evs[1]["detail"]), ("Bash", "ls -la"))
        self.assertEqual(evs[2]["detail"], "Je regarde.")
        for e in evs:
            self.assertEqual(e["session"], "aaaa1111")
            self.assertEqual((e["source"], e["agent"], e["agent_id"]), ("cursor", "cursor", ""))
            self.assertEqual(e["cwd"], "/w")  # meta.json plutôt que le slug du dossier
            self.assertEqual(e["transcript"], p)

    def test_string_content_and_timestamp_only_wrapper(self):
        chat = cid("bbbb2222")
        p = self.main_path(chat)
        write(p, json.dumps({"role": "user", "message": {"content": "Question simple"}}) + "\n"
              + json.dumps({"role": "user", "message": {"content": [{"type": "text", "text": "<timestamp>ts</timestamp>\nAprès horodatage"}]}}) + "\n"
              + json.dumps({"role": "assistant", "message": {"content": "Réponse simple"}}) + "\n" + turn())
        evs = cursor.File(p).read()
        self.assertEqual([e["detail"] for e in evs], ["Question simple", "Après horodatage", "Réponse simple"])

    def test_injected_or_empty_user_text_ignored(self):
        chat = cid("cccc3333")
        p = self.main_path(chat)
        write(p, user("<user_info>contexte injecté</user_info>", wrap=False)
              + json.dumps({"role": "user", "message": {"content": [{"type": "text", "text": "  "}]}}) + "\n" + turn())
        evs = cursor.File(p).read()
        self.assertEqual([e["event"] for e in evs], ["Stop"])  # aucun UserPromptSubmit parasite

    def test_tool_mapping_and_details(self):
        chat = cid("dddd4444")
        p = self.main_path(chat)
        write(p, assistant(
            tool("Read", {"path": "/w/a.py"}),
            tool("StrReplace", {"path": "/w/b.py", "old_string": "x", "new_string": "y"}),
            tool("Glob", {"glob_pattern": "**/*.py", "path": "/w"}),
            tool("Grep", {"pattern": "TODO", "path": "/w"}),
            tool("Task", {"subagent_type": "dev", "prompt": "Écris les tests"}),
            tool("Task", {"description": "Sans type nommé"}),
            tool("CallDynamicTool", {"namespace": "github", "toolName": "list_issues", "arguments": {"owner": "marissa274"}}),
        ))
        evs = cursor.File(p).read()
        self.assertEqual([(e["tool"], e["detail"]) for e in evs], [
            ("Read", "/w/a.py"), ("Edit", "/w/b.py"), ("Glob", "**/*.py"), ("Grep", "TODO"),
            ("spawn_agent", "dev: Écris les tests"), ("spawn_agent", "Sans type nommé"),
            ("github.list_issues", '{"owner": "marissa274"}'),
        ])

    def test_error_turn_uses_error_text(self):
        chat = cid("eeee5555")
        p = self.main_path(chat)
        write(p, assistant({"type": "text", "text": "presque"}) + turn("error", error="boom"))
        self.assertEqual(cursor.File(p).read()[0]["detail"], "boom")

    def test_garbage_unknown_and_thinking_ignored(self):
        chat = cid("ffff6666")
        p = self.main_path(chat)
        write(p, "pas du json\n[1, 2]\n" + json.dumps({"role": "system", "message": {"content": []}}) + "\n"
              + assistant({"type": "thinking", "text": "hmm"}, {"type": "text", "text": "ok"}) + turn())
        self.assertEqual([e["event"] for e in cursor.File(p).read()], ["Stop"])

    def test_session_key_matches_task_key(self):
        chat = cid("0123abcd", "0000000000aa")
        p = self.main_path(chat)
        write(p, user("x"))
        self.assertEqual(cursor.File(p).session, task_key(chat, "cursor"))


class SubagentTest(LayoutTest):
    def test_subagent_events_roll_up_to_parent(self):
        parent, sub = cid("1111aaaa"), cid("2222bbbb", "000000000002")
        p = self.sub_path(parent, sub)
        write(p, user("Mission du sous-agent") + assistant(tool("Shell", {"command": "pwd"})) + turn())
        evs = cursor.File(p).read()
        self.assertEqual([e["event"] for e in evs], ["SubagentStart", "PreToolUse", "SubagentStop"])
        for e in evs:
            self.assertEqual(e["session"], "1111aaaa")  # rattaché à la tâche racine
            self.assertEqual(e["agent_id"], sub)
            self.assertEqual(e["agent"], "cursor · agent")

    def test_resumed_subagent_does_not_announce_start(self):
        parent, sub = cid("3333cccc"), cid("4444dddd", "000000000002")
        p = self.sub_path(parent, sub)
        write(p, user("Mission") + assistant(tool("Shell", {"command": "pwd"})))
        fl = cursor.File(p, os.path.getsize(p))  # session reprise : on ne suit que la suite
        with open(p, "a") as f: f.write(assistant(tool("Shell", {"command": "ls"})))
        self.assertEqual([e["event"] for e in fl.read()], ["PreToolUse"])


class ReadMechanicsTest(LayoutTest):
    def test_utf8_char_split_between_reads(self):
        chat = cid("5555eeee")
        p = self.main_path(chat)
        data = (user("café") + assistant(tool("Read", {"path": "/w/café.py"}))).encode()
        cut = data.index("é".encode()) + 1
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f: f.write(data[:cut])
        fl = cursor.File(p)
        evs = fl.read()
        with open(p, "ab") as f: f.write(data[cut:])
        evs += fl.read()
        self.assertEqual([e["event"] for e in evs], ["UserPromptSubmit", "PreToolUse"])
        self.assertIn("é", evs[1]["detail"])

    def test_offset_counts_bytes_actually_read(self):
        chat = cid("6666ffff")
        p = self.main_path(chat)
        write(p, user("x"))
        n = os.path.getsize(p)
        fl = cursor.File(p)
        with mock.patch.object(cursor.os.path, "getsize", return_value=n + 100):
            fl.read()
        self.assertEqual(fl.off, n)

    def test_shrink_rewrite_does_not_reemit_seen_lines(self):
        chat = cid("77770000")
        p = self.main_path(chat)
        first = user("Première demande") + assistant({"type": "text", "text": "première réponse"}) + turn()
        write(p, first)
        fl = cursor.File(p)
        self.assertEqual(len(fl.read()), 2)  # UserPromptSubmit + Stop (le texte seul n'est pas un événement)
        shorter = user("Première demande") + assistant({"type": "text", "text": "seconde"})  # réécriture plus courte
        self.assertLess(len(shorter.encode()), len(first.encode()))
        write(p, shorter)
        self.assertEqual(fl.read(), [])  # la ligne déjà vue n'est pas réémise
        with open(p, "a") as f: f.write(turn())
        evs = fl.read()
        self.assertEqual([(e["event"], e["detail"]) for e in evs], [("Stop", "seconde")])


class FindTest(LayoutTest):
    def test_find_session_thread_root_and_title(self):
        parent, sub, other = cid("88881111"), cid("99992222", "000000000002"), cid("00003333", "000000000003")
        main, subp, flat = self.main_path(parent), self.sub_path(parent, sub), self.flat_path(other)
        self.meta(parent, cwd="/w", title="  Titre Cursor  ")
        write(main, user("x")); write(subp, user("mission")); write(flat, user("y"))
        self.assertEqual(cursor.find_session("88881111"), main)  # pas le fichier du sous-agent
        self.assertEqual(cursor.find_session("00003333"), flat)  # ancienne disposition plate
        self.assertEqual(cursor.find_session("nexiste0"), "")
        self.assertEqual(cursor.find_thread(sub), subp)
        self.assertEqual(cursor.find_thread(parent), main)
        self.assertEqual(cursor.root_session(sub), parent)
        self.assertEqual(cursor.root_session(parent), parent)
        self.assertEqual(cursor.root_session("deadbeef-0000"), "deadbeef-0000")
        self.assertEqual(cursor.title("88881111"), "Titre Cursor")
        self.assertEqual(cursor.title("00003333"), "")  # pas de meta.json
        self.assertEqual(cursor.title(None), "")

    def test_find_thread_rejects_bad_ids(self):
        parent = cid("aaaa5555")
        write(self.main_path(parent), user("x"))
        for bad in ("../secret", "..", "../../x", "*", "", "abc", "aaaa5555/../x", None, 5, "g" * 12, parent + "*", parent + ".jsonl"):
            self.assertEqual(cursor.find_thread(bad), "", repr(bad))

    def test_cwd_decoded_from_slug_only_when_it_exists(self):
        # préfixe sans tiret : un slug ne se décode sans ambiguïté que si aucun composant n'en contient
        root = tempfile.mkdtemp(prefix="hubcursor")
        self.addCleanup(__import__("shutil").rmtree, root, True)
        work = os.path.join(root, "mon", "projet")
        os.makedirs(work)
        slug = work.replace("/", "-")
        chat = cid("bbbb6666")
        p = os.path.join(self.projects, slug, "agent-transcripts", chat, chat + ".jsonl")
        write(p, user("x"))
        self.assertEqual(cursor.File(p).cwd, work)
        ghost = self.main_path(cid("cccc7777"), slug="-chez-personne-ici")
        write(ghost, user("x"))
        self.assertEqual(cursor.File(ghost).cwd, "")  # chemin décodé inexistant : pas d'invention


class TranscriptTest(LayoutTest):
    def test_transcript_items(self):
        chat = cid("dddd8888")
        p = self.main_path(chat)
        write(p, user("Fais la tâche") + assistant({"type": "text", "text": "Je m'y mets."},
              tool("Read", {"path": "/w/a.py"}), tool("Shell", {"command": "make test"})) + turn())
        items = cursor.transcript(p)
        self.assertEqual(items, [
            {"k": "mission", "t": "Fais la tâche"},
            {"k": "text", "t": "Je m'y mets."},
            {"k": "tool", "name": "Read", "t": "/w/a.py"},
            {"k": "tool", "name": "Bash", "t": "make test"},
        ])


class RegistrationTest(unittest.TestCase):
    def test_adapter_registered_with_codex_interface(self):
        self.assertIn(cursor, ADAPTERS)
        self.assertEqual(cursor.NAME, "cursor")
        self.assertTrue(cursor.ROOT_DIR.endswith("projects"))
        for fn in ("start", "find_session", "transcript", "title", "find_thread"):
            self.assertTrue(callable(getattr(cursor, fn)), fn)


class DelayTest(LayoutTest):
    def test_adapter_events_are_delayed(self):
        got = []
        cursor.STOP.clear()
        with mock.patch.object(cursor, "DELAY", 2):
            t = threading.Thread(target=cursor.loop, args=(lambda evs: got.append((time.time(), evs)),), daemon=True)
            t.start()
            try:
                time.sleep(0.3)
                t0 = time.time()
                chat = cid("87654321")
                write(self.main_path(chat), assistant(tool("Shell", {"command": "ls"})))
                time.sleep(1.6)
                self.assertEqual(got, [])  # pas encore émis : même délai que Codex
                for _ in range(40):
                    if got: break
                    time.sleep(0.1)
            finally:
                cursor.STOP.set(); t.join(3)
        self.assertTrue(got)
        self.assertGreaterEqual(got[0][0] - t0, 1.9)
        self.assertEqual(got[0][1][0]["session"], "87654321")
        self.assertEqual(got[0][1][0]["source"], "cursor")


if __name__ == "__main__":
    unittest.main()
