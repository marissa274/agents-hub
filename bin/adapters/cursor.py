"""Adaptateur Cursor : lit les transcriptions de l'agent Cursor et les ajoute au flux du Hub.

Cursor (CLI `agent`/`cursor-agent` et fenêtre Agents de l'IDE) écrit, par session, un miroir
JSONL lisible sous ~/.cursor/projects/<projet>/agent-transcripts/<chat>/<chat>.jsonl
(ancienne disposition plate : agent-transcripts/<chat>.jsonl ; sous-agents :
agent-transcripts/<chat>/subagents/<sous-agent>.jsonl). Ce sont ces fichiers que l'adaptateur
suit, comme Codex suit ses rollouts. Les conversations qui n'existent que dans les bases
SQLite de l'IDE (state.vscdb) ou le store des chats (store.db) n'ont pas de miroir JSONL :
elles ne peuvent pas apparaître ici.

Lignes du miroir :
  {"role": "user", "message": {"content": [{"type": "text", "text": "..."}]}}
      le texte est enveloppé : "<timestamp>...</timestamp>\\n<user_query>...</user_query>"
  {"role": "assistant", "message": {"content": [...]}}   blocs "text" et "tool_use" (name, input)
  {"type": "turn_ended", "status": "success"|"error", "error"?: "..."}

Limites connues du format : aucun résultat d'outil, aucun horodatage ni identifiant de session
dans les lignes (l'identifiant est le nom du fichier) ; le fichier peut être réécrit en entier
(après compaction ou retour en arrière) au lieu d'être seulement prolongé : l'adaptateur
détecte un recul de taille et ne réémet pas les lignes déjà vues.

Le dossier de travail et le titre viennent, quand il existe, du meta.json du chat
(~/.cursor/chats/<md5(cwd)>/<chat>/meta.json : champs "cwd" et "title") ; à défaut le cwd est
reconstruit depuis le nom du dossier projet seulement s'il désigne un dossier existant.

Interface d'un adaptateur : voir adapters/codex.py (NAME, ROOT_DIR, start, find_session,
transcript, title, find_thread). DELAY garde la même place au hook que pour Codex, au cas où
des hooks Cursor écriraient un jour dans le flux.
"""
import glob, hashlib, json, os, re, threading, time
from common import short, task_key

NAME = "cursor"
CURSOR = os.environ.get("CURSOR_CONFIG_DIR") or os.environ.get("CURSOR_DATA_DIR") or os.path.expanduser("~/.cursor")
ROOT_DIR = os.path.realpath(os.path.join(CURSOR, "projects"))
SESS = ROOT_DIR
CHATS = os.path.join(CURSOR, "chats")  # meta.json par chat (cwd, titre) ; absent pour certaines sessions IDE
STOP = threading.Event()  # pour arrêter loop() dans les tests
DELAY = 2  # secondes avant d'émettre un événement de l'adaptateur (le hook passe d'abord)
TID_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
_USER_QUERY = re.compile(r"<user_query>(.*?)</user_query>", re.S)
_TIMESTAMP = re.compile(r"^\s*<timestamp>.*?</timestamp>\s*", re.S)

# Noms d'outils Cursor -> noms que l'interface sait raconter (voir verb()/humanTool() dans ui/index.html)
TOOL_MAP = {"Shell": "Bash", "StrReplace": "Edit", "Task": "spawn_agent"}


