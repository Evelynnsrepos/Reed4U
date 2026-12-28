"""Parts that are too big to come with Read4U (voice cloning, Japanese, Chinese), added by a button in the window.

The start script of the Nix, .deb, .rpm and Arch packages (shell/start.sh, it sets READ4U_RUN to itself) installs what
READ4U_EXTRA and the file `extras` name. Elsewhere uv adds the packages to this Python environment, and in the Flatpak
pip puts them next to its settings (see the manifest)."""
import os
import shutil
import subprocess
import sys
import threading
import tomllib
from importlib import metadata
from pathlib import Path

GB = 1 << 30
FLATPAK = Path("/.flatpak-info").exists()


def chosen() -> Path:
    """The extras picked in the window, for shell/start.sh. One list for all apps: they share the environment."""
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "read4u" / "extras"


def _amd() -> bool:
    """An AMD graphics card with room for VoxCPM2 (it takes 5.6 GB)."""
    for f in Path("/sys/class/drm").glob("card*/device/mem_info_vram_total"):
        try:
            if int(f.read_text()) > 7 * GB:
                return True
        except (OSError, ValueError):
            pass
    return False


def _uv() -> str | None:
    """Next to our environment (the Windows installer), or anywhere; menus may not have ~/.local/bin on PATH."""
    places = [str(Path(sys.prefix).parent), os.environ.get("PATH", ""), str(Path.home() / ".local" / "bin")]
    return shutil.which("uv", path=os.pathsep.join(places))


def available() -> dict:
    """{part: (extras, GB)} that can be added here."""
    if not (FLATPAK or os.environ.get("READ4U_RUN") or _uv()):
        return {}
    # shortcut: only shell/start.sh can switch to AMD's torch. Elsewhere cloning uses the torch that is there: the
    # processor in the Flatpak and on Windows. Add torch's CUDA index for them when someone needs it.
    clone = (["voxcpm", "rocm"], 17) if os.environ.get("READ4U_RUN") and _amd() else (["voxcpm"], 5)
    return {"clone": clone, "ja": (["ja"], 1), "zh": (["zh"], 1)}


def _command(extras: list[str]) -> list[str]:
    if os.environ.get("READ4U_RUN"):
        return [os.environ["READ4U_RUN"], "info"]  # any command installs what is missing first
    if FLATPAK:  # the package has no metadata there, so its pyproject.toml comes along
        known = tomllib.loads(Path(__file__).with_name("pyproject.toml").read_text())["project"]["optional-dependencies"]
        # the same index as the Flatpak's own torch, or torchaudio would come for CUDA
        return [sys.executable, "-m", "pip", "install", "--user", "--extra-index-url", "https://download.pytorch.org/whl/cpu",
                *(r for e in extras for r in known[e])]
    wanted = [r.split(";")[0].strip() for r in metadata.requires("read4u") or []
              if any(f"extra == '{e}'" in r.replace('"', "'") for e in extras)]
    return [_uv(), "pip", "install", "--python", sys.executable, *wanted]


class Installer:
    """One part at a time. `done` runs after a success: the program has to start again to see new packages."""
    def __init__(self, done=lambda: None):
        self.done, self.job = done, {}
        self._lock = threading.Lock()

    def progress(self) -> dict:
        if self.job.get("running"):  # uv is silent without a terminal; the disk filling up shows it is moving
            used = (self._free - shutil.disk_usage(Path.home()).free) / GB
            self.job["gb"] = round(min(max(used, 0), self.job["size"]), 1)
        return self.job

    def start(self, req: dict) -> dict:
        with self._lock:
            if self.job.get("running"):
                raise ValueError("Something is being added already.")
            can = available()
            if req.get("part") not in can:
                raise ValueError("This version of Read4U can't add that.")
            extras, size = can[req["part"]]
            self._free = shutil.disk_usage(Path.home()).free
            if self._free < (size + 2) * GB:
                raise ValueError(f"This needs about {size} GB of space. Only {self._free // GB} GB are free on this computer.")
            self.job = {"running": True, "part": req["part"], "size": size, "gb": 0}
        threading.Thread(target=self._run, args=(extras,), daemon=True).start()
        return self.job

    def _run(self, extras: list[str]):
        from .cli import request
        file, before = chosen(), None
        try:
            request("quit")  # it has the old packages loaded
            if os.environ.get("READ4U_RUN"):
                before = file.read_text().split() if file.exists() else []
                self._keep(file, list(dict.fromkeys(before + extras)))  # first, so a hotkey pressed meanwhile agrees
            r = subprocess.run(_command(extras), stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                               env={**os.environ, **({"TMPDIR": os.environ["XDG_CACHE_HOME"]} if FLATPAK else {})},  # its /tmp is memory
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode:
                print(r.stderr, file=sys.stderr)
                raise RuntimeError((r.stderr.strip().splitlines() or ["unknown reason"])[-1][:300])
        except Exception as e:
            if before is not None:
                self._keep(file, before)
            self.job = {"error": f"That did not work. Check the internet connection and try again. ({e})"}
            return
        self.job = {"ready": True}
        self.done()

    @staticmethod
    def _keep(file: Path, extras: list[str]):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(" ".join(extras) + "\n")
