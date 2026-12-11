#!/usr/bin/env bash
# native-disk-guard.sh - the two-level disk guard of the native build (W-35 D6, rev 2 R2).
# Usage: native-disk-guard.sh <path>
#   FLOOR_GB (env, default 8), NEED_GB (env, default 16); 1 GB = 1000000000 bytes.
# Free bytes on <path>'s filesystem (df -B1): below FLOOR_GB -> "::error::" and exit 1 (it cannot fit);
# below NEED_GB -> "::warning::" and exit 0 (build anyway, so the sampler measures the real need);
# otherwise one plain line and exit 0. An unreadable figure is an error.
set -euo pipefail
[ "$#" -eq 1 ] || { echo "::error::disk guard: usage: native-disk-guard.sh <path>"; exit 1; }
path="$1"
floor="${FLOOR_GB:-8}" need="${NEED_GB:-16}"
[[ "$floor" =~ ^[0-9]+$ && "$need" =~ ^[0-9]+$ ]] || { echo "::error::disk guard: FLOOR_GB and NEED_GB must be whole numbers"; exit 1; }
avail="$(df -B1 --output=avail "$path" 2>/dev/null | tail -n 1 | tr -d ' ')" || avail=""
[[ "$avail" =~ ^[0-9]+$ ]] || { echo "::error::disk guard: cannot read the free space of $path"; exit 1; }
gb=1000000000
if [ "$avail" -lt "$((floor * gb))" ]; then
  echo "::error::disk guard: $avail bytes free on $path, below the ${floor} GB floor"; exit 1
elif [ "$avail" -lt "$((need * gb))" ]; then
  echo "::warning::disk guard: $avail bytes free on $path, below ${need} GB; building anyway, the sampler records the minimum"
else
  echo "disk guard: $avail bytes free on $path"
fi
