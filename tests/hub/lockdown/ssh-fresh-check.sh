#!/bin/sh
# ssh-fresh-check.sh: W-18 "SSH still works" check after every HUB step. Run by the maintainer on the laptop, with
# their own ssh config: it opens a NEW, non-multiplexed connection (an existing master proves nothing).
# Usage: sh tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>    Exit: 0 PASS, 1 FAIL, 2 usage.
set -u
[ $# -eq 1 ] && [ -n "$1" ] || { echo "usage: $0 <HUB_SSH>" >&2; exit 2; }
out=$(timeout 60 "${HUBFW_SSH:-ssh}" -o ControlMaster=no -o ControlPath=none -o ConnectTimeout=10 \
  -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no "$1" 'echo fresh-ssh-ok' 2>/dev/null)
if [ "$out" = fresh-ssh-ok ]; then echo "PASS fresh ssh"; exit 0; fi
echo "FAIL fresh ssh: a new connection did not log in (do NOT go on; if a revert timer is armed, let it run)"; exit 1
