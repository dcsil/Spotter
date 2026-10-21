#!/usr/bin/env bash
# Run define_polygon.py for each clip in data/footage/ (interactive, one after another).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
FOOTAGE="${ROOT}/data/footage"
DEFINE="${ROOT}/eval/tools/define_polygon.py"
AT="${AT:-0}"

if [[ ! -d "$FOOTAGE" ]]; then
  echo "Missing ${FOOTAGE}. Fetch or copy clips first (see eval/footage/README.md)." >&2
  exit 1
fi

# Build list first — never read clip paths from stdin inside the loop (read -p / python would eat them).
CLIPS=()
while IFS= read -r line; do
  CLIPS+=("$line")
done < <(find "$FOOTAGE" -maxdepth 1 -name '*.mp4' -print | sort)

if [[ ${#CLIPS[@]} -eq 0 ]]; then
  echo "No .mp4 files in ${FOOTAGE}" >&2
  exit 1
fi

echo "Will open ${#CLIPS[@]} clip(s). Reference frame: AT=${AT}s"
echo "Press Enter to start each clip; use s to save or q to skip saving that clip."
echo

for video in "${CLIPS[@]}"; do
  name="$(basename "$video")"
  stem="${name%.mp4}"
  out="${ROOT}/worker/zones/${stem}.json"
  echo "────────────────────────────────────────"
  echo "Next: ${name}"
  echo "Output: worker/zones/${stem}.json"
  read -r -p "Press Enter to open (or Ctrl-C to stop)… " _ </dev/tty
  # Tty stdin for OpenCV / zone id prompts — not the shell's stdin (clip list).
  python3 "$DEFINE" "$video" --at "$AT" --out "$out" </dev/tty
done

echo "Done."
