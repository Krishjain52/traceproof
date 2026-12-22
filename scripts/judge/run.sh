#!/bin/bash
# Judge one packet in a separate process with no tools, no project files and an empty folder.
# Usage: run.sh PACKET OUTPUT
set -eu
unset ANTHROPIC_API_KEY
HERE="$(cd "$(dirname "$0")" && pwd)"
PACKET="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
mkdir -p "$(dirname "$2")"
OUT="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"
[ -s "$OUT" ] && exit 0
cd "$(mktemp -d)"
claude -p --safe-mode --tools "" --strict-mcp-config --disable-slash-commands \
  --no-session-persistence --system-prompt-file "$HERE/prompt.txt" \
  --output-format json --json-schema "$(cat "$HERE/schema.json")" < "$PACKET" > "$OUT.tmp"
mv "$OUT.tmp" "$OUT"
