#!/usr/bin/env bash
# Download eval clips into data/footage/ (gitignored). Never commit *.mp4.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="${ROOT}/data/footage"
MANIFEST="${ROOT}/eval/footage/clips_manifest.csv"

mkdir -p "$OUT"

if [[ -f "${ROOT}/.env" ]]; then
  # shellcheck disable=SC1091
  source "${ROOT}/.env"
fi

fetch_pexels() {
  local video_id="$1"
  local dest_name="$2"
  if [[ -z "${PEXELS_API_KEY:-}" ]]; then
    echo "PEXELS_API_KEY is not set. Add it to .env (free key: https://www.pexels.com/api/)." >&2
    return 1
  fi
  local dest="${OUT}/${dest_name}"
  if [[ -f "$dest" ]]; then
    echo "skip (exists): $dest_name"
    return 0
  fi
  echo "fetching Pexels video ${video_id} -> ${dest_name}"
  local json
  json="$(curl -fsSL -H "Authorization: ${PEXELS_API_KEY}" \
    "https://api.pexels.com/videos/videos/${video_id}")"
  local url
  url="$(python3 -c "
import json, sys
data = json.load(sys.stdin)
files = data.get('video_files') or []
# Prefer HD portrait/landscape mp4
files = sorted(files, key=lambda f: (-(f.get('height') or 0), f.get('width') or 0))
print(files[0]['link'] if files else '')
" <<<"$json")"
  if [[ -z "$url" ]]; then
    echo "No download URL for Pexels video ${video_id}" >&2
    return 1
  fi
  curl -fsSL -o "$dest" "$url"
}

echo "Eval clips -> ${OUT}"
echo "See eval/footage/README.md for Okutama-Action excerpts (not redistributable in-repo)."

fetch_pexels 36673526 "pexels-36673526-crosswalk.mp4"
fetch_pexels 37695137 "pexels-37695137-courtyard.mp4"

echo "Done. Okutama clips must be copied manually (see README)."
