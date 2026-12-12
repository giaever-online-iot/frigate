#!/usr/bin/env bash
# Rev 9 e2e: serve-ezviz-audio.test.sh scenarios in the throwaway tree .worktrees/w25-rv9 (38b10ce + rv8-run.diff's
# fakecam/test/constants hunks: W25_CAM2_TS, W25_CAM2_STALL, W25_S2_T, RV8_FIRST_LATE, AUDIO_BITRATE 64000; audio.py
# pristine + proto9.py appended by patch_proto9.py). Args: shape:clock:late:stall:scens  (stall = stall|-)
set -u
cd /home/joachimmgg/Development/giaever-online-iot/frigate/.worktrees/w25-rv9
S=/tmp/claude-1000/-home-joachimmgg-Development-giaever-online-iot-frigate/6db1960f-8009-4540-873b-f1e02a432647/scratchpad/cam2
export PATH=/snap/bin:/usr/bin:/bin W25_S2_T=24
for cfg in "$@"; do
  IFS=: read -r shape clock late stall scens <<< "$cfg"
  sed -i "s/^AUDIO_CLOCK = \"[a-z]*\"/AUDIO_CLOCK = \"$clock\"/" spike/ezviz/ezviz_source/constants.py
  if [ "$late" = 0 ]; then unset RV8_FIRST_LATE; else export RV8_FIRST_LATE=$late; fi
  if [ "$stall" = stall ]; then export W25_CAM2_STALL=1; else unset W25_CAM2_STALL; fi
  if [ "$shape" = cam1 ]; then unset W25_CAM2_TS; else export W25_CAM2_TS=$shape; fi
  for id in ${scens//,/ }; do
    K=$S/keep9/$shape-$clock-$late-$stall-$id; rm -rf "$K"; mkdir -p "$K"
    case $id in S1|S2) only="scen_$id $id none";; *) only="scen_$id";; esac
    echo "=== $cfg $id $(date -u +%T) $(grep -o '^AUDIO_BITRATE = [0-9]*' spike/ezviz/ezviz_source/constants.py) $(grep -o '^AUDIO_CLOCK = "[a-z]*"' spike/ezviz/ezviz_source/constants.py) proto9=$(grep -c PROTO9 spike/ezviz/ezviz_source/audio.py)"
    W25_ONLY="$only" W25_KEEP="$K" timeout 900 bash tests/ezviz/serve-ezviz-audio.test.sh 2>&1 | grep -E '^(ok|FAIL|SKIP|evidence)' | cut -c1-700
    grep -rhoE 'ezviz-source cam1: end.*|proto9-counters.*' "$K" 2>/dev/null | sort -u | tail -4 | cut -c1-400
    for v in "$K/$id"/v*.txt; do [ -f "$v" ] || continue; a=${v/\/v/\/a}; [ -f "$a" ] && echo "clicks $(basename $v): $(python3 -I $S/clicks.py "$v" "$a" | tr '\n' ';')"; done
  done
done
sed -i 's/^AUDIO_CLOCK = "[a-z]*"/AUDIO_CLOCK = "arrival"/' spike/ezviz/ezviz_source/constants.py
