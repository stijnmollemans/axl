#!/bin/sh
# Rebuilds the pinned requirement files that the workflows install with
# `pip install --require-hashes`. Needs uv (https://docs.astral.sh/uv/).
# The files hold every platform's packages, so one file serves Linux, macOS and Windows.
set -eu
cd "$(dirname "$0")"
for name in test mcp security emulators a2a; do
  uv pip compile --universal --generate-hashes --python-version 3.10 --no-header -q \
    "src/$name.in" -o "$name.txt" "$@"
done
