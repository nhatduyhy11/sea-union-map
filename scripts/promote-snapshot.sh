#!/usr/bin/env bash
# Đưa snapshot của 1 server trong ngày thành dữ liệu live:
#   src/data/snapshots/<YYMMDD>/<server>.json  --move-->  src/data/sea-live.json   (overwrite)
#   src/data/sea-live.json                     --copy-->  public/sea-live-dev.json (overwrite)
# Usage: bash scripts/promote-snapshot.sh [server=517] [day=YYMMDD hôm nay] [--dry-run]
# uv run python scripts/fullcrawl.py ./.yolo.env.json  --headless --timeout-min 10 --only "acc514@7.com"
set -euo pipefail

dry_run=0
pos=()
for a in "$@"; do
  if [[ "$a" == "--dry-run" ]]; then dry_run=1; else pos+=("$a"); fi
done
server="${pos[0]:-517}"
day="${pos[1]:-$(date +%y%m%d)}"

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
src="src/data/snapshots/$day/$server.json"
live="src/data/sea-live.json"
dev="public/sea-live-dev.json"

if [[ ! -f "$src" ]]; then
  echo "Không thấy $src" >&2
  exit 1
fi

prefix=""
(( dry_run )) && prefix="[dry-run] "
echo "${prefix}move $src -> $live"
echo "${prefix}copy $live -> $dev"
(( dry_run )) && exit 0

mv -f "$src" "$live"
cp -f "$live" "$dev"
echo "Done."
