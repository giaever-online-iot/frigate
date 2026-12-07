#!/bin/sh
echo "hub-fw-shield.sh $*" >> "$ST/calls"
case "${1:-}" in
  lift) [ -e "$ST/shield.lift-fails" ] && { echo "hub-fw-shield: v4 jump could NOT be removed: shield still up" >&2; exit 1; } ;;
  status) echo "shield v4: down"; echo "shield v6: down" ;;
esac
exit 0
