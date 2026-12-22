import json
import os
import subprocess
import sys
import time

import pytest

from read4u import daemon
from read4u.cli import request
from read4u.textprep import sentences


def test_sentences_split_and_clean():
    text = "Hello there. This is \x1b[1mbold\x1b[0m text!\nSecond para, e.g. this one.\n\nAnd a hyphen-\nated word."
    assert sentences(text) == [
        "Hello there.", "This is bold text!",
        "Second para, for example this one.", "And a hyphenated word.",
    ]


def test_long_sentence_is_cut_at_commas():
    parts = sentences(", ".join(["word " * 20] * 10))
    assert len(parts) > 1 and all(len(p) <= 400 for p in parts)


def test_markdown_marks_dropped():
    assert sentences("# Title\n\n**Bold** and `code`.") == ["Title", "Bold and code."]


@pytest.fixture
def running_daemon(tmp_path, monkeypatch):
    env = {**os.environ, "XDG_STATE_HOME": str(tmp_path), "READ4U_ENGINE": "silent", "READ4U_NO_AUDIO": "1"}
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    proc = subprocess.Popen([sys.executable, "-m", "read4u.daemon"], env=env)
    for _ in range(50):
        if daemon.state_file().exists():
            break
        time.sleep(0.1)
    yield
    request("quit")
    proc.wait(timeout=5)


def test_daemon_say_status_stop(running_daemon):
    assert oct(daemon.state_file().stat().st_mode & 0o777) == "0o600"
    assert request("say", text="One two three four five. " * 20)["sentences"] == 20
    time.sleep(0.3)
    st = request("status")
    assert st["speaking"] and st["current"].startswith("One two")
    request("stop")
    time.sleep(0.3)
    assert request("status")["speaking"] is False


def test_daemon_rejects_bad_token(running_daemon):
    import socket
    port = json.loads(daemon.state_file().read_text())["port"]
    with socket.create_connection(("127.0.0.1", port)) as s:
        s.sendall(b'{"cmd": "say", "text": "hi", "token": "nope"}\n')
        assert json.loads(s.makefile().readline())["error"] == "bad token"


def test_synth_raw_outputs_pcm():
    env = {**os.environ, "READ4U_ENGINE": "silent"}
    run = lambda *a, **kw: subprocess.run([sys.executable, "-m", "read4u.cli", "synth", *a], env=env,
                                          capture_output=True, **kw)
    assert run("--info").stdout.strip() == b"24000"
    out = run("--raw", input=b"two words\none\n").stdout
    assert len(out) == 3 * 720 * 2  # 3 words x 30 ms at 24 kHz x 2 bytes
