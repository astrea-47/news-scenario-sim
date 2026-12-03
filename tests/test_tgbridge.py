import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tgbridge"))
import bridge as b  # noqa: E402


class FakeTg:
    def __init__(self):
        self.sent, self.calls, self.next_tid = [], [], 100

    def call(self, method, files=None, **p):
        self.calls.append((method, p))
        if method == "createForumTopic":
            self.next_tid += 1
            return {"message_thread_id": self.next_tid}
        return True

    def send(self, chat_id, thread, text):
        self.sent.append((thread, text))


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k, v in {"TELEGRAM_BOT_TOKEN": "t", "CHAT_ID": "-100", "ALLOWED_USER_IDS": "7, 8",
                 "PROJECTS_ROOT": str(tmp_path / "proj"), "STATE_PATH": str(tmp_path / "state.json")}.items():
        monkeypatch.setenv(k, v)
    cfg = b.Config()
    calls = []

    def runner(cfg, topic, prompt, register):
        calls.append((topic["dir"], prompt))
        return {"text": f"done: {prompt}", "session_id": "11111111-2222-3333-4444-555555555555", "cost": 0.01, "secs": 2, "error": False}

    tg = FakeTg()
    br = b.Bridge(cfg, tg, b.State(cfg.state_path), runner=runner)
    return br, tg, calls, tmp_path


def msg(text, user=7, chat=-100, thread=None):
    m = {"from": {"id": user}, "chat": {"id": chat}, "text": text}
    if thread is not None:
        m.update(message_thread_id=thread, is_topic_message=True)
    return {"update_id": 1, "message": m}


def wait_idle(br):
    import time
    for _ in range(200):
        if not br.busy:
            return
        time.sleep(0.01)


def test_ignores_strangers(env):
    br, tg, calls, _ = env
    br.handle(msg("/new x", user=999))
    br.handle(msg("/new x", chat=-5))
    assert tg.sent == [] and tg.calls == []


def test_new_project_creates_topic_and_dir(env):
    br, tg, calls, tmp = env
    br.handle(msg("/new my app"))  # name is first word, rest is path
    br.handle(msg("/new Shop!@#"))
    assert (tmp / "proj" / "Shop").is_dir()
    state = json.loads((tmp / "state.json").read_text())["topics"]
    assert [t["name"] for t in state.values()] == ["my", "Shop"]


def test_message_runs_claude_and_resumes(env):
    br, tg, calls, tmp = env
    br.handle(msg("/new api"))
    tid = tg.next_tid
    br.handle(msg("add tests", thread=tid))
    wait_idle(br)
    assert calls[0] == (str((tmp / "proj" / "api").resolve()), "add tests")
    assert br.state.topics[str(tid)]["session_id"].startswith("1111")
    assert any("done: add tests" in t and "$0.010" in t for _, t in tg.sent)


def test_unmapped_topic_and_mode(env):
    br, tg, _, _ = env
    br.handle(msg("hello", thread=555))
    assert "bağlı deyil" in tg.sent[-1][1]
    br.handle(msg("/new x"))
    br.handle(msg("/mode bypassPermissions", thread=tg.next_tid))
    assert "Rejimlər" in tg.sent[-1][1]
    br.handle(msg("/mode plan", thread=tg.next_tid))
    assert br.state.topics[str(tg.next_tid)]["mode"] == "plan"


def test_sync_creates_topics_for_existing_dirs(env):
    br, tg, _, tmp = env
    (tmp / "proj" / "a").mkdir(parents=True)
    (tmp / "proj" / "b").mkdir()
    (tmp / "proj" / ".hidden").mkdir()
    br.handle(msg("/sync"))
    assert sorted(t["name"] for t in br.state.topics.values()) == ["a", "b"]
    br.handle(msg("/sync"))
    assert "Yeni qovluq yoxdur" in tg.sent[-1][1]


def test_prompt_never_in_argv(env, monkeypatch):
    br, *_ = env
    cmd = b.build_cmd(br.cfg, "acceptEdits", "11111111-2222-3333-4444-555555555555")
    assert cmd[1:] == ["-p", "--output-format", "json", "--permission-mode", "acceptEdits", "--resume", "11111111-2222-3333-4444-555555555555"]
    assert "--resume" not in b.build_cmd(br.cfg, "plan", "x & del *")


def test_parse_result_and_chunks():
    ok = b.parse_result(json.dumps({"type": "result", "result": "hi", "session_id": "s", "total_cost_usd": 0.5, "duration_ms": 3000, "is_error": False}))
    assert ok["text"] == "hi" and ok["cost"] == 0.5 and ok["secs"] == 3
    bad = b.parse_result("", "Error: not logged in")
    assert bad["error"] and "not logged in" in bad["text"]
    parts = b.chunks("line\n" * 2000, 4000)
    assert all(len(p) <= 4000 for p in parts) and "".join(parts).count("line") == 2000


def test_unsafe_tools_rejected(monkeypatch):
    for k, v in {"TELEGRAM_BOT_TOKEN": "t", "CHAT_ID": "1", "ALLOWED_USER_IDS": "1", "ALLOWED_TOOLS": "Bash(git *) & calc"}.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(SystemExit):
        b.Config()


@pytest.mark.skipif(os.name == "nt", reason="posix fake binary")
def test_real_subprocess_prompt_via_stdin(env, tmp_path, monkeypatch):
    br, *_ = env
    fake = tmp_path / "fakeclaude"
    fake.write_text("#!/usr/bin/env python3\nimport sys,json\nargs=sys.argv[1:]\nprompt=sys.stdin.read()\n"
                    "print(json.dumps({'result': 'got:'+prompt+'|args:'+' '.join(args), 'session_id':'s1','total_cost_usd':0,'duration_ms':1,'is_error':False}))\n")
    fake.chmod(0o755)
    br.cfg.claude_bin = str(fake)
    d = tmp_path / "w"
    d.mkdir()
    res = b.run_claude(br.cfg, {"dir": str(d), "mode": "plan", "session_id": None}, "x; rm -rf / & calc", lambda p: None)
    assert res["text"].startswith("got:x; rm -rf / & calc|args:-p --output-format json --permission-mode plan")
