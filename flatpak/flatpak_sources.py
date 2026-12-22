"""Flathub builds offline, so every download is listed with its checksum. This turns uv.lock into
flatpak/python3-deps.json for Linux x86_64 and Python 3.12 (Kokoro and the fast German voice):

    uv run --no-project --with packaging python flatpak/flatpak_sources.py   (also writes python3.12.json)

On NixOS, put SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt in front (uv's Python has no certificates there).

torch comes from the PyTorch CPU index instead of PyPI: the PyPI wheel pulls in ~3 GB of CUDA
libraries that Read4U never uses. Run it again whenever uv.lock changes.

With --rocm it writes python3-deps-rocm.json for the AMD GPU build (Read4U.rocm.yml) instead: the
studio voice (VoxCPM2) and ROCm torch, exactly as locked by the `voxcpm` and `rocm` extras."""
import hashlib
import json
import re
import subprocess
import sys
import tomllib
import urllib.request
from pathlib import Path

from packaging.markers import Marker
from packaging.utils import parse_wheel_filename

ROOT = Path(__file__).resolve().parent.parent
PY, PY_FULL = "312", "3.12.12"
ENV = {"sys_platform": "linux", "platform_system": "Linux", "platform_machine": "x86_64", "os_name": "posix",
       "python_version": "3.12", "python_full_version": PY_FULL, "implementation_name": "cpython",
       "platform_python_implementation": "CPython", "extra": ""}
SKIP = re.compile(r"^(nvidia-|triton$|cuda-)")  # CUDA-only, gone with the CPU torch
TORCH_CPU = "https://download.pytorch.org/whl/cpu/{name}/"


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "flatpak-sources"})) as r:
        return r.read()


def fits(filename: str) -> bool:
    _, _, _, tags = parse_wheel_filename(urllib.request.unquote(filename))  # "%2B" in local versions (+rocm)

    def py_ok(t):  # abi3 wheels built for an older CPython run on 3.12 too
        if t.abi == "abi3":
            return t.interpreter.startswith("cp3") and int(t.interpreter[3:]) <= int(PY[1:])
        return t.interpreter in (f"cp{PY}", "py3", "py312") and t.abi in (f"cp{PY}", "none")
    return any(py_ok(t)
               and (t.platform == "any" or re.fullmatch(r"(many|)linux(_\d+_\d+|1|2010|2014)?_x86_64", t.platform))
               for t in tags)


def file_source(url: str, sha256: str) -> dict:
    name = urllib.request.unquote(url.split("/")[-1].split("#")[0])
    return {"type": "file", "url": url, "sha256": sha256, "dest-filename": name}


ROCM = "--rocm" in sys.argv
EXTRAS = ["--extra", "pocket", *(["--extra", "voxcpm", "--extra", "rocm"] if ROCM else [])]


def pinned() -> list[tuple[str, str]]:
    out = subprocess.run(["uv", "export", "--frozen", "--no-dev", "--no-hashes", "--no-emit-project",
                          "--format", "requirements-txt", *EXTRAS], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    pins = []
    for line in out.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        req, _, marker = line.partition(";")
        name, _, version = req.strip().partition("==")
        if (not marker.strip() or Marker(marker.strip()).evaluate(ENV)) and not SKIP.match(name.lower()):
            pins.append((name.lower(), version.strip()))
    return pins


def main():
    lock = {(p["name"], p["version"]): p for p in tomllib.loads((ROOT / "uv.lock").read_text())["package"]
            if "version" in p}
    sources, names, sdists = [], [], []
    for name, version in pinned():
        names.append(name)
        if name in ("torch", "torchaudio") and not ROCM:
            index = fetch(TORCH_CPU.format(name=name)).decode()
            hit = re.search(rf'href="([^"]*{name}-{re.escape(version)}%2Bcpu-cp{PY}-cp{PY}-manylinux[^"]*x86_64\.whl)#sha256=(\w+)"', index)
            if not hit:
                raise SystemExit(f"no CPU wheel for {name} {version} on the PyTorch index")
            url = hit.group(1) if hit.group(1).startswith("http") else "https://download.pytorch.org" + hit.group(1)
            sources.append(file_source(url, hit.group(2)))
            continue
        pkg = lock[(name, version)]
        wheel = next((w for w in pkg.get("wheels", []) if fits(w["url"].split("/")[-1])), None)
        if wheel:
            sources.append(file_source(wheel["url"], wheel["hash"].removeprefix("sha256:")))
        else:
            sdists.append(name)
            sources.append(file_source(pkg["sdist"]["url"], pkg["sdist"]["hash"].removeprefix("sha256:")))
    if "spacy" in names:  # misaki (Kokoro's English) would pip-install this model at first run, which /app forbids
        ver = dict(pinned())["spacy"].rsplit(".", 1)[0] + ".0"
        url = f"https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-{ver}/en_core_web_sm-{ver}-py3-none-any.whl"
        sources.append(file_source(url, hashlib.sha256(fetch(url)).hexdigest()))
        names.append("en-core-web-sm")
    if sdists:  # built from source while installing, so pip needs these offline too
        for tool in ("setuptools", "wheel", "hatchling", "pathspec", "pluggy", "trove-classifiers", "packaging"):
            info = json.loads(fetch(f"https://pypi.org/pypi/{tool}/json"))
            w = next(f for f in info["urls"] if f["packagetype"] == "bdist_wheel")
            if tool not in names:
                sources.append(file_source(w["url"], w["digests"]["sha256"]))
    module = {
        "name": "python3-deps",
        "buildsystem": "simple",
        # sdists build in pip's isolated env from the same offline wheels (setuptools, hatchling...)
        "build-commands": ["pip3.12 install --no-index --no-deps --find-links=\"file://${PWD}\" --prefix=/app "
                           + " ".join(names)],
        "sources": sources,
    }
    # Python 3.12 itself: kokoro needs <3.13 and the current runtime ships a newer Python
    py_url = f"https://www.python.org/ftp/python/{PY_FULL}/Python-{PY_FULL}.tar.xz"
    python = {"name": "python3.12", "config-opts": ["--enable-shared", "--with-ensurepip=install"],
              "cleanup": ["/share/man", "/lib/python3.12/test"],
              "sources": [{"type": "archive", "url": py_url, "sha256": hashlib.sha256(fetch(py_url)).hexdigest()}]}
    (ROOT / "flatpak" / "python3.12.json").write_text(json.dumps(python, indent=2) + "\n")
    out = "python3-deps-rocm.json" if ROCM else "python3-deps.json"
    (ROOT / "flatpak" / out).write_text(json.dumps(module, indent=2) + "\n")
    print(f"{len(names)} packages ({len(sdists)} from source: {', '.join(sdists) or 'none'}) -> flatpak/{out}")


if __name__ == "__main__":
    sys.exit(main())
