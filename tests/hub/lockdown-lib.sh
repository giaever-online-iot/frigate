fail=0
check()  { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
has()    { grep -qE -- "$2" "$3"; check "$1" 0 $?; }
hasnt()  { grep -qE -- "$2" "$3"; check "$1" 1 $?; }
before() { local a b; a=$(grep -nE -- "$3" "$2" | head -1 | cut -d: -f1); b=$(grep -nE -- "$4" "$2" | head -1 | cut -d: -f1)
           if [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ]; then check "$1" ok ok; else check "$1" "A<B" "A=${a:-none} B=${b:-none}"; fi; }
lint()   { sh -n "$1"; check "sh -n $1" 0 $?
           if command -v shellcheck >/dev/null; then shellcheck --severity=warning -s sh "$1"; check "shellcheck $1" 0 $?; fi; }
proc()   { mkdir -p "$1/$2"; printf '%s (%s) S %s 0 0 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 %s 0 0\n' "$2" "$4" "$3" "$5" > "$1/$2/stat"; }  # ROOT PID PPID COMM START
live_ok() { # NAME RULEFILE CHAIN: if INPUT jumps to CHAIN, CHAIN never drops before it accepts tcp/22 (Tasks 3 and 4).
  # A live chain with no final DROP yet (a rebuild cut short) only falls through to INPUT: fail-open, SSH reachable, fine.
  grep -qx -- "-A INPUT -j $3" "$2" || return 0
  local v; v=$(awk -v c="$3" '$1=="-A" && $2==c && /--dport 22 -j ACCEPT$/{s=1} $0=="-A " c " -j DROP"{print (s ? "ok" : "DROP-WITHOUT-SSH"); exit}' "$2")
  check "$1: live jump to $3 in ${2##*/} never drops before SSH" ok "${v:-ok}"; }
