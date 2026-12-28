#!/bin/sh
# Installs a package on a clean distro (as root in a container) and uses it: /src is this repository
set -eu
package=/src/dist/$1
shift
case $package in
  *.deb) export DEBIAN_FRONTEND=noninteractive
    apt-get update -q
    apt-get install -qy "$package" python3 ;;
  *.rpm) dnf install -qy "$package" python3 ;;
  *.zst) pacman -Syu --noconfirm --needed python
    pacman -U --noconfirm "$package" ;;
esac
cd /  # the installed code, not /src
for program in wl-paste xclip grim ffmpeg bsdtar notify-send; do command -v $program; done
for lang in eng deu spa fra ita por hin jpn chi_sim; do tesseract --list-langs | grep -qx $lang; done
r4u info > /dev/null
exec python3 /src/tests/try_installed.py "$@" r4u
