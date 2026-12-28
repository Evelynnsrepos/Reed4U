#!/bin/sh
# Makes dist/read4u.deb, read4u.rpm and read4u.pkg.tar.zst from the last commit. Needs git, uv and go.
set -eu
cd "$(dirname "$0")/.."
rm -rf dist/linux
mkdir -p dist/linux/bin
git -c tar.umask=022 archive HEAD read4u shell/start.sh shell/rx6000.sh pyproject.toml uv.lock README.md LICENSE | tar -x -C dist/linux
cp "$(command -v uv)" dist/linux/bin/uv
chmod 755 dist/linux/bin/uv
VERSION=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
export VERSION
for kind in deb:deb rpm:rpm archlinux:pkg.tar.zst; do
  go run github.com/goreleaser/nfpm/v2/cmd/nfpm@v2.49.2 package -f linux/nfpm.yaml -p "${kind%%:*}" -t "dist/read4u.${kind#*:}"
done
