#!/usr/bin/env bash
# Runs the officers' language model on this machine, for scripts/play.py.
#   scripts/serve_officers.sh [model.gguf] [port]
# Only listens on localhost. Six threads: on a 22-thread laptop, more made it slower.
set -euo pipefail
home="${OPENFIELD_HOME:-$HOME/.local/share/openfield}"
model="${1:-$home/models/Qwen3.5-2B-Q4_K_M.gguf}"
server="$(command -v llama-server || find "$home" -name llama-server -type f | head -1)"
[ -n "$server" ] || { echo "llama-server not found; see docs/command.md" >&2; exit 1; }
[ -f "$model" ] || { echo "no model at $model; see docs/command.md" >&2; exit 1; }
exec "$server" --model "$model" --host 127.0.0.1 --port "${2:-8080}" \
  --parallel 3 --ctx-size 6144 --threads "${OPENFIELD_THREADS:-6}"
