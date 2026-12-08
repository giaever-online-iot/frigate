#!/usr/bin/env python3
"""lp-cleanup.py - delete snapcraft remote-build leftovers on Launchpad (W-29 D14-D19).

Run it with snapcraft's own Python, which has launchpadlib:
  "$SNAPCRAFT_PYTHON" -I lp-cleanup.py attempt --path ~<o>/<o>-craft-remote-build/+git/snapcraft-<snap>-<32 hex> \\
      --snap-name <snap> --credentials <file> --cache-dir <dir>
  "$SNAPCRAFT_PYTHON" -I lp-cleanup.py sweep --snap-name <snap> --min-age-hours 24 \\
      --credentials <file> --cache-dir <dir> [--delete]
It identifies the objects as snapcraft does: the recipe by snaps.getByName(owner=me, name), the
repository by git_repositories.getByPath(full path). It deletes the recipe first, as snapcraft's
cleanup() does. It prints only fixed lines: never a URL, an owner name, a repr, a request or a
body (D19). attempt prints one of: deleted | gone | busy <state> | refused <owner|project|name|link>
| error http <nnn> | error <ExceptionClass>. Exit 0, or 3 ("nolib") without launchpadlib.
"""
import argparse
import datetime
import re
import sys

FINAL = frozenset({"Successfully built", "Failed to build", "Failed to upload", "Chroot problem",
                   "Build for superseded Source", "Cancelled build"})   # craft-application BuildState.is_stopped
SEG = r"[A-Za-z0-9.+_-]+"
PATH_RE = re.compile(rf"^~({SEG})/({SEG})/\+git/({SEG})$")
LINK_RE = re.compile(rf"/~({SEG})/({SEG})/\+(snap|git)/({SEG})$")


def name_re(snap):
    return re.compile(rf"^snapcraft-{re.escape(snap)}-[0-9a-f]{{32}}$")   # H3


def link_parts(link, kind):
    m = LINK_RE.search(link or "")
    return (m.group(1), m.group(2), m.group(4)) if m and m.group(3) == kind else None


def status_of(exc):
    return getattr(getattr(exc, "response", None), "status", None)


def error_line(exc):
    st = status_of(exc)
    return f"error http {st}" if isinstance(st, int) else f"error {type(exc).__name__}"   # H8


