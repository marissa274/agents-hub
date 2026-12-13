"""Adaptateur Gemini CLI : lit les sessions Gemini CLI (~/.gemini/chats/) et les ajoute au flux du Hub.

Gemini CLI stocke ses conversations en JSONL dans ~/.gemini/tmp/<project_hash>/chats/.
La première ligne est une métadonnée header sans champ "type", les lignes suivantes portent
un champ "type" ("user", "gemini", "info", "error", etc.) ainsi que toolCalls, content, etc.

Pour ajouter un autre outil (Cursor, Gemini...), copiez ce fichier, changez NAME,
ROOT_DIR et la conversion des lignes, puis ajoutez le module à ADAPTERS dans
adapters/__init__.py.
"""
import glob, json, os, re, time, threading
from common import short, task_key, readable

GEMINI_HOME = os.environ.get("GEMINI_HOME") or os.path.expanduser("~/.gemini")
NAME = "gemini"
_TITLES = {"sig": None, "off": 0, "map": {}}
INDEX = os.path.join(GEMINI_HOME, "session_index.jsonl")

META = '{"sessionId":"abcdef123456","projectHash":"x","startTime":"2026","lastUpdated":"2026"}\n'
CALL = '{"id":"t1","timestamp":"2026-01-01T00:00:00Z","type":"user","content":{"text":"café"}}\n'

ROOT_DIR = os.path.realpath(os.path.join(GEMINI_HOME, "chats"))
SESS = ROOT_DIR
STOP = threading.Event()
DELAY = 2

TID_RE = re.compile(r"^[0-9a-fA-F-]{8,64}$")


def tool_detail(p):
    raw = p.get("arguments") or p.get("input") or ""
    try: a = json.loads(raw) if isinstance(raw, str) else raw
    except Exception: a = raw
    if isinstance(a, dict):
        msg = a.get("message") or ""
        task = a.get("task_name") or ""
        who = a.get("agent_type") or a.get("role") or ""
        if who: return short(f"{who}: {msg}") if msg else short(who)
        if task: return short(f"{task}: {msg}") if msg else short(task)
        if msg and not msg.startswith("<"): return short(msg)
    return short(a)


class File:
    def __init__(self, path, off=0):
        self.path, self.buf = path, b""
        self.off = off
        self.agent, self.thread, self.cwd, self.session = "gemini", "", "", ""
        self.ready = False
        self._load_meta()

    def _load_meta(self):
        try:
            with open(self.path) as f:
                first = f.readline().strip()
            if not first: return
            d = json.loads(first)
            session_id = d.get("sessionId") or d.get("session_id") or ""
            parent_thread_id = d.get("parent_thread_id") or ""
            id_ = d.get("id") or ""
            if session_id:
                self.session = task_key(session_id, "gemini")
            elif parent_thread_id:
                self.session = task_key(parent_thread_id, "gemini")
            elif id_:
                self.session = task_key(id_, "gemini")
            else:
                self.session = ""
            self.ready = True
        except Exception:
            self.ready = False

    def read(self):
        if not self.ready:
            self._load_meta()
            if not self.ready: return []
        size = os.path.getsize(self.path)
        if size <= self.off: return []
        with open(self.path, "rb") as f:
            f.seek(self.off); data = f.read()
        self.off += len(data)
        lines = (self.buf + data).split(b"\n")
        self.buf = lines.pop()
        out = []
        for l in lines:
            try: d = json.loads(l.decode(errors="replace"))
            except Exception: continue
            ev = self.convert(d)
            if ev: out.append(ev)
        return out

    def convert(self, d):
        t = d.get("type")
        p = d.get("payload") or d
        base = {"ts": time.time(), "session": self.session, "agent_id": "",
                "agent": self.agent, "tool": "", "detail": "", "cwd": self.cwd, "transcript": self.path, "source": NAME}

        # Ignorer la première ligne header Gemini (pas de "type", mais "sessionId")
        if t is None and d.get("sessionId"): return None

        # Type user -> UserPromptSubmit
        if t == "user":
            content = p.get("content") or {}
            txt = ""
            if isinstance(content, dict): txt = content.get("text") or ""
            elif isinstance(content, str): txt = content
            if txt.strip() and not txt.lstrip().startswith("<"):
                return {**base, "event": "UserPromptSubmit", "detail": short(txt)}

        # Type gemini -> Notification (réponse du modèle)
        if t == "gemini":
            content = p.get("content") or {}
            txt = ""
            if isinstance(content, dict): txt = content.get("text") or ""
            elif isinstance(content, str): txt = content
            if txt.strip():
                return {**base, "event": "Notification", "detail": short(txt[:200])}

        # Outil appelé (toolCalls)
        if p.get("toolCalls"):
            names = [short(tc.get("name") or "") for tc in p["toolCalls"] if isinstance(tc, dict) and tc.get("name")]
            if names:
                return {**base, "event": "PreToolUse", "tool": names[0], "detail": short(", ".join(names))}

        # Info/erreur -> Stop
        if t in ("info", "error"):
            return {**base, "event": "Stop", "detail": ""}

        # $set et $rewindTo -> ignorer
        if t == "$set" or t == "$rewindTo": return None

        return None


