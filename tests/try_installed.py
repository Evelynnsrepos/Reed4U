"""Uses an installed Read4U like a person would, through its window, with real voices but no sound:

    python tests/try_installed.py COMMAND...   e.g. .../pythonw.exe -m read4u.cli, or flatpak run ... APP

The voices are downloaded, and with --clone the cloning part too (5 GB)."""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

URL, TOKEN = "http://127.0.0.1:47831/", "try"


def call(path: str, body: dict | None = None):
    req = urllib.request.Request(URL + path, None if body is None else json.dumps(body).encode(), {"X-Token": TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{path}: {e.read().decode()}") from None


def wait(what: str, check, seconds: int):
    end, last = time.time() + seconds, None
    while time.time() < end:
        try:
            if got := check():
                print("ok:", what, flush=True)
                return got
            last = got
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:  # not up yet, or starting again
            last = e
        time.sleep(1)
    raise SystemExit(f"took too long: {what} ({last!r})")


def saved():
    job = call("api/job")
    if job.get("error"):
        raise SystemExit(f"saving: {job['error']}")
    return job.get("path") and not job["running"] and job


def reads():
    st = call("api/now")
    if st["current"].startswith("error"):
        raise SystemExit(st["current"])
    return st["speaking"] and not st["loading"]


def cloning():
    job = call("api/parts")
    if job.get("error"):
        raise SystemExit(f"cloning: {job['error']}")
    return not job and "voxcpm" in call("api/state")["clone"]


def main():
    clone = "--clone" in sys.argv
    env = {**os.environ, "READ4U_PAGE": f"47831:{TOKEN}", "READ4U_NO_AUDIO": "1"}
    subprocess.Popen([*(a for a in sys.argv[1:] if a != "--clone"), "setup"], env=env)
    state = wait("the window answers", lambda: call("api/state"), 120)
    for voice, text in (("kokoro", "Hello, this is a short test."), ("pocket-de", "Hallo, das ist ein kurzer Test.")):
        call("api/save", {"text": text, "voice": voice})
        print(wait(f"{voice} speaks into a file", saved, 900)["path"])
    call("api/read", {"text": "This is read aloud, one word after the other. " * 5})
    wait("reading works", reads, 600)
    call("api/control", {"cmd": "stop"})
    if clone:
        assert "clone" in state["parts"], state["parts"]
        call("api/parts", {"part": "clone"})
        wait("the cloning part is there and the window came back", cloning, 1500)
        call("api/save", {"text": "Hello again.", "voice": "kokoro"})
        wait("kokoro still speaks", saved, 600)


if __name__ == "__main__":
    main()
