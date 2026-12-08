#!/usr/bin/env bash
# lp-cleanup.mutate.sh - mutation check for tests/test_lp_cleanup.py (W-29). Each mutant breaks one
# decision of lp-cleanup.py; the tests must go red on every one. Not a *.test.sh: run by hand.
#   bash .github/scripts/lp-cleanup.mutate.sh      # exit 0 iff every mutant is killed
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT
bad=0
mutate() { # name, perl substitution applied to a copy of lp-cleanup.py
  case "$1" in "${ONLY:-}"*) ;; *) return ;; esac
  cp "$HERE/lp-cleanup.py" "$M/lp-cleanup.py"
  perl -0pi -e "$2" "$M/lp-cleanup.py"
  if cmp -s "$HERE/lp-cleanup.py" "$M/lp-cleanup.py"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if (cd "$ROOT" && LP_CLEANUP="$M/lp-cleanup.py" PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_lp_cleanup.py') > "$M/out" 2>&1; then
    echo "SURVIVED    - $1"; bad=1
  else
    echo "killed      - $1 ($(grep -cE '^(FAIL|ERROR):' "$M/out") tests red)"
  fi
}
mutate "H1 drop the owner check"          's/    if owner != me:   # H1/    if False:   # H1/'
mutate "H2 drop the project check"        's/    if project != f"\{me\}-craft-remote-build":   # H2/    if False:   # H2/'
mutate "H3 name pattern only a prefix"    's/-\[0-9a-f\]\{\{32\}\}\$"\)   # H3/-")   # H3/'
mutate "H4 drop the build-state check"    's/        if b\.buildstate not in FINAL:   # H4/        if False:   # H4/'
mutate "H5 repository before recipe"      's/for obj in \(recipe, repo\):   # H5/for obj in (repo, recipe):   # H5/'
mutate "H8 print the exception text"      's/^    return f"error http \{st\}"[^\n]*   # H8$/    return f"error {exc}"   # H8/m'
mutate "H12 project from project_link"    's/    if link_parts\(recipe\.self_link, "snap"\) != \(me, project, name\):   # H12/    if recipe.project_link.rsplit("\/", 1)[-1] != project:   # H12/'
mutate "H6 sweep deletes without --delete" 's/if not delete or not \(recipes or repos\):   # H6/if not (recipes or repos):   # H6/'
mutate "H7 sweep minimum age 0"            's/min_age = datetime\.timedelta\(hours=min_age_hours\)   # H7/min_age = datetime.timedelta(hours=0)   # H7/'
mutate "H9 delete while paging"            's/for r in recipes:   # H9/for r in (x for x in list_recipes() if recipe_ok(x)):   # H9/'
mutate "H10 no deduplication"              's/if e\.self_link in seen or not select\(e\):   # H10/if not select(e):   # H10/'
mutate "H11 a single listing pass"         's/for _ in range\(MAX_PASSES\):   # H11/for _ in range(1):   # H11/'
mutate "H13 no re-check before delete"     's/if not ok\(cur\):   # H13/if False:   # H13/'
mutate "H14 no re-read before delete"      's/cur = not_found\(lp\.load, obj\.self_link\)   # H14/cur = obj   # H14/'
mutate "H15 skip the repository re-read before delete" 's/cur = not_found\(lp\.git_repositories\.getByPath, path=f"~\{o\}\/\{p\}\/\+git\/\{n\}"\)/cur = obj/'
[ "$bad" -eq 0 ] && echo "All mutants killed." || echo "Some mutants SURVIVED or did not apply."
exit "$bad"
