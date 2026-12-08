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
    for q in (a,):
        q.add_argument("--snap-name", required=True)
        q.add_argument("--credentials", required=True)
        q.add_argument("--cache-dir", required=True)
    return p.parse_args(argv)


def main(argv=None, login=login, now=None, out=print):
    args = parse(argv)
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
        return 1
    except Exception as e:   # never a traceback: its text can carry headers and a body (D19)
        out(error_line(e))
        return 0 if args.cmd == "attempt" else 1


if __name__ == "__main__":
    sys.exit(main())
