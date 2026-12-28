# shellcheck shell=bash
# How `r4u` starts on Linux, for the Nix package (flake.nix) and the .deb, .rpm and Arch packages (linux/r4u).
# READ4U_SOURCE is the folder with pyproject.toml.
export UV_PROJECT_ENVIRONMENT="${XDG_CACHE_HOME:-$HOME/.cache}/read4u/venv"
# READ4U_EXTRA=voxcpm (or chatterbox, qwen) adds a studio engine, "voxcpm rocm" runs it on an AMD GPU
# the window's buttons (read4u/parts.py) keep their choice in the file `extras` and run this script again
READ4U_RUN="$(realpath "$0")"
READ4U_EXTRA="${READ4U_EXTRA:-} $(cat "${XDG_CONFIG_HOME:-$HOME/.config}/read4u/extras" 2>/dev/null || true)"
READ4U_EXTRA="${READ4U_EXTRA//$'\n'/ }"  # one per line is fine too
export READ4U_RUN READ4U_EXTRA
extras=()
# the fast German voice, unless chatterbox is wanted: they need different numpy versions
case " ${READ4U_EXTRA:-} " in *" chatterbox "*) ;; *) extras+=(--extra pocket) ;; esac
for e in ${READ4U_EXTRA:-}; do extras+=(--extra "$e"); done
how=(--quiet --frozen --no-dev --python 3.12 "${extras[@]}" --project "$READ4U_SOURCE")
# the first start downloads for minutes; from an icon or a key nobody would see that
if [ ! -e "$UV_PROJECT_ENVIRONMENT/bin/r4u" ] && [ ! -t 2 ]; then
  tell() { notify-send -a Read4U -t 20000 "$1" "$2" || true; }
  tell "Read4U is getting ready" "The first start downloads a few GB. This can take several minutes. You will be told when it is done."
  if uv sync "${how[@]}"; then
    tell "Read4U is ready" ""
  else
    tell "Read4U could not get ready" "Check the internet connection, then open Read4U again."
    exit 1
  fi
fi
exec uv run "${how[@]}" r4u "$@"
