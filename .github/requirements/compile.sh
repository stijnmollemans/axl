#!/bin/sh
# Rebuilds the pinned requirement files that the workflows install with
# `pip install --require-hashes`. Needs uv (https://docs.astral.sh/uv/).
# The files hold every platform's packages, so one file serves Linux, macOS and Windows.
set -eu
cd "$(dirname "$0")"
# test and mcp run on every Python the tests cover (3.10 and up); the others run on 3.13 only.
compile() {
  version=$1; name=$2; shift 2
  uv pip compile --universal --generate-hashes --python-version "$version" --no-header -q \
    "src/$name.in" -o "$name.txt" "$@"
}
compile 3.10 test "$@"
compile 3.10 mcp "$@"
compile 3.13 security "$@"
compile 3.13 emulators "$@"
compile 3.13 a2a "$@"
compile 3.13 app "$@"
compile 3.13 models "$@"
compile 3.13 publish "$@"
