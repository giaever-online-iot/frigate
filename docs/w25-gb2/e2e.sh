#!/usr/bin/env bash
# e2e S1 + S2 of serve-ezviz-audio.test.sh on the scratch tree, per (shape, clock, rule). Output: one block per run.
set -u
cd /home/joachimmgg/Development/giaever-online-iot/frigate/.worktrees/w25-cam2
S=/tmp/claude-1000/-home-joachimmgg-Development-giaever-online-iot-frigate/6db1960f-8009-4540-873b-f1e02a432647/scratchpad/cam2
export PATH=/snap/bin:/usr/bin:/bin W25_S2_T=24
for cfg in "$@"; do
  IFS=: read -r shape clock rule stall <<< "$cfg"; if [ "${stall:-}" = stall ]; then export W25_CAM2_STALL=1; else unset W25_CAM2_STALL; fi
  git checkout -q -- spike/ezviz/ezviz_source/audio.py spike/ezviz/ezviz_source/constants.py
  sed -i "s/^AUDIO_CLOCK = \"[a-z]*\"/AUDIO_CLOCK = \"$clock\"/" spike/ezviz/ezviz_source/constants.py
  [ "$rule" = proto ] && python3 "$S/patch_proto.py"
  for sc in "scen_S1 S1 none" "scen_S2 S2 none"; do
    K=$S/keep/$shape-$clock-$rule-${stall:-nostall}-${sc#scen_}; K=${K// /_}; rm -rf "$K"; mkdir -p "$K"
    echo "=== $cfg $sc"
    if [ "$shape" = cam1 ]; then unset W25_CAM2_TS; else export W25_CAM2_TS=$shape; fi
    W25_ONLY="$sc" W25_KEEP="$K" timeout 600 bash tests/ezviz/serve-ezviz-audio.test.sh 2>&1 | grep -E '^(ok|FAIL|SKIP|evidence|info - AUDIO)' | cut -c1-900
    id=$(echo "$sc" | awk '{print $2}')
    grep -ho 'ezviz-source cam1: end.*' "$K/$id/g.log" 2>/dev/null | tail -2 | cut -c1-400
  done
done
git checkout -q -- spike/ezviz/ezviz_source/audio.py spike/ezviz/ezviz_source/constants.py
