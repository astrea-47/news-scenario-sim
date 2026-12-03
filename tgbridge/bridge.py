"""Telegram -> Claude Code bridge. One forum topic per project.

Runs on your own computer. Each message in a project topic is sent to
`claude -p` (headless Claude Code) in that project's folder, resuming the
topic's session, and the result is posted back into the same topic.

Security:
- Only ALLOWED_USER_IDS in the one configured CHAT_ID are served; everyone else is ignored.
- The prompt goes to Claude Code via stdin, never as a command-line argument
  (Windows .cmd shims re-parse arguments, so user text there would be injectable).
- Permission mode is whitelisted; no bypass/skip-permissions mode is offered.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

import requests

API = "https://api.telegram.org/bot{token}/{method}"
MODES = ("default", "acceptEdits", "plan")
MAX_MSG = 4000
_SAFE_NAME = re.compile(r"[^\w.-]+", re.UNICODE)
_UUID = re.compile(r"^[0-9a-fA-F-]{36}$")
_TOOLS_OK = re.compile(r"^[A-Za-z0-9_(),:*./ -]*$")

HELP = (
    "/new <ad> [qovluq] — yeni proyekt + mövzu\n"
    "/sync — PROJECTS_ROOT-dakı hər qovluq üçün mövzu aç\n"
    "/list — proyektlər\n"
    "/status — bu mövzunun vəziyyəti\n"
    "/stop — işləyən Claude-u dayandır\n"
    "/reset — yeni Claude sessiyası\n"
    "/mode default|acceptEdits|plan\n"
    "Mövzuya adi mesaj yaz → Claude Code həmin qovluqda işləyir."
)


# ---------- config / state ----------

def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"'))


class Config:
    def __init__(self) -> None:
        e = os.environ
        self.token = e["TELEGRAM_BOT_TOKEN"]
        self.chat_id = int(e["CHAT_ID"])
        self.allowed = {int(x) for x in re.split(r"[,\s]+", e["ALLOWED_USER_IDS"]) if x}
        self.root = Path(os.path.expanduser(e.get("PROJECTS_ROOT", "~/projects"))).resolve()
        self.claude_bin = e.get("CLAUDE_BIN", "claude")
        self.mode = e.get("PERMISSION_MODE", "acceptEdits")
        self.allowed_tools = e.get("ALLOWED_TOOLS", "")
        self.timeout = int(e.get("CLAUDE_TIMEOUT", "1800"))
        self.state_path = Path(e.get("STATE_PATH", str(Path(__file__).with_name("state.json"))))
        if self.mode not in MODES:
            raise SystemExit(f"PERMISSION_MODE must be one of {MODES}")
        if not _TOOLS_OK.match(self.allowed_tools):
            raise SystemExit("ALLOWED_TOOLS contains unsafe characters")


class State:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.Lock()
        self.topics: dict[str, dict] = json.loads(path.read_text(encoding="utf-8"))["topics"] if path.exists() else {}

    def save(self) -> None:
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"topics": self.topics}, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)


# ---------- telegram ----------

class TgError(Exception):
    pass


def chunks(text: str, n: int = MAX_MSG) -> list[str]:
    text = text or "(boş cavab)"
    out = []
    while len(text) > n:
        cut = text.rfind("\n", 0, n)
        cut = cut if cut > n // 2 else n
        out.append(text[:cut])
        text = text[cut:].lstrip("\n")
    out.append(text)
    return out


class Telegram:
    def __init__(self, token: str) -> None:
        self.token = token
        self.s = requests.Session()

    def call(self, method: str, files=None, timeout: float = 70, **params):
        url = API.format(token=self.token, method=method)
        params = {k: v for k, v in params.items() if v is not None}
        r = self.s.post(url, data=params, files=files, timeout=timeout) if files else self.s.post(url, json=params, timeout=timeout)
        data = r.json()
        if not data.get("ok"):
            raise TgError(data.get("description", "unknown error"))
        return data["result"]

    def send(self, chat_id: int, thread_id: int | None, text: str) -> None:
        parts = chunks(text)
        if len(parts) > 3:  # long output: first part inline, full text as a file
            self.call("sendMessage", chat_id=chat_id, message_thread_id=thread_id, text=parts[0], disable_web_page_preview=True)
            self.call("sendDocument", chat_id=chat_id, message_thread_id=thread_id,
                      files={"document": ("output.md", text.encode("utf-8"))})
            return
        for p in parts:
            self.call("sendMessage", chat_id=chat_id, message_thread_id=thread_id, text=p, disable_web_page_preview=True)


# ---------- claude code ----------

def build_cmd(cfg: Config, mode: str, session_id: str | None) -> list[str]:
    exe = shutil.which(cfg.claude_bin) or cfg.claude_bin
    cmd = [exe, "-p", "--output-format", "json", "--permission-mode", mode]
    if session_id and _UUID.match(session_id):
        cmd += ["--resume", session_id]
    if cfg.allowed_tools:
        cmd += ["--allowedTools", cfg.allowed_tools]
    return cmd


def parse_result(stdout: str, stderr: str = "") -> dict:
    for candidate in (stdout.strip(), (stdout.strip().splitlines() or [""])[-1]):
        try:
            d = json.loads(candidate)
            if isinstance(d, dict) and "result" in d:
                return {"text": d.get("result") or "", "session_id": d.get("session_id"),
                        "cost": d.get("total_cost_usd"), "secs": (d.get("duration_ms") or 0) / 1000,
                        "error": bool(d.get("is_error"))}
        except json.JSONDecodeError:
            continue
    tail = (stderr or stdout).strip()[-1500:]
    return {"text": f"Claude Code xətası:\n{tail or '(çıxış yoxdur)'}", "session_id": None, "cost": None, "secs": 0, "error": True}


def kill_tree(p: subprocess.Popen) -> None:
    if p.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def run_claude(cfg: Config, topic: dict, prompt: str, register) -> dict:
    kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    p = subprocess.Popen(build_cmd(cfg, topic.get("mode", cfg.mode), topic.get("session_id")), cwd=topic["dir"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace", **kw)
    register(p)
    try:
        out, err = p.communicate(prompt, timeout=cfg.timeout)
    except subprocess.TimeoutExpired:
        kill_tree(p)
        out, err = p.communicate()
        return {"text": f"Vaxt bitdi ({cfg.timeout}s), proses dayandırıldı.", "session_id": None, "cost": None, "secs": cfg.timeout, "error": True}
    finally:
        register(None)
    return parse_result(out, err)


# ---------- bridge ----------

class Bridge:
    def __init__(self, cfg: Config, tg: Telegram, state: State, runner=run_claude) -> None:
        self.cfg, self.tg, self.state, self.runner = cfg, tg, state, runner
        self.procs: dict[str, subprocess.Popen | None] = {}
        self.queues: dict[str, deque] = {}
        self.busy: set[str] = set()
        self.lock = threading.Lock()

    def reply(self, thread: int | None, text: str) -> None:
        self.tg.send(self.cfg.chat_id, thread, text)

    def handle(self, update: dict) -> None:
        msg = update.get("message")
        if not msg:
            return
        if msg.get("from", {}).get("id") not in self.cfg.allowed or msg.get("chat", {}).get("id") != self.cfg.chat_id:
            return
        text = (msg.get("text") or "").strip()
        if not text:
            return
        thread = msg.get("message_thread_id") if msg.get("is_topic_message") else None
        if text.startswith("/"):
            self.command(text, thread)
        elif thread is None or str(thread) not in self.state.topics:
            self.reply(thread, "Bu mövzu proyektə bağlı deyil. /new <ad> yaz.")
        else:
            self.dispatch(str(thread), text)

    # commands
    def command(self, text: str, thread: int | None) -> None:
        head, _, arg = text.partition(" ")
        cmd = head.split("@", 1)[0].lower()
        arg = arg.strip()
        key = str(thread) if thread is not None else None
        topic = self.state.topics.get(key) if key else None
        if cmd in ("/start", "/help"):
            self.reply(thread, HELP)
        elif cmd == "/new":
            if not arg:
                return self.reply(thread, "İstifadə: /new <ad> [qovluq]")
            name, _, path = arg.partition(" ")
            self.new_project(name, Path(os.path.expanduser(path.strip())) if path.strip() else None)
        elif cmd == "/sync":
            mapped = {Path(t["dir"]).resolve() for t in self.state.topics.values()}
            self.cfg.root.mkdir(parents=True, exist_ok=True)
            new = [d for d in sorted(self.cfg.root.iterdir()) if d.is_dir() and not d.name.startswith(".") and d.resolve() not in mapped]
            for d in new:
                self.new_project(d.name, d)
            self.reply(thread, f"{len(new)} yeni mövzu açıldı." if new else "Yeni qovluq yoxdur.")
        elif cmd == "/list":
            rows = [f"• {t['name']} — {t['dir']} ({t.get('mode')})" for t in self.state.topics.values()]
            self.reply(thread, "\n".join(rows) or "Proyekt yoxdur.")
        elif topic is None:
            self.reply(thread, "Bu əmr yalnız proyekt mövzusunda işləyir.")
        elif cmd == "/status":
            q = len(self.queues.get(key, ()))
            self.reply(thread, f"{topic['name']}\nQovluq: {topic['dir']}\nRejim: {topic.get('mode')}\n"
                               f"Sessiya: {topic.get('session_id') or 'yeni'}\nİşləyir: {'bəli' if key in self.busy else 'yox'}, növbə: {q}")
        elif cmd == "/stop":
            with self.lock:
                self.queues.get(key, deque()).clear()
                p = self.procs.get(key)
            if p:
                kill_tree(p)
                self.reply(thread, "Dayandırıldı, növbə təmizləndi.")
            else:
                self.reply(thread, "İşləyən proses yoxdur.")
        elif cmd == "/reset":
            topic["session_id"] = None
            self.state.save()
            self.reply(thread, "Növbəti mesaj yeni sessiya başladacaq.")
        elif cmd == "/mode":
            if arg not in MODES:
                return self.reply(thread, f"Rejimlər: {', '.join(MODES)}")
            topic["mode"] = arg
            self.state.save()
            self.reply(thread, f"Rejim: {arg}")
        else:
            self.reply(thread, HELP)

    def new_project(self, name: str, path: Path | None) -> None:
        name = _SAFE_NAME.sub("-", name).strip("-.")[:64]
        if not name:
            return self.reply(None, "Ad keçərsizdir.")
        if path is not None and not path.is_absolute():
            path = self.cfg.root / path
        d = (path or self.cfg.root / name).resolve()
        if any(Path(t["dir"]).resolve() == d for t in self.state.topics.values()):
            return self.reply(None, f"{d} artıq bağlıdır.")
        d.mkdir(parents=True, exist_ok=True)
        res = self.tg.call("createForumTopic", chat_id=self.cfg.chat_id, name=name[:128])
        tid = res["message_thread_id"]
        self.state.topics[str(tid)] = {"name": name, "dir": str(d), "mode": self.cfg.mode, "session_id": None}
        self.state.save()
        self.reply(tid, f"Proyekt: {name}\nQovluq: {d}\nRejim: {self.cfg.mode}\nTapşırığı yaz.")

    # execution
    def dispatch(self, key: str, prompt: str) -> None:
        with self.lock:
            q = self.queues.setdefault(key, deque())
            if key in self.busy:
                q.append(prompt)
                n = len(q)
            else:
                self.busy.add(key)
                n = 0
        if n:
            self.reply(int(key), f"Növbədə: {n}")
            return
        threading.Thread(target=self._worker, args=(key, prompt), daemon=True).start()

    def _worker(self, key: str, prompt: str) -> None:
        while True:
            topic = self.state.topics[key]
            try:
                self.tg.call("sendChatAction", chat_id=self.cfg.chat_id, message_thread_id=int(key), action="typing")
            except Exception:
                pass
            res = self.runner(self.cfg, topic, prompt, lambda p: self.procs.__setitem__(key, p))
            if res.get("session_id"):
                topic["session_id"] = res["session_id"]
                self.state.save()
            foot = ""
            if res.get("cost") is not None:
                foot = f"\n\n— ${res['cost']:.3f} · {res['secs']:.0f}s"
            try:
                self.reply(int(key), (res["text"] or "(boş cavab)") + foot)
            except Exception as e:
                print(f"send failed: {e}", file=sys.stderr)
            with self.lock:
                q = self.queues.get(key)
                if not q:
                    self.busy.discard(key)
                    return
                prompt = q.popleft()


def main() -> None:
    load_env(Path(__file__).with_name(".env"))
    cfg = Config()
    if not shutil.which(cfg.claude_bin):
        print(f"warning: '{cfg.claude_bin}' not on PATH", file=sys.stderr)
    tg = Telegram(cfg.token)
    bridge = Bridge(cfg, tg, State(cfg.state_path))
    me = tg.call("getMe")
    print(f"bridge up as @{me['username']}, root={cfg.root}")
    offset = None
    while True:
        try:
            updates = tg.call("getUpdates", offset=offset, timeout=50, allowed_updates=["message"])
        except (requests.RequestException, TgError) as e:
            print(f"poll error: {e}", file=sys.stderr)
            time.sleep(5)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            try:
                bridge.handle(u)
            except Exception as e:  # one bad update must not kill the bridge
                print(f"handle error: {type(e).__name__}: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