def all_files():
    return glob.glob(f"{SESS}/**/*.jsonl", recursive=True)


def size(p):
    try: return os.path.getsize(p)
    except OSError: return 0


def loop(emit):
    known = {p: size(p) for p in all_files()}
    files = {}
    queue = []
    while not STOP.is_set():
        try:
            new_events = []
            for path in all_files():
                if path in files: continue
                if path not in known:
                    files[path] = File(path, 0)
                elif size(path) != known[path]:
                    files[path] = File(path, known[path])
            for f in files.values():
                new_events += f.read()
            now = time.time()
            queue += [(now + DELAY, e) for e in new_events]
            due = [e for t, e in queue if t <= now]
            if due:
                queue = [(t, e) for t, e in queue if t > now]
                emit(due)
        except Exception:
            pass
        time.sleep(1)


def start(emit):
    threading.Thread(target=loop, args=(emit,), daemon=True).start()


def find_session(sid):
    best = ""
    if not sid or not sid.isalnum(): return best
    for f in glob.glob(f"{glob.escape(SESS)}/**/*{sid}.jsonl", recursive=True):
        try:
            with open(f) as fh:
                for line in fh:
                    line = line.strip()
                    if not line: continue
                    d = json.loads(line)
                    sid2 = d.get("sessionId") or d.get("session_id") or d.get("id") or ""
                    if task_key(sid2, "gemini") != sid: continue
        except Exception: continue
        if not best or os.path.getmtime(f) > os.path.getmtime(best): best = f
    return best


def find_thread(tid):
    if not isinstance(tid, str) or not TID_RE.match(tid): return ""
    best = ""
    for f in glob.glob(f"{glob.escape(SESS)}/**/*-{tid}.jsonl", recursive=True):
        if not best or os.path.getmtime(f) > os.path.getmtime(best): best = f
    return best


def root_session(tid):
    path = find_thread(tid)
    if path:
        try:
            with open(path) as fh:
                for line in fh:
                    line = line.strip()
                    if not line: continue
                    d = json.loads(line)
                    # Vérifier session_id (format court) d'abord, puis sessionId (UUID)
                    sid = d.get("session_id") or d.get("sessionId") or ""
                    if sid: return str(sid)
                    break
        except Exception: pass
    return tid


def transcript(path, short_fn=short):
    items = []
    try:
        with open(path, "rb") as f:
            data = f.read()
        if len(data) > 3_000_000:
            data = data[-3_000_000:]
        lines = data.decode(errors="ignore").splitlines()
    except Exception:
        return items
    for l in lines:
        l = l.strip()
        if not l: continue
        try: d = json.loads(l)
        except Exception: continue
        if d.get("sessionId") and not d.get("type"): continue
        ty = d.get("type")
        if ty == "user":
            content = d.get("content") or {}
            txt = ""
            if isinstance(content, dict): txt = content.get("text") or ""
            elif isinstance(content, str): txt = content
            if txt.strip() and not txt.startswith("<"):
                items.append({"k": "text", "t": short_fn(txt, 4000)})
        if ty == "gemini":
            content = d.get("content") or {}
            txt = ""
            if isinstance(content, dict): txt = content.get("text") or ""
            elif isinstance(content, str): txt = content
            if txt.strip():
                items.append({"k": "text", "t": short_fn(txt, 4000)})
        if d.get("toolCalls"):
            for tc in d.get("toolCalls", []):
                if isinstance(tc, dict) and tc.get("name"):
                    items.append({"k": "tool", "name": tc["name"], "t": short_fn(tc.get("name") or "", 500)})
    return items[-400:]


def title(sid):
    return ""


def all_files():
    return glob.glob(f"{SESS}/**/*.jsonl", recursive=True)