def not_found(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except Exception as e:
        if status_of(e) == 404:
            return None
        raise


def busy_state(recipe):
    for b in recipe.builds:
        if b.buildstate not in FINAL:   # H4
            return b.buildstate
    return None


def identity_refusal(me, owner, project, name, snap):
    if owner != me:   # H1
        return "owner"
    if project != f"{me}-craft-remote-build":   # H2
        return "project"
    if not name_re(snap).match(name):
        return "name"
    return None


def recipe_refusal(recipe, me, project, name):
    # A recipe has no project_link: its project is read from its self_link and cross-checked
    # with its git_repository_link (spec D15, R2).
    if link_parts(recipe.self_link, "snap") != (me, project, name):   # H12
        return "project"
    if link_parts(recipe.git_repository_link, "git") != (me, project, name):
        return "link"
    return None


def attempt(lp, path, snap):
    m = PATH_RE.match(path)
    if not m:
        return "refused name"
    owner, project, name = m.groups()
    try:
        me = lp.me.name   # a network call on the real API: inside the try (D19)
        why = identity_refusal(me, owner, project, name, snap)
        if why:
            return f"refused {why}"
        recipe = not_found(lp.snaps.getByName, owner=lp.me, name=name)
        repo = not_found(lp.git_repositories.getByPath, path=path)
        if recipe is None and repo is None:
            return "gone"
        if recipe is not None:
            why = recipe_refusal(recipe, me, project, name)
            if why:
                return f"refused {why}"
            if repo is not None and recipe.git_repository_link != repo.self_link:
                return "refused link"
            state = busy_state(recipe)
            if state:
                return f"busy {state}"
        deleted = 0
        for obj in (recipe, repo):   # H5 the recipe first: it refers to the repository
            if obj is not None:
                not_found(obj.lp_delete)   # a 404 here: someone deleted it meanwhile
                deleted += 1
        return "deleted" if deleted else "gone"
    except Exception as e:
        return error_line(e)


MAX_PASSES = 5
MAX_ROUNDS = 5


def listing_pass(listing):
    return list(listing())   # every page of a pass is read before anything is deleted (D18 R1)


def collect(listing, select):
    """The union of up to MAX_PASSES full listing passes, deduplicated by self_link. It stops
    after a pass that adds nothing: Launchpad's paged listings repeat entries and can miss one."""
    seen, found = set(), []
    for _ in range(MAX_PASSES):   # H11
        new = 0
        for e in listing_pass(listing):
            if e.self_link in seen or not select(e):   # H10
                continue
            seen.add(e.self_link)
            found.append(e)
            new += 1
        if new == 0:
            break
    return found


def fmt_date(d):
    return d.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def delete_one(lp, obj, kind, ok, out):
    """Re-read obj just before its delete, re-check it with ok, delete it; one fixed line."""
    try:
        if kind == "recipe":
            cur = not_found(lp.load, obj.self_link)   # H14
        else:
            o, p, n = link_parts(obj.self_link, "git")
            cur = not_found(lp.git_repositories.getByPath, path=f"~{o}/{p}/+git/{n}")
        if cur is None:
            out(f"gone {kind} {obj.name}")
            return True
        if not ok(cur):   # H13
            out(f"::warning::skipped {kind} {obj.name}: it changed since it was listed")
            return False
        cur.lp_delete()
        out(f"deleted {kind} {obj.name}")
        return True
    except Exception as e:
        out(f"::warning::{kind} {obj.name}: {error_line(e)}")
        return False


def sweep(lp, snap, min_age_hours, delete, now, out):
    me = lp.me.name
    project = f"{me}-craft-remote-build"
    rx = name_re(snap)
    min_age = datetime.timedelta(hours=min_age_hours)   # H7

    def old(e):
        return now - e.date_created > min_age

    def recipe_ok(r):
        return (bool(rx.match(r.name)) and old(r) and recipe_refusal(r, me, project, r.name) is None
                and busy_state(r) is None)

    def repo_ok(g):
        return bool(rx.match(g.name)) and old(g) and link_parts(g.self_link, "git") == (me, project, g.name)

    def judged(ok, kind):
        # One object that cannot be read warns and is left alone; the sweep goes on (D18, D19).
        def check(e):
            try:
                return ok(e)
            except Exception as x:
                if rx.match(e.name):
                    out(f"::warning::{kind} {e.name}: {error_line(x)}")
                return False
        return check

    def list_recipes():
        return lp.snaps.findByOwner(owner=lp.me)

    def list_repos():
        return lp.git_repositories.getRepositories(target=lp.projects[project])

    def plan():
        everything = collect(list_recipes, lambda r: True)
        check = judged(recipe_ok, "recipe")
        recipes = [r for r in everything if check(r)]
        planned = {r.self_link for r in recipes}
        kept = {r.git_repository_link for r in everything if r.self_link not in planned}
        return recipes, [g for g in collect(list_repos, judged(repo_ok, "repository")) if g.self_link not in kept]

    for rnd in range(1, MAX_ROUNDS + 1):
        recipes, repos = plan()
        if rnd == 1:
            for r in recipes:
                try:
                    states = ",".join(sorted({b.buildstate for b in r.builds})) or "none"
                except Exception as x:
                    out(f"::warning::recipe {r.name}: {error_line(x)}")
                    continue
                out(f"candidate recipe {r.name} created {fmt_date(r.date_created)} builds {states}")
            for g in repos:
                out(f"candidate repository {g.name} created {fmt_date(g.date_created)}")
            out(f"totals: {len(recipes)} recipes, {len(repos)} repositories "
                f"({'deleting' if delete else 'dry run, nothing deleted'})")
        elif recipes or repos:
            out(f"still present: {len(recipes)} recipes, {len(repos)} repositories")
        else:
            out("final pass: nothing left to delete")
        if not delete or not (recipes or repos):   # H6
            break
        failed = set()
        for r in recipes:   # H9
            if not delete_one(lp, r, "recipe", recipe_ok, out):
                failed.add(r.git_repository_link)
        for g in repos:
            if g.self_link in failed:
                out(f"::warning::kept repository {g.name}: its recipe was not deleted")
                continue
            delete_one(lp, g, "repository", repo_ok, out)
    else:   # plan rev 2: the fifth round deleted; list once more so the log says what is left
        recipes, repos = plan()
        out(f"left after {MAX_ROUNDS} rounds: {len(recipes)} recipes, {len(repos)} repositories")
    return 0


def login(credentials, cache_dir):
    # Never login_with: that falls back to a browser flow on bad credentials (D16).
    from launchpadlib.credentials import Credentials
    from launchpadlib.launchpad import Launchpad
    return Launchpad(Credentials.load_from_path(credentials), None, None, service_root="production",
                     cache=cache_dir, timeout=30, version="devel")


def parse(argv):
    p = argparse.ArgumentParser(prog="lp-cleanup.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("attempt")
    a.add_argument("--path", required=True)
    s = sub.add_parser("sweep")
    s.add_argument("--min-age-hours", type=int, default=24)
    s.add_argument("--delete", action="store_true")
    for q in (a, s):
        q.add_argument("--snap-name", required=True)
        q.add_argument("--credentials", required=True)
        q.add_argument("--cache-dir", required=True)
    return p.parse_args(argv)


def main(argv=None, login=login, now=None, out=print):
    args = parse(argv)
    if args.cmd == "sweep" and args.min_age_hours < 1:   # before any login
        out("::error::--min-age-hours must be at least 1")
        return 2
    try:
        lp = login(args.credentials, args.cache_dir)
    except ImportError:
        out("nolib")
        return 3
    except Exception as e:
        out(error_line(e))
        return 0 if args.cmd == "attempt" else 1
    try:
        if args.cmd == "attempt":
            out(attempt(lp, args.path, args.snap_name))
            return 0
        return sweep(lp, args.snap_name, args.min_age_hours, args.delete,
                     now or datetime.datetime.now(datetime.timezone.utc), out)
    except Exception as e:   # never a traceback: its text can carry headers and a body (D19)
        if args.cmd == "sweep":
            out(f"::error::sweep stopped: {error_line(e)}")
            return 1
        out(error_line(e))
        return 0


if __name__ == "__main__":
    sys.exit(main())