def _text_of(content):
    """Texte des blocs "text" d'un contenu (liste de blocs ou chaîne simple)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(p.get("text", "") for p in content
                        if isinstance(p, dict) and p.get("type") in (None, "text") and isinstance(p.get("text"), str))
    return ""


def clean_user(text):
    """Requête utilisateur sans son enveloppe Cursor (<timestamp>…</timestamp>, <user_query>…)."""
    m = _USER_QUERY.search(text or "")
    if m:
        return m.group(1).strip()
    return _TIMESTAMP.sub("", text or "", count=1).strip()


def _input(part):
    raw = part.get("input")
    if raw is None:
        raw = part.get("arguments")
    try:
        a = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        a = raw
    return a


def cursor_tool(part):
    """Nom d'outil Cursor normalisé pour le Hub ; "" si le bloc n'en donne pas."""
    inp = _input(part)
    name = part.get("name") if isinstance(part, dict) else None
    if name == "CallDynamicTool" and isinstance(inp, dict):  # appel MCP : le vrai nom est dans l'entrée
        tn = inp.get("toolName")
        if isinstance(tn, str) and tn:
            details = inp.get("mcpDetails") if isinstance(inp.get("mcpDetails"), dict) else {}
            ns = inp.get("namespace") or details.get("serverName")
            return f"{ns}.{tn}" if isinstance(ns, str) and ns else tn
    if isinstance(name, str) and name:
        return TOOL_MAP.get(name, name)
    return ""


def tool_detail(part):
    a = _input(part)
    name = cursor_tool(part)
    if isinstance(a, dict):
        if name == "spawn_agent":  # outil Task de Cursor : même détail « qui: quoi » que Codex
            who = a.get("subagent_type") or a.get("agent_type") or a.get("role") or a.get("name") or ""
            what = a.get("prompt") or a.get("description") or a.get("message") or ""
            what = what if isinstance(what, str) else short(what)
            return short(f"{who}: {what}" if isinstance(who, str) and who and what else (who if isinstance(who, str) and who else what))
        if part.get("name") == "CallDynamicTool" and isinstance(a.get("arguments"), (dict, str)):
            return tool_detail({"name": name, "input": a["arguments"]})
        if name == "Bash":
            keys = ("command", "cmd", "description")
        elif name == "Edit":
            keys = ("path", "file_path", "pattern")
        elif name == "Grep":
            keys = ("pattern", "path", "query")
        elif name == "Glob":
            keys = ("glob_pattern", "pattern", "path")
        else:
            keys = ("command", "cmd", "path", "file_path", "pattern", "glob_pattern", "query", "url",
                    "description", "prompt", "message", "contents", "text")
        for k in keys:
            if a.get(k):
                return short(a[k])
    return short(a)


def _parse_path(path):
    """(chat racine, ident du fil, sous-agent, dossier projet) d'un chemin de transcription ; None sinon."""
    parts = path.split(os.sep)
    try:
        i = len(parts) - 1 - parts[::-1].index("agent-transcripts")
    except ValueError:
        return None
    if not parts[-1].endswith(".jsonl"):
        return None
    stem = parts[-1][:-len(".jsonl")]
    if not stem:
        return None
    rest = parts[i + 1:]
    slug = parts[i - 1] if i >= 1 else ""
    if "subagents" in rest:
        si = rest.index("subagents")
        if si == 0 or len(rest) < si + 2:
            return None
        return rest[si - 1], stem, True, slug  # le lien au parent est le dossier, pas le contenu
    if len(rest) <= 2:
        return stem, stem, False, slug
    return None


def _chat_meta(chat_id):
    """meta.json d'un chat (cwd, titre) ; {} si absent ou illisible. Jamais d'exception."""
    try:
        if not isinstance(chat_id, str) or not TID_RE.match(chat_id):
            return {}
        hits = glob.glob(os.path.join(glob.escape(CHATS), "*", glob.escape(chat_id), "meta.json"))
        if not hits:
            return {}
        with open(max(hits, key=os.path.getmtime)) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _cwd_for(slug, chat_id):
    cwd = _chat_meta(chat_id).get("cwd")
    if isinstance(cwd, str) and cwd.startswith("/"):
        return cwd
    s = (slug or "").strip("-")
    cand = "/" + s.replace("-", "/") if s else ""
    return cand if cand and os.path.isdir(cand) else ""  # seulement si le chemin décodé existe vraiment


class File:
    def __init__(self, path, off=0):
        self.path, self.buf = path, b""
        self.off = off
        self.agent, self.thread, self.cwd, self.session = NAME, "", "", ""
        self._seen = set()  # empreintes des lignes déjà émises (réécriture complète du fichier)
        self._last_text = ""  # dernier texte de l'assistant, pour le détail de Stop
        self._start_sent = True  # un sous-agent fraîchement suivi annonce son départ à sa première ligne
        meta = _parse_path(path)
        if meta:
            root, own, sub, slug = meta
            self.session = task_key(root, NAME)
            self.thread = own
            self.cwd = _cwd_for(slug, root)
            if sub:
                self.agent = f"{NAME} · agent"
                self._start_sent = off > 0  # session reprise : il a déjà commencé avant nous

    def read(self):
        try:
            size = os.path.getsize(self.path)
        except OSError:
            return []
        replay = None  # empreintes d'avant une réécriture : ces lignes ne sont pas réémises
        if size < self.off:
            if not self._seen:
                self.off, self.buf = size, b""  # session reprise puis réécrite : on repart de la fin actuelle
                return []
            replay, self.off, self.buf = set(self._seen), 0, b""
        if size <= self.off:
            return []
        with open(self.path, "rb") as f:
            f.seek(self.off); data = f.read()
        self.off += len(data)
        lines = (self.buf + data).split(b"\n")
        self.buf = lines.pop()
        out = []
        for l in lines:
            if not l.strip():
                continue
            h = hashlib.sha1(l).hexdigest()
            fresh = replay is None or h not in replay
            self._seen.add(h)
            if not fresh:
                continue
            if self.agent != NAME and not self._start_sent:
                self._start_sent = True
                out.append({**self._base(), "event": "SubagentStart", "detail": ""})
            try:
                d = json.loads(l.decode(errors="replace"))
            except Exception:
                continue
            out += self.convert(d)
        return out

    def _base(self):
        sub = self.agent != NAME
        return {"ts": time.time(), "session": self.session, "agent_id": self.thread if sub else "",
                "agent": self.agent, "tool": "", "detail": "", "cwd": self.cwd, "transcript": self.path, "source": NAME}

    def convert(self, d):
        if not isinstance(d, dict):
            return []
        sub = self.agent != NAME
        base = self._base()
        if d.get("type") == "turn_ended":
            detail = d.get("error") if d.get("status") == "error" and d.get("error") else self._last_text
            self._last_text = ""
            return [{**base, "event": "SubagentStop" if sub else "Stop", "detail": short(detail or "", 400)}]
        role = d.get("role")
        msg = d.get("message") if isinstance(d.get("message"), dict) else {}
        content = msg.get("content")
        if role == "user":
            self._last_text = ""
            if sub:
                return []  # la mission d'un sous-agent n'est pas une demande de la personne (comme Codex)
            txt = clean_user(_text_of(content))
            if txt and not txt.startswith("<"):
                return [{**base, "event": "UserPromptSubmit", "detail": short(txt)}]
            return []
        if role == "assistant":
            out = []
            parts = content if isinstance(content, list) else ([{"type": "text", "text": content}] if isinstance(content, str) else [])
            for p in parts:
                if not isinstance(p, dict):
                    continue
                if p.get("type") in (None, "text"):
                    t = p.get("text")
                    if isinstance(t, str) and t.strip():
                        self._last_text = f"{self._last_text} {t.strip()}".strip()
                elif p.get("type") == "tool_use":
                    out.append({**base, "event": "PreToolUse", "tool": cursor_tool(p) or "outil", "detail": tool_detail(p)})
            return out
        return []


