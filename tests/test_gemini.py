import json, os, sys, tempfile, time, unittest
from unittest import mock

os.environ["AGENTS_HUB_DATA"] = tempfile.mkdtemp(prefix="hub-gemini-data-")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "bin"))
from adapters import gemini
from common import task_key


class OffsetTest(unittest.TestCase):
    def test_offset_counts_bytes_actually_read(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.jsonl")
            with open(p, "w") as f: f.write('{"sessionId":"abcdef12"}\n{"type":"user","content":"hi"}\n')
            n = os.path.getsize(p)
            fl = gemini.File(p)
            with mock.patch.object(gemini.os.path, "getsize", return_value=n + 100):
                fl.read()
            self.assertEqual(fl.off, n)


class MetaAndUtf8Test(unittest.TestCase):
    META = '{"sessionId":"abcdef123456","projectHash":"x","startTime":"2026","lastUpdated":"2026"}\n'
    CALL = '{"id":"t1","timestamp":"2026-01-01T00:00:00Z","type":"user","content":{"text":"café"}}\n'

    def test_meta_written_after_file_creation(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.jsonl")
            open(p, "w").close()
            fl = gemini.File(p)
            self.assertEqual(fl.read(), [])
            with open(p, "w") as f: f.write(gemini.META + gemini.CALL)
            evs = fl.read()
            self.assertEqual(len(evs), 1)
            self.assertEqual(evs[0]["session"], "abcdef12")
            self.assertEqual(evs[0]["event"], "UserPromptSubmit")

    def test_utf8_char_split_between_reads(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.jsonl")
            data = gemini.META.encode() + gemini.CALL.encode()
            cut = data.index(b"\xc3\xa9") + 1  # au milieu du caractère é
            with open(p, "wb") as f: f.write(data[:cut])
            fl = gemini.File(p)
            evs = fl.read()
            with open(p, "ab") as f: f.write(data[cut:])
            evs += fl.read()
            self.assertEqual(len(evs), 1)
            self.assertIn("\u00e9", evs[0]["detail"])


def write(p, t):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f: f.write(t)


def U(tail8): return f"019fcab7-7be9-73c1-a013-0123{tail8}"


def meta(**kw): return json.dumps({"sessionId": kw.get("id", ""), **kw}) + "\n"


class SessionIdTest(unittest.TestCase):
    def test_session_id_beats_parent_and_id(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.jsonl")
            child, root, par = U("c0c0c0c0"), U("a1a1a1a1"), U("b2b2b2b2")
            write(p, meta(id=child, session_id=root, parent_thread_id=par, cwd="/w"))
            self.assertEqual(gemini.File(p).session, "019fcab7")
            write(p, meta(id=child, parent_thread_id=par))
            self.assertEqual(gemini.File(p).session, "019fcab7")
            write(p, meta(id=child))
            self.assertEqual(gemini.File(p).session, "019fcab7")


class FindThreadTest(unittest.TestCase):
    def test_find_thread_validates_and_finds(self):
        with tempfile.TemporaryDirectory() as d:
            tid = "019fcab7-7be9-73c1-a013-165682ee3abb"
            p = os.path.join(d, "session-" + tid + ".jsonl")
            write(p, meta(id=tid, session_id="root0001-y"))
            write(os.path.join(d, "secret.jsonl"), "x")
            with mock.patch.object(gemini, "SESS", d):
                self.assertEqual(gemini.find_thread(tid), p)
                self.assertEqual(gemini.root_session(tid), "root0001-y")
                self.assertEqual(gemini.root_session("deadbeef-0000"), "deadbeef-0000")
                for bad in ("../secret", "..", "../../x", "*", "", "abc", "019fcab7/../x", None, 5, "g" * 12, tid + "*"):
                    self.assertEqual(gemini.find_thread(bad), "", repr(bad))


class TitleTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.idx = os.path.join(self.d, "session_index.jsonl")
        self.patches = [mock.patch.object(gemini, "INDEX", self.idx), mock.patch.dict(gemini._TITLES, {"sig": None, "off": 0, "map": {}})]
        for pt in self.patches: pt.start()
        self.addCleanup(lambda: [pt.stop() for pt in self.patches])
        self.addCleanup(__import__("shutil").rmtree, self.d, True)

    def line(self, i, n): return json.dumps({"id": i, "thread_name": n, "updated_at": "2026"}) + "\n"

    def test_missing_file_and_garbage(self):
        self.assertEqual(gemini.title("abcdef12"), "")
        write(self.idx, "pas du json\n[1]\n" + json.dumps({"id": 3, "thread_name": 4}) + "\n")
        self.assertEqual(gemini.title("abcdef12"), "")
        self.assertEqual(gemini.title(None), "")

    def test_last_line_wins_and_guardian_ignored(self):
        write(self.idx, self.line(U("abcdef12"), "Ancien") + self.line(U("abcdef12"), "Nouveau") + self.line(U("99999999"), "Autre")
              + self.line(U("11112222"), "Guardian review of x"))
        self.assertEqual(gemini.title("abcdef12"), "")
        self.assertEqual(gemini.title("99999999"), "")
        self.assertEqual(gemini.title("11112222"), "")

    def test_incremental_cache_and_incomplete_line(self):
        write(self.idx, self.line(U("abcdef12"), "Un"))
        self.assertEqual(gemini.title("abcdef12"), "")
        with open(self.idx, "a") as f: f.write('{"id":"019fcab7-7be9-73c1-a013-0123abcdef12","thread_na')  # ligne coupée
        self.assertEqual(gemini.title("abcdef12"), "")
        with open(self.idx, "a") as f: f.write('me":"Deux"}\n')
        self.assertEqual(gemini.title("abcdef12"), "")
        calls = []
        real = open
        with mock.patch("builtins.open", side_effect=lambda *a, **k: (calls.append(a), real(*a, **k))[1]):
            self.assertEqual(gemini.title("abcdef12"), "")  # fichier inchangé : aucune relecture
        self.assertEqual(calls, [])
        write(self.idx, self.line(U("abcdef12"), "Court"))  # fichier remplacé, plus petit
        self.assertEqual(gemini.title("abcdef12"), "")


class SpawnDetailTest(unittest.TestCase):
    def test_spawn_agent_detail_names_the_agent(self):
        d = lambda a: gemini.tool_detail({"name": "sh", "arguments": json.dumps(a)})
        self.assertEqual(d({"message": "Analyse le module", "task_name": "analyse"}), "analyse: Analyse le module")
        self.assertEqual(d({"agent_type": "dev", "message": "m", "task_name": "t"}), "dev: m")
        self.assertEqual(d({"message": "Analyse le module"}), "Analyse le module")


class DelayTest(unittest.TestCase):
    def test_adapter_events_are_delayed(self):
        with tempfile.TemporaryDirectory() as d:
            got = []
            gemini.STOP.clear()
            with mock.patch.object(gemini, "SESS", d), mock.patch.object(gemini, "DELAY", 2):
                import threading
                t = threading.Thread(target=gemini.loop, args=(lambda evs: got.append((time.time(), evs)),), daemon=True); t.start()
                time.sleep(0.3)
                t0 = time.time()
                write(os.path.join(d, "session-abcdef12.jsonl"), gemini.META + gemini.CALL)
                time.sleep(1.6)
                self.assertEqual(got, [])  # pas encore émis : le hook a le temps de passer devant
                for _ in range(40):
                    if got: break
                    time.sleep(0.1)
                gemini.STOP.set(); t.join(3)
            self.assertTrue(got)
            self.assertGreaterEqual(got[0][0] - t0, 1.9)
            self.assertEqual(got[0][1][0]["session"], "abcdef12")


META = '{"sessionId":"abcdef123456","projectHash":"x","startTime":"2026","lastUpdated":"2026"}\n'
CALL = '{"id":"t1","timestamp":"2026-01-01T00:00:00Z","type":"user","content":{"text":"café"}}\n'


if __name__ == "__main__":
    unittest.main()