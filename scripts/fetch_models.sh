#!/usr/bin/env bash
# Download the fine-tuned model weights into data/dronecrowd/ (gitignored). Never commit *.pt.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${ROOT}/data/dronecrowd"
mkdir -p "$OUT"

# sha256 of each published weight, from the release notes.
fetch() {
  local name="$1" sha="$2"
  local dest="${OUT}/${name}"
  if [[ -f "$dest" ]] && echo "$sha  $dest" | shasum -a 256 -c --status 2>/dev/null; then
    echo "skip (exists, checksum ok): $name"
    return 0
  fi
  echo "fetching $name"
  curl -fsSL -o "$dest" "https://github.com/dcsil/Spotter/releases/download/models-v1/${name}"
  if ! echo "$sha  $dest" | shasum -a 256 -c --status; then
    echo "CHECKSUM MISMATCH for $name — delete the file and retry" >&2
    return 1
  fi
  echo "ok: $dest"
}

fetch topdown-overnight.pt 05a5bc189803078c9ca09326a7251708479027a67cc9b2069f31fb9d17242e1e

echo "Done. Point the worker at the weights with MODEL_PATH=../data/dronecrowd/topdown-overnight.pt IMGSZ=1920 (see ml-workers/README.md)."