def all_files():
    b = glob.escape(SESS)
    out = []
    for pat in (f"{b}/*/agent-transcripts/*/*.jsonl", f"{b}/*/agent-transcripts/*.jsonl",
                f"{b}/*/agent-transcripts/*/subagents/*.jsonl", f"{b}/*/agent-transcripts/*/subagents/*/*.jsonl"):
        out += glob.glob(pat)
    return out


def size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


def loop(emit):
    # état au démarrage : pour les fichiers déjà là, on suit seulement la suite
    known = {p: size(p) for p in all_files()}
    files = {}
    queue = []  # (heure d'émission, événement)
    while not STOP.is_set():
        try:
            new_events = []
            for path in all_files():
                if path in files: continue
                if path not in known:
                    files[path] = File(path, 0)  # nouvelle session : tout
                elif size(path) != known[path]:
                    files[path] = File(path, known[path])  # session reprise : la suite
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
    """Fichier de l'orchestrateur Cursor d'une session (pas celui d'un sous-agent) ; "" si inconnu."""
    best = ""
    if not sid or not sid.isalnum(): return best
    for f in all_files():
        meta = _parse_path(f)
        if not meta or meta[2] or task_key(meta[0], NAME) != sid: continue
        if not best or os.path.getmtime(f) > os.path.getmtime(best): best = f
    return best


def find_thread(tid):
    """Transcription d'un fil Cursor (orchestrateur ou sous-agent) d'après son identifiant ; "" si invalide ou inconnu."""
    if not isinstance(tid, str) or not TID_RE.match(tid): return ""
    best = ""
    for f in all_files():
        meta = _parse_path(f)
        if not meta: continue
        if meta[2]:
            if tid != meta[1]: continue
        elif tid != meta[0]:
            continue
        if not best or os.path.getmtime(f) > os.path.getmtime(best): best = f
    return best


def root_session(tid):
    """Identifiant du chat racine d'un fil (parent d'un sous-agent, sinon le fil lui-même)."""
    path = find_thread(tid)
    if path:
        meta = _parse_path(path)
        if meta: return meta[0]
    return tid


def title(sid):
    """Titre d'une tâche d'après le meta.json de son chat ; "" si inconnu. Jamais d'exception."""
    try:
        if not isinstance(sid, str) or not sid: return ""
        path = find_session(sid)
        meta = _parse_path(path) if path else None
        t = _chat_meta(meta[0]).get("title") if meta else ""
        return short(t.strip(), 200) if isinstance(t, str) and t.strip() else ""
    except Exception:
        return ""


def transcript(path, short_fn=short):
    """Transcription lisible d'une session Cursor."""
    items = []
    sz = os.path.getsize(path)
    with open(path, "rb") as f:
        if sz > 3_000_000: f.seek(sz - 3_000_000); f.readline()  # longues sessions : la fin suffit
        lines = f.read().decode(errors="ignore").splitlines()
    for l in lines:
        try: d = json.loads(l)
        except Exception: continue
        if not isinstance(d, dict) or d.get("type") == "turn_ended": continue
        msg = d.get("message") if isinstance(d.get("message"), dict) else {}
        content = msg.get("content")
        role = d.get("role")
        if role == "user":
            txt = clean_user(_text_of(content))
            if txt and not txt.startswith("<"):
                items.append({"k": "mission", "t": short_fn(txt, 4000)})
        elif role == "assistant":
            parts = content if isinstance(content, list) else ([{"type": "text", "text": content}] if isinstance(content, str) else [])
            for p in parts:
                if not isinstance(p, dict): continue
                if p.get("type") in (None, "text"):
                    t = (p.get("text") or "").strip() if isinstance(p.get("text"), str) else ""
                    if t: items.append({"k": "text", "t": short_fn(t, 4000)})
                elif p.get("type") == "tool_use":
                    items.append({"k": "tool", "name": cursor_tool(p), "t": short_fn(tool_detail(p), 500)})
    return items[-400:]
